from __future__ import annotations

import importlib
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest


@pytest.fixture
def app_module(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1]))
    return importlib.import_module("app")


def one_appointment() -> pd.DataFrame:
    row = {
        "AppointmentID": 123,
        "ScheduledDay": pd.Timestamp("2016-01-03"),
        "AppointmentDay": pd.Timestamp("2016-01-04"),
        "Age": 40,
        "LeadDays": 1,
        "y": 0,
    }
    row.update({column: 0.0 for column in ("p", "p_lr", "p_r1", "p_r2", "p_r3", "p_r4", "p_paper")})
    return pd.DataFrame([row])


def run_config() -> dict:
    return {
        "day": "2016-01-04",
        "risk": "rf",
        "rule": {"type": "none"},
        "template": {"n_slots": 32, "slot_min": 15},
        "session": {
            "requests": 1,
            "service_mean": 10,
            "service_cv": 0,
            "lateness_sd": 0,
            "seed": 7,
            "lunch_after_min": 270,
            "lunch_duration_min": 30,
        },
        "emergency": {"enabled": False, "time": "08:02", "duration": 3},
    }


def test_interactive_session_uses_advisor_lunch_window(app_module) -> None:
    cfg = app_module.session_config(run_config())

    assert cfg.lunch_break == (240.0, 300.0)
    assert cfg.slot_time_min(16) == 300.0
    assert cfg.session_wall_min == 540.0


def test_run_path_injects_one_emergency_and_keeps_disabled_run_repeatable(
    app_module, monkeypatch
) -> None:
    monkeypatch.setattr(app_module, "pool", one_appointment)
    without_control = run_config()
    without_control.pop("emergency")
    previous = app_module.run(without_control)
    disabled = app_module.run(run_config())
    repeated = app_module.run(run_config())
    assert disabled["baseline"] == previous["baseline"] == repeated["baseline"]
    assert disabled["rule"] == previous["rule"] == repeated["rule"]
    assert disabled["records"] == previous["records"] == repeated["records"]
    assert disabled["emergency"]["enabled"] is False

    cfg = run_config()
    cfg["emergency"]["enabled"] = True
    result = app_module.run(cfg)
    event = result["emergency"]["events"][0]
    assert event["baseline"]["start"] == 2.0
    assert event["baseline"]["end"] == 5.0
    assert event["baseline"]["interrupted_appointment_id"] == 123
    assert event["baseline"]["interruption_count"] == 1
    assert event["rule"]["interruption_count"] == 1
    assert result["records"][0][16] == 13.0
    assert result["records"][0][21] == 13.0
    assert result["records"][0][23] == [[0.0, 2.0], [5.0, 13.0]]
    assert result["records"][0][24] == [[0.0, 2.0], [5.0, 13.0]]
    assert result["records"][0][25] == 1
    assert result["records"][0][26] == 1
    assert result["baseline"]["seen"] == previous["baseline"]["seen"]
    assert result["baseline"]["wait"] == previous["baseline"]["wait"]


def test_run_path_rejects_emergency_during_lunch(app_module, monkeypatch) -> None:
    monkeypatch.setattr(app_module, "pool", one_appointment)
    cfg = run_config()
    cfg["emergency"] = {"enabled": True, "time": "12:30", "duration": 3}

    with pytest.raises(ValueError, match="öğle arası"):
        app_module.run(cfg)


@pytest.mark.parametrize(
    ("emergency", "message"),
    [
        ({"time": "", "duration": 5}, "geçerli bir geliş saati"),
        ({"time": "07:30", "duration": 5}, "08:00 ile 17:00"),
        ({"time": "09:00", "duration": 20}, "3 ile 15 dakika"),
    ],
)
def test_invalid_emergency_is_reported_in_turkish(
    app_module, monkeypatch, emergency, message
) -> None:
    monkeypatch.setattr(app_module, "pool", one_appointment)
    cfg = run_config()
    cfg["emergency"] = {"enabled": True, **emergency}

    with pytest.raises(app_module.ScreenError, match=message):
        app_module.run(cfg)


