"""Persist and reload synthetic appointment plans for the interactive simulation."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any


@dataclass(frozen=True)
class PlanAssignment:
    policy_key: str
    session_index: int
    appointment_number: int
    slot_index: int | None
    position_in_slot: int | None
    scheduled_at: datetime | None


@dataclass(frozen=True)
class StoredSessionPlan:
    booked_slots: list[list[int]]
    appointment_minutes: dict[int, float]


def persist_and_load_plan(
    *,
    appointment_date: date,
    parameters: dict[str, Any],
    appointment_numbers_by_session: Mapping[int, Sequence[int]],
    assignments: Sequence[PlanAssignment],
    slot_counts: Mapping[str, int],
    session_factory: Callable[[], Any] | None = None,
) -> tuple[int, dict[tuple[str, int], StoredSessionPlan], dict[str, Any]]:
    """Save one isolated run, then rebuild its plans from the rows read back from DB."""
    if not appointment_numbers_by_session or not slot_counts:
        raise ValueError("a simulation plan needs appointments and policy slot counts")

    indexes_by_session = {
        session_index: {number: index for index, number in enumerate(numbers)}
        for session_index, numbers in appointment_numbers_by_session.items()
    }
    all_numbers = [
        number for numbers in appointment_numbers_by_session.values() for number in numbers
    ]
    if len(all_numbers) != len(set(all_numbers)):
        raise ValueError("an appointment cannot appear in more than one session")

    expected = {
        (policy_key, session_index, number)
        for policy_key in slot_counts
        for session_index, numbers in appointment_numbers_by_session.items()
        for number in numbers
    }
    actual = [
        (assignment.policy_key, assignment.session_index, assignment.appointment_number)
        for assignment in assignments
    ]
    if len(actual) != len(set(actual)) or set(actual) != expected:
        raise ValueError("each appointment needs exactly one assignment per policy")

    for assignment in assignments:
        if assignment.policy_key not in slot_counts:
            raise ValueError(f"unknown simulation policy: {assignment.policy_key}")
        if assignment.session_index not in indexes_by_session:
            raise ValueError("invalid session index")
        if assignment.appointment_number not in indexes_by_session[assignment.session_index]:
            raise ValueError("appointment is assigned to the wrong session")
        if assignment.slot_index is None:
            if assignment.position_in_slot is not None or assignment.scheduled_at is not None:
                raise ValueError("deferred assignments cannot have slot details")
        elif (
            assignment.slot_index < 0
            or assignment.slot_index >= slot_counts[assignment.policy_key]
            or assignment.position_in_slot is None
            or assignment.position_in_slot < 0
            or assignment.scheduled_at is None
        ):
            raise ValueError("booked assignments need a valid slot, position, and time")

    try:
        from sqlalchemy import select

        from noshow_db.models.dataset import DatasetAppointment
        from noshow_db.models.simulation import (
            SimulationAppointmentAssignment,
            SimulationRun,
        )

        if session_factory is None:
            from noshow_db.session import SessionLocal

            session_factory = SessionLocal
    except ImportError as exc:
        raise RuntimeError("Simulation plan saving requires the noshow-db package") from exc

    plans = {
        (policy_key, session_index): StoredSessionPlan(
            booked_slots=[[] for _ in range(slot_counts[policy_key])],
            appointment_minutes={},
        )
        for policy_key in slot_counts
        for session_index in appointment_numbers_by_session
    }
    positions: dict[tuple[str, int, int], list[tuple[int, int]]] = {}
    session_start = datetime.combine(appointment_date, time(8))

    with session_factory() as session:
        with session.begin():
            existing = set(
                session.scalars(
                    select(DatasetAppointment.appointment_number).where(
                        DatasetAppointment.appointment_number.in_(all_numbers)
                    )
                )
            )
            missing = set(all_numbers) - existing
            if missing:
                raise ValueError(
                    f"{len(missing)} appointment(s) are missing from "
                    "dataset_appointments; load the dataset first"
                )

            run = SimulationRun(appointment_date=appointment_date, parameters=parameters)
            session.add(run)
            session.flush()
            run_id = run.id
            session.add_all(
                SimulationAppointmentAssignment(
                    run_id=run_id,
                    dataset_appointment_number=assignment.appointment_number,
                    policy_key=assignment.policy_key,
                    session_index=assignment.session_index,
                    slot_index=assignment.slot_index,
                    position_in_slot=assignment.position_in_slot,
                    scheduled_at=assignment.scheduled_at,
                )
                for assignment in assignments
            )
            session.flush()
            stored = session.scalars(
                select(SimulationAppointmentAssignment)
                .where(SimulationAppointmentAssignment.run_id == run_id)
                .order_by(
                    SimulationAppointmentAssignment.policy_key,
                    SimulationAppointmentAssignment.session_index,
                    SimulationAppointmentAssignment.slot_index,
                    SimulationAppointmentAssignment.position_in_slot,
                )
            ).all()
            if len(stored) != len(assignments):
                raise RuntimeError("saved simulation plan is incomplete")

            stored_parameters = session.scalar(
                select(SimulationRun.parameters).where(SimulationRun.id == run_id)
            )
            if not isinstance(stored_parameters, dict):
                raise RuntimeError("saved simulation parameters are missing")

            assigned_by_plan: dict[tuple[str, int], set[int]] = {key: set() for key in plans}
            for row in stored:
                key = (row.policy_key, row.session_index)
                patient_index = indexes_by_session[row.session_index][
                    row.dataset_appointment_number
                ]
                if row.slot_index is None:
                    continue
                if row.slot_index >= len(plans[key].booked_slots):
                    raise RuntimeError("stored simulation slot is outside its template")
                if row.position_in_slot is None or row.scheduled_at is None:
                    raise RuntimeError("stored booked appointment is missing position or time")
                if patient_index in assigned_by_plan[key]:
                    raise RuntimeError("stored simulation plan assigns a patient more than once")
                assigned_by_plan[key].add(patient_index)
                positions.setdefault((*key, row.slot_index), []).append(
                    (row.position_in_slot, patient_index)
                )
                plans[key].appointment_minutes[patient_index] = (
                    row.scheduled_at - session_start
                ).total_seconds() / 60

            for (policy_key, session_index, slot_index), patients in positions.items():
                patients.sort()
                if [position for position, _ in patients] != list(range(len(patients))):
                    raise RuntimeError("stored simulation slot positions are incomplete")
                plans[(policy_key, session_index)].booked_slots[slot_index] = [
                    patient_index for _, patient_index in patients
                ]

    return run_id, plans, stored_parameters
