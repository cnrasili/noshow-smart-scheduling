# KPI and assumption comparison

This document answers two questions: (1) do the KPIs of the simulation measure the same thing as the application's KPI screen, and (2) which values in the simulation are **measured**, which are **decisions** and which are **assumptions**. The decisions are in `docs/decision-list.md` and `docs/decisions.json`; the figures come from `docs/experiment-results.md` and `docs/results-summary.md`.

## 1. KPI definitions: simulation and application

The definitions follow `docs/kpi-definitions.md` and are the same on both sides. The way they are computed differs:

| KPI | Simulation (`simulation/clinic_sim.py`) | Application (`GET /kpi`, `docs/api-contract.md`) | What the difference does |
|---|---|---|---|
| Wait | Start of the consultation − max(appointment time, patient's arrival); arrivals vary with real lateness | Patients are assumed to **arrive on time**; consultation start and end are not recorded | The application sees only the waiting caused by the queue; the effect of lateness in the simulation is invisible |
| Consultation time | Log-normal parameter mean 10 min (typical 7.5–12.5 min; simulated 3–15 min), CV 0.43 | A fixed time, `kpi.service_minutes` (10 in the service since 14 December 2026) | Variability raises waiting and overtime; a fixed time shows them smaller |
| Idle time | Minutes without a patient within the session | Same definition, with fixed-time patients | Similar; the difference comes from the consultation time |
| Overtime | End of the last consultation − end of the session | Same definition, with fixed-time patients | Same |
| Utilization | Busy time ÷ session length | Same definition | Same |
| Session length | Analytical: 20 slots × 12 min = 240 min; interactive full day: 40 slots × 12 min = 480 working minutes | First slot start – last slot end, or the working hours (`kpi.session`) | Depends on the slot template chosen |

**Conclusion.** Both sides use the same definitions, but the application measures more optimistically (patients on time, a fixed consultation time). If the report puts simulation and application figures side by side, this difference has to be stated. The only "measured" values are the number of patients and the no-show rate from the `attended` records of the application; waiting, idle time and overtime are **model outputs** on both sides, not direct measurements.

## 2. Measured, decision and assumption

| Value | Status | Source | Note |
|---|---|---|---|
| No-show risk | **Measured** (predicted on the 27 days the model did not see) | `ml/data/processed/` | Evaluation split by time (`docs/model-comparison.md`) |
| Show-up / no-show | **Measured** (110,521 real appointments) | Kaggle data | — |
| Log-normal consultation time, mean parameter 10 min (typical 7.5–12.5; simulated 3–15 min) | **Decision** (project manager, 14 Dec 2026: one consultation at most 15 min) | `docs/decisions.json` | Scenario values; not a local statistical fit |
| Threshold 30%, no daily limit, max 2 patients per slot | **Decision** (team; no daily limit since 14 Dec 2026) | `docs/decisions.json` | Same rule in the analytical sessions and the full-day screen |
| No extra bookings in the last 3 slots of each four-hour block | **Decision** (project manager, 15 Dec 2026) | `docs/decisions.json` | Applied in the analytical sessions; the full-day screen follows with #101 |
| Mean wait below 15 min; individual wait no more than 60 min | **Decision** (advisor, 9 Dec 2026, #101) | `decisions.json` | Mean and individual limits are checked separately |
| Slots of 12 min, 20 slots (4 hours) | **Decision** (team; advisor reviewed the scenario) | `docs/decisions.json` | Full-day default is 40 slots × 12 min; not a Turkey-wide standard |
| Consultation variability 0.43 | **Decision** (project manager, 14 Dec 2026) | `docs/decisions.json` | Log-normal duration remains a scenario, not a local statistical fit |
| Lateness deviation 4 min | Assumption | `SessionConfig` | The dataset has no arrival times; it cannot be measured |
| Demand: 25% more requests than slots (25 for 20 analytical slots; 50 for 40 full-day slots) | Assumption | `SessionConfig` | The data has no times, so the daily demand cannot be related to the slots |
| Number of clinic rooms (sessions) | Decision: the single-doctor rule is **not applied**; the system is one department (General Practice) | #61 | A day's appointments are dealt to the department's clinic-room sessions; results are per session, and the number of rooms is an assumption |
| Reminder effect | **Not measured**; scenario only | `experiments.py` | A real A/B test is needed; `SMS_received` is not a randomised experiment |

## 3. Service and simulation settings

`simulation/parity_check.py` shows that the service's `rules.decide` function and the simulation's rule (threshold, slot capacity and last slots) make **the same decision** in 20,000 random slots (difference 0). After the decision list, the settings were compared as follows; the command prints the differences:

| Setting | Service (`config.yaml`) | Decision |
|---|---|---|
| Threshold | 0.30 | 0.30 |
| Daily overbook limit | none (since 12 December 2026) | none (since 14 December 2026) |
| Last slots of a block without extra bookings (`closed_last_slots`) | 3 (since 15 December 2026) | 3 (since 15 December 2026); the full-day screen applies it with #101 |
| Consultation time (`kpi.service_minutes`) | 10 min (since 14 December 2026) | 10 min simulation parameter |

The service has used the decided values since PR #64 (17 October 2026); before that, the limit was 2 and the consultation time 12 min. On 14 December 2026 its consultation time went from 7.5 to 10 min, the simulation's new mean.

## 4. Sensitivity: how much does each assumption change the result?

The current table is in section 4 of `docs/experiment-results.md` (difference of the decided setting from fixed intervals). With the random forest (600 paired sessions):

| Assumption | Seen | Wait (min) | Idle (min) | Overtime (min) |
|---|---|---|---|---|
| Base | +3.24 | +2.82 | −29.93 | +0.94 |
| Consultation 7.5 min | +3.24 | +1.11 | −23.89 | +0.06 |
| Consultation 12.5 min | +3.24 | +6.14 | −30.65 | +5.78 |
| Variability 0.3 | +3.24 | +3.04 | −30.72 | +1.09 |
| Variability 0.8 | +3.24 | +2.10 | −27.33 | +0.45 |
| Demand 21 requests | +0.79 | +0.55 | −7.66 | +0.03 |
| Demand 29 requests | +3.68 | +3.25 | −33.86 | +1.28 |
| Lateness deviation 8 min | +3.15 | +2.51 | −29.13 | +0.91 |
| 10 min slots, 24 slots | +3.63 | +5.92 | −29.10 | +6.09 |
| No-show rate x0.7 | +0.12 | +0.12 | −1.08 | +0.10 |
| No-show rate x1.3 | +3.65 | +2.84 | −34.38 | +0.46 |

**Reading.**

- **What can be said with confidence:** the rule raises the number of patients seen and cuts the idle time; the cost is waiting and, in most cases, overtime. The direction does not change in any sensitivity scenario.
- **What depends on the assumptions:** the size of the cost. With a 7.5 min consultation the increase in waiting is +1.11 min; with 12.5 min it is +6.14 min and overtime rises by +5.78 min.
- **The value of the rule depends on the no-show rate:** if the no-show rate drops by 30%, the rule hardly ever triggers (+0.12 patients); if it rises by 30%, the gain grows (+3.65). The no-show rate in the data is about 20%.
- **If demand does not exceed capacity** (20 requests, 20 slots), the rule is of no use: there has to be enough demand first.

## 5. Assumption register: measured, decision, assumption and how to measure it

| Value | Class | Current value | How a real measurement replaces it | Source status |
|---|---|---|---|---|
| No-show risk, show-up / no-show | **Measured** | 110,521 appointments | The application's `attended` records (`GET /ab/summary`, `/kpi`) | Dataset |
| Consultation time | **Decision** | Log-normal parameter mean 10 min, CV 0.43; typical 7.5–12.5; simulated 3–15 min | Recording the start and end times of consultations (the service does not record them today); at least a few hundred consultations | Turkish survey, capped at 15 min by the decision of 14 Dec 2026; not a local statistical fit |
| Slot | **Decision** | 12 min × 20 analytically; 40 × 12 min in the full-day default | The department's real calendar setting | Project scenario; not a Turkey-wide standard |
| Patient lateness | **Assumption** | Deviation 4 min | Recording the patient's check-in time | No source; the dataset has no arrival times |
| Demand (number of requests) | **Assumption** | 25 for 20 analytical slots; 50 for 40 full-day slots | Records of daily booking requests (accepted and refused) | No source; the dataset holds only the accepted ones |
| Number of rooms (sessions) | **Assumption** | Derived from the day's appointments (about 173 on the median day: 4,308 appointments, 25 requests per room) | The department's real capacity | Decision: no physician is named |
| Waiting criterion | **Decision** | Mean wait <15 min; individual wait ≤60 min | `docs/decisions.json` | The individual ceiling is checked separately; scenario violations are reported in `docs/waiting-time-distribution.md` |
| Reminder effect | **Not measured** | Scenario 0–30% | Live A/B test | `SMS_received` is not an experiment |

Sensitivity: the slot length and the consultation time change the cost (waiting and overtime) most; the no-show rate and the demand change the gain in patients most (section 4 and `docs/experiment-results.md`).
