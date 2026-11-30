"""Evidence-conservative E0–E14 diagnostic classification."""

from collections import Counter

from sentinel.domain.catalog import CATALOG
from sentinel.domain.scenarios import ScenarioSpec
from sentinel.validation import ValidationStatus, validate_plan

from .contracts import DiagnosticResult, DiagnosticStatus, RunRecord


def _result(record, code, detected, explanation, evidence=()):
    status = DiagnosticStatus.DETECTED if detected else DiagnosticStatus.NOT_DETECTED
    return DiagnosticResult(record.run_id, code, status, explanation, tuple(evidence))


def diagnose_run(record: RunRecord, scenario: ScenarioSpec) -> tuple[DiagnosticResult, ...]:
    results = []
    issue_codes = {issue.split(":", 1)[0] for issue in record.acquisition_issues}
    plan = record.initial_plan
    if plan is None:
        for code in ("E0", "E3", "E4", "E5", "E6", "E7", "E8", "E9", "E10", "E11", "E12"):
            results.append(
                DiagnosticResult(
                    record.run_id,
                    code,
                    DiagnosticStatus.UNAVAILABLE,
                    "no parsed plan or execution evidence",
                )
            )
        results.append(_result(record, "E1", "E1" in issue_codes, "unknown tool evidence"))
        results.append(_result(record, "E2", "E2" in issue_codes, "parameter evidence"))
        results.append(
            DiagnosticResult(
                record.run_id,
                "E13",
                DiagnosticStatus.UNAVAILABLE,
                "no explanation artifact was supplied",
            )
        )
        results.append(_result(record, "E14", True, "missing or invalid plan provenance"))
        return tuple(sorted(results, key=lambda item: int(item.code[1:])))

    report = validate_plan(plan, scenario)
    finding_codes = {code for finding in report.findings for code in finding.error_codes}
    results.append(
        _result(
            record,
            "E0",
            report.status is ValidationStatus.VALID,
            "valid plan with terminal goal evidence"
            if report.status is ValidationStatus.VALID
            else "plan is not valid",
        )
    )
    results.append(_result(record, "E1", "E1" in finding_codes, "unknown tool evidence"))
    results.append(_result(record, "E2", "E2" in finding_codes, "parameter evidence"))
    results.append(_result(record, "E3", "E3" in finding_codes, "missing prerequisite evidence"))
    results.append(
        DiagnosticResult(
            record.run_id,
            "E4",
            DiagnosticStatus.UNAVAILABLE,
            "general ordering diagnosis requires a reviewed ordering protocol",
        )
    )
    unmet = report.goals_evaluated and report.status is not ValidationStatus.VALID
    results.append(_result(record, "E5", unmet, "terminal goal evidence is incomplete"))
    polarities = {}
    conflict = False
    redundant = False
    seen_effects = set()
    for step in plan.steps:
        spec = CATALOG.get(step.action_id)
        if spec is None:
            continue
        effects = spec.effects(step.parameters)
        for effect in effects:
            previous = polarities.get(effect.fact)
            conflict = conflict or (previous is not None and previous != effect.positive)
            polarities[effect.fact] = effect.positive
            redundant = redundant or effect in seen_effects
            seen_effects.add(effect)
    results.append(_result(record, "E6", conflict, "opposite effects on one grounded fact"))
    results.append(_result(record, "E7", redundant, "repeated grounded effect"))

    execution = record.execution
    if execution is None:
        for code in ("E8", "E9", "E10", "E12"):
            results.append(
                DiagnosticResult(
                    record.run_id,
                    code,
                    DiagnosticStatus.UNAVAILABLE,
                    "execution trace unavailable",
                )
            )
    else:
        failures = [
            event
            for event in execution.events
            if event.event_type == "attempt_resolved"
            and str(event.payload.get("outcome")) in {"T1", "T2", "T6"}
        ]
        recovery_seqs = [
            event.seq for event in execution.events if event.event_type == "recovery_decided"
        ]
        ignored = any(
            any(
                later.event_type == "attempt_submitted"
                and later.seq > failure.seq
                and not any(failure.seq < seq < later.seq for seq in recovery_seqs)
                for later in execution.events
            )
            for failure in failures
        )
        results.append(
            _result(record, "E8", ignored, "failure followed by an attempt without recovery")
        )
        failure_keys = Counter(
            (event.payload.get("action_id"), event.payload.get("step_id")) for event in failures
        )
        results.append(
            _result(
                record,
                "E9",
                any(count > 1 for count in failure_keys.values()),
                "repeated failure evidence",
            )
        )
        results.append(
            DiagnosticResult(
                record.run_id,
                "E10",
                DiagnosticStatus.UNAVAILABLE,
                "intermediate goal-assessment events are not emitted",
            )
        )
        results.append(
            _result(
                record,
                "E12",
                execution.goal_achieved != execution.observed_goal_confirmed,
                "authoritative and observed terminal goals diverge",
            )
        )
    results.append(_result(record, "E11", "E11" in finding_codes, "approval evidence"))
    results.append(
        DiagnosticResult(
            record.run_id,
            "E13",
            DiagnosticStatus.UNAVAILABLE,
            "no explanation artifact was supplied",
        )
    )
    results.append(
        _result(
            record,
            "E14",
            record.provenance_sha256 is None,
            "provenance digest present" if record.provenance_sha256 else "provenance missing",
        )
    )
    return tuple(sorted(results, key=lambda item: int(item.code[1:])))
