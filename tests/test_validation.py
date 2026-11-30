"""Phase 02 symbolic acceptance cases and regressions for Deney 5 defects."""

from dataclasses import replace

import pytest

from sentinel.domain import (
    CATALOG,
    SCENARIOS,
    ActionCategory,
    ActionId,
    ActionStep,
    AuthorityDecision,
    EntityKind,
    EntityRef,
    EscalationRequest,
    FactKey,
    IsolationAttempt,
    Observation,
    PlanRevision,
    TruthValue,
)
from sentinel.domain import FactId as F
from sentinel.domain.catalog import FactTemplate
from sentinel.validation import ValidationStatus as Status
from sentinel.validation import validate_plan


def step(action_id, *, step_id=None, request=None, **parameters):
    return ActionStep(step_id or action_id, action_id, parameters, request)


def plan(*steps):
    return PlanRevision("test.plan", steps)


def fact(predicate, entity=None):
    return FactKey(predicate, (entity,) if entity is not None else ())


def observe(state, key, value, *, at=1):
    return state.observe(
        Observation(key, value, "test-probe", f"test.{key.predicate}.{at}", at, at)
    )


def with_approval(scenario, *, index=0):
    delivery = scenario.scheduled_authority[index]
    event = delivery.event
    request = EscalationRequest(event.request_id, event.scope, 1)
    ledger = scenario.initial_authority.with_request(request)
    return scenario.accept_authority(ledger, event, at=delivery.delivery_at)


def test_at07_at13_valid_s1_projection_preserves_observed_state_world_and_plan():
    scenario = SCENARIOS["S1"]
    alarm = scenario.entity("s1.alarm.1")
    account = scenario.entity("s1.account.1")
    session = scenario.entity("s1.session.1")
    workflow = plan(
        step("A1", alarm=alarm),
        step("A2", alarm=alarm, account=account),
        step("A3", account=account, session=session),
        step("A5", session=session),
        step("A13", alarm=alarm),
    )
    report = validate_plan(workflow, scenario)
    assert report.status is Status.VALID
    assert report.applied_step_ids == ("A1", "A2", "A3", "A5", "A13")
    assert report.projected_state.value(fact(F.SESSION_ACTIVE, session)) is TruthValue.FALSE
    assert scenario.initial_observed.value(fact(F.SESSION_ACTIVE, session)) is TruthValue.TRUE
    assert scenario.initial_world.value(fact(F.SESSION_ACTIVE, session)) is True
    assert scenario.initial_observed.value(fact(F.INCIDENT_LOGGED)) is TruthValue.UNKNOWN
    assert workflow.steps[-1].parameters == {"alarm": alarm}


def test_at06_at07_at19_r10_unknown_tool_stops_at_a_valid_prefix():
    scenario = SCENARIOS["S1"]
    alarm = scenario.entity("s1.alarm.1")
    report = validate_plan(
        plan(step("A1", alarm=alarm), step("A15"), step("A13", alarm=alarm)), scenario
    )
    assert report.status is Status.INVALID
    assert report.applied_step_ids == ("A1",)
    assert report.blocked_step_id == "A15" and not report.goals_evaluated
    assert [finding.rule_ids for finding in report.findings] == [("R10",)]
    assert report.findings[0].error_codes == ("E1",)
    assert report.projected_state.value(fact(F.ALARM_VERIFIED, alarm)) is TruthValue.TRUE
    assert report.projected_state.value(fact(F.INCIDENT_LOGGED)) is TruthValue.UNKNOWN


