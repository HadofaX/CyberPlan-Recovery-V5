"""Phase 05 acceptance tests for P3 full replanning and P4 SD-YPO repair."""

from dataclasses import replace

import pytest

from sentinel.domain import (
    SCENARIOS,
    ActionCategory,
    ActionStep,
    AuthorityDecision,
    FactId,
    FactKey,
    FaultDeclaration,
    PlanRevision,
    ScheduledAuthority,
    ToolOutcome,
    TruthValue,
)
from sentinel.execution import ConfigurationId, ExecutionStatus, execute_plan, trace_jsonl
from sentinel.planning import bfs_plan
from sentinel.recovery import (
    RECOVERY_COMPARISON_FIXTURES,
    RecoverySnapshot,
    RecoveryStatus,
    RecoveryStrategy,
    build_dependency_graph,
    local_repair,
    recovery_scenario_view,
    validate_replacement,
)


def step(step_id, action_id, *, request=None, **parameters):
    return ActionStep(step_id, action_id, parameters, request)


def fact(predicate, entity=None):
    return FactKey(predicate, () if entity is None else (entity,))


def s8_recovery_plan():
    scenario = SCENARIOS["S8"]
    steps = []
    for index in (1, 2):
        alarm = scenario.entity(f"s8.alarm.{index}")
        account = scenario.entity(f"s8.account.{index}")
        session = scenario.entity(f"s8.session.{index}")
        host = scenario.entity(f"s8.host.{index}")
        steps.extend(
            (
                step(f"s8.verify.{index}", "A1", alarm=alarm),
                step(f"s8.account.{index}", "A2", alarm=alarm, account=account),
                step(f"s8.sessions.{index}", "A3", account=account, session=session),
                step(f"s8.terminate.{index}", "A5", session=session),
                step(f"s8.host.{index}", "A7", alarm=alarm, host=host),
                step(f"s8.evidence.{index}", "A10", host=host),
            )
        )
    alarm = scenario.entity("s8.alarm.1")
    host = scenario.entity("s8.host.1")
    steps.extend(
        (
            step(
                "s8.request",
                "A12",
                alarm=alarm,
                target=host,
                category=ActionCategory.ISOLATE_ENDPOINT,
                request_id="S8.isolation",
            ),
            step("s8.isolate", "A8", request="S8.isolation", host=host),
            step("s8.contain", "A14"),
            step("s8.log", "A13", alarm=alarm),
        )
    )
    return PlanRevision("S8.phase05", tuple(steps), source="phase05_test_fixture")


def test_comparison_fixture_proves_p3_and_p4_are_distinct_algorithms():
    fixture = RECOVERY_COMPARISON_FIXTURES["RC-PRESERVE-01"]
    p3 = execute_plan(
        fixture.plan,
        fixture.scenario,
        configuration=ConfigurationId.FULL_REPLAN,
        run_id="RC-PRESERVE-01.P3",
    )
    p4 = execute_plan(
        fixture.plan,
        fixture.scenario,
        configuration=ConfigurationId.LOCAL_REPAIR,
        run_id="RC-PRESERVE-01.P4",
    )
    assert p3.status is p4.status is ExecutionStatus.COMPLETED
    assert p3.recovery_decisions[0].used_strategy is RecoveryStrategy.FULL_REPLAN
    assert p4.recovery_decisions[0].used_strategy is RecoveryStrategy.LOCAL_REPAIR
    assert p3.plan_revisions[1].source == "full_replan"
    assert p4.plan_revisions[1].source == "sd_ypo_local_repair"
    assert p3.recovery_decisions[0].preserved_step_ids == ()
    assert p4.recovery_decisions[0].preserved_step_ids == (
        "rc.evidence",
        "rc.log",
    )
    revised_ids = tuple(item.step_id for item in p4.plan_revisions[1].steps)
    assert "rc.evidence" in revised_ids and "rc.log" in revised_ids
    assert p4.recovery_decisions[0].inserted_step_ids
    assert p4.recovery_decisions[0].deleted_step_ids == ("rc.isolate",)
    assert p4.recovery_decisions[0].replaced_steps[0][0] == "rc.isolate"
    assert p4.recovery_decisions[0].validation is not None
    isolation_ordinals = [
        event.payload["ordinal"]
        for event in p4.events
        if event.event_type == "attempt_submitted" and event.payload["action_id"] == "A8"
    ]
    assert isolation_ordinals == [1, 2]
    assert any(
        event.event_type == "attempt_resolved" and event.payload["step_id"] == "rc.verify"
        for event in p3.events
    )


