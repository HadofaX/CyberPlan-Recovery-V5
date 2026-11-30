"""Phases 06–07 plan-source, harness, metric, diagnostic, and ablation tests."""

import hashlib
from dataclasses import replace
from pathlib import Path

import pytest

from sentinel.domain import SCENARIOS
from sentinel.evaluation import (
    DiagnosticStatus,
    RunRecord,
    aggregate_metrics,
    diagnose_run,
    recovery_edit_counts,
)
from sentinel.execution import ConfigurationId, execute_plan
from sentinel.experiments import (
    ExperimentBundle,
    build_manifest,
    export_bundle,
    run_ablations,
    run_primary,
)
from sentinel.planning import (
    PLAN_PROMPT_ID,
    PlanSourceKind,
    PlanSourceProvenance,
    bfs_plan,
    build_plan_prompt,
    parse_plan_artifact,
)
from sentinel.recovery import RECOVERY_COMPARISON_FIXTURES


def _provenance(raw, kind=PlanSourceKind.IMPORTED_LLM_JSON, model="offline-test-model"):
    return PlanSourceProvenance(
        "test-artifact",
        kind,
        hashlib.sha256(raw.encode()).hexdigest(),
        model=model,
        prompt_id=PLAN_PROMPT_ID,
        source="unit-test import",
    )


def test_plan_source_parses_imported_json_and_preserves_raw_provenance():
    raw = (
        '{"schema_version":1,"plan_id":"imported.s1","steps":'
        '[{"action_id":"A1","parameters":{"alarm":"s1.alarm.1"}}]}'
    )
    artifact = parse_plan_artifact(raw, SCENARIOS["S1"], _provenance(raw))
    assert artifact.acquired
    assert artifact.raw_content == raw
    assert artifact.plan.steps[0].parameters["alarm"].entity_id == "s1.alarm.1"
    assert artifact.provenance.source_kind is PlanSourceKind.IMPORTED_LLM_JSON
    assert artifact.provenance.model == "offline-test-model"

    malformed = raw.replace('"A1"', '"not-a-tool"')
    rejected = parse_plan_artifact(malformed, SCENARIOS["S1"], _provenance(malformed))
    assert not rejected.acquired
    assert rejected.issues[0].code == "E1"


def test_manual_fixture_cannot_be_mislabeled_as_verified_llm_output():
    raw = '{"schema_version":1,"plan_id":"manual","steps":[]}'
    with pytest.raises(ValueError, match="Manual fixtures"):
        _provenance(raw, PlanSourceKind.MANUAL_REVIEWED_FIXTURE, model="claimed-model")
    prompt = build_plan_prompt(SCENARIOS["S3"])
    assert PLAN_PROMPT_ID in prompt
    assert "UNKNOWN satisfies neither" in prompt
    assert "future events" in prompt
    assert "S3.ip.observed" not in prompt


def test_primary_pairing_reuses_raw_plan_and_labels_deterministic_repeats():
    records = run_primary(
        repeats=2,
        scenario_ids=("S1",),
        configurations=(
            ConfigurationId.RAW,
            ConfigurationId.FULL_REPLAN,
            ConfigurationId.LOCAL_REPAIR,
        ),
    )
    assert len(records) == 6
    for repeat in (1, 2):
        pair = [record for record in records if record.repeat == repeat]
        assert len({record.pair_id for record in pair}) == 1
        assert pair[0].initial_plan == pair[1].initial_plan == pair[2].initial_plan
        assert all(record.seed == 20260807 for record in pair)
        assert all(record.deterministic_repetition for record in pair)
        assert pair[1].execution.additional_tool_calls == 0
        assert pair[1].execution.post_recovery_tool_calls == 0


def test_generated_plan_acquisition_failure_is_recorded_without_substitution():
    records = run_primary(
        repeats=1,
        scenario_ids=("S3",),
        configurations=(ConfigurationId.STRIPS, ConfigurationId.HTN),
    )
    assert len(records) == 2
    assert all(not record.plan_acquired and record.execution is None for record in records)
    assert {record.planning_status for record in records} == {"unsolvable"}
    assert all(record.acquisition_issues for record in records)


def test_manifest_is_reproducible_and_declares_nonindependent_repeats():
    records = run_primary(
        repeats=1,
        scenario_ids=("S1",),
        configurations=(ConfigurationId.RAW,),
    )
    first = build_manifest(Path.cwd(), records, (), ())
    second = build_manifest(Path.cwd(), records, (), ())
    assert first == second
    assert first["seed"] == 20260807
    assert "not independent" in first["repetition_semantics"]
    assert first["raw_plan_artifacts"]["S1"]["verified_llm_generated"] is False


def test_export_bundle_writes_portable_tables_and_one_trace_per_run(tmp_path):
    records = run_primary(
        repeats=1,
        scenario_ids=("S1",),
        configurations=(ConfigurationId.RAW,),
    )
    manifest = build_manifest(Path.cwd(), records, (), ())
    bundle = ExperimentBundle(manifest, records, (), (), (), ())
    paths = export_bundle(bundle, tmp_path)
    assert set(paths) == {
        "manifest",
        "experiment_runs",
        "general_metrics",
        "repair_comparison",
        "ablation_results",
        "scenario_results",
        "diagnostic_results",
        "traces",
    }
    assert all(path.exists() for path in paths.values())
    traces = tuple(paths["traces"].glob("*.jsonl"))
    assert len(traces) == len(records)
    assert '"event_type":"run_opened"' in traces[0].read_text(encoding="utf-8")


