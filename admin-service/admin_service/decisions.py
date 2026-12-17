"""Predicted risks and booking decisions of the overbooking service, read from its decision log."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import ColumnElement, and_, func, select
from sqlalchemy.orm import Session

from admin_service.dependencies import AppSettings, CurrentAdmin, DbSession, Now
from admin_service.templating import templates
from noshow_db.models.core import Appointment, Patient, Slot
from noshow_db.models.service import BookingDecision, Message

router = APIRouter()

PERIOD_DAYS = 30
RISK_BANDS = 10
UPCOMING_ROWS = 50


@dataclass
class Booking:
    patient: str
    outcome: str
    decision: BookingDecision | None
    # 1 when the appointment's reminder SMS was sent, 0 otherwise (API contract)
    sms_received: int = 0


@dataclass
class UpcomingRow:
    start: datetime
    end: datetime
    patient: str
    decision: BookingDecision | None


@dataclass
class SlotRow:
    start: datetime
    end: datetime
    bookings: list[Booking] = field(default_factory=list)
    refusals: list[tuple[str, BookingDecision]] = field(default_factory=list)


@dataclass
class RiskBand:
    label: str
    appointments: int = 0
    no_shows: int = 0
    predicted_total: float = 0.0

    @property
    def rate(self) -> float | None:
        return self.no_shows / self.appointments if self.appointments else None

    @property
    def predicted(self) -> float | None:
        return self.predicted_total / self.appointments if self.appointments else None


def as_utc(moment: datetime) -> datetime:
    # SQLite returns naive datetimes; they are stored in UTC
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment


def slots_between(first_day: date, last_day: date, tz: ZoneInfo) -> ColumnElement[bool]:
    """Slots that start on the clinic days from first_day to last_day."""
    start = datetime.combine(first_day, time(), tz).astimezone(UTC)
    end = datetime.combine(last_day + timedelta(days=1), time(), tz).astimezone(UTC)
    return and_(Slot.start_at >= start, Slot.start_at < end)


def decision_kind(decision: BookingDecision) -> str:
    """Granted as normal or extra; refusals by the reason the rule gives."""
    if decision.allow:
        return "extra" if decision.overbook else "normal"
    if decision.reason.startswith("Slot is full"):
        return "full"
    # Older records of the daily limit, removed after the advisor's decision of 9 December 2026
    if "daily overbook limit" in decision.reason:
        return "limit"
    # Older records of the last-slot rule, replaced by the decisions of 16 December 2026
    if "no extra booking in the last" in decision.reason:
        return "last_slots"
    if decision.reason.startswith("Slot is immediately before lunch"):
        return "before_lunch"
    if decision.reason.startswith("Adjacent slots"):
        return "adjacent"
    if decision.reason.startswith("Only one of the final three slots"):
        return "final_three"
    if decision.reason.startswith("Patient is already booked"):
        return "duplicate"
    return "low_risk"


def outcome(attended: bool | None, start: datetime, now: datetime) -> str:
    if attended is not None:
        return "came" if attended else "missed"
    return "unmarked" if start <= now else "upcoming"


def granted_decisions(
    session: Session, slot_ids: list[int]
) -> dict[tuple[int, int], BookingDecision]:
    """The latest grant per patient and slot; it belongs to the current appointment."""
    granted: dict[tuple[int, int], BookingDecision] = {}
    for decision in session.scalars(
        select(BookingDecision)
        .where(BookingDecision.slot_id.in_(slot_ids), BookingDecision.allow.is_(True))
        .order_by(BookingDecision.id)
    ):
        granted[(decision.patient_id, decision.slot_id)] = decision
    return granted


def sent_reminders(session: Session, appointment_ids: list[int]) -> set[int]:
    """Appointments whose reminder SMS was sent."""
    return set(
        session.scalars(
            select(Message.appointment_id).where(
                Message.appointment_id.in_(appointment_ids),
                Message.kind == "reminder",
                Message.status == "sent",
            )
        )
    )


def day_view(session: Session, day: date, tz: ZoneInfo, now: datetime) -> list[SlotRow]:
    """The department's slots on a day with their patients, decisions and refused requests."""
    slots = session.scalars(
        select(Slot).where(slots_between(day, day, tz)).order_by(Slot.start_at)
    ).all()
    rows = {
        slot.id: SlotRow(as_utc(slot.start_at).astimezone(tz), as_utc(slot.end_at).astimezone(tz))
        for slot in slots
    }

    granted = granted_decisions(session, list(rows))
    refusals = session.execute(
        select(BookingDecision, Patient.full_name)
        .outerjoin(Patient, Patient.id == BookingDecision.patient_id)
        .where(BookingDecision.slot_id.in_(rows), BookingDecision.allow.is_(False))
        .order_by(BookingDecision.id)
    ).all()
    for decision, name in refusals:
        rows[decision.slot_id].refusals.append((name or "–", decision))

    appointments = session.execute(
        select(Appointment, Patient.full_name)
        .join(Patient, Patient.id == Appointment.patient_id)
        .where(Appointment.slot_id.in_(rows))
        .order_by(Appointment.id)
    ).all()
    reminded = sent_reminders(session, [appointment.id for appointment, _ in appointments])
    for appointment, name in appointments:
        row = rows[appointment.slot_id]
        row.bookings.append(
            Booking(
                name,
                outcome(appointment.attended, row.start, now),
                granted.get((appointment.patient_id, appointment.slot_id)),
                int(appointment.id in reminded),
            )
        )
    return list(rows.values())


