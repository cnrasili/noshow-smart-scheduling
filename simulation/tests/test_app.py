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

    with pytest.raises(ValueError, match="lunch"):
        app_module.run(cfg)


def test_automatic_emergency_interrupts_an_active_consultation(app_module, monkeypatch) -> None:
    monkeypatch.setattr(app_module, "pool", one_appointment)
    cfg = run_config()
    cfg["emergency"] = {"enabled": True, "auto_time": True, "duration": 3}

    result = app_module.run(cfg)

    assert result["emergency"]["automatic"] is True
    assert result["emergency"]["time"].startswith("08:")
    for policy in ("baseline", "rule"):
        event = result["emergency"]["events"][0][policy]
        assert event["interruption_count"] == 1
        assert event["interrupted_appointment_id"] == 123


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


def test_saved_plan_persists_automatic_emergency_time(app_module, monkeypatch) -> None:
    monkeypatch.setattr(app_module, "pool", one_appointment)
    cfg = run_config()
    cfg["emergency"] = {"enabled": True, "auto_time": True, "duration": 3}
    cfg["persist_plan"] = True
    plan = SimpleNamespace(booked_slots=[[0]] + [[] for _ in range(31)], appointment_minutes={0: 0})

    def save_and_reload(**kwargs):
        event = kwargs["parameters"]["emergency_event"]
        assert event["automatic"] is True
        assert event["auto_time"] is False
        return 17, {("baseline", 0): plan, ("rule", 0): plan}, kwargs["parameters"]

    monkeypatch.setattr(app_module, "persist_and_load_plan", save_and_reload)
    result = app_module.run(cfg)

    assert result["simulation_run_id"] == 17
    assert result["emergency"]["automatic"] is True
    assert result["emergency"]["events"][0]["baseline"]["interruption_count"] == 1
