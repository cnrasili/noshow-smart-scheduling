# API Contract

**Status:** Agreed. Changes are agreed by the components involved before they are implemented.

Interfaces between the components:

- the web backend and the overbooking service (prediction, booking decision, booking events),
- the admin service and the overbooking service (A/B summary, KPIs),
- the admin service and the web backend (internal account API),
- the web frontend and the web backend (the department's agenda).

The web frontend calls only the web backend; it never calls the overbooking service or the internal account API. The web backend's other endpoints serve only the website and are listed in its API documentation (`/docs`). The web backend, the overbooking service and the admin service also answer `GET /health`.

## Shared Database

All services use one PostgreSQL database with a single Alembic history in [`db/`](../db/). Each table is written by its owner; the other services only read it. There are two exceptions. The dataset loading command in `db/` (`python -m noshow_db.load_dataset`) adds the dataset patients to the web backend's `patients` table and their appointments to `dataset_appointments`. The [demo days](../overbooking-service/README.md#demo-days) of the overbooking service add their bookings to `appointments` and record the attendance of these bookings.

| Tables | Written by | Read by |
|---|---|---|
| `patients`, `doctors`, `doctor_schedules`, `slots`, `appointments`, `user_accounts`, `auth_sessions`, `login_failures` | Web backend | Overbooking service (`patients`, `doctor_schedules`, `slots`, `appointments`; `user_accounts` for the demo days); admin service (`patients`, `doctor_schedules`, `slots`, `appointments`, `user_accounts`) |
| `predictions`, `booking_decisions`, `messages`, `ab_assignments` | Overbooking service | Admin service (`booking_decisions`, `messages`); web backend (`messages`) |
| `admin_users`, `admin_sessions`, `admin_audit_log` | Admin service | — |
| `dataset_appointments` | Dataset loading command | Overbooking service; web backend (the department's dataset days); simulation (the appointments of a saved plan) |
| `simulation_runs`, `simulation_appointment_assignments` | Simulation, only when a day's plan is saved ([simulation README](../simulation/README.md#save-a-simulation-plan)) | Simulation (reads the saved plan back) |

### Attendance

Attendance is not reported by an event. The department's staff mark an appointment as attended or missed in the web application, and the web backend stores it in `appointments.attended` (`NULL` until marked). The bookings of the demo days get the outcome recorded in the dataset. The overbooking service reads this column directly:

- patient history for the model features (`prior_appt_count`, `prior_noshow_count`), counting the appointments with a recorded outcome and the patient's past appointments in `dataset_appointments`, both only before the booking date,
- the no-show rates of `GET /ab/summary`,
- the patients seen in `GET /kpi`.

The web backend deletes a cancelled appointment and then reports it with `POST /events/appointment-cancelled`; deleted appointments no longer count anywhere.

### Messages

The overbooking service stores each confirmation and reminder in `messages`: the appointment, the patient, the kind, the SMS text, the sending time and the status (`pending`, `sent`, `failed`, `cancelled` or `expired`). Messages are demo SMS addressed by the dataset patient number (`patients.patient_number`). No phone number or e-mail address is stored or used for them, and no phone receives them; the admin service lists them in its SMS inbox.

The web backend reads `messages` directly to show patients their own SMS in "Randevularım" (#66); it does not write the table. A patient sees only the rows with their own `patient_id` and `status` = `sent`, newest first by `sent_at`, with `id`, `kind`, `sent_at` and `body`. Pending, failed, cancelled and expired messages never reached the patient and are not shown. The A/B group and other overbooking data are not shown on the website.

An appointment booked in the application has `SMS_received` = 1 when its reminder was sent (`kind` = `reminder`, `status` = `sent`) and 0 otherwise. The control group of the reminder A/B test gets no reminder, so its appointments have 0; the confirmation does not count, because every patient gets one.

## Service Availability

Booking never depends on the overbooking service being available:

- The web backend waits at most 3 seconds for `POST /booking-decision`. Without an answer (timeout, connection error, error status or unexpected body), an empty slot is still booked, but a booked slot is never overbooked.
- Booking events are sent after the response to the patient. A failed event does not undo the booking change; the service ignores repeated events.
- A lost booked event is recovered. At startup and every 5 minutes, the overbooking service schedules the confirmation, the reminder and the A/B group for each future appointment booked within the last 48 hours that has no message, by the same rules as `POST /events/appointment-booked` (`message_recovery` in `overbooking-service/config.yaml`). An event that arrives later returns these messages instead of creating new ones. A lost cancelled event is not recovered.

## `POST /predict`

Returns the no-show probability of a patient for an appointment.

Request:

```json
{
  "patient_id": 123,
  "appointment_date": "2026-11-10",
  "booking_date": "2026-11-02"
}
```

Response:

```json
{
  "p_noshow": 0.34,
  "model_version": "random_forest-v1"
}
```

Errors:

| Status | Reason |
|---|---|
| 404 | Patient not found |
| 422 | Invalid request, or `appointment_date` is before `booking_date` |
| 503 | Patient data cannot be read |

## `POST /booking-decision`

Called by the web backend before a patient is booked into a slot.

The web backend applies its own checks first and answers `409` without calling the service when the patient already holds the slot, already has an appointment with the department on that day, or the slot is full. A patient may hold one appointment per department day since PR #78 (#74). Bookings of the same department day wait for each other until commit, so the one-appointment-per-day rule also holds under concurrent bookings.

Request:

```json
{
  "patient_id": 123,
  "slot_id": 45,
  "booking_date": "2026-11-02"
}
```

Response:

```json
{
  "allow": true,
  "overbook": true,
  "p_noshow": 0.34,
  "reason": "Slot is booked; booked patient risk 0.41 >= 0.30"
}
```

`p_noshow` is the risk of the requesting patient for the slot date. `overbook` is `true` when the patient is added to an already booked slot.

Rule (`max_patients` is the slot's capacity in the `slots` table; `threshold` is in `overbooking-service/config.yaml`):

| Slot state | Decision |
|---|---|
| Empty | Allow, normal booking |
| Patient already booked in the slot | Reject |
| Patients in slot >= `max_patients` | Reject |
| Booked, and the slot right before lunch | Reject |
| Booked, and the previous or the next slot of the day is overbooked | Reject |
| Booked, one of the last three slots of the day, and one of these three is already overbooked | Reject |
| Any booked patient's `p_noshow` < `threshold` | Reject |
| Otherwise | Allow as overbook |

There is no daily overbook limit (the advisor's decision of 9 December 2026): the number of overbooks the department already has on the slot date does not change the decision.

The three slot rules limit where overbooks go; an empty slot is booked as usual. They look at all slots of the department on the slot date: an overbooked slot is one with more than one appointment, and the slot right before lunch is the one that ends at 12:00, or the last one before 12:00 when the next slot starts at 13:00 or later. The advisor approved the rules on 16 December 2026; they replace the 3 closed slots of 15 December (#101).

Errors:

| Status | Reason |
|---|---|
| 404 | Patient or slot not found |
| 422 | Invalid request, or `booking_date` is after the slot date |
| 503 | Patient or slot data cannot be read |

## `POST /events/appointment-booked`

Called by the web backend after an appointment is booked. Schedules a confirmation SMS, sent within a minute, and a reminder SMS before the appointment (see [Messages](#messages)).

Request:

```json
{
  "appointment_id": 501,
  "patient_id": 123,
  "appointment_start": "2026-11-10T09:36:00+03:00"
}
```

`appointment_start` must include a time zone offset. Message texts show the time as sent. Other fields are ignored.

Response:

```json
{
  "messages": [
    { "kind": "confirmation", "send_at": "2026-11-02T06:00:00Z", "status": "pending" },
    { "kind": "reminder", "send_at": "2026-11-09T06:36:00Z", "status": "pending" }
  ],
  "ab_group": "reminder"
}
```

- No reminder is scheduled when the appointment is closer than the reminder lead time.
- Appointments that can get a reminder take part in the reminder A/B test. `ab_group` is `reminder` or `control`; the control group gets no reminder. The group depends only on the patient. `ab_group` is `null` when the appointment is too close for a reminder or the test is disabled.
- Sending the same event again returns the existing messages and creates no duplicates.
- A message is not sent once the appointment has started.

Errors:

| Status | Reason |
|---|---|
| 422 | Invalid request, `appointment_start` without time zone, or appointment in the past |

## `POST /events/appointment-cancelled`

Called by the web backend after an appointment is cancelled. Cancels its messages that are not sent yet.

Request:

```json
{
  "appointment_id": 501
}
```

Response:

```json
{
  "cancelled": 1
}
```

Errors:

| Status | Reason |
|---|---|
| 422 | Invalid request |

## `GET /ab/summary`

Compares the no-show rate of the reminder and control groups. Read by the admin service's KPI screen. Only appointments with a recorded `attended` value count; deleted (cancelled) appointments are excluded.

Request: `GET /ab/summary?unit=appointment`

| `unit` | Observations |
|---|---|
| `appointment` (default) | Every appointment |
| `patient` | Each patient's earliest appointment, so that frequent patients do not weigh more |

The z-test assumes independent observations. Appointments of the same patient are not independent, so `unit=patient` gives the more reliable p-value.

Response:

```json
{
  "unit": "appointment",
  "groups": [
    { "group": "reminder", "appointments": 120, "no_shows": 18, "no_show_rate": 0.15 },
    { "group": "control", "appointments": 115, "no_shows": 29, "no_show_rate": 0.252 }
  ],
  "difference": 0.102,
  "z": 1.957,
  "p_value": 0.050
}
```

`difference` is the control rate minus the reminder rate. `z` and `p_value` come from a two-sided pooled two-proportion z-test. Values that cannot be computed yet are `null`.

## `GET /kpi`

Returns the department's schedule KPIs for a date. Read by the admin service's KPI screen. Definitions are in [KPI definitions](kpi-definitions.md). The date is a clinic calendar day.

Request: `GET /kpi?date=2026-11-10`

Response:

```json
{
  "utilization": 0.847,
  "idle_minutes": 36.7,
  "overtime_minutes": 0.0,
  "mean_wait_minutes": 3.1,
  "overbooked_slots": 4,
  "patients_seen": 19
}
```

The session runs from the department's first slot start to the last slot end on that date, or over the department's working hours of the weekday when the overbooking service's `kpi.session` setting is `schedule` (days without working hours fall back to the slots). Patients with `attended = true` are seen in slot order, each for a fixed consultation length, and are assumed to arrive on time; consultation start and end times are not recorded.

Errors:

| Status | Reason |
|---|---|
| 404 | No slots on the date |
| 422 | Invalid request |

## Internal account API (web backend)

Served by the web backend for the hospital's admin service. Patients cannot register themselves; the administration opens their accounts through this API and resets passwords, the department's included. The public web frontend never calls it, and it is not listed in the web backend's public API documentation.

Every request carries the service token in the `X-Internal-Token` header. The token is set in the web backend's `INTERNAL_API_TOKEN` environment variable; if the variable is not set, the API is disabled.

Errors of every endpoint:

| Status | Reason |
|---|---|
| 401 | `X-Internal-Token` missing or wrong |
| 503 | Internal API is disabled (`INTERNAL_API_TOKEN` not set) |

### `POST /internal/accounts/patients`

Opens a login account for a patient of the public dataset; it never creates a patient. The patient logs in with the patient number and the password. The account uses the e-mail address of the patient record. Agreed on 15 October 2026 with the dataset rules; implemented in the web backend with #59.

Request:

```json
{
  "patient_number": "29872499824296",
  "password": "initial-password"
}
```

- `patient_number`: the dataset's `PatientId` as stored in `patients.patient_number`.
- `password`: initial password, 8–128 characters. Only its hash is stored.

Response (`201`):

```json
{
  "account_id": 12,
  "patient_id": 9,
  "patient_number": "29872499824296",
  "full_name": "Hasta 29872499824296",
  "email": "29872499824296@hasta.sehirhastanesi.example"
}
```

Errors:

| Status | Reason |
|---|---|
| 404 | `Patient not found`: no patient has this patient number |
| 409 | `Patient already has an account`, or `Email already in use` (by another account) |
| 422 | Invalid request, for example a password shorter than 8 characters |

### `PUT /internal/accounts/{account_id}/password`

Resets the password of a patient's account or of the department's account. The account's open sessions end, so it has to log in again.

Request:

```json
{ "password": "new-password" }
```

Response: `204`, no body.

Errors:

| Status | Reason |
|---|---|
| 404 | Account not found |
| 422 | Invalid request, for example a password shorter than 8 characters |

## `GET /doctors/me/agenda` (web backend)

Served by the web backend for the department panel. Returns every clinic day of a date range with the department's slot count and booked appointments; the panel uses it for the week strip. Read-only; the daily list with attendance marking keeps using `GET /doctors/me/calendar`.

Needs the department's signed-in account (`Authorization: Bearer <token>`).

Query parameters:

| Parameter | Meaning |
|---|---|
| `date_from` | First clinic day, `YYYY-MM-DD` |
| `date_to` | Last clinic day, `YYYY-MM-DD`; on or after `date_from`, at most 31 days in the range |

Response (`200`), one entry per day of the range in order, days without slots included:

```json
[
  {
    "date": "2026-10-20",
    "slot_count": 20,
    "appointments": [
      {
        "id": 373,
        "slot_id": 1204,
        "start_at": "2026-10-20T06:00:00Z",
        "end_at": "2026-10-20T06:12:00Z",
        "patient_name": "Hasta 29872499824296"
      }
    ]
  },
  { "date": "2026-10-21", "slot_count": 0, "appointments": [] }
]
```

- Days are clinic days (`Europe/Istanbul`); times are UTC.
- `slot_count` is 0 on days without slots, for example days without working hours.
- Appointments are ordered by slot time and then by booking order. Nothing shows whether an appointment is an overbook; no overbooking information reaches the website (#66).
- No contact or account data is returned.

Errors:

| Status | Reason |
|---|---|
| 401 | Not signed in or session expired |
| 403 | Signed in as a patient |
| 422 | Invalid dates, `date_to` before `date_from`, or a range of more than 31 days |
