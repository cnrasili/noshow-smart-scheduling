from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from itertools import pairwise
from typing import Protocol
from zoneinfo import ZoneInfo

from sqlalchemy import select, union_all
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from noshow_db.models.core import Appointment, Patient, Slot
from noshow_db.models.dataset import DatasetAppointment
from overbooking_service.features import PastAppointment, PatientRecord


class DataSourceUnavailable(Exception):
    """Raised when patient or slot data cannot be read."""


class PatientDataSource(Protocol):
    """Read access to patient records and appointment history."""

    def get_patient(self, patient_id: int) -> PatientRecord | None: ...

    def get_history(self, patient_id: int) -> list[PastAppointment]: ...


@dataclass(frozen=True)
class SlotBooking:
    patient_id: int
    booking_date: date


@dataclass(frozen=True)
class SlotState:
    slot_id: int
    slot_date: date
    max_patients: int
    bookings: tuple[SlotBooking, ...]
    # Later slots of the same block; a block ends at a break or at the end of the day
    slots_after: int


class SlotDataSource(Protocol):
    """Read access to slots and their bookings."""

    def get_slot(self, slot_id: int) -> SlotState | None: ...


class DbPatientSource:
    """Patient records and history from the booking application and dataset tables."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def get_patient(self, patient_id: int) -> PatientRecord | None:
        try:
            patient = self.session.get(Patient, patient_id)
        except SQLAlchemyError as exc:
            raise DataSourceUnavailable("Patient data cannot be read") from exc
        if patient is None:
            return None
        return PatientRecord(
            patient_id=patient.id,
            age=patient.age,
            gender=patient.gender,
            scholarship=patient.scholarship,
            hipertension=patient.hipertension,
            diabetes=patient.diabetes,
            alcoholism=patient.alcoholism,
            handcap=patient.handcap,
        )

    def get_history(self, patient_id: int) -> list[PastAppointment]:
        # Dataset appointments and application bookings with a recorded outcome
        query = union_all(
            select(DatasetAppointment.appointment_date, DatasetAppointment.attended).where(
                DatasetAppointment.patient_id == patient_id
            ),
            select(Appointment.appointment_date, Appointment.attended).where(
                Appointment.patient_id == patient_id, Appointment.attended.is_not(None)
            ),
        )
        try:
            rows = self.session.execute(query).all()
        except SQLAlchemyError as exc:
            raise DataSourceUnavailable("Appointment history cannot be read") from exc
        history = [PastAppointment(day, bool(attended)) for day, attended in rows]
        return sorted(history, key=lambda past: past.appointment_date)


class DbSlotSource:
    """Slots and bookings from the booking application tables."""

    def __init__(self, session: Session, timezone: ZoneInfo) -> None:
        self.session = session
        self.timezone = timezone

    def _local_date(self, moment: datetime) -> date:
        # SQLite returns naive datetimes; stored values are UTC
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
        return moment.astimezone(self.timezone).date()

    def _slots_after(self, slot: Slot, slot_date: date) -> int:
        """Slots between this one and the next gap of at least one slot or the end of the day."""
        day_end = datetime.combine(slot_date + timedelta(days=1), time(), self.timezone)
        rows = self.session.execute(
            select(Slot.start_at, Slot.end_at)
            .where(
                Slot.doctor_id == slot.doctor_id,
                Slot.start_at >= slot.start_at,
                Slot.start_at < day_end.astimezone(UTC),
            )
            .order_by(Slot.start_at)
        ).all()
        for count, (current, following) in enumerate(pairwise(rows)):
            if following.start_at - current.end_at >= current.end_at - current.start_at:
                return count
        return len(rows) - 1

    def get_slot(self, slot_id: int) -> SlotState | None:
        try:
            slot = self.session.get(Slot, slot_id)
            if slot is None:
                return None
            bookings = self.session.execute(
                select(Appointment.patient_id, Appointment.booking_date)
                .where(Appointment.slot_id == slot_id)
                .order_by(Appointment.id)
            ).all()
            slot_date = self._local_date(slot.start_at)
            slots_after = self._slots_after(slot, slot_date)
        except SQLAlchemyError as exc:
            raise DataSourceUnavailable("Slot data cannot be read") from exc
        return SlotState(
            slot_id=slot.id,
            slot_date=slot_date,
            max_patients=slot.max_patients,
            bookings=tuple(SlotBooking(row.patient_id, row.booking_date) for row in bookings),
            slots_after=slots_after,
        )
