# Data contracts

Phases 02–07 implement the domain, symbolic validation, planner, runtime trace, recovery, offline plan-source, experiment manifest, derived metric, and result-export records described below. Original identifiers remain available for traceability. The [domain model](DOMAIN_MODEL.md) records grounded facts and policies; the [experiment protocol](EXPERIMENT_PROTOCOL.md) fixes measurement populations and units.

## Domain and input records

| Implemented record | Selected fields | Contract |
| --- | --- | --- |
| `EntityRef` | `kind`, `entity_id` | Stable typed reference to a synthetic entity. Scenario definitions declare available entities and binding scope. |
| `FactKey`, `Literal` | Predicate ID and ordered entity bindings. A literal also specifies required truth. | Predicates keep their original F-code where applicable. Literals require TRUE or FALSE. UNKNOWN satisfies neither polarity. |
| `WorldState` | Grounded facts with Boolean values | Explicit fixture truth for in-scope facts. Agent code receives observations. Out-of-scope facts or malformed grounding are data errors. |
| `ObservedState`, `Observation` | Evidence per fact, revision, source and event IDs, source and delivery times, truth value | Absent evidence means UNKNOWN. Older source evidence is rejected. Conflicts at the newest equal source time remain UNKNOWN until newer evidence supersedes them. Projection copies the evidence store and marks predictions in the returned branch. |
| `ActionSpec`, `ActionStep` | Action ID, typed parameter schema, grounded prerequisite templates, add/delete effects, nominal cost and duration. Steps have IDs, bound arguments and an optional approval-request reference. | Preconditions are evaluated on the supplied observed state. Structurally invalid inputs that reach a step record produce R10 findings. Offline JSON parsing validates the same catalog and scenario scope. |
| `PolicyFinding` | Status, reason, optional step ID, rule IDs, error codes, evidence references, optional literal and observation | The report can retain multiple independently evidenced findings at the first blocked step. Track known invalidity, unmet goals, and insufficient evidence independently. |
| `ScenarioSpec` | Scenario ID/revision, entities, initial world and observed states, goals, containment criteria, scenario invariants, schedules, and synthetic authority issuers | Containment is decided from declared criteria and evidence. Closure and unwanted isolation are explicit for S5. Definitions reference original or registered extension identifiers. |
| `EscalationRequest`, `AuthorityEvent`, `AuthorityState` | Request ID, scoped target/category/incident, issue and delivery times, issuer, decision and validity interval | A12 creates a request. Only a separately supplied event from the allowed issuer can grant human approval. A matching request is required. Administrator events use a separate issuer and no approval-request binding. |
| `FaultDeclaration`, `ScheduledAuthority` | Scoped action, target, attempt ordinal, T-code and optional delay or reported literal. Authority declarations carry delivery time and event. | These define static case inputs. The validator never consumes them implicitly; the Phase 04 simulator schedules and delivers them deterministically. S3/S7 scheduled observations are ordinary `Observation` records with declared future delivery times. |
| `IsolationAttempt` | Host, evidence reference, applied flag | Already supplied historical evidence remains distinct from a symbolic projected attempt. Rejected isolation does not count as applied isolation. |

## Planner, validation, and recovery records

| Record | Current status and semantics |
| --- | --- |
| `PlanResult` | **Implemented.** Planner ID, status (`solved`, `unsolvable`, `budget_exhausted`), optional complete or partial plan, budget/work, qualification, diagnostics, validation, decomposition trace, and optional provenance. A solved result can contain an empty plan. Unsolvable is qualified by the current snapshot and finite search model. |
| `PlanRevision` | Plan ID, revision, parent revision, ordered steps, source kind, source artifact reference, and input observation revision. Store raw fixture/provider artifacts separately from parsed or edited revisions. Retained step IDs preserve identity across revisions. |
| `ValidationReport` | Candidate revision, start observation, purpose (gate, diagnostic, or revalidation), verdict, ordered findings, projected effects as applicable, and stated goal evidence. Findings carry codes, steps, and witnesses. A validation run does not mutate actual or observed execution state. |
| `RecoverySnapshot` | **Implemented.** Decision ID, scenario and current plan revision, failed step/index and T-code, current observed and authority snapshots, simulated time, isolation history, and masked grounded-operation keys. It intentionally contains no world state. |
| `CausalDependencyGraph` | **Implemented.** Ordered step identities, grounded requirement/effect keys, and provider→consumer edges. Repeated action IDs remain distinct through step IDs and complete grounded bindings. |
| `RecoveryDecision` | **Implemented.** Requested/used strategy, outcome, original/revised plan, trigger, affected/preserved/inserted/deleted/replaced step IDs, search nodes, validation, fallback attribution, measured computation time, and optional dependency graph. |
| `RecoveryExecutionRecord` | **Implemented.** Decision/revision identity, terminal reason, actual post-recovery tool calls, simulated duration, attempt cost, search nodes, measured computation time, validation status, and fallback usage. Baseline-relative calls are computed separately after pairing. |
| `PlanArtifact`, `PlanSourceProvenance` | **Implemented.** Exact raw content, parsed plan or structured issues, source kind/ID/path, SHA-256, optional model/prompt/source, and configuration. Imported LLM JSON requires a declared model; manual reviewed fixtures cannot claim one. |
| `ExperimentManifest` | **Implemented.** Protocol/revision, scenarios/configurations, policy settings, counts, seed, deterministic-repeat disclosure, raw plan hashes, environment metadata, and all run IDs. Paired inputs share scenario and exogenous declarations. |

