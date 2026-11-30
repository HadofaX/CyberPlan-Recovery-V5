"""Shared outcomes for independent rules and symbolic validation."""

from dataclasses import dataclass
from enum import StrEnum

from sentinel.domain.authority import AuthorityState
from sentinel.domain.model import ActionStep, Literal, ObservedState, TruthValue
from sentinel.domain.scenarios import IsolationAttempt


class ValidationStatus(StrEnum):
    VALID = "valid"
    INVALID = "invalid"
    UNMET_GOALS = "unmet_goals"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"


@dataclass(frozen=True)
class PolicyFinding:
    status: ValidationStatus
    reason: str
    step_id: str | None = None
    rule_ids: tuple[str, ...] = ()
    error_codes: tuple[str, ...] = ()
    evidence: tuple[str, ...] = ()
    literal: Literal | None = None
    observed: TruthValue | None = None


@dataclass(frozen=True)
class ValidationReport:
    plan_id: str
    plan_revision: int
    scenario_id: str
    scenario_version: int
    status: ValidationStatus
    projected_state: ObservedState
    projected_authority: AuthorityState
    applied_step_ids: tuple[str, ...]
    blocked_step_id: str | None
    goals_evaluated: bool
    findings: tuple[PolicyFinding, ...]
    isolation_history: tuple[IsolationAttempt, ...] = ()

    @property
    def applied_isolations(self) -> tuple[IsolationAttempt, ...]:
        return tuple(attempt for attempt in self.isolation_history if attempt.applied)

    @property
    def rejected_isolations(self) -> tuple[IsolationAttempt, ...]:
        return tuple(attempt for attempt in self.isolation_history if not attempt.applied)


@dataclass(frozen=True)
class StepProjection:
    step: ActionStep
    state: ObservedState
    authority: AuthorityState
    findings: tuple[PolicyFinding, ...] = ()

    @property
    def applicable(self) -> bool:
        return not self.findings
