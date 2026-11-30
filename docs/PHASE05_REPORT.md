# Phase 05 implementation report

## Implemented

P3 full replanning now regenerates only the remaining plan from the live observed and authority state. It preserves the executed trace and simulator state, masks exact grounded T2 operations, uses a configurable BFS budget, validates every replacement, and can execute a revalidated partial plan when external evidence or authority is still pending.

P4 SD-YPO is a separate algorithm. It constructs grounded fact, policy, state-change, request, and authority dependencies using unique step IDs; computes the failed step's downstream scope; retains currently valid independent steps with their identities; searches replacements/insertions; splices a new revision; and revalidates it. Local failure can invoke P3 only through an explicitly attributed fallback decision. P4 is not assumed or forced to outperform P3.

The executor now continues inside one live run across revisions. World and observed state, clock, authority, pending/deferred events, consumed faults, attempt ordinals, persistent masks, isolation history, costs, and immutable events are never reinitialized. Recovery triggers on relevant failures, uncertain/incorrect observations, or plan exhaustion with unmet observed goals.

Default limits are five recovery decisions, two retries per grounded operation, and 50,000 expansions per search. Zero budgets are valid and enforced exactly. Repeated state/signature recovery terminates as no progress.

## Fault behavior

| Outcome | Recovery behavior |
| --- | --- |
| T1 | Retry/repair subject to the grounded-operation retry limit. |
| T2 | Mask the exact grounded operation immediately; no futile repeat call. |
| T3 | Await the pending simulated response and continue without replanning. |
| T4 | Retry or repair from UNKNOWN observation; authoritative state is not supplied to recovery. |
| T5 | Reconcile through a later permitted simulated attempt; recovery receives no hidden world state. |
| T6 | Preserve the request, wait only within bounds, honor denial/unavailability, and never bypass approval. |

## Evidence

Each decision records original/revised plans, requested/used strategy, trigger, affected and preserved IDs, insertions/deletions/replacements, search nodes, validation, measured computation time, and fallback. Per-revision execution records contain actual additional tool calls, simulated duration, and attempt cost. Deterministic trace replay excludes measured computation fields.

The reviewed `RC-PRESERVE-01` fixture demonstrates that P4 retains independent S4 evidence and logging steps while P3 replaces the suffix. `RC-FALLBACK-01` forces a zero-node local search and records a successful P4→P3 fallback. Both are labeled separately from S1–S8.

The S8 P4 acceptance run encounters all declared faults (`S8.session.first`, `S8.evidence.wrong`, and `S8.isolation.first`) and completes ground-truth and observed goals in four recovery decisions without fallback.

## Verification

Final repository checks:

```console
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
python -m pip check
```

Actual results: 102 passing tests, no Ruff lint violations, all files formatted, and no broken installed requirements.

AT-11 and AT-12 are complete. AT-18 is extended with end-to-end multi-fault recovery. AT-23 now has runtime evidence contracts and trace fields, but its evaluation projection and comparison protocol remain Phase 06 work.

## Remaining limits and experiment-phase handoff

- Recovery uses deterministic BFS/catalog behavior; it does not add probabilistic diagnosis or an LLM.
- P4's causal graph models grounded symbolic and authority dependencies, not arbitrary temporal/resource constraints.
- If a T5 report incorrectly confirms a goal and no fault/outcome signal is available, recovery cannot safely consult hidden truth. Current declared T5 is detected at resolution and reconciled immediately.
- Measured recovery computation time is environment-dependent and must not be used as simulated duration.
- Full experiment manifests, repeat/pair design, metrics, AB0–AB5 execution, result exports, dashboard, and reliability claims remain unimplemented.

The repository is ready for the experiment/evaluation phase after the metric protocol, pairing/repeat policy, unavailable-denominator rules, ablation matrix, and manifest schema are reviewed.
