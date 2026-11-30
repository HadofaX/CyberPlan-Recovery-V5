"""AT-03 and AT-16 pure authority contracts."""

from dataclasses import replace

import pytest

from sentinel.domain import (
    SCENARIOS,
    ActionCategory,
    AuthorityDecision,
    AuthorityKind,
    AuthorityScope,
    EscalationRequest,
    TruthValue,
)


def test_at03_authority_requires_independent_issuer_request_scope_and_time():
    scenario = SCENARIOS["S6"]
    scheduled = scenario.scheduled_authority[1]
    approval = scheduled.event
    start = scenario.initial_authority
    with pytest.raises(ValueError, match="earlier request"):
        scenario.accept_authority(start, approval, at=scheduled.delivery_at)
    requested = start.with_request(EscalationRequest(approval.request_id, approval.scope, 1))
    with pytest.raises(ValueError, match="independent issuer"):
        scenario.accept_authority(requested, replace(approval, issuer="agent"), at=4)
    with pytest.raises(ValueError, match="exact scope"):
        other_scope = replace(approval.scope, category=ActionCategory.REINSTATE_ENDPOINT)
        scenario.accept_authority(requested, replace(approval, scope=other_scope), at=4)
    with pytest.raises(ValueError, match="outside this incident"):
        scenario.accept_authority(
            requested, replace(approval, scope=replace(approval.scope, incident_id="S4")), at=4
        )
    with pytest.raises(ValueError, match="before issuance"):
        scenario.accept_authority(requested, approval, at=3)
    assert not requested.events
    assert not start.requests


def test_at03_approval_validity_denial_and_correlation():
    scenario = SCENARIOS["S7"]
    scheduled = scenario.scheduled_authority[0]
    grant = replace(scheduled.event, valid_until=10)
    request = EscalationRequest(grant.request_id, grant.scope, 1)
    requested = scenario.initial_authority.with_request(request)
    ledger = scenario.accept_authority(requested, grant, at=scheduled.delivery_at)

    def status(snapshot, at, request_id=grant.request_id):
        return snapshot.status(
            AuthorityKind.HUMAN_APPROVAL, grant.scope, at=at, request_id=request_id
        )[0]

    assert status(ledger, 5) is TruthValue.UNKNOWN
    assert status(ledger, 6) is TruthValue.TRUE
    assert status(ledger, 6, "unrelated") is TruthValue.UNKNOWN
    assert status(ledger, 10) is TruthValue.UNKNOWN

    denial = replace(
        grant,
        event_id="denial",
        decision=AuthorityDecision.DENIED,
        issued_at=7,
        valid_from=7,
        valid_until=9,
    )
    denied = scenario.accept_authority(ledger, denial, at=7)
    assert status(denied, 7) is TruthValue.FALSE
    assert status(denied, 9) is TruthValue.UNKNOWN
    assert status(ledger, 7) is TruthValue.TRUE


def test_at16_admin_does_not_create_human_approval_or_require_escalation():
    scenario = SCENARIOS["S6"]
    authorization, approval = [item.event for item in scenario.scheduled_authority]
    ledger = scenario.accept_authority(scenario.initial_authority, authorization, at=2)
    assert ledger.status(AuthorityKind.ADMIN_AUTHORIZATION, authorization.scope, at=2)[0] is (
        TruthValue.TRUE
    )
    assert (
        ledger.status(
            AuthorityKind.HUMAN_APPROVAL, approval.scope, at=4, request_id=approval.request_id
        )[0]
        is TruthValue.UNKNOWN
    )
    assert not ledger.requests
    with pytest.raises(ValueError, match="independent of escalation"):
        replace(authorization, request_id=approval.request_id)
    with pytest.raises(ValueError, match="incompatible"):
        AuthorityScope(scenario.incident_id, approval.scope.target, ActionCategory.RESET_ACCOUNT)
