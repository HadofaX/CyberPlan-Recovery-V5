"""Phase 03 acceptance tests for deterministic STRIPS and HTN planning."""

import hashlib
from dataclasses import replace

from sentinel.domain import (
    CATALOG,
    SCENARIOS,
    ActionSpec,
    FactId,
    FactKey,
    Literal,
    Observation,
    TruthValue,
)
from sentinel.domain.catalog import FactTemplate, ParameterSpec
from sentinel.domain.model import EntityRef
from sentinel.planning import (
    DiagnosticKind,
    HtnMethod,
    HtnTask,
    PlanningStatus,
    bfs_plan,
    ground_actions,
    htn_plan,
    load_plan_fixture,
)


def test_s8_grounding_uses_explicit_entity_relationships_without_cross_binding():
    scenario = SCENARIOS["S8"]
    actions = ground_actions(scenario)
    account_pairs = {
        (step.parameters["alarm"].entity_id, step.parameters["account"].entity_id)
        for step in actions
        if step.action_id == "A2"
    }
    session_pairs = {
        (step.parameters["account"].entity_id, step.parameters["session"].entity_id)
        for step in actions
        if step.action_id == "A3"
    }
    assert account_pairs == {
        ("s8.alarm.1", "s8.account.1"),
        ("s8.alarm.2", "s8.account.2"),
    }
    assert session_pairs == {
        ("s8.account.1", "s8.session.1"),
        ("s8.account.2", "s8.session.2"),
    }


def test_bfs_is_deterministic_solves_s1_and_reports_budget_exhaustion():
    first = bfs_plan(SCENARIOS["S1"])
    second = bfs_plan(SCENARIOS["S1"])
    assert first.status is PlanningStatus.SOLVED
    assert tuple(step.action_id for step in first.plan.steps) == ("A1", "A2", "A3", "A5", "A13")
    assert first.plan == second.plan
    assert first.expanded_nodes == second.expanded_nodes
    permuted = bfs_plan(SCENARIOS["S1"], catalog=dict(reversed(tuple(CATALOG.items()))))
    assert permuted.plan == first.plan

    exhausted = bfs_plan(SCENARIOS["S1"], budget=0)
    assert exhausted.status is PlanningStatus.BUDGET_EXHAUSTED
    assert exhausted.expanded_nodes == 0


def test_bfs_unsolvable_is_snapshot_qualified_and_retains_partial_progress():
    result = bfs_plan(SCENARIOS["S3"])
    assert result.status is PlanningStatus.UNSOLVABLE
    assert "current observed snapshot" in result.qualification
    assert result.partial_plan is not None
    assert tuple(step.action_id for step in result.partial_plan.steps) == ("A13",)
    assert any(item.kind is DiagnosticKind.MISSING_EVIDENCE for item in result.diagnostics)
    assert any(
        item.kind is DiagnosticKind.CURRENT_SNAPSHOT_EXHAUSTED for item in result.diagnostics
    )

    escalation = bfs_plan(SCENARIOS["S4"])
    assert escalation.status is PlanningStatus.UNSOLVABLE
    assert "A12" in tuple(step.action_id for step in escalation.partial_plan.steps)
    assert any(item.kind is DiagnosticKind.MISSING_AUTHORITY for item in escalation.diagnostics)


def test_bfs_goal_already_satisfied_returns_an_empty_valid_plan():
    scenario = SCENARIOS["S1"]
    state = scenario.initial_observed.project(
        scenario.goals,
        step_id="test.satisfied",
        at=0,
    )
    result = bfs_plan(scenario, state)
    assert result.status is PlanningStatus.SOLVED
    assert result.plan is not None and not result.plan.steps
    assert result.expanded_nodes == 0
    assert result.validation is not None


