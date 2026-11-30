# Implementation plan and acceptance criteria

Phase 01 established packaging and development checks. Phase 02 implements the domain, versioned scenarios, scoped authority, and symbolic validation. The [traceability matrix](REQUIREMENTS_TRACEABILITY.md) records test coverage and which acceptance criteria still depend on future modules.

| Stage | Scope | Acceptance criteria |
| --- | --- | --- |
| Phase 02 Domain and validation | Implemented typed facts, separate snapshots, action catalog, scoped authority, S1–S8 version 1, and symbolic projection that stops on the first blocked step. | Domain and symbolic cases of AT-01–AT-07, AT-13–AT-18, and AT-19 have Phase 02 test evidence. Runtime portions and unimplemented diagnostic codes remain open. |
| Phase 03 Planning — implemented | Raw fixture provenance, deterministic grounded STRIPS BFS, dynamic HTN methods, explicit statuses, diagnostics, budgets, stable IDs, and complete-plan validation are implemented. | AT-09 and AT-10 have automated evidence. Search and decomposition use observations rather than hidden world or future schedules. Shortest-path claims refer only to step count in the declared BFS model. |
| Phase 04 Simulation and traces — implemented | The synthetic attempt boundary, external events, independent authority, P0 bypass, world/observation divergence, T0–T6, fault matching, cost/time accounting, immutable JSONL trace, and notification-only recovery hook are implemented. | AT-08, AT-13–AT-17, and AT-21 have runtime evidence. AT-18 is covered for scoped grounding, declared faults, wrong observations, and scheduled/encountered separation, but end-to-end S8 recovery remains Phase 05. Deterministic replay excludes optional measured wall time. |
| Phase 05 Recovery — implemented | Integrated failure/unmet-goal monitoring, P3 full replanning, P4 grounded dependency repair, bounded retry/wait/search, T2 masking, revalidation, revision lineage, and explicit fallback. | AT-11 and AT-12 have automated evidence. S8 completes through all three declared faults. Traces retain applied history and attribute affected/preserved/inserted/deleted/replaced steps plus actual recovery calls, cost, time, nodes, and fallback. |
| Phases 06–07 Evaluation, plan source, and ablation — implemented | Offline plan import/provenance, 200 primary runs, 240 actual ablations, 20 reviewed comparisons, trace-derived metrics/diagnostics, manifests, JSONL/CSV exports, and a portable CLI. | AT-22–AT-26 have automated and generated-artifact evidence. AT-19/AT-20 are evidence-conservative: E4, E10, and E13 remain unavailable without new diagnostic artifacts. No dashboard or external provider is included. |
| Phases 08–09 Verification and release candidate — implemented | Independent stored-trace recomputation, corrected remaining-scope edit distance, scientific PNG/SVG figures, release documentation, sanitized evidence selection, and CI configuration. | 116 tests plus clean-install verification pass. Git hosting checks, institutional/license approval, and external-validity research remain outside the workspace. |

AT-03 and AT-04 may require simulator integration in Phase 04 to test delivery and timing. Phase 02 covers the corresponding state and policy contracts with synthetic inputs. Evidence-dependent diagnostic cases consolidate when the relevant planner, simulator, and trace events exist.

## Post-release research constraints

- Review the generated deterministic evidence before adding varied-input statistical experiments; five identical replays are not independent samples.
- Keep any external plan provider optional and archive exact raw responses with provider provenance. Do not relabel the current manual fixtures.
- Version any change to the published result schema and retain null/unavailable values.
- Add diagnostic artifacts before claiming E4, E10, or E13 classification coverage.
- Keep legacy Deney 5 values as audit evidence only. No P4-over-P3 performance assumption is permitted.
