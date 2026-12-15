from collections.abc import Iterator
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from noshow_db.models.core import Appointment, Doctor, Patient, Slot
from noshow_db.models.dataset import DatasetAppointment
from noshow_db.models.service import Prediction
from overbooking_service.data_source import (
    DataSourceUnavailable,
    DbPatientSource,
    DbSlotSource,
    SlotBooking,
)
from overbooking_service.dependencies import get_data_source, get_rule
from overbooking_service.main import app
from overbooking_service.rules import OverbookingRule

CLINIC = ZoneInfo("Europe/Istanbul")


def utc(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=UTC)


def patient(patient_id: int, **fields) -> Patient:
    values = {"full_name": f"Patient {patient_id}", "age": 40, "gender": "F"} | fields
    return Patient(
        id=patient_id,
        email=f"p{patient_id}@example.com",
        **values,
    )


def appointment(patient_id: int, slot_id: int, day: int, **fields) -> Appointment:
    return Appointment(
        patient_id=patient_id,
        slot_id=slot_id,
        appointment_date=date(2026, 11, day),
        booking_date=fields.pop("booking_date", date(2026, 11, 1)),
        **fields,
    )


def dataset_appointment(number: int, patient_id: int, day: date, attended: bool):
    return DatasetAppointment(
        appointment_number=number,
        patient_id=patient_id,
        booked_at=datetime.combine(day - timedelta(days=7), time(9), UTC),
        appointment_date=day,
        attended=attended,
        sms_received=False,
    )