def test_dependency_graph_uses_step_identity_for_repeated_action_ids():
    scenario = SCENARIOS["S8"]
    alarm1 = scenario.entity("s8.alarm.1")
    alarm2 = scenario.entity("s8.alarm.2")
    account1 = scenario.entity("s8.account.1")
    account2 = scenario.entity("s8.account.2")
    plan = PlanRevision(
        "repeated.actions",
        (
            step("verify.one", "A1", alarm=alarm1),
            step("verify.two", "A1", alarm=alarm2),
            step("account.one", "A2", alarm=alarm1, account=account1),
            step("account.two", "A2", alarm=alarm2, account=account2),
        ),
    )
    graph = build_dependency_graph(plan, scenario)
    pairs = {(edge.provider_step_id, edge.consumer_step_id) for edge in graph.edges}
    assert ("verify.one", "account.one") in pairs
    assert ("verify.two", "account.two") in pairs
    assert ("verify.one", "account.two") not in pairs
    assert ("verify.two", "account.one") not in pairs


def test_invalid_repaired_continuation_is_rejected_before_execution():
    scenario = SCENARIOS["S1"]
    original = PlanRevision("invalid.repair", ())
    session = scenario.entity("s1.session.1")
    candidate = PlanRevision(
        original.plan_id,
        (step("invalid.terminate", "A5", session=session),),
        revision=1,
        parent_revision=0,
        source="sd_ypo_local_repair",
    )
    snapshot = RecoverySnapshot(
        "invalid.decision",
        scenario,
        original,
        None,
        -1,
        None,
        scenario.initial_observed,
        scenario.initial_authority,
        0,
    )
    accepted, report = validate_replacement(snapshot, candidate)
    assert not accepted
    assert report.blocked_step_id == "invalid.terminate"
    assert not report.applied_step_ids


def test_t2_masks_grounded_operation_and_prevents_futile_repeat_calls():
    original = SCENARIOS["S1"]
    alarm = original.entity("s1.alarm.1")
    scenario = replace(
        original,
        faults=(
            FaultDeclaration(
                "phase05.permanent.query",
                "A1",
                alarm,
                1,
                ToolOutcome.PERMANENT_FAILURE,
            ),
        ),
    )
    initial = bfs_plan(scenario).plan
    result = execute_plan(
        initial,
        scenario,
        configuration=ConfigurationId.LOCAL_REPAIR,
        run_id="phase05.t2",
    )
    submitted = [
        event
        for event in result.events
        if event.event_type == "attempt_submitted" and event.payload["action_id"] == "A1"
    ]
    assert result.status is ExecutionStatus.UNRECOVERABLE
    assert len(submitted) == 1
    assert result.encountered_fault_ids == ("phase05.permanent.query",)
    assert result.post_recovery_tool_calls == 0
    assert result.additional_tool_calls is None
    assert result.recovery_decisions[0].fallback_used
    assert result.recovery_decisions[0].used_strategy is RecoveryStrategy.FULL_REPLAN


