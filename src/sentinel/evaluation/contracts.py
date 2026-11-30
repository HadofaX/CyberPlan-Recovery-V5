"""Trace-derived run, metric, and diagnostic records."""

from dataclasses import dataclass
from enum import StrEnum

from sentinel.domain.model import PlanRevision
from sentinel.execution import ExecutionResult


@dataclass(frozen=True)
class RunRecord:
    run_id: str
    grid: str
    scenario_id: str
    configuration: str
    repeat: int
    seed: int
    pair_id: str
    deterministic_repetition: bool
    plan_source_kind: str
    provenance_sha256: str | None
    plan_acquired: bool
    acquisition_issues: tuple[str, ...]
    initial_plan: PlanRevision | None
    planning_status: str | None
    plan_valid: bool | None
    precondition_violation: bool | None
    hallucination: bool | None
    unnecessary_actions: int | None
    total_plan_actions: int | None
    execution: ExecutionResult | None
    components: tuple[str, ...] = ()
    preflight_status: str | None = None
    baseline_run_id: str | None = None
    baseline_tool_calls: int | None = None
    baseline_cost: int | None = None
    edit_distance: int | None = None
    edit_distance_denominator: int | None = None


@dataclass(frozen=True)
class MetricResult:
    metric_id: str
    scope: str
    unit: str
    value: float | None
    numerator: float | None
    denominator: float | None
    population: str
    availability_reason: str | None = None
    protocol_version: str = "sentinel.metrics.v1"


class DiagnosticStatus(StrEnum):
    DETECTED = "detected"
    NOT_DETECTED = "not_detected"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class DiagnosticResult:
    run_id: str
    code: str
    status: DiagnosticStatus
    explanation: str
    evidence: tuple[str, ...] = ()
