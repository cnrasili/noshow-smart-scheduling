# Documents

Contracts, decisions, results and checks of the project. A generated document names its script in its first lines: change the script and run it again, not the document.

## Contracts and decisions

| Document | Content |
|---|---|
| [`api-contract.md`](api-contract.md) | Interfaces between the web frontend, the web backend, the overbooking service and the admin service; owners of the database tables |
| [`features.md`](features.md) | Model features, their encodings and the delivery of the model |
| [`kpi-definitions.md`](kpi-definitions.md) | KPI definitions, scenario values and their sources |
| [`decision-list.md`](decision-list.md) | Record of the team's decisions; `decisions.json` holds the values the scripts read |
| [`kpi-assumption-comparison.md`](kpi-assumption-comparison.md) | Which values are measured, decided or assumed |

## Results

`python ml/apply_decisions.py` writes the first three with the decided settings and the risks of the decided model.

| Document | Content | Script |
|---|---|---|
| [`results-summary.md`](results-summary.md) | Decided setting against fixed intervals | `ml/apply_decisions.py` |
| [`experiment-results.md`](experiment-results.md) | Comparison of rules, thresholds and templates, sensitivity analysis, reminder scenario, waits above 60 minutes, number of sessions needed | `simulation/experiments.py` |
| [`waiting-time-distribution.md`](waiting-time-distribution.md) | Waiting times of single patients, cost of an extra patient, and the 60-minute limit in four-hour sessions and on full days | `simulation/wait_distribution.py` |
| [`model-comparison.md`](model-comparison.md) | Random forest, decision tree, logistic regression and rule R4 | `ml/evaluate_models.py` |

## Checks

| Document | Content | Script |
|---|---|---|
| [`temporal-leakage-check.md`](temporal-leakage-check.md) | Whether training on later days inflates the predictions; audit of the evaluation protocol | `ml/leakage_check.py` |
| [`calibration-check.md`](calibration-check.md) | Predicted risks against the observed no-show rates | `overbooking-service/analysis/calibration_check.py` |
| [`kpi-comparison.md`](kpi-comparison.md) | KPI screen and simulation on the same sessions | `overbooking-service/analysis/kpi_comparison.py` |
| [`ab-check.md`](ab-check.md) | Reminder groups and messages with test bookings | `overbooking-service/analysis/ab_check.py` |
| [`simulation-validation.md`](simulation-validation.md) | Deterministic checks of the simulation, comparison with the literature, face validity | `simulation/validate_simulation.py` runs the checks; the document is written by hand |
| [`service-compatibility.md`](service-compatibility.md) | First check of the model and the decided settings with the overbooking service, October 2026 | Written by hand |

## Guides

| Document | Content |
|---|---|
| [`user-manual.pdf`](user-manual.pdf), [Word](user-manual.docx) | User manual: installation, a first tour, every screen with its Turkish texts explained in English, troubleshooting; the PDF is exported again whenever the Word file changes |
| [`project-poster.pdf`](project-poster.pdf), [PowerPoint](project-poster.pptx) | Project poster, 70 × 100 cm; the PDF is exported again whenever the PowerPoint file changes |
| [`reproduction.md`](reproduction.md) | How to reproduce the results, and the record of every reproduction |
| [`formulas/README.md`](formulas/README.md) | Formulas of the forecasting, probability, statistics and quality-control courses, the no-show rules and the overbooking rule |
| [`proje-sunum-rehberi.md`](proje-sunum-rehberi.md), [PDF](proje-sunum-rehberi.pdf) | Presentation guide, in Turkish; the PDF is printed again whenever the text changes |
| [`design/appointment-system.html`](design/appointment-system.html) | Approved design of the web application (#66) with the rule values of October 2026 |
