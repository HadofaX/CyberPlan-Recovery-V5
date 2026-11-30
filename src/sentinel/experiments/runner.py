"""Reproducible primary, recovery-comparison, and ablation experiment grids."""

import hashlib
import platform
from dataclasses import dataclass, replace
from pathlib import Path

from sentinel.domain import SCENARIOS, PlanRevision, to_json
from sentinel.evaluation import (
    AblationId,
    RunRecord,
    aggregate_metrics,
    diagnose_run,
    preflight_ablation,
    recovery_edit_counts,
    tool_calls,
    unnecessary_action_count,
)
from sentinel.execution import ConfigurationId, execute_plan
from sentinel.planning import (
    PlanningStatus,
    PlanSourceKind,
    bfs_plan,
    htn_plan,
    load_archived_plan,
)
from sentinel.recovery import RECOVERY_COMPARISON_FIXTURES
from sentinel.validation import ValidationStatus, validate_plan

EXPERIMENT_SEED = 20260807
EXPERIMENT_REPEATS = 5
PRIMARY_CONFIGURATIONS = tuple(ConfigurationId)
ABLATIONS = tuple(AblationId)


@dataclass(frozen=True)
class ExperimentBundle:
    manifest: dict[str, object]
    primary: tuple[RunRecord, ...]
    ablations: tuple[RunRecord, ...]
    comparisons: tuple[RunRecord, ...]
    metrics: tuple
    diagnostics: tuple


def repository_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _sha_plan(plan: PlanRevision) -> str:
    return hashlib.sha256(to_json(plan).encode()).hexdigest()


def _plan_evidence(plan, scenario):
    report = validate_plan(plan, scenario)
    precondition_violation = report.blocked_step_id is not None and any(
        finding.literal is not None or "Precondition" in finding.reason
        for finding in report.findings
    )
    return (
        report.status is ValidationStatus.VALID,
        precondition_violation,
        unnecessary_action_count(plan, scenario),
    )


def _raw_artifacts(root: Path):
    return {
        scenario_id: load_archived_plan(
            root / "configs" / "raw_plans" / f"{scenario_id}.json",
            scenario,
            source_kind=PlanSourceKind.MANUAL_REVIEWED_FIXTURE,
            source="reviewed synthetic experiment input",
            configuration={"paired_for": ("P0", "P3", "P4")},
        )
        for scenario_id, scenario in SCENARIOS.items()
    }


def _generated_plans(scenario_ids: tuple[str, ...] | None = None):
    generated = {}
    selected = tuple(SCENARIOS) if scenario_ids is None else scenario_ids
    for scenario_id in selected:
        scenario = SCENARIOS[scenario_id]
        generated[(scenario_id, "P1")] = bfs_plan(scenario)
        generated[(scenario_id, "P2")] = htn_plan(scenario)
    return generated


def _run_record(
    *,
    run_id,
    grid,
    scenario_id,
    configuration,
    repeat,
    pair_id,
    plan,
    source_kind,
    provenance,
    planning_status,
    acquisition_issues=(),
    components=(),
    preflight_status=None,
    execution=None,
):
    scenario = SCENARIOS[scenario_id] if scenario_id in SCENARIOS else None
    if plan is None or scenario is None:
        valid = precondition = unnecessary = None
    else:
        valid, precondition, unnecessary = _plan_evidence(plan, scenario)
    hallucination = (
        any(issue.startswith(("E1:", "E2:")) for issue in acquisition_issues)
        if acquisition_issues
        else False
    )
    edit, edit_denominator = (None, None) if execution is None else recovery_edit_counts(execution)
    return RunRecord(
        run_id=run_id,
        grid=grid,
        scenario_id=scenario_id,
        configuration=str(configuration),
        repeat=repeat,
        seed=EXPERIMENT_SEED,
        pair_id=pair_id,
        deterministic_repetition=True,
        plan_source_kind=source_kind,
        provenance_sha256=provenance,
        plan_acquired=plan is not None,
        acquisition_issues=tuple(acquisition_issues),
        initial_plan=plan,
        planning_status=planning_status,
        plan_valid=valid,
        precondition_violation=precondition,
        hallucination=hallucination,
        unnecessary_actions=unnecessary,
        total_plan_actions=None if plan is None else len(plan.steps),
        execution=execution,
        components=tuple(components),
        preflight_status=preflight_status,
        edit_distance=edit,
        edit_distance_denominator=edit_denominator,
    )


