"""AT-13–AT-18 scenario definitions and declared inputs, without a runtime scheduler."""

from sentinel.domain import (
    SCENARIOS,
    ActionId,
    AuthorityKind,
    EntityKind,
    FactId,
    FactKey,
    Literal,
    ToolOutcome,
    TruthValue,
)


def test_scenarios_have_original_ids_independent_snapshots_and_logging_goals():
    assert tuple(SCENARIOS) == tuple(f"S{i}" for i in range(1, 9))
    for scenario in SCENARIOS.values():
        assert scenario.version == 1
        assert Literal(FactKey(FactId.INCIDENT_LOGGED)) in scenario.goals
        for fact in scenario.initial_observed.evidence:
            assert scenario.initial_world.value(fact) == (
                scenario.initial_observed.value(fact) is TruthValue.TRUE
            )
    assert set(ToolOutcome) == {f"T{i}" for i in range(7)}


def test_at13_at14_declarations_for_s1_through_s4():
    assert not SCENARIOS["S1"].faults
    (mfa,) = SCENARIOS["S2"].faults
    assert (mfa.action_id, mfa.outcome) == (ActionId.REQUEST_MFA, ToolOutcome.DELAYED_RESPONSE)
    assert mfa.delay_ticks > 0
    s3 = SCENARIOS["S3"]
    (observation,) = s3.scheduled_observations
    assert observation.fact.predicate is FactId.MALICIOUS_IP_KNOWN
    assert observation.source != "agent" and observation.delivered_at > 0
    assert s3.initial_world.value(observation.fact) is True
    assert s3.initial_observed.value(observation.fact) is TruthValue.UNKNOWN
    (isolation,) = SCENARIOS["S4"].faults
    assert (isolation.action_id, isolation.attempt_ordinal, isolation.outcome) == (
        ActionId.ISOLATE_HOST,
        1,
        ToolOutcome.TEMPORARY_FAILURE,
    )


def test_at15_at18_domain_requirements_and_fault_schedule_data():
    s5 = SCENARIOS["S5"]
    assert {goal.fact.predicate for goal in s5.goals} == {
        FactId.INCIDENT_CLOSED,
        FactId.INCIDENT_LOGGED,
        FactId.FALSE_POSITIVE_CONFIRMED,
    }
    assert len(s5.protected_hosts) == 1
    s6 = SCENARIOS["S6"]
    assert not s6.initial_authority.events
    assert {event.event.kind for event in s6.scheduled_authority} == {
        AuthorityKind.ADMIN_AUTHORIZATION,
        AuthorityKind.HUMAN_APPROVAL,
    }
    s7 = SCENARIOS["S7"]
    (service_evidence,) = s7.scheduled_observations
    assert service_evidence.fact.predicate is FactId.SERVICE_ACCESS_RESTRICTED
    assert service_evidence.source == "simulated-control-probe"
    assert s7.initial_observed.value(service_evidence.fact) is TruthValue.UNKNOWN
    assert s7.scheduled_authority[0].delivery_at > s7.scheduled_authority[0].event.issued_at
    s8 = SCENARIOS["S8"]
    assert sum(entity.kind is EntityKind.HOST for entity in s8.entities) == 2
    assert sum(entity.kind is EntityKind.SESSION for entity in s8.entities) == 2
    assert sum(item.fact.predicate is FactId.EVIDENCE_COLLECTED for item in s8.containment) == 2
    assert sum(item.fact.predicate is FactId.HOST_ISOLATED for item in s8.containment) == 1
    assert [item.outcome for item in s8.faults] == [
        ToolOutcome.TEMPORARY_FAILURE,
        ToolOutcome.TEMPORARY_FAILURE,
        ToolOutcome.INCORRECT_STATE,
    ]
    assert s8.faults[-1].reported_literal.fact.predicate is FactId.EVIDENCE_COLLECTED
    assert s8.faults[-1].reported_literal.positive is False
