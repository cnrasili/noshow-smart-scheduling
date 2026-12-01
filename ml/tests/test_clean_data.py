from __future__ import annotations

import pandas as pd
from ml.data.clean_data import clean_appointments


def raw_row(
    appointment_id: int,
    patient_id: int,
    booked_at: str,
    appointment_date: str,
    *,
    age: int = 30,
    no_show: str = "No",
) -> dict:
    return {
        "AppointmentID": appointment_id,
        "PatientId": patient_id,
        "Gender": "F",
        "ScheduledDay": booked_at,
        "AppointmentDay": appointment_date,
        "Age": age,
        "Neighbourhood": "CENTRO",
        "Scholarship": 0,
        "Hipertension": 0,
        "Diabetes": 0,
        "Alcoholism": 0,
        "Handcap": 0,
        "SMS_received": 0,
        "No-show": no_show,
    }


def test_booking_features_and_dataset_rule_exclusions() -> None:
    raw = pd.DataFrame(
        [
            raw_row(1, 10, "2016-04-20T09:00:00", "2016-05-01T00:00:00", no_show="Yes"),
            raw_row(2, 10, "2016-05-02T09:00:00", "2016-05-08T00:00:00"),
            raw_row(3, 10, "2016-05-05T09:00:00", "2016-05-10T00:00:00"),
            raw_row(4, 11, "2016-05-01T09:00:00", "2016-05-11T00:00:00", age=-1),
            raw_row(5, 12, "2016-05-01T09:00:00", "2016-05-11T00:00:00", age=121),
            raw_row(6, 13, "2016-05-12T09:00:00", "2016-05-11T00:00:00"),
            raw_row(1, 14, "2016-05-01T10:00:00", "2016-05-12T00:00:00"),
        ]
    )

    clean, removed, _ = clean_appointments(raw)
    target = clean.loc[clean["AppointmentID"] == 3].iloc[0]

    assert target["LeadDays"] == 5
    assert target["Weekday"] == 1  # Tuesday; Monday is 0
    assert target["PriorApptCount"] == 1
    assert target["PriorNoShowCount"] == 1
    assert set(clean["AppointmentID"]) == {1, 2, 3}
    assert removed["Reason"].value_counts().to_dict() == {
        "invalid age (negative)": 1,
        "invalid age (>120)": 1,
        "appointment before booking date": 1,
        "duplicate AppointmentID": 1,
    }