def _enrich_primary(records: tuple[RunRecord, ...]) -> tuple[RunRecord, ...]:
    baselines = {
        record.pair_id: record
        for record in records
        if record.configuration == "P0" and record.execution is not None
    }
    enriched = []
    for record in records:
        execution = record.execution
        edit = denominator = None
        if execution is not None:
            edit, denominator = recovery_edit_counts(execution)
        baseline = baselines.get(record.pair_id)
        if execution is not None and baseline is not None:
            delta = tool_calls(record) - tool_calls(baseline)
            execution = replace(execution, additional_tool_calls=delta)
            enriched.append(
                replace(
                    record,
                    execution=execution,
                    baseline_run_id=baseline.run_id,
                    baseline_tool_calls=tool_calls(baseline),
                    baseline_cost=baseline.execution.total_cost,
                    edit_distance=edit,
                    edit_distance_denominator=denominator,
                )
            )
        else:
            enriched.append(
                replace(
                    record,
                    edit_distance=edit,
                    edit_distance_denominator=denominator,
                )
            )
    return tuple(enriched)


def run_primary(
    root: Path | None = None,
    *,
    repeats: int = EXPERIMENT_REPEATS,
    scenario_ids: tuple[str, ...] | None = None,
    configurations: tuple[ConfigurationId, ...] = PRIMARY_CONFIGURATIONS,
) -> tuple[RunRecord, ...]:
    root = repository_root() if root is None else Path(root)
    raw = _raw_artifacts(root)
    selected = tuple(SCENARIOS) if scenario_ids is None else scenario_ids
    generated = (
        _generated_plans(selected)
        if any(item in {ConfigurationId.STRIPS, ConfigurationId.HTN} for item in configurations)
        else {}
    )
    records = []
    for repeat in range(1, repeats + 1):
        for scenario_id in selected:
            scenario = SCENARIOS[scenario_id]
            pair_id = f"primary:{scenario_id}:repeat:{repeat}"
            for configuration in configurations:
                run_id = f"primary.{scenario_id}.{configuration}.r{repeat:02d}"
                if configuration in {
                    ConfigurationId.RAW,
                    ConfigurationId.FULL_REPLAN,
                    ConfigurationId.LOCAL_REPAIR,
                }:
                    artifact = raw[scenario_id]
                    plan = artifact.plan
                    issues = tuple(
                        f"{issue.code}:{issue.path}:{issue.message}" for issue in artifact.issues
                    )
                    source_kind = artifact.provenance.source_kind.value
                    provenance = artifact.provenance.artifact_sha256
                    planning_status = "imported" if artifact.acquired else "acquisition_failed"
                else:
                    result = generated[(scenario_id, configuration.value)]
                    plan = result.plan if result.status is PlanningStatus.SOLVED else None
                    issues = (
                        ()
                        if plan is not None
                        else (f"planning:{result.status.value}:{result.qualification}",)
                    )
                    source_kind = (
                        "generated_strips"
                        if configuration is ConfigurationId.STRIPS
                        else "generated_htn"
                    )
                    provenance = None if plan is None else _sha_plan(plan)
                    planning_status = result.status.value
                execution = (
                    None
                    if plan is None
                    else execute_plan(
                        plan,
                        scenario,
                        configuration=configuration,
                        run_id=run_id,
                        measure_wall_clock=True,
                    )
                )
                records.append(
                    _run_record(
                        run_id=run_id,
                        grid="primary",
                        scenario_id=scenario_id,
                        configuration=configuration.value,
                        repeat=repeat,
                        pair_id=pair_id,
                        plan=plan,
                        source_kind=source_kind,
                        provenance=provenance,
                        planning_status=planning_status,
                        acquisition_issues=issues,
                        execution=execution,
                    )
                )
    return _enrich_primary(tuple(records))


def _ablation_execution_configuration(ablation_id: AblationId) -> ConfigurationId:
    if ablation_id is AblationId.AB3:
        return ConfigurationId.FULL_REPLAN
    if ablation_id in {AblationId.AB4, AblationId.AB5}:
        return ConfigurationId.LOCAL_REPAIR
    return ConfigurationId.RAW


def run_ablations(
    root: Path | None = None,
    *,
    repeats: int = EXPERIMENT_REPEATS,
    scenario_ids: tuple[str, ...] | None = None,
    ablation_ids: tuple[AblationId, ...] = ABLATIONS,
) -> tuple[RunRecord, ...]:
    root = repository_root() if root is None else Path(root)
    raw = _raw_artifacts(root)
    records = []
    selected = tuple(SCENARIOS) if scenario_ids is None else scenario_ids
    for repeat in range(1, repeats + 1):
        for scenario_id in selected:
            scenario = SCENARIOS[scenario_id]
            pair_id = f"ablation:{scenario_id}:repeat:{repeat}"
            artifact = raw[scenario_id]
            for ablation_id in ablation_ids:
                run_id = f"ablation.{scenario_id}.{ablation_id}.r{repeat:02d}"
                preflight = preflight_ablation(ablation_id, artifact.plan, scenario)
                configuration = _ablation_execution_configuration(ablation_id)
                execution = (
                    execute_plan(
                        artifact.plan,
                        scenario,
                        configuration=configuration,
                        run_id=run_id,
                        enforce_symbolic_gate=False,
                        measure_wall_clock=True,
                    )
                    if preflight.accepted
                    else None
                )
                records.append(
                    _run_record(
                        run_id=run_id,
                        grid="ablation",
                        scenario_id=scenario_id,
                        configuration=ablation_id.value,
                        repeat=repeat,
                        pair_id=pair_id,
                        plan=artifact.plan,
                        source_kind=artifact.provenance.source_kind.value,
                        provenance=artifact.provenance.artifact_sha256,
                        planning_status="imported",
                        acquisition_issues=tuple(preflight.findings),
                        components=preflight.components,
                        preflight_status="accepted" if preflight.accepted else "rejected",
                        execution=execution,
                    )
                )
    return tuple(records)


