# Overbooking Service

Decision service behind the booking application. It serves the no-show model, decides slot-level overbooking, sends confirmation and reminder messages as demo SMS, and reports schedule KPIs.

## Tech Stack

- FastAPI + Pydantic
- SQLAlchemy 2 through the shared [`db`](../db/) package
- scikit-learn and joblib for model serving
- APScheduler for reminder jobs
- pytest

## Scope

- REST model-serving API called at booking time
- Rule engine for slot-level overbooking
- Scheduled confirmation and reminder jobs
- Logging for the reminder A/B comparison
- Schedule KPIs: utilization, idle time, overtime; shown on the KPI screen of the [admin service](../admin-service/)
- Demo days: dataset appointments on the days around today, so that no page is empty

## Endpoints

See the [API contract](../docs/api-contract.md).

## Development

From the repository root:

```bash
pip install -e db -e "overbooking-service[dev]"
cd overbooking-service
uvicorn overbooking_service.main:app --reload --port 8001
pytest
```

The service runs on http://localhost:8001 and its documentation is at http://localhost:8001/docs.

## Model

The service loads the model from `models/` at startup:

| File | Content |
|---|---|
| `model.joblib` | Trained classifier or Pipeline with `predict_proba` |
| `feature_schema.json` | Model version, feature names, no-show label, scikit-learn version |

Both files are written by [`ml/export_model.py`](../ml/export_model.py). At startup the service refuses a model when:

- the feature count or trained column names do not match the schema,
- the no-show label (`positive_class`) is not one of the model classes.

Models trained on named columns receive a DataFrame; others receive an array in schema order. Requests whose features do not match the schema are rejected.

`tests/test_model_acceptance.py` checks any model placed in `models/`. See [model features](../docs/features.md) for the delivery steps.

