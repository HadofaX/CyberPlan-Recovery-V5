# Scientific figure index

All figures are generated from the verified `results/phase06_07` release evidence. PNG files use 300 DPI; matching SVG files are vector exports. Values marked N/A are unavailable under `sentinel.metrics.v1`, not zero. The five repeats are deterministic replays and must not be interpreted as independent samples or confidence estimates.

Reproduce the complete figure set with:

```console
python -m sentinel.visualization.generate --results results/phase06_07 --output visualizations
```

| Figure | Source population and evidence | Interpretation |
| --- | --- | --- |
| [01 Task Success Rate](01-task-success-rate.png) | Primary 200-run grid; GBO from `general_metrics.csv`, recomputed from authoritative terminal goals in traces | Scheduled-case task success. Acquisition failures remain unsuccessful scheduled runs. |
| [02 Plan Validity Rate](02-plan-validity-rate.png) | Primary acquired plans; PGO from `general_metrics.csv` | Fraction of acquired plans that passed symbolic validation. It excludes cases where no plan was acquired. |
| [03 Plan Reliability Score](03-plan-reliability-score.png) | Primary configuration aggregates; PGS formula and constituent availability | Composite score only where every required constituent is available. P1/P2 are N/A. |
| [04 Recovery Computation Time](04-recovery-computation-time.png) | Successfully repaired primary P3/P4 traces; recorded recovery-decision computation | Measured wall computation in milliseconds. This is not simulated duration and is environment-dependent. |
| [05 Plan Edit Distance](05-plan-edit-distance.png) | Successfully repaired primary P3/P4 traces; remaining-scope step identities | Levenshtein edits within each recovery decision's unexecuted scope. Applied prefixes are excluded. |
| [06 Tool Calls Comparison](06-tool-calls-comparison.png) | Executed primary runs; `attempt_submitted` trace events | Mean simulated tool calls among executed runs. The displayed `n` values expose differing execution populations. |
| [07 Execution Cost Comparison](07-execution-cost-comparison.png) | Executed primary runs; sum of resolved nominal attempt costs | Mean catalog cost units among executed runs. Failed attempts retain their actual nominal attempt cost. |
| [08 Scenario Performance Heatmap](08-scenario-performance-heatmap.png) | Primary scenario/configuration cells; authoritative goals among executed runs | Scenario-specific executed-run attainment. N/A means no plan executed, while 0% means execution occurred without the goal. |
| [09 Ablation Analysis](09-ablation-analysis.png) | Separate 240-run AB0–AB5 grid | GBO and PGS from actual component combinations. AB5 PGS is N/A because a required constituent is unavailable. |
| [10 Causal Dependency Graph](10-causal-dependency-graph.png) | `comparison.RC-PRESERVE-01.P4.r01`; recorded P4 dependency graph | Actual provider-to-consumer edges, with affected and preserved step identities highlighted. |
| [11 Before-and-After Plan Repair](11-before-after-plan-repair.png) | The same reviewed comparison trace; recorded original remaining scope and revised plan | One replaced isolation step and two preserved independent steps. This is a mechanism example, not a general performance claim. |

Each title above also has a same-named `.svg` file.
