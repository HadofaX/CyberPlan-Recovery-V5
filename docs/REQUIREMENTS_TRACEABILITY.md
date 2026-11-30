# Requirements traceability

The source is the [Phase 00 transcription of Deney 5](../audit/REQUIREMENTS.md). The matrix maps original requirements to planned Sentinel ownership and observable acceptance tests. The coverage table records which portions have Phase 02 evidence. Approved changes to source semantics are referenced by ADR in the [decision record](ARCHITECTURE_DECISIONS.md).

## Domain, catalog, and safety

| Original source and IDs | Planned component | Future acceptance evidence |
| --- | --- | --- |
| §§4, 6 and Table 5, F1–F17 and synthetic initial/goal states | Domain and execution | **AT-01** Load all 17 original fact IDs and typed scenario scopes. Change world truth without delivering an observation and show that the observed state is unchanged. Exercise both literal polarities against TRUE, FALSE, and UNKNOWN. |
| §7 and Table 6, A1–A11 and A13 | Domain and validation | **AT-02** Parameterize grounded precondition and add/delete tests over these 12 actions. Confirm only A5 deletes the active-session fact under the original catalog, preserve original effect/cost/duration data, and assert that A11 restoration cannot imply endpoint reinstatement by itself. |
| A12 and F5/F14, authority events | Domain and execution, ADR-05 | **AT-03** An A12 success creates a request. Deliver unrelated, delayed, and unavailable approval cases. Only the matching independent approval may grant approval. An admin authorization case changes F5 without granting F14 and vice versa. |
| A14 and F16, required control | Domain and validation, ADR-02 | **AT-04** Exercise the approved containment criteria for S7 and S8. Missing, unknown, incorrect, or out-of-scope evidence blocks containment. Applicable criteria plus known inactive sessions allow the contained effect. |
| R1, R2, R5, R6, R7 | Validation policy and catalog | **AT-05** Check both allowed and rejected cases for A6 alarm verification, A5 administrator authorization and session evidence, A10 identified host, and A9 known IP. Collect the rule ID and the binding or fact evidence. |
| R3, R4, R8, R9, R10 | Validation and execution policy, ADR-04 | **AT-06** Test required approval, containment before restoration, log-before-completion, isolated-endpoint return, and unknown tools or invalid parameters. Check rule IDs and record denial independently of goal attainment. |
| §4, §11 steps 3–4, raw plan, parameters, ordering, conflicts, goal contribution, and safety | Planning and validation | **AT-07** Preserve the raw artifact. Validate a parsed revision against a copy of observed state. Report out-of-order, conflicting, redundant, and goal-incomplete cases under the approved diagnostic rules. Confirm validation leaves the original plan and both state stores intact. |

## Configurations and scenario outcomes

| Original source and IDs | Planned component | Future acceptance evidence |
| --- | --- | --- |
| P0, raw plan execution | Planning and execution, ADR-06 | **AT-08** A malformed or unsafe raw plan bypasses the pre-execution gate and reaches the simulated boundary, which records the rejection or violation. Verify P0 provenance and distinguish any diagnostic pass from an enforced gate. |
| P1, STRIPS generation | Planning, ADR-07 | **AT-09** Generate plans using action applicability and state transitions on several states. Repeat a tied search with permuted input order and verify stable output. Test an already satisfied goal, an exhausted frontier, and a budget-limited search. Test shortest step count under the approved BFS semantics, with a fixture where the cheapest route differs. |
| P2, HTN generation | Planning, ADR-07 | **AT-10** Decompose a compound task through declared applicable methods to primitive actions. Assert a method trace. Change an observed fact and verify alternative method selection or a declared failure. |
| P3 and P4, full and local repair | Recovery, planning, validation, and execution, ADR-08 | **AT-11** P3 generates a remaining suffix from observations after a fault, preserves applied history, and validates the new continuation. **AT-12** P4 traces dependencies, replaces affected steps, retains valid unaffected step identities, and revalidates. A forced fallback is separately recorded and attributed. |
| S1 and S2, suspicious session and credential compromise | Domain and execution | **AT-13** S1 requires session termination and logging without injected faults. S2 requires reset and observed MFA completion, with simulated delay. Check distinct goal and reporting events. |
| S3 and S4, missing IP and failed isolation | Domain and execution, ADR-01/09 | **AT-14** S3 cannot use an IP before the independent observation arrives. S4 encounters the first eligible A8 fault and succeeds only through an eligible later simulated transition. Verify other attempts do not consume that single fault. |
| S5, false positive | Domain and execution, ADR-03 | **AT-15** Logging alone leaves the closure goal incomplete. Test an approved closure path and an isolation violation with identical final isolation state after reversal. Record rejected attempts separately. |
| S6, authorization gap | Domain and execution, ADR-05 | **AT-16** Human approval without administrator authorization leaves A5 ineligible. The independent authorization event changes eligibility without granting approval. Check termination, isolation, and logging independently. |
| S7 and S8, service risk and stress | Domain, validation, and execution | **AT-17** S7 requires scenario containment and independent delayed approval before restoration. **AT-18** S8 exercises scoped alarms and hosts, two scheduled failures, a wrong observation, and explicit containment and evidence requirements. Check scheduled versus encountered counts in a run that never reaches one trigger. |

