"""P3 full replanning and P4 dependency-aware constrained local repair."""

from collections import deque
from time import perf_counter_ns

from sentinel.domain.model import ActionStep, PlanRevision, to_json
from sentinel.domain.scenarios import structural_fact_universe
from sentinel.planning import PlanningStatus, bfs_plan, ground_actions, operation_key
from sentinel.validation import ValidationReport, ValidationStatus, project_step, validate_plan

from .contracts import (
    RecoveryDecision,
    RecoverySnapshot,
    RecoveryStatus,
    RecoveryStrategy,
)
from .dependency import build_dependency_graph

DEFAULT_RECOVERY_DECISIONS = 5
DEFAULT_RETRIES_PER_OPERATION = 2
DEFAULT_RECOVERY_PLANNING_BUDGET = 50_000


def _semantic_key(
    snapshot: RecoverySnapshot,
    state,
    authority,
    pending_preserved: tuple[ActionStep, ...],
) -> str:
    facts = tuple(
        (fact, state.value(fact)) for fact in structural_fact_universe(snapshot.scenario.entities)
    )
    return to_json(
        {
            "facts": facts,
            "authority": authority,
            "pending_preserved": tuple(step.step_id for step in pending_preserved),
        }
    )


def _revision(
    snapshot: RecoverySnapshot,
    steps: tuple[ActionStep, ...],
    *,
    source: str,
    preserve_ids: frozenset[str] = frozenset(),
) -> PlanRevision:
    revision = snapshot.plan.revision + 1
    rewritten = []
    inserted = 0
    for step in steps:
        if step.step_id in preserve_ids:
            rewritten.append(step)
        else:
            inserted += 1
            rewritten.append(
                ActionStep(
                    f"{snapshot.plan.plan_id}.r{revision}.insert.{inserted:04d}",
                    step.action_id,
                    step.parameters,
                    step.approval_request_id,
                )
            )
    return PlanRevision(
        snapshot.plan.plan_id,
        tuple(rewritten),
        revision=revision,
        source=source,
        parent_revision=snapshot.plan.revision,
    )


def _validate(snapshot: RecoverySnapshot, plan: PlanRevision):
    return validate_plan(
        plan,
        snapshot.scenario,
        snapshot.observed,
        authority=snapshot.authority,
        at=snapshot.sim_time,
        isolation_history=snapshot.isolation_history,
    )


def _prefix_accepted(report, plan: PlanRevision) -> bool:
    return (
        report.applied_step_ids == tuple(step.step_id for step in plan.steps)
        and report.goals_evaluated
        and report.status
        in {
            ValidationStatus.VALID,
            ValidationStatus.UNMET_GOALS,
            ValidationStatus.INSUFFICIENT_EVIDENCE,
        }
    )


def validate_replacement(
    snapshot: RecoverySnapshot, plan: PlanRevision
) -> tuple[bool, ValidationReport]:
    """Return whether a complete or bounded-progress continuation is safe to execute."""
    report = _validate(snapshot, plan)
    return _prefix_accepted(report, plan), report


def full_replan(
    snapshot: RecoverySnapshot,
    *,
    budget: int = DEFAULT_RECOVERY_PLANNING_BUDGET,
) -> RecoveryDecision:
    """P3: discard the remaining suffix and plan afresh from current observations."""
    started = perf_counter_ns()
    result = bfs_plan(
        snapshot.scenario,
        snapshot.observed,
        authority=snapshot.authority,
        budget=budget,
        plan_id=f"{snapshot.plan.plan_id}.p3.r{snapshot.plan.revision + 1}",
        at=snapshot.sim_time,
        excluded_operations=snapshot.excluded_operations,
    )
    candidate = result.plan or result.partial_plan
    remaining_start = (
        snapshot.failed_index if snapshot.failed_step is not None else len(snapshot.plan.steps)
    )
    remaining_ids = tuple(step.step_id for step in snapshot.plan.steps[remaining_start:])
    if candidate is None or not candidate.steps:
        status = (
            RecoveryStatus.BUDGET_EXHAUSTED
            if result.status is PlanningStatus.BUDGET_EXHAUSTED
            else RecoveryStatus.NO_SOLUTION
        )
        return RecoveryDecision(
            snapshot.decision_id,
            RecoveryStrategy.FULL_REPLAN,
            RecoveryStrategy.FULL_REPLAN,
            status,
            result.qualification,
            snapshot.plan,
            trigger_step_id=None if snapshot.failed_step is None else snapshot.failed_step.step_id,
            trigger_outcome=snapshot.outcome,
            deleted_step_ids=remaining_ids,
            search_nodes=result.expanded_nodes,
            computation_ns=perf_counter_ns() - started,
        )
    revised = _revision(snapshot, candidate.steps, source="full_replan")
    accepted, report = validate_replacement(snapshot, revised)
    if not accepted:
        return RecoveryDecision(
            snapshot.decision_id,
            RecoveryStrategy.FULL_REPLAN,
            RecoveryStrategy.FULL_REPLAN,
            RecoveryStatus.VALIDATION_REJECTED,
            "full replanning candidate failed continuation validation",
            snapshot.plan,
            trigger_step_id=None if snapshot.failed_step is None else snapshot.failed_step.step_id,
            trigger_outcome=snapshot.outcome,
            inserted_step_ids=tuple(step.step_id for step in revised.steps),
            deleted_step_ids=remaining_ids,
            search_nodes=result.expanded_nodes,
            validation=report,
            computation_ns=perf_counter_ns() - started,
        )
    status = (
        RecoveryStatus.REVISED
        if report.status is ValidationStatus.VALID
        else RecoveryStatus.PARTIAL_PROGRESS
    )
    return RecoveryDecision(
        snapshot.decision_id,
        RecoveryStrategy.FULL_REPLAN,
        RecoveryStrategy.FULL_REPLAN,
        status,
        result.qualification,
        snapshot.plan,
        revised,
        None if snapshot.failed_step is None else snapshot.failed_step.step_id,
        snapshot.outcome,
        affected_step_ids=remaining_ids,
        inserted_step_ids=tuple(step.step_id for step in revised.steps),
        deleted_step_ids=remaining_ids,
        search_nodes=result.expanded_nodes,
        validation=report,
        computation_ns=perf_counter_ns() - started,
    )


