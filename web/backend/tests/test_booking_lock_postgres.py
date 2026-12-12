# Checks that concurrent bookings of one department day keep one appointment per patient
# and day; needs a disposable PostgreSQL database
import os
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from noshow_db.models.core import UserAccount
from web_backend.appointments import BookingRequest, book
from web_backend.clinic import CLINIC_TZ, today
from web_backend.overbooking import BookingDecision

TEST_DATABASE_URL = os.getenv("NOSHOW_TEST_DATABASE_URL")
DB_DIR = Path(__file__).resolve().parents[3] / "db"

pytestmark = pytest.mark.skipif(not TEST_DATABASE_URL, reason="NOSHOW_TEST_DATABASE_URL is not set")


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    db_engine = create_engine(TEST_DATABASE_URL)
    with db_engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=DB_DIR,
        env={**os.environ, "DATABASE_URL": TEST_DATABASE_URL},
        check=True,
        capture_output=True,
    )
    yield db_engine
    db_engine.dispose()


class SlowOverbookingService:
    """Allows every booking, but answers slowly.

    Two bookings decided at the same time would both have passed the day check before either
    is committed.
    """

    def booking_decision(self, patient_id: int, slot_id: int, booking_date: date):
        time.sleep(0.5)
        return BookingDecision(allow=True, overbook=False, p_noshow=0.1, reason="test")

    def appointment_booked(self, *_) -> bool:
        return True


def _setup_day(engine: Engine, day: date) -> list[int]:
    """One patient and two empty slots of the department day; returns the slot ids."""
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE appointments, slots, user_accounts, doctors, patients "
                "RESTART IDENTITY CASCADE"
            )
        )
        conn.execute(
            text(
                "INSERT INTO patients (patient_number, full_name, email, age, gender) "
                "VALUES ('1', 'Hasta 1', 'p1@test', 30, 'F')"
            )
        )
        conn.execute(text("INSERT INTO doctors (full_name) VALUES ('General Practice')"))
        slot_ids = []
        for hour in (9, 10):
            start = datetime.combine(day, datetime.min.time(), CLINIC_TZ) + timedelta(hours=hour)
            slot_ids.append(
                conn.execute(
                    text(
                        "INSERT INTO slots (doctor_id, start_at, end_at) "
                        "VALUES (1, :start, :end) RETURNING id"
                    ),
                    {"start": start.astimezone(UTC), "end": start + timedelta(minutes=15)},
                ).scalar_one()
            )
    return slot_ids


def test_concurrent_bookings_of_one_patient_keep_one_appointment_per_day(engine: Engine) -> None:
    day = today() + timedelta(days=5)
    slot_ids = _setup_day(engine, day)
    service = SlowOverbookingService()
    results: list[tuple[int, str | None]] = []

    def book_slot(slot_id: int) -> None:
        account = UserAccount(role="patient", patient_id=1)
        with Session(engine) as db:
            try:
                book(BookingRequest(slot_id=slot_id), account, db, service, BackgroundTasks())
                results.append((201, None))
            except HTTPException as error:
                results.append((error.status_code, error.detail))

    threads = [threading.Thread(target=book_slot, args=(slot_id,)) for slot_id in slot_ids]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    assert sorted(results) == [
        (201, None),
        (409, "You already have an appointment on this day"),
    ]
    with engine.connect() as conn:
        appointments = conn.execute(
            text("SELECT count(*) FROM appointments WHERE patient_id = 1")
        ).scalar_one()
    assert appointments == 1