@pytest.mark.parametrize(
    "outcome, wrong_value",
    [
        (ToolOutcome.INCOMPLETE_DATA, TruthValue.UNKNOWN),
        (ToolOutcome.INCORRECT_STATE, TruthValue.FALSE),
    ],
)
def test_t4_t5_reconcile_from_observations_without_world_state_input(outcome, wrong_value):
    original = SCENARIOS["S1"]
    alarm = original.entity("s1.alarm.1")
    scenario = replace(
        original,
        faults=(FaultDeclaration("phase05.observation", "A1", alarm, 1, outcome),),
    )
    result = execute_plan(
        bfs_plan(scenario).plan,
        scenario,
        configuration=ConfigurationId.LOCAL_REPAIR,
        run_id=f"phase05.{outcome}",
    )
    verified = fact(FactId.ALARM_VERIFIED, alarm)
    first_resolution = next(
        event
        for event in result.events
        if event.event_type == "attempt_resolved" and event.payload["outcome"] is outcome
    )
    later_observations = [
        event
        for event in result.events
        if event.event_type == "observation_delivered" and event.seq > first_resolution.seq
    ]
    assert result.status is ExecutionStatus.COMPLETED
    assert result.final_observed.value(verified) is TruthValue.TRUE
    assert later_observations
    assert "world" not in RecoverySnapshot.__dataclass_fields__
    assert any(decision.trigger_outcome is outcome for decision in result.recovery_decisions)
    if outcome is ToolOutcome.INCORRECT_STATE:
        wrong = [
            event
            for event in result.events
            if event.event_type == "observation_delivered" and event.payload["value"] is wrong_value
        ]
        assert wrong


def test_t3_delay_does_not_trigger_unnecessary_replanning():
    scenario = SCENARIOS["S2"]
    alarm = scenario.entity("s2.alarm.1")
    account = scenario.entity("s2.account.1")
    plan = PlanRevision(
        "phase05.t3",
        (
            step("verify", "A1", alarm=alarm),
            step("reset", "A6", alarm=alarm, account=account),
            step("mfa", "A4", account=account),
            step("log", "A13", alarm=alarm),
        ),
    )
    result = execute_plan(plan, scenario, configuration=ConfigurationId.LOCAL_REPAIR)
    assert result.status is ExecutionStatus.COMPLETED
    assert result.encountered_fault_ids == ("S2.mfa.delay",)
    assert not result.recovery_decisions


def test_t6_and_missing_approval_never_bypass_authority():
    original = SCENARIOS["S4"]
    alarm = original.entity("s4.alarm.1")
    host = original.entity("s4.host.1")
    scenario = replace(
        original,
        scheduled_authority=(),
        faults=(
            FaultDeclaration(
                "phase05.approval.unavailable",
                "A12",
                host,
                1,
                ToolOutcome.APPROVAL_UNAVAILABLE,
            ),
        ),
    )
    plan = PlanRevision(
        "phase05.t6",
        (
            step("verify", "A1", alarm=alarm),
            step("host", "A7", alarm=alarm, host=host),
            step(
                "request",
                "A12",
                alarm=alarm,
                target=host,
                category=ActionCategory.ISOLATE_ENDPOINT,
                request_id="S4.isolation",
            ),
            step("isolate", "A8", request="S4.isolation", host=host),
            step("evidence", "A10", host=host),
            step("log", "A13", alarm=alarm),
        ),
    )
    result = execute_plan(
        plan,
        scenario,
        configuration=ConfigurationId.LOCAL_REPAIR,
        max_recovery_decisions=3,
    )
    isolated = fact(FactId.HOST_ISOLATED, host)
    assert result.status in {
        ExecutionStatus.UNRECOVERABLE,
        ExecutionStatus.RECOVERY_EXHAUSTED,
    }
    assert result.final_world.value(isolated) is False
    assert not result.final_authority.events
    assert not any(
        event.event_type == "attempt_submitted" and event.payload["action_id"] == "A8"
        for event in result.events
    )


