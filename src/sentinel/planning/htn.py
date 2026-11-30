"""Budgeted HTN decomposition with dynamic methods and primitive validation."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from sentinel.domain.authority import AuthorityState
from sentinel.domain.catalog import CATALOG, ActionId, ActionSpec
from sentinel.domain.model import ActionStep, Literal, ObservedState, to_json
from sentinel.domain.scenarios import ScenarioSpec, structural_fact_universe
from sentinel.validation import ValidationStatus, project_step, validate_plan
from sentinel.validation.policies import policy_literals_for_step

from .contracts import (
    DecompositionRecord,
    DiagnosticKind,
    PlanningDiagnostic,
    PlanningStatus,
    PlanResult,
)
from .grounding import ground_actions, stable_plan

DEFAULT_HTN_BUDGET = 50_000


@dataclass(frozen=True)
class HtnTask:
    name: str
    arguments: tuple[Any, ...] = ()
    primitive: ActionStep | None = None

    @property
    def label(self) -> str:
        return self.primitive.action_id if self.primitive is not None else self.name


@dataclass(frozen=True)
class HtnContext:
    scenario: ScenarioSpec
    observed: ObservedState
    authority: AuthorityState


@dataclass(frozen=True)
class HtnMethod:
    method_id: str
    task_name: str
    applicable: Callable[[HtnContext, HtnTask], bool]
    decompose: Callable[[HtnContext, HtnTask], tuple[HtnTask, ...]]
    order: int = 0


@dataclass(frozen=True)
class _Pending:
    task: HtnTask
    ancestry: frozenset[str] = frozenset()
    depth: int = 0


def _state_key(scenario: ScenarioSpec, state: ObservedState, authority: AuthorityState) -> str:
    facts = tuple((fact, state.value(fact)) for fact in structural_fact_universe(scenario.entities))
    return to_json({"facts": facts, "authority": authority})


def _effect_matches(step: ActionStep, literal: Literal, catalog: Mapping[str, ActionSpec]) -> bool:
    return any(effect == literal for effect in catalog[step.action_id].effects(step.parameters))


def _action_requirements(
    step: ActionStep,
    scenario: ScenarioSpec,
    catalog: Mapping[str, ActionSpec],
) -> tuple[Literal, ...]:
    spec = catalog[step.action_id]
    literals = tuple(item.ground(step.parameters) for item in spec.preconditions)
    literals += policy_literals_for_step(step)
    if step.action_id == ActionId.MARK_CONTAINED:
        literals += scenario.containment
    return tuple(dict.fromkeys(literals))


def goal_methods(
    scenario: ScenarioSpec,
    catalog: Mapping[str, ActionSpec] = CATALOG,
) -> tuple[HtnMethod, ...]:
    """Build method schemas from grounded producers, not final scenario action lists."""
    actions = ground_actions(scenario, catalog)

    def root_decompose(context: HtnContext, task: HtnTask) -> tuple[HtnTask, ...]:
        return tuple(HtnTask("achieve", (goal,)) for goal in context.scenario.goals)

    methods = [HtnMethod("respond.goals", "respond", lambda _context, _task: True, root_decompose)]

    methods.append(
        HtnMethod(
            "achieve.already_satisfied",
            "achieve",
            lambda context, task: task.arguments[0].is_satisfied_by(context.observed),
            lambda _context, _task: (),
            order=-1,
        )
    )
    for order, action in enumerate(actions):
        effects = catalog[action.action_id].effects(action.parameters)
        if not effects:
            continue

        def applicable(
            context: HtnContext, task: HtnTask, *, candidate: ActionStep = action
        ) -> bool:
            return _effect_matches(candidate, task.arguments[0], catalog)

        def decompose(
            context: HtnContext, task: HtnTask, *, candidate: ActionStep = action
        ) -> tuple[HtnTask, ...]:
            requirements = tuple(
                HtnTask("achieve", (literal,))
                for literal in _action_requirements(candidate, context.scenario, catalog)
                if not literal.is_satisfied_by(context.observed)
            )
            return (*requirements, HtnTask("primitive", primitive=candidate))

        methods.append(
            HtnMethod(
                f"achieve.{action.action_id}.{order:04d}",
                "achieve",
                applicable,
                decompose,
                order,
            )
        )
    return tuple(methods)


def htn_plan(
    scenario: ScenarioSpec,
    observed: ObservedState | None = None,
    *,
    authority: AuthorityState | None = None,
    budget: int = DEFAULT_HTN_BUDGET,
    plan_id: str | None = None,
    methods: tuple[HtnMethod, ...] | None = None,
    tasks: tuple[HtnTask, ...] | None = None,
    catalog: Mapping[str, ActionSpec] = CATALOG,
    at: int = 0,
) -> PlanResult:
    """Depth-first HTN planning with method backtracking and ancestry-based cycle detection."""
    if budget < 0:
        raise ValueError("HTN budget cannot be negative")
    initial = scenario.initial_observed if observed is None else observed
    initial_authority = scenario.initial_authority if authority is None else authority
    if at < 0:
        raise ValueError("Planning snapshot time cannot be negative")
    scenario.check_observed(initial, at=at)
    scenario.check_authority(initial_authority, at=at)
    result_id = plan_id or f"{scenario.scenario_id}.p2.htn"
    method_set = tuple(
        sorted(
            methods or goal_methods(scenario, catalog),
            key=lambda method: (method.order, method.method_id),
        )
    )
    initial_tasks = tasks or (HtnTask("respond"),)
    stack = [
        (
            tuple(_Pending(task) for task in initial_tasks),
            initial,
            initial_authority,
            (),
            (),
        )
    ]
    expanded = 0
    diagnostics = []
    best_steps: tuple[ActionStep, ...] = ()
    best_trace: tuple[DecompositionRecord, ...] = ()

    while stack:
        if expanded >= budget:
            partial = stable_plan(f"{result_id}.partial", best_steps, source="htn_partial")
            return PlanResult(
                "htn_decomposition",
                PlanningStatus.BUDGET_EXHAUSTED,
                expanded,
                budget,
                "HTN decomposition budget exhausted",
                partial_plan=partial if partial.steps else None,
                diagnostics=tuple(diagnostics),
                decomposition_trace=best_trace,
            )
        pending, state, ledger, path, trace = stack.pop()
        expanded += 1
        if len(path) > len(best_steps):
            best_steps, best_trace = path, trace
        if not pending:
            plan = stable_plan(result_id, path, source="htn")
            report = validate_plan(
                plan,
                scenario,
                initial,
                authority=initial_authority,
                at=at,
                catalog=catalog,
            )
            if report.status is ValidationStatus.VALID:
                return PlanResult(
                    "htn_decomposition",
                    PlanningStatus.SOLVED,
                    expanded,
                    budget,
                    "complete applicable HTN decomposition validated against the initial snapshot",
                    plan=plan,
                    diagnostics=tuple(diagnostics),
                    validation=report,
                    decomposition_trace=trace,
                )
            continue

        current, *remaining = pending
        task = current.task
        if task.primitive is not None:
            projection = project_step(
                task.primitive,
                scenario,
                state,
                ledger,
                at=at,
                catalog=catalog,
            )
            if projection.applicable:
                stack.append(
                    (
                        tuple(remaining),
                        projection.state,
                        projection.authority,
                        (*path, task.primitive),
                        trace,
                    )
                )
            else:
                diagnostics.extend(
                    PlanningDiagnostic(
                        DiagnosticKind.MISSING_AUTHORITY
                        if set(finding.rule_ids) & {"R2", "R3", "R9"}
                        else DiagnosticKind.MISSING_EVIDENCE
                        if finding.status is ValidationStatus.INSUFFICIENT_EVIDENCE
                        else DiagnosticKind.INVALID_CANDIDATE,
                        finding.reason,
                        finding.step_id,
                        finding.rule_ids,
                        finding.error_codes,
                        finding.evidence,
                    )
                    for finding in projection.findings
                )
            continue

        signature = to_json(
            {
                "task": task.name,
                "arguments": task.arguments,
                "state": _state_key(scenario, state, ledger),
            }
        )
        if signature in current.ancestry:
            diagnostics.append(
                PlanningDiagnostic(DiagnosticKind.CYCLE, f"HTN cycle detected for {task.name}")
            )
            continue
        context = HtnContext(scenario, state, ledger)
        applicable = [
            method
            for method in method_set
            if method.task_name == task.name and method.applicable(context, task)
        ]
        for method in reversed(applicable):
            subtasks = method.decompose(context, task)
            ancestry = current.ancestry | {signature}
            generated = tuple(
                _Pending(subtask, ancestry, current.depth + 1) for subtask in subtasks
            )
            record = DecompositionRecord(
                method.method_id,
                task.name,
                current.depth,
                tuple(subtask.label for subtask in subtasks),
            )
            stack.append(((*generated, *remaining), state, ledger, path, (*trace, record)))

    partial = stable_plan(f"{result_id}.partial", best_steps, source="htn_partial")
    return PlanResult(
        "htn_decomposition",
        PlanningStatus.UNSOLVABLE,
        expanded,
        budget,
        "no applicable acyclic HTN decomposition relative to the current snapshot and methods",
        partial_plan=partial if partial.steps else None,
        diagnostics=tuple(diagnostics),
        decomposition_trace=best_trace,
    )
