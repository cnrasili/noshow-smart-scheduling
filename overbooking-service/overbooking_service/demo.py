"""Demo days: dataset appointments moved to the days around today, so that no page is empty.

The project has no live clinic. Each working day therefore replays appointments of a dataset day
with the same weekday: the patient, the lead time and the outcome are the recorded ones, while
the date and the time of day belong to the demo. Every request goes through the model, the
overbooking rule and the message rules of the service as if it came at its booking time. The
dataset stays unchanged, and bookings made in the web application are never marked or moved.
"""

import random
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from operator import itemgetter

from sqlalchemy import ColumnElement, Row, select
from sqlalchemy.orm import Session

from noshow_db.models.core import Appointment, Slot, UserAccount
from noshow_db.models.dataset import DatasetAppointment
from noshow_db.models.service import BookingDecision
from overbooking_service.ab import assign_group
from overbooking_service.booking import decision_record, evaluate
from overbooking_service.config import Settings
from overbooking_service.data_source import DbPatientSource, DbSlotSource
from overbooking_service.events import schedule_messages
from overbooking_service.features import PastAppointment
from overbooking_service.kpi import as_utc
from overbooking_service.messages import Status
from overbooking_service.predictor import Predictor
from overbooking_service.schemas import AppointmentBooked

# Slots are open for 28 days, so longer lead times cannot be replayed
MAX_LEAD_DAYS = 27
# Same-day requests come in the hour before the session
SAME_DAY_HOUR = 7
# The dataset has no appointment times: this share first asks for a time already booked
ASKS_BOOKED_TIME = 0.35
# The logins opened by the seed get an appointment every second week, booked three weeks ahead
DEMO_LOGINS = 5
LOGIN_LEAD_DAYS = 21
# Last patients of today, left for the department to mark
LEFT_WAITING = 4


@dataclass(frozen=True)
class DemoRequest:
    """A booking request of a demo day, taken from one dataset appointment."""

    number: int
    patient_id: int
    booked_at: datetime
    attended: bool
    # Booking day in the dataset; None for the demo logins
    recorded_on: date | None


class ReplayedPatients(DbPatientSource):
    """Patients with the history they had when their dataset appointment was booked."""

    def __init__(self, session: Session, recorded_on: dict[int, date | None]) -> None:
        super().__init__(session)
        self.recorded_on = recorded_on

    def get_history(self, patient_id: int) -> list[PastAppointment]:
        history = super().get_history(patient_id)
        booked_on = self.recorded_on.get(patient_id)
        if booked_on is None:
            return history
        # Without this the outcome of the replayed appointment would count for its own risk
        return [past for past in history if past.appointment_date < booked_on]