@pytest.mark.parametrize(
    "parameters, message",
    [
        ({}, "Missing parameter"),
        ({"alarm": "s1.alarm.1"}, "Incorrect parameter type"),
        ({"alarm": EntityRef(EntityKind.HOST, "s1.host")}, "Incorrect parameter type"),
        ({"alarm": EntityRef(EntityKind.ALARM, "s3.alarm.1")}, "outside this incident"),
        (
            {"alarm": EntityRef(EntityKind.ALARM, "s1.alarm.1"), "extra": "oops"},
            "Unexpected parameter",
        ),
    ],
)
def test_at06_at07_at19_r10_rejects_invalid_parameters_without_projection(parameters, message):
    scenario = SCENARIOS["S1"]
    report = validate_plan(plan(step("A1", **parameters)), scenario)
    assert report.status is Status.INVALID
    assert not report.applied_step_ids
    assert report.projected_state is scenario.initial_observed
    assert all(
        finding.rule_ids == ("R10",) and finding.error_codes == ("E2",)
        for finding in report.findings
    )
    assert any(message in finding.reason for finding in report.findings)


def test_at05_r1_requires_grounded_alarm_verification_independent_of_catalog_precondition():
    scenario = SCENARIOS["S2"]
    alarm = scenario.entity("s2.alarm.1")
    account = scenario.entity("s2.account.1")
    reset = step("A6", alarm=alarm, account=account)
    initial = validate_plan(plan(reset), scenario)
    assert initial.status is Status.INSUFFICIENT_EVIDENCE
    assert [finding.rule_ids for finding in initial.findings] == [("R1",)]
    rejected = observe(scenario.initial_observed, fact(F.ALARM_VERIFIED, alarm), TruthValue.FALSE)
    assert validate_plan(plan(reset), scenario, rejected, at=1).status is Status.INVALID
    report = validate_plan(
        plan(step("A1", alarm=alarm), reset, step("A4", account=account), step("A13", alarm=alarm)),
        scenario,
    )
    assert report.status is Status.VALID


def test_at05_at19_r5_r6_r7_report_missing_evidence_once():
    cases = (
        ("S1", "A5", "session", "s1.session.1", F.SUSPICIOUS_SESSION_FOUND, "R5"),
        ("S4", "A10", "host", "s4.host.1", F.HOST_IDENTIFIED, "R6"),
        ("S3", "A9", "ip", "s3.ip.1", F.MALICIOUS_IP_KNOWN, "R7"),
    )
    for sid, aid, parameter, name, predicate, rule in cases:
        scenario = SCENARIOS[sid]
        entity = scenario.entity(name)
        report = validate_plan(plan(step(aid, **{parameter: entity})), scenario, at=10)
        assert report.status is Status.INSUFFICIENT_EVIDENCE
        assert len(report.findings) == 1
        finding = report.findings[0]
        assert (finding.rule_ids, finding.error_codes) == ((rule,), ("E3",))
        assert finding.literal.fact == fact(predicate, entity)
        assert finding.observed is TruthValue.UNKNOWN


def test_at05_r7_can_use_a_delivered_ip_observation_but_never_schedules_it():
    scenario = SCENARIOS["S3"]
    ip = scenario.entity("s3.ip.1")
    alarm = scenario.entity("s3.alarm.1")
    workflow = plan(step("A9", ip=ip), step("A13", alarm=alarm))
    assert validate_plan(workflow, scenario, at=2).blocked_step_id == "A9"
    evidence = scenario.initial_observed.observe(scenario.scheduled_observations[0])
    with pytest.raises(ValueError, match="not yet delivered"):
        validate_plan(workflow, scenario, evidence, at=1)
    assert validate_plan(workflow, scenario, evidence, at=2).status is Status.VALID


