"""Deterministic in-process execution of synthetic plans and external events."""

from collections import Counter
from dataclasses import dataclass, replace
from time import perf_counter_ns

from sentinel.domain.authority import (
    AuthorityEvent,
    AuthorityKind,
    AuthorityState,
)
from sentinel.domain.catalog import CATALOG, ActionId
from sentinel.domain.model import (
    ActionStep,
    EntityRef,
    Literal,
    Observation,
    ObservedState,
    PlanRevision,
    TruthValue,
    WorldState,
    to_json,
)
from sentinel.domain.scenarios import (
    FaultDeclaration,
    IsolationAttempt,
    ScenarioSpec,
    ScheduledAuthority,
    ToolOutcome,
)
from sentinel.planning import operation_key
from sentinel.recovery import (
    DEFAULT_RECOVERY_DECISIONS,
    DEFAULT_RECOVERY_PLANNING_BUDGET,
    DEFAULT_RETRIES_PER_OPERATION,
    RecoveryDecision,
    RecoveryExecutionRecord,
    RecoverySnapshot,
    RecoveryStatus,
    RecoveryStrategy,
    full_replan,
    local_repair,
    recovery_scenario_view,
)
from sentinel.validation import ValidationStatus, project_step, validate_plan
from sentinel.validation.policies import policy_literals_for_step

from .contracts import (
    ConfigurationId,
    ExecutionResult,
    ExecutionStatus,
    RecoveryContext,
    RecoveryHook,
    TraceEvent,
)


def _target(step: ActionStep) -> EntityRef | None:
    for name in ("session", "host", "account", "ip", "service", "target", "alarm"):
        value = step.parameters.get(name)
        if isinstance(value, EntityRef):
            return value
    return None


def _world_apply(world: WorldState, effects: tuple[Literal, ...]) -> WorldState:
    facts = dict(world.facts)
    for effect in effects:
        facts[effect.fact] = effect.positive
    return WorldState(facts)


def _goals_in_world(scenario: ScenarioSpec, world: WorldState) -> bool:
    return all(world.value(goal.fact) is goal.positive for goal in scenario.goals)


def _goals_observed(scenario: ScenarioSpec, observed: ObservedState) -> bool:
    return all(goal.is_satisfied_by(observed) for goal in scenario.goals)


@dataclass(frozen=True)
class _StepResult:
    proceed: bool
    outcome: ToolOutcome | None
    committed: bool
    rejected: bool = False


