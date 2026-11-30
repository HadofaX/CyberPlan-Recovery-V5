# Phases 06–07 implementation report

This report is completed from the generated Phase 06–07 artifacts. See the [experiment protocol](EXPERIMENT_PROTOCOL.md) for populations, formulas, units, and limitations.

## Implemented

- Authoritative simulator transition guards, unique per-attempt observation IDs, hidden-state/schedule redaction, baseline-relative versus post-recovery call accounting, and explicit pure-local/fallback attribution.
- Offline JSON plan import with parameter validation, raw preservation, hashes, prompt/model/source/configuration provenance, a provider protocol with no bundled network provider, and a reusable agent-visible prompt.
- Deterministic primary, ablation, and reviewed-comparison grids with paired inputs, acquisition-failure records, manifest generation, trace-derived metrics/diagnostics, and portable JSONL/CSV exports.
- Actual AB0–AB5 preflight/recovery compositions while retaining the independent runtime safety boundary.

## Generated evidence

The offline CLI generated 200 primary, 240 ablation, and 20 reviewed comparison records under `results/phase06_07`, with 460 JSONL files. The primary grid produced 140 authoritative and 140 observed goal attainments, zero attempted/applied safety violations, 50 recorded acquisition failures (25 each for P1 and P2), and 10 blocked P0 runs. P3 and P4 completed all 40 scheduled primary cases; S8 encountered all three declared faults in every P3/P4 repeat.

| Configuration | Acquired/executed | GBO | OBO | YOO | OOS (mean measured repair ns) | MEY | PGS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| P0 | 40/40 | 75.0 | 0.0 | unavailable | unavailable | unavailable | 66.25 |
| P1 | 15/15 | 37.5 | unavailable | unavailable | unavailable | unavailable | unavailable |
| P2 | 15/15 | 37.5 | unavailable | unavailable | unavailable | unavailable | unavailable |
| P3 | 40/40 | 100.0 | 100.0 | 100.0 | 1,897,995,850 | 275.0 | 83.75 |
| P4 | 40/40 | 100.0 | 100.0 | 39.1304 | 38,892,500 | 275.0 | 83.75 |

Phase 08 verification corrected YOO so the already-applied prefix is not counted as a deletion. P3 and P4 have identical primary success, cost-overhead, and PGS values on these deterministic fixtures. P4 changed fewer remaining-scope identities and its measured repair computation was lower in this execution, but environment-dependent timing plus repeated identical inputs do not establish general P4 superiority.

`RC-PRESERVE-01` recorded five P3 full replans and five pure P4 repairs; P4 retained the declared independent step identities. `RC-FALLBACK-01` recorded five explicit P4-to-P3 fallbacks. No fallback occurred in the primary S1–S8 grid.

The actual ablation goal counts were AB0 30/40, AB1 30/40, AB2 25/40, AB3 35/40, AB4 35/40, and AB5 15/40. AB2–AB4 had five preflight rejections each; AB5 had 25. AB0/AB1 PGS was 66.25, AB2 62.5, AB3/AB4 80.0, and AB5 unavailable because a required PGS constituent had no denominator. Every ablation reported zero attempted and applied safety violations at the independent simulator boundary.

Final verification: 113 pytest tests passed; Ruff lint and format checks passed; `pip check` reported no broken requirements. The initial editable-install refresh could not run in isolated mode because this environment has no network/build-backend package, so the grid was executed through the equivalent installed module entry point: `python -m sentinel.experiments.cli`.

## Limitations

The manual raw artifacts are not verified LLM generations. Repeats are deterministic replays rather than independent samples. T5 is identified from a simulator outcome signal. E4, E10, and E13 are unavailable in the current exports, and acquisition failures make additional diagnoses unavailable. Measured nanosecond timings are environment-dependent. The causal GEO classifier is symbolic and does not supply missing diagnostic evidence. No external API, real cybersecurity operation, dashboard, publication, or reliability claim is included.
