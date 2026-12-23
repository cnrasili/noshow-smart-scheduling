from collections import Counter, defaultdict
from datetime import UTC, date, datetime, time, timedelta
from typing import NamedTuple
from unittest.mock import MagicMock

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from noshow_db.models.core import Appointment, Doctor, Patient, Slot, UserAccount
from noshow_db.models.dataset import DatasetAppointment
from noshow_db.models.service import AbAssignment, BookingDecision, Message
from overbooking_service import scheduler
from overbooking_service.ab import Group, assign_group
from overbooking_service.config import DemoSettings, settings
from overbooking_service.demo import LEFT_WAITING, MAX_LEAD_DAYS, DemoDays, _groups_in_turn

TZ = settings.clinic_timezone
TODAY = date(2026, 12, 29)
YESTERDAY, TOMORROW = TODAY - timedelta(days=1), TODAY + timedelta(days=1)
NOW = datetime(2026, 12, 29, 10, 0, tzinfo=TZ)

# The last dataset week; the earlier Tuesday must not be replayed
DATASET_DAYS = [date(2016, 6, day) for day in (2, 3, 6, 7, 8)]
LAST_TUESDAY, EARLIER_TUESDAY = date(2016, 6, 7), date(2016, 5, 31)
FIRST_VISIT = date(2016, 5, 2)
PATIENTS_PER_DAY = 40
REQUESTS = 12


class FakePredictor:
    """High risk for patients who missed an appointment before the booking."""

    version = "fake-v0"

    def predict(self, features: dict[str, float]) -> float:
        return 0.6 if features["prior_noshow_count"] else 0.1


def utc(value: datetime) -> datetime:
    # SQLite drops the time zone; stored times are UTC
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), TZ)


def add_dataset(session: Session) -> None:
    """Forty patients per day with lead times of 0-7 days; every third one missed a first visit."""
    number = 0
    for n, day in enumerate([EARLIER_TUESDAY, *DATASET_DAYS]):
        for k in range(PATIENTS_PER_DAY):
            patient_id = n * 100 + k + 1
            session.add(
                Patient(
                    id=patient_id,
                    full_name=f"Patient {patient_id}",
                    email=f"patient{patient_id}@demo.local",
                    age=40,
                    gender="F",
                )
            )
            visits = [(FIRST_VISIT, 0, k % 3 != 0), (day, k % 8, k % 4 != 0)]
            if k == 0:
                # Booked too early to be replayed
                visits[1] = (day, MAX_LEAD_DAYS + 1, True)
            for visit, lead, attended in visits:
                number += 1
                booked = datetime.combine(visit - timedelta(days=lead), time(12, k), UTC)
                session.add(
                    DatasetAppointment(
                        appointment_number=number,
                        patient_id=patient_id,
                        booked_at=booked,
                        appointment_date=visit,
                        attended=attended,
                        sms_received=False,
                    )
                )


