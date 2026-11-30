"""Deterministic breadth-first search over grounded symbolic transitions."""

from collections import Counter, deque
from collections.abc import Mapping

from sentinel.domain.authority import AuthorityState
from sentinel.domain.catalog import CATALOG, ActionSpec
from sentinel.domain.model import Literal, ObservedState
from sentinel.domain.scenarios import ScenarioSpec, structural_fact_universe
from sentinel.validation import ValidationStatus, project_step, validate_plan

from .contracts import DiagnosticKind, PlanningDiagnostic, PlanningStatus, PlanResult
from .grounding import ground_actions, operation_key, stable_plan

DEFAULT_BFS_BUDGET = 50_000


def _goals_satisfied(goals: tuple[Literal, ...], state: ObservedState) -> int:
    return sum(goal.is_satisfied_by(state) for goal in goals)


def _search_key(facts, state: ObservedState, authority: AuthorityState):
    return tuple(state.value(fact) for fact in facts), authority


def _diagnostics(blocked) -> tuple[PlanningDiagnostic, ...]:
    unique = {}
    for finding in blocked:
        authority = bool(
            set(finding.rule_ids) & {"R2", "R3", "R9"}
            or any("authority" in item or "approval" in item for item in finding.evidence)
        )
        kind = (
            DiagnosticKind.MISSING_AUTHORITY
            if authority
            else DiagnosticKind.MISSING_EVIDENCE
            if finding.status is ValidationStatus.INSUFFICIENT_EVIDENCE
            else DiagnosticKind.INVALID_CANDIDATE
        )
        key = (kind, finding.reason, finding.rule_ids, finding.error_codes, finding.evidence)
        unique[key] = PlanningDiagnostic(
            kind,
            finding.reason,
            finding.step_id,
            finding.rule_ids,
            finding.error_codes,
            finding.evidence,
        )
    return tuple(unique[key] for key in sorted(unique, key=lambda item: tuple(map(str, item))))


def bfs_plan(
    scenario: ScenarioSpec,
    observed: ObservedState | None = None,
    *,
    authority: AuthorityState | None = None,
    budget: int = DEFAULT_BFS_BUDGET,
    plan_id: str | None = None,
    catalog: Mapping[str, ActionSpec] = CATALOG,
    at: int = 0,
    excluded_operations: frozenset[str] = frozenset(),
) -> PlanResult:
    """Find a minimum-step plan relative to the current snapshot and finite grounded model."""
    if budget < 0:
        raise ValueError("Search budget cannot be negative")
    state = scenario.initial_observed if observed is None else observed
    ledger = scenario.initial_authority if authority is None else authority
    if at < 0:
        raise ValueError("Planning snapshot time cannot be negative")
    scenario.check_observed(state, at=at)
    scenario.check_authority(ledger, at=at)
    goals = scenario.goals
    result_id = plan_id or f"{scenario.scenario_id}.p1.bfs"

    if _goals_satisfied(goals, state) == len(goals):
        plan = stable_plan(result_id, (), source="strips_bfs")
        report = validate_plan(plan, scenario, state, authority=ledger, at=at, catalog=catalog)
        return PlanResult(
            "deterministic_bfs",
            PlanningStatus.SOLVED,
            0,
            budget,
            "goal already satisfied in the current observed snapshot",
            plan=plan,
            validation=report,
        )

    actions = tuple(
        action
        for action in ground_actions(scenario, catalog)
        if operation_key(action) not in excluded_operations
    )
    fact_order = structural_fact_universe(scenario.entities)
    frontier = deque([(state, ledger, ())])
    visited = {_search_key(fact_order, state, ledger)}
    expanded = 0
    blocked = {}
    best = (_goals_satisfied(goals, state), len(ledger.requests), 0, ())
    while frontier:
        if expanded >= budget:
            partial = stable_plan(f"{result_id}.partial", best[3], source="strips_bfs_partial")
            return PlanResult(
                "deterministic_bfs",
                PlanningStatus.BUDGET_EXHAUSTED,
                expanded,
                budget,
                "budget exhausted before the current snapshot search space was resolved",
                partial_plan=partial if partial.steps else None,
                diagnostics=_diagnostics(blocked.values()),
            )
        current, current_authority, path = frontier.popleft()
        expanded += 1
        for candidate in actions:
            projection = project_step(
                candidate,
                scenario,
                current,
                current_authority,
                at=at,
                catalog=catalog,
            )
            if not projection.applicable:
                for finding in projection.findings:
                    key = (
                        finding.reason,
                        finding.rule_ids,
                        finding.error_codes,
                        finding.evidence,
                        finding.observed,
                    )
                    blocked[key] = finding
                continue
            next_path = (*path, candidate)
            score = (
                _goals_satisfied(goals, projection.state),
                len(projection.authority.requests),
                -len(next_path),
                next_path,
            )
            if score[:3] > best[:3]:
                best = score
            if score[0] == len(goals):
                plan = stable_plan(result_id, next_path, source="strips_bfs")
                report = validate_plan(
                    plan,
                    scenario,
                    state,
                    authority=ledger,
                    at=at,
                    catalog=catalog,
                )
                if report.status is ValidationStatus.VALID:
                    return PlanResult(
                        "deterministic_bfs",
                        PlanningStatus.SOLVED,
                        expanded,
                        budget,
                        "minimum step count under deterministic BFS ordering",
                        plan=plan,
                        diagnostics=_diagnostics(blocked.values()),
                        validation=report,
                    )
            key = _search_key(fact_order, projection.state, projection.authority)
            if key not in visited:
                visited.add(key)
                frontier.append((projection.state, projection.authority, next_path))

    partial = stable_plan(f"{result_id}.partial", best[3], source="strips_bfs_partial")
    diagnostics = _diagnostics(blocked.values())
    kinds = Counter(item.kind for item in diagnostics)
    summary = tuple(
        PlanningDiagnostic(
            DiagnosticKind.CURRENT_SNAPSHOT_EXHAUSTED,
            f"reachable state space exhausted relative to current snapshot; {count} "
            f"{kind.value} diagnostic(s)",
        )
        for kind, count in sorted(kinds.items(), key=lambda item: item[0].value)
    )
    return PlanResult(
        "deterministic_bfs",
        PlanningStatus.UNSOLVABLE,
        expanded,
        budget,
        "unsolvable relative to the current observed snapshot, authority, and grounded model",
        partial_plan=partial if partial.steps else None,
        diagnostics=(*diagnostics, *summary),
    )
