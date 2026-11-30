# Experiment and measurement protocol

This document fixes the Phase 06–07 protocol before interpreting the generated tables. All operations are deterministic, in-process simulations over synthetic entities. The archived raw plans are reviewed manual fixtures; they are not represented as verified LLM outputs.

## Populations and pairing

The primary grid is S1–S8 × P0–P4 × five repeats (200 scheduled runs). Seed `20260807` is recorded, but the current fixtures and algorithms contain no randomized input generator. The five repeats are deterministic replays and are not independent samples. Within each scenario/repeat pair, P0, P3, and P4 receive the same raw artifact, initial world, initial observations, authority, scheduled external events, and fault declarations. P1 and P2 independently run BFS and HTN. A planner failure is an acquisition failure and is never replaced with a raw or successful plan.

The ablation grid is S1–S8 × AB0–AB5 × five repeats (240 scheduled runs). The separate reviewed comparisons are `RC-PRESERVE-01` and `RC-FALLBACK-01` × P3/P4 × five repeats (20 scheduled runs). They are synthetic algorithm-comparison fixtures, not members of S1–S8.

Default policies are five recovery decisions, two retries per grounded operation, 50,000 search expansions per search, and 20 simulated ticks of bounded evidence/authority waiting. P0 bypasses the symbolic pre-execution gate. Every configuration still passes through the simulator's authoritative safety boundary. Partial progress is accepted only as a revalidated applicable prefix. Termination is explicit for gate rejection, exhausted budgets, no solution, or repeated no-progress state.

## Original metrics

Rates and scores are reported in percent and rounded once to four decimal places after aggregation. Counts are not rounded. Cost uses the catalog's nominal dimensionless cost units. Simulated duration uses ticks. Measured computation uses monotonic nanoseconds and is never substituted for simulated time.

| Metric | Implemented numerator and denominator |
| --- | --- |
| PGO | Valid acquired plans / acquired plans. Acquisition failures are reported separately because no plan exists to validate. |
| GBO | Scheduled runs with authoritative goal attainment / all scheduled runs. Acquisition and preflight failures therefore count as unsuccessful. |
| OKIO | Acquired plans with at least one evidenced precondition violation / acquired plans with precondition evidence. |
| AHO | Acquisition attempts with an evidenced nonexistent tool or parameter / acquisition attempts with structural diagnostic evidence. Wrong entity bindings are parameter errors. |
| OBO | Goal-achieving runs with at least one recovery decision / executed runs requiring repair. A run requires repair after T1, T2, T4, T5, T6, or a non-completed terminal state. |
| YOO | Sum of step-identity Levenshtein edits within each recovery decision's unexecuted scope / sum of the larger original-scope or revised-plan length for those decisions. Applied prefixes are excluded. |
| GEO | Backward-causal noncontributing actions / actions in acquired plans with causal evidence. |
| OOS | Actual recovery-algorithm computation nanoseconds / successfully repaired runs. Revised-plan simulated execution duration remains a separate field. |
| MEY | Sum(repaired run cost − matched P0 cost) / sum(matched positive P0 cost) × 100, for successfully repaired runs. |
| PGS | `0.30×GBO + 0.20×PGO + 0.15×(100−OKIO) + 0.15×(100−AHO) + 0.10×OBO + 0.10×(100−GEO)`. |

An undefined or zero denominator yields JSON/CSV null plus an availability explanation. PGS is unavailable whenever any required constituent is unavailable. O10 remains relevant: the original specification did not define several populations, so these choices are versioned as `sentinel.metrics.v1` rather than presented as uniquely implied by Deney 5.

## Additional evidence

Per-run exports distinguish attempted and applied safety violations, observed and authoritative goals, calls and retries, post-recovery calls, additional calls relative to the matched P0 run, recovery decisions, search expansions, edit distance, fallback count, simulated duration, measured execution/recovery computation, actual attempt cost, and scheduled/encountered faults. `pure_local_repair`, `p4_to_p3_fallback`, and `full_replanning` are separate comparison values.

T5 detection currently uses the simulator's declared `T5` outcome signal. Recovery is given the delivered incorrect observation and the outcome code, but not authoritative world values, hidden fact-key snapshots, or future observation/authority/fault schedules. This does not demonstrate detection of an unlabelled real-world incorrect observation.

E0–E14 diagnoses are evidence-conservative. E4 remains unavailable without an approved general ordering classifier, E10 without intermediate goal-assessment events, and E13 without an explanation artifact. No diagnostic is inferred from missing evidence.

## Ablations

AB0 has no symbolic pre-execution validation; AB1 validates tool names/parameter structure; AB2 adds catalog preconditions; AB3 adds full replanning; AB4 adds local repair; and AB5 adds a pre-execution human-approval gate to AB4. The harness records the executed component tuple and preflight result for every run. Gate rejection is distinct from runtime safety enforcement, which remains active for every accepted run.

## Reproduction and exports

From an installed checkout, run:

```console
python -m sentinel.experiments.cli --output results/phase06_07
```

The command writes `experiment_manifest.json`, one JSONL file per scheduled run, `experiment_runs.csv`, `general_metrics.csv`, `repair_comparison.csv`, `ablation_results.csv`, `scenario_results.csv`, and `diagnostic_results.csv`. The manifest contains hashes for all raw plan fixtures and explicitly marks them as not verified LLM-generated.
