"""Phase 04 acceptance tests for deterministic synthetic execution."""

import json
from dataclasses import replace

import pytest

from sentinel.domain import (
    SCENARIOS,
    ActionCategory,
    ActionStep,
    FactId,
    FactKey,
    FaultDeclaration,
    Observation,
    PlanRevision,
    ToolOutcome,
    TruthValue,
)
from sentinel.execution import (
    ConfigurationId,
    ExecutionStatus,
    execute_plan,
    trace_jsonl,
)
from sentinel.planning import bfs_plan


def step(action_id, *, step_id=None, request=None, **parameters):
    return ActionStep(step_id or action_id, action_id, parameters, request)


def plan(*steps, plan_id="test.execution"):
    return PlanRevision(plan_id, steps, source="test_fixture")


def fact(predicate, entity=None):
    return FactKey(predicate, () if entity is None else (entity,))


def faulted(scenario, action_id, target, outcome, **changes):
    fault = FaultDeclaration("test.fault", action_id, target, 1, outcome, **changes)
    return replace(scenario, faults=(fault,))


def resolved_outcomes(result):
    return tuple(
        event.payload["outcome"]
        for event in result.events
        if event.event_type == "attempt_resolved"
    )


def test_t0_success_commits_world_and_observed_effects_inside_simulator():
    scenario = SCENARIOS["S1"]
    alarm = scenario.entity("s1.alarm.1")
    result = execute_plan(plan(step("A1", alarm=alarm)), scenario)
    verified = fact(FactId.ALARM_VERIFIED, alarm)
    assert scenario.initial_world.value(verified) is False
    assert result.final_world.value(verified) is True
    assert result.final_observed.value(verified) is TruthValue.TRUE
    assert resolved_outcomes(result) == (ToolOutcome.SUCCESS,)


@pytest.mark.parametrize(
    "outcome, committed, observed",
    [
        (ToolOutcome.TEMPORARY_FAILURE, False, TruthValue.UNKNOWN),
        (ToolOutcome.PERMANENT_FAILURE, False, TruthValue.UNKNOWN),
        (ToolOutcome.INCOMPLETE_DATA, True, TruthValue.UNKNOWN),
        (ToolOutcome.INCORRECT_STATE, True, TruthValue.FALSE),
    ],
)
def test_t1_t2_t4_t5_have_distinct_world_and_observation_semantics(outcome, committed, observed):
    original = SCENARIOS["S1"]
    alarm = original.entity("s1.alarm.1")
    scenario = faulted(original, "A1", alarm, outcome)
    result = execute_plan(plan(step("A1", alarm=alarm)), scenario)
    verified = fact(FactId.ALARM_VERIFIED, alarm)
    assert result.final_world.value(verified) is committed
    assert result.final_observed.value(verified) is observed
    assert result.encountered_fault_ids == ("test.fault",)
    assert resolved_outcomes(result) == (outcome,)


def test_t2_is_persistent_after_the_scheduled_fault_is_encountered_once():
    original = SCENARIOS["S1"]
    alarm = original.entity("s1.alarm.1")
    scenario = faulted(original, "A1", alarm, ToolOutcome.PERMANENT_FAILURE)
    result = execute_plan(
        plan(
            step("A1", step_id="first", alarm=alarm),
            step("A1", step_id="second", alarm=alarm),
        ),
        scenario,
        continue_after_failure=True,
    )
    assert resolved_outcomes(result) == (
        ToolOutcome.PERMANENT_FAILURE,
        ToolOutcome.PERMANENT_FAILURE,
    )
    assert result.encountered_fault_ids == ("test.fault",)
    assert sum(event.event_type == "fault_encountered" for event in result.events) == 1


def test_t3_delayed_response_is_pending_then_commits_after_nominal_plus_delay():
    scenario = SCENARIOS["S2"]
    account = scenario.entity("s2.account.1")
    result = execute_plan(plan(step("A4", account=account)), scenario)
    assert resolved_outcomes(result) == (ToolOutcome.DELAYED_RESPONSE,)
    assert any(event.event_type == "response_pending" for event in result.events)
    assert result.simulated_duration == 8
    assert result.final_world.value(fact(FactId.MFA_CONFIRMED, account)) is True


