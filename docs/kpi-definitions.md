# KPI Definitions

**Status:** KPI definitions were agreed on the IEN side on 17 October 2026 (PR #62). The advisor reviewed the scenario for face validity on 6 December 2026, answered the waiting-time and lunch questions on 9 December 2026 (#101), and approved the slot rules, the consultation time and the slot shift on 16 December 2026. Since 23 December 2026 no setting awaits the advisor's approval ([decision list](decision-list.md#1-current-decisions)). Session values below are simulation scenarios, not measured characteristics of a specific clinic.

The simulation and the KPI screen of the admin service use the same KPI definitions. Only the simulation reports the slot shift, because the application does not record when a consultation starts.

| KPI | Definition | Unit |
|---|---|---|
| Patient waiting time | Consultation start time − max(appointment time, patient arrival time) | minutes |
| Mean waiting criterion | Mean patient waiting time must be below 15 minutes | minutes |
| Individual waiting ceiling | No individual patient should wait more than 60 minutes | minutes |
| Slot shift | Time the clinic room is still busy with earlier patients after a slot's planned start ([details](#slot-shift)) | minutes |
| Idle time | Time within the session during which the clinic room has no patient to see | minutes |
| Overtime | Time the clinic room is in use after the planned session end | minutes |
| Utilization | Busy time of the clinic room ÷ planned session length | ratio |

## Unit

The system is one department (General Practice); no physician is named or assigned. A session is one clinic room of the department; capacity and results belong to the department.

## Session parameters

| Parameter | Value | Source or reason |
|---|---|---|
| Slot length | 12 minutes | Project scenario (changed on 14 December 2026 from 15 minutes). The slot is close to the 10.7-minute mean consultation (slot / consultation about 1.1). The earlier 15-minute slot was twice the 7.5-minute mean consultation, which left the room idle about 60% of the time under fixed-interval booking. UK general practice books 10-minute appointments for a 9.2-minute mean face-to-face consultation (https://pmc.ncbi.nlm.nih.gov/articles/PMC5701995/). This is not a Turkey-wide standard. |
| Slots per clinic day | 40 x 12 minutes (8 open hours) | The interactive simulation spans 08:00–17:00 and uses the advisor-reviewed 12:00–13:00 lunch. It displays 20 morning + 20 afternoon slots; the first afternoon slot is 13:00. This is a scenario, not a measured clinic roster. |
| Consultation time | Normal distribution truncated to 5–15 minutes, mean 10.7 minutes; the SD is 4.64 minutes before the truncation and 2.6 minutes in the generated values | Based on a Turkish family-practice survey: 10.7 minutes mean, SD 4.64, range 3–30 (394 respondents; 14.9% response rate; survey conducted during the 2008 reform pilot) (https://pmc.ncbi.nlm.nih.gov/articles/PMC4911021/). The mean and the SD before the truncation are the survey's. The upper bound follows the decision of 14 December 2026 that one consultation lasts at most 15 minutes; the advisor approved the distribution, the lower bound and the mean on 16 December 2026. The values are self-reported, so they are a scenario, not a measured clinic distribution. The earlier 7.5-minute assumption is kept as the low sensitivity case. |
| Patient punctuality | Normal arrival offset with mean 0 and SD 4 minutes; appointment-time patients never start early | Simplifying assumption; no local arrival-time data. A 410,808-visit Italian outpatient study found 84.4% checked in before the appointment and a non-normal punctuality distribution, so it does not support a zero-mean normal fit (https://pmc.ncbi.nlm.nih.gov/articles/PMC10714636/). |
| Late-arrival grace | 15 minutes after the scheduled slot; the exact boundary is included | Team decision: an 08:00 appointment arriving at 08:15 remains eligible; a later arrival is rejected. A patient who arrives within the grace period keeps their place in the waiting queue. |
| Booking requests | 50 per 40-slot clinic day (10 additional requests; 25% above slot capacity) | Extends the 25 requests / 20 slots four-hour assumption across two blocks, preserving the same demand pressure as the earlier 20 / 16 and 40 / 32 settings. This is not an observed clinic demand estimate. |
| Daily overbook limit | None | The advisor's answer of 9 December 2026 (#101). The analytical sessions, the experiments and the interactive screen have had no daily limit since 14 December 2026, like the booking service. |
| Slot rules for extra bookings | No extra booking in the slot right before lunch or next to an overbooked slot; at most one overbooked slot in the last three of the day | Approved by the advisor on 16 December 2026; the rules replace the closed last slots of 15 December (#101). The booking service, the four-hour experiments and the interactive screen apply them. |
| Mean waiting target | Below 15 minutes | Advisor decision (9 December 2026, #101); the limit applies to the average, not to each patient. This is a project criterion, not a universal clinical standard. |
| Maximum individual wait | 60 minutes | Advisor decision (9 December 2026, #101). Individual patients may wait more than 15 minutes, but not more than 60 minutes. |
| Priority patients | Ranks 1–11 order patients who are waiting. Only an explicitly flagged life-threatening emergency interrupts active service; the patient resumes remaining service ahead of ordinary waiting patients. Rank 1 alone does not preempt. | Team-supplied categories. The public dataset has no priority-group field; interruption and rank behavior use synthetic inputs and are not part of the prediction model or ordinary result estimates. Advisor feedback on 6 December 2026 accepted the scenario rule. |

The generated consultation times lie between 5 and 15 minutes. 7.5 and 12.5 minutes are the low and the high mean of the sensitivity analysis. The interactive simulation maps synthetic appointments across 08:00–17:00. A consultation already in progress at 12:00 is not interrupted, and the patients already waiting at 12:00 are seen before the break (#101): the clinician then starts the lunch break and returns at 13:00. If no patient is in consultation or waiting at 12:00, lunch starts at 12:00. A patient who becomes ready after 12:00 starts after 13:00. Time spent on consultations after 12:00 counts as busy work time, not lunch or idle time. The actual break can therefore be shorter than one hour. Synthetic appointment times are separate from historical appointment dates. The experiments and the validation checks are four-hour results; full days are covered by section 3 of [`waiting-time-distribution.md`](waiting-time-distribution.md#3-individual-limit-on-full-days).

For the synthetic interruption check, waiting time remains the time until a patient's first service start. It does not include a pause after service has begun. The interruption count is reported in the detailed event record; this scenario does not alter ordinary result estimates. The 15-minute mean target and 60-minute individual ceiling are checked separately; exceeding the 60-minute ceiling is reported as a criterion violation rather than silently changing the queue or interrupting a consultation. Every seen patient counts with the full wait, also when it spans the lunch break: no wait is cut and the clock is not reset at 12:00.

The web booking application has its own setting for the slot length, `SLOT_MINUTES` of the web backend, with the same default of 12 minutes; this document covers the simulation scenario.

## Slot shift

When two patients come to the same slot, the second one is seen after the first, and the room is still busy when the next slot should start. The appointment times stay the same; only the real starts move. The simulation follows this from slot to slot, until a slot without a patient or a short consultation takes up the delay (approved by the advisor on 16 December 2026).

- Every slot with at least one seen patient counts. A slot that can start on time has a shift of 0 minutes.
- The lateness of the slot's own patient is not a shift.
- Statistics: the number of shifted slots, the mean shift over the counted slots and the longest shift. The interactive screen gives them for one room, for all rooms of a day and for all days, next to the plan without a rule. The replication test of the screen and `docs/experiment-results.md` add confidence intervals.

## Remaining validation work

- The advisor said on 6 December 2026 that the scenario reflects the target clinic and that the consultation-time distribution and the values of that date are suitable, and approved the current distribution (normal, truncated to 5–15 min, mean 10.7 min) on 16 December 2026. The waiting criteria and lunch handling come from the advisor's answers of 9 December 2026 (#101). Actual local measurements and statistical fit remain unverified.
- The advisor selected 12:00–13:00 as the lunch window. The app stores an 08:00-based synthetic slot time in a separate row for each explicitly saved run; these values do not alter historical appointment dates, model features, or non-simulation calculations.
