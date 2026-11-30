"""Execution statuses, immutable results, and recovery notification hooks."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType
from typing import Protocol

from sentinel.domain.authority import AuthorityState
from sentinel.domain.model import ActionStep, ObservedState, PlanRevision, WorldState
from sentinel.domain.scenarios import IsolationAttempt, ScenarioSpec, ToolOutcome
from sentinel.recovery import RecoveryDecision, RecoveryExecutionRecord


class ConfigurationId(StrEnum):
    RAW = "P0"
    STRIPS = "P1"
    HTN = "P2"
    FULL_REPLAN = "P3"
    LOCAL_REPAIR = "P4"


class ExecutionStatus(StrEnum):
    COMPLETED = "completed"
    BLOCKED = "blocked"
    GATE_REJECTED = "gate_rejected"
    PLAN_EXHAUSTED = "plan_exhausted"
    RECOVERY_EXHAUSTED = "recovery_exhausted"
    UNRECOVERABLE = "unrecoverable"


@dataclass(frozen=True)
class TraceEvent:
    schema_version: int
    run_id: str
    seq: int
    event_type: str
    sim_time: int
    payload: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "payload", MappingProxyType(dict(self.payload)))


@dataclass(frozen=True)
class RecoveryContext:
    run_id: str
    scenario: ScenarioSpec
    plan: PlanRevision
    step: ActionStep
    sim_time: int
    outcome: ToolOutcome | None
    observed: ObservedState
    authority: AuthorityState
    trace_event: TraceEvent


class RecoveryHook(Protocol):
    def __call__(self, context: RecoveryContext) -> None:
        """Observe a recovery trigger independently of built-in P3/P4 strategies."""


@dataclass(frozen=True)
class ExecutionResult:
    run_id: str
    configuration: ConfigurationId
    status: ExecutionStatus
    final_world: WorldState
    final_observed: ObservedState
    final_authority: AuthorityState
    events: tuple[TraceEvent, ...]
    scheduled_fault_ids: tuple[str, ...]
    encountered_fault_ids: tuple[str, ...]
    isolation_history: tuple[IsolationAttempt, ...]
    goal_achieved: bool
    observed_goal_confirmed: bool
    attempted_policy_compliant: bool
    applied_policy_compliant: bool
    total_cost: int
    simulated_duration: int
    measured_wall_ns: int | None = None
    recovery_decisions: tuple[RecoveryDecision, ...] = ()
    plan_revisions: tuple[PlanRevision, ...] = ()
    recovery_records: tuple[RecoveryExecutionRecord, ...] = ()
    post_recovery_tool_calls: int = 0
    additional_tool_calls: int | None = None
    recovery_search_nodes: int = 0
    recovery_computation_ns: int = 0
    fallback_count: int = 0
