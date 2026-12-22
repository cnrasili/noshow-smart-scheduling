# KPI and assumption comparison

This document answers two questions: (1) do the KPIs of the simulation measure the same thing as the application's KPI screen, and (2) which values in the simulation are **measured**, which are **decisions** and which are **assumptions**. The decisions are in `docs/decision-list.md` and `docs/decisions.json`; the figures come from `docs/experiment-results.md` and `docs/results-summary.md`.

## 1. KPI definitions: simulation and application

The definitions follow `docs/kpi-definitions.md` and are the same on both sides. The way they are computed differs:

| KPI | Simulation (`simulation/clinic_sim.py`) | Application (`GET /kpi`, `docs/api-contract.md`) | What the difference does |
|---|---|---|---|
| Wait | Start of the consultation − max(appointment time, patient's arrival); arrivals vary with real lateness | Patients are assumed to **arrive on time**; consultation start and end are not recorded | The application sees only the waiting caused by the queue; the effect of lateness in the simulation is invisible |
| Consultation time | Normal distribution truncated to 5–15 min, mean 10.7 min (SD of the drawn times 2.6 min) | A fixed time, `kpi.service_minutes` (10.7 in the service since PR #124) | Variability raises waiting and overtime; a fixed time shows them smaller |
| Slot shift | Minutes the room is still busy with earlier patients after a slot's planned start | Not available: consultation start and end are not recorded | Only the simulation reports it |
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
| Consultation time: normal distribution truncated to 5–15 min, mean 10.7 min | **Decision** (approved by the advisor, 16 Dec 2026; one consultation at most 15 min since 14 Dec 2026) | `docs/decisions.json` | Scenario values; not a local statistical fit |
| Threshold 30%, no daily limit, max 2 patients per slot | **Decision** (team; no daily limit since 14 Dec 2026) | `docs/decisions.json` | Same rule in the analytical sessions and the full-day screen |
| Slot rules: no extra booking right before lunch or next to an overbooked slot, at most one overbooked slot in the last three of the day | **Decision** (approved by the advisor, 16 Dec 2026) | `docs/decisions.json` | Same rules in the service, the analytical sessions and the full-day screen |
| Mean wait below 15 min; individual wait no more than 60 min | **Decision** (advisor, 9 Dec 2026, #101) | `decisions.json` | Mean and individual limits are checked separately |
| Slots of 12 min, 20 slots (4 hours) | **Decision** (project manager, 14 Dec 2026; final since 23 Dec 2026) | `docs/decisions.json` | Full-day default is 40 slots × 12 min; not a Turkey-wide standard |
| Consultation variability 0.43 before the truncation (SD 4.64 min) | **Decision** (approved by the advisor, 16 Dec 2026) | `docs/decisions.json` | The survey's value; the truncation leaves a variability of 0.24 |
| Lateness deviation 4 min | Assumption | `SessionConfig` | The dataset has no arrival times; it cannot be measured |
| Demand: 25% more requests than slots (25 for 20 analytical slots; 50 for 40 full-day slots) | Assumption | `SessionConfig` | The data has no times, so the daily demand cannot be related to the slots |
| Number of clinic rooms (sessions) | Decision: the single-doctor rule is **not applied**; the system is one department (General Practice) | #61 | A day's appointments are dealt to the department's clinic-room sessions; results are per session, and the number of rooms is an assumption |
| Reminder effect | **Not measured**; scenario only | `experiments.py` | A real A/B test is needed; `SMS_received` is not a randomised experiment |

## 3. Service and simulation settings

`simulation/parity_check.py` shows that the service's `rules.decide` function and the simulation's rule (threshold, slot capacity and slot rules) make **the same decision** in 20,000 random slots (difference 0). After the decision list, the settings were compared as follows; the command prints the differences:

| Setting | Service (`config.yaml`) | Decision |
|---|---|---|
| Threshold | 0.30 | 0.30 |
| Daily overbook limit | none (since 12 December 2026) | none (since 14 December 2026) |
| Slot rules for extra bookings | fixed in `rules.py` (decision of 16 December 2026) | `overbooking_constraints` (decision of 16 December 2026) |
| Consultation time (`kpi.service_minutes`) | 10.7 min (decision of 16 December 2026) | 10.7 min, the mean of the simulation |

The service has used the decided values since PR #64 (17 October 2026); before that, the limit was 2 and the consultation time 12 min. Its consultation time went from 7.5 to 10 min on 14 December 2026 and to 10.7 min with the decisions of 16 December 2026, each time the simulation's new mean.

## 4. Sensitivity: how much does each assumption change the result?

The current table is in section 4 of `docs/experiment-results.md` (difference of the decided setting from fixed intervals). With the random forest (600 paired sessions):

| Assumption | Seen | Wait (min) | Idle (min) | Overtime (min) |
|---|---|---|---|---|
| Base | +3.12 | +3.89 | −29.79 | +3.62 |
| Consultation 7.5 min | +3.12 | +0.86 | −23.40 | +0.12 |
| Consultation 12.5 min | +3.12 | +8.36 | −25.72 | +13.19 |
| Variability 0.3 | +3.12 | +3.82 | −29.90 | +3.51 |
| Variability 0.8 | +3.12 | +3.94 | −29.71 | +3.70 |
| Demand 21 requests | +0.80 | +0.86 | −8.26 | +0.18 |
| Demand 29 requests | +3.27 | +4.17 | −30.82 | +4.21 |
| Lateness deviation 8 min | +3.04 | +3.41 | −29.40 | +3.26 |
| 10 min slots, 24 slots | +3.51 | +8.68 | −23.99 | +13.71 |
| No-show rate x0.7 | +0.14 | +0.16 | −1.32 | +0.19 |
| No-show rate x1.3 | +3.58 | +3.65 | −36.37 | +2.02 |

**Reading.**

- **What can be said with confidence:** the rule raises the number of patients seen and cuts the idle time; the cost is waiting and, in most cases, overtime. The direction does not change in any sensitivity scenario.
- **What depends on the assumptions:** the size of the cost. With a 7.5 min consultation the increase in waiting is +0.86 min; with 12.5 min it is +8.36 min and overtime rises by +13.19 min.
- **The value of the rule depends on the no-show rate:** if the no-show rate drops by 30%, the rule hardly ever triggers (+0.14 patients); if it rises by 30%, the gain grows (+3.58). The no-show rate in the data is about 20%.
- **If demand does not exceed capacity** (20 requests, 20 slots), the rule is of no use: there has to be enough demand first.

## 5. Assumption register: measured, decision, assumption and how to measure it

| Value | Class | Current value | How a real measurement replaces it | Source status |
|---|---|---|---|---|
| No-show risk, show-up / no-show | **Measured** | 110,521 appointments | The application's `attended` records (`GET /ab/summary`, `/kpi`) | Dataset |
| Consultation time | **Decision** | Normal distribution truncated to 5–15 min, mean 10.7 min, SD 4.64 min before the truncation | Recording the start and end times of consultations (the service does not record them today); at least a few hundred consultations | Mean and SD of a Turkish survey, bounds by the decisions of 14 and 16 Dec 2026; not a local statistical fit |
| Slot | **Decision** | 12 min × 20 analytically; 40 × 12 min in the full-day default | The department's real calendar setting | Project scenario; not a Turkey-wide standard |
| Patient lateness | **Assumption** | Deviation 4 min | Recording the patient's check-in time | No source; the dataset has no arrival times |
| Demand (number of requests) | **Assumption** | 25 for 20 analytical slots; 50 for 40 full-day slots | Records of daily booking requests (accepted and refused) | No source; the dataset holds only the accepted ones |
| Number of rooms (sessions) | **Assumption** | Derived from the day's appointments (about 173 on the median day: 4,308 appointments, 25 requests per room) | The department's real capacity | Decision: no physician is named |
| Waiting criterion | **Decision** | Mean wait <15 min; individual wait ≤60 min | `docs/decisions.json` | The individual ceiling is checked separately; scenario violations are reported in `docs/waiting-time-distribution.md` |
| Reminder effect | **Not measured** | Scenario 0–30% | Live A/B test | `SMS_received` is not an experiment |

Sensitivity: the slot length and the consultation time change the cost (waiting and overtime) most; the no-show rate and the demand change the gain in patients most (section 4 and `docs/experiment-results.md`).
