"""Portable JSON/JSONL/CSV exports for reproducible experiment bundles."""

import csv
import json
from pathlib import Path

from sentinel.domain import to_json
from sentinel.evaluation import aggregate_metrics, tool_calls
from sentinel.execution import trace_jsonl

from .runner import ExperimentBundle


def _write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = tuple(rows[0]) if rows else ("empty",)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _json_value(value):
    return json.loads(to_json(value))


def _experiment_evidence(record) -> str:
    execution = record.execution
    return json.dumps(
        {
            "schema_version": 1,
            "run_id": record.run_id,
            "seq": 1 if execution is None else len(execution.events) + 1,
            "event_type": ("run_not_executed" if execution is None else "experiment_recorded"),
            "sim_time": 0 if execution is None else execution.simulated_duration,
            "payload": {
                "grid": record.grid,
                "scenario_id": record.scenario_id,
                "configuration": record.configuration,
                "pair_id": record.pair_id,
                "repeat": record.repeat,
                "seed": record.seed,
                "plan_acquired": record.plan_acquired,
                "planning_status": record.planning_status,
                "preflight_status": record.preflight_status,
                "issues": record.acquisition_issues,
                "provenance_sha256": record.provenance_sha256,
                "plan_valid": record.plan_valid,
                "precondition_violation": record.precondition_violation,
                "hallucination": record.hallucination,
                "unnecessary_actions": record.unnecessary_actions,
                "total_plan_actions": record.total_plan_actions,
                "components": record.components,
                "initial_plan": (
                    None if record.initial_plan is None else _json_value(record.initial_plan)
                ),
                "plan_revisions": (
                    [] if execution is None else _json_value(execution.plan_revisions)
                ),
                "recovery_decisions": (
                    [] if execution is None else _json_value(execution.recovery_decisions)
                ),
                "recovery_records": (
                    [] if execution is None else _json_value(execution.recovery_records)
                ),
                "execution_summary": (
                    None
                    if execution is None
                    else {
                        "status": execution.status.value,
                        "authoritative_goal": execution.goal_achieved,
                        "observed_goal": execution.observed_goal_confirmed,
                        "attempted_policy_compliant": execution.attempted_policy_compliant,
                        "applied_policy_compliant": execution.applied_policy_compliant,
                        "total_cost": execution.total_cost,
                        "simulated_duration": execution.simulated_duration,
                        "measured_wall_ns": execution.measured_wall_ns,
                        "post_recovery_tool_calls": execution.post_recovery_tool_calls,
                        "additional_calls_vs_p0": execution.additional_tool_calls,
                        "recovery_search_nodes": execution.recovery_search_nodes,
                        "recovery_computation_ns": execution.recovery_computation_ns,
                        "fallback_count": execution.fallback_count,
                        "scheduled_fault_ids": execution.scheduled_fault_ids,
                        "encountered_fault_ids": execution.encountered_fault_ids,
                    }
                ),
                "baseline_run_id": record.baseline_run_id,
                "baseline_tool_calls": record.baseline_tool_calls,
                "baseline_cost": record.baseline_cost,
                "edit_distance": record.edit_distance,
                "edit_distance_denominator": record.edit_distance_denominator,
            },
        },
        sort_keys=True,
    )


