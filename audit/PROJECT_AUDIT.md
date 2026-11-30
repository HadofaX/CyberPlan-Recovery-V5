# Deney 5 technical audit

Phase 00 covers the original university assignment and its submitted solution. The archive contains a working symbolic checker for predefined action lists and a deterministic generator for experimental tables. It contains no LLM plan-generation pipeline, STRIPS search, HTN decomposition engine, stepwise tool simulator, full replanner, or SD-YPO repair engine. The reported P4 score of 100.00 is reproducible from the simulator's assigned outcomes. It provides no empirical estimate of local repair reliability.

## Scope and evidence

| Evidence | Identification |
| --- | --- |
| Original submission | `Deney5_YZ .zip`, SHA-256 `CFD3B9B3E9878BC746A2E57544297B1DE89CF225B7C221F97406DD3085F8D9C4` |
| Original specification | `Deney_5.docx`, SHA-256 `0DCDD3D57B6F7CF4455642DCF0322682BF22FABBE5527CF728E880B2CC3A2B5C`. The copies in `deneyler` and `Hafta 4` have the same hash. |
| Scope boundary | The ZIP contains 11 files and two directory entries. Later Sentinel packages were outside the original Deney 5 audit. |

**Verified** denotes direct evidence from the assignment, submission, or isolated replay. **Submission assumption** denotes a modeling choice made by the original submission. **Open** denotes a requirement or provenance question the sources leave unresolved. See [Requirements](REQUIREMENTS.md), [Known issues](KNOWN_ISSUES.md), and [Reusability report](REUSABILITY_REPORT.md).

## File inventory

Paths below are relative to `Deney5_Teslim_Paketi/` inside the ZIP unless otherwise noted.

| File | Purpose and observed behavior |
| --- | --- |
| `Deney_5.docx` (outside ZIP) | Assignment with the experiment objective, domain, evaluation protocol, and blank deliverable tables. Primary source for requirements. |
| `Deney5_Raporu_Tamamlanmis.docx` | Completed report with scenario assumptions, submitted plans, metrics, comparisons, prompts, disclosure, and six embedded PNGs. Several claims about validation and repair exceed the behavior of the supplied code. Contains student information. |
| `Deney5_Analiz_Calistirilmis.ipynb` | Executed analysis notebook. Invokes the Python script, reads CSVs, groups task successes, displays tables, and recalculates PGS. Contains four Markdown cells and seven code cells with saved outputs. |
| `Deney5_Tum_Sonuclar.xlsx` | Nine visible sheets. `Baslangic_Hedef` and `STRIPS_Eylemler` mirror the scenario and action model. `Ham_LLM_Planlari`, `Plan_Dogrulama`, `200_Deney`, `Onarim_Karsilastirma`, `Genel_Metrikler`, and `Ablation` mirror the six CSVs. `Iyilestirme_Plani` lists proposed controls. A chart references the PGO and GBO columns. There are zero worksheet formulas. |
| `deney5_solution.py` | Standalone Python and pandas script. Defines domain, fixed plans, scenario hooks, checker, outcome formulas, table aggregation, and exports. Executes during import. |
| `veriler/experiment_model.json` | Export of the seed, actions, scenario starts/goals, raw/STRIPS/HTN plan lists, and rule text. The script defines these in Python and writes the JSON. |
| `veriler/raw_llm_plans.csv` | Eight fixed raw sequences with step counts, validity, and checker codes. The sequences consist of action IDs. |
| `veriler/plan_validation.csv` | Forty configuration/scenario checks, one per fixed plan template. Records invalid tools, precondition failures, unmet goals labeled as missing steps, and a constant zero conflict flag. |
| `veriler/experiment_200_runs.csv` | 200 configuration/scenario/repeat records with generated outcomes, call counts, fault labels, and cost/time estimates. The columns contain run summaries. |
| `veriler/general_metrics.csv` | Five configuration aggregates. Validation rates come from the 40 checks, and outcome and repair rates come from the run summary generator. |
| `veriler/repair_comparison.csv` | Sixteen scenario/method means for P3 and P4, averaged over the five run rows for each pair, including the no-fault cases. |
| `veriler/ablation_results.csv` | Six numerical AB0–AB5 rows copied directly from Python literals. |

The ZIP has no dependency manifest, test suite, README, license, raw model transcripts, actual tool-outcome traces, or source for building the workbook, report, and plots.

## Python and notebook review

