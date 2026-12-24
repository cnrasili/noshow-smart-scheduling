# Team decision list (IEN)

This file is the **single record** of the project's decisions. The machine-readable side is `docs/decisions.json`. When a decision changes, both are updated together and `python ml/apply_decisions.py` runs; the model and the results are rebuilt (section 3). Current figures: `docs/results-summary.md`.

## 1. Current decisions

<!-- DECISIONS:BEGIN -->
| Decision | Choice | Who |
|---|---|---|
| 1. Model (#7) | Random forest (final); Decision tree for comparison under `ml/models/candidates/` | Team |
| 2. Waiting-time criteria | Mean wait < 15 min; individual wait ≤ 60 min | Team + advisor |
| 3. Rule setting (#8) | Threshold 30%, no daily overbook limit, at most 2 patients per slot, no adjacent overbooked slots, no extra booking immediately before lunch, at most one overbooked slot in the final three of the day | Team + advisor |
| 4. Consultation time (#9) | Truncated-normal mean 10.7 min (underlying SD 4.64 min; simulation bounds 5–15 min); 12-min slots x 20 (project scenario) | Team + advisor |
| 5. Single-doctor rule (#61) | Not applied; main README scope: one department, no physician named or assigned | Team |
| 5b. Unit | The department: `Department` = General Practice (in every row of the cleaned data); no physician | Team |
| 6. Reminder | Live A/B test + hypothetical scenario | Team |
| 7. Delivered rule | Threshold rule only | Team |
| 8. Model delivery | Under `ml/models/` (selected model); reached `main` with PR #65 | IEN + CEN |
| 9. Keeping the model current | CEN2 connects to the model through the API | CEN2 |
| 10. Deadline | 2026-12-26 | Team |
| 11. Simulation assumptions and the 15 min limit | Reviewed by the advisor on 2026-12-06; face validity of the scenario (section 6); decisions on 14 Dec 2026: mean waiting time below 15 min, individual waiting time at or below 60 min, one consultation at most 15 min, no daily overbook limit, and the active noon consultation and the patients waiting at noon are seen before lunch; clinician returns at 13:00; approved by the advisor on 16 Dec 2026: the slot rules for extra bookings, a normal consultation time truncated to 5-15 min with mean 10.7 min, and the slot shift shown and reported by the simulation; since 23 Dec 2026 no setting awaits the advisor's approval | Team + advisor |
| 12. End-to-end test and final demo | Not an IEN task; separate work together with CEN | CEN |
<!-- DECISIONS:END -->

Notes and derived values:

- **Issue #93, point 2 (7 December 2026):** preserve the pre-PR #87 result values in `docs/reproduction.md` as an explicitly historical snapshot. Current expected results remain in the generated summary and waiting-time distribution; reproducing the current project state should leave both byte-for-byte unchanged.
- **Issue #93, point 3 (7 December 2026):** keep each interactive preset's defining behavior while fitting the full clinic day. Template 1 keeps 12-minute slots and no overbooking (40 slots, 50 requests); Template 2 keeps its half-slot offset on the 32 x 15-minute day; Template 3 keeps its midpoint buffer and late overbooking (buffer 16, overbook slots 17–31, leaving slot 32 free). Analytical four-hour templates remain unchanged. *Since 14 December 2026 (`da12d92`)* the default day has the 12-minute slots and the 50 requests of Template 1, so Template 1 is the preset without a rule. Templates 2 and 3 run on the same day (Template 3: buffer 20, overbook slots 21–39, leaving slot 40 free), and the earlier 32 x 15-minute day is a preset of its own.
- **Issue #93, point 1 (14 December 2026):** the advisor's 6 December review is recorded as face-validity feedback. The advisor confirmed that mean wait should stay below 15 minutes and an individual may wait longer than 15, but no more than 60 minutes.
- **Issue #93, point 4 (14 December 2026):** a consultation in progress at noon finishes without interruption, and the patients already waiting at noon are seen before the break (option (c); the advisor's answer of 9 December 2026 in #101, "Hasta varsa kalır, hasta yoksa çıkar"; project manager's decision of 14 December 2026). The doctor then takes the break and returns at 13:00. Work after noon and before the break starts counts as busy work time.
- **Issue #93, point 5:** make the simulation install self-contained by listing `scikit-learn>=1.5` and `scipy>=1.11` in `simulation/requirements.txt`, matching the ML dependency bounds.
- The 15-minute waiting criterion applies to the mean. The maximum individual wait is 60 minutes; both limits are distinct from the 12-minute appointment slot and the 15-minute late-arrival grace period.
- **Original analytical scenario (17 October 2026):** 15-minute slots × 16, with 20 requests. This was a project scenario, not a Turkey-wide standard. On 14 December the current analytical scenario changed to 12-minute slots × 20, with 25 requests; the current consultation-time settings are recorded below. The web booking application's slot length is maintained by CEN.
- **Project manager's decisions (14 December 2026):** one consultation lasts at most 15 minutes, so the simulation draws are capped at 3–15 minutes (5–15 minutes since the decisions of 16 December); there is no daily overbook limit in the decided setting, the experiments or the interactive screen (#101, task 4); a slot is at most 15 minutes.
- **Project manager's earlier decision (15 December 2026):** no extra bookings in the last 3 slots of each four-hour block, before lunch and before closing (#101, task 5). The advisor had asked for closed last slots on 9 December 2026 without a number. The slot rules of 16 December replace this rule.
- **Decisions of 16 December 2026, approved by the advisor (PR #124):** the slot rules for extra bookings (section 4, point 3), a normal consultation time truncated to 5–15 minutes with a mean of 10.7 minutes (point 4), and the slot shift that the simulation shows and reports. The notes of that day are listed in [section 6](#decisions-of-16-december-2026-approved-by-the-advisor). The booking service, the four-hour experiments and the interactive screen apply the slot rules.
- **Project manager's decisions on the results (15 December 2026, #115 and #120):** the control chart of the no-show rate opens with the classic p chart, the method of the course, and the Laney p′ chart follows it. The pass count of the replication test depends on the three primary measures (patients seen, mean wait, idle time); the longest wait and the waits above 60 minutes are secondary rows. The template is a decision, not the outcome of a contest: the result pages mark the decided template and name no winner, and the other templates stand next to it with the same number of requests.
- **Interpretation of the results (project manager, 19 and 22 December 2026):** the program contains no language model, neither as an online service nor as a local file, because it has to stay portable. The simulation screen explains its results with ready sentences that it chooses by the numbers (`simulation/interpret.py`). This settles the point "LLM ile yorumlama" of the meeting notes.
- **No setting awaits the advisor's approval any more (project manager, 23 December 2026).** The last four are final as the project uses them:
  - **Calibration limits:** an expected calibration error (ECE) up to 2 points together with a calibration slope of 0.8–1.2 is suitable; with an ECE of 2–5 points or a slope outside that range recalibration is recommended, and with an ECE above 5 points it is urgent (`CALIBRATION_ECE_OK`, `CALIBRATION_ECE_URGENT` and `CALIBRATION_SLOPE_RANGE` in `simulation/app.py`).
  - **Simulation template:** 12-minute slots, with 20 slots and 25 requests in a four-hour session and 40 slots and 50 requests in a full day.
  - **Number of replications:** 5 pilot passes, then as many passes as keep the simulation noise within 10% of the 27-day data uncertainty; 14 passes at the screen's defaults (`replication_plan` in `simulation/app.py`).
  - **Placement of extra bookings:** the requests fill the base slots first; only the requests left over can become extra bookings, in turn in the first and the second half of the session, or in the morning and the afternoon of a full day, subject to the slot rules (`book` in `simulation/clinic_sim.py`).
- **Demo days (project manager, 23 December 2026):** the project is presented on 29 December 2026 on another computer, and no page may be empty there. The overbooking service therefore moves dataset appointments to the days around today and books them through the model and the rule ([description](../overbooking-service/README.md#demo-days)). The dataset stays unchanged, and the demo days are not a result of the project. For the same reason the risk files of the simulation pages are in the repository, packed, under `simulation/data/`.
- The current interactive default is a full 08:00–17:00 day with 40 slots × 12 minutes and 50 requests, without a daily overbook limit. Templates 2 and 3 run on the same day. The four-hour analytical settings remain separate (20 slots, 25 requests).
- The **reminder** choice was proposed by the IEN side and is in use: the overbooking service runs the A/B test ([README](../overbooking-service/README.md#reminder-ab-test)), and the hypothetical scenario is in section 5 of [`experiment-results.md`](experiment-results.md).
- **Model: the random forest is final** (17 October 2026) and was handed over to CEN. The decision tree is kept for comparison only (section 2).
- **Source search (17 October 2026):** news reports and Grand National Assembly documents support the 5–10 min consultation time indirectly; **no source was found for the 15 min slot** (the MHRS interval in state hospitals is reported to be 5 min), and none for the waiting limit. The advisor reviewed the scenario on 6 December; the feedback is face validity, not a local statistical fit or universal standard.
- **The assumptions were provisionally approved on 17 October 2026.** On 6 December, the advisor said the scenario reflects the target clinic and found the consultation-time distribution and selected values suitable. These remain scenario assumptions: the feedback does not establish a local statistical fit or a Turkey-wide standard.
- **Scope update (maintainer, 17 October 2026, main `README.md`):** the system has one department, and no physician is named or assigned; capacity and results belong to the department. This agrees with decision 5, and the simulation follows it.
- **Department level (17 October 2026):** every row of the cleaned data (`appointments_clean.xlsx`) has the column `Department` = `General Practice` (written by `ml/data/clean_data.py`; it is not a column of the dataset and not a model feature). The simulation and the IEN documents describe the department instead of physicians: a **clinic room (session)** takes the place of a "doctor"; the appointments of a day are dealt to the department's clinic rooms, and the number of rooms is an assumption.
- **The end-to-end test and the final demo are not IEN tasks;** they are separate work together with CEN (row 12).

## 2. Model files and branches

**Model:** the random forest, `ml/models/model.joblib` and `feature_schema.json` on `main` (PR #65). The service installs it (`python -m overbooking_service.install_model`). The decision tree stays under `ml/models/candidates/decision_tree/` for comparison and can be deleted.

**Branches:** new work starts on a new branch from `main`. The commits of the old `IEN` branch are in `main` (PR #62); the branch is no longer on GitHub.

No other model branch is needed: if the model changes, `model` is changed in `docs/decisions.json` and `python ml/apply_decisions.py` runs.

## 3. When a decision changes

1. Change the value in `docs/decisions.json` (or tell the IEN side).
2. Update the note of the decision in section 4 of `docs/decision-list.md`.
3. Run:

```bash
python ml/apply_decisions.py
```

The slot rules for extra bookings (`overbooking_constraints`) are an exception: the file only records them. A change also has to be made in `SlotContext` (`overbooking-service/overbooking_service/rules.py`) and in `slot_rejection_reason` (`simulation/clinic_sim.py`).

The command predicts the 27 days with the chosen model, passes the model through the service's acceptance checks and writes it under `ml/models/`, runs the experiments again with the new settings, refreshes `docs/experiment-results.md`, `docs/results-summary.md` and `docs/waiting-time-distribution.md`, compares the simulation's rule with the booking service, and updates the decision table above. Compare the figures quoted in reports with `docs/results-summary.md`.

## 4. Decision record (question, decision, reason)

**1. Which model? (#7)** *Decision: the random forest (final, 17 October 2026).* Random forest test AUC 0.729; decision tree (4 levels) 0.720; logistic regression 0.658 (`docs/model-comparison.md`). The logistic regression was dropped. Both remaining models passed the service's acceptance checks. The random forest was handed over to CEN; the decision tree stays under `ml/models/candidates/decision_tree/` for comparison only.

**2. How long may patients wait?** *Advisor decision (9 December 2026, #101): mean wait must be below 15 minutes; an individual patient may wait longer than 15, but no longer than 60 minutes.* The mean target is checked in `docs/results-summary.md`; per-patient waits and violations of the 60-minute ceiling are checked in `docs/waiting-time-distribution.md` and the interactive simulation. This is separate from the appointment slot and late-arrival grace period.

**3. Threshold, daily limit and slot constraints? (#8)** *Decision: threshold 30%, at most 2 patients per slot, no daily overbook limit (advisor, 9 December 2026; project manager, 14 December 2026). Overbooked slots cannot be adjacent. Only the slot immediately before lunch is closed to extra bookings. At most one of the final three slots of the day may be overbooked (approved by the advisor, 16 December 2026).* The same decisions ask that one of three consecutive slots has no extra booking when their risks add up to more than 75%. Since overbooked slots cannot be adjacent, at least one of any three consecutive slots has none, whatever the sum is; the code therefore has no separate 75% check. The 30% threshold applies to the booked patient's risk. The booking API, the analytical sessions, the experiments and the interactive screen apply these rules. They replace the last 3 closed slots of each block (project manager, 15 December 2026).

**4. Consultation time and demand? (#9)** *Decision: normal consultation time truncated to 5–15 minutes, with a mean of 10.7 minutes (approved by the advisor, 16 December 2026).* The underlying normal SD is 4.64 minutes, informed by the Turkish family-practice survey. The location is calibrated so the truncated mean is 10.7 minutes; the drawn times then have an SD of 2.6 minutes. The service KPI uses a fixed 10.7 minutes. Lateness deviation 4 min and demand (25 requests for 20 analytical slots; 50 requests for the full-day default) are scenario assumptions, not measured local values. The decision replaces the log-normal time of 14 December 2026 (mean 10 min, CV 0.43, capped at 3–15 min).

**5. The "one department, one doctor" rule (#61)?** *Decision: not applied.* The simulation keeps dealing a day's appointments to the clinic-room sessions of the department; the results are per session. The report states that "the number of clinic rooms is an assumption". The maintainer's scope of 17 October (one department, no physician named) agrees with this, and the acceptance criterion of #61 was updated to it the same day.

**6. Effect of the reminder?** *Decision (IEN proposal): live A/B test + hypothetical scenario.* The scenario (0–30% effect) is labelled clearly as an "assumption" in the report; the dataset's SMS field is not used to measure the effect.

**7. Which rule is delivered?** *Decision: the threshold rule only.* The cost-based rule and the airline rule stay in the report as comparisons.

**8. Delivering the model to the service?** *Decision:* the model is under `ml/models/` on `main` (PR #65). The models were trained with scikit-learn 1.9.1, the version the service uses (written in `feature_schema.json`); under the same conditions the test AUC was the same as with 1.2.2 (0.729 and 0.720). To retrain: `python ml/apply_decisions.py --model-only`; the service installs it with `python -m overbooking_service.install_model`.

**9. Keeping the model current in production?** *Decision:* CEN2 solves it by connecting to the model through the API; no extra work on the IEN side.

**10. Deadline and owners?** *Decision: delivery on 26 December 2026 (project manager, 22 December 2026; the earlier dates were 16 and 22 December). The date is firm. The team moves the work forward, not a single person.*

## 5. Handed over to CEN

1. **Model:** the random forest is installed on `main` (PR #65 and `0d5df95`: `ml/models/` and `overbooking-service/models/`, scikit-learn 1.9.1, `random_forest-v1`); the service's `dummy-v0` was removed.
2. **Service settings:** the booking API uses a 30% threshold and slot capacity. It excludes the slot immediately before lunch, prevents adjacent overbooked slots, and permits at most one overbooked slot in the final three of the day. There is no daily overbook limit. Its fixed KPI service time is 10.7 minutes.
3. **The 2 tests that expected `dummy-v0`** (`tests/test_predict_api.py`) were updated by the maintainer in `0d5df95`.
4. **Rule code:** the service's `rules.decide` function and the simulation's rule make the same decision (no difference in 20,000 random slots); no code change is needed.
5. **Connecting to the model through the API (CEN2):** the feature names are in `ml/models/feature_schema.json`.

## 6. Simulation rules confirmed on 1 December and updated on 6 December 2026

- **Late arrival:** a slot's grace period ends 15 minutes after the scheduled time, inclusive. An 08:00 patient arriving by 08:15 keeps eligibility and waits behind a consultation already in progress. Arrival after 08:15 is rejected. The appointment times of later slots do not change; the delay that earlier patients cause there is reported as the slot shift (decisions of 16 December below).
- **Priority queue (updated 6 December 2026):** lower rank number means higher priority among patients who are waiting. An explicitly flagged life-threatening emergency interrupts an active consultation; the interrupted patient resumes the remaining service immediately after the emergency, ahead of ordinary waiting patients. A further life-threatening emergency may interrupt it again. Rank 1 alone does not preempt. Kaggle has no emergency or priority-group field. The interactive demo reads one clearly synthetic event from `simulation/data/synthetic_emergency_events.csv` (6 June 2016, 08:16); full-date aggregate runs exclude this one-off event, so prediction and aggregate results stay unchanged.

### Advisor review on 6 December 2026 (settings at that time)

1. The scenario reflects the target clinic.
2. Use 12:00–13:00 as the lunch break.
3. Scale the interactive scenario to a full day: 32 slots, 40 requests, and an 8-booking overbook limit.
4. The consultation-time distribution and its selected values are suitable for this scenario.
5. The interpretation of the analytical results is appropriate: more patients seen and less idle time come with a small increase in mean wait and overtime.
6. A life-threatening emergency interrupts the active consultation.
7. Keep the four-hour analytical results (16 slots/20 requests) separate from the full-day interactive scenario (32/40).

The 8-booking limit of point 3 no longer applies: since 14 December 2026 the decided setting has no daily overbook limit (section 1).

#### Decisions of 14 December 2026 (advisor's answers of 9 December in #101)

- **Waiting:** the target is a mean wait below 15 minutes. An individual may wait more than 15 minutes, but the maximum is 60 minutes. The maximum is reported separately; it is not treated as a reason to interrupt a consultation. On the full day a few patients wait longer than 60 minutes; the project manager decided on 17 December 2026 to report and explain these cases and to add no rule for them (#115). Their number and their two causes, the queue and the lunch break, are in [`waiting-time-distribution.md`](waiting-time-distribution.md#3-individual-limit-on-full-days).
- **Lunch:** do not interrupt a consultation at 12:00. The doctor completes it and sees the patients already waiting at noon, then starts lunch and returns at 13:00 (the advisor's answer of 9 December 2026 in #101; project manager's decision of 14 December 2026). If no patient is in consultation or waiting at noon, lunch starts at 12:00. Patients who become ready after noon begin after 13:00. Any consultation time after noon and before lunch starts counts as busy work time, not as lunch or idle time.
- **Extra bookings:** the advisor's answers of 9 December are "Günlük overbook sınırı olmayacak." (no daily limit on extra bookings, asked in #97) and "en son slotlara overbook koyma" (no extra bookings in the last slots). The project manager first closed the last 3 slots of each four-hour block (15 December 2026); the slot rules approved by the advisor on 16 December 2026 (section 4, point 3) replaced this. The simulation fills the base slots first and then spreads the extra bookings across the day, subject to the slot rules (`0c08a0a`); this placement is final since 23 December 2026 ([section 1](#1-current-decisions)).

The 7 December full-day run reported a maximum wait above 60 minutes; that historical result does not meet the newly confirmed individual ceiling. The current outputs show the 60-minute check explicitly.

This is advisor face-validity feedback, not a statistical fit to measured local clinic data.

| Rank | Patient group (team-supplied wording) |
|---:|---|
| 1 | Emergency cases |
| 2 | Patients with disabilities |
| 3 | Pregnant patients |
| 4 | Patients aged 65 or older |
| 5 | Children younger than 7 |
| 6 | Martyrs' families, veterans, and their families |
| 7 | Military personnel, retirees, and dependants |
| 8 | Children with a protection measure under the Child Protection Law |
| 9 | Women and children protected under the domestic-violence law or served by a women's shelter |
| 10 | Judges and public prosecutors |
| 11 | Standard patients |

#### Decisions of 16 December 2026 (approved by the advisor)

| Note of that day | How the project applies it |
|---|---|
| "Arka arkaya overbook olmayacak" | Neighbouring slots cannot both be overbooked. |
| "Üç slot bazlı bakılacaksa üçünün toplamı %75 i geçiyorsa bir tanesinde overbook olmayacak" | At least one of any three consecutive slots has no extra booking. The rule above already ensures this (section 4, point 3). |
| "Öğlen arasından önceki son slotta overbook yok" | The slot right before lunch takes no extra booking. |
| "39 da overbook varsa 40 ta olmayacak 38 de varsa 39 ve 40 ta olmayacak" (slots 38, 39 and 40 of the day) | At most one of the last three slots of the day is overbooked, whichever is booked first. |
| "Slotta iki kişi varsa slot kayması gösterilecek" | The simulation screen writes under a shifted slot how many minutes the room is still busy with earlier patients ([slot shift](kpi-definitions.md#slot-shift)). |
| "Simülasyon bunu takip edip istatistiğini alabilmeli" | The simulation follows the shift through the day and reports the number of shifted slots, the mean and the longest shift. |

The normal consultation time truncated to 5–15 minutes with a mean of 10.7 minutes (section 4, point 4) is approved as well.

## 7. Parameter source review (1 December 2026)

The Turkish family-practice survey reports a mean consultation time of 10.7 minutes, SD 4.64, and range 3–30 minutes. SD/mean is approximately 0.43. Its survey setting and 14.9% response rate do not validate the simulation as a fit to a local clinic. A US primary-care cohort studied 15-minute appointments (https://pmc.ncbi.nlm.nih.gov/articles/PMC8900401/), the slot length until 14 December 2026, but that does not establish a Turkish schedule standard. The 4-minute punctuality SD and 25 requests per analytical session remain explicit project assumptions. Waiting criteria are a mean below 15 minutes and an individual ceiling of 60 minutes. See `docs/kpi-definitions.md` for sources and scope.

## 8. Slot length and consultation time (14 December 2026)

On 14 December 2026 the template changed from 15-minute slots with a 7.5-minute mean consultation to 12-minute slots with a 10-minute mean consultation (log-normal, CV 0.43, capped at 3–15 minutes), following the Turkish family-practice survey in section 7. In the original scenario the slot was twice the mean consultation; about 83% of the room's idle time came from the template and 17% from no-shows. A four-hour session has 20 slots and 25 booking requests (25% excess demand); a full clinic day has 40 slots and 50 requests. The 30% threshold, maximum two patients per slot and 15-minute late-arrival grace remain. Since the decisions of 16 December 2026 the consultation time is truncated normal with a mean of 10.7 minutes, the survey's mean; the service's fixed KPI consultation time followed both changes (7.5, then 10, now 10.7 minutes). The web backend's default slot length (`SLOT_MINUTES`) is 12 minutes. Current results are in `docs/results-summary.md`; earlier results are preserved in [commit 860a2f8](https://github.com/cnrasili/noshow-smart-scheduling/tree/860a2f8/docs).
