# Team decision list (IEN)

This file is the **single record** of the project's decisions. The machine-readable side is `docs/decisions.json`. When a decision changes, both are updated together and `python ml/apply_decisions.py` runs; the model and the results are rebuilt (section 3). Current figures: `docs/results-summary.md`.

## 1. Current decisions

<!-- DECISIONS:BEGIN -->
| Decision | Choice | Who |
|---|---|---|
| 1. Model (#7) | Random forest (final); Decision tree for comparison under `ml/models/candidates/` | Team |
| 2. Longest mean wait | 15 min (outpatient clinic) | Team |
| 3. Rule setting (#8) | Threshold 30%, overbook limit 5 per 20-slot analytical session, at most 2 patients per slot | Team |
| 4. Consultation time (#9) | Mean parameter 10 min (typical 7.5–12.5; simulation draws capped at 3–30 min); 12-min slots x 20 (project scenario) | Team |
| 5. Single-doctor rule (#61) | Not applied; main README scope: one department, no physician named or assigned | Team |
| 5b. Unit | The department: `Department` = General Practice (in every row of the cleaned data); no physician | Team |
| 6. Reminder | Live A/B test + hypothetical scenario | Team |
| 7. Delivered rule | Threshold rule only | Team |
| 8. Model delivery | Under `ml/models/` (selected model); reached `main` with PR #65 | IEN + CEN |
| 9. Keeping the model current | CEN2 connects to the model through the API | CEN2 |
| 10. Deadline | 2026-12-16 | Team |
| 11. Simulation assumptions and the 15 min limit | Reviewed by the advisor on 2026-12-06; face validity of the scenario (section 6); whether the 15 min limit applies to the mean or to every patient is an open question for the advisor; the switch from 15-min slots and a 7.5-min consultation to 12-min slots and a 10-min consultation (14 Dec 2026) awaits the advisor's confirmation | Team + advisor |
| 12. End-to-end test and final demo | Not an IEN task; separate work together with CEN | CEN |
<!-- DECISIONS:END -->

Notes and derived values:

- **Issue #93, point 2 (7 December 2026):** preserve the pre-PR #87 result values in `docs/reproduction.md` as an explicitly historical snapshot. Current expected results remain in the generated summary and waiting-time distribution; reproducing the current project state should leave both byte-for-byte unchanged.
- **Issue #93, point 3 (7 December 2026):** keep each interactive preset's defining behavior while fitting the full clinic day. Template 1 keeps 12-minute slots and no overbooking (40 slots, 50 requests); Template 2 keeps its half-slot offset on the 32 x 15-minute day; Template 3 keeps its midpoint buffer and late overbooking (buffer 16, overbook slots 17–31, leaving slot 32 free). Analytical four-hour templates remain unchanged.
- **Issue #93, point 4:** treatment of consultations that run into lunch is pending advisor clarification; see the question below.
- **Issue #93, point 5:** make the simulation install self-contained by listing `scikit-learn>=1.5` and `scipy>=1.11` in `simulation/requirements.txt`, matching the ML dependency bounds.
- The **"15k" wait** was read as **15 minutes**. If that is wrong, row 2 and `wait_limit_min` have to change.
- **Slots of 15 min x 16 slots (4 hours):** team decision (17 October 2026): a project scenario; no Turkey-wide standard is claimed. The first draft derived 10 min, which was withdrawn. The log-normal consultation-time parameter mean is 7.5 minutes, the midpoint of the team's typical 5–10-minute band; generated simulation draws are capped at 3–15 minutes. The result for 10 min slots is in the sensitivity table ("10 min slots, 24 slots"). If the slot changes, `slot_min` and `n_slots` in `docs/decisions.json` change. The interactive simulation extends this four-hour load ratio to a full 08:00–17:00 day: 32 slots, 40 requests, and the advisor-reviewed 12:00–13:00 lunch. The web booking application's slot length is maintained by CEN.
- The interactive full-day app scales the analytical cap from 4 to 8 overbook slots for 32 slots and 40 requests. The machine-readable four-hour decision in `docs/decisions.json` remains 4 for the analytical experiments.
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

The command predicts the 27 days with the chosen model, passes the model through the service's acceptance checks and writes it under `ml/models/`, runs the experiments again with the new settings, refreshes `docs/experiment-results.md` and `docs/results-summary.md`, and updates the decision table above. Compare the figures quoted in reports with `docs/results-summary.md`.

## 4. Decision record (question, decision, reason)

**1. Which model? (#7)** *Decision: the random forest (final, 17 October 2026).* Random forest test AUC 0.729; decision tree (4 levels) 0.720; logistic regression 0.658 (`docs/model-comparison.md`). The logistic regression was dropped. Both remaining models passed the service's acceptance checks. The random forest was handed over to CEN; the decision tree stays under `ml/models/candidates/decision_tree/` for comparison only.

**2. How long may patients wait at most?** *Decision: 15 min.* Reason: outpatient clinic conditions in Turkey. Whether the mean wait of the decided setting stays within this limit is written in the "Waiting limit check" line of `docs/results-summary.md`. Even with the mean inside the limit, some patients wait longer; `docs/waiting-time-distribution.md` reports the waits of single patients.

**3. Threshold and daily limit? (#8)** *Decision: threshold 30%, daily limit 4, at most 2 patients per slot.* The overbooking service uses these values since PR #64 (`overbooking-service/config.yaml`).

**4. Consultation time and demand? (#9)** *Decision: 5–10 min per patient (state hospital outpatient practice), mean 7.5 min.* The service uses `kpi.service_minutes` 7.5 since PR #64. The variability of 0.5, the lateness deviation of 4 min and the demand (number of slots + 4 requests) are assumptions that were not measured. Sensitivity results are produced for 5 and 10 min.

**5. The "one department, one doctor" rule (#61)?** *Decision: not applied.* The simulation keeps dealing a day's appointments to the clinic-room sessions of the department; the results are per session. The report states that "the number of clinic rooms is an assumption". The maintainer's scope of 17 October (one department, no physician named) agrees with this, and the acceptance criterion of #61 was updated to it the same day.

**6. Effect of the reminder?** *Decision (IEN proposal): live A/B test + hypothetical scenario.* The scenario (0–30% effect) is labelled clearly as an "assumption" in the report; the dataset's SMS field is not used to measure the effect.

**7. Which rule is delivered?** *Decision: the threshold rule only.* The cost-based rule and the airline rule stay in the report as comparisons.

**8. Delivering the model to the service?** *Decision:* the model is under `ml/models/` on `main` (PR #65). The models were trained with scikit-learn 1.9.1, the version the service uses (written in `feature_schema.json`); under the same conditions the test AUC was the same as with 1.2.2 (0.729 and 0.720). To retrain: `python ml/apply_decisions.py --model-only`; the service installs it with `python -m overbooking_service.install_model`.

**9. Keeping the model current in production?** *Decision:* CEN2 solves it by connecting to the model through the API; no extra work on the IEN side.

**10. Deadline and owners?** *Decision: 16 December 2026; the team moves it forward, not a single person.*

## 6. Simulation rules confirmed on 1 December and updated on 6 December 2026

- **Late arrival:** a slot's grace period ends 15 minutes after the scheduled time, inclusive. An 08:00 patient arriving by 08:15 keeps eligibility and waits behind a consultation already in progress. Arrival after 08:15 is rejected. The schedule of later slots does not shift.
- **Priority queue (updated 6 December 2026):** lower rank number means higher priority among patients who are waiting. An explicitly flagged life-threatening emergency interrupts an active consultation; the interrupted patient resumes the remaining service immediately after the emergency, ahead of ordinary waiting patients. A further life-threatening emergency may interrupt it again. Rank 1 alone does not preempt. Kaggle has no emergency or priority-group field. The interactive demo reads one clearly synthetic event from `simulation/data/synthetic_emergency_events.csv` (6 June 2016, 08:16); full-date aggregate runs exclude this one-off event, so prediction and aggregate results stay unchanged.

### Advisor review on 6 December 2026

1. The scenario reflects the target clinic.
2. Use 12:00–13:00 as the lunch break.
3. Scale the interactive scenario to a full day: 32 slots, 40 requests, and an 8-booking overbook limit.
4. The consultation-time distribution and its selected values are suitable for this scenario.
5. The interpretation of the analytical results is appropriate: more patients seen and less idle time come with a small increase in mean wait and overtime.
6. A life-threatening emergency interrupts the active consultation.
7. Keep the four-hour analytical results (16 slots/20 requests) separate from the full-day interactive scenario (32/40).

#### Open question for the advisor: 15-minute waiting criterion

The current KPI defines 15 minutes as the accepted **mean** patient wait. This is separate from the 15-minute appointment slot and the 15-minute late-arrival grace period. An individual patient can wait longer; issue #93 reports a 76.7-minute maximum in the 27-day interactive run, including the lunch-break transition.

Ask: “Hocam, değerlendirme ölçütündeki 15 dakika tüm hastaların **ortalama bekleme süresi** için mi geçerli? Bu durumda tek bir hastanın 15 dakikadan uzun beklemesi kabul edilebilir mi? Yoksa her hastanın beklemesi için ayrıca 15 dakikalık bir üst sınır mı olmalı? Şu an KPI’ı ortalama bekleme olarak uyguluyoruz; bu yorum uygun mu?”

Pending the answer, keep the existing mean-wait KPI and do not describe 15 minutes as a per-patient cap.

#### Open question for the advisor: consultations crossing lunch

The simulation keeps the confirmed 12:00–13:00 lunch break. A consultation that began before 12:00 can continue during lunch; those minutes are currently counted as neither overtime nor idle time. Patients still waiting at 12:00 start after 13:00. Issue #93's 7 December review found 221 consultations crossing noon under the rule (714 minutes total) and 163 without it (415 minutes total); under the rule, 9 of 84,922 patients were still waiting at noon and began after 13:00, with a longest wait of 76.7 minutes.

Ask: “Hocam, 12.00’den önce başlamış bir muayenenin 12.00–13.00 öğle arasında devam etmesine izin vermemiz uygun mu? Şu an bu taşan süreyi ne fazla mesai ne de boş zaman sayıyoruz; 12.00’de bekleyen hastalar 13.00’ten sonra muayene oluyor. Mevcut yaklaşımı koruyup raporda açıklayalım mı, taşan süreyi fazla mesai mi sayalım, yoksa öğle arasından önce 12.00’de bekleyen hastaları da muayene edelim mi?”

Pending the answer, leave the simulation behavior unchanged.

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

## 5. Handed over to CEN

1. **Model:** the random forest is installed on `main` (PR #65 and `0d5df95`: `ml/models/` and `overbooking-service/models/`, scikit-learn 1.9.1, `random_forest-v1`); the service's `dummy-v0` was removed.
2. **Service settings:** on `main` since PR #64 (`config.yaml`: daily limit 4, `service_minutes` 7.5; the README and the related tests were updated).
3. **The 2 tests that expected `dummy-v0`** (`tests/test_predict_api.py`) were updated by the maintainer in `0d5df95`.
4. **Rule code:** the service's `rules.decide` function and the simulation's rule make the same decision (no difference in 20,000 random slots); no code change is needed.
5. **Connecting to the model through the API (CEN2):** the feature names are in `ml/models/feature_schema.json`.


## 7. Parameter source review (1 December 2026)

The Turkish family-practice survey reports a mean consultation time of 10.7 minutes, SD 4.64, and range 3–30 minutes. SD/mean is approximately 0.43, close to the project's rounded CV 0.5; its survey setting and 14.9% response rate do not validate the project's lower 7.5-minute mean or 3–15-minute simulation cap. A US primary-care cohort studied 15-minute appointment lengths, but that does not establish a Turkish schedule standard. The 4-minute punctuality SD, 20 requests per session, and 15-minute mean-wait criterion remain explicit project assumptions. See docs/kpi-definitions.md for sources and scope.

## 8. Slot length and consultation time (14 December 2026)

The template changed from 15-minute slots with a 7.5-minute mean consultation to 12-minute slots with a 10-minute mean consultation (CV 0.43, draws capped at 3–30 minutes), following the Turkish family-practice survey in section 7. With the 15-minute slot twice the mean consultation, about 83% of the room's idle time came from the template and 17% from no-shows, so under fixed-interval booking the room stood idle about 60% of the session; overbooking can only recover the no-show part. A four-hour session now has 20 slots, 25 booking requests (the same 25% excess demand) and a daily limit of 5; a full clinic day has 40 slots, 50 requests and up to 10 overbooked slots. Threshold 30%, at most 2 patients per slot and the 15-minute late-arrival grace are unchanged. The new results are in docs/results-summary.md. The change awaits the advisor's confirmation. The overbooking service's `kpi.service_minutes` (7.5) and the web backend's slot length (`SLOT_MINUTES`, default 15) are CEN settings and are not changed here.