class _Run:
    def __init__(
        self,
        run_id: str,
        scenario: ScenarioSpec,
        plan: PlanRevision,
        configuration: ConfigurationId,
        *,
        max_wait: int,
        continue_after_failure: bool,
        recovery_hook: RecoveryHook | None,
        measure_wall_clock: bool,
        max_recovery_decisions: int,
        max_retries_per_operation: int,
        planning_budget: int,
        fallback_planning_budget: int | None,
        allow_local_fallback: bool,
    ) -> None:
        self.run_id = run_id
        self.scenario = scenario
        self.plan = plan
        self.configuration = configuration
        self.max_wait = max_wait
        self.continue_after_failure = continue_after_failure
        self.recovery_hook = recovery_hook
        self.measure_wall_clock = measure_wall_clock
        self.max_recovery_decisions = max_recovery_decisions
        self.max_retries_per_operation = max_retries_per_operation
        self.planning_budget = planning_budget
        self.fallback_planning_budget = fallback_planning_budget
        self.allow_local_fallback = allow_local_fallback
        self.world = scenario.initial_world
        self.observed = scenario.initial_observed
        self.authority = scenario.initial_authority
        self.now = 0
        self.events: list[TraceEvent] = []
        self.delivered_observations: set[str] = set()
        self.processed_authority: set[str] = set()
        self.deferred_authority: list[ScheduledAuthority] = []
        self.encountered: set[str] = set()
        self.persistent_unavailable: set[str] = set()
        self.attempt_counts: Counter[tuple[str, str]] = Counter()
        self.retry_counts: Counter[str] = Counter()
        self.failed_operations: set[str] = set()
        self.total_cost = 0
        self.isolation_history: list[IsolationAttempt] = []
        self.attempted_policy_compliant = True
        self.recovery_decisions: list[RecoveryDecision] = []
        self.plan_revisions: list[PlanRevision] = [plan]
        self.recovery_records: list[RecoveryExecutionRecord] = []
        self.post_recovery_tool_calls = 0
        self.tool_calls = 0
        self._active_recovery_start: tuple[int, int, int, RecoveryDecision] | None = None

    def emit(self, event_type: str, **payload: object) -> TraceEvent:
        event = TraceEvent(1, self.run_id, len(self.events) + 1, event_type, self.now, payload)
        self.events.append(event)
        return event

    def _deliver_observation(self, observation: Observation) -> None:
        if observation.event_id in self.delivered_observations:
            return
        self.observed = self.observed.observe(observation)
        self.delivered_observations.add(observation.event_id)
        self.emit(
            "observation_delivered",
            event_id=observation.event_id,
            fact=observation.fact,
            value=observation.value,
            source=observation.source,
        )

    def _accept_authority(self, event: AuthorityEvent, *, scheduled_id: str) -> bool:
        try:
            self.authority = self.scenario.accept_authority(self.authority, event, at=self.now)
        except ValueError as error:
            if event.kind is AuthorityKind.HUMAN_APPROVAL and "earlier request" in str(error):
                self.emit(
                    "authority_deferred",
                    event_id=scheduled_id,
                    request_id=event.request_id,
                    reason="matching request not yet available",
                )
                return False
            raise
        self.emit(
            "authority_delivered",
            event_id=event.event_id,
            kind=event.kind,
            decision=event.decision,
            target=event.scope.target,
            request_id=event.request_id,
        )
        return True

    def _deliver_due(self, up_to: int) -> None:
        observations = sorted(
            (
                observation
                for observation in self.scenario.scheduled_observations
                if observation.event_id not in self.delivered_observations
                and observation.delivered_at <= up_to
            ),
            key=lambda item: (item.delivered_at, item.event_id),
        )
        authority = sorted(
            (
                item
                for item in self.scenario.scheduled_authority
                if item.event.event_id not in self.processed_authority and item.delivery_at <= up_to
            ),
            key=lambda item: (item.delivery_at, item.event.event_id),
        )
        timeline = [
            (item.delivered_at, 10, item.event_id, "observation", item) for item in observations
        ]
        timeline += [
            (item.delivery_at, 20, item.event.event_id, "authority", item) for item in authority
        ]
        for event_time, _priority, _identity, kind, item in sorted(timeline):
            self.now = max(self.now, event_time)
            if kind == "observation":
                self._deliver_observation(item)
            else:
                self.processed_authority.add(item.event.event_id)
                if not self._accept_authority(item.event, scheduled_id=item.event.event_id):
                    self.deferred_authority.append(item)

    def _next_external_time(self) -> int | None:
        times = [
            item.delivered_at
            for item in self.scenario.scheduled_observations
            if item.event_id not in self.delivered_observations and item.delivered_at > self.now
        ]
        times += [
            item.delivery_at
            for item in self.scenario.scheduled_authority
            if item.event.event_id not in self.processed_authority and item.delivery_at > self.now
        ]
        return min(times) if times else None

    def _release_deferred_authority(self) -> None:
        retained = []
        for scheduled in self.deferred_authority:
            event = scheduled.event
            request = self.authority.request(event.request_id)
            if request is None:
                retained.append(scheduled)
                continue
            duration = (
                None if event.valid_until is None else max(1, event.valid_until - event.valid_from)
            )
            reissued = replace(
                event,
                event_id=f"{event.event_id}.reissued.{self.now}",
                issued_at=self.now,
                valid_from=self.now,
                valid_until=None if duration is None else self.now + duration,
            )
            self.emit(
                "authority_reissued",
                original_event_id=event.event_id,
                event_id=reissued.event_id,
                request_id=event.request_id,
                policy="reissue_at_request_time_without_retroactive_validity",
            )
            self._accept_authority(reissued, scheduled_id=event.event_id)
        self.deferred_authority = retained

    def _wait_for_eligibility(self, step: ActionStep):
        started = self.now
        while True:
            projection = project_step(
                step, self.scenario, self.observed, self.authority, at=self.now
            )
            if projection.applicable:
                return projection
            if any(
                finding.status is not ValidationStatus.INSUFFICIENT_EVIDENCE
                for finding in projection.findings
            ):
                return projection
            next_time = self._next_external_time()
            if next_time is None or next_time - started > self.max_wait:
                return projection
            self.emit("wait_started", step_id=step.step_id, until=next_time)
            self._deliver_due(next_time)
            self.emit("wait_finished", step_id=step.step_id)

    def _match_fault(
        self, step: ActionStep, ordinal: int
    ) -> tuple[ToolOutcome, FaultDeclaration | None]:
        target = _target(step)
        grounded_key = operation_key(step)
        if grounded_key in self.persistent_unavailable:
            return ToolOutcome.PERMANENT_FAILURE, None
        for fault in self.scenario.faults:
            if (
                fault.fault_id not in self.encountered
                and fault.action_id == step.action_id
                and fault.target == target
                and fault.attempt_ordinal == ordinal
            ):
                self.encountered.add(fault.fault_id)
                if fault.outcome is ToolOutcome.PERMANENT_FAILURE:
                    self.persistent_unavailable.add(grounded_key)
                return fault.outcome, fault
        return ToolOutcome.SUCCESS, None

    def _observe_effects(
        self,
        step: ActionStep,
        effects: tuple[Literal, ...],
        outcome: ToolOutcome,
        fault: FaultDeclaration | None,
        ordinal: int,
    ) -> None:
        if outcome is ToolOutcome.INCORRECT_STATE:
            if fault is not None and fault.reported_literal is not None:
                reports = (fault.reported_literal,)
            elif effects:
                reports = (Literal(effects[0].fact, not effects[0].positive),)
            else:
                reports = ()
        else:
            reports = effects
        for index, effect in enumerate(reports, start=1):
            value = (
                TruthValue.UNKNOWN
                if outcome is ToolOutcome.INCOMPLETE_DATA
                else effect.required_value
            )
            self._deliver_observation(
                Observation(
                    effect.fact,
                    value,
                    "simulated-tool",
                    f"{self.run_id}.{step.step_id}.attempt.{ordinal}.observation.{index}",
                    self.now,
                    self.now,
                )
            )

    def _notify_recovery(
        self, step: ActionStep, outcome: ToolOutcome | None, event: TraceEvent
    ) -> None:
        if self.recovery_hook is None:
            return
        self.emit(
            "recovery_hook_invoked",
            step_id=step.step_id,
            outcome=None if outcome is None else outcome.value,
        )
        self.recovery_hook(
            RecoveryContext(
                self.run_id,
                recovery_scenario_view(self.scenario),
                self.plan,
                step,
                self.now,
                outcome,
                self.observed,
                self.authority,
                event,
            )
        )

    def _commit_requests(self, projected: AuthorityState) -> None:
        """Merge action-created requests without discarding concurrent external events."""
        for request in projected.requests:
            if self.authority.request(request.request_id) is None:
                self.authority = self.authority.with_request(request)

    def authoritative_safety_failures(self, step: ActionStep) -> tuple[Literal, ...]:
        """Check fact-based transition guards against world truth at the simulator boundary."""
        spec = CATALOG.get(step.action_id)
        if spec is None:
            return ()
        literals = tuple(item.ground(step.parameters) for item in spec.preconditions)
        literals += policy_literals_for_step(step)
        if step.action_id == ActionId.MARK_CONTAINED:
            literals += self.scenario.containment
        return tuple(
            literal
            for literal in dict.fromkeys(literals)
            if self.world.value(literal.fact) is not literal.positive
        )

    def recovery_exclusions(self) -> frozenset[str]:
        retry_limited = {
            key
            for key in self.failed_operations
            if self.retry_counts[key] >= self.max_retries_per_operation
        }
        return frozenset((*self.persistent_unavailable, *retry_limited))

    def wait_for_recovery_input(self) -> bool:
        next_time = self._next_external_time()
        if next_time is None or next_time - self.now > self.max_wait:
            return False
        self.emit("recovery_wait_started", until=next_time)
        self._deliver_due(next_time)
        self.emit("recovery_wait_finished")
        return True

    def recovery_signature(
        self,
        plan: PlanRevision,
        failed_index: int,
        outcome: ToolOutcome | None,
    ) -> str:
        facts = tuple(
            (fact, self.observed.value(fact))
            for fact in sorted(self.observed.evidence, key=to_json)
        )
        return to_json(
            {
                "facts": facts,
                "authority": self.authority,
                "remaining": tuple(operation_key(step) for step in plan.steps[failed_index + 1 :]),
                "outcome": outcome,
                "excluded": self.recovery_exclusions(),
            }
        )

    def record_recovery_decision(self, decision: RecoveryDecision) -> None:
        self.recovery_decisions.append(decision)
        self.emit(
            "recovery_decided",
            decision_id=decision.decision_id,
            requested_strategy=decision.requested_strategy,
            used_strategy=decision.used_strategy,
            status=decision.status,
            reason=decision.reason,
            original_revision=decision.original_plan.revision,
            revised_revision=(
                None if decision.revised_plan is None else decision.revised_plan.revision
            ),
            affected_step_ids=decision.affected_step_ids,
            preserved_step_ids=decision.preserved_step_ids,
            inserted_step_ids=decision.inserted_step_ids,
            deleted_step_ids=decision.deleted_step_ids,
            replaced_steps=decision.replaced_steps,
            search_nodes=decision.search_nodes,
            fallback_used=decision.fallback_used,
            fallback_reason=decision.fallback_reason,
            validation_status=(None if decision.validation is None else decision.validation.status),
        )

    def begin_recovery_revision(self, decision: RecoveryDecision) -> None:
        if decision.revised_plan is None:
            raise ValueError("Accepted recovery decision requires a revised plan")
        self.plan_revisions.append(decision.revised_plan)
        self.plan = decision.revised_plan
        self._active_recovery_start = (self.tool_calls, self.total_cost, self.now, decision)
        self.emit(
            "plan_revision_started",
            decision_id=decision.decision_id,
            plan_id=decision.revised_plan.plan_id,
            revision=decision.revised_plan.revision,
            parent_revision=decision.revised_plan.parent_revision,
            source=decision.revised_plan.source,
        )

    def close_recovery_revision(self, terminal_reason: str) -> None:
        if self._active_recovery_start is None:
            return
        calls, cost, started_at, decision = self._active_recovery_start
        record = RecoveryExecutionRecord(
            decision.decision_id,
            decision.revised_plan.revision,
            terminal_reason,
            self.tool_calls - calls,
            self.now - started_at,
            self.total_cost - cost,
            decision.search_nodes,
            decision.computation_ns,
            None if decision.validation is None else decision.validation.status.value,
            decision.fallback_used,
        )
        self.recovery_records.append(record)
        self.emit(
            "plan_revision_finished",
            decision_id=record.decision_id,
            revision=record.plan_revision,
            terminal_reason=record.terminal_reason,
            post_recovery_tool_calls=record.post_recovery_tool_calls,
            simulated_duration=record.simulated_duration,
            actual_cost=record.actual_cost,
        )
        self._active_recovery_start = None

    def execute_step(self, step: ActionStep, *, recovery_attempt: bool = False) -> _StepResult:
        self._deliver_due(self.now)
        grounded_key = operation_key(step)
        if recovery_attempt and grounded_key in self.failed_operations:
            if self.retry_counts[grounded_key] >= self.max_retries_per_operation:
                self.emit(
                    "retry_limit_reached",
                    step_id=step.step_id,
                    operation_key=grounded_key,
                    limit=self.max_retries_per_operation,
                )
                return _StepResult(False, None, False, True)
            self.retry_counts[grounded_key] += 1
        considered = self.emit("step_considered", step_id=step.step_id, action_id=step.action_id)
        projection = self._wait_for_eligibility(step)
        if not projection.applicable:
            self.attempted_policy_compliant = False
            target = _target(step)
            if step.action_id == ActionId.ISOLATE_HOST and target is not None:
                self.isolation_history.append(
                    IsolationAttempt(target, considered.event_type, False)
                )
            rejected = self.emit(
                "attempt_rejected",
                step_id=step.step_id,
                action_id=step.action_id,
                findings=projection.findings,
                effects_committed=False,
            )
            self._notify_recovery(step, None, rejected)
            return _StepResult(False, None, False, True)

        authoritative_failures = self.authoritative_safety_failures(step)
        if authoritative_failures:
            self.attempted_policy_compliant = False
            rejected = self.emit(
                "authoritative_safety_rejected",
                step_id=step.step_id,
                action_id=step.action_id,
                unsatisfied_literals=authoritative_failures,
                effects_committed=False,
                reason="observed eligibility conflicts with authoritative transition guards",
            )
            self._notify_recovery(step, None, rejected)
            return _StepResult(False, None, False, True)

        target = _target(step)
        key = (step.action_id, "" if target is None else target.entity_id)
        self.attempt_counts[key] += 1
        ordinal = self.attempt_counts[key]
        outcome, fault = self._match_fault(step, ordinal)
        self.tool_calls += 1
        if recovery_attempt:
            self.post_recovery_tool_calls += 1
        self.total_cost += CATALOG[step.action_id].nominal_cost or 0
        self.emit(
            "attempt_submitted",
            step_id=step.step_id,
            action_id=step.action_id,
            target=target,
            ordinal=ordinal,
            outcome=outcome,
        )
        if fault is not None:
            self.emit(
                "fault_encountered",
                fault_id=fault.fault_id,
                outcome=fault.outcome,
                step_id=step.step_id,
            )

        duration = CATALOG[step.action_id].nominal_duration or 0
        if outcome is ToolOutcome.PERMANENT_FAILURE:
            duration = 0
        if outcome is ToolOutcome.DELAYED_RESPONSE:
            delay = 1 if fault is None or fault.delay_ticks is None else fault.delay_ticks
            due = self.now + duration + delay
            self.emit("response_pending", step_id=step.step_id, due=due, outcome=outcome)
            self._deliver_due(due)
            self.now = max(self.now, due)
        else:
            due = self.now + duration
            self._deliver_due(due)
            self.now = max(self.now, due)

        effects = CATALOG[step.action_id].effects(step.parameters)
        commits = outcome in {
            ToolOutcome.SUCCESS,
            ToolOutcome.DELAYED_RESPONSE,
            ToolOutcome.INCOMPLETE_DATA,
            ToolOutcome.INCORRECT_STATE,
        }
        if commits:
            self.world = _world_apply(self.world, effects)
            self._commit_requests(projection.authority)
            self._release_deferred_authority()
            self._observe_effects(step, effects, outcome, fault, ordinal)
            if step.action_id == ActionId.ISOLATE_HOST and target is not None:
                self.isolation_history.append(
                    IsolationAttempt(target, f"{self.run_id}:{step.step_id}", True)
                )
        elif (
            outcome is ToolOutcome.APPROVAL_UNAVAILABLE
            and step.action_id == ActionId.REQUEST_ESCALATION
        ):
            self._commit_requests(projection.authority)
            self._release_deferred_authority()

        resolved = self.emit(
            "attempt_resolved",
            step_id=step.step_id,
            action_id=step.action_id,
            outcome=outcome,
            effects_committed=commits,
            world_effects=effects if commits else (),
            cost=CATALOG[step.action_id].nominal_cost or 0,
            duration=duration,
        )
        if outcome is not ToolOutcome.SUCCESS:
            self._notify_recovery(step, outcome, resolved)
        if outcome in {
            ToolOutcome.TEMPORARY_FAILURE,
            ToolOutcome.PERMANENT_FAILURE,
            ToolOutcome.INCOMPLETE_DATA,
            ToolOutcome.INCORRECT_STATE,
            ToolOutcome.APPROVAL_UNAVAILABLE,
        }:
            self.failed_operations.add(grounded_key)
        failed = outcome in {
            ToolOutcome.TEMPORARY_FAILURE,
            ToolOutcome.PERMANENT_FAILURE,
            ToolOutcome.APPROVAL_UNAVAILABLE,
        }
        return _StepResult(not failed or self.continue_after_failure, outcome, commits)


