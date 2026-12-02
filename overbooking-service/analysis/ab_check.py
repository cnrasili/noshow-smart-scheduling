"""Check the reminder A/B mechanism end to end with test bookings of dataset patients.

Run from the repository root against a scratch database with the migrations applied and the
public dataset loaded (`DATABASE_URL`). The check adds a test department, slots and
appointments, and removes them and their messages at the end:

    python overbooking-service/analysis/ab_check.py

1. Group balance: the group every dataset patient gets (`assign_group` with the deployed salt).
2. Test bookings: dataset patients book slots at least three days ahead and the booking event
   goes through the service's API. Every booking must get a confirmation, and exactly the
   reminder group a reminder.
3. Summary: attendance is marked with a fixed pattern that ignores the group; `GET /ab/summary`
   must count the marks and compute the same z-test as this script.

The effect of reminders is not measured: that needs about 900 appointments per group.
Writes `docs/ab-check.md`.
"""

from __future__ import annotations

import argparse
import platform
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from noshow_db.models.core import Appointment, Doctor, Patient, Slot
from noshow_db.models.service import AbAssignment, Message
from noshow_db.session import SessionLocal
from overbooking_service.ab import Group, assign_group, two_proportion_test
from overbooking_service.config import settings
from overbooking_service.main import app

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "ab-check.md"
DEPARTMENT = "A/B check (test)"
SLOTS_PER_DAY, SLOT_MINUTES, FIRST_DAY_OFFSET = 16, 15, 3
# Every fifth appointment is marked missed, whatever its group
MISSED_EVERY = 5
MARK = {True: "yes", False: "NO"}


def group_balance(patient_ids: list[int]) -> str:
    counts = Counter(assign_group(pid, settings.ab_test.salt) for pid in patient_ids)
    lines = ["| Group | Dataset patients | Share |", "|---|---|---|"]
    for group in Group:
        lines.append(f"| {group} | {counts[group]:,} | {counts[group] / len(patient_ids):.1%} |")
    return "\n".join(lines)


@dataclass(frozen=True)
class Booking:
    id: int
    patient_id: int
    slot_id: int
    start: datetime