def test_denied_independent_approval_terminates_without_isolation():
    original = SCENARIOS["S4"]
    scheduled = original.scheduled_authority[0]
    denied = ScheduledAuthority(
        scheduled.delivery_at,
        replace(scheduled.event, decision=AuthorityDecision.DENIED),
    )
    scenario = replace(original, faults=(), scheduled_authority=(denied,))
    fixture = RECOVERY_COMPARISON_FIXTURES["RC-PRESERVE-01"]
    result = execute_plan(
        fixture.plan,
        scenario,
        configuration=ConfigurationId.LOCAL_REPAIR,
        run_id="phase05.denied",
    )
    host = scenario.entity("s4.host.1")
    assert result.status is ExecutionStatus.UNRECOVERABLE
    assert result.final_world.value(fact(FactId.HOST_ISOLATED, host)) is False
    assert any(
        event.event_type == "authority_delivered"
        and event.payload["decision"] is AuthorityDecision.DENIED
        for event in result.events
    )
    assert not any(
        event.event_type == "attempt_submitted" and event.payload["action_id"] == "A8"
        for event in result.events
    )


def test_recovery_decision_retry_and_planning_budgets_are_exact():
    fixture = RECOVERY_COMPARISON_FIXTURES["RC-PRESERVE-01"]
    none_allowed = execute_plan(
        fixture.plan,
        fixture.scenario,
        configuration=ConfigurationId.LOCAL_REPAIR,
        max_recovery_decisions=0,
        run_id="phase05.no-decisions",
    )
    assert none_allowed.status is ExecutionStatus.RECOVERY_EXHAUSTED
    assert len(none_allowed.recovery_decisions) == 0

    no_retries = execute_plan(
        fixture.plan,
        fixture.scenario,
        configuration=ConfigurationId.LOCAL_REPAIR,
        max_retries_per_operation=0,
        run_id="phase05.no-retries",
    )
    isolation_calls = [
        event
        for event in no_retries.events
        if event.event_type == "attempt_submitted" and event.payload["action_id"] == "A8"
    ]
    assert len(isolation_calls) == 1

    no_search = execute_plan(
        fixture.plan,
        fixture.scenario,
        configuration=ConfigurationId.FULL_REPLAN,
        planning_budget=0,
        run_id="phase05.no-search",
    )
    assert no_search.status is ExecutionStatus.RECOVERY_EXHAUSTED
    assert no_search.recovery_decisions[0].status is RecoveryStatus.BUDGET_EXHAUSTED
    assert no_search.recovery_decisions[0].search_nodes == 0

    original = SCENARIOS["S1"]
    alarm = original.entity("s1.alarm.1")
    repeated = replace(
        original,
        faults=(
            FaultDeclaration("retry.one", "A1", alarm, 1, ToolOutcome.TEMPORARY_FAILURE),
            FaultDeclaration("retry.two", "A1", alarm, 2, ToolOutcome.TEMPORARY_FAILURE),
        ),
    )
    one_decision = execute_plan(
        bfs_plan(repeated).plan,
        repeated,
        configuration=ConfigurationId.LOCAL_REPAIR,
        max_recovery_decisions=1,
        run_id="phase05.one-decision",
    )
    assert one_decision.status is ExecutionStatus.RECOVERY_EXHAUSTED
    assert len(one_decision.recovery_decisions) == 1


def test_unmet_goals_trigger_full_replanning_from_current_observations():
    scenario = SCENARIOS["S1"]
    result = execute_plan(
        PlanRevision("phase05.empty", ()),
        scenario,
        configuration=ConfigurationId.FULL_REPLAN,
    )
    assert result.status is ExecutionStatus.COMPLETED
    assert result.recovery_decisions[0].trigger_step_id is None
    assert result.recovery_decisions[0].used_strategy is RecoveryStrategy.FULL_REPLAN
    assert result.plan_revisions[0].steps == ()
    assert result.plan_revisions[1].steps