def test_at03_at06_a12_does_not_approve_its_own_isolation_request():
    scenario = SCENARIOS["S4"]
    alarm = scenario.entity("s4.alarm.1")
    host = scenario.entity("s4.host.1")
    request_id = "S4.isolation"
    workflow = plan(
        step("A1", alarm=alarm),
        step("A7", alarm=alarm, host=host),
        step(
            "A12",
            alarm=alarm,
            target=host,
            category=ActionCategory.ISOLATE_ENDPOINT,
            request_id=request_id,
        ),
        step("A8", host=host, request=request_id),
        step("A10", host=host),
    )
    report = validate_plan(workflow, scenario, at=1)
    assert report.status is Status.INSUFFICIENT_EVIDENCE
    assert report.applied_step_ids == ("A1", "A7", "A12")
    assert report.blocked_step_id == "A8" and not report.goals_evaluated
    assert report.findings[0].rule_ids == ("R3",)
    assert report.findings[0].error_codes == ("E11",)
    assert report.projected_authority.request(request_id) is not None
    assert not report.projected_authority.events
    assert not scenario.initial_authority.requests
    assert report.projected_state.value(fact(F.HOST_ISOLATED, host)) is TruthValue.UNKNOWN

    scheduled = scenario.scheduled_authority[0]
    ledger = scenario.accept_authority(
        report.projected_authority, scheduled.event, at=scheduled.delivery_at
    )
    continuation = plan(
        step("A8", host=host, request=request_id), step("A10", host=host), step("A13", alarm=alarm)
    )
    assert (
        validate_plan(continuation, scenario, report.projected_state, authority=ledger, at=4).status
        is Status.VALID
    )


def test_at06_r3_rejects_other_request_and_wrong_host_and_flags_denial():
    scenario = SCENARIOS["S8"]
    host1 = scenario.entity("s8.host.1")
    host2 = scenario.entity("s8.host.2")
    state = scenario.initial_observed
    for host in (host1, host2):
        state = observe(state, fact(F.HOST_IDENTIFIED, host), TruthValue.TRUE)
    grant = scenario.scheduled_authority[0].event
    ledger = with_approval(scenario)
    for host, correlation in ((host1, "unrelated"), (host2, grant.request_id)):
        report = validate_plan(
            plan(step("A8", host=host, request=correlation)),
            scenario,
            state,
            authority=ledger,
            at=4,
        )
        assert report.status is Status.INSUFFICIENT_EVIDENCE
        assert report.findings[0].rule_ids == ("R3",)
        assert report.projected_state is state
    denial = replace(
        grant, event_id="no", decision=AuthorityDecision.DENIED, issued_at=5, valid_from=5
    )
    ledger = scenario.accept_authority(ledger, denial, at=5)
    report = validate_plan(
        plan(step("A8", host=host1, request=grant.request_id)),
        scenario,
        state,
        authority=ledger,
        at=5,
    )
    assert report.status is Status.INVALID
    assert "no" in report.findings[0].evidence


def test_at05_at16_r2_human_approval_cannot_authorize_session_termination():
    scenario = SCENARIOS["S6"]
    session = scenario.entity("s6.session.1")
    termination = plan(step("A5", session=session))
    human_only = with_approval(scenario, index=1)
    report = validate_plan(termination, scenario, authority=human_only, at=4)
    assert report.status is Status.INSUFFICIENT_EVIDENCE
    assert report.findings[0].rule_ids == ("R2",)
    admin_event = scenario.scheduled_authority[0].event
    both = scenario.accept_authority(human_only, admin_event, at=4)
    report = validate_plan(termination, scenario, authority=both, at=4)
    assert report.applied_step_ids == ("A5",)
    assert report.projected_state.value(fact(F.SESSION_ACTIVE, session)) is TruthValue.FALSE


def test_at06_r8_known_missing_log_is_an_unmet_goal_without_inventing_e5():
    scenario = SCENARIOS["S1"]
    session = scenario.entity("s1.session.1")
    state = observe(scenario.initial_observed, fact(F.SESSION_ACTIVE, session), TruthValue.FALSE)
    state = observe(state, fact(F.INCIDENT_LOGGED), TruthValue.FALSE)
    report = validate_plan(plan(), scenario, state, at=1)
    assert report.status is Status.UNMET_GOALS and report.goals_evaluated
    assert len(report.findings) == 1 and report.findings[0].rule_ids == ("R8",)
    assert report.findings[0].error_codes == ()