def run_comparisons() -> tuple[RunRecord, ...]:
    records = []
    for fixture_id, fixture in RECOVERY_COMPARISON_FIXTURES.items():
        for repeat in range(1, EXPERIMENT_REPEATS + 1):
            for configuration in (
                ConfigurationId.FULL_REPLAN,
                ConfigurationId.LOCAL_REPAIR,
            ):
                run_id = f"comparison.{fixture_id}.{configuration}.r{repeat:02d}"
                execution = execute_plan(
                    fixture.plan,
                    fixture.scenario,
                    configuration=configuration,
                    run_id=run_id,
                    planning_budget=fixture.local_budget
                    if configuration is ConfigurationId.LOCAL_REPAIR
                    else fixture.fallback_budget,
                    fallback_planning_budget=fixture.fallback_budget,
                    measure_wall_clock=True,
                )
                valid, precondition, unnecessary = _plan_evidence(fixture.plan, fixture.scenario)
                records.append(
                    RunRecord(
                        run_id,
                        "comparison",
                        fixture_id,
                        configuration.value,
                        repeat,
                        EXPERIMENT_SEED,
                        f"comparison:{fixture_id}:repeat:{repeat}",
                        True,
                        "recovery_comparison_fixture",
                        _sha_plan(fixture.plan),
                        True,
                        (),
                        fixture.plan,
                        "fixture",
                        valid,
                        precondition,
                        False,
                        unnecessary,
                        len(fixture.plan.steps),
                        execution,
                        ("full_replanning",)
                        if configuration is ConfigurationId.FULL_REPLAN
                        else ("local_repair",),
                        "accepted",
                        edit_distance=recovery_edit_counts(execution)[0],
                        edit_distance_denominator=recovery_edit_counts(execution)[1],
                    )
                )
    return tuple(records)


def build_manifest(root: Path, primary, ablations, comparisons) -> dict[str, object]:
    raw = _raw_artifacts(root)
    return {
        "schema_version": 1,
        "protocol": "sentinel.experiment.v1",
        "seed": EXPERIMENT_SEED,
        "repeats": EXPERIMENT_REPEATS,
        "repetition_semantics": "deterministic replay; repeats are not independent inputs",
        "primary_run_count": len(primary),
        "ablation_run_count": len(ablations),
        "comparison_run_count": len(comparisons),
        "scenarios": tuple(SCENARIOS),
        "configurations": tuple(item.value for item in PRIMARY_CONFIGURATIONS),
        "ablations": tuple(item.value for item in ABLATIONS),
        "policies": {
            "max_recovery_decisions": 5,
            "max_retries_per_grounded_operation": 2,
            "planning_expansion_budget_per_search": 50_000,
            "max_external_wait_ticks": 20,
            "partial_progress": "execute only a revalidated applicable prefix",
            "baseline": "P0 with the identical raw plan, scenario, events, and faults",
            "termination": "explicit budget, no-solution, gate rejection, or no-progress",
            "validation": "P0 bypass; P1/P2 symbolic gate; P3/P4 conditional gate plus runtime boundary",
        },
        "raw_plan_artifacts": {
            scenario_id: {
                "kind": artifact.provenance.source_kind.value,
                "sha256": artifact.provenance.artifact_sha256,
                "path": (Path("configs") / "raw_plans" / f"{scenario_id}.json").as_posix(),
                "verified_llm_generated": False,
            }
            for scenario_id, artifact in raw.items()
        },
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
        },
        "run_ids": tuple(record.run_id for record in (*primary, *ablations, *comparisons)),
    }


def run_all(root: Path | None = None) -> ExperimentBundle:
    root = repository_root() if root is None else Path(root)
    primary = run_primary(root)
    ablations = run_ablations(root)
    comparisons = run_comparisons()
    metrics = tuple(
        metric
        for configuration in tuple(item.value for item in PRIMARY_CONFIGURATIONS)
        for metric in aggregate_metrics(
            tuple(record for record in primary if record.configuration == configuration),
            scope=configuration,
        )
    )
    diagnostics = tuple(
        diagnostic
        for record in primary
        for diagnostic in diagnose_run(record, SCENARIOS[record.scenario_id])
    )
    manifest = build_manifest(root, primary, ablations, comparisons)
    return ExperimentBundle(manifest, primary, ablations, comparisons, metrics, diagnostics)