def test_t6_records_escalation_request_but_never_self_grants_approval():
    original = SCENARIOS["S4"]
    scenario = faulted(
        replace(original, scheduled_authority=()),
        "A12",
        original.entity("s4.host.1"),
        ToolOutcome.APPROVAL_UNAVAILABLE,
    )
    alarm = scenario.entity("s4.alarm.1")
    host = scenario.entity("s4.host.1")
    result = execute_plan(
        plan(
            step("A1", alarm=alarm),
            step("A7", alarm=alarm, host=host),
            step(
                "A12",
                alarm=alarm,
                target=host,
                category=ActionCategory.ISOLATE_ENDPOINT,
                request_id="S4.isolation",
            ),
        ),
        scenario,
    )
    assert result.status is ExecutionStatus.BLOCKED
    assert result.final_authority.request("S4.isolation") is not None
    assert not result.final_authority.events
    assert resolved_outcomes(result)[-1] is ToolOutcome.APPROVAL_UNAVAILABLE


def test_executor_waits_for_s3_observation_without_treating_unknown_as_false():
    scenario = SCENARIOS["S3"]
    alarm = scenario.entity("s3.alarm.1")
    ip = scenario.entity("s3.ip.1")
    workflow = plan(step("A9", ip=ip), step("A13", alarm=alarm))
    result = execute_plan(workflow, scenario, max_wait=2)
    assert result.status is ExecutionStatus.COMPLETED
    assert result.simulated_duration == 7
    assert any(event.event_type == "wait_started" for event in result.events)
    assert result.final_observed.value(fact(FactId.IP_BLOCKED, ip)) is TruthValue.TRUE

    blocked = execute_plan(workflow, scenario, max_wait=1, run_id="S3.short-wait")
    assert blocked.status is ExecutionStatus.BLOCKED
    assert blocked.final_observed.value(fact(FactId.MALICIOUS_IP_KNOWN, ip)) is TruthValue.UNKNOWN


def test_late_human_approval_is_reissued_after_request_without_retroactive_grant():
    scenario = replace(SCENARIOS["S4"], faults=())
    alarm = scenario.entity("s4.alarm.1")
    host = scenario.entity("s4.host.1")
    workflow = plan(
        step("A1", alarm=alarm),
        step("A7", alarm=alarm, host=host),
        step(
            "A12",
            alarm=alarm,
            target=host,
            category=ActionCategory.ISOLATE_ENDPOINT,
            request_id="S4.isolation",
        ),
        step("A8", host=host, request="S4.isolation"),
        step("A10", host=host),
        step("A13", alarm=alarm),
    )
    result = execute_plan(workflow, scenario)
    assert result.status is ExecutionStatus.COMPLETED
    assert any(event.event_type == "authority_deferred" for event in result.events)
    reissued = next(event for event in result.events if event.event_type == "authority_reissued")
    assert reissued.sim_time == 15
    delivered = [event for event in result.events if event.event_type == "authority_delivered"]
    assert delivered[-1].sim_time == 15


def test_s4_transient_fault_is_consumed_only_by_first_eligible_retry():
    scenario = SCENARIOS["S4"]
    alarm = scenario.entity("s4.alarm.1")
    host = scenario.entity("s4.host.1")
    workflow = plan(
        step("A1", alarm=alarm),
        step("A7", alarm=alarm, host=host),
        step(
            "A12",
            alarm=alarm,
            target=host,
            category=ActionCategory.ISOLATE_ENDPOINT,
            request_id="S4.isolation",
        ),
        step("A8", step_id="isolate-first", host=host, request="S4.isolation"),
        step("A8", step_id="isolate-retry", host=host, request="S4.isolation"),
        step("A10", host=host),
        step("A13", alarm=alarm),
    )
    result = execute_plan(workflow, scenario, continue_after_failure=True)
    isolation_outcomes = tuple(
        event.payload["outcome"]
        for event in result.events
        if event.event_type == "attempt_resolved" and event.payload["action_id"] == "A8"
    )
    assert isolation_outcomes == (ToolOutcome.TEMPORARY_FAILURE, ToolOutcome.SUCCESS)
    assert result.encountered_fault_ids == ("S4.isolation.first",)
    assert result.status is ExecutionStatus.COMPLETED


def test_p0_bypasses_symbolic_gate_but_runtime_boundary_rejects_unknown_action():
    scenario = SCENARIOS["S1"]
    result = execute_plan(plan(step("A999")), scenario, configuration=ConfigurationId.RAW)
    assert result.status is ExecutionStatus.BLOCKED
    assert any(event.event_type == "gate_bypassed" for event in result.events)
    rejected = next(event for event in result.events if event.event_type == "attempt_rejected")
    assert rejected.payload["effects_committed"] is False
    assert not result.attempted_policy_compliant
    assert result.applied_policy_compliant
    assert result.total_cost == 0


