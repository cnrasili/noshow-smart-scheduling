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
| Slot length | 12 minutes | Project scenario (changed on 14 December 2026 from 15 minutes). The slot is close to the 10-minute mean consultation (slot / consultation about 1.2). The earlier 15-minute slot was twice the 7.5-minute mean consultation, which left the room idle about 60% of the time under fixed-interval booking. UK general practice books 10-minute appointments for a 9.2-minute mean face-to-face consultation (https://pmc.ncbi.nlm.nih.gov/articles/PMC5701995/). This is not a Turkey-wide standard. |
| Slots per clinic day | 40 x 12 minutes (8 open hours) | The interactive simulation spans 08:00–17:00 and uses the advisor-reviewed 12:00–13:00 lunch. It displays 20 morning + 20 afternoon slots; the first afternoon slot is 13:00. This is a scenario, not a measured clinic roster. |
| Consultation time | Log-normal parameter mean 10 minutes, CV 0.43; typical band 7.5–12.5 minutes; generated values capped at 3–30 minutes | Based on a Turkish family-practice survey: 10.7 minutes mean, SD 4.64, range 3–30 (394 respondents; 14.9% response rate; survey conducted during the 2008 reform pilot) (https://pmc.ncbi.nlm.nih.gov/articles/PMC4911021/). The mean is rounded to 10 minutes, CV 0.43 is the survey's SD/mean and the bounds are its range. The values are self-reported, so they are a scenario, not a measured clinic distribution. The earlier 7.5-minute assumption is kept as the low sensitivity case. |
| Patient punctuality | Normal arrival offset with mean 0 and SD 4 minutes; appointment-time patients never start early | Simplifying assumption; no local arrival-time data. A 410,808-visit Italian outpatient study found 84.4% checked in before the appointment and a non-normal punctuality distribution, so it does not support a zero-mean normal fit (https://pmc.ncbi.nlm.nih.gov/articles/PMC10714636/). |
| Late-arrival grace | 15 minutes after the scheduled slot; the exact boundary is included | Team decision: an 08:00 appointment arriving at 08:15 remains eligible; a later arrival is rejected. A patient who arrives within the grace period keeps their place in the waiting queue. |
| Booking requests | 50 per 40-slot clinic day (10 additional requests; 25% above slot capacity) | Extends the 25 requests / 20 slots four-hour assumption across two blocks, preserving the same demand pressure as the earlier 20 / 16 and 40 / 32 settings. This is not an observed clinic demand estimate. |
| Interactive overbook limit | Up to 10 extra bookings per 40-slot clinic day | Scales the four-hour analytical limit of 5 per 20 slots. The risk rule can still place fewer; this is a simulation default, not a measured clinic limit. |
| Longest accepted mean wait | 15 minutes | Project evaluation criterion (one slot in the earlier 15-minute template); not a universal clinical standard. Advisor clarification is pending on whether this also imposes a per-patient maximum. |
| Priority patients | Ranks 1–11 order patients who are waiting. Only an explicitly flagged life-threatening emergency interrupts active service; the patient resumes remaining service ahead of ordinary waiting patients. Rank 1 alone does not preempt. | Team-supplied categories. The public dataset has no priority-group field; interruption and rank behavior use synthetic inputs and are not part of the prediction model or ordinary result estimates. Advisor feedback on 6 December 2026 accepted the scenario rule. |

The generated consultation draw is capped at 3–30 minutes. The 7.5–12.5 minute band is typical, not a hard range. The interactive simulation maps synthetic appointments across 08:00–17:00 and skips the fixed 12:00–13:00 lunch when starting appointments; an appointment already in progress may continue during lunch. That spillover is currently counted as neither overtime nor idle time, and patients still waiting at 12:00 start after 13:00. This handling is pending advisor clarification. Synthetic appointment times are separate from historical appointment dates. Earlier four-hour experiment and validation outputs have not been recomputed as full-day results.

For the synthetic interruption check, mean_wait remains the time until a patient's first service start. It does not include a pause after service has begun. The interruption count is reported in the detailed event record; this scenario does not alter ordinary result estimates.

The web booking application's slot length is maintained by the CEN issue; this document covers the IEN simulation scenario.

## Remaining validation work

- The advisor said on 6 December 2026 that the scenario reflects the target clinic and that the consultation-time distribution and values are suitable. Actual local measurements and statistical fit remain unverified.
- The advisor selected 12:00–13:00 for lunch. How to handle ongoing consultations and waiting patients at the break remains an open question (see `docs/decision-list.md`). The app stores an 08:00-based synthetic slot time, including this fixed lunch break, in a separate row for each explicitly saved run; these values do not alter historical appointment dates, model features, or non-simulation calculations.
