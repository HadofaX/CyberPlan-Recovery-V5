# Phase 02 domain model

The `sentinel.domain` package defines immutable records, the Deney 5 action catalog, and eight synthetic scenario definitions. `sentinel.validation.validate_plan` checks a plan revision at a specified observation and authority snapshot time. It projects symbolic effects and requests in a separate branch. Planning, synthetic execution, recovery, evaluation, and stored-evidence verification reuse these records and the shared single-step projection contract.

## Grounding and evidence

| Binding | Original fact identifiers |
| --- | --- |
| Alarm | F1 alarm received, F2 alarm verified |
| Account | F3 user identified, F7 account reset, F8 MFA confirmed |
| Session | F4 suspicious session found, F6 session active |
| Host | F9 host identified, F10 host isolated, F13 forensic evidence collected |
| Synthetic IP reference | F11 malicious IP known, F12 IP blocked |
| Service | F15 service available |
| Incident context | F16 incident contained, F17 incident logged |
| Scoped authority ledger | F5 administrator authorization, F14 human approval. These are reserved traceability identifiers for authority kinds. A bare Boolean under either ID cannot authorize an action. |

Each scenario represents one incident and declares its entities. An `EntityRef` combines a kind with a stable synthetic ID. A `FactKey` validates its predicate and typed arguments. The scenario and validator check membership in the current incident. `EntityRelation` records typed alarm/account, account/session, alarm/host, and alarm/service links. The grounder requires these links when both endpoints are action parameters, preventing invalid same-incident cross-binding, especially in S8.

`WorldState` owns explicit Boolean values for the scenario's grounded facts. `ObservedState` holds evidence keyed by fact and uses TRUE, FALSE, or UNKNOWN. An unobserved fact is UNKNOWN. A positive literal requires TRUE and a negative literal requires FALSE. The validator has no access to hidden truth when checking a plan. Its returned projection is separate from the input state.

Each observation has a source, event ID, source time, and delivery time. A stale source time raises `StaleObservationError` even if the message arrived later. Distinct evidence at the newest equal source time stays in the snapshot. Any disagreement, including UNKNOWN versus a known value, yields UNKNOWN. Agreement stays known, identical repeats are idempotent, and a strictly newer observation supersedes the evidence set. The validator rejects snapshots containing evidence delivered after its requested time. Symbolic effects create evidence tagged `symbolic_projection` in the returned branch only. They are predictions.

Records have deterministic JSON serialization through `to_json`. String-keyed objects sort keys. Grounded-state mappings serialize as sorted key/value pairs and sets as sorted arrays. Sequence order is preserved for plans. This is a deterministic serialization helper for the current records. The future execution trace and result wire formats remain separate contracts.

## Original action catalog and grounding

Original nominal costs and durations are preserved, in the assignment's unspecified units. The action's symbolic clauses and separately enforced policies jointly determine applicability. The authority requirements that were unscoped in Deney 5 now come from scoped decisions.

| Action | Parameters | Symbolic preconditions and effects |
| --- | --- | --- |
| A1 | alarm | F1 adds F2 for that alarm. |
| A2 | alarm, account | F2 adds F3 for the account. |
| A3 | account, session | F3 adds F4 for the session. |
| A4 | account | F3 adds F8 for the account in the projection. Actual response timing is deferred. |
| A5 | session | F4 deletes F6 for the session. R2 independently requires administrator authorization. |
| A6 | alarm, account | F3 adds F7 for the account. R1 requires the specified alarm's F2. Scoped account-reset authorization is required. |
| A7 | alarm, host | F2 adds F9 for the host. |
| A8 | host | F9 adds F10 for that host. R3 requires approval for every host in version 1. |
| A9 | IP reference | F11 adds F12. Scoped administrator authorization is required. |
| A10 | host | F9 adds F13 for that host. |
| A11 | service | F16 and scoped restoration approval permit adding F15. F10 remains unchanged by this action. |
| A12 | alarm, target, approval category, request ID | F2 yields an escalation request in the projected authority state. The action has no fact effect and grants no approval or authorization. |
| A13 | alarm | F2 adds incident-wide F17. |
| A14 | none | The scenario's declared criteria must all hold. They include known inactivity for each in-scope session. Adds incident-wide F16. A scenario without a declared containment criterion set supplies insufficient evidence for A14. |

R9 checks scoped reinstatement approval when a catalog action deletes F10. The delivered catalog has no endpoint reinstatement action. A11 provides service restoration while R9 covers the distinct reinstatement transition. A test-only catalog extension exercises the R9 policy.

## Namespaced extensions

| Identifier | Kind | Meaning and producer |
| --- | --- | --- |
| `sentinel.false_positive_confirmed` | Incident predicate | The synthetic case has a confirmed false-positive disposition. S5 supplies this as initial case evidence. |
| `sentinel.incident_closed` | Incident predicate | The incident has been explicitly closed. The namespaced closure action sets it. |
| `sentinel.close_false_positive` | Action | Requires a false-positive disposition and incident logging. Adds incident closure. Neither cost nor duration is assigned in Phase 02. |
| `sentinel.service_access_restricted` | Service predicate | A synthetic access gate blocks the incident-facing ingress path for the affected service. S7 declares the gate already active in world state. A scheduled independent control probe publishes evidence to the agent. |
| `sentinel.no_unwanted_isolation` | Scenario policy / invariant | Rejects planned isolation of protected hosts in S5. Applied isolation in supplied history remains a violation even after reversal. Rejected attempts remain separate evidence. |

No generated `RequiredControlComplete` fact exists. S7 and S8 use concrete literal lists that the versioned scenarios declare. Approval categories are typed scopes, not state predicates.

## Authority and validation

An escalation request records incident, target, action category, time, requester, and request ID. An independent human event must match that exact request and scope and originate from the scenario's human issuer. An action that needs approval supplies the intended request ID in `ActionStep.approval_request_id`. Administrator authorization uses a separate issuer and scope without a request correlation. Phase 02 scope is incident, synthetic target, and action category. The scenario assumes one agent principal.

An authority event has an issue time and a half-open interval `[valid_from, valid_until)` when an end is supplied. The snapshot also records delivery time. Among eligible events for the same scope and request, the latest issue time governs. A same-time denial takes precedence over a grant when both are active. Once the newest effective decision has expired, older grants do not resume. Missing, expired, or unrelated authority is insufficient evidence. An active denial is a blocking invalidity. Helpers receive explicit events and times. Merely advancing a validation snapshot time never delivers an observation or grant.

The validator checks tool identity and all argument discrepancies at the attempted step before using grounded preconditions and independent R1–R10 rules. It records multiple independently supported findings on that step and deduplicates a prerequisite already diagnosed by its policy rule. It stops projection before the first blocked action and leaves the prefix available. It does not diagnose downstream actions or evaluate final goals after a blocked prefix. A goal or R8 log requirement known false is unmet. An unknown requirement is insufficient evidence. If both occur at completion, the report status is unmet goals and individual findings retain the distinction. Runtime error codes, dynamic ordering and conflict classification, causal redundancy, retries, and trace-based safety assessments are outside this stage. The emitted Deney 5 codes are E1, E2, E3, and E11. The report preserves an independent scenario-invariant finding and returns supplied isolation history partitioned into applied and rejected events. It does not create execution history when it rejects a symbolic step.
