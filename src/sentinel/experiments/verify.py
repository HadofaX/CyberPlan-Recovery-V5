"""Independent verification of stored experiment traces and derived exports."""

import argparse
import csv
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

ROUND_DIGITS = 4


class VerificationError(ValueError):
    """Raised when an exported result cannot be reproduced from stored evidence."""


@dataclass(frozen=True)
class StoredRun:
    run_id: str
    scenario_id: str
    configuration: str
    grid: str
    events: tuple[dict, ...]
    evidence: dict

    @property
    def summary(self) -> dict | None:
        return self.evidence.get("execution_summary")


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _load_trace(path: Path) -> StoredRun:
    events = tuple(
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line
    )
    if not events:
        raise VerificationError(f"empty trace: {path.name}")
    run_id = path.stem
    if any(event.get("run_id") != run_id for event in events):
        raise VerificationError(f"run ID mismatch: {path.name}")
    expected_seq = list(range(1, len(events) + 1))
    if [event.get("seq") for event in events] != expected_seq:
        raise VerificationError(f"non-contiguous event sequence: {path.name}")
    times = [event.get("sim_time") for event in events]
    if any(not isinstance(item, int) or item < 0 for item in times) or times != sorted(times):
        raise VerificationError(f"invalid simulated timeline: {path.name}")
    terminal = events[-1]
    if terminal.get("event_type") not in {"experiment_recorded", "run_not_executed"}:
        raise VerificationError(f"missing experiment evidence event: {path.name}")
    evidence = terminal.get("payload", {})
    required = {"grid", "scenario_id", "configuration", "pair_id", "repeat", "seed"}
    if not required <= evidence.keys():
        raise VerificationError(f"incomplete experiment evidence: {path.name}")
    return StoredRun(
        run_id,
        evidence["scenario_id"],
        evidence["configuration"],
        evidence["grid"],
        events,
        evidence,
    )


def load_stored_runs(result_dir: str | Path) -> tuple[StoredRun, ...]:
    """Load and validate every trace envelope in stable run-ID order."""
    return tuple(
        sorted(
            (_load_trace(path) for path in (Path(result_dir) / "traces").glob("*.jsonl")),
            key=lambda item: item.run_id,
        )
    )


def _sequence_distance(left: tuple[str, ...], right: tuple[str, ...]) -> int:
    previous = list(range(len(right) + 1))
    for row, item in enumerate(left, start=1):
        current = [row]
        for column, other in enumerate(right, start=1):
            current.append(
                min(
                    current[-1] + 1,
                    previous[column] + 1,
                    previous[column - 1] + (item != other),
                )
            )
        previous = current
    return previous[-1]


def stored_recovery_edit_counts(run: StoredRun) -> tuple[int, int]:
    changed = 0
    population = 0
    for decision in run.evidence.get("recovery_decisions", []):
        revised = decision.get("revised_plan")
        if revised is None:
            continue
        original = decision["original_plan"]["steps"]
        trigger = decision.get("trigger_step_id")
        if trigger is None:
            remaining = []
        else:
            index = next(
                (i for i, step in enumerate(original) if step["step_id"] == trigger),
                len(original),
            )
            remaining = original[index:]
        left = tuple(step["step_id"] for step in remaining)
        right = tuple(step["step_id"] for step in revised["steps"])
        changed += _sequence_distance(left, right)
        population += max(len(left), len(right))
    return changed, population


def _rate(metric, scope, numerator, denominator, population, reason):
    return {
        "metric": metric,
        "configuration": scope,
        "value": None
        if denominator in {None, 0}
        else round(numerator / denominator * 100, ROUND_DIGITS),
        "numerator": numerator,
        "denominator": denominator,
        "population": population,
        "availability_reason": reason if denominator in {None, 0} else None,
    }


def _repair_required(run: StoredRun) -> bool:
    if run.summary is None:
        return False
    fault_failure = any(
        event.get("event_type") == "attempt_resolved"
        and event.get("payload", {}).get("outcome") in {"T1", "T2", "T4", "T5", "T6"}
        for event in run.events
    )
    return fault_failure or run.summary["status"] not in {"completed", "plan_exhausted"}