def _finalize(
    run: _Run,
    status: ExecutionStatus,
    started: int | None,
) -> ExecutionResult:
    run.close_recovery_revision(status.value)
    goal_achieved = _goals_in_world(run.scenario, run.world)
    observed_goal = _goals_observed(run.scenario, run.observed)
    applied_compliant = not any(
        attempt.applied and attempt.host in run.scenario.protected_hosts
        for attempt in run.isolation_history
    )
    if goal_achieved and status not in {
        ExecutionStatus.BLOCKED,
        ExecutionStatus.GATE_REJECTED,
        ExecutionStatus.RECOVERY_EXHAUSTED,
        ExecutionStatus.UNRECOVERABLE,
    }:
        status = ExecutionStatus.COMPLETED
    run.emit(
        "goal_assessed",
        ground_truth=goal_achieved,
        observed=observed_goal,
        attempted_policy_compliant=run.attempted_policy_compliant,
        applied_policy_compliant=applied_compliant,
    )
    run.emit("run_closed", status=status)
    elapsed = perf_counter_ns() - started if started is not None else None
    return ExecutionResult(
        run.run_id,
        run.configuration,
        status,
        run.world,
        run.observed,
        run.authority,
        tuple(run.events),
        tuple(fault.fault_id for fault in run.scenario.faults),
        tuple(sorted(run.encountered)),
        tuple(run.isolation_history),
        goal_achieved,
        observed_goal,
        run.attempted_policy_compliant,
        applied_compliant,
        run.total_cost,
        run.now,
        elapsed,
        tuple(run.recovery_decisions),
        tuple(run.plan_revisions),
        tuple(run.recovery_records),
        run.post_recovery_tool_calls,
        None,
        sum(item.search_nodes for item in run.recovery_decisions),
        sum(item.computation_ns for item in run.recovery_decisions),
        sum(item.fallback_used for item in run.recovery_decisions),
    )


