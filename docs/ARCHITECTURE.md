# HadofaX Sentinel architecture

Phases 01–09 establish the installable source tree, grounded domain and policy layer, deterministic planners, an in-process discrete-event simulator, integrated full/local recovery, offline plan sources, experiment orchestration, trace-derived evaluation, independent evidence verification, and scientific visualization. Throughout the system, tools operate on synthetic entities inside the simulator.

## Module boundaries

| Owner | Responsibility | Proposed interface |
| --- | --- | --- |
| `sentinel.domain` | Own IDs, typed entities, facts, observations, world state, actions, scenarios, and external event contracts. Keep records deterministic and independently testable. | Domain types shared across modules. The simulator owns their mutable world-state lifecycle. |
| `sentinel.planning` | Load immutable raw fixtures and produce or import plans. P1 searches a finite grounded action space using deterministic BFS. P2 decomposes tasks with declared HTN methods. | `plan(observed_state, goal, catalog, budget) -> PlanResult`, with declared task/method inputs for HTN. A supplied policy filter may restrict candidates. |
| `sentinel.validation` | Validate catalog and parameters, symbolically project applicable steps, and evaluate safety policies and plan diagnostics. Keep policy definitions independent of search and recovery strategies. | `validate(plan, observed_state, scenario) -> ValidationReport`; a reusable policy evaluator produces structured findings from explicit policy context. |
| `sentinel.execution` | Own the simulator, attempt boundary, run clock, external event delivery, fault consumption, and observation updates. Record decisions, attempts, and terminal state evidence. | Accept a plan and configured gate/recovery callbacks. Execute simulated attempts and append typed trace events. Return a terminal run record. |
| `sentinel.recovery` | Implement P3 full replanning and P4 SD-YPO dependency-aware repair from the latest observed/authority state. Revalidate continuations and record fallback explicitly. | `full_replan(snapshot, budget) -> RecoveryDecision`; `local_repair(snapshot, budget, fallback_budget) -> RecoveryDecision`. |
| `sentinel.evaluation` | Derive run records, E0–E14 evidence, original metrics, paired overhead, and actual ablation summaries from traces. | `aggregate_metrics(records, scope) -> MetricResult[]`; undefined values retain reasons. |
| `sentinel.experiments`, `configs/` | Store reviewed raw inputs and compose plan acquisition, gates, simulator, recovery, evaluation, manifests, and exports. | `run_all() -> ExperimentBundle`; `export_bundle(bundle, path)` writes portable artifacts. |
| `results/`, `visualizations/` | Store the sanitized release evidence and reproducible scientific figures. | The figure generator reads only verified stored evidence and writes PNG/SVG artifacts. |

Domain types sit at the base of the dependency graph. Planning and validation depend on the domain. Recovery coordinates the planner and validator through their interfaces. Execution hosts the simulator and calls gate/recovery interfaces injected by the experiment harness. Evaluation reads completed traces through the published contract, so it can recompute results independently of the planner and simulator. The visualization layer consumes verified result schemas and never changes execution evidence.

## Data flow for one run

1. The harness resolves a versioned scenario and a paired input bundle. It initializes the simulator's world and the agent's separate observation store. All configurations in the pair receive the same initial input and exogenous schedule.
2. The selected source supplies the raw or generated plan. Preserve raw plan provenance and every later plan revision. The planner receives observed facts, the goal, and applicable catalog context. Hidden world changes and future events become available to an agent only through observation.
3. A configured symbolic gate may accept or reject a proposed plan revision. P0 bypasses that gate and submits the raw steps to the simulator boundary. The simulator records malformed or unsafe attempts and applies only permitted synthetic transitions. P0 diagnostics can be reconstructed from the trace even though they do not gate plan submission.
4. The simulator matches eligible events and fault triggers to the actual attempt, applies the permitted world transition, and delivers the resulting observation. The agent updates observed facts from delivered evidence. A wrong or incomplete observation can diverge from ground truth.
5. When recovery is configured and triggered, the coordinator passes the current observed state, revision, completed prefix, and failure context to the strategy. Full replanning replaces the remaining suffix. Local repair examines causal dependencies and preserves unaffected work where valid. A repaired continuation must pass revalidation before it resumes. Fallback is a separately recorded decision.
6. The simulator records terminal status and goal, policy, and scenario-invariant evidence. Evaluation reads the trace and derives summaries and metrics. Pairing is by input bundle, with separate scheduled and encountered fault records because different plans can reach different attempts.

The simulator and offline evaluator can access authoritative world evidence. Planner, symbolic validator, and recovery strategy receive only agent-visible information. An unsafe attempted action can produce a violation even if the simulator rejects it. Policy violations, failures, ground-truth goal attainment, and the agent's declaration of success are distinct evidence.

## Implemented planning and execution boundaries

