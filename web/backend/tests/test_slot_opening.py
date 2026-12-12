import asyncio
from datetime import date, time, timedelta
from threading import Event, current_thread

import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

from noshow_db.models.core import DoctorSchedule, Slot
from web_backend import main, slot_opening, slots
from web_backend.clinic import CLINIC_TZ, as_utc
from web_backend.slots import SLOT_DAYS

MONDAY = date(2026, 12, 14)


@pytest.fixture
def set_today(db, monkeypatch):
    """Run the job on the test database on a chosen day."""
    monkeypatch.setattr(slot_opening, "SessionLocal", sessionmaker(bind=db.get_bind()))

    def set_day(day: date) -> None:
        monkeypatch.setattr(slots, "today", lambda: day)

    return set_day


@pytest.fixture
def department(db, make_department):
    """The department working Monday to Friday, 08:00-12:00."""
    department = make_department()
    db.add_all(
        DoctorSchedule(
            doctor_id=department.id, weekday=weekday, start_time=time(8), end_time=time(12)
        )
        for weekday in range(5)
    )
    db.commit()
    return department


def _slots_by_day(db) -> dict[date, int]:
    by_day: dict[date, int] = {}
    for start in db.scalars(select(Slot.start_at).order_by(Slot.start_at)):
        day = as_utc(start).astimezone(CLINIC_TZ).date()
        by_day[day] = by_day.get(day, 0) + 1
    return by_day


def test_the_coming_weeks_are_opened_without_holidays(db, department, set_today) -> None:
    set_today(MONDAY)

    slot_opening.open_slots()

    by_day = _slots_by_day(db)
    # Four weeks of five working days without 1 January, a Friday
    assert len(by_day) == 19
    assert date(2027, 1, 1) not in by_day
    assert set(by_day.values()) == {16}
    assert (min(by_day), max(by_day)) == (MONDAY, date(2027, 1, 8))


def test_the_next_day_adds_only_the_new_day(db, department, set_today) -> None:
    set_today(MONDAY)
    slot_opening.open_slots()
    before = _slots_by_day(db)
    slot_opening.open_slots()
    assert _slots_by_day(db) == before

    set_today(MONDAY + timedelta(days=1))
    slot_opening.open_slots()

    new_day = MONDAY + timedelta(days=SLOT_DAYS)
    assert _slots_by_day(db) == before | {new_day: 16}


def test_slots_open_again_after_years_without_use(db, department, set_today) -> None:
    set_today(MONDAY)
    slot_opening.open_slots()

    set_today(date(2031, 12, 15))
    slot_opening.open_slots()

    # Only the weeks from the new date are added, not the years in between
    added = [day for day in _slots_by_day(db) if day > date(2027, 1, 8)]
    assert (min(added), max(added), len(added)) == (date(2031, 12, 15), date(2032, 1, 9), 19)


def test_nothing_is_opened_before_the_department_exists(db, set_today) -> None:
    set_today(MONDAY)

    slot_opening.open_slots()

    assert _slots_by_day(db) == {}


class StopAfterTwoRuns:
    """Records how long the job waits before each run."""

    def __init__(self) -> None:
        self.waits: list[int] = []

    def wait(self, seconds: int) -> bool:
        self.waits.append(seconds)
        return len(self.waits) > 2


def test_a_failed_opening_is_tried_again(monkeypatch) -> None:
    errors = [OperationalError("SELECT 1", {}, Exception("the database is starting"))]

    def open_slots() -> None:
        if errors:
            raise errors.pop()

    monkeypatch.setattr(slot_opening, "open_slots", open_slots)
    stop = StopAfterTwoRuns()

    slot_opening.keep_slots_open(stop)

    assert stop.waits == [0, slot_opening.RETRY_SECONDS, slot_opening.CHECK_SECONDS]


def test_the_job_runs_while_the_web_backend_runs(monkeypatch) -> None:
    threads = []
    started, stopped = Event(), Event()

    def job(stop: Event) -> None:
        threads.append(current_thread())
        started.set()
        if stop.wait(5):
            stopped.set()

    monkeypatch.setattr(main, "keep_slots_open", job)

    async def run_app() -> None:
        async with main.app.router.lifespan_context(main.app):
            assert started.wait(5)
            assert not stopped.is_set()

    asyncio.run(run_app())
    assert stopped.wait(5)
    # A database that does not answer must not hold up the exit
    assert threads[0].daemon