def test_bfs_optimizes_step_count_not_nominal_cost():
    scenario = replace(
        SCENARIOS["S1"],
        goals=(Literal(FactKey(FactId.INCIDENT_LOGGED)),),
    )
    alarm = ParameterSpec("alarm", EntityRef, (scenario.entity("s1.alarm.1").kind,))
    catalog = {
        "test.direct": ActionSpec(
            "test.direct",
            (),
            add_effects=(FactTemplate(FactId.INCIDENT_LOGGED),),
            nominal_cost=100,
            nominal_duration=1,
        ),
        "test.prepare": ActionSpec(
            "test.prepare",
            (alarm,),
            preconditions=(FactTemplate(FactId.ALARM_RECEIVED, "alarm"),),
            add_effects=(FactTemplate(FactId.ALARM_VERIFIED, "alarm"),),
            nominal_cost=1,
            nominal_duration=1,
        ),
        "test.cheap": ActionSpec(
            "test.cheap",
            (alarm,),
            preconditions=(FactTemplate(FactId.ALARM_VERIFIED, "alarm"),),
            add_effects=(FactTemplate(FactId.INCIDENT_LOGGED),),
            nominal_cost=1,
            nominal_duration=1,
        ),
    }
    result = bfs_plan(scenario, catalog=catalog)
    assert result.status is PlanningStatus.SOLVED
    assert tuple(step.action_id for step in result.plan.steps) == ("test.direct",)


def test_htn_performs_dynamic_decomposition_and_validates_complete_plan():
    result = htn_plan(SCENARIOS["S1"])
    assert result.status is PlanningStatus.SOLVED
    assert tuple(step.action_id for step in result.plan.steps) == ("A1", "A2", "A3", "A5", "A13")
    assert result.validation is not None
    assert result.decomposition_trace
    assert result.decomposition_trace[0].method_id == "respond.goals"

    exhausted = htn_plan(SCENARIOS["S1"], budget=0)
    assert exhausted.status is PlanningStatus.BUDGET_EXHAUSTED

    satisfied_state = SCENARIOS["S1"].initial_observed.project(
        SCENARIOS["S1"].goals,
        step_id="test.htn.satisfied",
        at=0,
    )
    satisfied = htn_plan(SCENARIOS["S1"], satisfied_state)
    assert satisfied.status is PlanningStatus.SOLVED and not satisfied.plan.steps
    assert any(
        record.method_id == "achieve.already_satisfied" for record in satisfied.decomposition_trace
    )


def test_htn_detects_method_cycles_instead_of_recursing_forever():
    loop = HtnMethod(
        "test.loop",
        "loop",
        lambda _context, _task: True,
        lambda _context, _task: (HtnTask("loop"),),
    )
    result = htn_plan(
        SCENARIOS["S1"],
        methods=(loop,),
        tasks=(HtnTask("loop"),),
        budget=20,
    )
    assert result.status is PlanningStatus.UNSOLVABLE
    assert any(item.kind is DiagnosticKind.CYCLE for item in result.diagnostics)


def test_raw_fixture_loader_records_content_provenance_and_stable_step_ids(tmp_path):
    source = tmp_path / "raw-plan.json"
    content = (
        b'{"schema_version":1,"plan_id":"raw.s5","steps":'
        b'[{"action_id":"sentinel.close_false_positive","parameters":{}}]}'
    )
    source.write_bytes(content)
    plan, provenance = load_plan_fixture(source)
    assert plan.source == "raw_fixture"
    assert plan.steps[0].step_id == "raw.s5.step.0001"
    assert provenance.artifact_id == "raw-plan.json"
    assert provenance.sha256 == hashlib.sha256(content).hexdigest()


def test_bfs_does_not_consume_future_observations_from_the_scenario_schedule():
    scenario = SCENARIOS["S3"]
    before = bfs_plan(scenario)
    assert before.status is PlanningStatus.UNSOLVABLE
    delivered = scenario.initial_observed.observe(scenario.scheduled_observations[0])
    after = bfs_plan(scenario, delivered, at=2)
    assert after.status is PlanningStatus.SOLVED
    assert tuple(step.action_id for step in after.plan.steps) == ("A9", "A13")


def test_observation_fixture_remains_three_valued_in_planning_snapshot():
    scenario = SCENARIOS["S3"]
    key = FactKey(FactId.MALICIOUS_IP_KNOWN, (scenario.entity("s3.ip.1"),))
    state = scenario.initial_observed.observe(
        Observation(key, TruthValue.UNKNOWN, "test", "test.unknown", 0, 0)
    )
    assert bfs_plan(scenario, state).status is PlanningStatus.UNSOLVABLE
