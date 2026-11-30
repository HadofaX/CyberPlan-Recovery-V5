# Phase 03–04 implementation report

## Completed implementation

Phase 03 adds deterministic grounded action generation, step-count BFS with a configurable 50,000-node default budget, dynamic HTN task/method decomposition, structured statuses and diagnostics, stable generated plan/step IDs, and strict JSON raw-plan fixtures with SHA-256 provenance. Search identity includes semantic observed facts and scoped authority/request state. Complete generated plans are revalidated through the shared transition and policy layer.

Phase 04 adds an in-memory deterministic discrete-event simulator. It owns separate world, observation, and authority snapshots; bounded external-event waiting; scoped approval; eligible-attempt fault matching; T0–T6 semantics; actual-attempt cost and simulated time; optional separate wall time; immutable trace events and canonical JSONL export; P0 bypass with a simulator boundary; separate attempted/applied compliance; and notification-only recovery hooks.

The implementation performs no real cybersecurity operations, calls no external service, and uses no LLM API. No legacy result value is used as Sentinel evidence.

## Scenario execution coverage

| Fixture | Automated Phase 04 evidence |
| --- | --- |
| S1 | BFS plan executes to session termination and logging. |
| S2 | Credential reset/MFA plan completes; first A4 encounters the declared T3 delay. |
| S3 | A9 waits for the tick-2 SIEM observation; a shorter wait blocks while F11 remains UNKNOWN. |
| S4 | Approval arriving before A12 is deferred and independently reissued at request time; first eligible A8 receives T1 and a second eligible retry succeeds. |
| S5 | Explicit false-positive closure completes; protected-host isolation is rejected and recorded as attempted, not applied. |
| S6 | Independent administrator and human authority events survive delivery during A12; termination and isolation complete. |
| S7 | Control evidence and restoration approval are delivered during simulated execution before containment/restoration completes. |
| S8 | Explicit relations prevent cross-binding; scheduled faults remain distinct from encounters, and fixture execution reaches the declared first session failure. Existing validation tests cover complete scoped containment producers. |

## Acceptance evidence

AT-08, AT-09, AT-10, AT-13–AT-17, and AT-21 have automated implementation evidence. AT-18 has grounding, containment, fault, divergence, and scheduled/encountered evidence, but not recovered end-to-end completion because recovery is Phase 05. The deterministic replay portion of AT-22 is covered. AT-11/AT-12, the remaining AT-19/AT-20 taxonomy, full AT-22/AT-23, and AT-24–AT-26 remain open.

## Verification

Run from the repository root with the local Python 3.11+ environment:

```console
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
python -m pip check
```

Final command results are recorded as 88 passing tests, no Ruff lint violations, all files formatted, and no broken installed requirements.

## Limits and Phase 05 handoff

- `unsolvable` is relative to the current observed snapshot, authority state, grounded catalog, and finite search model. BFS does not claim cost optimality.
- The default HTN methods are generated producer decompositions over the catalog. The mechanism is real and dynamic, but richer incident-response method libraries remain future domain work.
- The executor exposes recovery context but does not replan, repair, or accept replacement suffixes.
- Experiment manifests, paired 8×5 orchestration, trace-derived evaluation metrics, ablations, and reliability claims remain Phase 06 work.
- Evidence expiry/retraction and a reviewed recovery response to denial/timeout remain design decisions.

Phase 05 can begin from immutable execution histories and the implemented recovery hook. It must add P3 full replanning and P4 causal local repair with revision lineage, preserved applied history, continuation revalidation, budgets, and explicit fallback records.