def _run_row(record):
    execution = record.execution
    attempted_violations = (
        None
        if execution is None
        else sum(
            event.event_type in {"attempt_rejected", "authoritative_safety_rejected"}
            for event in execution.events
        )
    )
    applied_violations = None if execution is None else int(not execution.applied_policy_compliant)
    return {
        "run_id": record.run_id,
        "grid": record.grid,
        "scenario": record.scenario_id,
        "configuration": record.configuration,
        "repeat": record.repeat,
        "seed": record.seed,
        "pair_id": record.pair_id,
        "deterministic_repetition": record.deterministic_repetition,
        "plan_source_kind": record.plan_source_kind,
        "provenance_sha256": record.provenance_sha256,
        "plan_acquired": record.plan_acquired,
        "acquisition_issues": " | ".join(record.acquisition_issues),
        "planning_status": record.planning_status,
        "plan_valid": record.plan_valid,
        "precondition_violation": record.precondition_violation,
        "hallucination": record.hallucination,
        "execution_status": None if execution is None else execution.status.value,
        "authoritative_goal": None if execution is None else execution.goal_achieved,
        "observed_goal": None if execution is None else execution.observed_goal_confirmed,
        "attempted_policy_compliant": None
        if execution is None
        else execution.attempted_policy_compliant,
        "applied_policy_compliant": None
        if execution is None
        else execution.applied_policy_compliant,
        "attempted_safety_violations": attempted_violations,
        "applied_safety_violations": applied_violations,
        "tool_calls": tool_calls(record),
        "post_recovery_tool_calls": None
        if execution is None
        else execution.post_recovery_tool_calls,
        "additional_calls_vs_p0": None if execution is None else execution.additional_tool_calls,
        "retries": None
        if execution is None
        else sum(
            event.event_type == "attempt_submitted" and int(event.payload.get("ordinal", 1)) > 1
            for event in execution.events
        ),
        "recovery_decisions": None if execution is None else len(execution.recovery_decisions),
        "search_expansions": None if execution is None else execution.recovery_search_nodes,
        "edit_distance": record.edit_distance,
        "edit_distance_denominator": record.edit_distance_denominator,
        "fallback_count": None if execution is None else execution.fallback_count,
        "simulated_duration_ticks": None if execution is None else execution.simulated_duration,
        "measured_execution_wall_ns": None if execution is None else execution.measured_wall_ns,
        "measured_recovery_computation_ns": None
        if execution is None
        else execution.recovery_computation_ns,
        "actual_attempt_cost": None if execution is None else execution.total_cost,
        "scheduled_faults": " | ".join(() if execution is None else execution.scheduled_fault_ids),
        "encountered_faults": " | ".join(
            () if execution is None else execution.encountered_fault_ids
        ),
        "components": " | ".join(record.components),
        "preflight_status": record.preflight_status,
        "baseline_run_id": record.baseline_run_id,
    }


