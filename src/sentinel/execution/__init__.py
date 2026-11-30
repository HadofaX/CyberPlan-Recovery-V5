"""Deterministic synthetic execution, external events, faults, and JSONL traces."""

from .contracts import (
    ConfigurationId,
    ExecutionResult,
    ExecutionStatus,
    RecoveryContext,
    RecoveryHook,
    TraceEvent,
)
from .simulator import execute_plan
from .trace import trace_jsonl

__all__ = [
    "ConfigurationId",
    "ExecutionResult",
    "ExecutionStatus",
    "RecoveryContext",
    "RecoveryHook",
    "TraceEvent",
    "execute_plan",
    "trace_jsonl",
]
