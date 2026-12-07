# Simulation

Appointment template, overbooking policy and discrete-event simulation of a clinic session.

## Tech Stack

- Python 3.12
- SimPy for discrete-event simulation
- NumPy and pandas for input distributions and results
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
python main.py                          # everything in one go (about 30 s), then opens output/index.html
python main.py --quick                  # fast preview
python live_day.py --trace              # animated clinic day + SimPy event log in the terminal
python real_days.py                     # every real appointment record of each test day (output/whole_day.html)
python clinic_sim.py                    # fixed-interval vs threshold rule vs cost-based rule R5-A
python clinic_sim.py --sweep            # sweep the threshold of the threshold rule
python clinic_sim.py --risks risks.csv  # empirical risks (column p, optional y = 1 for no-show)
python plots.py                         # trade-off chart and one-session timeline (PNG files in output/)
python value_ladder.py --risks ../ml/data/processed/risks_random_forest.csv  # what each layer adds
python dashboard.py --risks ../ml/data/processed/risks_random_forest.csv    # KPI-card dashboard: output/dashboard.html
```

- Policies: `fixed_interval`, `threshold_rule` (same logic as `overbooking-service/overbooking_service/rules.py`), `cost_rule` (R5-A: add a patient if P(shows >= capacity) < 1/(1+r), adapted from airline overbooking).
- All policies see the same booking requests, show-ups, arrival offsets and service times in each replication, so differences are paired.
- `clinic_sim.py` single-session defaults (16 slots of 15 min; 20 booking requests; up to 4 overbook slots) remain useful for the four-hour analytical examples. The interactive daily plan defaults to 32 slots of 15 min, 40 requests, and up to 8 overbook slots, spanning 08:00–17:00 with a fixed 12:00–13:00 lunch; it has 16 morning and 16 afternoon slots. This scales the 25% excess-demand ratio across a full day. Both are **assumptions**, not measured clinic values. Other defaults are log-normal service-time parameter mean 7.5 min, typical 5–10 min, draws bounded to 3–15 min, CV 0.5; arrival SD 4 min; 15-minute late-arrival grace; Beta(2, 8) risks.

### Synthetic life-threatening emergency demo

The interactive screen has an optional emergency control, off by default. It adds one synthetic emergency to the first session on a selected day, at a chosen time from 08:00 to 17:00 and for 3–15 minutes; it cannot start during the lunch break. If a consultation is active, the emergency preempts it. The interrupted patient resumes the remaining service before ordinary waiting patients. Rank 1 alone never interrupts an active consultation. The Kaggle data has no emergency or priority-group fields; the synthetic event does not change model predictions, and turning the control off preserves the regular simulation results for the same date, settings, and seed. The displayed mean wait ends at the patient's first service start; it does not include a pause after service has started. When a one-day plan is explicitly saved, the emergency event is stored in `simulation_runs.parameters.emergency_event` and read back for that run; it is not added to the historical appointment dataset. See the [advisor review](../docs/decision-list.md#advisor-review-on-6-december-2026).

### Save a simulation plan

Choose one day, then select **Bu günün simülasyon planını DB'ye kaydet** to create a separate
database run. The simulation reads that run's baseline and selected-rule slot assignments
back from `simulation_appointment_assignments` before calculating results. It stores synthetic
times at 08:00-based local clinic time and skips the fixed 12:00–13:00 lunch when placing afternoon slots;
historical dates and model inputs stay unchanged.
This action needs the shared database models (`pip install -e db` from the repository root,
Python 3.12 or later), `DATABASE_URL`, the database migrations, and the public dataset loaded.
Changing settings or running the simulation normally does not write to the database.