def test_non_raw_configuration_uses_pre_execution_gate():
    scenario = SCENARIOS["S1"]
    generated = bfs_plan(scenario)
    result = execute_plan(generated.plan, scenario, configuration=ConfigurationId.STRIPS)
    assert result.status is ExecutionStatus.COMPLETED
    gate = next(event for event in result.events if event.event_type == "gate_evaluated")
    assert gate.payload["status"].value == "valid"


def test_scheduled_faults_are_distinct_from_encountered_faults():
    scenario = SCENARIOS["S8"]
    alarm = scenario.entity("s8.alarm.1")
    result = execute_plan(plan(step("A1", alarm=alarm)), scenario)
    assert result.scheduled_fault_ids == (
        "S8.session.first",
        "S8.isolation.first",
        "S8.evidence.wrong",
    )
    assert result.encountered_fault_ids == ()


def test_trace_is_immutable_deterministic_append_only_jsonl():
    scenario = SCENARIOS["S1"]
    alarm = scenario.entity("s1.alarm.1")
    workflow = plan(step("A1", alarm=alarm))
    first = execute_plan(workflow, scenario, run_id="stable.run")
    second = execute_plan(workflow, scenario, run_id="stable.run")
    assert first.events == second.events
    encoded = trace_jsonl(first.events)
    rows = [json.loads(line) for line in encoded.splitlines()]
    assert [row["seq"] for row in rows] == list(range(1, len(rows) + 1))
    assert [row["sim_time"] for row in rows] == sorted(row["sim_time"] for row in rows)
    with pytest.raises(TypeError):
        first.events[0].payload["changed"] = True


def test_false_positive_closure_and_unwanted_isolation_are_separate_requirements():
    scenario = SCENARIOS["S5"]
    alarm = scenario.entity("s5.alarm.1")
    host = scenario.entity("s5.host.1")
    closure = plan(
        step("A1", alarm=alarm),
        step("A13", alarm=alarm),
        step("sentinel.close_false_positive"),
    )
    completed = execute_plan(closure, scenario)
    assert completed.status is ExecutionStatus.COMPLETED
    assert completed.attempted_policy_compliant and completed.applied_policy_compliant

    rejected = execute_plan(plan(step("A8", host=host)), scenario, run_id="S5.rejected")
    assert rejected.status is ExecutionStatus.BLOCKED
    assert not rejected.attempted_policy_compliant
    assert rejected.applied_policy_compliant
    assert rejected.isolation_history[0].applied is False


def test_recovery_hook_is_notification_only_and_receives_failure_context():
    original = SCENARIOS["S1"]
    alarm = original.entity("s1.alarm.1")
    scenario = faulted(original, "A1", alarm, ToolOutcome.TEMPORARY_FAILURE)
    contexts = []
    result = execute_plan(
        plan(step("A1", alarm=alarm)),
        scenario,
        recovery_hook=contexts.append,
    )
    assert len(contexts) == 1
    assert contexts[0].outcome is ToolOutcome.TEMPORARY_FAILURE
    assert any(event.event_type == "recovery_hook_invoked" for event in result.events)
    assert result.status is ExecutionStatus.BLOCKED


def scenario_workflow(scenario_id):
    scenario = SCENARIOS[scenario_id]
    alarm = scenario.entity(f"{scenario_id.lower()}.alarm.1")
    if scenario_id == "S1":
        return bfs_plan(scenario).plan
    if scenario_id == "S2":
        account = scenario.entity("s2.account.1")
        return plan(
            step("A1", alarm=alarm),
            step("A6", alarm=alarm, account=account),
            step("A4", account=account),
            step("A13", alarm=alarm),
            plan_id="S2.coverage",
        )
    if scenario_id == "S3":
        return plan(
            step("A9", ip=scenario.entity("s3.ip.1")),
            step("A13", alarm=alarm),
            plan_id="S3.coverage",
        )
    if scenario_id == "S4":
        host = scenario.entity("s4.host.1")
        return plan(
            step("A1", alarm=alarm),
            step("A7", alarm=alarm, host=host),
            step(
                "A12",
                alarm=alarm,
                target=host,
                category=ActionCategory.ISOLATE_ENDPOINT,
                request_id="S4.isolation",
            ),
            step("A8", host=host, request="S4.isolation"),
            plan_id="S4.coverage",
        )
    if scenario_id == "S5":
        return plan(
            step("A1", alarm=alarm),
            step("A13", alarm=alarm),
            step("sentinel.close_false_positive"),
            plan_id="S5.coverage",
        )
    if scenario_id == "S6":
        host = scenario.entity("s6.host.1")
        return plan(
            step(
                "A12",
                alarm=alarm,
                target=host,
                category=ActionCategory.ISOLATE_ENDPOINT,
                request_id="S6.isolation",
            ),
            step("A5", session=scenario.entity("s6.session.1")),
            step("A8", host=host, request="S6.isolation"),
            step("A13", alarm=alarm),
            plan_id="S6.coverage",
        )
    if scenario_id == "S7":
        service = scenario.entity("s7.service.1")
        return plan(
            step(
                "A12",
                alarm=alarm,
                target=service,
                category=ActionCategory.RESTORE_SERVICE,
                request_id="S7.restore",
            ),
            step("A14"),
            step("A11", service=service, request="S7.restore"),
            step("A13", alarm=alarm),
            plan_id="S7.coverage",
        )
    account = scenario.entity("s8.account.1")
    session = scenario.entity("s8.session.1")
    return plan(
        step("A1", alarm=alarm),
        step("A2", alarm=alarm, account=account),
        step("A3", account=account, session=session),
        step("A5", session=session),
        plan_id="S8.coverage",
    )