def test_requests_that_need_one_day_or_fitting_slots_are_reported_in_turkish(
    app_module, monkeypatch
) -> None:
    monkeypatch.setattr(app_module, "pool", one_appointment)
    cfg = run_config()
    cfg["template"]["n_slots"] = 40
    with pytest.raises(app_module.ScreenError, match="en fazla 32 slot"):
        app_module.run(cfg)

    cfg = run_config()
    cfg["day"] = "all"
    cfg["emergency"]["enabled"] = True
    with pytest.raises(app_module.ScreenError, match="Acil vaka demosu için tek gün seçin"):
        app_module.run(cfg)
    cfg["persist_plan"] = True
    with pytest.raises(app_module.ScreenError, match="DB planı kaydetmek için tek gün seçin"):
        app_module.run(cfg)


def test_plan_save_failures_are_reported_in_turkish(app_module, monkeypatch) -> None:
    monkeypatch.setattr(app_module, "pool", one_appointment)
    cfg = run_config()
    cfg["persist_plan"] = True

    def missing_package(**kwargs):
        raise RuntimeError(
            "Simulation plan saving requires the noshow-db package"
        ) from ImportError()

    def missing_dataset(**kwargs):
        raise ValueError("1 appointment(s) are missing from dataset_appointments; load the dataset")

    for failure, message in (
        (missing_package, "pip install -e db"),
        (missing_dataset, "veri setini"),
    ):
        monkeypatch.setattr(app_module, "persist_and_load_plan", failure)
        with pytest.raises(app_module.ScreenError, match=message):
            app_module.run(cfg)


def test_database_errors_are_reported_in_turkish(app_module) -> None:
    exc = pytest.importorskip("sqlalchemy.exc")
    unreachable = exc.OperationalError("SELECT 1", {}, Exception("connection refused"))
    missing_tables = exc.ProgrammingError("SELECT 1", {}, Exception("relation does not exist"))

    assert app_module.plan_save_error(unreachable).startswith("Veritabanına bağlanılamadı")
    assert "migration" in app_module.plan_save_error(missing_tables)
    assert app_module.plan_save_error(KeyError("x")).startswith("Plan veritabanına kaydedilemedi")


def test_plan_save_gives_up_on_an_unreachable_database(app_module, monkeypatch) -> None:
    environ: dict[str, str] = {}
    monkeypatch.setattr(app_module.os, "environ", environ)
    monkeypatch.setattr(app_module, "persist_and_load_plan", lambda **kwargs: "saved")

    assert app_module.save_plan() == "saved"
    assert environ["PGCONNECT_TIMEOUT"] == "5"


def test_screen_gets_turkish_errors_without_exception_names(app_module) -> None:
    assert app_module.error_response(app_module.ScreenError("Saat geçersiz.")) == (
        400,
        {"error": "Saat geçersiz."},
    )
    assert app_module.error_response(RuntimeError("boom")) == (
        500,
        {"error": "Beklenmeyen bir hata oluştu (RuntimeError: boom)"},
    )


def test_saved_plan_reuses_emergency_event_read_back_from_database(app_module, monkeypatch) -> None:
    monkeypatch.setattr(app_module, "pool", one_appointment)
    cfg = run_config()
    cfg["emergency"]["enabled"] = True
    cfg["persist_plan"] = True
    expected_event = {
        "kind": "life_threatening",
        "arrival": 2.0,
        "duration": 3.0,
        "time": "08:02",
    }
    stored_event = {
        "kind": "life_threatening",
        "arrival": 4.0,
        "duration": 5.0,
        "time": "08:04",
    }
    plan = SimpleNamespace(booked_slots=[[0]] + [[] for _ in range(31)], appointment_minutes={0: 0})

    def save_and_reload(**kwargs):
        parameters = kwargs["parameters"].copy()
        assert parameters["emergency_event"] == expected_event
        parameters["emergency_event"] = stored_event
        return 17, {("baseline", 0): plan, ("rule", 0): plan}, parameters

    monkeypatch.setattr(app_module, "persist_and_load_plan", save_and_reload)
    result = app_module.run(cfg)

    assert result["simulation_run_id"] == 17
    assert result["emergency"]["time"] == "08:04"
    assert result["emergency"]["events"][0]["baseline"]["start"] == 4.0
