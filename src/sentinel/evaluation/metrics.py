"""Original Deney 5 formulas computed from Sentinel run evidence."""

from collections import Counter

from sentinel.domain.model import to_json
from sentinel.planning import operation_key
from sentinel.recovery import step_effects, step_requirements

from .contracts import MetricResult, RunRecord

ROUND_DIGITS = 4


def tool_calls(record: RunRecord) -> int:
    if record.execution is None:
        return 0
    return sum(event.event_type == "attempt_submitted" for event in record.execution.events)


def plan_edit_distance(first, second) -> int:
    left = tuple(operation_key(step) for step in first.steps)
    right = tuple(operation_key(step) for step in second.steps)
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


def recovery_edit_counts(execution) -> tuple[int, int]:
    """Count identity edits only within each recovery decision's remaining scope."""
    changed = 0
    population = 0
    for decision in execution.recovery_decisions:
        revised = decision.revised_plan
        if revised is None:
            continue
        original = decision.original_plan.steps
        if decision.trigger_step_id is None:
            remaining = ()
        else:
            trigger_index = next(
                (
                    index
                    for index, step in enumerate(original)
                    if step.step_id == decision.trigger_step_id
                ),
                len(original),
            )
            remaining = original[trigger_index:]
        left = tuple(step.step_id for step in remaining)
        right = tuple(step.step_id for step in revised.steps)
        changed += _sequence_edit_distance(left, right)
        population += max(len(left), len(right))
    return changed, population


def _sequence_edit_distance(left, right) -> int:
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


def unnecessary_action_count(plan, scenario) -> int:
    needed = {f"fact:{to_json(goal)}" for goal in scenario.goals}
    contributing = 0
    for step in reversed(plan.steps):
        effects = set(step_effects(step))
        if effects & needed:
            contributing += 1
            needed.difference_update(effects)
            needed.update(step_requirements(step, scenario))
    return len(plan.steps) - contributing


def _metric(metric_id, scope, unit, numerator, denominator, population, unavailable):
    if denominator is None or denominator == 0:
        return MetricResult(
            metric_id,
            scope,
            unit,
            None,
            numerator,
            denominator,
            population,
            unavailable,
        )
    return MetricResult(
        metric_id,
        scope,
        unit,
        round(numerator / denominator * 100, ROUND_DIGITS),
        numerator,
        denominator,
        population,
    )


def _repair_required(record: RunRecord) -> bool:
    execution = record.execution
    if execution is None:
        return False
    failure_outcomes = {"T1", "T2", "T4", "T5", "T6"}
    fault_failure = any(
        event.event_type == "attempt_resolved"
        and str(event.payload.get("outcome")) in failure_outcomes
        for event in execution.events
    )
    return fault_failure or execution.status.value not in {"completed", "plan_exhausted"}


def aggregate_metrics(records: tuple[RunRecord, ...], *, scope: str) -> tuple[MetricResult, ...]:
    acquired = tuple(record for record in records if record.plan_acquired)
    executed = tuple(record for record in records if record.execution is not None)
    pgo = _metric(
        "PGO",
        scope,
        "percent",
        sum(record.plan_valid is True for record in acquired),
        len(acquired),
        "acquired plans",
        "no acquired plans",
    )
    gbo = _metric(
        "GBO",
        scope,
        "percent",
        sum(record.execution.goal_achieved for record in executed),
        len(records),
        "scheduled experiment runs (acquisition failures count as unsuccessful)",
        "no scheduled experiment runs",
    )
    okio_records = tuple(record for record in acquired if record.precondition_violation is not None)
    okio = _metric(
        "OKIO",
        scope,
        "percent",
        sum(record.precondition_violation is True for record in okio_records),
        len(okio_records),
        "acquired plans with precondition evidence",
        "precondition evidence unavailable for all plans",
    )
    aho_records = tuple(record for record in records if record.hallucination is not None)
    aho = _metric(
        "AHO",
        scope,
        "percent",
        sum(record.hallucination is True for record in aho_records),
        len(aho_records),
        "plan acquisitions with structural diagnostic evidence",
        "structural diagnostic evidence unavailable",
    )
    geo_records = tuple(
        record
        for record in acquired
        if record.unnecessary_actions is not None and record.total_plan_actions is not None
    )
    geo = _metric(
        "GEO",
        scope,
        "percent",
        sum(record.unnecessary_actions for record in geo_records),
        sum(record.total_plan_actions for record in geo_records),
        "actions in acquired plans with causal evidence",
        "no plan actions with causal evidence",
    )
    repair_population = tuple(record for record in executed if _repair_required(record))
    repair_successes = tuple(
        record
        for record in repair_population
        if record.execution.recovery_decisions and record.execution.goal_achieved
    )
    obo = _metric(
        "OBO",
        scope,
        "percent",
        len(repair_successes),
        len(repair_population),
        "executed runs requiring repair",
        "no runs required repair",
    )
    edited = tuple(
        record
        for record in executed
        if record.edit_distance is not None
        and record.edit_distance_denominator is not None
        and record.execution.recovery_decisions
    )
    yoo = _metric(
        "YOO",
        scope,
        "percent",
        sum(record.edit_distance for record in edited),
        sum(record.edit_distance_denominator for record in edited),
        "step identities in recovery-decision remaining scopes",
        "no recovery revisions with nonempty remaining scopes",
    )
    repaired = tuple(record for record in repair_successes if record.execution.recovery_records)
    repair_ns = sum(
        sum(item.computation_ns for item in record.execution.recovery_records)
        for record in repaired
    )
    oos = MetricResult(
        "OOS",
        scope,
        "nanoseconds",
        None if not repaired else round(repair_ns / len(repaired), ROUND_DIGITS),
        repair_ns,
        len(repaired),
        "successfully repaired runs; measured repair-algorithm computation only",
        "no successfully repaired runs" if not repaired else None,
    )
    paired = tuple(
        record
        for record in repaired
        if record.baseline_cost is not None and record.baseline_cost > 0
    )
    baseline_cost = sum(record.baseline_cost for record in paired)
    repaired_cost = sum(record.execution.total_cost for record in paired)
    mey = _metric(
        "MEY",
        scope,
        "percent",
        repaired_cost - baseline_cost,
        baseline_cost,
        "successfully repaired runs paired to P0",
        "no successfully repaired run has a positive matched baseline cost",
    )
    constituents = {item.metric_id: item for item in (pgo, gbo, okio, aho, obo, geo)}
    if any(item.value is None for item in constituents.values()):
        pgs = MetricResult(
            "PGS",
            scope,
            "score_0_100",
            None,
            None,
            None,
            "required PGS constituents",
            "one or more required constituents are unavailable",
        )
    else:
        value = (
            0.30 * constituents["GBO"].value
            + 0.20 * constituents["PGO"].value
            + 0.15 * (100 - constituents["OKIO"].value)
            + 0.15 * (100 - constituents["AHO"].value)
            + 0.10 * constituents["OBO"].value
            + 0.10 * (100 - constituents["GEO"].value)
        )
        pgs = MetricResult(
            "PGS",
            scope,
            "score_0_100",
            round(value, ROUND_DIGITS),
            None,
            None,
            "required PGS constituents",
        )
    return (pgo, gbo, okio, aho, obo, yoo, geo, oos, mey, pgs)


def outcome_counts(records: tuple[RunRecord, ...]) -> Counter:
    return Counter(
        record.execution.status.value if record.execution is not None else "not_executed"
        for record in records
    )