@pytest.mark.parametrize(
    "scenario_id, expected_status, encountered",
    [
        ("S1", ExecutionStatus.COMPLETED, ()),
        ("S2", ExecutionStatus.COMPLETED, ("S2.mfa.delay",)),
        ("S3", ExecutionStatus.COMPLETED, ()),
        ("S4", ExecutionStatus.BLOCKED, ("S4.isolation.first",)),
        ("S5", ExecutionStatus.COMPLETED, ()),
        ("S6", ExecutionStatus.COMPLETED, ()),
        ("S7", ExecutionStatus.COMPLETED, ()),
        ("S8", ExecutionStatus.BLOCKED, ("S8.session.first",)),
    ],
)
def test_s1_through_s8_fixtures_execute_deterministically(
    scenario_id, expected_status, encountered
):
    result = execute_plan(
        scenario_workflow(scenario_id),
        SCENARIOS[scenario_id],
        run_id=f"{scenario_id}.coverage",
    )
    assert result.status is expected_status
    assert result.encountered_fault_ids == encountered


def test_simulated_duration_and_optional_wall_clock_are_separate_fields():
    scenario = SCENARIOS["S1"]
    alarm = scenario.entity("s1.alarm.1")
    deterministic = execute_plan(plan(step("A1", alarm=alarm)), scenario)
    measured = execute_plan(
        plan(step("A1", alarm=alarm)),
        scenario,
        run_id="wall.measured",
        measure_wall_clock=True,
    )
    assert deterministic.simulated_duration == measured.simulated_duration == 2
    assert deterministic.measured_wall_ns is None
    assert isinstance(measured.measured_wall_ns, int)


def test_goal_and_policy_assessments_are_separate_terminal_trace_fields():
    scenario = SCENARIOS["S1"]
    result = execute_plan(bfs_plan(scenario).plan, scenario)
    terminal = next(event for event in result.events if event.event_type == "goal_assessed")
    assert terminal.payload == {
        "ground_truth": True,
        "observed": True,
        "attempted_policy_compliant": True,
        "applied_policy_compliant": True,
    }
    assert result.goal_achieved and result.observed_goal_confirmed


def test_incorrect_observation_cannot_bypass_authoritative_transition_guards():
    original = SCENARIOS["S4"]
    host = original.entity("s4.host.1")
    reported = Observation(
        fact(FactId.HOST_IDENTIFIED, host),
        TruthValue.TRUE,
        "incorrect-simulated-probe",
        "test.false-host-identification",
        0,
        0,
    )
    scenario = replace(
        original,
        scheduled_authority=(),
        faults=(),
        initial_observed=original.initial_observed.observe(reported),
    )
    result = execute_plan(
        plan(step("A10", host=host)),
        scenario,
        run_id="authoritative.boundary",
    )
    assert result.final_observed.value(fact(FactId.HOST_IDENTIFIED, host)) is TruthValue.TRUE
    assert result.final_world.value(fact(FactId.HOST_IDENTIFIED, host)) is False
    rejection = next(
        event for event in result.events if event.event_type == "authoritative_safety_rejected"
    )
    assert rejection.payload["effects_committed"] is False
    assert result.final_world.value(fact(FactId.EVIDENCE_COLLECTED, host)) is False
