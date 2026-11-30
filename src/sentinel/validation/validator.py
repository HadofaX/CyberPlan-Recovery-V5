"""Symbolic projection of a plan from delivered observations and authority evidence."""

from collections.abc import Mapping

from sentinel.domain.authority import (
    APPROVAL_TARGETS,
    AuthorityScope,
    AuthorityState,
    EscalationRequest,
)
from sentinel.domain.catalog import CATALOG, ActionId, ActionSpec
from sentinel.domain.model import (
    ActionStep,
    EntityRef,
    FactKey,
    Literal,
    ObservedState,
    PlanRevision,
)
from sentinel.domain.model import FactId as F
from sentinel.domain.scenarios import IsolationAttempt, ScenarioSpec

from .findings import PolicyFinding, StepProjection, ValidationReport, ValidationStatus
from .policies import applied_isolation_findings, evaluate_step_policies, missing_literal


def _r10(step: ActionStep, message: str, code: str, *evidence: str) -> PolicyFinding:
    return PolicyFinding(
        ValidationStatus.INVALID, message, step.step_id, ("R10",), (code,), evidence
    )


def _parameter_findings(
    step: ActionStep, spec: ActionSpec, scenario: ScenarioSpec
) -> tuple[PolicyFinding, ...]:
    findings = []
    expected = {parameter.name: parameter for parameter in spec.parameters}
    for name, parameter in expected.items():
        if name not in step.parameters:
            findings.append(_r10(step, "Missing parameter", "E2", name))
            continue
        value = step.parameters[name]
        if not parameter.accepts(value):
            findings.append(
                _r10(step, "Incorrect parameter type or value", "E2", name, type(value).__name__)
            )
        elif isinstance(value, EntityRef) and value not in scenario.entities:
            findings.append(
                _r10(step, "Parameter is outside this incident", "E2", name, value.entity_id)
            )
    for name in sorted(step.parameters.keys() - expected.keys(), key=str):
        findings.append(_r10(step, "Unexpected parameter", "E2", str(name)))
    correlation = step.approval_request_id
    if correlation is not None and (
        type(correlation) is not str
        or not correlation.strip()
        or correlation.strip() != correlation
    ):
        findings.append(_r10(step, "Invalid approval correlation", "E2", "approval_request_id"))
    if not findings and step.action_id == ActionId.REQUEST_ESCALATION:
        target, category = step.parameters["target"], step.parameters["category"]
        if APPROVAL_TARGETS.get(category) != target.kind:
            findings.append(
                _r10(
                    step,
                    "Escalation category does not match its target",
                    "E2",
                    "category",
                    target.entity_id,
                )
            )
    return tuple(findings)


def _prerequisite_findings(
    step: ActionStep,
    spec: ActionSpec,
    scenario: ScenarioSpec,
    state: ObservedState,
    ledger: AuthorityState,
    *,
    at: int,
) -> tuple[PolicyFinding, ...]:
    findings = list(evaluate_step_policies(step, spec, scenario, state, ledger, at=at))
    literals = tuple(precondition.ground(step.parameters) for precondition in spec.preconditions)
    if step.action_id == ActionId.MARK_CONTAINED:
        if not scenario.containment:
            findings.append(
                PolicyFinding(
                    ValidationStatus.INSUFFICIENT_EVIDENCE,
                    "Scenario has no containment criteria",
                    step.step_id,
                )
            )
        literals += scenario.containment
    reported = {finding.literal for finding in findings}
    for literal in dict.fromkeys(literals):
        if literal not in reported:
            finding = missing_literal(
                literal, state, reason="Precondition not established", step_id=step.step_id
            )
            if finding is not None:
                findings.append(finding)
    return tuple(findings)


def _status(findings: tuple[PolicyFinding, ...]) -> ValidationStatus:
    statuses = {finding.status for finding in findings}
    return next(
        (
            status
            for status in (
                ValidationStatus.INVALID,
                ValidationStatus.UNMET_GOALS,
                ValidationStatus.INSUFFICIENT_EVIDENCE,
            )
            if status in statuses
        ),
        ValidationStatus.VALID,
    )