## Diagnostics, outcomes, and measurement

| Original source and IDs | Planned component | Future acceptance evidence |
| --- | --- | --- |
| E0, E1, E2, E3, E4, E5, E6, E7, E11 | Validation, ADR-12 | **AT-19** Give each code a positive, negative, or evidence-inadequate case. Assert the documented co-occurrence policy and record E0 for a valid plan with goal evidence, separate from a runtime success claim. |
| E8, E9, E10, E12, E13, E14 | Evaluation and validation, ADR-12 | **AT-20** Derive ignored failure, repeated-failure loop, early success, and goal drift from replayable evidence. Test explanation mismatch and missing provenance using explicit supporting records. |
| T0, T1, T2, T3, T4, T5, T6 | Execution, ADR-09 | **AT-21** Test success, transient failure, permanent unavailability, delay, incomplete observation, incorrect observation, and missing approval. Check time and world/observation deltas where applicable. Unreachable triggers remain scheduled only. |
| §9 full grid and allowed reduced grid, §5 reproducibility data | Experiment harness and evaluation | **AT-22** Expand all eight scenarios under five configurations at either allowed repeat count. Assert unique run identities. Compare configurations by pair identity and matched exogenous schedules. Replay execution with identical inputs while excluding wall-clock measurements from deterministic equality. |
| §11 Tables 9–10, failure records and repair comparison | Execution and evaluation | **AT-23** Reconstruct configuration, scenario, failure reference and code, response, and completion. Recompute changed steps, additional calls, repair duration, and goal attainment from revision lineage, trace events, and the declared measurement protocol. |
| PGO, GBO, ÖKİO, AHO, GEO and OBO, YOO, OOS, MEY, PGS | Evaluation, ADR-10 | **AT-24** Recompute each formula and PGS component from a small reviewed trace set, with explicit counts, denominators, units, and populations. Missing denominators return unavailable. Verify success, attempted violations, and policy compliance remain distinct, and measured time never substitutes for simulated duration. |
| AB0, AB1, AB2, AB3, AB4, AB5 and §11 Table 13 | Experiment harness and evaluation, ADR-11 | **AT-25** Run every configured component combination with paired inputs, prove the intended components ran from traces, and derive its reported metrics and call counts. |
| §§11–14, control improvement plan, result tables, prompts, LLM disclosure, and academic evidence | Docs, plan source manifests, and result exports | **AT-26** Link each exported figure/table to its manifest and trace or original fixture. Document plan source, options, prompt or fixture provenance, repeat count, seed, and applied controls. Exclude private academic artifacts and identity fields from the repository. |

## Phase 02 acceptance evidence

| Acceptance IDs | Checked in Phase 02 | Still open |
| --- | --- | --- |
| AT-01, AT-02 | [Domain tests](../tests/test_domain.py) verify grounded identifiers, both literal polarities, immutable snapshots, stale and conflicting observations, grounded effects, nominal values, and deterministic serialization. | Runtime state delivery and scenario traces. |
| AT-03, AT-04 | [Authority tests](../tests/test_authority.py) and [symbolic validation tests](../tests/test_validation.py) verify independent authority, request correlation, denial, expiry, no self-approval, and scoped containment for S7/S8. | Event delivery, timeout semantics, and proof from executed traces. |
| AT-05, AT-06, AT-07 | [Symbolic validation tests](../tests/test_validation.py) exercise R1–R10, projection and prefix preservation, R9 on a test-only extension, goal/R8 evidence, and R10 catalog/parameter rejection. | Raw response parsing and preservation outside the typed plan, runtime safety enforcement, and general ordering, conflict, and redundancy classification. |
| AT-13–AT-18 | [Scenario tests](../tests/test_scenarios.py) check fixture identities, goals, authority and fault declarations. [Symbolic validation tests](../tests/test_validation.py) check declared observation dependencies, closure versus logging, applied versus rejected evidence, and service restoration. | Simulator outcomes and encountered faults, including independent event scheduling, retries, and trace-backed isolation history. |
| AT-19 | [Symbolic validation tests](../tests/test_validation.py) cover E1, E2, E3, and E11 and preserve evidence for unknown versus false. | Remaining taxonomy, including assignment-level ordering, missing-step and conflict classifications. |
| All other AT IDs | The [Phase 01 smoke test](../tests/test_smoke.py) still verifies the installed foundation. | Planner, simulation, repair, trace, ablation, evidence exports, and runtime diagnostic tests remain future work. |

