# CyberPlan-Recovery

*Research release candidate v0.2.0rc1 · developed under the internal name HadofaX Sentinel.*

CyberPlan-Recovery is a deterministic Python research framework for studying symbolic planning, execution reliability, and recovery in **simulated** cybersecurity incident response. It keeps authoritative simulator state separate from three-valued agent observations, models independent human and administrator authority, and records every experiment as replayable evidence.

The release candidate includes deterministic STRIPS BFS (P1), actual HTN decomposition (P2), full replanning (P3), dependency-aware local repair (P4), S1–S8 scenarios, T0–T6 simulated outcomes, AB0–AB5 ablations, offline plan import, trace-derived metrics, independent verification, and publication-oriented figures. It performs no real cybersecurity operation and uses no network service or LLM API.

## Architecture

```mermaid
flowchart LR
    I[Scenarios and archived plans] --> P[Plan source: P0 / P1 / P2]
    P -->|P1/P2 and recovery configurations| V[Symbolic gate]
    P -->|P0 raw execution| X
    V --> X[Synthetic executor and safety boundary]
    X --> T[Immutable JSONL evidence]
    X --> O[Observed state]
    O --> R[P3 full replanning / P4 local repair]
    R --> V
    T --> E[Metrics, verification, and figures]
```

The executor alone mutates ground truth. Planning and recovery receive current observations and scoped authority, never hidden world values or future schedules. See the [full architecture diagram](docs/ARCHITECTURE_DIAGRAM.md) and [architecture decisions](docs/ARCHITECTURE_DECISIONS.md).

## Installation

Python 3.11 or newer is required.

```console
python -m venv .venv
```

Activate the environment (`.venv\\Scripts\\Activate.ps1` on Windows PowerShell or `source .venv/bin/activate` on macOS/Linux), then install the development and visualization extras:

```console
python -m pip install -e ".[dev,visualization]"
```

The core package has no runtime dependency. Matplotlib is isolated in the optional `visualization` extra.

## Reproduction

Verify the committed release evidence and reproduce every exported metric:

```console
python -m sentinel.experiments.verify results/phase06_07 \
  --output results/phase06_07/verification_report.json
```

Run a fresh 200-run primary grid, 240-run ablation grid, and 20 reviewed comparisons:

```console
python -m sentinel.experiments.cli --output results/reproduction
```

Generate all eleven figures as 300-DPI PNG and SVG:

```console
python -m sentinel.visualization.generate \
  --results results/phase06_07 --output visualizations
```

Run repository checks:

```console
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
python -m pip check
```

## Experimental methodology

The primary population is S1–S8 × P0–P4 × five repeats (200 scheduled runs), seed `20260807`. P0, P3, and P4 share the same reviewed raw plan within each matched case; P1 and P2 generate their own plans. The ablation population is separate: S1–S8 × AB0–AB5 × five repeats (240 runs). `RC-PRESERVE-01` and `RC-FALLBACK-01` add 20 reviewed mechanism comparisons.

The current repeats are deterministic replay checks, not independent samples. Acquisition failures remain failed records; unavailable denominators remain N/A. The [experiment protocol](docs/EXPERIMENT_PROTOCOL.md) defines every population, unit, denominator, and rounding rule.

## Selected results

The independent verifier reproduced all 50 primary metric records from 460 stored traces and confirmed manifest IDs, raw-plan hashes, attempt costs, recovery timing, paired inputs, and export row counts.

| Configuration | GBO | PGO | OBO | YOO | PGS |
| --- | ---: | ---: | ---: | ---: | ---: |
| P0 raw execution | 75.0% | 37.5% | 0.0% | N/A | 66.25 |
| P1 STRIPS | 37.5% | 100.0% | N/A | N/A | N/A |
| P2 HTN | 37.5% | 100.0% | N/A | N/A | N/A |
| P3 full replanning | 100.0% | 37.5% | 100.0% | 100.0% | 83.75 |
| P4 local repair | 100.0% | 37.5% | 100.0% | 39.1304% | 83.75 |

![Task success rate](visualizations/01-task-success-rate.png)

![Scenario performance heatmap](visualizations/08-scenario-performance-heatmap.png)

![Recorded before-and-after local repair](visualizations/11-before-after-plan-repair.png)

P3 and P4 have equal task success, repair success, cost overhead, and PGS on these fixtures. P4 changed fewer remaining-scope step identities and used less measured computation in this environment, but deterministic fixtures and environment-dependent timing do not establish general algorithm superiority.

## Scientific limitations

- Archived raw plans are reviewed manual fixtures, not verified LLM generations.
- Five repeats replay identical inputs; they provide determinism checks, not statistical independence.
- T5 detection uses an explicit simulator outcome signal and is not a general incorrect-observation detector.
- E4, E10, and E13 remain unavailable without approved ordering, intermediate assessment, and explanation artifacts.
- Timing is measured wall computation and varies with hardware and runtime load; simulated duration is reported separately.
- Nominal action costs and causal contribution are synthetic model quantities.
- No result is evidence of operational cybersecurity safety or effectiveness.

## Documentation and provenance

- [Final release report](docs/FINAL_RELEASE_REPORT.md)
- [Figure index](visualizations/FIGURE_INDEX.md)
- [Data contracts](docs/DATA_CONTRACTS.md)
- [Requirements traceability](docs/REQUIREMENTS_TRACEABILITY.md)
- [Phase 00 academic audit](audit/PROJECT_AUDIT.md)
- [Changelog](CHANGELOG.md)

The original Deney 5 university experiment is preserved as attributed audit context. Its private academic files, identities, and legacy preset results are excluded from the public repository. Sentinel's generated evidence does not reuse those values as reliability evidence.

## License

The MIT License is proposed, not adopted. See the [draft license](docs/LICENSE_PROPOSED.txt) and [license recommendation](docs/LICENSE_RECOMMENDATION.md). No open-source license is granted by this draft; final licensing remains subject to repository-owner and institutional approval.
