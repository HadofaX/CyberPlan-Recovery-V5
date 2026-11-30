# Final release report

## Release-candidate outcome

HadofaX Sentinel `0.2.0rc1` is prepared as a reproducible, offline research release candidate. The dashboard has been removed from release scope. No GitHub publication or push was performed.

The release evidence contains 200 primary, 240 ablation, and 20 reviewed comparison records. An independent stored-evidence verifier loaded all 460 JSONL traces, recomputed all 50 primary metric rows, and confirmed manifest IDs/counts, raw-plan hashes, trace sequencing, simulated timelines, attempt costs, recovery computation, edit distances, matched raw-plan provenance, denominators, unavailable values, and CSV row counts.

## Confirmed defect and regeneration

Final verification found that the Phase 06–07 edit-distance projection compared the repaired continuation with the entire initial plan. It therefore counted the already-executed prefix as deleted. The corrected definition compares step identities only within each recovery decision's unexecuted scope and uses the larger original/revised scope as that decision's denominator.

A regression fixture now proves `RC-PRESERVE-01` produces `(3 edits / 3 steps)` for P3 and `(1 / 3)` for P4. The original Phase 06–07 export was preserved locally under the ignored `results/archive/phase06_07_pre_phase08` directory before regeneration. Current exports were regenerated from the executor and independently verified.

## Verified primary results

| Configuration | GBO | PGO | OBO | YOO | OOS | MEY | PGS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| P0 | 75.0% | 37.5% | 0.0% | N/A | N/A | N/A | 66.25 |
| P1 | 37.5% | 100.0% | N/A | N/A | N/A | N/A | N/A |
| P2 | 37.5% | 100.0% | N/A | N/A | N/A | N/A | N/A |
| P3 | 100.0% | 37.5% | 100.0% | 100.0% | 1,897,995,850 ns | 275.0% | 83.75 |
| P4 | 100.0% | 37.5% | 100.0% | 39.1304% | 38,892,500 ns | 275.0% | 83.75 |

P3 and P4 have equal goal, repair, cost-overhead, and reliability-score outcomes on these fixtures. P4 preserves more remaining-scope step identities and used less measured computation in this execution. Neither observation establishes general superiority because the inputs are deterministic and timing is environment-dependent.

## Scientific figures

Eleven figures were generated directly from verified primary, ablation, or reviewed-comparison evidence. Every figure has a 300-DPI PNG and an SVG counterpart. Automated checks confirmed all 22 files, PNG physical-resolution metadata, and valid SVG roots. Representative outputs were visually inspected for labels, N/A handling, units, legends, layout, dependency edges, and repair identity mapping.

Reproduction command:

```console
python -m sentinel.visualization.generate \
  --results results/phase06_07 --output visualizations
```

The [figure index](../visualizations/FIGURE_INDEX.md) identifies the exact source population and interpretation for each figure.

## Reproduction commands

```console
python -m sentinel.experiments.verify results/phase06_07 \
  --output results/phase06_07/verification_report.json
python -m sentinel.experiments.cli --output results/reproduction
python -m sentinel.visualization.generate \
  --results results/phase06_07 --output visualizations
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
python -m pip check
```

The experiment command creates a separate output directory; it does not overwrite the committed release evidence unless that destination is selected explicitly.

## Release preparation

- Rewritten professional README with architecture, installation, methodology, results, commands, figures, limitations, provenance, and simulated-operation boundary.
- Added Mermaid architecture documentation, changelog, MIT release-candidate license text and recommendation, and GitHub Actions CI for Python 3.11/3.12.
- Added `sentinel-verify` and `sentinel-figures` entry points and an optional Matplotlib dependency group.
- Allowed only the sanitized `results/phase06_07` evidence through `.gitignore`; private archives, legacy academic artifacts, credentials, caches, virtual environments, build products, and the pre-Phase-08 archive remain excluded.
- Searched intended public text for local workspace paths, user-profile paths, email addresses, credential patterns, and API-key patterns. No exposed personal value or credential was found. Audit documents describe the existence of excluded student information without reproducing it.

## Final checks

Clean-environment verification succeeded with Python 3.12:

```text
hadofax-sentinel 0.2.0rc1 installed successfully
116 pytest tests passed
stored-evidence verification: verified=true, 460 traces, 50 metrics
pip check: no broken requirements
```

The primary environment also passed Ruff lint, Ruff format checking, the complete pytest suite, pip check, stored-evidence verification, and figure generation. The GitHub Actions workflow was prepared but cannot be observed on GitHub until the repository is published.

## Scientific limitations

- Manual raw fixtures are not verified LLM generations.
- Repeats are deterministic replay checks, not independent observations or uncertainty estimates.
- T5 detection depends on the explicit simulator outcome signal.
- E4, E10, and E13 remain unavailable without additional reviewed evidence artifacts.
- Measured computation time varies by machine and load and is distinct from simulated duration.
- Nominal costs, goals, causal contribution, policies, and fault schedules are synthetic model choices.
- The experiment does not establish operational cybersecurity safety, external validity, or statistical superiority.
- The suggested MIT license still requires repository-owner and any applicable institutional approval.

## Readiness

The workspace is technically ready as a release candidate: code, sanitized evidence, figures, documentation, license proposal, and CI configuration are present and reproducible. This workspace does not contain Git repository metadata, so staged-file cleanliness, commit history, branch protection, and an actual GitHub Actions run could not be verified. Those repository-host checks and license approval remain the final pre-publication gates.

## GitHub packaging follow-up

The public repository name is CyberPlan-Recovery. The internal Python distribution and module names remain unchanged for reproducibility. The packaging pass removed local virtual environments, caches, generated installation metadata, superseded result archives, and empty placeholders. The stored manifest uses portable forward-slash paths and future manifests emit the same path format. A Git attributes file preserves LF endings for hashed JSON fixtures. The proposed MIT text is kept under `docs/LICENSE_PROPOSED.txt`, pending adoption; no root license is activated. The original recorded metric values and traces are unchanged.

Packaging verification (Linux, Python 3.13.5): editable installation succeeded without fetching dependencies; all 116 tests passed; stored-evidence verification reproduced 50 metric records from 460 traces; figure generation produced 22 files. A temporary Git index included all 575 release files and all eight raw-plan hashes matched after staging. Ruff was not available in this packaging environment, and the hosted CI workflow remains untested. No new experiment runs or timing measurements were substituted for the release evidence.