`PlanRevision` currently stores plan ID, revision, parent revision, source label, and ordered `ActionStep` records. `ValidationReport` currently stores plan and scenario references, projection and authority snapshots, prefix/blocked step, whether goals were evaluated, status, findings, and supplied isolation history. The richer provenance and gate-purpose fields in the proposed contracts belong to later stages.

## Execution trace envelope

The implemented simulator uses an append-only event sequence per run and canonical JSON Lines export. Each immutable `TraceEvent` has `schema_version`, `run_id`, unique one-based monotonic `seq`, `event_type`, `sim_time`, and a read-only typed payload. Simulator time is nondecreasing. Optional wall duration is a monotonic nanosecond measurement in `ExecutionResult`, independent of simulator time; a missing measurement remains null. Experiment acquisition/preflight failures receive an explicit `run_not_executed` JSONL record rather than a fabricated execution trace.

| Event family | Required evidence |
| --- | --- |
| Run opened | Run ID, configuration, scenario revision, initial plan ID, scheduled fault IDs, and recovery limits. Pair/repeat/provenance live in the enclosing `RunRecord` and manifest. |
| Plan generated, imported, or revised | Initial acquisition/provenance lives in `RunRecord`; revision events carry decision, plan/revision/parent IDs, and source. |
| Gate and diagnostic decisions | Candidate and validation report references, purpose, decision, and rule/error evidence. P0 records its pre-execution gate bypass. Simulator findings are separate from that gate. |
| Simulated attempt submitted or resolved | Attempt ID and ordinal, step and revision, synthetic target, eligibility or rejection, expected effects, valid simulated T-code when available, actual world delta, simulated elapsed duration and cost when applicable, and optional measured duration. An unknown or malformed invocation can be rejected before any valid T-code exists. |
| External or observation event | Independent issuer or simulator source, affected entity, source and delivery stamps, observation delta, explicit world change when applicable, and request correlation for approval. T5 commits the attempted action's authoritative effects while emitting an incorrect observation, so divergence remains auditable. |
| Fault encountered | Scheduled fault ID, triggering attempt/event reference, and injected outcome. Scheduled entries lacking an encounter record remain unencountered. |
| Recovery attempted or resolved | Recovery decision and related events, strategy, candidate revision, result, and revalidation reference. Record full-replan fallback explicitly. |
| Goal assessment and run closed | Terminal status and reason, ground-truth goal and scenario invariant evidence, policy findings, agent's declared outcome if any, final world and observed revision references. Goal attainment and policy compliance are independently auditable. |

P0's raw action may be recorded as an attempt with violations even if the simulator rejects it and applies no effects. Safety and execution outcomes are distinct. An offline evaluator can use world evidence, while the agent only receives its observed-state inputs and simulator responses.

`ExecutionResult` contains configuration and terminal status, final world/observed/authority snapshots, immutable events, scheduled and encountered faults, isolation history, separate goal/policy flags, actual cost/time, optional wall time, every recovery decision and plan revision, per-revision recovery records, additional calls, total recovery search nodes/computation time, and fallback count. The legacy `RecoveryHook` remains an observation hook; built-in P3/P4 integration changes queues only through validated `RecoveryDecision` records.

Event ordering is `(sim_time, family_priority, event_id)`, with observations before authority at an equal timestamp. A fault matches `(action_id, target, eligible_attempt_ordinal)`. T2 adds a persistent unavailable key after encounter. A human approval delivered before its request is deferred and externally reissued at request time, rather than backdated. These policies are part of schema version 1 behavior and require an explicit version change if altered.

## Experiment result schema

| Level | Implemented fields | Validation |
| --- | --- | --- |
| `RunRecord` | Grid, scenario/configuration, pair/repeat/seed, repeat semantics, plan provenance/acquisition, planning and preflight status, validation evidence, optional execution, declared component tuple, matched baseline, and edit-distance numerator/denominator | Execution fields are absent rather than synthesized after acquisition or gate failure. Pair IDs persist when one arm does not execute. Edit distance compares step identities within each recovery decision's unexecuted scope and excludes the applied prefix. |
| `MetricResult` | Metric ID, `sentinel.metrics.v1`, population, scope, unit, numeric value or null, availability reason, numerator, and denominator | Undefined denominators produce null with an explicit reason. PGS is null when any required constituent is unavailable. |
| `DiagnosticResult` | Run ID, E0–E14 code, detected/not-detected/unavailable status, explanation, and evidence references | Missing ordering, intermediate assessment, or explanation evidence is unavailable rather than guessed. |
| `ExperimentBundle` | Manifest, primary/ablation/comparison `RunRecord` tuples, primary metrics, and diagnostics | Exported tables are projections of this immutable bundle. There are 200/240/20 scheduled records in the full protocol. |

The [approved metric protocol](EXPERIMENT_PROTOCOL.md) specifies population filters, duration/cost units, rounding, baseline joins, and unavailable denominators. Measured wall time, repair-computation nanoseconds, and simulated duration remain independent.

`sentinel.experiments.verify` independently loads the stored JSONL envelopes and manifest, recomputes the primary metric records, and checks trace sequencing, simulated timelines, plan hashes, attempt costs, recovery timing, remaining-scope edit distance, paired provenance, availability reasons, and CSV row counts. This verifier does not rerun the planner or trust the exported metric CSV as its source of truth.