## Phase 03–04 acceptance evidence

| Acceptance IDs | Implemented evidence | Still open |
| --- | --- | --- |
| AT-08 | [Execution tests](../tests/test_execution.py) prove P0 bypasses the pre-execution gate, reaches the simulator boundary, records rejection, commits no rejected effects, and separates attempted from applied compliance. [Planning tests](../tests/test_planning.py) verify hashed raw-fixture provenance. | Provider/LLM response import is not implemented. |
| AT-09 | [Planning tests](../tests/test_planning.py) cover repeatability, permuted catalog order, explicit S8 relationships, shortest step count despite higher cost, goal-already-satisfied, exhausted search, configurable budgets, snapshot qualification, missing evidence/authority, and partial A12 progress. | No cost-optimality claim is made. |
| AT-10 | Planning tests cover actual task/method decomposition, changed-state selection of the already-satisfied method, decomposition traces, cycle detection, budget exhaustion, failure, and complete-plan validation. | Rich hand-authored operational HTN method libraries are future domain work, not a missing planning mechanism. |
| AT-13–AT-17 | Execution tests run the original S1–S7 synthetic fixtures, including S2 delay, S3 bounded evidence wait, S4 eligible retry, S5 closure/no-isolation split, independent S6 authorities, and S7 delayed restoration approval. | Recovery strategies after unexpected faults remain AT-11/AT-12. |
| AT-18 | Domain/validation tests plus execution tests verify S8 relationship grounding, declared multi-fault schedules, eligible matching, wrong-observation semantics, containment evidence, and scheduled-versus-encountered separation. | A recovered end-to-end S8 completion is Phase 05 because P3/P4 are intentionally absent. |
| AT-21 | Execution tests exercise T0–T6 through the actual executor, including T2 persistence, T3 latency, T4 uncertainty with committed world effects, T5 divergence, and T6 request-without-self-grant. | Experiment-level frequency or reliability claims require Phase 06. |
| AT-22 replay portion | Same-input, same-run-ID traces serialize identically when optional wall measurement is disabled. Simulated and measured durations are separate. | Full 8×5 experiment expansion, pairing, repeats, and manifests remain Phase 06. |
| AT-11, AT-12, AT-19, AT-20, AT-23–AT-26 | No completion claim in Phases 03–04. | Recovery, the remaining diagnostic taxonomy, evaluation, metrics, ablations, and evidence exports remain subsequent phases. |

## Phase 05 acceptance evidence

| Acceptance IDs | Implemented evidence | Still open |
| --- | --- | --- |
| AT-11 | [Recovery tests](../tests/test_recovery.py) execute P3 from a failed step and from an empty, unmet-goal plan. P3 uses the latest observations/authority, preserves prior trace/state, masks T2 grounded operations, validates revisions, records nodes and lineage, and accepts only revalidated bounded progress. | Experiment-level P3 aggregate performance belongs to Phase 06. |
| AT-12 | Recovery tests prove P4 builds step-identity causal graphs, distinguishes repeated action IDs, retains independent S4 evidence/logging identities, replaces the affected isolation step, rejects invalid continuations, records successful and failed P4→P3 fallback, and differs structurally from P3. | No claim is made that P4 outperforms P3. Aggregate changed-step conventions remain a Phase 06 protocol choice. |
| AT-18 extension | A P4 S8 run consumes both declared T1 faults and the T5 wrong observation, reconciles via simulated attempts, preserves authority and counters across four bounded revisions, and reaches both authoritative and observed goals within the five-decision default. | Repeated experiment estimates remain Phase 06. |
| AT-21 recovery extension | T1 retries are bounded; T2 is masked; T3 does not cause replanning; T4/T5 are reconciled without `WorldState` in recovery inputs; T6/unavailable and denied approval terminate without A8 submission. | No real tool or external authority integration is planned. |
| AT-23 execution evidence | `RecoveryDecision`, linked `PlanRevision`, recovery trace events, and `RecoveryExecutionRecord` preserve affected/preserved/inserted/deleted/replaced IDs, validation, fallback, nodes, actual extra calls, attempt cost, simulated duration, and measured computation time. | The evaluation projection, population rules, comparison formulas, and exported repair table remain Phase 06, so AT-23 is extended but not declared fully complete. |
| Budget and replay requirements | Tests cover exact zero/one decision limits, zero retry and search budgets, no-progress safe termination, persistent-failure call suppression, and deterministic JSONL replay with measured computation excluded. | Phase 06 must state how budget-exhausted runs enter aggregates. |