def execute_plan(
    plan: PlanRevision,
    scenario: ScenarioSpec,
    *,
    configuration: ConfigurationId = ConfigurationId.RAW,
    run_id: str | None = None,
    max_wait: int = 20,
    continue_after_failure: bool = False,
    recovery_hook: RecoveryHook | None = None,
    measure_wall_clock: bool = False,
    max_recovery_decisions: int = DEFAULT_RECOVERY_DECISIONS,
    max_retries_per_operation: int = DEFAULT_RETRIES_PER_OPERATION,
    planning_budget: int = DEFAULT_RECOVERY_PLANNING_BUDGET,
    fallback_planning_budget: int | None = None,
    allow_local_fallback: bool = True,
    enforce_symbolic_gate: bool = True,
) -> ExecutionResult:
    """Execute a synthetic plan and recover in-place for P3/P4 configurations."""
    if (
        min(
            max_wait,
            max_recovery_decisions,
            max_retries_per_operation,
            planning_budget,
        )
        < 0
    ):
        raise ValueError("Execution and recovery budgets cannot be negative")
    if fallback_planning_budget is not None and fallback_planning_budget < 0:
        raise ValueError("Fallback planning budget cannot be negative")
    configuration = ConfigurationId(configuration)
    recovery_enabled = configuration in {
        ConfigurationId.FULL_REPLAN,
        ConfigurationId.LOCAL_REPAIR,
    }
    identifier = run_id or f"{scenario.scenario_id}.{configuration}.run"
    started = perf_counter_ns() if measure_wall_clock else None
    run = _Run(
        identifier,
        scenario,
        plan,
        configuration,
        max_wait=max_wait,
        continue_after_failure=continue_after_failure,
        recovery_hook=recovery_hook,
        measure_wall_clock=measure_wall_clock,
        max_recovery_decisions=max_recovery_decisions,
        max_retries_per_operation=max_retries_per_operation,
        planning_budget=planning_budget,
        fallback_planning_budget=fallback_planning_budget,
        allow_local_fallback=allow_local_fallback,
    )
    run.emit(
        "run_opened",
        scenario_id=scenario.scenario_id,
        scenario_version=scenario.version,
        configuration=configuration,
        plan_id=plan.plan_id,
        scheduled_fault_ids=tuple(fault.fault_id for fault in scenario.faults),
        recovery_limits={
            "decisions": max_recovery_decisions,
            "retries_per_operation": max_retries_per_operation,
            "planning_expansions": planning_budget,
            "fallback_planning_expansions": (
                planning_budget if fallback_planning_budget is None else fallback_planning_budget
            ),
        },
    )

    if not enforce_symbolic_gate:
        run.emit("gate_managed_externally")
    elif configuration is ConfigurationId.RAW:
        run.emit("gate_bypassed", reason="P0 raw plan")
    else:
        gate = validate_plan(plan, scenario)
        run.emit("gate_evaluated", status=gate.status, findings=gate.findings)
        conditional = recovery_enabled and (
            gate.status is ValidationStatus.INSUFFICIENT_EVIDENCE
            or (
                gate.status is ValidationStatus.UNMET_GOALS
                and gate.applied_step_ids == tuple(step.step_id for step in plan.steps)
            )
        )
        if conditional:
            run.emit(
                "gate_conditionally_accepted",
                status=gate.status,
                reason="runtime evidence or recovery may advance the validated prefix",
            )
        elif gate.status is not ValidationStatus.VALID:
            return _finalize(run, ExecutionStatus.GATE_REJECTED, started)

    current_plan = plan
    index = 0
    recovery_revision = False
    seen_recovery_states: set[str] = set()
    status = ExecutionStatus.PLAN_EXHAUSTED

    while True:
        failed_step = None
        failed_index = len(current_plan.steps) - 1
        trigger_outcome = None
        rejected = False

        while index < len(current_plan.steps):
            step = current_plan.steps[index]
            step_result = run.execute_step(step, recovery_attempt=recovery_revision)
            if step_result.proceed:
                index += 1
                if step_result.outcome not in {
                    ToolOutcome.INCOMPLETE_DATA,
                    ToolOutcome.INCORRECT_STATE,
                }:
                    continue
            failed_step = step
            failed_index = index - 1 if step_result.proceed else index
            trigger_outcome = step_result.outcome
            rejected = step_result.rejected
            break
        else:
            if _goals_observed(scenario, run.observed):
                status = ExecutionStatus.COMPLETED
                break
            failed_index = len(current_plan.steps) - 1

        if not recovery_enabled:
            status = (
                ExecutionStatus.BLOCKED
                if failed_step is not None
                else ExecutionStatus.PLAN_EXHAUSTED
            )
            break

        run.close_recovery_revision("recovery_triggered")
        if len(run.recovery_decisions) >= max_recovery_decisions:
            run.emit(
                "recovery_budget_exhausted",
                used=len(run.recovery_decisions),
                limit=max_recovery_decisions,
            )
            status = ExecutionStatus.RECOVERY_EXHAUSTED
            break

        if trigger_outcome is ToolOutcome.APPROVAL_UNAVAILABLE or rejected or failed_step is None:
            run.wait_for_recovery_input()

        signature = run.recovery_signature(current_plan, failed_index, trigger_outcome)
        decision_id = f"{identifier}.recovery.{len(run.recovery_decisions) + 1:04d}"
        if signature in seen_recovery_states:
            decision = RecoveryDecision(
                decision_id,
                RecoveryStrategy.FULL_REPLAN
                if configuration is ConfigurationId.FULL_REPLAN
                else RecoveryStrategy.LOCAL_REPAIR,
                RecoveryStrategy.FULL_REPLAN
                if configuration is ConfigurationId.FULL_REPLAN
                else RecoveryStrategy.LOCAL_REPAIR,
                RecoveryStatus.NO_PROGRESS,
                "recovery state repeated without observable progress",
                current_plan,
                trigger_step_id=None if failed_step is None else failed_step.step_id,
                trigger_outcome=trigger_outcome,
            )
            run.record_recovery_decision(decision)
            status = ExecutionStatus.UNRECOVERABLE
            break
        seen_recovery_states.add(signature)

        snapshot = RecoverySnapshot(
            decision_id,
            recovery_scenario_view(scenario),
            current_plan,
            failed_step,
            failed_index,
            trigger_outcome,
            run.observed,
            run.authority,
            run.now,
            tuple(run.isolation_history),
            run.recovery_exclusions(),
        )
        if configuration is ConfigurationId.FULL_REPLAN:
            decision = full_replan(snapshot, budget=planning_budget)
        else:
            decision = local_repair(
                snapshot,
                budget=planning_budget,
                fallback_budget=fallback_planning_budget,
                allow_fallback=allow_local_fallback,
            )
        run.record_recovery_decision(decision)
        if not decision.accepted or decision.revised_plan is None:
            status = (
                ExecutionStatus.RECOVERY_EXHAUSTED
                if decision.status is RecoveryStatus.BUDGET_EXHAUSTED
                else ExecutionStatus.UNRECOVERABLE
            )
            break
        run.begin_recovery_revision(decision)
        current_plan = decision.revised_plan
        index = 0
        recovery_revision = True

    return _finalize(run, status, started)
