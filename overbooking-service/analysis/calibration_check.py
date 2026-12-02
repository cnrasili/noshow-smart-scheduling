"""Check the no-show model's calibration and that the service predicts as the model does.

Run from the repository root after `ml/apply_decisions.py` has written the decided model's risks.
The second check reads the database with the public dataset loaded (`DATABASE_URL`):

    python overbooking-service/analysis/calibration_check.py

1. Calibration on appointments the model did not see: the decided model's out-of-fold risks
   (`risks_decision_model.csv`) against the recorded outcomes, with the calibration intercept
   and slope of the IEN reports and the risk bands of the admin panel's decisions page.
2. Service against model: for a sample of dataset appointments, the features and the risk the
   overbooking service computes from the database are compared with the features of the IEN
   cleaning step and the installed model's risk for them.

Writes `docs/calibration-check.md`.
"""

from __future__ import annotations

import argparse
import platform
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
from sqlalchemy import select

from noshow_db.models.dataset import DatasetAppointment
from noshow_db.session import SessionLocal
from overbooking_service.config import settings
from overbooking_service.data_source import DbPatientSource
from overbooking_service.features import build_features
from overbooking_service.predictor import Predictor

ROOT = Path(__file__).resolve().parents[2]
# The IEN scripts import each other as top-level modules
sys.path[:0] = [str(ROOT), str(ROOT / "ml")]
from build_reports import calibration_stats  # noqa: E402
from ml.data.clean_data import RAW, clean_appointments  # noqa: E402

RISKS = ROOT / "ml" / "data" / "processed" / "risks_decision_model.csv"
OUT = ROOT / "docs" / "calibration-check.md"
# The decisions page of the admin service groups risks in bands of 10 points
BANDS = 10
# Column of the IEN cleaning step for each feature the service computes
IEN_COLUMNS = {
    "lead_days": "LeadDays",
    "weekday": "Weekday",
    "age": "Age",
    "scholarship": "Scholarship",
    "hipertension": "Hypertension",
    "diabetes": "Diabetes",
    "alcoholism": "Alcoholism",
    "handcap": "Handicap",
    "prior_appt_count": "PriorApptCount",
    "prior_noshow_count": "PriorNoShowCount",
}
TOLERANCE = 1e-9


def calibration(risks: pd.DataFrame) -> tuple[str, str, str]:
    """Summary, risk bands and threshold groups of the out-of-sample risks."""
    y, p = risks["y"].to_numpy(), risks["p"].to_numpy()
    # Same clipping as the IEN leakage check
    intercept, slope = calibration_stats(y, np.clip(p, 1e-3, 1 - 1e-3))
    summary = "\n".join(
        [
            "| Measure | Value |",
            "|---|---|",
            f"| Appointments | {len(y):,} |",
            f"| Mean predicted risk | {p.mean():.3f} |",
            f"| Actual no-show rate | {y.mean():.3f} |",
            f"| Calibration intercept (0 when the level is right) | {intercept:+.3f} |",
            f"| Calibration slope (1 when the spread is right) | {slope:.3f} |",
        ]
    )
    band = np.minimum((p * BANDS).astype(int), BANDS - 1)
    lines = [
        "| Predicted risk | Appointments | Mean predicted | Actual no-show rate | Difference |",
        "|---|---|---|---|---|",
    ]
    for b in range(BANDS):
        mask = band == b
        if not mask.any():
            continue
        predicted, actual = p[mask].mean(), y[mask].mean()
        lines.append(
            f"| {b * 10}–{(b + 1) * 10}% | {mask.sum():,} | {predicted:.3f} | {actual:.3f} | "
            f"{actual - predicted:+.3f} |"
        )
    threshold = settings.overbooking.threshold
    groups = [
        "| Group | Appointments | Mean predicted | Actual no-show rate |",
        "|---|---|---|---|",
    ]
    for name, mask in (
        (f"Risk below {threshold:.2f}: an extra booking is refused", p < threshold),
        (f"Risk {threshold:.2f} or above: an extra booking may be allowed", p >= threshold),
    ):
        groups.append(f"| {name} | {mask.sum():,} | {p[mask].mean():.3f} | {y[mask].mean():.3f} |")
    return summary, "\n".join(lines), "\n".join(groups)


def ien_features(row) -> dict[str, float]:
    features = {name: float(getattr(row, column)) for name, column in IEN_COLUMNS.items()}
    features["gender_male"] = 1.0 if row.Gender == "M" else 0.0
    return features


