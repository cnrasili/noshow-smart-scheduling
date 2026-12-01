# KPI Definitions

**Status:** KPI definitions were agreed on the IEN side on 17 October 2026 (PR #62). Session values below are simulation scenarios, not measured characteristics of a specific clinic. Advisor face-validity review is still pending.

The simulation and the KPI screen of the admin service use the same KPI definitions.

| KPI | Definition | Unit |
|---|---|---|
| Patient waiting time | Consultation start time − max(appointment time, patient arrival time) | minutes |
| Idle time | Time within the session during which the clinic room has no patient to see | minutes |
| Overtime | Time the clinic room is in use after the planned session end | minutes |
| Utilization | Busy time of the clinic room ÷ planned session length | ratio |

## Unit

The system is one department (General Practice); no physician is named or assigned. A session is one clinic room of the department; capacity and results belong to the department.

## Session parameters

| Parameter | Value | Source or reason |
|---|---|---|
| Slot length | 15 minutes | Project scenario. A five-practice US primary-care cohort studied 15-minute appointments, which supports plausibility but does not establish a Turkey-wide standard (https://pmc.ncbi.nlm.nih.gov/articles/PMC8900401/). |
| Slots per session | 16 (4 hours) | Four-hour morning example, 08:00–12:00, based on the clinic hours and lunch options supplied by the team. It avoids the lunch interval and is a simulation template, not a measured clinic roster. |
| Consultation time | Log-normal parameter mean 7.5 minutes, CV 0.5; typical band 5–10 minutes; generated values capped at 3–15 minutes | Project assumption with limited tails; 7.5 minutes is the midpoint of the team's typical range. A Turkish family-practice survey reported 10.7 minutes mean, SD 4.64, and range 3–30 (394 respondents; 14.9% response rate; survey conducted during the 2008 reform pilot). Its SD/mean is about 0.43, close to the rounded CV 0.5, but its setting and collection method do not validate this project's mean or bounds (https://pmc.ncbi.nlm.nih.gov/articles/PMC4911021/). |
| Patient punctuality | Normal arrival offset with mean 0 and SD 4 minutes; appointment-time patients never start early | Simplifying assumption; no local arrival-time data. A 410,808-visit Italian outpatient study found 84.4% checked in before the appointment and a non-normal punctuality distribution, so it does not support a zero-mean normal fit (https://pmc.ncbi.nlm.nih.gov/articles/PMC10714636/). |
| Late-arrival grace | 15 minutes after the scheduled slot; the exact boundary is included | Team decision: an 08:00 appointment arriving at 08:15 remains eligible; a later arrival is rejected. A patient who arrives within the grace period keeps their place in the waiting queue. |
| Booking requests | 20 per 16-slot session (4 additional requests; 25% above slot capacity) | Demand-pressure scenario to exercise the booking rule; not an observed clinic demand estimate. The simulation screen displays slots and requests together. |
| Longest accepted mean wait | 15 minutes | Project evaluation criterion, equal to one slot; not a universal clinical standard. |
| Priority patients | Ranks 1–11; lower rank number is higher priority; applies only among patients currently waiting and never interrupts an active consultation | Team-supplied categories. The public dataset has no priority-group field, so this is tested with synthetic labels and is not part of the prediction model or ordinary result estimates. |

The generated consultation draw is capped at 3–15 minutes. The 5–10 minute band is typical, not a hard range. The requested simulation clock example uses 08:00–12:00; it is separate from historical appointment dates.

The web booking application's slot length is maintained by the CEN issue; this document covers the IEN simulation scenario.

## Open questions

- Validate the target clinic's appointment interval, consultation-time distribution, lateness pattern, and wait criterion with the advisor or local data.
- Confirm the synthetic simulation schedule with the advisor. The app stores an 08:00-based slot time in a separate row for each explicitly saved run; the value does not alter historical appointment dates, model features, or non-simulation calculations.