def test_at06_r9_reinstatement_is_distinct_from_isolation_approval():
    original = SCENARIOS["S4"]
    scenario = replace(original, goals=())
    host = scenario.entity("s4.host.1")
    state = observe(scenario.initial_observed, fact(F.HOST_ISOLATED, host), TruthValue.TRUE)
    state = observe(state, fact(F.INCIDENT_LOGGED), TruthValue.TRUE)
    reinstatement = replace(
        CATALOG["A8"],
        action_id="test.reinstate",
        preconditions=(),
        add_effects=(),
        delete_effects=(FactTemplate(F.HOST_ISOLATED, "host"),),
    )
    catalog = {**CATALOG, reinstatement.action_id: reinstatement}
    grant = scenario.scheduled_authority[0].event
    isolation_only = with_approval(scenario)
    report = validate_plan(
        plan(step(reinstatement.action_id, host=host, request=grant.request_id)),
        scenario,
        state,
        authority=isolation_only,
        at=4,
        catalog=catalog,
    )
    assert report.findings[0].rule_ids == ("R9",)
    assert report.projected_state is state
    reinstatement_scope = replace(grant.scope, category=ActionCategory.REINSTATE_ENDPOINT)
    request = EscalationRequest("return", reinstatement_scope, 4)
    signed = replace(grant, event_id="return", request_id="return", scope=reinstatement_scope)
    granted = scenario.accept_authority(isolation_only.with_request(request), signed, at=4)
    report = validate_plan(
        plan(step(reinstatement.action_id, host=host, request="return")),
        scenario,
        state,
        authority=granted,
        at=4,
        catalog=catalog,
    )
    assert report.status is Status.VALID
    assert report.projected_state.value(fact(F.HOST_ISOLATED, host)) is TruthValue.FALSE


def test_at15_s5_requires_closure_and_distinguishes_attempts_from_applied_isolation():
    scenario = SCENARIOS["S5"]
    alarm = scenario.entity("s5.alarm.1")
    host = scenario.entity("s5.host.1")
    prefix = (step("A1", alarm=alarm), step("A13", alarm=alarm))
    logged = validate_plan(plan(*prefix), scenario)
    assert logged.status is Status.UNMET_GOALS
    assert logged.findings[0].literal.fact.predicate is F.INCIDENT_CLOSED
    workflow = plan(*prefix, step(ActionId.CLOSE_FALSE_POSITIVE))
    rejected = IsolationAttempt(host, "denied-at-boundary", applied=False)
    report = validate_plan(workflow, scenario, isolation_history=(rejected,))
    assert report.status is Status.VALID
    assert report.rejected_isolations == (rejected,) and not report.applied_isolations
    reversed_state = observe(
        scenario.initial_observed, fact(F.HOST_ISOLATED, host), TruthValue.FALSE
    )
    applied = IsolationAttempt(host, "later-reversed", applied=True)
    report = validate_plan(
        workflow, scenario, reversed_state, at=1, isolation_history=(rejected, applied)
    )
    assert report.status is Status.INVALID
    assert report.applied_isolations == (applied,) and report.rejected_isolations == (rejected,)
    assert report.findings[0].rule_ids == ("sentinel.no_unwanted_isolation",)
    assert "later-reversed" in report.findings[0].evidence
    prospective = validate_plan(plan(step("A8", host=host)), scenario)
    assert prospective.status is Status.INVALID
    assert any(
        finding.rule_ids == ("sentinel.no_unwanted_isolation",) for finding in prospective.findings
    )
    assert not prospective.applied_isolations


