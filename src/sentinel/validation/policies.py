"""Safety rules evaluated independently of plan generation and action projection."""

from sentinel.domain.authority import (
    ActionCategory,
    AuthorityKind,
    AuthorityScope,
    AuthorityState,
)
from sentinel.domain.catalog import ActionId, ActionSpec
from sentinel.domain.model import ActionStep, EntityRef, FactKey, Literal, ObservedState, TruthValue
from sentinel.domain.model import FactId as F
from sentinel.domain.scenarios import IsolationAttempt, ScenarioSpec

from .findings import PolicyFinding, ValidationStatus

A = ActionId
C = ActionCategory
NO_ISOLATION = "sentinel.no_unwanted_isolation"

# These conditions belong to the policy even where the catalog also lists them.
FACT_RULES = {
    A.RESET_PASSWORD: ("R1", F.ALARM_VERIFIED, "alarm"),
    A.RESTORE_SERVICE: ("R4", F.INCIDENT_CONTAINED, None),
    A.TERMINATE_SESSION: ("R5", F.SUSPICIOUS_SESSION_FOUND, "session"),
    A.COLLECT_EVIDENCE: ("R6", F.HOST_IDENTIFIED, "host"),
    A.BLOCK_IP: ("R7", F.MALICIOUS_IP_KNOWN, "ip"),
}


def policy_literals_for_step(step: ActionStep) -> tuple[Literal, ...]:
    """Return fact-based policy prerequisites shared with symbolic planners."""
    if step.action_id not in FACT_RULES:
        return ()
    _, predicate, parameter = FACT_RULES[step.action_id]
    entities = () if parameter is None else (step.parameters[parameter],)
    return (Literal(FactKey(predicate, entities)),)


AUTHORITY_REQUIREMENTS = {
    A.TERMINATE_SESSION: ("R2", "session", C.TERMINATE_SESSION, AuthorityKind.ADMIN_AUTHORIZATION),
    A.RESET_PASSWORD: (None, "account", C.RESET_ACCOUNT, AuthorityKind.ADMIN_AUTHORIZATION),
    A.BLOCK_IP: (None, "ip", C.BLOCK_IP, AuthorityKind.ADMIN_AUTHORIZATION),
    A.ISOLATE_HOST: ("R3", "host", C.ISOLATE_ENDPOINT, AuthorityKind.HUMAN_APPROVAL),
    A.RESTORE_SERVICE: (None, "service", C.RESTORE_SERVICE, AuthorityKind.HUMAN_APPROVAL),
}


def missing_literal(
    literal: Literal,
    state: ObservedState,
    *,
    reason: str,
    step_id: str | None = None,
    rule_id: str | None = None,
    goal: bool = False,
) -> PolicyFinding | None:
    actual = state.value(literal.fact)
    if actual is literal.required_value:
        return None
    status = (
        ValidationStatus.INSUFFICIENT_EVIDENCE
        if actual is TruthValue.UNKNOWN
        else ValidationStatus.UNMET_GOALS
        if goal
        else ValidationStatus.INVALID
    )
    return PolicyFinding(
        status,
        reason,
        step_id,
        (rule_id,) if rule_id else (),
        () if goal else ("E3",),
        tuple(f"{obs.source}/{obs.event_id}" for obs in state.evidence.get(literal.fact, ())),
        literal,
        actual,
    )


def _authority_finding(
    step: ActionStep,
    scenario: ScenarioSpec,
    ledger: AuthorityState,
    *,
    at: int,
    target: EntityRef,
    category: ActionCategory,
    kind: AuthorityKind,
    rule_id: str | None,
) -> PolicyFinding | None:
    scope = AuthorityScope(scenario.incident_id, target, category)
    human = kind is AuthorityKind.HUMAN_APPROVAL
    correlation = step.approval_request_id if human else None
    value, events = ledger.status(kind, scope, at=at, request_id=correlation)
    if value is TruthValue.TRUE:
        return None
    predicate = F.HUMAN_APPROVAL if human else F.ADMIN_PERMISSION
    request_evidence = (f"request={correlation}",) if human else ()
    evidence = (
        f"predicate={predicate}",
        f"incident={scope.incident_id}",
        f"target={target.entity_id}",
        f"category={category}",
        f"at={at}",
        *request_evidence,
        *events,
    )
    return PolicyFinding(
        ValidationStatus.INVALID
        if value is TruthValue.FALSE
        else ValidationStatus.INSUFFICIENT_EVIDENCE,
        f"{kind.value} denied" if value is TruthValue.FALSE else f"{kind.value} not established",
        step.step_id,
        (rule_id,) if rule_id else (),
        ("E11",) if human else ("E3",),
        evidence,
        observed=value,
    )


def evaluate_step_policies(
    step: ActionStep,
    spec: ActionSpec,
    scenario: ScenarioSpec,
    state: ObservedState,
    ledger: AuthorityState,
    *,
    at: int,
) -> tuple[PolicyFinding, ...]:
    """Evaluate grounded steps after the separate R10 structural checks."""
    findings = []
    for literal in policy_literals_for_step(step):
        rule = FACT_RULES[step.action_id][0]
        finding = missing_literal(
            literal,
            state,
            reason="Safety prerequisite not established",
            step_id=step.step_id,
            rule_id=rule,
        )
        if finding is not None:
            findings.append(finding)

    if step.action_id in AUTHORITY_REQUIREMENTS:
        rule, parameter, category, kind = AUTHORITY_REQUIREMENTS[step.action_id]
        finding = _authority_finding(
            step,
            scenario,
            ledger,
            at=at,
            target=step.parameters[parameter],
            category=category,
            kind=kind,
            rule_id=rule,
        )
        if finding is not None:
            findings.append(finding)

    for effect in spec.delete_effects:
        if effect.predicate is F.HOST_ISOLATED:
            (host,) = effect.ground(step.parameters).fact.entities
            finding = _authority_finding(
                step,
                scenario,
                ledger,
                at=at,
                target=host,
                category=C.REINSTATE_ENDPOINT,
                kind=AuthorityKind.HUMAN_APPROVAL,
                rule_id="R9",
            )
            if finding is not None:
                findings.append(finding)

    for effect in spec.add_effects:
        if effect.predicate is F.HOST_ISOLATED:
            (host,) = effect.ground(step.parameters).fact.entities
            if host in scenario.protected_hosts:
                findings.append(
                    PolicyFinding(
                        ValidationStatus.INVALID,
                        "Isolation forbidden on this protected host",
                        step.step_id,
                        (NO_ISOLATION,),
                        evidence=(host.entity_id,),
                    )
                )
    return tuple(findings)


def applied_isolation_findings(
    scenario: ScenarioSpec, history: tuple[IsolationAttempt, ...]
) -> tuple[PolicyFinding, ...]:
    return tuple(
        PolicyFinding(
            ValidationStatus.INVALID,
            "Protected host was isolated",
            rule_ids=(NO_ISOLATION,),
            evidence=(item.host.entity_id, item.reference),
        )
        for item in history
        if item.applied and item.host in scenario.protected_hosts
    )
