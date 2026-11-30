# Changelog

All notable changes to CyberPlan-Recovery (formerly HadofaX Sentinel) are documented here.

## 0.2.0rc1 — 2026-11-30

### Added

- Independent recomputation of 50 primary metrics from 460 stored JSONL traces.
- Manifest, plan-hash, paired-input, cost, timing, edit-distance, and export consistency checks.
- Eleven scientific figures in 300-DPI PNG and SVG, generated directly from verified evidence.
- Figure index, architecture diagram, final release report, CI workflow, and release documentation.
- Optional Matplotlib visualization dependency and `sentinel-figures` / `sentinel-verify` entry points.

### Fixed

- Repair edit distance now compares step identities only inside each decision's remaining execution scope. Applied prefixes are no longer counted as deletions.
- Ablation traces now retain the same edit-distance evidence fields as primary and comparison traces.
- Unavailable YOO explanations now match the corrected denominator population.

### Changed

- Selected sanitized experiment exports and traces are release evidence rather than ignored local output.
- The dashboard is explicitly outside release scope.

## 0.1.0 — Phases 00–07

- Audited the original Deney 5 academic experiment and separated verified findings from assumptions.
- Established the package, domain, safety policies, scenarios, planners, simulator, recovery algorithms, evaluation protocol, experiment grids, and exports.
- Recorded deterministic primary, ablation, and reviewed comparison evidence without external APIs.