The installed model is the random forest `random_forest-v1` delivered by the prediction model side (#7).

### Installing a Delivered Model

The prediction model side delivers `model.joblib` and `feature_schema.json` in `ml/models/`. Install them with:

```bash
python -m overbooking_service.install_model --source ../ml/models
```

The command refuses the model, and keeps the installed one, when:

- a file is missing or the model cannot be loaded (feature count, trained column names or `positive_class` do not match the schema),
- the schema features differ from the features the service computes (`overbooking_service/features.py`),
- a no-show probability lies outside 0–1, or long lead times with past no-shows do not score higher than reliable short-notice patients.

A different scikit-learn minor version is reported as a warning. The same checks are the acceptance tests in `tests/test_model_acceptance.py`. Commit the installed files, then restart the service to load the model; with Docker Compose rebuild it, since the model is part of the image:

```bash
docker compose up --build -d overbooking-service
```

The previously installed model stays available in the Git history.

## Patient Data

Features are computed from the patient record in `patients` and the patient's appointment history: the past appointments of the public dataset in `dataset_appointments` and the bookings in `appointments` with a recorded `attended` value. Access goes through the `PatientDataSource` interface in `overbooking_service/data_source.py`; `/predict` returns `503` when the tables cannot be read.

## Overbooking Rule

`POST /booking-decision` decides whether a patient may be booked into a slot. The rule is the pure function `decide` in `overbooking_service/rules.py`; the decision table is in the [API contract](../docs/api-contract.md#post-booking-decision).

Slot state is read from the `slots` and `appointments` tables through the `SlotDataSource` interface in `overbooking_service/data_source.py`; `/booking-decision` returns `503` when the tables cannot be read.

- Slot capacity is the slot's `max_patients` column.
- The slot date is the date of `start_at` in `clinic_timezone` (`config.yaml`, default `Europe/Istanbul`), the same time zone as the database triggers.
- There is no daily overbook limit (the advisor's decision of 9 December 2026): a booked slot accepts an extra patient whenever the threshold, the slot capacity and the slot rules allow it.
- Three slot rules limit where extra patients go (approved by the advisor on 16 December 2026, PR #124): none in the slot right before lunch, none next to an overbooked slot, and at most one overbooked slot in the last three of the department's day. An empty slot is booked as usual. The slot right before lunch is the one that ends at 12:00, or the last one before 12:00 when the next slot starts at 13:00 or later. The rules are fixed in `SlotContext` (`overbooking_service/rules.py`).

The threshold is read from `config.yaml`. It is the decided value of [`docs/decisions.json`](../docs/decisions.json) ([decision list](../docs/decision-list.md)); `simulation/parity_check.py` compares the two files.

| Setting | Default | Meaning |
|---|---|---|
| `threshold` | 0.30 | Minimum `p_noshow` of the booked patient for an overbook |

Environment variables override the file, for example `OVERBOOKING__THRESHOLD=0.25`. With Docker Compose, rebuild the service after editing `config.yaml`.

Every decision is logged in the `booking_decisions` table.

## Confirmation and Reminder Messages

The web backend reports booked and cancelled appointments to `POST /events/appointment-booked` and `POST /events/appointment-cancelled` (see the [API contract](../docs/api-contract.md)). Each event stores its messages in the `messages` table:

| Message | Sent |
|---|---|
| Confirmation | Within a minute of booking |
| Reminder | `hours_before` hours before the appointment |

A background job (APScheduler) sends due messages every `dispatch_interval_seconds`. Because messages are stored in the database, scheduled reminders survive a restart.

Messages are demo SMS addressed by the patient's dataset patient number. No phone number, e-mail address or SMS provider is used, and no phone receives them: a sent SMS is written to the service log and shown in the SMS inbox of the admin service at http://localhost:8002/sms. The text names the appointment time, the department and the hospital, and asks the patient to cancel if they cannot come.

| Status | Meaning |
|---|---|
| `pending` | Waiting to be sent |
| `sent` | Sent as demo SMS |
| `cancelled` | Appointment cancelled before sending |
| `expired` | Appointment started before sending |
| `failed` | Sending failed `max_attempts` times, or the patient has no patient number |

Each appointment gets at most one message of each kind, and a sent message is never sent again. An appointment's `SMS_received` is 1 when its reminder was sent and 0 otherwise: the control group of the A/B test gets no reminder, and the confirmation does not count.

Settings in `config.yaml`:

| Setting | Default | Meaning |
|---|---|---|
| `enabled` | true | Run the background sender |
| `hours_before` | 24 | Reminder lead time in hours |
| `dispatch_interval_seconds` | 60 | How often due messages are sent |
| `max_attempts` | 3 | Send attempts before a message is marked `failed` |

The web backend does not retry a failed event. If a booked event is lost, for example while the service is stopped, a second job of the background sender schedules the messages and the A/B group by the same rules: at startup and then every `interval_seconds`, each future appointment booked within the last `lookback_hours` that has no message is handled as if its event had arrived. The patient and the appointment time are read from the booking database. A booked event and the job never create a second message or A/B group for the same appointment.

| Setting | Default | Meaning |
|---|---|---|
| `message_recovery.enabled` | true | Run the recovery job |
| `message_recovery.interval_seconds` | 300 | How often the job runs after its first run at startup |
| `message_recovery.lookback_hours` | 48 | Only appointments booked within this many hours are handled |

## Reminder A/B Test

Each appointment that can get a reminder is assigned to the `reminder` or `control` group, and the assignment is logged in the `ab_assignments` table. The control group gets the confirmation but no reminder. The group is a hash of the patient id and `salt`, so a patient stays in the same group for all appointments and the groups are about equal in size.

`GET /ab/summary` compares the no-show rates of the two groups using `appointments.attended` (see the [API contract](../docs/api-contract.md#get-absummary)). With `unit=patient` each patient counts once, through the earliest appointment with an outcome; this keeps the observations of the z-test independent.

| Setting | Default | Meaning |
|---|---|---|
| `ab_test.enabled` | true | Assign groups; when false, every appointment gets a reminder |
| `ab_test.salt` | `reminder-ab-v1` | Hash salt; changing it reassigns patients |

## KPIs

`GET /kpi` returns the department's utilization, idle time, overtime, mean waiting time and overbooked slots for a date (see the [API contract](../docs/api-contract.md#get-kpi) and [KPI definitions](../docs/kpi-definitions.md)). The KPI screen of the [admin service](../admin-service/) shows them for the selected date and the days before it, with a chart and a table.

The booking application does not record consultation times, so the KPIs replay the day from the schedule:

- The session runs from the department's first slot start to the last slot end (`kpi.session: slots`), or over the department's working hours of the weekday (`kpi.session: schedule`). With `schedule`, time within the working hours without slots counts as idle and work after the working hours as overtime; a day without working hours falls back to `slots`.
- Patients with `attended = true` are seen in slot order, each for `service_minutes`, and arrive on time.
- Appointments without a recorded attendance are not counted as seen.

The default consultation length is the simulation's mean service time.

| Setting | Default | Meaning |
|---|---|---|
| `kpi.service_minutes` | 10.7 | Consultation length in minutes |
| `kpi.session` | `slots` | Session definition: `slots`, the same as in the simulation, or `schedule` |

`tests/test_kpi_simulation.py` keeps the replay on the simulation's definitions: with patients on time and a fixed consultation time both give the same KPIs.

## Analyses

Three scripts in [`analysis/`](analysis/) check the service against the model and the simulation; each writes a document to `docs/`. Run them from the repository root after `ml/data/clean_data.py`, `ml/build_reports.py` and `ml/apply_decisions.py` have written their files to `ml/data/processed/`. Besides the service, they need the packages of the simulation and the ML scripts (`simpy`, `scipy`, `openpyxl`). The calibration check and the A/B check read `DATABASE_URL`: use a scratch database with the migrations applied and the dataset loaded.

| Script | What it checks | Result |
|---|---|---|
| `python overbooking-service/analysis/kpi_comparison.py` | The KPI screen against the simulation on the 2,000 sessions of the main experiment, with the screen's assumptions and with the simulation's own | [`docs/kpi-comparison.md`](../docs/kpi-comparison.md) |
| `python overbooking-service/analysis/calibration_check.py` | Calibration of the decided model's out-of-fold risks, and the service's features and risk against the model's for 2,000 dataset appointments | [`docs/calibration-check.md`](../docs/calibration-check.md) |
| `python overbooking-service/analysis/ab_check.py` | Group balance and the reminder A/B flow with 200 test bookings; the test data is removed afterwards | [`docs/ab-check.md`](../docs/ab-check.md) |

## Demo Days

The project has no live clinic, so the pages of a new installation would be empty. The service therefore fills the days around today itself (`overbooking_service/demo.py`): it moves appointments of the public dataset to these dates and books them through the model, the overbooking rule and the message rules of the service.

- Each working day takes its requests from the last dataset day with the same weekday. The patient, the days between booking and appointment, and the outcome are the recorded ones. The dataset has no appointment times, so the times are chosen for the demo. Appointments booked more than 27 days ahead are left out, because slots open 28 days ahead.
- A past day uses the history the patient had when the dataset appointment was booked. The recorded outcome is entered when the slot is over; the last four patients of today are left for the department to mark.
- Each of the five demo logins has an appointment every second week, booked three weeks ahead, with outcomes from the patient's own records.
- The job runs at startup and then every `interval_seconds`. It adds only what became due since its last run, so the coming days fill up day by day. It never changes a booking made in the web application.
- The bookings are stored in the application's own tables; `dataset_appointments` stays as it is. In the patient's history they count like any other booking.

The demo days show how the system works; they are not a result of the project. The delivered model was trained on all days of the dataset, so their risks say nothing about its accuracy, which is in the [model comparison](../docs/model-comparison.md). The recorded outcomes cannot depend on the demo's messages, so the reminder A/B test has no effect to find in them; the patients of the two groups take turns, so that a chance difference does not look like one.

| Setting | Default | Meaning |
|---|---|---|
| `demo.enabled` | true | Fill the demo days; switch it off to start with an empty booking application |
| `demo.interval_seconds` | 60 | How often the job runs after its first run at startup |
| `demo.past_days` | 30 | How many days before today are filled |
| `demo.slot_minutes` | 12 | Only slots of this length are filled |
| `demo.requests_per_day` | 25 | Booking requests per day |

The job belongs to the background sender, so it also stops with `reminders.enabled: false`.

## Demo Scenario

The demo days give every page something to show. These steps add bookings of your own:

1. Start the stack, load the demo data and create an administrator (see [Getting Started](../README.md#getting-started)).
2. Book a free time in the web application with a demo patient account. The decision and the patient's predicted no-show risk appear on the decisions page of the admin service at http://localhost:8002/decisions; the risk counts the patient's past appointments in the dataset. The confirmation SMS appears in the SMS inbox of the admin service at http://localhost:8002/sms within a minute.
3. Book the same time with another demo patient. The rule adds the patient as an overbook when the first patient's risk reaches the threshold and the slot rules allow it, and otherwise rejects the booking. With the demo hours the rules exclude 11:48, the time right before lunch, every time next to one with an extra patient, and a second extra patient in the last three times of the day; the decisions page shows the reason.
4. Log in with the department account and mark the last patients of today as attended or missed once their time has come. The KPI screen of the admin service and http://localhost:8001/ab/summary count them.