def add_bookings(patient_ids: list[int], tz: ZoneInfo) -> list[Booking]:
    """A test department with one appointment per patient, from three days ahead."""
    today = datetime.now(tz).date()
    bookings = []
    with SessionLocal() as session:
        department = Doctor(full_name=DEPARTMENT)
        session.add(department)
        session.flush()
        for k, patient_id in enumerate(patient_ids):
            day = today + timedelta(days=FIRST_DAY_OFFSET + k // SLOTS_PER_DAY)
            start = datetime.combine(day, time(8), tz) + timedelta(
                minutes=SLOT_MINUTES * (k % SLOTS_PER_DAY)
            )
            slot = Slot(
                doctor_id=department.id,
                start_at=start,
                end_at=start + timedelta(minutes=SLOT_MINUTES),
                max_patients=2,
            )
            session.add(slot)
            session.flush()
            appointment = Appointment(
                patient_id=patient_id, slot_id=slot.id, appointment_date=day, booking_date=today
            )
            session.add(appointment)
            session.flush()
            bookings.append(Booking(appointment.id, patient_id, slot.id, start))
        session.commit()
    return bookings


def send_events(client: TestClient, appointments: list[Booking]) -> list[dict]:
    results = []
    for appointment in appointments:
        response = client.post(
            "/events/appointment-booked",
            json={
                "appointment_id": appointment.id,
                "patient_id": appointment.patient_id,
                "appointment_start": appointment.start.isoformat(),
            },
        )
        response.raise_for_status()
        data = response.json()
        results.append(
            {
                "patient_id": appointment.patient_id,
                "group": data["ab_group"],
                "kinds": [m["kind"] for m in data["messages"]],
            }
        )
    return results


def mark_attendance(appointments: list[Booking]) -> dict[int, bool]:
    marks = {a.id: k % MISSED_EVERY != 0 for k, a in enumerate(appointments)}
    with SessionLocal() as session:
        for appointment_id, attended in marks.items():
            session.get(Appointment, appointment_id).attended = attended
        session.commit()
    return marks


def remove(appointments: list[Booking]) -> None:
    ids = [a.id for a in appointments]
    slot_ids = [a.slot_id for a in appointments]
    with SessionLocal() as session:
        session.execute(delete(Message).where(Message.appointment_id.in_(ids)))
        session.execute(delete(AbAssignment).where(AbAssignment.appointment_id.in_(ids)))
        session.execute(delete(Appointment).where(Appointment.id.in_(ids)))
        session.execute(delete(Slot).where(Slot.id.in_(slot_ids)))
        session.execute(delete(Doctor).where(Doctor.full_name == DEPARTMENT))
        session.commit()


def run(size: int, seed: int) -> str:
    tz = settings.clinic_timezone
    with SessionLocal() as session:
        patient_ids = list(session.scalars(select(Patient.id).order_by(Patient.id)))
    balance = group_balance(patient_ids)
    chosen = sorted(
        int(i) for i in np.random.default_rng(seed).choice(patient_ids, size, replace=False)
    )
    appointments = add_bookings(chosen, tz)
    try:
        client = TestClient(app)
        results = send_events(client, appointments)
        marks = mark_attendance(appointments)
        summary = client.get("/ab/summary").json()
    finally:
        remove(appointments)

    expected_group = {
        r["patient_id"]: assign_group(r["patient_id"], settings.ab_test.salt) for r in results
    }
    checks = [
        ("Every booking got a confirmation", all("confirmation" in r["kinds"] for r in results)),
        (
            "Exactly the reminder group got a reminder",
            all(("reminder" in r["kinds"]) == (r["group"] == Group.REMINDER) for r in results),
        ),
        (
            "The service gave every patient the group of `assign_group`",
            all(r["group"] == expected_group[r["patient_id"]] for r in results),
        ),
    ]
    bookings = [
        "| Group | Test bookings | With confirmation | With reminder |",
        "|---|---|---|---|",
    ]
    for group in Group:
        rows = [r for r in results if r["group"] == group]
        bookings.append(
            f"| {group} | {len(rows)} | {sum('confirmation' in r['kinds'] for r in rows)} | "
            f"{sum('reminder' in r['kinds'] for r in rows)} |"
        )

    group_of = {a.id: expected_group[a.patient_id] for a in appointments}
    expected = {
        group: (
            sum(group_of[i] == group for i in marks),
            sum(group_of[i] == group and not attended for i, attended in marks.items()),
        )
        for group in Group
    }
    service = {g["group"]: (g["appointments"], g["no_shows"]) for g in summary["groups"]}
    counted = [
        "| Group | Marked appointments | No-shows marked | Counted by the service |",
        "|---|---|---|---|",
    ]
    for group in Group:
        n, missed = expected[group]
        counted.append(f"| {group} | {n} | {missed} | {service[group][0]} / {service[group][1]} |")
    (n_r, k_r), (n_c, k_c) = expected[Group.REMINDER], expected[Group.CONTROL]
    z, p_value = two_proportion_test(k_c, n_c, k_r, n_r)
    checks += [
        ("`GET /ab/summary` counts the marks", service == expected),
        (
            "Its z-test equals the one computed here",
            np.isclose(summary["z"], z) and np.isclose(summary["p_value"], p_value),
        ),
    ]
    check_lines = ["| Check | Passed |", "|---|---|"]
    check_lines += [f"| {name} | {MARK[bool(ok)]} |" for name, ok in checks]

    return f"""# Reminder A/B Check

This file is generated by `overbooking-service/analysis/ab_check.py`; do not edit it by hand. \
Run on a scratch PostgreSQL database with the public dataset loaded; the test department, slots, \
appointments and messages were removed afterwards. Python {platform.python_version()}; salt \
`{settings.ab_test.salt}`; reminder {settings.reminders.hours_before} hours before the \
appointment.

## 1. Group Balance

The group each dataset patient gets from the hash of the patient ID:

{balance}

## 2. Test Bookings

{size} dataset patients drawn at random (seed {seed}) booked one slot each, three or more days \
ahead, and the booking event went through `POST /events/appointment-booked`.

{chr(10).join(bookings)}

## 3. Summary of the Marked Outcomes

Every {MISSED_EVERY}th appointment was marked missed and the rest attended, whatever the group. \
The service's counts are appointments / no-shows.

{chr(10).join(counted)}

`GET /ab/summary`: z = {summary["z"]:.3f}, p = {summary["p_value"]:.3f} (this script: \
z = {z:.3f}, p = {p_value:.3f}).

## Checks

{chr(10).join(check_lines)}

The marks are test data, so the difference between the groups says nothing about reminders. \
Measuring the effect needs about 900 appointments per group (progress report #2).
"""


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--size", type=int, default=200, help="test bookings")
    ap.add_argument("--seed", type=int, default=20261202)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    args.out.write_text(run(args.size, args.seed), encoding="utf-8")
    print(f"Wrote {args.out}")


if __name__ == "__main__":
    main()