def open_day(session: Session, day: date, minutes: int = 12) -> None:
    start = at(day, 8).astimezone(UTC)
    length = timedelta(minutes=minutes)
    session.add_all(
        Slot(doctor_id=1, start_at=start + k * length, end_at=start + (k + 1) * length)
        for k in range(240 // minutes)
    )


@pytest.fixture
def session(session_factory: sessionmaker[Session]):
    with session_factory() as session:
        session.add(Doctor(id=1, full_name="General Practice"))
        add_dataset(session)
        for day in (YESTERDAY, TODAY, TOMORROW):
            open_day(session, day)
        session.commit()
        yield session


@pytest.fixture
def demo() -> DemoDays:
    demo_settings = DemoSettings(enabled=True, requests_per_day=REQUESTS)
    return DemoDays(FakePredictor(), settings.model_copy(update={"demo": demo_settings}))


def appointments(session: Session, day: date) -> list[Appointment]:
    session.expire_all()
    return list(
        session.scalars(
            select(Appointment)
            .join(Slot, Slot.id == Appointment.slot_id)
            .where(Appointment.appointment_date == day)
            .order_by(Slot.start_at, Appointment.id)
        )
    )


def test_requests_replay_the_last_dataset_day_of_the_weekday(session: Session, demo: DemoDays):
    requests = demo.requests(session, TODAY)

    records = {
        record.appointment_number: record
        for record in session.scalars(
            select(DatasetAppointment).where(DatasetAppointment.appointment_date == LAST_TUESDAY)
        )
    }
    assert len(requests) == len({r.patient_id for r in requests}) == REQUESTS
    assert requests == sorted(requests, key=lambda r: r.booked_at)
    for request in requests:
        record = records[request.number]
        lead = (LAST_TUESDAY - record.booked_at.date()).days
        assert request.patient_id == record.patient_id
        assert request.attended == record.attended
        assert request.recorded_on == record.booked_at.date()
        assert request.booked_at.date() == TODAY - timedelta(days=lead)
        assert lead <= MAX_LEAD_DAYS
        if lead == 0:
            assert request.booked_at < at(TODAY, 8)


def test_every_week_replays_other_patients(session: Session, demo: DemoDays):
    weeks = [
        {r.patient_id for r in demo.requests(session, TODAY + timedelta(days=7 * k))}
        for k in range(4)
    ]

    assert not weeks[0] & weeks[1]
    # Everybody gets a turn, except the patient booked too early to be replayed
    assert len(set.union(*weeks)) == PATIENTS_PER_DAY - 1


def test_requests_go_through_the_rule(session: Session, demo: DemoDays):
    demo.fill(session, NOW)

    decisions = session.scalars(select(BookingDecision).order_by(BookingDecision.id)).all()
    granted = {(d.patient_id, d.slot_id): d for d in decisions if d.allow}
    assert {(d.allow, d.overbook) for d in decisions} == {
        (True, False),
        (True, True),
        (False, False),
    }
    for day in (YESTERDAY, TODAY):
        requests = {r.patient_id: r for r in demo.requests(session, day)}
        booked = appointments(session, day)
        assert len(booked) > REQUESTS / 2
        assert max(Counter(a.slot_id for a in booked).values()) <= 2
        first_in_slot = set()
        for appointment in booked:
            request = requests[appointment.patient_id]
            decision = granted[appointment.patient_id, appointment.slot_id]
            assert appointment.booking_date == decision.booking_date == request.booked_at.date()
            assert utc(appointment.created_at) == utc(decision.created_at) == request.booked_at
            assert decision.overbook == (appointment.slot_id in first_in_slot)
            if decision.overbook:
                assert decision.booked_p_noshow >= decision.threshold
            first_in_slot.add(appointment.slot_id)


def test_running_again_adds_only_what_became_due(session: Session, demo: DemoDays):
    demo.fill(session, NOW - timedelta(days=3))
    early = {a.id for a in appointments(session, TODAY)}
    requests = demo.requests(session, TODAY)
    due = [r for r in requests if r.booked_at <= NOW - timedelta(days=3)]
    assert 0 < len(early) <= len(due) < len(requests)

    assert demo.fill(session, NOW) > 0
    after = appointments(session, TODAY)
    assert early < {a.id for a in after}
    assert len({a.patient_id for a in after}) == len(after)

    assert demo.fill(session, NOW) == 0
    assert {a.id for a in appointments(session, TODAY)} == {a.id for a in after}


def test_past_appointments_get_their_recorded_outcome(session: Session, demo: DemoDays):
    demo.fill(session, NOW)

    outcomes = {r.patient_id: r.attended for r in demo.requests(session, YESTERDAY)}
    marked = {a.patient_id: a.attended for a in appointments(session, YESTERDAY)}
    assert marked == {patient_id: outcomes[patient_id] for patient_id in marked}
    assert set(marked.values()) == {True, False}
    assert {a.attended for a in appointments(session, TOMORROW)} <= {None}


def test_the_last_patients_of_today_are_left_to_the_department(session: Session, demo: DemoDays):
    demo.fill(session, NOW)
    ends = dict(session.execute(select(Slot.id, Slot.end_at)).all())
    today = appointments(session, TODAY)
    for n, appointment in enumerate(today):
        over = utc(ends[appointment.slot_id]) <= NOW and n < len(today) - LEFT_WAITING
        assert (appointment.attended is not None) == over

    demo.fill(session, at(TODAY, 18))
    waiting = [a.attended is None for a in appointments(session, TODAY)]
    assert waiting == [False] * (len(waiting) - LEFT_WAITING) + [True] * LEFT_WAITING

    demo.fill(session, at(TOMORROW, 7))
    assert all(a.attended is not None for a in appointments(session, TODAY))


def test_due_messages_count_as_sent_and_later_ones_wait(session: Session, demo: DemoDays):
    demo.fill(session, NOW)

    messages = defaultdict(dict)
    for message in session.scalars(select(Message)):
        messages[message.appointment_id][message.kind] = message
    groups = dict(session.execute(select(AbAssignment.appointment_id, AbAssignment.group)).all())
    booked = [a for day in (YESTERDAY, TODAY, TOMORROW) for a in appointments(session, day)]
    assert set(messages) == {a.id for a in booked}
    assert set(groups.values()) == set(Group)
    for appointment in booked:
        kinds = messages[appointment.id]
        assert ("reminder" in kinds) == (groups.get(appointment.id) == Group.REMINDER)
        for message in kinds.values():
            if utc(message.send_at) <= NOW:
                assert (message.status, message.sent_at) == ("sent", message.send_at)
            else:
                assert (message.status, message.sent_at) == ("pending", None)


def test_web_bookings_are_neither_marked_nor_doubled(session: Session, demo: DemoDays):
    # A patient of today's requests books in the web application before the replayed request
    requests = [r for r in demo.requests(session, TODAY) if r.booked_at.date() < TODAY]
    first_slot = select(Slot.id).where(Slot.start_at == at(TODAY, 8).astimezone(UTC))
    booked_at = requests[-1].booked_at.astimezone(UTC) - timedelta(hours=1)
    web = Appointment(
        patient_id=requests[-1].patient_id,
        slot_id=session.scalar(first_slot),
        appointment_date=TODAY,
        booking_date=booked_at.date(),
        created_at=booked_at,
    )
    session.add(web)
    session.commit()

    demo.fill(session, NOW)

    own = [a for a in appointments(session, TODAY) if a.patient_id == web.patient_id]
    assert [(a.id, a.attended) for a in own] == [(web.id, None)]


def test_a_cancelled_booking_is_not_repeated(session: Session, demo: DemoDays):
    demo.fill(session, NOW)
    cancelled = appointments(session, TOMORROW)[0]
    patient_id = cancelled.patient_id
    session.delete(cancelled)
    session.commit()

    demo.fill(session, NOW + timedelta(minutes=1))

    assert patient_id not in {a.patient_id for a in appointments(session, TOMORROW)}


def test_the_replayed_outcome_does_not_count_for_its_own_risk(session: Session, demo: DemoDays):
    demo.fill(session, NOW)

    # Only the first visit was over when the dataset appointment was booked
    missed_before = {
        patient_id
        for patient_id in session.scalars(
            select(DatasetAppointment.patient_id).where(
                DatasetAppointment.appointment_date == FIRST_VISIT,
                DatasetAppointment.attended.is_(False),
            )
        )
    }
    risks = session.execute(
        select(BookingDecision.patient_id, BookingDecision.p_noshow)
        .join(Slot, Slot.id == BookingDecision.slot_id)
        .where(Slot.start_at < at(TODAY, 0).astimezone(UTC))
    ).all()
    assert risks
    for patient_id, risk in risks:
        assert risk == (0.6 if patient_id in missed_before else 0.1)


def test_demo_logins_always_have_a_coming_appointment(session: Session, demo: DemoDays):
    logins = [1, 2, 3, 4, 5]
    for patient_id in logins:
        session.add(
            UserAccount(
                email=f"login{patient_id}",
                password_hash="-",
                role="patient",
                patient_id=patient_id,
            )
        )
    days = [TODAY + timedelta(days=k) for k in range(2, MAX_LEAD_DAYS + 1)]
    for day in days:
        if day.weekday() < 5:
            open_day(session, day)
    session.commit()

    for now in (NOW, NOW + timedelta(days=5), NOW + timedelta(days=9)):
        demo.fill(session, now)
        coming = session.execute(
            select(Appointment.patient_id, Appointment.booking_date, Appointment.appointment_date)
            .join(Slot, Slot.id == Appointment.slot_id)
            .where(Appointment.patient_id.in_(logins), Slot.start_at > now.astimezone(UTC))
        ).all()
        assert {patient_id for patient_id, _, _ in coming} == set(logins)
        assert {(day - booked).days for _, booked, day in coming} == {21}


def test_slots_of_another_length_stay_empty(session_factory, demo: DemoDays):
    with session_factory() as session:
        session.add(Doctor(id=1, full_name="General Practice"))
        add_dataset(session)
        open_day(session, YESTERDAY, minutes=15)
        session.commit()

        assert demo.fill(session, NOW) == 0


def test_nothing_happens_before_the_setup(session_factory, demo: DemoDays):
    with session_factory() as session:
        assert demo.fill(session, NOW) == 0
        # The department is open but the dataset is missing
        session.add(Doctor(id=1, full_name="General Practice"))
        open_day(session, TODAY)
        session.commit()

        assert demo.fill(session, NOW) == 0


@pytest.mark.parametrize("enabled", [True, False])
def test_the_job_runs_at_startup_unless_turned_off(monkeypatch, enabled: bool):
    background = MagicMock()
    monkeypatch.setattr(scheduler, "BackgroundScheduler", background)
    monkeypatch.setattr(settings.demo, "enabled", enabled)

    scheduler.start_scheduler(FakePredictor())

    calls = background.return_value.add_job.call_args_list
    jobs = {call.args[0]: call.kwargs for call in calls}
    assert (scheduler.run_demo in jobs) == enabled
    if enabled:
        assert jobs[scheduler.run_demo]["seconds"] == settings.demo.interval_seconds == 60
        assert jobs[scheduler.run_demo]["next_run_time"] <= datetime.now(UTC)


class Record(NamedTuple):
    patient_id: int
    attended: bool
    booked_at: datetime
    appointment_date: date


def test_reminder_groups_take_turns_among_equal_outcomes():
    # Before the change of order all patients of one group come first
    salt = settings.ab_test.salt
    patients = sorted(range(1, 201), key=lambda patient_id: assign_group(patient_id, salt))
    booked_at = datetime(2016, 6, 1, 9, 0, tzinfo=UTC)
    records = [Record(p, k % 4 != 0, booked_at, LAST_TUESDAY) for k, p in enumerate(patients)]

    ordered = _groups_in_turn(records, salt)

    assert set(ordered) == set(records)
    assert [r.attended for r in ordered] == [r.attended for r in records]
    for attended in (True, False):
        groups = [assign_group(r.patient_id, salt) for r in ordered if r.attended is attended]
        assert len(set(groups[:40:2])) == len(set(groups[1:40:2])) == 1
        assert groups[0] != groups[1]
