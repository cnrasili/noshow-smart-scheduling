# Simulation

Appointment template, overbooking policy and discrete-event simulation of a clinic session.

## Tech Stack

- Python 3.12
- SimPy for discrete-event simulation
- NumPy and pandas for input distributions and results
- scikit-learn and SciPy for the statistics of the interactive screen
- matplotlib for charts

## Scope

- Clinic session parameters: slot length, number of slots, service time, patient punctuality
- Appointment template design
- No-show-aware overbooking policy
- Simulation of fixed-interval booking and selective overbooking
- Comparison of patient waiting time, idle time and overtime (see [KPI definitions](../docs/kpi-definitions.md))

## Development

```bash
python -m venv .venv
pip install -r requirements.txt
```

## Clinic Session Simulation

[`clinic_sim.py`](clinic_sim.py) simulates one clinic room session with SimPy and compares booking policies on the KPIs in [`docs/kpi-definitions.md`](../docs/kpi-definitions.md).

```bash
python app.py                           # INTERACTIVE simulation in its own window (no tabs, closes with the window): pick a day, risk source, rule and template, press Run
python app.py --browser                 # same, in a normal browser tab (http://127.0.0.1:8770)
python main.py                          # all result pages in one go (about a minute), then opens output/index.html
python main.py --quick                  # fast preview
python live_day.py --trace              # animated clinic day + SimPy event log in the terminal
python real_days.py                     # every real appointment record of each test day (output/whole_day.html)
python clinic_sim.py                    # fixed-interval vs threshold rule vs cost-based rule R5-A
python clinic_sim.py --sweep            # sweep the threshold of the threshold rule
python clinic_sim.py --risks risks.csv  # empirical risks (column p, optional y = 1 for no-show)
python plots.py                         # trade-off chart and one-session timeline (PNG files in output/)
python value_ladder.py --risks data/risks_random_forest.csv.gz  # what each layer adds
python dashboard.py --risks data/risks_random_forest.csv.gz     # KPI-card dashboard: output/dashboard.html
python parity_check.py                  # the threshold rule against the rule of the booking service
python validate_simulation.py           # deterministic checks, see docs/simulation-validation.md
python build_records.py                 # rebuilds docs/design/records.js, the dataset days of the approved design
```

The decided results come from `experiments.py` ([`docs/experiment-results.md`](../docs/experiment-results.md), [`docs/results-summary.md`](../docs/results-summary.md)) and `wait_distribution.py` ([`docs/waiting-time-distribution.md`](../docs/waiting-time-distribution.md)). Run both with `python ml/apply_decisions.py --skip-model` from the repository root, which gives them the risks of the decided model. Started on their own they read `risks_all_days.csv`, the predictions of another random forest, and write other numbers into the documents; `--quick` only checks the code and overwrites the documents too.