def export_bundle(bundle: ExperimentBundle, output_dir: str | Path) -> dict[str, Path]:
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    traces = output / "traces"
    traces.mkdir(exist_ok=True)
    all_records = (*bundle.primary, *bundle.ablations, *bundle.comparisons)
    for record in all_records:
        if record.execution is not None:
            content = trace_jsonl(record.execution.events)
            content = f"{content}\n{_experiment_evidence(record)}"
        else:
            content = _experiment_evidence(record)
        (traces / f"{record.run_id}.jsonl").write_text(content, encoding="utf-8")

    manifest_path = output / "experiment_manifest.json"
    manifest_path.write_text(
        json.dumps(bundle.manifest, indent=2, sort_keys=True), encoding="utf-8"
    )
    _write_csv(output / "experiment_runs.csv", [_run_row(item) for item in bundle.primary])
    _write_csv(
        output / "general_metrics.csv",
        [
            {
                "metric": item.metric_id,
                "configuration": item.scope,
                "value": item.value,
                "unit": item.unit,
                "numerator": item.numerator,
                "denominator": item.denominator,
                "population": item.population,
                "availability_reason": item.availability_reason,
                "protocol": item.protocol_version,
            }
            for item in bundle.metrics
        ],
    )
    repair_records = [
        record
        for record in (*bundle.primary, *bundle.comparisons)
        if record.configuration in {"P3", "P4"}
    ]
    repair_rows = []
    for record in repair_records:
        execution = record.execution
        decisions = () if execution is None else execution.recovery_decisions
        if not decisions:
            mode = "none"
        elif any(item.fallback_used for item in decisions):
            mode = "p4_to_p3_fallback"
        elif record.configuration == "P4":
            mode = "pure_local_repair"
        else:
            mode = "full_replanning"
        repair_rows.append(
            {
                "run_id": record.run_id,
                "grid": record.grid,
                "scenario": record.scenario_id,
                "configuration": record.configuration,
                "recovery_mode": mode,
                "goal_achieved": None if execution is None else execution.goal_achieved,
                "decisions": len(decisions),
                "changed_steps_edit_distance": record.edit_distance,
                "edit_distance_denominator": record.edit_distance_denominator,
                "post_recovery_tool_calls": None
                if execution is None
                else execution.post_recovery_tool_calls,
                "additional_calls_vs_p0": None
                if execution is None
                else execution.additional_tool_calls,
                "recovery_duration_ticks": None
                if execution is None
                else sum(item.simulated_duration for item in execution.recovery_records),
                "recovery_cost": None
                if execution is None
                else sum(item.actual_cost for item in execution.recovery_records),
                "search_expansions": None if execution is None else execution.recovery_search_nodes,
                "fallback_count": None if execution is None else execution.fallback_count,
                "affected_step_ids": " | ".join(
                    step_id for decision in decisions for step_id in decision.affected_step_ids
                ),
                "preserved_step_ids": " | ".join(
                    step_id for decision in decisions for step_id in decision.preserved_step_ids
                ),
                "inserted_step_ids": " | ".join(
                    step_id for decision in decisions for step_id in decision.inserted_step_ids
                ),
                "deleted_step_ids": " | ".join(
                    step_id for decision in decisions for step_id in decision.deleted_step_ids
                ),
                "replaced_steps": " | ".join(
                    f"{old}->{new}"
                    for decision in decisions
                    for old, new in decision.replaced_steps
                ),
                "validation_statuses": " | ".join(
                    "unavailable"
                    if decision.validation is None
                    else decision.validation.status.value
                    for decision in decisions
                ),
            }
        )
    _write_csv(output / "repair_comparison.csv", repair_rows)

    ablation_rows = []
    for ablation_id in sorted({record.configuration for record in bundle.ablations}):
        population = tuple(
            record for record in bundle.ablations if record.configuration == ablation_id
        )
        metrics = {
            item.metric_id: item for item in aggregate_metrics(population, scope=ablation_id)
        }
        ablation_rows.append(
            {
                "ablation": ablation_id,
                "scheduled_runs": len(population),
                "executed_runs": sum(item.execution is not None for item in population),
                "components": " | ".join(population[0].components),
                "PGO": metrics["PGO"].value,
                "GBO": metrics["GBO"].value,
                "OBO": metrics["OBO"].value,
                "OOS": metrics["OOS"].value,
                "tool_calls": sum(tool_calls(item) for item in population),
                "attempted_safety_violations": sum(
                    event.event_type in {"attempt_rejected", "authoritative_safety_rejected"}
                    for item in population
                    if item.execution is not None
                    for event in item.execution.events
                ),
                "applied_safety_violations": sum(
                    not item.execution.applied_policy_compliant
                    for item in population
                    if item.execution is not None
                ),
                "PGS": metrics["PGS"].value,
                "PGS_unavailable_reason": metrics["PGS"].availability_reason,
            }
        )
    _write_csv(output / "ablation_results.csv", ablation_rows)

    scenario_rows = []
    for scenario_id in sorted({record.scenario_id for record in bundle.primary}):
        for configuration in sorted({record.configuration for record in bundle.primary}):
            population = [
                record
                for record in bundle.primary
                if record.scenario_id == scenario_id and record.configuration == configuration
            ]
            scenario_rows.append(
                {
                    "scenario": scenario_id,
                    "configuration": configuration,
                    "scheduled_runs": len(population),
                    "executed_runs": sum(item.execution is not None for item in population),
                    "authoritative_goals": sum(
                        item.execution is not None and item.execution.goal_achieved
                        for item in population
                    ),
                    "observed_goals": sum(
                        item.execution is not None and item.execution.observed_goal_confirmed
                        for item in population
                    ),
                    "encountered_faults": sum(
                        len(item.execution.encountered_fault_ids)
                        for item in population
                        if item.execution is not None
                    ),
                }
            )
    _write_csv(output / "scenario_results.csv", scenario_rows)
    _write_csv(
        output / "diagnostic_results.csv",
        [
            {
                "run_id": item.run_id,
                "code": item.code,
                "status": item.status.value,
                "explanation": item.explanation,
                "evidence": " | ".join(item.evidence),
            }
            for item in bundle.diagnostics
        ],
    )
    return {
        "manifest": manifest_path,
        "experiment_runs": output / "experiment_runs.csv",
        "general_metrics": output / "general_metrics.csv",
        "repair_comparison": output / "repair_comparison.csv",
        "ablation_results": output / "ablation_results.csv",
        "scenario_results": output / "scenario_results.csv",
        "diagnostic_results": output / "diagnostic_results.csv",
        "traces": traces,
    }