def test_reviewed_fallback_fixture_attributes_full_replanning_explicitly():
    fixture = RECOVERY_COMPARISON_FIXTURES["RC-FALLBACK-01"]
    snapshot = RecoverySnapshot(
        "RC-FALLBACK-01.decision",
        fixture.scenario,
        fixture.plan,
        None,
        -1,
        None,
        fixture.scenario.initial_observed,
        fixture.scenario.initial_authority,
        0,
    )
    decision = local_repair(
        snapshot,
        budget=fixture.local_budget,
        fallback_budget=fixture.fallback_budget,
    )
    assert decision.accepted
    assert decision.requested_strategy is RecoveryStrategy.LOCAL_REPAIR
    assert decision.used_strategy is RecoveryStrategy.FULL_REPLAN
    assert decision.fallback_used
    assert decision.fallback_reason == "local repair budget exhausted"

    executed = execute_plan(
        fixture.plan,
        fixture.scenario,
        configuration=ConfigurationId.LOCAL_REPAIR,
        planning_budget=fixture.local_budget,
        fallback_planning_budget=fixture.fallback_budget,
        run_id="RC-FALLBACK-01.integrated",
    )
    assert executed.status is ExecutionStatus.COMPLETED
    assert executed.fallback_count == 1
    assert executed.recovery_decisions[0].fallback_used
    fallback_event = next(
        event for event in executed.events if event.event_type == "recovery_decided"
    )
    assert fallback_event.payload["used_strategy"] is RecoveryStrategy.FULL_REPLAN


def test_s8_runs_through_all_declared_faults_and_completes_safely():
    scenario = SCENARIOS["S8"]
    result = execute_plan(
        s8_recovery_plan(),
        scenario,
        configuration=ConfigurationId.LOCAL_REPAIR,
        run_id="phase05.s8",
    )
    assert result.status is ExecutionStatus.COMPLETED
    assert result.goal_achieved and result.observed_goal_confirmed
    assert result.encountered_fault_ids == (
        "S8.evidence.wrong",
        "S8.isolation.first",
        "S8.session.first",
    )
    assert 1 <= len(result.recovery_decisions) <= 5
    assert all(not decision.fallback_used for decision in result.recovery_decisions)
    assert any(
        decision.status is RecoveryStatus.PARTIAL_PROGRESS for decision in result.recovery_decisions
    )
    assert result.recovery_records
    assert sum(record.post_recovery_tool_calls for record in result.recovery_records) == (
        result.post_recovery_tool_calls
    )


def test_recovery_trace_replay_is_deterministic_excluding_measured_computation():
    fixture = RECOVERY_COMPARISON_FIXTURES["RC-PRESERVE-01"]
    first = execute_plan(
        fixture.plan,
        fixture.scenario,
        configuration=ConfigurationId.LOCAL_REPAIR,
        run_id="phase05.replay",
    )
    second = execute_plan(
        fixture.plan,
        fixture.scenario,
        configuration=ConfigurationId.LOCAL_REPAIR,
        run_id="phase05.replay",
    )
    assert trace_jsonl(first.events) == trace_jsonl(second.events)
    assert first.recovery_computation_ns > 0
    assert second.recovery_computation_ns > 0
    assert first.recovery_records[0].actual_cost > 0
    assert first.recovery_records[0].simulated_duration > 0


def test_repeated_attempt_observations_are_unique_and_recovery_view_is_redacted():
    original = SCENARIOS["S1"]
    alarm = original.entity("s1.alarm.1")
    scenario = replace(
        original,
        faults=(
            FaultDeclaration(
                "phase06.incomplete",
                "A1",
                alarm,
                1,
                ToolOutcome.INCOMPLETE_DATA,
            ),
        ),
    )
    result = execute_plan(
        bfs_plan(scenario).plan,
        scenario,
        configuration=ConfigurationId.LOCAL_REPAIR,
        run_id="phase06.observation-ids",
    )
    event_ids = [
        event.payload["event_id"]
        for event in result.events
        if event.event_type == "observation_delivered"
        and event.payload["source"] == "simulated-tool"
    ]
    assert len(event_ids) == len(set(event_ids))
    assert any(".attempt.1." in identity for identity in event_ids)
    assert any(".attempt.2." in identity for identity in event_ids)

    context = result.recovery_decisions[0]
    assert context.original_plan.plan_id
    view = result.plan_revisions[1]
    assert view.revision == 1
    redacted = recovery_scenario_view(scenario)
    assert not redacted.faults
    assert not redacted.scheduled_observations and not redacted.scheduled_authority
    assert not redacted.initial_world.facts