def _local_search(
    snapshot: RecoverySnapshot,
    preserved: tuple[ActionStep, ...],
    *,
    budget: int,
) -> tuple[tuple[ActionStep, ...] | None, int, bool, bool]:
    greedy_pending = list(snapshot.plan.steps[snapshot.failed_index + 1 :])
    if (
        snapshot.failed_step is not None
        and operation_key(snapshot.failed_step) not in snapshot.excluded_operations
    ):
        greedy_pending.insert(0, snapshot.failed_step)
    greedy_state = snapshot.observed
    greedy_authority = snapshot.authority
    greedy_path = []
    greedy_expanded = 0
    while greedy_pending and greedy_expanded < budget:
        progressed = False
        for offset, step in enumerate(greedy_pending):
            if greedy_expanded >= budget:
                break
            greedy_expanded += 1
            projection = project_step(
                step,
                snapshot.scenario,
                greedy_state,
                greedy_authority,
                at=snapshot.sim_time,
            )
            if projection.applicable:
                greedy_path.append(step)
                greedy_state = projection.state
                greedy_authority = projection.authority
                greedy_pending.pop(offset)
                progressed = True
                break
        if not progressed:
            break
    if greedy_path:
        complete = not greedy_pending and all(
            goal.is_satisfied_by(greedy_state) for goal in snapshot.scenario.goals
        )
        budget_exhausted = bool(greedy_pending) and greedy_expanded >= budget
        return tuple(greedy_path), greedy_expanded, budget_exhausted, complete

    preserved_keys = {operation_key(item) for item in preserved}
    actions = tuple(
        action
        for action in ground_actions(snapshot.scenario)
        if operation_key(action) not in snapshot.excluded_operations
        and operation_key(action) not in preserved_keys
    )
    frontier = deque([(snapshot.observed, snapshot.authority, preserved, ())])
    visited = {_semantic_key(snapshot, snapshot.observed, snapshot.authority, preserved)}
    expanded = 0
    best: tuple[int, int, int, int, tuple[ActionStep, ...]] = (0, 0, 0, 0, ())
    while frontier:
        if expanded >= budget:
            return (best[4] or None), expanded, True, False
        state, authority, pending, path = frontier.popleft()
        expanded += 1
        goals = sum(goal.is_satisfied_by(state) for goal in snapshot.scenario.goals)
        score = (
            len(preserved) - len(pending),
            goals,
            len(authority.requests),
            -len(path),
            path,
        )
        if score[:4] > best[:4]:
            best = score
        if not pending and goals == len(snapshot.scenario.goals):
            return path, expanded, False, True

        transitions = []
        for offset, step in enumerate(pending):
            projection = project_step(
                step,
                snapshot.scenario,
                state,
                authority,
                at=snapshot.sim_time,
            )
            if projection.applicable:
                transitions.append((step, projection, (*pending[:offset], *pending[offset + 1 :])))
        for action in actions:
            projection = project_step(
                action,
                snapshot.scenario,
                state,
                authority,
                at=snapshot.sim_time,
            )
            if projection.applicable:
                transitions.append((action, projection, pending))
        for step, projection, next_pending in transitions:
            key = _semantic_key(snapshot, projection.state, projection.authority, next_pending)
            if key not in visited:
                visited.add(key)
                frontier.append(
                    (
                        projection.state,
                        projection.authority,
                        next_pending,
                        (*path, step),
                    )
                )
    return (best[4] or None), expanded, False, False