def test_ablation_grid_executes_declared_components_not_predefined_results():
    records = run_ablations(repeats=1, scenario_ids=("S4",))
    assert len(records) == 6
    by_id = {record.configuration: record for record in records}
    assert by_id["AB0"].components == () and by_id["AB0"].execution is not None
    assert "tool_name_validation" in by_id["AB1"].components
    assert "catalog_precondition_validation" in by_id["AB2"].components
    assert by_id["AB3"].execution.recovery_decisions
    assert by_id["AB3"].execution.configuration is ConfigurationId.FULL_REPLAN
    assert by_id["AB4"].execution.recovery_decisions
    assert by_id["AB4"].execution.configuration is ConfigurationId.LOCAL_REPAIR
    assert by_id["AB5"].execution is None
    assert by_id["AB5"].preflight_status == "rejected"
    assert "pre_execution_human_approval_gate" in by_id["AB5"].components


def test_recovery_edit_distance_excludes_applied_prefix_and_tracks_preserved_ids():
    fixture = RECOVERY_COMPARISON_FIXTURES["RC-PRESERVE-01"]
    p3 = execute_plan(
        fixture.plan,
        fixture.scenario,
        configuration=ConfigurationId.FULL_REPLAN,
        run_id="edit-distance.p3",
    )
    p4 = execute_plan(
        fixture.plan,
        fixture.scenario,
        configuration=ConfigurationId.LOCAL_REPAIR,
        run_id="edit-distance.p4",
    )
    assert recovery_edit_counts(p3) == (3, 3)
    assert recovery_edit_counts(p4) == (1, 3)


def _record(run_id, scenario_id, plan, execution, **changes):
    values = dict(
        run_id=run_id,
        grid="reviewed_metric_fixture",
        scenario_id=scenario_id,
        configuration="reviewed",
        repeat=1,
        seed=20260807,
        pair_id=f"pair:{run_id}",
        deterministic_repetition=True,
        plan_source_kind="reviewed_fixture",
        provenance_sha256="0" * 64,
        plan_acquired=True,
        acquisition_issues=(),
        initial_plan=plan,
        planning_status="fixture",
        plan_valid=True,
        precondition_violation=False,
        hallucination=False,
        unnecessary_actions=0,
        total_plan_actions=len(plan.steps),
        execution=execution,
    )
    values.update(changes)
    return RunRecord(**values)


def test_original_metric_formulas_and_matched_baseline_overhead():
    s1 = SCENARIOS["S1"]
    plan1 = bfs_plan(s1).plan
    execution1 = execute_plan(plan1, s1, run_id="metric.one")
    first = _record("metric.one", "S1", plan1, execution1)

    fixture = RECOVERY_COMPARISON_FIXTURES["RC-PRESERVE-01"]
    execution2 = execute_plan(
        fixture.plan,
        fixture.scenario,
        configuration=ConfigurationId.LOCAL_REPAIR,
        run_id="metric.two",
    )
    second = _record(
        "metric.two",
        "S4",
        fixture.plan,
        replace(execution2, additional_tool_calls=2),
        plan_valid=False,
        hallucination=True,
        unnecessary_actions=1,
        total_plan_actions=6,
        edit_distance=2,
        edit_distance_denominator=6,
        baseline_run_id="baseline",
        baseline_tool_calls=4,
        baseline_cost=10,
    )
    metrics = {
        item.metric_id: item for item in aggregate_metrics((first, second), scope="reviewed")
    }
    assert metrics["PGO"].value == 50.0
    assert metrics["GBO"].value == 100.0
    assert metrics["OKIO"].value == 0.0
    assert metrics["AHO"].value == 50.0
    assert metrics["OBO"].value == 100.0
    assert metrics["YOO"].value == pytest.approx(33.3333)
    assert metrics["GEO"].value == pytest.approx(9.0909)
    assert metrics["MEY"].value == pytest.approx((execution2.total_cost - 10) / 10 * 100)
    assert metrics["PGS"].value == pytest.approx(81.5909)


def test_undefined_denominators_and_diagnostic_gaps_are_explicit():
    scenario = SCENARIOS["S1"]
    plan = bfs_plan(scenario).plan
    execution = execute_plan(plan, scenario, run_id="unavailable")
    record = _record("unavailable", "S1", plan, execution)
    metrics = {item.metric_id: item for item in aggregate_metrics((record,), scope="one")}
    assert metrics["OBO"].value is None
    assert metrics["OBO"].availability_reason == "no runs required repair"
    assert metrics["PGS"].value is None
    assert "required constituents" in metrics["PGS"].availability_reason

    divergent = replace(execution, observed_goal_confirmed=False)
    diagnostics = {
        item.code: item for item in diagnose_run(replace(record, execution=divergent), scenario)
    }
    assert set(diagnostics) == {f"E{i}" for i in range(15)}
    assert diagnostics["E0"].status is DiagnosticStatus.DETECTED
    assert diagnostics["E10"].status is DiagnosticStatus.UNAVAILABLE
    assert diagnostics["E12"].status is DiagnosticStatus.DETECTED
    assert diagnostics["E13"].status is DiagnosticStatus.UNAVAILABLE
