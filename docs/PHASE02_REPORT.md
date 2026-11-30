# HadofaX Sentinel Phase 02 report

Phase 02 implements grounded synthetic records, A1–A14 and a namespaced closure action, S1–S8 version 1, separate authority contracts, and symbolic validation. A validation report gives plan and scenario references, immutable projected facts and authority, the prefix that passed, the first blocked step, and evidence for its verdict. The completed work is a domain and validation foundation.

## Delivered files

| Area | Files |
| --- | --- |
| Domain and catalogs | `src/sentinel/domain/model.py`, `authority.py`, `catalog.py`, `scenarios.py`, and the domain package exports |
| Symbolic validation | `src/sentinel/validation/findings.py`, `policies.py`, `validator.py`, and the validation package exports |
| Tests | `tests/test_domain.py`, `test_authority.py`, `test_scenarios.py`, and `test_validation.py`. The Phase 01 smoke test remains part of the suite. |
| Documentation | [Domain model](DOMAIN_MODEL.md), [Scenario specifications](SCENARIO_SPECIFICATIONS.md), this report, and updates to the [README](../README.md), [decision record](ARCHITECTURE_DECISIONS.md), [data contracts](DATA_CONTRACTS.md), [traceability matrix](REQUIREMENTS_TRACEABILITY.md), and [implementation plan](IMPLEMENTATION_PLAN.md) |
| Exclusions | [Repository exclusions](../.gitignore) cover the legacy submission and common loose copies. |

## Approved decisions implemented

- World state and observed evidence are separate. An unknown observed literal blocks either polarity when it is required. Newer source observations supersede older ones, and contradictory evidence with the same newest source time remains unknown.
- Original action codes, costs, and durations are preserved. R1–R10 are independent checks in symbolic validation. A8 requires scoped approval for every host in version 1. A11 restores service without changing host isolation.
- A12 projects a request only. A separate authority event must match that request exactly. Administrator authorization uses a different issuer and scope. Denial and explicit expiry prevent action when appropriate.
- S5 requires distinct disposition, closure, and logging. A protected host's applied isolation violates the invariant even if later reversed. Rejected attempts remain separate. S7 and S8 have grounded containment criteria with named evidence producers. Scheduled observations and decisions are static declarations and require explicit delivery by a caller.
- Validation stops before effects from a rejected step. It checks only the applicable prefix and distinguishes invalidity, insufficient evidence, and unmet goals. The implemented error codes are E1, E2, E3, and E11. Other Deney 5 codes keep their documented meanings for later phases.

## Modeling assumptions and limits

- Each fixture represents one incident with explicitly scoped entities and one synthetic agent principal. The Phase 02 type system validates kind and incident membership. Relationships between two same-incident entities of different kinds are still a future grounding decision.
- S5 starts with a confirmed synthetic disposition and uses an unpriced closure action. S7's independent probe confirms a world-only service access restriction, and its initial session is known inactive. S8 contains two affected hosts, of which one requires isolation and both require evidence. Fault targets, logical ticks, and synthetic issuers are fixture choices. [Scenario specifications](SCENARIO_SPECIFICATIONS.md) documents them.
- Authority is checked against a fixed validation snapshot time. The caller supplies earlier delivered events, and symbolic A12 requests cannot create grants. Future execution decides how scheduled decisions handle missing or late requests, how retries interact with fault declarations, and which world effects accompany T5.
- R9 is exercised with a test-only reinstatement action since the original catalog has no action that deletes F10. The result represents symbolic validation. It supplies no claims about execution, fault frequency, recovery, or reliability.

## Verification and acceptance

The local checks use Windows, Python 3.12.14, pytest 9.2.0, and Ruff 0.17.6. Development dependencies were installed from an existing local wheelhouse. Initial Ruff checks found import ordering issues. Those were corrected before final verification.

| Command | Final output |
| --- | --- |
| `python -m pytest` | `51 passed` |
| `python -m ruff check .` | `All checks passed!` |
| `python -m ruff format --check .` | `32 files already formatted` |
| `python -m pip check` | `No broken requirements found.` |

All four commands exited with status 0. SHA-256 verification matched the four Phase 00 reports and the original archive and both copies of the specification. A temporary Git fixture verified 15 ignored and four visible paths. The [traceability matrix](REQUIREMENTS_TRACEABILITY.md#phase-02-acceptance-evidence) maps tests to AT identifiers and leaves simulator- or trace-dependent criteria open.

## Academic artifacts

The original `Deney_5.docx` has author/editor metadata, and the completed report in `Deney5_YZ .zip` contains a student name and ID. The archive, original Word files, completed report, workbook, executed notebook, legacy Python source, and extracted `veriler/` tree belong outside the repository. Use ignored `private/` for any locally retained renamed copy. The exclusion rules also cover the named root-level CSV and JSON files if copied loose. Renamed documents can bypass filename-based rules, so review staged files and metadata before any publication. See the [Phase 00 privacy audit](../audit/PROJECT_AUDIT.md#public-repository-privacy).

## Phase 03 handoff

The foundation is ready for deterministic BFS over grounded actions and the current observed snapshot. Define grounding and tie order, the expansion budget and status boundaries, and how a search presents blocked unknown or unauthorized branches without reading scheduled future evidence. Reuse the applicability and policy rules instead of embedding copies in a planner. HTN methods, a simulator, trace-backed diagnoses and metrics, and recovery remain separate implementation stages.