`sentinel.planning` now provides deterministic catalog grounding, BFS, HTN decomposition, and strict raw JSON fixture loading. Grounding sorts original action IDs numerically and entity bindings by typed stable ID. Explicit scenario relationships constrain alarm/account, account/session, alarm/host, and alarm/service combinations. BFS uses semantic observed facts plus scoped authority and requests as its search identity, has a default 50,000-expansion budget, and reports `solved`, `unsolvable`, or `budget_exhausted`. Its optimality statement is limited to step count in the finite grounded model. HTN methods are selected at runtime from tasks and current observations, record decomposition choices, and stop on cycles or budget limits. Both planners call the shared validator transition function and validate complete plans.

`sentinel.execution.execute_plan` owns simulated time and is the only component that mutates a run's authoritative state. It delivers observations before authority when timestamps tie, then orders each family by event identity. A fault matches only an eligible action/target/attempt ordinal. The run records scheduled fault IDs independently from those actually encountered. P0 records a gate bypass, but every submitted step still passes the simulator's applicability and policy boundary. Other configurations use the symbolic pre-execution gate.

External events may arrive while an attempt is pending. Those events are merged into the current authority or observation state; an action never replaces newer external state with an older projection. If human approval arrives before its matching A12 request, it is deferred and reissued by the independent simulated issuer at request time. It is never made retroactively valid. Waiting for missing evidence is bounded by `max_wait`. Recovery hooks receive immutable failure context, but cannot replace a plan in Phase 04.

Execution history is a tuple of immutable events serialized as canonical JSON Lines. Simulated duration advances by declared action latency and fault delay. Optional measured wall-clock nanoseconds are a separate field and are excluded from deterministic replay equality.

## Implemented recovery flow

P3 discards only the unexecuted suffix, invokes BFS from the live observed and authority snapshots, masks persistently unavailable grounded operations, and validates a complete or explicitly bounded-progress replacement before execution. Applied attempts, world state, observations, authority, clock, fault consumption, attempt ordinals, pending events, and earlier trace events remain in the same `_Run` instance.

P4 first builds a causal graph over distinct step IDs. Edges link grounded fact prerequisites, policy prerequisites, state changes, escalation-request correlation, and authority requirements to their latest plan providers. Descendants of the failed step form the repair scope. A greedy causal splice retries or replaces the failed operation and retains every currently applicable independent step with its original identity. If that cannot progress, a constrained state search explores insertions while treating preserved steps as mandatory named transitions. Every splice is revalidated. A full-replanning fallback records requested P4, used P3, the local failure reason, and whether fallback succeeded.

T1, T4, and T5 can cause bounded retries; T2 immediately masks the exact grounded operation. T3 finishes its pending response without recovery. T6 and policy rejection may wait only for the next event inside `max_wait`; denial never becomes approval. Recovery receives no authoritative `WorldState`, so T4/T5 reconciliation uses delivered observations and subsequent simulated attempts. Default limits are five decisions, two retries per grounded operation, and 50,000 expansions per search. Repeated recovery signatures terminate as no-progress loops.

Each accepted decision creates a linked `PlanRevision`. Trace events record strategy, affected/preserved/inserted/deleted/replaced step IDs, validation status, search nodes, fallback attribution, and actual revision calls/cost/simulated duration. Measured recovery computation time is stored outside deterministic trace equality. The recovery-visible scenario contains public entities, relations, goals, and containment declarations, but an empty world snapshot and no future schedules or faults. Search state keys ground the public fact vocabulary from entity kinds rather than reading hidden world keys.

## Implemented experiment flow

`sentinel.planning.sources` parses offline JSON into typed plans, preserves the exact raw artifact and SHA-256 provenance, and rejects malformed tools, parameters, entities, or schema versions. A provider protocol is an extension seam only; no API provider or credential path is included. Reviewed raw fixtures are labeled manual and cannot carry an LLM model claim.

`sentinel.experiments` runs the 200 primary, 240 ablation, and 20 reviewed comparison cases. P0/P3/P4 share raw artifacts within a matched case; P1/P2 invoke their own planners. The manifest fixes policies and labels repeats as deterministic. `sentinel.evaluation` computes versioned metrics and evidence-conservative diagnostics. Export keeps execution-wall nanoseconds, recovery-computation nanoseconds, and simulated ticks separate.

## Simulation boundary

Synthetic entity identifiers and in-process transitions are the only action targets. A12 creates an escalation request. A matching independent simulated decision may later supply human approval. Administrator authorization arrives through a separate event or is explicitly granted in a scenario's initial state. Policies consume these as separate facts and authorization records.

The [data contracts](DATA_CONTRACTS.md) specify which fields cross these boundaries. The [decision record](ARCHITECTURE_DECISIONS.md) records the approved constraints and unresolved choices.