def recompute_metrics(runs: tuple[StoredRun, ...], scope: str) -> tuple[dict, ...]:
    acquired = tuple(run for run in runs if run.evidence["plan_acquired"])
    executed = tuple(run for run in runs if run.summary is not None)
    pgo = _rate(
        "PGO",
        scope,
        sum(run.evidence["plan_valid"] is True for run in acquired),
        len(acquired),
        "acquired plans",
        "no acquired plans",
    )
    gbo = _rate(
        "GBO",
        scope,
        sum(run.summary is not None and run.summary["authoritative_goal"] for run in runs),
        len(runs),
        "scheduled experiment runs (acquisition failures count as unsuccessful)",
        "no scheduled experiment runs",
    )
    precondition = tuple(
        run for run in acquired if run.evidence["precondition_violation"] is not None
    )
    okio = _rate(
        "OKIO",
        scope,
        sum(run.evidence["precondition_violation"] is True for run in precondition),
        len(precondition),
        "acquired plans with precondition evidence",
        "precondition evidence unavailable for all plans",
    )
    structural = tuple(run for run in runs if run.evidence["hallucination"] is not None)
    aho = _rate(
        "AHO",
        scope,
        sum(run.evidence["hallucination"] is True for run in structural),
        len(structural),
        "plan acquisitions with structural diagnostic evidence",
        "structural diagnostic evidence unavailable",
    )
    causal = tuple(
        run
        for run in acquired
        if run.evidence["unnecessary_actions"] is not None
        and run.evidence["total_plan_actions"] is not None
    )
    geo = _rate(
        "GEO",
        scope,
        sum(run.evidence["unnecessary_actions"] for run in causal),
        sum(run.evidence["total_plan_actions"] for run in causal),
        "actions in acquired plans with causal evidence",
        "no plan actions with causal evidence",
    )
    repair_population = tuple(run for run in executed if _repair_required(run))
    repaired = tuple(
        run
        for run in repair_population
        if run.evidence["recovery_decisions"] and run.summary["authoritative_goal"]
    )
    obo = _rate(
        "OBO",
        scope,
        len(repaired),
        len(repair_population),
        "executed runs requiring repair",
        "no runs required repair",
    )
    edited = tuple(
        run
        for run in executed
        if run.evidence["recovery_decisions"]
        and run.evidence["edit_distance"] is not None
        and run.evidence["edit_distance_denominator"] is not None
    )
    yoo = _rate(
        "YOO",
        scope,
        sum(run.evidence["edit_distance"] for run in edited),
        sum(run.evidence["edit_distance_denominator"] for run in edited),
        "step identities in recovery-decision remaining scopes",
        "no recovery revisions with nonempty remaining scopes",
    )
    recovery_records = [record for run in repaired for record in run.evidence["recovery_records"]]
    oos_numerator = sum(record["computation_ns"] for record in recovery_records)
    oos = {
        "metric": "OOS",
        "configuration": scope,
        "value": None if not repaired else round(oos_numerator / len(repaired), ROUND_DIGITS),
        "numerator": oos_numerator,
        "denominator": len(repaired),
        "population": "successfully repaired runs; measured repair-algorithm computation only",
        "availability_reason": "no successfully repaired runs" if not repaired else None,
    }
    paired = tuple(
        run
        for run in repaired
        if run.evidence["baseline_cost"] is not None and run.evidence["baseline_cost"] > 0
    )
    baseline_cost = sum(run.evidence["baseline_cost"] for run in paired)
    repaired_cost = sum(run.summary["total_cost"] for run in paired)
    mey = _rate(
        "MEY",
        scope,
        repaired_cost - baseline_cost,
        baseline_cost,
        "successfully repaired runs paired to P0",
        "no successfully repaired run has a positive matched baseline cost",
    )
    constituents = {item["metric"]: item for item in (pgo, gbo, okio, aho, obo, geo)}
    missing = any(item["value"] is None for item in constituents.values())
    pgs = {
        "metric": "PGS",
        "configuration": scope,
        "value": None
        if missing
        else round(
            0.30 * gbo["value"]
            + 0.20 * pgo["value"]
            + 0.15 * (100 - okio["value"])
            + 0.15 * (100 - aho["value"])
            + 0.10 * obo["value"]
            + 0.10 * (100 - geo["value"]),
            ROUND_DIGITS,
        ),
        "numerator": None,
        "denominator": None,
        "population": "required PGS constituents",
        "availability_reason": (
            "one or more required constituents are unavailable" if missing else None
        ),
    }
    return (pgo, gbo, okio, aho, obo, yoo, geo, oos, mey, pgs)


def _csv_number(value: str) -> float | None:
    return None if value == "" else float(value)


def _compare_metrics(recomputed: tuple[dict, ...], exported: list[dict]) -> None:
    indexed = {(row["metric"], row["configuration"]): row for row in exported}
    for metric in recomputed:
        key = (metric["metric"], metric["configuration"])
        if key not in indexed:
            raise VerificationError(f"missing exported metric: {key}")
        row = indexed[key]
        for field in ("value", "numerator", "denominator"):
            actual = _csv_number(row[field])
            expected = metric[field]
            if actual is None or expected is None:
                if actual is not expected:
                    raise VerificationError(f"metric {key} {field}: {actual} != {expected}")
            elif abs(actual - expected) > 0.0001:
                raise VerificationError(f"metric {key} {field}: {actual} != {expected}")
        if row["population"] != metric["population"]:
            raise VerificationError(f"metric {key} population mismatch")
        if (row["availability_reason"] or None) != metric["availability_reason"]:
            raise VerificationError(f"metric {key} availability mismatch")