@pytest.fixture
def db(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    with session_factory() as session:
        session.add_all(
            [
                patient(1, age=67, gender="M", hipertension=True, handcap=1),
                patient(2),
                patient(3),
                patient(4),
                # The department's schedule is its one record in doctors
                Doctor(id=1, full_name="General Practice"),
                # 21:30 UTC on Nov 9 is 00:30 on Nov 10 in the clinic
                Slot(
                    id=10,
                    doctor_id=1,
                    start_at=utc(9, 21, 30),
                    end_at=utc(9, 21, 50),
                    max_patients=3,
                ),
                Slot(id=11, doctor_id=1, start_at=utc(10, 7), end_at=utc(10, 7, 20)),
                Slot(id=12, doctor_id=1, start_at=utc(10, 8), end_at=utc(10, 8, 20)),
                # 21:30 UTC on Nov 10 is already Nov 11 in the clinic
                Slot(id=13, doctor_id=1, start_at=utc(10, 21, 30), end_at=utc(10, 21, 50)),
                Slot(id=14, doctor_id=1, start_at=utc(10, 9), end_at=utc(10, 9, 20)),
                Slot(id=20, doctor_id=1, start_at=utc(3, 7), end_at=utc(3, 7, 20)),
            ]
        )
        session.flush()
        session.add_all(
            [
                # Patient 1 dataset history, stored out of date order
                dataset_appointment(5600002, 1, date(2016, 5, 20), attended=True),
                dataset_appointment(5600001, 1, date(2016, 5, 2), attended=False),
                # Patient 1 bookings: attended, missed, no outcome yet
                appointment(1, 20, 3, attended=True),
                appointment(1, 11, 10, attended=False),
                appointment(1, 12, 10),
                # Nov 10: slot 10 overbooked twice, slots 11 and 14 once
                appointment(2, 10, 10),
                appointment(3, 10, 10, booking_date=date(2026, 11, 4)),
                appointment(4, 10, 10),
                appointment(2, 11, 10),
                appointment(2, 13, 11),
                appointment(3, 13, 11),
                appointment(2, 14, 10),
                appointment(3, 14, 10),
            ]
        )
        session.commit()
        yield session


def test_patient_record_is_read(db: Session):
    record = DbPatientSource(db).get_patient(1)
    assert record is not None
    assert (record.patient_id, record.age, record.gender) == (1, 67, "M")
    assert record.hipertension and not record.diabetes
    assert record.handcap == 1


def test_unknown_patient_is_none(db: Session):
    assert DbPatientSource(db).get_patient(99) is None


def test_history_has_dataset_appointments_and_recorded_outcomes(db: Session):
    history = DbPatientSource(db).get_history(1)
    assert [(h.appointment_date, h.attended) for h in history] == [
        (date(2016, 5, 2), False),
        (date(2016, 5, 20), True),
        (date(2026, 11, 3), True),
        (date(2026, 11, 10), False),
    ]


def test_history_is_empty_without_dataset_appointments_or_outcomes(db: Session):
    assert DbPatientSource(db).get_history(2) == []


def test_slot_state_is_read(db: Session):
    slot = DbSlotSource(db, CLINIC).get_slot(10)
    assert slot is not None
    assert (slot.slot_id, slot.max_patients) == (10, 3)
    assert slot.bookings == (
        SlotBooking(2, date(2026, 11, 1)),
        SlotBooking(3, date(2026, 11, 4)),
        SlotBooking(4, date(2026, 11, 1)),
    )


def test_slot_date_uses_clinic_timezone(db: Session):
    source = DbSlotSource(db, CLINIC)
    assert source.get_slot(10).slot_date == date(2026, 11, 10)
    assert source.get_slot(13).slot_date == date(2026, 11, 11)


def add_block(
    session: Session,
    first_id: int,
    start: datetime,
    count: int,
    minutes: int = 12,
    doctor_id: int = 1,
):
    """Back-to-back slots with consecutive ids."""
    length = timedelta(minutes=minutes)
    session.add_all(
        Slot(
            id=first_id + i,
            doctor_id=doctor_id,
            start_at=start + i * length,
            end_at=start + (i + 1) * length,
        )
        for i in range(count)
    )
    session.commit()


def test_slots_after_counts_to_the_end_of_the_block(db: Session):
    # 08:00-12:00 and 13:00-17:00 in the clinic
    add_block(db, 100, utc(12, 5), 20)
    add_block(db, 200, utc(12, 10), 20)
    source = DbSlotSource(db, CLINIC)
    after = {slot_id: source.get_slot(slot_id).slots_after for slot_id in (100, 116, 117, 119)}
    assert after == {100: 19, 116: 3, 117: 2, 119: 0}
    assert (source.get_slot(200).slots_after, source.get_slot(219).slots_after) == (19, 0)


def test_gap_shorter_than_a_slot_does_not_end_the_block(db: Session):
    # 15-minute slots until 11:30, then 12-minute slots from 11:36
    add_block(db, 100, utc(12, 5), 14, minutes=15)
    add_block(db, 200, utc(12, 8, 36), 2)
    assert DbSlotSource(db, CLINIC).get_slot(113).slots_after == 2


def test_block_ends_with_the_clinic_day(db: Session):
    # 21:00 UTC is midnight in the clinic
    add_block(db, 100, utc(12, 20, 48), 2)
    assert DbSlotSource(db, CLINIC).get_slot(100).slots_after == 0


def test_slots_of_another_department_do_not_extend_the_block(db: Session):
    db.add(Doctor(id=2, full_name="Another department"))
    db.flush()
    add_block(db, 100, utc(12, 5), 2)
    add_block(db, 200, utc(12, 5, 24), 3, doctor_id=2)
    assert DbSlotSource(db, CLINIC).get_slot(100).slots_after == 1


def test_unknown_slot_is_none(db: Session):
    assert DbSlotSource(db, CLINIC).get_slot(99) is None


def test_missing_tables_raise_unavailable():
    with sessionmaker(bind=create_engine("sqlite://"))() as session:
        with pytest.raises(DataSourceUnavailable):
            DbPatientSource(session).get_patient(1)
        with pytest.raises(DataSourceUnavailable):
            DbPatientSource(session).get_history(1)
        with pytest.raises(DataSourceUnavailable):
            DbSlotSource(session, CLINIC).get_slot(1)


def test_predict_reads_patient_from_database(client: TestClient, db: Session):
    del app.dependency_overrides[get_data_source]
    body = {"patient_id": 1, "appointment_date": "2026-11-20", "booking_date": "2026-11-12"}
    response = client.post("/predict", json=body)
    assert response.status_code == 200
    assert 0 <= response.json()["p_noshow"] <= 1


def test_booking_decision_reads_slot_from_database(client: TestClient, db: Session):
    del app.dependency_overrides[get_data_source]
    body = {"patient_id": 1, "slot_id": 10, "booking_date": "2026-11-05"}
    response = client.post("/booking-decision", json=body)
    assert response.status_code == 200
    assert response.json()["reason"] == "Slot is full (3/3 patients)"


def test_day_with_many_overbooks_still_accepts_an_extra_booking(client: TestClient, db: Session):
    # 10 November already has 4 overbooks; only the threshold and the slot capacity apply
    del app.dependency_overrides[get_data_source]
    app.dependency_overrides[get_rule] = lambda: OverbookingRule(threshold=0.0, closed_last_slots=0)
    body = {"patient_id": 4, "slot_id": 12, "booking_date": "2026-11-05"}
    extra = client.post("/booking-decision", json=body).json()
    assert (extra["allow"], extra["overbook"]) == (True, True)
    full = client.post("/booking-decision", json={**body, "slot_id": 11}).json()
    assert (full["allow"], full["reason"]) == (False, "Slot is full (2/2 patients)")


def test_last_three_slots_of_a_block_take_no_extra_booking(client: TestClient, db: Session):
    del app.dependency_overrides[get_data_source]
    app.dependency_overrides[get_rule] = lambda: OverbookingRule(threshold=0.0, closed_last_slots=3)
    # 08:00-12:00 in the clinic; the last slot stays empty
    add_block(db, 100, utc(12, 5), 20)
    db.add_all(appointment(2, slot_id, 12) for slot_id in range(100, 119))
    db.commit()

    body = {"patient_id": 4, "booking_date": "2026-11-05"}
    answers = {
        slot_id: client.post("/booking-decision", json={**body, "slot_id": slot_id}).json()
        for slot_id in range(100, 120)
    }
    assert [i for i, answer in answers.items() if answer["overbook"]] == list(range(100, 117))
    assert [i for i, answer in answers.items() if not answer["allow"]] == [117, 118]
    assert answers[119]["reason"] == "Slot is empty"


def test_features_count_the_history_before_the_booking_date(client: TestClient, db: Session):
    del app.dependency_overrides[get_data_source]
    body = {"patient_id": 1, "appointment_date": "2026-11-20", "booking_date": "2026-11-05"}
    assert client.post("/predict", json=body).status_code == 200
    features = db.scalars(select(Prediction.features)).one()
    # Both dataset appointments and the attended booking of 3 November; not 10 November
    assert (features["prior_appt_count"], features["prior_noshow_count"]) == (3.0, 1.0)
