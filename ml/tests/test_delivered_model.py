from __future__ import annotations

import ast
import json
from pathlib import Path

import joblib
import pandas as pd
import pytest
from ml.data.clean_data import clean_appointments
from ml.tests.test_clean_data import raw_row

ROOT = Path(__file__).resolve().parents[2]
MODELS = ROOT / "ml" / "models"
SERVICE_MODELS = ROOT / "overbooking-service" / "models"
ESTIMATORS = {"random_forest": "RandomForestClassifier", "decision_tree": "DecisionTreeClassifier"}


def module_constant(path: Path, name: str):
    """Literal module-level constant, read without importing the module."""
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name for target in node.targets
        ):
            return ast.literal_eval(node.value)
    raise LookupError(f"{name} not found in {path.name}")


# Read from source: build_reports imports openpyxl, which CI does not install
FEATURES = module_constant(ROOT / "ml" / "build_reports.py", "FEATURES")
RENAME = module_constant(ROOT / "ml" / "export_candidate.py", "RENAME")


@pytest.fixture(scope="module")
def schema() -> dict:
    return json.loads((MODELS / "feature_schema.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def model():
    return joblib.load(MODELS / "model.joblib")


def no_show_risk(model, rows: pd.DataFrame):
    return model.predict_proba(rows)[:, list(model.classes_).index(1)]


def test_delivered_model_follows_the_decisions(model, schema: dict) -> None:
    decisions = json.loads((ROOT / "docs" / "decisions.json").read_text(encoding="utf-8"))
    kind = decisions["model"]
    params = decisions["model_params"][kind]

    assert schema["version"] == f"{kind}-{decisions['model_version']}"
    assert type(model).__name__ == ESTIMATORS[kind]
    assert {key: model.get_params()[key] for key in params} == params


def test_delivered_features_are_the_pipeline_features(model, schema: dict) -> None:
    assert set(RENAME) == set(FEATURES)  # the reports evaluate the features the service receives
    assert schema["features"] == list(RENAME.values())
    assert list(model.feature_names_in_) == schema["features"]
    assert schema["positive_class"] == 1
    assert 1 in model.classes_


def test_cleaned_records_can_be_scored(model, schema: dict) -> None:
    raw = pd.DataFrame(
        [
            raw_row(1, 10, "2016-04-20T09:00:00", "2016-05-02T00:00:00", no_show="Yes")
            | {"Gender": "M"},
            raw_row(2, 10, "2016-05-03T08:00:00", "2016-05-03T00:00:00"),
            raw_row(3, 11, "2016-04-01T10:00:00", "2016-05-04T00:00:00", age=70)
            | {"Hipertension": 1, "Diabetes": 1},
            raw_row(4, 12, "2016-05-02T11:00:00", "2016-05-05T00:00:00", age=8)
            | {"Scholarship": 1, "Handcap": 2},
        ]
    )

    clean, _, _ = clean_appointments(raw)
    clean["GenderMale"] = (clean["Gender"] == "M").astype(int)  # as build_reports.load
    risk = no_show_risk(model, clean[list(RENAME)].rename(columns=RENAME)[schema["features"]])

    assert len(risk) == len(raw)
    assert ((risk >= 0) & (risk <= 1)).all()


def test_risk_rises_with_lead_time_and_earlier_no_shows(model, schema: dict) -> None:
    base = dict.fromkeys(schema["features"], 0) | {"age": 35, "weekday": 1}

    def risk(**changes: int) -> float:
        return float(no_show_risk(model, pd.DataFrame([base | changes])[schema["features"]])[0])

    assert risk(lead_days=0) < risk(lead_days=14)
    history = {"lead_days": 14, "prior_appt_count": 3}
    assert risk(**history, prior_noshow_count=0) < risk(**history, prior_noshow_count=3)


@pytest.mark.parametrize("name", ["model.joblib", "feature_schema.json"])
def test_service_runs_the_delivered_model(name: str) -> None:
    assert (SERVICE_MODELS / name).read_bytes() == (MODELS / name).read_bytes()
