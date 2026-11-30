"""Immutable recovery inputs, decisions, dependency evidence, and measurements."""

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum
from types import MappingProxyType

from sentinel.domain.authority import AuthorityState
from sentinel.domain.model import ActionStep, ObservedState, PlanRevision, WorldState
from sentinel.domain.scenarios import IsolationAttempt, ScenarioSpec, ToolOutcome
from sentinel.validation import ValidationReport


class RecoveryStrategy(StrEnum):
    FULL_REPLAN = "P3"
    LOCAL_REPAIR = "P4"


class RecoveryStatus(StrEnum):
    REVISED = "revised"
    PARTIAL_PROGRESS = "partial_progress"
    NO_SOLUTION = "no_solution"
    BUDGET_EXHAUSTED = "budget_exhausted"
    VALIDATION_REJECTED = "validation_rejected"
    RETRY_LIMIT = "retry_limit"
    DECISION_LIMIT = "decision_limit"
    NO_PROGRESS = "no_progress"
    WAITED = "waited"


@dataclass(frozen=True)
class DependencyEdge:
    provider_step_id: str
    consumer_step_id: str
    requirement: str


@dataclass(frozen=True)
class CausalDependencyGraph:
    step_ids: tuple[str, ...]
    edges: tuple[DependencyEdge, ...]
    requirements: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    effects: Mapping[str, tuple[str, ...]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "requirements", MappingProxyType(dict(self.requirements)))
        object.__setattr__(self, "effects", MappingProxyType(dict(self.effects)))

    def descendants(self, step_id: str) -> tuple[str, ...]:
        children: dict[str, set[str]] = {item: set() for item in self.step_ids}
        for edge in self.edges:
            children[edge.provider_step_id].add(edge.consumer_step_id)
        found: set[str] = set()
        frontier = [step_id]
        while frontier:
            current = frontier.pop()
            for child in sorted(children.get(current, ())):
                if child not in found:
                    found.add(child)
                    frontier.append(child)
        return tuple(item for item in self.step_ids if item in found)


@dataclass(frozen=True)
class RecoverySnapshot:
    decision_id: str
    scenario: ScenarioSpec
    plan: PlanRevision
    failed_step: ActionStep | None
    failed_index: int
    outcome: ToolOutcome | None
    observed: ObservedState
    authority: AuthorityState
    sim_time: int
    isolation_history: tuple[IsolationAttempt, ...] = ()
    excluded_operations: frozenset[str] = frozenset()


@dataclass(frozen=True)
class RecoveryDecision:
    decision_id: str
    requested_strategy: RecoveryStrategy
    used_strategy: RecoveryStrategy
    status: RecoveryStatus
    reason: str
    original_plan: PlanRevision
    revised_plan: PlanRevision | None = None
    trigger_step_id: str | None = None
    trigger_outcome: ToolOutcome | None = None
    affected_step_ids: tuple[str, ...] = ()
    preserved_step_ids: tuple[str, ...] = ()
    inserted_step_ids: tuple[str, ...] = ()
    deleted_step_ids: tuple[str, ...] = ()
    replaced_steps: tuple[tuple[str, str], ...] = ()
    search_nodes: int = 0
    validation: ValidationReport | None = None
    fallback_used: bool = False
    fallback_reason: str | None = None
    computation_ns: int = 0
    dependency_graph: CausalDependencyGraph | None = None

    @property
    def accepted(self) -> bool:
        return self.status in {RecoveryStatus.REVISED, RecoveryStatus.PARTIAL_PROGRESS}


@dataclass(frozen=True)
class RecoveryExecutionRecord:
    decision_id: str
    plan_revision: int
    terminal_reason: str
    post_recovery_tool_calls: int
    simulated_duration: int
    actual_cost: int
    search_nodes: int
    computation_ns: int
    validation_status: str | None
    fallback_used: bool


def recovery_scenario_view(scenario: ScenarioSpec) -> ScenarioSpec:
    """Remove authoritative values and future schedules from a recovery-visible domain view."""
    return replace(
        scenario,
        description=f"{scenario.description} [recovery structural view]",
        initial_world=WorldState({}),
        initial_observed=ObservedState(),
        initial_authority=AuthorityState(),
        scheduled_observations=(),
        scheduled_authority=(),
        faults=(),
    )