class DemoDays:
    """Books and marks the demo appointments that are due at a given moment."""

    def __init__(self, predictor: Predictor, settings: Settings) -> None:
        self.predictor = predictor
        self.settings = settings
        self.timezone = settings.clinic_timezone
        self._records: dict[int, list[Row]] = {}

    def fill(self, session: Session, now: datetime) -> int:
        """Bring the demo days up to date; return the number of new bookings.

        Running it again adds only what became due since then.
        """
        today = now.astimezone(self.timezone).date()
        offsets = range(-self.settings.demo.past_days, MAX_LEAD_DAYS + 1)
        added = 0
        # The days around today are the first ones that somebody opens
        for offset in sorted(offsets, key=abs):
            added += self._fill_day(session, today + timedelta(days=offset), today, now)
            session.commit()
        return added

    def requests(self, session: Session, day: date) -> list[DemoRequest]:
        """The booking requests of a demo day in the order of their booking."""
        week = (day.toordinal() - 1) // 7
        records = self._weekday_records(session, day.weekday())
        size = min(self.settings.demo.requests_per_day, len(records))
        # Every week takes the next records, so a patient returns only after many weeks
        requests = [
            self._moved(record, day, _lead_days(record), as_utc(record.booked_at).date())
            for record in (records[(week * size + n) % len(records)] for n in range(size))
        ]
        if week % 2 == 0:
            requests += self._login_requests(session, day, week // 2)
        return sorted(requests, key=lambda request: request.booked_at)

    def _weekday_records(self, session: Session, weekday: int) -> list[Row]:
        """The appointments of the last dataset day with this weekday, in a fixed random order."""
        if not self._records.get(weekday):
            days = session.scalars(select(DatasetAppointment.appointment_date).distinct())
            day = max((d for d in days if d.weekday() == weekday), default=None)
            first_of_patient: dict[int, Row] = {}
            for record in _dataset_records(session, DatasetAppointment.appointment_date == day):
                if _lead_days(record) <= MAX_LEAD_DAYS:
                    first_of_patient.setdefault(record.patient_id, record)
            records = list(first_of_patient.values())
            random.Random(weekday).shuffle(records)
            self._records[weekday] = _groups_in_turn(records, self.settings.ab_test.salt)
        return self._records[weekday]

    def _login_requests(self, session: Session, day: date, turn: int) -> list[DemoRequest]:
        """The appointment of the login whose weekday it is, with an outcome of its own history."""
        logins = session.scalars(
            select(UserAccount.patient_id)
            .where(UserAccount.patient_id.is_not(None))
            .order_by(UserAccount.id)
            .limit(DEMO_LOGINS)
        ).all()
        if day.weekday() >= len(logins):
            return []
        own = _dataset_records(session, DatasetAppointment.patient_id == logins[day.weekday()])
        return [self._moved(own[turn % len(own)], day, LOGIN_LEAD_DAYS, None)] if own else []

    def _moved(self, record: Row, day: date, lead: int, recorded_on: date | None) -> DemoRequest:
        clock = as_utc(record.booked_at).time()
        if lead == 0:
            clock = clock.replace(hour=SAME_DAY_HOUR)
        return DemoRequest(
            number=record.appointment_number,
            patient_id=record.patient_id,
            booked_at=datetime.combine(day - timedelta(days=lead), clock, self.timezone),
            attended=record.attended,
            recorded_on=recorded_on,
        )

    def _fill_day(self, session: Session, day: date, today: date, now: datetime) -> int:
        start = datetime.combine(day, time(), self.timezone).astimezone(UTC)
        # The lock makes a booking made in the web application at the same moment wait
        day_slots = session.scalars(
            select(Slot)
            .where(Slot.start_at >= start, Slot.start_at < start + timedelta(days=1))
            .order_by(Slot.start_at)
            .with_for_update()
        ).all()
        length = timedelta(minutes=self.settings.demo.slot_minutes)
        slots = [slot for slot in day_slots if slot.end_at - slot.start_at == length]
        if not slots:
            return 0

        requests = self.requests(session, day)
        slot_ids = [slot.id for slot in day_slots]
        bookings = session.execute(
            select(Appointment.patient_id, Appointment.slot_id).where(
                Appointment.slot_id.in_(slot_ids)
            )
        ).all()
        booked = Counter(slot_id for _, slot_id in bookings)
        # A patient with a decision has asked already, also when the booking was cancelled later
        asked = {patient_id for patient_id, _ in bookings} | set(
            session.scalars(
                select(BookingDecision.patient_id).where(BookingDecision.slot_id.in_(slot_ids))
            )
        )
        # The days to come get the same risks as a booking made in the web application
        recorded_on = {r.patient_id: r.recorded_on for r in requests if day < today}
        patients = ReplayedPatients(session, recorded_on)

        added = 0
        for request in requests:
            if request.booked_at <= now and request.patient_id not in asked:
                asked.add(request.patient_id)
                added += self._book(session, request, slots, booked, patients, now)
        self._mark(session, requests, slot_ids, day == today, now)
        return added

    def _book(
        self,
        session: Session,
        request: DemoRequest,
        slots: Sequence[Slot],
        booked: Counter,
        patients: ReplayedPatients,
        now: datetime,
    ) -> bool:
        """Ask for the patient's times until one is allowed; every decision is logged."""
        source = DbSlotSource(session, self.timezone)
        rule = self.settings.overbooking
        booking_date = request.booked_at.date()
        booked_at = request.booked_at.astimezone(UTC)
        for slot in _wanted_slots(request, slots, booked):
            state = source.get_slot(slot.id)
            evaluated = evaluate(
                patients, self.predictor, rule, request.patient_id, state, booking_date
            )
            decision = decision_record(
                request.patient_id, slot.id, booking_date, evaluated, rule, self.predictor
            )
            decision.created_at = booked_at
            session.add(decision)
            if not decision.allow:
                continue

            appointment = Appointment(
                patient_id=request.patient_id,
                slot_id=slot.id,
                appointment_date=state.slot_date,
                booking_date=booking_date,
                created_at=booked_at,
            )
            session.add(appointment)
            session.flush()
            booked[slot.id] += 1
            self._add_messages(session, appointment, slot, booked_at, now)
            return True
        return False

    def _add_messages(
        self,
        session: Session,
        appointment: Appointment,
        slot: Slot,
        booked_at: datetime,
        now: datetime,
    ) -> None:
        booking = AppointmentBooked(
            appointment_id=appointment.id,
            patient_id=appointment.patient_id,
            appointment_start=as_utc(slot.start_at).astimezone(self.timezone),
        )
        messages, _ = schedule_messages(
            session, booking, booked_at, self.settings.reminders, self.settings.ab_test
        )
        for message in messages:
            # Messages that are not due yet are left to the dispatcher
            if message.send_at <= now:
                message.status = Status.SENT
                message.sent_at = message.send_at
                message.attempts = 1

    def _mark(
        self,
        session: Session,
        requests: list[DemoRequest],
        slot_ids: list[int],
        is_today: bool,
        now: datetime,
    ) -> None:
        """Mark the demo patients whose slot is over with their recorded outcome."""
        # The booking time tells a demo booking from one made in the web application
        outcomes = {(r.patient_id, r.booked_at): r.attended for r in requests}
        rows = session.execute(
            select(Appointment, Slot.end_at)
            .join(Slot, Slot.id == Appointment.slot_id)
            .where(Appointment.slot_id.in_(slot_ids))
            .order_by(Slot.start_at, Appointment.id)
        ).all()
        for appointment, end_at in rows[:-LEFT_WAITING] if is_today else rows:
            if appointment.attended is None and as_utc(end_at) <= now:
                booking = (appointment.patient_id, as_utc(appointment.created_at))
                appointment.attended = outcomes.get(booking)


def _dataset_records(session: Session, condition: ColumnElement[bool]) -> Sequence[Row]:
    return session.execute(
        select(
            DatasetAppointment.appointment_number,
            DatasetAppointment.patient_id,
            DatasetAppointment.booked_at,
            DatasetAppointment.appointment_date,
            DatasetAppointment.attended,
        )
        .where(condition)
        .order_by(DatasetAppointment.appointment_date, DatasetAppointment.appointment_number)
    ).all()


def _lead_days(record: Row) -> int:
    return (record.appointment_date - as_utc(record.booked_at).date()).days


def _groups_in_turn(records: list[Row], salt: str) -> list[Row]:
    """The same mix of outcomes and lead times, with the two reminder groups taking turns.

    The recorded outcomes cannot depend on the demo's messages. Taking turns keeps a chance
    difference between the groups from looking like an effect of the reminders.
    """
    kinds = [(record.attended, min(_lead_days(record), 2)) for record in records]
    turns: dict[tuple, list] = defaultdict(list)
    seen: Counter = Counter()
    for kind, record in zip(kinds, records, strict=True):
        group = assign_group(record.patient_id, salt)
        seen[kind, group] += 1
        turns[kind].append((seen[kind, group], group, record))
    queues = {kind: iter(sorted(turn, key=itemgetter(0, 1))) for kind, turn in turns.items()}
    return [next(queues[kind])[2] for kind in kinds]


def _wanted_slots(request: DemoRequest, slots: Sequence[Slot], booked: Counter) -> Sequence[Slot]:
    """The times a patient asks for, one after the other; the second only after a refusal."""
    rng = random.Random(request.number)
    later = [slot for slot in slots if as_utc(slot.start_at) > request.booked_at]
    free = [slot for slot in later if not booked[slot.id]]
    taken = [slot for slot in later if 0 < booked[slot.id] < slot.max_patients]
    rng.shuffle(free)
    rng.shuffle(taken)
    if not free:
        return taken[:2]
    if rng.random() < ASKS_BOOKED_TIME:
        return taken[:1] + free[:1]
    return free[:1]
