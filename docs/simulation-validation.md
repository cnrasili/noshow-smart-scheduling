# Simulation validation

Run the deterministic checks from the repository root with:

    python simulation/validate_simulation.py

The checks use hand-built inputs and do not load the full appointment dataset. They validate mechanics and arithmetic under the agreed scenario; they do not establish that the scenario reproduces a specific clinic.

## Deterministic checks

| Check | Expected | Simulated |
|---|---|---|
| One punctual patient; 5-minute service in a 15-minute slot | 1 seen; 0 wait; 10 idle; 0 overtime; utilization 5/15 = 0.3333 | 1; 0; 10; 0; 0.3333 |
| Zero predicted no-show risk, 20 requests, 16 slots | 16 booked; 4 deferred; 0 overbooked slots | 16; 4; 0 |
| Threshold zero, 20 requests, daily limit 4 | 20 booked; 0 deferred; 4 overbooked slots | 20; 0; 4 |
| 08:05 arrival while a 08:00 patient's 10-minute consultation is active | Both seen; the late patient starts at 08:10 after the current consultation; the appointment times of later slots do not change | Both seen; start 08:10; mean wait 2.5 minutes |
| 08:15 arrival to an 08:00 slot | Eligible at the inclusive deadline | Seen; starts at 08:15 |
| 08:15:01 arrival to an 08:00 slot | Rejected after the deadline | 0 seen; 1 late rejection |
| Ordinary rank-1 patient arrives during an active consultation while a standard patient waits | Active consultation is not interrupted; rank-1 patient goes next; standard patient follows | Starts at 0, 5, and 10 minutes |
| Life-threatening emergency arrives at minute 2 during a 10-minute consultation; emergency service takes 3 minutes | Active service pauses; emergency finishes at minute 5; interrupted patient resumes and finishes at minute 13; ordinary waiting patient starts at minute 13 | Emergency ends at 5; interrupted service ends at 13; waiting patient starts at 13; one interruption; 3 minutes overtime |

The last two checks replay a given plan with three patients in one slot, which the decided rule would not book; they test the waiting queue only. Exact inputs, assertions, and printed KPI values are in simulation/validate_simulation.py. The pytest suite runs these checks too (`simulation/tests/test_validation.py`) and tests the threshold's empty-slot, low-risk, high-risk, and daily-limit behavior, the slot rules, the slot shift, and the waits through the lunch break and in an overloaded morning on plans worked out by hand (`simulation/tests/test_clinic_sim.py`).

## Demand assumption on the simulation screen

The interactive results summary shows the daily request count (`R.requests`) beside the slot template (`tp.n_slots` and `tp.slot_min`). Its current default is 50 requests for 40 slots of 12 minutes; the one-hour lunch changes the morning/afternoon split without changing total open minutes. The generic four-hour `simulate_session` validation cases above still use 20 requests for 16 slots.

## Literature comparison

The current project setting gives 19.13 patients seen, 5.27 min mean wait, 85% utilization, 40.99 min idle time, and 5.79 min overtime per 20-slot session (`docs/results-summary.md`). A risk-based scheduling study using 400 simulated clinic days at a Veterans Affairs medical center reported 30 scheduled patients and 25.1 arrivals under one-per-slot scheduling, versus 32.5 scheduled and 28.3 arrivals under its Mu–Law policy. Mean wait rose from 3.4 to 9.9 minutes in one setting (or 7.6 minutes with a higher waiting-cost setting), utilization rose from 78% to 91% (or 87%), idle time fell from 79.6 to 37.6 minutes (or 60.2), and overtime fell from 5.7 to 2.7 minutes (or 0.9) (Daggy et al., https://doi.org/10.1177/1460458210380521).

These figures are not a target range for this project. The study schedules roughly 30 patients per clinic day and optimizes patient-specific no-show probabilities and cost weights; this project uses a 20-slot, four-hour scenario, a 10.7-minute mean consultation, 25 requests, and a simpler threshold rule. The study supports reporting waiting, idle time, utilization, and overtime together; it does not validate this project's numerical results.

The directions agree for the patients seen, the waiting time, the idle time and the utilization. Overtime is the exception: it falls in the study and rises in this project (from 2.23 to 5.79 minutes). A likely reason is that the study's method builds the whole schedule anew and counts overtime as a cost, while this project keeps the normal schedule and only adds patients to it.

A second outpatient simulation study (Lee et al., 2013) compares open access and overbooking under different demand and no-show settings, with four measures: overtime, unmet demand, waiting in the clinic and use of the slots. It finds overbooking generally better and more robust across different clinic environments. Its model uses a different clinic and longer service times, so the comparison is qualitative only (https://doi.org/10.1177/0037549713505332).

## Face validity

Advisor feedback dated 6 December 2026: the scenario reflects the target clinic; lunch is 12:00–13:00; the full-day scale is appropriate; the consultation-time distribution and selected values are suitable; the result interpretation is appropriate; life-threatening emergencies interrupt active service; and the 16/20 analytical and 32/40 interactive contexts should remain separate. This is face-validity feedback, not a statistical fit to measured local clinic data. On 16 December 2026 the advisor approved the current slot rules, the current consultation time and the slot shift ([decision list](decision-list.md#decisions-of-16-december-2026-approved-by-the-advisor)).

The emergency check's waiting KPI measures time until first service starts; it does not add the interruption pause. The detailed event row records the number of interruptions.