def service_against_model(sample_size: int, seed: int) -> tuple[str, str, int, dict[str, int]]:
    """Features and risks of the service and of the IEN cleaning step for sampled appointments."""
    clean, _, _ = clean_appointments(pd.read_csv(RAW))
    sample = clean.sample(sample_size, random_state=seed)
    predictor = Predictor.load(settings.model_dir)
    differing = dict.fromkeys(predictor.feature_names, 0)
    gaps: list[float] = []
    with SessionLocal() as session:
        numbers = [int(n) for n in sample["AppointmentID"]]
        patient_of = dict(
            session.execute(
                select(DatasetAppointment.appointment_number, DatasetAppointment.patient_id).where(
                    DatasetAppointment.appointment_number.in_(numbers)
                )
            ).all()
        )
        source = DbPatientSource(session)
        for row in sample.itertuples():
            patient_id = patient_of[int(row.AppointmentID)]
            service = build_features(
                source.get_patient(patient_id),
                source.get_history(patient_id),
                row.AppointmentDay.date(),
                row.ScheduledDay.date(),
            )
            model = ien_features(row)
            for name in differing:
                differing[name] += abs(service[name] - model[name]) > TOLERANCE
            gaps.append(abs(predictor.predict(service) - predictor.predict(model)))
    gaps_arr = np.array(gaps)
    features = ["| Feature | Appointments with a different value |", "|---|---|"]
    features += [f"| `{name}` | {count:,} |" for name, count in differing.items()]
    same = int((gaps_arr <= TOLERANCE).sum())
    different = gaps_arr[gaps_arr > TOLERANCE]
    risks = "\n".join(
        [
            "| Measure | Value |",
            "|---|---|",
            f"| Sampled dataset appointments | {len(gaps_arr):,} |",
            f"| Same risk from the service and from the model | {same:,} |",
            f"| Different risk | {len(different):,} |",
            f"| Largest difference | {gaps_arr.max():.4f} |",
            f"| Mean difference where they differ | "
            f"{different.mean() if len(different) else 0.0:.4f} |",
        ]
    )
    return "\n".join(features), risks, len(gaps_arr), differing


def report(risks_path: Path, sample_size: int | None, seed: int) -> str:
    summary, bands, groups = calibration(pd.read_csv(risks_path))
    versions = (
        f"Python {platform.python_version()}, numpy {np.__version__}, pandas {pd.__version__}, "
        f"scikit-learn {sklearn.__version__}"
    )
    text = f"""# Calibration Check

This file is generated by `overbooking-service/analysis/calibration_check.py`; do not edit it by \
hand. {versions}.

The overbooking rule compares the predicted no-show risk with the threshold \
{settings.overbooking.threshold:.2f}, so the risk has to be calibrated: of the appointments with \
a predicted risk of 0.30, about 30% should be missed.

## 1. Calibration on Appointments the Model Did Not See

Out-of-fold risks of the decided random forest (`ml/data/processed/risks_decision_model.csv`, \
written by `ml/apply_decisions.py`): the 27 days are dealt to five folds and each fold is \
predicted by a model trained on the other four; these are the risks behind \
`docs/results-summary.md`. The decision \
log of the application holds test bookings only, so it cannot show calibration yet.

{summary}

The intercept and the slope are computed as in the IEN reports (`calibration_stats` in \
`ml/build_reports.py`).

**Risk bands of the admin panel's decisions page**

{bands}

**The threshold of the rule**

{groups}
"""
    if sample_size:
        features, risks, n, differing = service_against_model(sample_size, seed)
        text += f"""
## 2. Service Against Model

For {n:,} dataset appointments drawn at random (seed {seed}), the overbooking service computes \
the features from the database (`DbPatientSource`, `build_features`) and the installed model \
(`{settings.model_dir.name}/`) gives the risk. The same model also scores the features of the \
IEN cleaning step (`ml/data/clean_data.py`) for the same appointments.

{features}

{risks}
"""
        if differing["age"]:
            text += """
The database keeps one record per patient, with the age at the patient's latest appointment, \
while the cleaning step uses each appointment's own age; the different `age` values come from \
that (issue #85, topic 4).
"""
    return text


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--risks", type=Path, default=RISKS)
    ap.add_argument("--sample", type=int, default=2000, help="dataset appointments; 0 skips")
    ap.add_argument("--seed", type=int, default=20261202)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    args.out.write_text(report(args.risks, args.sample, args.seed), encoding="utf-8")
    print(f"Wrote {args.out}")


if __name__ == "__main__":
    main()