- Policies: `fixed_interval`, `threshold_rule` (same logic as `overbooking-service/overbooking_service/rules.py`), `cost_rule` (R5-A: add a patient if P(shows >= capacity) < 1/(1+r), adapted from airline overbooking), `expected_value_rule` (R5-B, the airline rule: add a patient while the expected number of shows is below the capacity). The formulas are in [`docs/formulas/overbooking.md`](../docs/formulas/overbooking.md).
- All policies see the same booking requests, show-ups, arrival offsets and service times in each replication, so differences are paired.
- `book` in `clinic_sim.py` keeps three slot rules for every policy and template: no extra booking in the slot right before lunch, none next to an overbooked slot, and at most one overbooked slot in the last three of the day (approved by the advisor on 16 December 2026, `overbooking_constraints` in [`docs/decisions.json`](../docs/decisions.json)). The experiments, the interactive screen and the pages of `main.py` all use it. A four-hour session counts as the morning, so its last slot is the one right before lunch.
- `slot_shifts` in `clinic_sim.py` follows the slot shift: how many minutes the room is still busy with earlier patients after a slot's planned start ([definition](../docs/kpi-definitions.md#slot-shift)). The screen writes it under the slot's time ("Kayma +N dk") at the moment the room becomes free. The line at the end of the day, the comparison with the plan without a rule, the results of all rooms and the replication test report its statistics; `experiments.py` reports the mean.
- `simulate_session` counts the patients who wait longer than 60 minutes (`long_waits`) and, among them, those who wait through the lunch break (`long_waits_noon`). No wait is cut, and no rule is added for these patients. The numbers are in [`docs/waiting-time-distribution.md`](../docs/waiting-time-distribution.md#3-individual-limit-on-full-days).
- The template is a decision (`docs/decisions.json`), not the outcome of a contest. The template page of `main.py` marks the decided template; the other rows show what a different template or rule would change. Every row gets the same 25 requests per session and is compared with 20 slots of 12 minutes without a rule.
- `clinic_sim.py` single-session defaults (20 slots of 12 min; 25 booking requests; no daily overbook limit) remain useful for the four-hour analytical examples. The interactive daily plan defaults to 40 slots of 12 min and 50 requests without a daily overbook limit, spanning 08:00–17:00 with a fixed 12:00–13:00 lunch; it has 20 morning and 20 afternoon slots. This scales the 25% excess-demand ratio across a full day. Both are **assumptions**, not measured clinic values. Other defaults are a normal service time truncated to 5–15 min (one consultation at most 15 min) with a mean of 10.7 min and an SD of 4.64 min before the truncation (Turkish family-practice survey: mean 10.7 min, SD 4.64, range 3–30); arrival SD 4 min; 15-minute late-arrival grace; Beta(2, 8) risks. Until 14 December 2026 the defaults were 15-minute slots and a 7.5-minute consultation (16 / 20 per session, 32 / 40 per day); until the decisions of 16 December 2026 the consultation time was log-normal with mean 10 min and CV 0.43, bounded to 3–15 min.

### Interactive screen

`app.py` reads two files in [`data/`](data/): `risks_decision_model.csv.gz` with the risks of the decided random forest (written by `ml/apply_decisions.py`) and `risks_all_days.csv.gz` with the other risk sources (written by `ml/build_reports.py`). Both are in the repository, so the screen starts on a new computer without a model run; so do the result pages of `main.py`, which also use `risks_random_forest.csv.gz`.

| Tab | Content |
|---|---|
| Bir odanın günü | One clinic room minute by minute, compared with the same day without a rule |
| Tüm odalar ve sonuçlar | All rooms of one day or of the 27 days against the plan without a rule, with the number of patients who wait longer than 60 minutes |
| İstatistiksel veriler | Mean prediction error with its interval, control chart of the daily no-show rate (it opens with the classic p chart; the second button draws Laney p′), and the effect of the rule on 500 paired room days |
| Model Kalibrasyon Kontrolü | Predicted risks against the observed no-show rates, for the random forest and the logistic regression |

The button **Replikasyon testi** repeats the 27 days with new random numbers until the simulation noise is small enough ([formula](../docs/formulas/probability.md#2-confidence-intervals)). The default settings need 14 passes, about three minutes.

The boxes titled **Yorum** explain the results in Turkish. [`interpret.py`](interpret.py) chooses ready sentences by the results and fills in the numbers of the run, so the same result always gives the same text. The program contains no language model ([decision list](../docs/decision-list.md#1-current-decisions)).

### Synthetic life-threatening emergency data

The interactive screen reads synthetic emergency input from [`data/synthetic_emergency_events.csv`](data/synthetic_emergency_events.csv). Its sample record is 6 June 2016 at 08:16 for 5 minutes in session 0. This is a simulation-only fixture, not an observed Kaggle event. Selecting that date loads the event without a UI control; the event interrupts a consultation only if one is active at 08:16. Use the one-minute step or slow playback to see the pause. Full-date aggregates exclude this single demonstration event. Rank 1 alone never interrupts an active consultation. The displayed mean wait ends at the patient's first service start; it does not include a pause after service has started. When a one-day plan is explicitly saved, the event record is snapshotted in `simulation_runs.parameters.emergency_event`; it does not alter the historical appointment dataset or model inputs. See the [advisor review](../docs/decision-list.md#advisor-review-on-6-december-2026-settings-at-that-time).

### Save a simulation plan

Choose one day, then select **Bu günün simülasyon planını DB'ye kaydet** to create a separate
database run. The simulation reads that run's baseline and selected-rule slot assignments
back from `simulation_appointment_assignments` before calculating results. It stores synthetic
times at 08:00-based local clinic time and skips the fixed 12:00–13:00 lunch when placing afternoon slots.
If the selected date has a synthetic emergency record, the run snapshots that input too. Historical
dates and model inputs stay unchanged.
This action needs the shared database models (`pip install -e db` from the repository root,
Python 3.12 or later), `DATABASE_URL`, the database migrations, and the public dataset loaded.
Changing settings or running the simulation normally does not write to the database.