def upcoming(session: Session, tz: ZoneInfo, now: datetime) -> tuple[list[UpcomingRow], int]:
    """Appointments that have not started yet with their decisions, earliest first."""
    future = Slot.start_at > now
    total = session.scalar(select(func.count()).select_from(Appointment).join(Slot).where(future))
    rows = session.execute(
        select(Appointment, Slot, Patient.full_name)
        .join(Slot, Slot.id == Appointment.slot_id)
        .join(Patient, Patient.id == Appointment.patient_id)
        .where(future)
        .order_by(Slot.start_at, Appointment.id)
        .limit(UPCOMING_ROWS)
    ).all()
    granted = granted_decisions(session, [slot.id for _, slot, _ in rows])
    return [
        UpcomingRow(
            as_utc(slot.start_at).astimezone(tz),
            as_utc(slot.end_at).astimezone(tz),
            name,
            granted.get((appointment.patient_id, slot.id)),
        )
        for appointment, slot, name in rows
    ], total


def unmarked_counts(
    session: Session, first_day: date, last_day: date, tz: ZoneInfo, now: datetime
) -> Counter:
    """Started appointments without an attendance mark, per clinic day."""
    counts: Counter = Counter()
    for (start,) in session.execute(
        select(Slot.start_at)
        .join(Appointment, Appointment.slot_id == Slot.id)
        .where(
            slots_between(first_day, last_day, tz),
            Slot.start_at <= now,
            Appointment.attended.is_(None),
        )
    ):
        counts[as_utc(start).astimezone(tz).date()] += 1
    return counts


def period_decisions(
    session: Session, first_day: date, last_day: date, tz: ZoneInfo
) -> list[BookingDecision]:
    """Decisions about slots on the days of the period."""
    return list(
        session.scalars(
            select(BookingDecision)
            .join(Slot, Slot.id == BookingDecision.slot_id)
            .where(slots_between(first_day, last_day, tz))
            .order_by(BookingDecision.id)
        )
    )


def risk_bands(
    session: Session,
    decisions: list[BookingDecision],
    first_day: date,
    last_day: date,
    tz: ZoneInfo,
) -> list[RiskBand]:
    """Marked appointments per predicted risk band with their actual no-shows."""
    granted = {(d.patient_id, d.slot_id): d for d in decisions if d.allow}
    bands = [RiskBand(f"%{i * 10}–{(i + 1) * 10}") for i in range(RISK_BANDS)]
    marked = session.execute(
        select(Appointment.patient_id, Appointment.slot_id, Appointment.attended)
        .join(Slot, Slot.id == Appointment.slot_id)
        .where(slots_between(first_day, last_day, tz), Appointment.attended.is_not(None))
    ).all()
    for patient_id, slot_id, attended in marked:
        decision = granted.get((patient_id, slot_id))
        if decision is None:
            continue
        band = bands[min(int(decision.p_noshow * RISK_BANDS), RISK_BANDS - 1)]
        band.appointments += 1
        band.no_shows += not attended
        band.predicted_total += decision.p_noshow
    return bands


def extra_outcomes(session: Session, first_day: date, last_day: date, tz: ZoneInfo) -> Counter:
    """Slots with more than one patient by what happened to their patients."""
    marks: dict[int, list[bool | None]] = defaultdict(list)
    for slot_id, attended in session.execute(
        select(Appointment.slot_id, Appointment.attended)
        .join(Slot, Slot.id == Appointment.slot_id)
        .where(slots_between(first_day, last_day, tz))
    ):
        marks[slot_id].append(attended)

    result: Counter = Counter()
    for slot_marks in marks.values():
        if len(slot_marks) < 2:
            continue
        if any(mark is None for mark in slot_marks):
            result["pending"] += 1
        elif all(slot_marks):
            result["all_came"] += 1
        elif not any(slot_marks):
            result["none_came"] += 1
        else:
            result["filled"] += 1
    return result


@router.get("/decisions", response_class=HTMLResponse)
def decisions_page(
    request: Request,
    admin: CurrentAdmin,
    session: DbSession,
    now: Now,
    app_settings: AppSettings,
    day: Annotated[date | None, Query(alias="date")] = None,
) -> Response:
    tz = app_settings.clinic_timezone
    day = day or now.astimezone(tz).date()
    first_day = day - timedelta(days=PERIOD_DAYS - 1)

    decisions = period_decisions(session, first_day, day, tz)
    upcoming_rows, upcoming_total = upcoming(session, tz, now)
    kinds = Counter(decision_kind(d) for d in decisions)
    bands = risk_bands(session, decisions, first_day, day, tz)
    latest = decisions[-1] if decisions else None

    return templates.TemplateResponse(
        request,
        "decisions.html",
        {
            "admin": admin,
            "day": day,
            "first_day": first_day,
            "period_days": PERIOD_DAYS,
            "slots": day_view(session, day, tz, now),
            "decision_kind": decision_kind,
            "requests": len(decisions),
            "kinds": kinds,
            "refused": len(decisions) - kinds["normal"] - kinds["extra"],
            "latest": latest,
            "bands": bands,
            "marked": sum(band.appointments for band in bands),
            "chart": [
                {
                    "label": band.label,
                    "rate": None if band.rate is None else round(band.rate * 100, 1),
                    "predicted": None if band.predicted is None else round(band.predicted * 100, 1),
                    "count": band.appointments,
                }
                for band in bands
            ],
            "extras": extra_outcomes(session, first_day, day, tz),
            "upcoming": upcoming_rows,
            "upcoming_total": upcoming_total,
        },
    )