| Python lines | Behavior |
| --- | --- |
| 1–10 | Imports pandas, fixes a seed, and creates an absolute `/mnt/data/deney5_output` directory at module load. |
| 13–100 | Defines 14 STRIPS-style actions, eight operationalized scenarios, and three manually populated plan dictionaries. `VERIFIED_PLANS` is a shallow copy of the STRIPS dictionary. The R1–R10 dictionary is descriptive text. |
| 103–165 | Adds scenario-specific facts, checks tool IDs and preconditions, and projects add/delete effects. Explicitly enforces R1 for A6 and logging at completion, reports missing A8 approval, and marks four action IDs as unnecessary only in S5. Other rules are covered to the extent that their predicates appear in modeled preconditions. |
| 167–181 | Evaluates one fixed candidate per configuration/scenario. P0 gets no external updates. P1–P4 get them, including before A9 in S3. P1, P3, and P4 share sequences. |
| 183–279 | Chooses fault labels and assigns success, changed steps, extra calls, time, and cost by configuration branch. It uses a precomputed validity flag and the plan's nominal totals as inputs. |
| 281–328 | Writes the 200-row run grid and computes general metrics and the comparison table. |
| 330–354 | Exports literal ablation rows, validates and exports the raw samples, and writes the JSON snapshot. |

Notebook cells are counted from one in file order. Cell 3 invokes the script with `subprocess.run`; cells 4–6 load three generated CSVs, display metrics and validation, and group the recorded success flags. Cell 8 recomputes PGS from the general metrics table. Cells 9–10 display repair and ablation CSVs. Cell 11 states four scenario-modeling assumptions. The saved cell-3 listing includes six PNGs, while the delivered script only writes the seven data files. The archive supplies no plot-generation cell, so the saved listing could reflect prior files in the same directory or a different run environment.

## Verification and results provenance

The audit replayed the supplied Python logic twice in isolated temporary directories with Python 3.12.14 and pandas 3.0.1. The only change was redirecting the hardcoded output path in the temporary execution. All six CSVs and the JSON matched their packaged counterparts after newline normalization, and the two replays were byte-identical to each other. The seven notebook code cells also ran successfully after redirecting the temporary notebook's root and script output paths. This regenerated the same seven data files. The audit did not run any real security tools or call an LLM.

All six workbook CSV projections matched the source CSVs, and its action and scenario sheets matched the JSON. The notebook's stored metric, validation, comparison, and ablation tables matched their CSV projections. All five stored PGS values matched recomputation. The report's repair comparison, general metrics, PGS scores and levels, and numeric ablation results matched the corresponding data. This establishes lineage to the supplied script and its inputs.

| Configuration | Valid templates / 8 | Goal achieved / 40 | Repair success / 30 labeled fault cases | PGS |
| --- | ---: | ---: | ---: | ---: |
| P0 | 2 | 10 | 0 | 40.37 |
| P1 | 8 | 10 | 0 | 67.50 |
| P2 | 8 | 35 | 25 | 94.58 |
| P3 | 8 | 39 | 29 | 98.92 |
| P4 | 8 | 40 | 30 | 100.00 |

- **Computed from implemented logic.** The plan checker truly evaluates the predefined sequences under the submission's state assumptions. The metrics and comparison aggregations calculate over those checks and the synthetic run rows.
- **Assigned by the run model.** P0 only completes a labeled-fault case for pre-valid S2. P1 fails every labeled-fault case. P2 completes every pre-valid fault case without T5 and increments counters for T1/T3. P3 completes every pre-valid fault case except S8 repeat 4. P4 completes every pre-valid case. P3 and P4 never construct, apply, or revalidate a repaired plan.
- **Fixed data.** The raw, STRIPS, and HTN sequences are supplied as code literals. The completed report attributes the raw examples to ChatGPT and shows sample prompts, but the package cannot verify the original model responses or sampling conditions. Every ablation performance number, including PGS, is a literal.
- **Repeat variation.** All 200 keys are present. Across repeats within the same configuration/scenario, only the S8 faulted-tool field and the S8 P3 success flags vary after excluding the repeat index. S8 samples use `Random(20260807 + repeat)`; repeats 1 and 2 select the same ordered faults, as do repeats 4 and 5. The counts measure output records from one scenario-specific set of templates.

## Public repository privacy

| Location | Verified evidence and disposition |
| --- | --- |
| Completed report cover, `word/document.xml` | Contains a student's full name and student identification number. Omit the original report and ZIP from the public repository. Redact both fields if producing a public derivative. The blank signature fields in the disclosure do not remove the cover values. |
| Specification and completed report, `docProps/core.xml` | The specification has populated creator and last-modified-by fields with author/account values. The completed report has a generator creator value and a populated last-modified-by value. Strip identifying metadata from public derivatives and review publication rights for the course handout independently. |
| Report footer, custom XML, and six figures | Checked the packaged auxiliary XML and reviewed the embedded images. No additional copy of the student's report identity was identified in those parts. The figures display summary data. |
| Code, notebook source and stored outputs, CSVs and JSON | Targeted scan found no match for the cover name or student number and no obvious email address or common API-key token patterns. The workbook's visible data sheets contained no match for the cover identity in the OOXML scan. This is limited to the supplied package. |

The four audit files omit identity values. Input archives and documents were preserved. Phase 00 stops at the audit and reuse recommendations.
