"""Clean the raw Medical Appointment No Shows CSV and write an Excel file to data/processed/."""

from pathlib import Path

import numpy as np
import pandas as pd

RAW = Path(__file__).parent / "raw" / "KaggleV2-May-2016.csv"
OUT = Path(__file__).parent / "processed" / "appointments_clean.xlsx"
AGE_BINS = [-1, 17, 24, 34, 54, 200]
AGE_LABELS = ["A0 <18", "A1 18-24", "A2 25-34", "A3 35-54", "A4 55+"]
# One department for the whole dataset (project rule of 15 October); it is not a dataset column
DEPARTMENT = "General Practice"


def clean_appointments(
    raw: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, list[tuple[str, object]]]:
    """Clean source-format appointment rows and calculate booking-time features."""
    df = raw.copy()
    log: list[tuple[str, object]] = [("Raw rows", len(df))]

    df = df.rename(
        columns={"Hipertension": "Hypertension", "Handcap": "Handicap", "No-show": "NoShow"}
    )
    df["PatientId"] = df["PatientId"].astype("int64")
    df["ScheduledDay"] = pd.to_datetime(df["ScheduledDay"]).dt.tz_localize(None)
    df["AppointmentDay"] = pd.to_datetime(df["AppointmentDay"]).dt.tz_localize(None)
    df["NoShow"] = (df["NoShow"] == "Yes").astype(int)
    df["Gender"] = df["Gender"].str.strip().str.upper()
    df["Neighbourhood"] = df["Neighbourhood"].str.strip().str.upper()

    df["ScheduledDate"] = df["ScheduledDay"].dt.normalize()
    df["LeadDays"] = (df["AppointmentDay"] - df["ScheduledDate"]).dt.days

    bad = pd.Series("", index=df.index)
    bad[df["Age"] < 0] = "invalid age (negative)"
    bad[df["Age"] > 120] = "invalid age (>120)"
    bad[df["LeadDays"] < 0] = "appointment before booking date"
    bad[df.duplicated("AppointmentID", keep="first")] = "duplicate AppointmentID"
    removed = df[bad != ""].assign(Reason=bad[bad != ""])
    df = df[bad == ""].copy()
    for reason, count in removed["Reason"].value_counts().items():
        log.append((f"Removed: {reason}", int(count)))

    df["Weekday"] = df["AppointmentDay"].dt.dayofweek
    df["AgeBand"] = pd.cut(df["Age"], AGE_BINS, labels=AGE_LABELS)
    df["ShowUp"] = 1 - df["NoShow"]
    df["Department"] = DEPARTMENT

    df = df.sort_values(
        ["PatientId", "AppointmentDay", "ScheduledDay", "AppointmentID"]
    ).reset_index(drop=True)
    prior_n = np.zeros(len(df), dtype=int)
    prior_miss = np.zeros(len(df), dtype=int)
    for _, group in df.groupby("PatientId", sort=False):
        idx = group.index.to_numpy()
        appointment_days = group["AppointmentDay"].to_numpy()
        booking_days = group["ScheduledDate"].to_numpy()
        misses = group["NoShow"].to_numpy()
        order = np.argsort(appointment_days)
        sorted_days = appointment_days[order]
        cumulative_misses = np.cumsum(misses[order])
        previous_count = np.searchsorted(sorted_days, booking_days, side="left")
        prior_n[idx] = previous_count
        prior_miss[idx] = np.where(
            previous_count > 0,
            cumulative_misses[np.maximum(previous_count - 1, 0)],
            0,
        )
    df["PriorApptCount"] = prior_n
    df["PriorNoShowCount"] = prior_miss

    df = df.sort_values(["AppointmentDay", "ScheduledDay", "AppointmentID"]).reset_index(drop=True)
    columns = [
        "AppointmentID",
        "PatientId",
        "Department",
        "ScheduledDay",
        "AppointmentDay",
        "LeadDays",
        "Weekday",
        "Gender",
        "Age",
        "AgeBand",
        "Neighbourhood",
        "Scholarship",
        "Hypertension",
        "Diabetes",
        "Alcoholism",
        "Handicap",
        "SMS_received",
        "PriorApptCount",
        "PriorNoShowCount",
        "NoShow",
        "ShowUp",
    ]
    df = df[columns]
    log += [
        ("Clean rows", len(df)),
        ("No-show rate", round(df["NoShow"].mean(), 4)),
        (
            "Appointment date range",
            f"{df.AppointmentDay.min():%Y-%m-%d} to {df.AppointmentDay.max():%Y-%m-%d}",
        ),
        ("Unique patients", df["PatientId"].nunique()),
        ("Department (every row)", DEPARTMENT),
    ]
    return df, removed, log


def main() -> None:
    df, removed, log = clean_appointments(pd.read_csv(RAW))
    notes = pd.DataFrame(
        [
            ("NoShow", "1 = patient missed the appointment (target)"),
            (
                "Department",
                "Added by the project: 'General Practice' in every row. Not a dataset column and "
                "not a model feature; capacity and results belong to the department",
            ),
            ("ShowUp", "1 - NoShow"),
            ("LeadDays", "AppointmentDay date minus ScheduledDay date, in days"),
            ("Weekday", "0 = Monday ... 6 = Sunday"),
            (
                "PriorApptCount / PriorNoShowCount",
                "Patient's earlier appointments dated before this booking date",
            ),
            (
                "SMS_received",
                "Sent after booking: do NOT use as a model feature (see docs/features.md)",
            ),
            ("Hypertension / Handicap", "Source typos 'Hipertension' / 'Handcap' renamed"),
        ],
        columns=["Column", "Note"],
    )

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(OUT, engine="openpyxl", datetime_format="YYYY-MM-DD HH:MM") as w:
        df.to_excel(w, sheet_name="data", index=False)
        pd.DataFrame(log, columns=["Step", "Value"]).to_excel(
            w, sheet_name="cleaning_log", index=False
        )
        notes.to_excel(w, sheet_name="columns", index=False)
        removed.drop(columns=["ScheduledDate"]).to_excel(w, sheet_name="removed_rows", index=False)
        ws = w.sheets["data"]
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = 18
    print(pd.DataFrame(log).to_string(index=False, header=False))


if __name__ == "__main__":
    main()
