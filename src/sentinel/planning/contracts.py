"""Planning results, diagnostics, and raw fixture provenance."""

from dataclasses import dataclass
from enum import StrEnum

from sentinel.domain.model import PlanRevision
from sentinel.validation import ValidationReport


class PlanningStatus(StrEnum):
    SOLVED = "solved"
    UNSOLVABLE = "unsolvable"
    BUDGET_EXHAUSTED = "budget_exhausted"


class DiagnosticKind(StrEnum):
    MISSING_EVIDENCE = "missing_evidence"
    MISSING_AUTHORITY = "missing_authority"
    INVALID_CANDIDATE = "invalid_candidate"
    CURRENT_SNAPSHOT_EXHAUSTED = "current_snapshot_exhausted"
    CYCLE = "cycle"


@dataclass(frozen=True)
class PlanningDiagnostic:
    kind: DiagnosticKind
    message: str
    step_id: str | None = None
    rule_ids: tuple[str, ...] = ()
    error_codes: tuple[str, ...] = ()
    evidence: tuple[str, ...] = ()


@dataclass(frozen=True)
class DecompositionRecord:
    method_id: str
    task_name: str
    depth: int
    produced_tasks: tuple[str, ...]


@dataclass(frozen=True)
class PlanProvenance:
    source_kind: str
    artifact_id: str
    sha256: str
    schema_version: int = 1


@dataclass(frozen=True)
class PlanResult:
    planner_id: str
    status: PlanningStatus
    expanded_nodes: int
    budget: int
    qualification: str
    plan: PlanRevision | None = None
    partial_plan: PlanRevision | None = None
    diagnostics: tuple[PlanningDiagnostic, ...] = ()
    validation: ValidationReport | None = None
    decomposition_trace: tuple[DecompositionRecord, ...] = ()
    provenance: PlanProvenance | None = None