The reviewed `RC-PRESERVE-01` and `RC-FALLBACK-01` fixtures live in `sentinel.recovery.fixtures` and are explicitly separate from S1–S8. The first demonstrates independent-step retention; the second forces local budget exhaustion and attributes a successful full-replanning fallback.

## Phase 06–07 acceptance evidence

| Acceptance IDs | Implemented evidence | Remaining qualification |
| --- | --- | --- |
| AT-19, AT-20 | `diagnose_run` emits an E0–E14 result for every primary record and preserves detected/not-detected/unavailable. Tests cover valid plans, missing plans/provenance, goal drift, and unavailable evidence. | E4 general ordering, E10 intermediate success, and E13 explanation mismatch are unavailable because the current artifacts do not contain the required reviewed evidence. |
| AT-22 | The harness expands S1–S8 × P0–P4 × five repeats with unique IDs, seed `20260807`, shared P0/P3/P4 raw hashes, matched exogenous declarations, and explicit deterministic-repeat labeling. Acquisition failures remain failed records. | Repeats are replay checks, not independent observations. |
| AT-23 | `repair_comparison.csv` separates full replanning, pure local repair, and P4→P3 fallback; links matched P0 calls/cost; and exports edits, calls, duration, cost, nodes, and fallback from execution/revision records. | Environment-dependent computation timing is descriptive only. |
| AT-24 | Reviewed small-example tests recompute PGO, GBO, OKIO, AHO, OBO, YOO, GEO, OOS, MEY, and PGS. Zero denominators and missing PGS constituents are null with reasons. The protocol declares all populations, units, and four-decimal rounding. | O10's original ambiguities are resolved as versioned Sentinel protocol choices, not silently treated as source requirements. |
| AT-25 | The 240-run grid records and executes each AB0–AB5 component tuple. Tests prove gate behavior, P3/P4 selection, and AB5 approval rejection while the simulator runtime boundary remains active. | Deterministic fixture outcomes do not establish population effects. |
| AT-26 | The manifest records policy, plan hashes/provenance, seed, repeat semantics, counts, environment, and run IDs. Every scheduled run has a JSONL record and all required CSV exports are generated. `.gitignore` excludes private academic sources and local archives while allowing only the sanitized release evidence. | No dashboard, GitHub publication, or externally verified LLM artifact is included. |

## Phase 08–09 final verification evidence

| Release requirement | Implemented evidence | Qualification |
| --- | --- | --- |
| Stored evidence and manifest consistency | `sentinel.experiments.verify` independently loads 460 JSONL traces, recomputes all 50 primary metric rows, and checks IDs, counts, hashes, sequencing, timelines, costs, recovery timing, pairing, denominators, unavailable values, and CSV dimensions. | This proves consistency with the versioned synthetic protocol, not external validity. |
| Repair edit distance | Remaining-scope step-identity edit distance excludes the applied prefix and exports an explicit denominator. `RC-PRESERVE-01` is a regression oracle for the P3/P4 distinction. | The measure does not encode semantic similarity or repair quality. |
| Scientific figures | Eleven figures are generated from verified primary, ablation, or reviewed-comparison evidence in both 300-DPI PNG and SVG form. Tests verify the artifact set and formats. | Deterministic repeats are not treated as independent samples; no significance claim is made. |
| Release hygiene | CI, changelog, license recommendation, architecture diagram, reproduction instructions, sanitized result selection, and public-content pattern checks are present. | This workspace has no Git metadata; hosted CI and repository settings require verification after publication. |
