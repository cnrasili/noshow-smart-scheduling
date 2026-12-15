# Team decision list (IEN)

This file is the **single record** of the project's decisions. The machine-readable side is `docs/decisions.json`. When a decision changes, both are updated together and `python ml/apply_decisions.py` runs; the model and the results are rebuilt (section 3). Current figures: `docs/results-summary.md`.

## 1. Current decisions

<!-- DECISIONS:BEGIN -->
| Decision | Choice | Who |
|---|---|---|
| 1. Model (#7) | Random forest (final); Decision tree for comparison under `ml/models/candidates/` | Team |
| 2. Waiting-time criteria | Mean wait < 15 min; individual wait ≤ 60 min | Team + advisor |
| 3. Rule setting (#8) | Threshold 30%, no daily overbook limit, at most 2 patients per slot, no extra booking in the last 3 slots of a block | Team |
| 4. Consultation time (#9) | Mean parameter 10 min (typical 7.5–12.5; simulation draws capped at 3–15 min); 12-min slots x 20 (project scenario) | Team + advisor |
| 5. Single-doctor rule (#61) | Not applied; main README scope: one department, no physician named or assigned | Team |
| 5b. Unit | The department: `Department` = General Practice (in every row of the cleaned data); no physician | Team |
| 6. Reminder | Live A/B test + hypothetical scenario | Team |
| 7. Delivered rule | Threshold rule only | Team |
| 8. Model delivery | Under `ml/models/` (selected model); reached `main` with PR #65 | IEN + CEN |
| 9. Keeping the model current | CEN2 connects to the model through the API | CEN2 |
| 10. Deadline | 2026-12-22 | Team |
| 11. Simulation assumptions and the 15 min limit | Reviewed by the advisor on 2026-12-06; face validity of the scenario (section 6); decisions on 14 Dec 2026: mean waiting time below 15 min, individual waiting time at or below 60 min, one consultation at most 15 min (simulation draws 3-15 min), no daily overbook limit, and the active noon consultation and the patients waiting at noon are seen before lunch; clinician returns at 13:00 | Team + advisor |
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
- **Project manager's decisions (14 December 2026):** one consultation lasts at most 15 minutes, so the simulation draws are capped at 3–15 minutes; there is no daily overbook limit in the decided setting, the experiments or the interactive screen (#101, task 4); a slot is at most 15 minutes.
- **Project manager's decision (15 December 2026):** no extra bookings in the last 3 slots of each four-hour block, before lunch and before closing; all other slots stay open to extra bookings (#101, task 5). The advisor asked for closed last slots on 9 December 2026 without a number. The booking service and the four-hour experiments apply the rule; the interactive screen follows with #101.
- The current interactive default is a full 08:00–17:00 day with 40 slots × 12 minutes and 50 requests, without a daily overbook limit. Templates 2 and 3 run on the same day. The four-hour analytical settings remain separate (20 slots, 25 requests).
- The **reminder** choice is a proposal of the IEN side and needs the team's approval.
- **Model: the random forest is final** (17 October 2026) and was handed over to CEN. The decision tree is kept for comparison only (section 2).
- **Source search (17 October 2026):** news reports and Grand National Assembly documents support the 5–10 min consultation time indirectly; **no source was found for the 15 min slot** (the MHRS interval in state hospitals is reported to be 5 min), and none for the waiting limit. The advisor reviewed the scenario on 6 December; the feedback is face validity, not a local statistical fit or universal standard.
- **The assumptions were provisionally approved on 17 October 2026.** On 6 December, the advisor said the scenario reflects the target clinic and found the consultation-time distribution and selected values suitable. These remain scenario assumptions: the feedback does not establish a local statistical fit or a Turkey-wide standard.
- **Scope update (maintainer, 17 October 2026, main `README.md`):** the system has one department, and no physician is named or assigned; capacity and results belong to the department. This agrees with decision 5, and the simulation follows it.
- **Department level (17 October 2026):** every row of the cleaned data (`appointments_clean.xlsx`) has the column `Department` = `General Practice` (written by `ml/data/clean_data.py`; it is not a column of the dataset and not a model feature). The simulation and the IEN documents describe the department instead of physicians: a **clinic room (session)** takes the place of a "doctor"; the appointments of a day are dealt to the department's clinic rooms, and the number of rooms is an assumption.
- **The end-to-end test and the final demo are not IEN tasks;** they are separate work together with CEN (row 12).

## 2. Model files and branches

**Model:** the random forest, `ml/models/model.joblib` and `feature_schema.json` on `main` (PR #65). The service installs it (`python -m overbooking_service.install_model`). The decision tree stays under `ml/models/candidates/decision_tree/` for comparison and can be deleted.

**Branches:** new work starts on a new branch from `main`. The commits of the old `IEN` branch are in `main` (PR #62); the branch itself is not merged again.

No other model branch is needed: if the model changes, `model` is changed in `docs/decisions.json` and `python ml/apply_decisions.py` runs.

## 3. When a decision changes

1. Change the value in `docs/decisions.json` (or tell the IEN side).
2. Update the note of the decision in section 4 of `docs/decision-list.md`.
3. Run:

```bash
python ml/apply_decisions.py
```

The command predicts the 27 days with the chosen model, passes the model through the service's acceptance checks and writes it under `ml/models/`, runs the experiments again with the new settings, refreshes `docs/experiment-results.md`, `docs/results-summary.md` and `docs/waiting-time-distribution.md`, compares the simulation's rule with the booking service, and updates the decision table above. Compare the figures quoted in reports with `docs/results-summary.md`.

## 4. Decision record (question, decision, reason)

**1. Which model? (#7)** *Decision: the random forest (final, 17 October 2026).* Random forest test AUC 0.729; decision tree (4 levels) 0.720; logistic regression 0.658 (`docs/model-comparison.md`). The logistic regression was dropped. Both remaining models passed the service's acceptance checks. The random forest was handed over to CEN; the decision tree stays under `ml/models/candidates/decision_tree/` for comparison only.

**2. How long may patients wait?** *Advisor decision (9 December 2026, #101): mean wait must be below 15 minutes; an individual patient may wait longer than 15, but no longer than 60 minutes.* The mean target is checked in `docs/results-summary.md`; per-patient waits and violations of the 60-minute ceiling are checked in `docs/waiting-time-distribution.md` and the interactive simulation. This is separate from the appointment slot and late-arrival grace period.

**3. Threshold, daily limit and last slots? (#8)** *Decision: threshold 30%, at most 2 patients per slot, no daily overbook limit (advisor, 9 December 2026; project manager, 14 December 2026), no extra bookings in the last 3 slots of each four-hour block (project manager, 15 December 2026).* The analytical sessions and the experiments apply these rules like the booking API (`overbooking-service/config.yaml`); the interactive screen does not have the last-slot rule yet (#101, task 5).

**4. Consultation time and demand? (#9)** *Decision: log-normal consultation time with a 10 min parameter mean, CV 0.43 and a 7.5–12.5 min typical range; one consultation lasts at most 15 minutes, so the draws are capped at 3–15 min (project manager, 14 December 2026).* The booking service uses a fixed time, `kpi.service_minutes`, which has been the same 10 min since 14 December 2026 (7.5 min before). Lateness deviation 4 min and demand (25 requests for 20 analytical slots; 50 requests for the full-day default) are scenario assumptions, not measured local values.

**5. The "one department, one doctor" rule (#61)?** *Decision: not applied.* The simulation keeps dealing a day's appointments to the clinic-room sessions of the department; the results are per session. The report states that "the number of clinic rooms is an assumption". The maintainer's scope of 17 October (one department, no physician named) agrees with this, and the acceptance criterion of #61 was updated to it the same day.

**6. Effect of the reminder?** *Decision (IEN proposal): live A/B test + hypothetical scenario.* The scenario (0–30% effect) is labelled clearly as an "assumption" in the report; the dataset's SMS field is not used to measure the effect.

**7. Which rule is delivered?** *Decision: the threshold rule only.* The cost-based rule and the airline rule stay in the report as comparisons.

**8. Delivering the model to the service?** *Decision:* the model is under `ml/models/` on `main` (PR #65). The models were trained with scikit-learn 1.9.1, the version the service uses (written in `feature_schema.json`); under the same conditions the test AUC was the same as with 1.2.2 (0.729 and 0.720). To retrain: `python ml/apply_decisions.py --model-only`; the service installs it with `python -m overbooking_service.install_model`.

**9. Keeping the model current in production?** *Decision:* CEN2 solves it by connecting to the model through the API; no extra work on the IEN side.

**10. Deadline and owners?** *Decision: delivery on 22 December 2026 (project manager, 15 December 2026; the earlier date was 16 December). The date is firm. The team moves the work forward, not a single person.*

## 5. Handed over to CEN

1. **Model:** the random forest is installed on `main` (PR #65 and `0d5df95`: `ml/models/` and `overbooking-service/models/`, scikit-learn 1.9.1, `random_forest-v1`); the service's `dummy-v0` was removed.
2. **Service settings:** the booking API's `config.yaml` uses a 30% threshold, the slot capacity and, since 15 December 2026, no extra bookings in the last 3 slots of each block (#102); there is no daily overbook limit. Its `kpi.service_minutes` has been 10 since 14 December 2026, the mean of the IEN simulation's consultation distribution.
3. **The 2 tests that expected `dummy-v0`** (`tests/test_predict_api.py`) were updated by the maintainer in `0d5df95`.
4. **Rule code:** the service's `rules.decide` function and the simulation's rule make the same decision (no difference in 20,000 random slots); no code change is needed.
5. **Connecting to the model through the API (CEN2):** the feature names are in `ml/models/feature_schema.json`.

## 6. Simulation rules confirmed on 1 December and updated on 6 December 2026

- **Late arrival:** a slot's grace period ends 15 minutes after the scheduled time, inclusive. An 08:00 patient arriving by 08:15 keeps eligibility and waits behind a consultation already in progress. Arrival after 08:15 is rejected. The schedule of later slots does not shift.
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

- **Waiting:** the target is a mean wait below 15 minutes. An individual may wait more than 15 minutes, but the maximum is 60 minutes. The maximum is reported separately; it is not treated as a reason to interrupt a consultation.
- **Lunch:** do not interrupt a consultation at 12:00. The doctor completes it and sees the patients already waiting at noon, then starts lunch and returns at 13:00 (the advisor's answer of 9 December 2026 in #101; project manager's decision of 14 December 2026). If no patient is in consultation or waiting at noon, lunch starts at 12:00. Patients who become ready after noon begin after 13:00. Any consultation time after noon and before lunch starts counts as busy work time, not as lunch or idle time.
- **Extra bookings:** the advisor's answers of 9 December are "Günlük overbook sınırı olmayacak." (no daily limit on extra bookings, asked in #97) and "en son slotlara overbook koyma" (no extra bookings in the last slots). The project manager set the number on 15 December 2026: the last 3 slots of each four-hour block (section 1). The answers do not mention how the simulation places the extra bookings (`0c08a0a`: the requests fill the base slots first); this placement is unchanged.

The 7 December full-day run reported a maximum wait above 60 minutes; that historical result does not meet the newly confirmed individual ceiling. Current outputs must show the 60-minute check explicitly.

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

## 7. Parameter source review (1 December 2026)

The Turkish family-practice survey reports a mean consultation time of 10.7 minutes, SD 4.64, and range 3–30 minutes. SD/mean is approximately 0.43. Its survey setting and 14.9% response rate do not validate the simulation as a fit to a local clinic. A US primary-care cohort studied 15-minute appointments (https://pmc.ncbi.nlm.nih.gov/articles/PMC8900401/), the slot length until 14 December 2026, but that does not establish a Turkish schedule standard. The 4-minute punctuality SD and 25 requests per analytical session remain explicit project assumptions. Waiting criteria are a mean below 15 minutes and an individual ceiling of 60 minutes. See `docs/kpi-definitions.md` for sources and scope.

## 8. Slot length and consultation time (14 December 2026)

The template changed from 15-minute slots with a 7.5-minute mean consultation to 12-minute slots with a 10-minute mean consultation (CV 0.43), following the Turkish family-practice survey in section 7. The draws are capped at 3–15 minutes: on 14 December the project manager decided that one consultation lasts at most 15 minutes and that there is no daily overbook limit. In the original 15-minute-slot scenario, the slot was twice the mean consultation; about 83% of the room's idle time came from the template and 17% from no-shows. A four-hour session now has 20 slots and 25 booking requests (25% excess demand); a full clinic day has 40 slots and 50 requests. Threshold 30%, at most 2 patients per slot and the 15-minute late-arrival grace are unchanged. The new results are in `docs/results-summary.md`. On 14 December 2026 the overbooking service's `kpi.service_minutes` also went from 7.5 to 10 and the web backend's default slot length (`SLOT_MINUTES`) from 15 to 12 minutes, so both follow this template.