def project_step(
    step: ActionStep,
    scenario: ScenarioSpec,
    observed: ObservedState,
    authority: AuthorityState,
    *,
    at: int = 0,
    catalog: Mapping[str, ActionSpec] = CATALOG,
) -> StepProjection:
    """Check and project one step without evaluating terminal goals or mutating inputs."""
    scenario.check_observed(observed, at=at)
    scenario.check_authority(authority, at=at)
    spec = catalog.get(step.action_id) if isinstance(step.action_id, str) else None
    if spec is None:
        unknown = (
            step.action_id if isinstance(step.action_id, str) else type(step.action_id).__name__
        )
        return StepProjection(
            step, observed, authority, (_r10(step, "Unknown action", "E1", unknown),)
        )
    if spec.action_id != step.action_id:
        raise ValueError("Catalog key does not match the action specification")
    findings = _parameter_findings(step, spec, scenario)
    if not findings:
        findings = _prerequisite_findings(step, spec, scenario, observed, authority, at=at)
    if findings:
        return StepProjection(step, observed, authority, findings)

    projected_authority = authority
    if step.action_id == ActionId.REQUEST_ESCALATION:
        request = EscalationRequest(
            step.parameters["request_id"],
            AuthorityScope(
                scenario.incident_id,
                step.parameters["target"],
                step.parameters["category"],
            ),
            at,
        )
        try:
            projected_authority = authority.with_request(request)
        except ValueError:
            finding = _r10(
                step, "Escalation request ID is already in use", "E2", request.request_id
            )
            return StepProjection(step, observed, authority, (finding,))
    projected = observed.project(spec.effects(step.parameters), step_id=step.step_id, at=at)
    return StepProjection(step, projected, projected_authority)


def validate_plan(
    plan: PlanRevision,
    scenario: ScenarioSpec,
    observed: ObservedState | None = None,
    *,
    authority: AuthorityState | None = None,
    at: int = 0,
    isolation_history: tuple[IsolationAttempt, ...] = (),
    catalog: Mapping[str, ActionSpec] = CATALOG,
) -> ValidationReport:
    """Validate at a fixed snapshot time. No scheduled input is delivered by this function."""
    if at < 0:
        raise ValueError("Validation snapshot time cannot be negative")
    state = scenario.initial_observed if observed is None else observed
    ledger = scenario.initial_authority if authority is None else authority
    scenario.check_observed(state, at=at)
    scenario.check_authority(ledger, at=at)
    history = tuple(isolation_history)
    if any(attempt.host not in scenario.entities for attempt in history):
        raise ValueError("Isolation history is outside this incident")

    applied_steps = []
    invariant_findings = applied_isolation_findings(scenario, history)
    findings: tuple[PolicyFinding, ...] = ()
    blocked_step_id = None

    for step in plan.steps if not invariant_findings else ():
        projection = project_step(step, scenario, state, ledger, at=at, catalog=catalog)
        findings = projection.findings
        if findings:
            blocked_step_id = step.step_id
            break
        state = projection.state
        ledger = projection.authority
        applied_steps.append(step.step_id)

    goals_evaluated = not findings and not invariant_findings
    if goals_evaluated:
        logged = Literal(FactKey(F.INCIDENT_LOGGED))
        goals = tuple(dict.fromkeys((*scenario.goals, logged)))
        findings = tuple(
            finding
            for literal in goals
            if (
                finding := missing_literal(
                    literal,
                    state,
                    reason="Goal not established",
                    goal=True,
                    rule_id="R8" if literal == logged else None,
                )
            )
            is not None
        )

    findings = (*invariant_findings, *findings)
    return ValidationReport(
        plan.plan_id,
        plan.revision,
        scenario.scenario_id,
        scenario.version,
        _status(findings),
        state,
        ledger,
        tuple(applied_steps),
        blocked_step_id,
        goals_evaluated,
        findings,
        history,
    )
