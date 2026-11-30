"""Trace-derived metrics, diagnostics, and paired experiment analysis."""

from .ablation import AblationId, AblationPreflight, preflight_ablation
from .contracts import (
    DiagnosticResult,
    DiagnosticStatus,
    MetricResult,
    RunRecord,
)
from .diagnostics import diagnose_run
from .metrics import (
    aggregate_metrics,
    outcome_counts,
    plan_edit_distance,
    recovery_edit_counts,
    tool_calls,
    unnecessary_action_count,
)

__all__ = [
    "DiagnosticResult",
    "DiagnosticStatus",
    "MetricResult",
    "RunRecord",
    "AblationId",
    "AblationPreflight",
    "aggregate_metrics",
    "diagnose_run",
    "outcome_counts",
    "plan_edit_distance",
    "recovery_edit_counts",
    "preflight_ablation",
    "tool_calls",
    "unnecessary_action_count",
]
