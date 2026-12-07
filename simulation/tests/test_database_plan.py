from datetime import date, datetime

import numpy as np
import pytest
from simulation.clinic_sim import Draws, SessionConfig, fixed_interval, simulate_session
from simulation.database_plan import PlanAssignment, persist_and_load_plan
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from noshow_db.base import Base
from noshow_db.models.core import Patient
from noshow_db.models.dataset import DatasetAppointment
from noshow_db.models.simulation import SimulationAppointmentAssignment, SimulationRun


@pytest.fixture
def session_factory():
    engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False)
    with factory() as session:
        patient = Patient(
            patient_number="test-patient",
            full_name="Test Patient",
            email="test-patient@example.test",
            age=30,
            gender="F",
        )
        session.add(patient)
        session.flush()
        session.add_all(
            DatasetAppointment(
                appointment_number=number,
                patient_id=patient.id,
                booked_at=datetime(2016, 1, 1),
                appointment_date=date(2016, 1, 2),
                attended=True,
                sms_received=False,
            )
            for number in (100, 101)
        )
        session.commit()
    yield factory
    engine.dispose()


def assignments(first_slot: int) -> list[PlanAssignment]:
    other_slot = 1 - first_slot
    at = [datetime(2016, 1, 2, 8), datetime(2016, 1, 2, 8, 15)]
    result = []
    for policy_key, slot_for_first in (("baseline", first_slot), ("rule", other_slot)):
        result.extend(
            [
                PlanAssignment(policy_key, 0, 100, slot_for_first, 0, at[slot_for_first]),
                PlanAssignment(policy_key, 0, 101, 1 - slot_for_first, 0, at[1 - slot_for_first]),
            ]
        )
    return result


def test_saved_runs_are_separate_and_plan_is_read_back(session_factory) -> None:
    emergency_event = {
        "kind": "life_threatening",
        "arrival": 2.0,
        "time": "08:02",
        "duration": 5.0,
    }
    kwargs = {
        "appointment_date": date(2016, 1, 2),
        "parameters": {"session_start": "08:00", "emergency_event": emergency_event},
        "appointment_numbers_by_session": {0: [100, 101]},
        "slot_counts": {"baseline": 2, "rule": 2},
        "session_factory": session_factory,
    }
    first_id, first_plan, first_parameters = persist_and_load_plan(
        **kwargs, assignments=assignments(0)
    )
    second_id, second_plan, second_parameters = persist_and_load_plan(
        **kwargs, assignments=assignments(1)
    )

    assert first_id != second_id
    assert first_plan[("baseline", 0)].booked_slots == [[0], [1]]
    assert first_plan[("baseline", 0)].appointment_minutes == {0: 0, 1: 15}
    assert first_parameters["emergency_event"] == emergency_event
    assert second_plan[("baseline", 0)].booked_slots == [[1], [0]]
    assert second_plan[("baseline", 0)].appointment_minutes == {0: 15, 1: 0}
    assert second_parameters["emergency_event"] == emergency_event
    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(SimulationRun)) == 2
        assert (
            session.scalar(select(func.count()).select_from(SimulationAppointmentAssignment)) == 8
        )


def test_database_loaded_time_drives_simulation(session_factory) -> None:
    stored_at = datetime(2016, 1, 2, 8, 4)
    plan_id, plans, _ = persist_and_load_plan(
        appointment_date=date(2016, 1, 2),
        parameters={},
        appointment_numbers_by_session={0: [100]},
        assignments=[
            PlanAssignment("baseline", 0, 100, 0, 0, stored_at),
            PlanAssignment("rule", 0, 100, 0, 0, stored_at),
        ],
        slot_counts={"baseline": 1, "rule": 1},
        session_factory=session_factory,
    )
    draws = Draws(
        risk=np.zeros(1),
        shows=np.ones(1, dtype=bool),
        arrival_offset=np.zeros(1),
        service=np.full(1, 5.0),
    )

    result = simulate_session(
        SessionConfig(n_slots=1, requests=1),
        fixed_interval(),
        draws,
        detail=True,
        booked_slots=plans[("baseline", 0)].booked_slots,
        appointment_times=plans[("baseline", 0)].appointment_minutes,
    )

    assert plan_id == 1
    assert result["detail"][0]["appointment"] == 4


def test_missing_dataset_appointment_does_not_create_run(session_factory) -> None:
    kwargs = {
        "appointment_date": date(2016, 1, 2),
        "parameters": {},
        "appointment_numbers_by_session": {0: [999]},
        "assignments": [
            PlanAssignment("baseline", 0, 999, 0, 0, datetime(2016, 1, 2, 8)),
            PlanAssignment("rule", 0, 999, 0, 0, datetime(2016, 1, 2, 8)),
        ],
        "slot_counts": {"baseline": 1, "rule": 1},
        "session_factory": session_factory,
    }

    with pytest.raises(ValueError, match="missing from dataset_appointments"):
        persist_and_load_plan(**kwargs)
    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(SimulationRun)) == 0