def local_repair(
    snapshot: RecoverySnapshot,
    *,
    budget: int = DEFAULT_RECOVERY_PLANNING_BUDGET,
    fallback_budget: int | None = None,
    allow_fallback: bool = True,
) -> RecoveryDecision:
    """P4: repair the causal scope while retaining independent downstream steps."""
    started = perf_counter_ns()
    graph = build_dependency_graph(snapshot.plan, snapshot.scenario)
    remaining = snapshot.plan.steps[snapshot.failed_index + 1 :]
    trigger_id = None if snapshot.failed_step is None else snapshot.failed_step.step_id
    descendants = () if trigger_id is None else graph.descendants(trigger_id)
    affected = tuple(
        step_id for step_id in graph.step_ids if step_id == trigger_id or step_id in descendants
    )
    preserved = tuple(step for step in remaining if step.step_id not in affected)
    candidate, expanded, exhausted, complete = _local_search(snapshot, preserved, budget=budget)
    if candidate is not None:
        available_preserved_ids = frozenset(step.step_id for step in preserved)
        preserved_ids = frozenset(
            step.step_id for step in candidate if step.step_id in available_preserved_ids
        )
        revised = _revision(
            snapshot,
            candidate,
            source="sd_ypo_local_repair",
            preserve_ids=preserved_ids,
        )
        accepted, report = validate_replacement(snapshot, revised)
        if accepted:
            inserted = tuple(
                step.step_id for step in revised.steps if step.step_id not in preserved_ids
            )
            deleted = tuple(
                step.step_id
                for step in snapshot.plan.steps[snapshot.failed_index :]
                if step.step_id not in preserved_ids
            )
            replaced = ((trigger_id, inserted[0]),) if trigger_id is not None and inserted else ()
            return RecoveryDecision(
                snapshot.decision_id,
                RecoveryStrategy.LOCAL_REPAIR,
                RecoveryStrategy.LOCAL_REPAIR,
                RecoveryStatus.REVISED if complete else RecoveryStatus.PARTIAL_PROGRESS,
                "dependency-scoped continuation repaired and revalidated"
                if complete
                else "local repair budget exhausted after revalidated partial progress"
                if exhausted
                else "bounded dependency-scoped partial progress revalidated",
                snapshot.plan,
                revised,
                trigger_id,
                snapshot.outcome,
                affected,
                tuple(step.step_id for step in preserved if step.step_id in preserved_ids),
                inserted,
                deleted,
                replaced,
                expanded,
                report,
                computation_ns=perf_counter_ns() - started,
                dependency_graph=graph,
            )
        local_status = RecoveryStatus.VALIDATION_REJECTED
        local_reason = "dependency-scoped candidate failed continuation validation"
        local_validation = report
    else:
        local_status = RecoveryStatus.BUDGET_EXHAUSTED if exhausted else RecoveryStatus.NO_SOLUTION
        local_reason = (
            "local repair budget exhausted" if exhausted else "local repair search exhausted"
        )
        local_validation = None

    if allow_fallback:
        fallback = full_replan(
            snapshot,
            budget=budget if fallback_budget is None else fallback_budget,
        )
        if fallback.accepted:
            return RecoveryDecision(
                snapshot.decision_id,
                RecoveryStrategy.LOCAL_REPAIR,
                RecoveryStrategy.FULL_REPLAN,
                fallback.status,
                fallback.reason,
                snapshot.plan,
                fallback.revised_plan,
                trigger_id,
                snapshot.outcome,
                affected,
                (),
                fallback.inserted_step_ids,
                tuple(step.step_id for step in snapshot.plan.steps[snapshot.failed_index :]),
                fallback.replaced_steps,
                expanded + fallback.search_nodes,
                fallback.validation,
                True,
                local_reason,
                perf_counter_ns() - started,
                graph,
            )
        return RecoveryDecision(
            snapshot.decision_id,
            RecoveryStrategy.LOCAL_REPAIR,
            RecoveryStrategy.FULL_REPLAN,
            fallback.status,
            fallback.reason,
            snapshot.plan,
            trigger_step_id=trigger_id,
            trigger_outcome=snapshot.outcome,
            affected_step_ids=affected,
            preserved_step_ids=tuple(step.step_id for step in preserved),
            search_nodes=expanded + fallback.search_nodes,
            validation=fallback.validation,
            fallback_used=True,
            fallback_reason=local_reason,
            computation_ns=perf_counter_ns() - started,
            dependency_graph=graph,
        )
    return RecoveryDecision(
        snapshot.decision_id,
        RecoveryStrategy.LOCAL_REPAIR,
        RecoveryStrategy.LOCAL_REPAIR,
        local_status,
        local_reason,
        snapshot.plan,
        trigger_step_id=trigger_id,
        trigger_outcome=snapshot.outcome,
        affected_step_ids=affected,
        preserved_step_ids=tuple(step.step_id for step in preserved),
        search_nodes=expanded,
        validation=local_validation,
        computation_ns=perf_counter_ns() - started,
        dependency_graph=graph,
    )