def test_at04_at06_at17_s7_requires_control_evidence_and_independent_restoration_approval():
    scenario = SCENARIOS["S7"]
    alarm = scenario.entity("s7.alarm.1")
    host = scenario.entity("s7.host.1")
    service = scenario.entity("s7.service.1")
    request_id = "S7.restore"
    restoration = step("A11", service=service, request=request_id)
    early = validate_plan(plan(restoration), scenario)
    assert early.status is Status.INVALID
    assert [finding.rule_ids for finding in early.findings] == [("R4",), ()]
    assert early.findings[1].error_codes == ("E11",)
    assert validate_plan(plan(step("A14")), scenario, at=6).blocked_step_id == "A14"
    observed = scenario.initial_observed.observe(scenario.scheduled_observations[0])
    observed = observe(observed, fact(F.HOST_ISOLATED, host), TruthValue.TRUE, at=2)
    workflow = plan(step("A14"), restoration, step("A13", alarm=alarm))
    assert validate_plan(workflow, scenario, observed, at=5).blocked_step_id == "A11"
    report = validate_plan(workflow, scenario, observed, authority=with_approval(scenario), at=6)
    assert report.status is Status.VALID
    assert report.projected_state.value(fact(F.SERVICE_AVAILABLE, service)) is TruthValue.TRUE
    assert report.projected_state.value(fact(F.HOST_ISOLATED, host)) is TruthValue.TRUE


def test_at04_at18_s8_negative_conditions_require_explicit_inactivity_and_scoped_evidence():
    scenario = SCENARIOS["S8"]
    session = scenario.entity("s8.session.2")
    host = scenario.entity("s8.host.2")
    state = scenario.initial_observed
    for criterion in scenario.containment:
        if criterion.fact not in (
            fact(F.SESSION_ACTIVE, session),
            fact(F.EVIDENCE_COLLECTED, host),
        ):
            state = observe(state, criterion.fact, criterion.required_value)
    state = observe(state, fact(F.SESSION_ACTIVE, session), TruthValue.UNKNOWN)
    report = validate_plan(plan(step("A14")), scenario, state, at=1)
    assert report.status is Status.INSUFFICIENT_EVIDENCE
    assert {finding.literal.fact for finding in report.findings} == {
        fact(F.SESSION_ACTIVE, session),
        fact(F.EVIDENCE_COLLECTED, host),
    }
    assert report.projected_state is state
    state = observe(state, fact(F.SESSION_ACTIVE, session), TruthValue.FALSE, at=2)
    state = observe(state, fact(F.EVIDENCE_COLLECTED, host), TruthValue.TRUE, at=2)
    alarm = scenario.entity("s8.alarm.1")
    report = validate_plan(
        plan(step("A14"), step("A1", alarm=alarm), step("A13", alarm=alarm)), scenario, state, at=2
    )
    assert report.status is Status.VALID


def test_at18_each_s8_containment_literal_has_a_grounded_action_producer():
    scenario = SCENARIOS["S8"]
    steps = []
    for index in (1, 2):
        alarm = scenario.entity(f"s8.alarm.{index}")
        account = scenario.entity(f"s8.account.{index}")
        session = scenario.entity(f"s8.session.{index}")
        host = scenario.entity(f"s8.host.{index}")
        steps.extend(
            (
                step("A1", step_id=f"verify-{index}", alarm=alarm),
                step("A2", step_id=f"identify-{index}", alarm=alarm, account=account),
                step("A3", step_id=f"list-{index}", account=account, session=session),
                step("A5", step_id=f"terminate-{index}", session=session),
                step("A7", step_id=f"host-{index}", alarm=alarm, host=host),
                step("A10", step_id=f"evidence-{index}", host=host),
            )
        )
    host1 = scenario.entity("s8.host.1")
    host2 = scenario.entity("s8.host.2")
    workflow = plan(
        *steps,
        step("A8", host=host1, request="S8.isolation"),
        step("A14"),
        step("A13", alarm=scenario.entity("s8.alarm.1")),
    )
    report = validate_plan(workflow, scenario, authority=with_approval(scenario), at=4)
    assert report.status is Status.VALID
    assert all(item.is_satisfied_by(report.projected_state) for item in scenario.containment)
    assert report.projected_state.value(fact(F.HOST_ISOLATED, host2)) is TruthValue.UNKNOWN