def verify_results(result_dir: str | Path, *, repository_root: Path | None = None) -> dict:
    result_dir = Path(result_dir)
    root = result_dir.parents[1] if repository_root is None else repository_root
    manifest = json.loads((result_dir / "experiment_manifest.json").read_text(encoding="utf-8"))
    runs = load_stored_runs(result_dir)
    run_ids = tuple(manifest["run_ids"])
    if {run.run_id for run in runs} != set(run_ids) or len(runs) != len(run_ids):
        raise VerificationError("manifest run IDs do not match trace files")
    counts = {
        "primary": sum(run.grid == "primary" for run in runs),
        "ablation": sum(run.grid == "ablation" for run in runs),
        "comparison": sum(run.grid == "comparison" for run in runs),
    }
    expected_counts = {
        "primary": manifest["primary_run_count"],
        "ablation": manifest["ablation_run_count"],
        "comparison": manifest["comparison_run_count"],
    }
    if counts != expected_counts:
        raise VerificationError(f"manifest count mismatch: {counts} != {expected_counts}")
    for scenario_id, artifact in manifest["raw_plan_artifacts"].items():
        path = root / Path(artifact["path"])
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != artifact["sha256"]:
            raise VerificationError(f"raw plan hash mismatch: {scenario_id}")

    for run in runs:
        summary = run.summary
        if summary is None:
            continue
        resolved_cost = sum(
            event["payload"]["cost"]
            for event in run.events
            if event["event_type"] == "attempt_resolved"
        )
        if resolved_cost != summary["total_cost"]:
            raise VerificationError(f"attempt cost mismatch: {run.run_id}")
        computation = sum(
            decision["computation_ns"] for decision in run.evidence["recovery_decisions"]
        )
        if computation != summary["recovery_computation_ns"]:
            raise VerificationError(f"recovery computation mismatch: {run.run_id}")
        changed, denominator = stored_recovery_edit_counts(run)
        if (changed, denominator) != (
            run.evidence["edit_distance"],
            run.evidence["edit_distance_denominator"],
        ):
            raise VerificationError(f"edit distance mismatch: {run.run_id}")

    primary = tuple(run for run in runs if run.grid == "primary")
    for run in primary:
        if run.configuration not in {"P0", "P3", "P4"}:
            continue
        peers = tuple(
            item
            for item in primary
            if item.evidence["pair_id"] == run.evidence["pair_id"]
            and item.configuration in {"P0", "P3", "P4"}
        )
        if len(peers) != 3 or len({item.evidence["provenance_sha256"] for item in peers}) != 1:
            raise VerificationError(f"paired raw-plan mismatch: {run.evidence['pair_id']}")

    exported_metrics = _read_csv(result_dir / "general_metrics.csv")
    recomputed = tuple(
        metric
        for configuration in manifest["configurations"]
        for metric in recompute_metrics(
            tuple(run for run in primary if run.configuration == configuration),
            configuration,
        )
    )
    _compare_metrics(recomputed, exported_metrics)
    table_counts = {
        "experiment_runs.csv": len(_read_csv(result_dir / "experiment_runs.csv")),
        "general_metrics.csv": len(exported_metrics),
        "repair_comparison.csv": len(_read_csv(result_dir / "repair_comparison.csv")),
        "ablation_results.csv": len(_read_csv(result_dir / "ablation_results.csv")),
        "scenario_results.csv": len(_read_csv(result_dir / "scenario_results.csv")),
        "diagnostic_results.csv": len(_read_csv(result_dir / "diagnostic_results.csv")),
    }
    expected_tables = {
        "experiment_runs.csv": 200,
        "general_metrics.csv": 50,
        "repair_comparison.csv": 100,
        "ablation_results.csv": 6,
        "scenario_results.csv": 40,
        "diagnostic_results.csv": 3000,
    }
    if table_counts != expected_tables:
        raise VerificationError(f"export row-count mismatch: {table_counts}")
    return {
        "schema_version": 1,
        "verified": True,
        "manifest_protocol": manifest["protocol"],
        "seed": manifest["seed"],
        "trace_count": len(runs),
        "grid_counts": counts,
        "table_row_counts": table_counts,
        "metric_records_recomputed": len(recomputed),
        "checks": [
            "manifest IDs and counts match trace files",
            "raw plan SHA-256 values match archived fixtures",
            "trace sequences and simulated timelines are valid",
            "attempt costs equal resolved-attempt evidence",
            "recovery computation equals recorded decisions",
            "repair-scope edit distances reproduce",
            "P0/P3/P4 paired raw-plan provenance matches",
            "all primary metrics and denominators reproduce",
            "required CSV row counts match the protocol",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify Sentinel stored experiment evidence")
    parser.add_argument("result_dir", type=Path, nargs="?", default=Path("results/phase06_07"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    report = verify_results(args.result_dir)
    content = json.dumps(report, indent=2, sort_keys=True)
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(content, encoding="utf-8")
    print(content)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
