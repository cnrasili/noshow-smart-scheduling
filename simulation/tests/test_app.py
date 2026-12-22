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
    }


def test_interactive_session_uses_advisor_lunch_window(app_module) -> None:
    cfg = app_module.session_config(run_config())

    assert cfg.lunch_break == (240.0, 300.0)
    assert cfg.slot_time_min(16) == 300.0
    assert cfg.session_wall_min == 540.0


def test_emergency_record_is_loaded_from_simulation_data(app_module) -> None:
    events = app_module.synthetic_emergency_events()

    assert events == [
        {
            "event_id": "SIM-EMERGENCY-2016-06-06",
            "date": "2016-06-06",
            "kind": "life_threatening",
            "time": "08:16",
            "arrival": 16.0,
            "duration": 5.0,
            "session_index": 0,
            "synthetic": True,
        }
    ]
    assert app_module.emergency_for_date("2016-06-06") == events[0]
    assert app_module.emergency_for_date("2016-06-07") is None


def test_simulation_data_rejects_an_emergency_during_lunch(
    app_module, monkeypatch, tmp_path
) -> None:
    source = tmp_path / "emergency_events.csv"
    pd.DataFrame(
        [
            {
                "event_id": "test",
                "appointment_date": "2016-06-06",
                "kind": "life_threatening",
                "arrival_time": "12:30",
                "duration_min": 5,
                "session_index": 0,
                "synthetic": True,
            }
        ]
    ).to_csv(source, index=False)
    monkeypatch.setattr(app_module, "SIMULATION_EMERGENCIES", source)

    with pytest.raises(app_module.ScreenError, match="öğle arası dışında"):
        app_module.synthetic_emergency_events()


def test_run_uses_the_date_event_without_a_ui_control(app_module, monkeypatch) -> None:
    monkeypatch.setattr(app_module, "pool", one_appointment)
    event_data = {
        "event_id": "SIM-TEST-001",
        "date": "2016-01-04",
        "kind": "life_threatening",
        "time": "08:02",
        "arrival": 2.0,
        "duration": 3.0,
        "session_index": 0,
        "synthetic": True,
    }
    monkeypatch.setattr(app_module, "emergency_for_date", lambda _: event_data)

    result = app_module.run(run_config())
    event = result["emergency"]["events"][0]
    assert result["emergency"]["enabled"] is True
    assert result["emergency"]["date"] == "2016-01-04"
    assert result["emergency"]["time"] == "08:02"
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
    for lines in result["interpretation"]["rooms"][0].values():
        assert lines[-1].startswith("Saat 08:02: örnek acil vaka geldi. Süren muayene durdu")


def test_all_date_run_excludes_the_single_day_emergency_fixture(app_module, monkeypatch) -> None:
    monkeypatch.setattr(app_module, "pool", one_appointment)

    def fail_if_event_is_loaded(_):
        raise AssertionError("the aggregate run must not load a single-day emergency fixture")

    monkeypatch.setattr(app_module, "emergency_for_date", fail_if_event_is_loaded)
    cfg = run_config()
    cfg["day"] = "all"

    result = app_module.run(cfg)

    assert result["emergency"]["enabled"] is False
    assert result["emergency"]["events"] == []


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


def test_screen_start_data_reports_errors_in_turkish(app_module, monkeypatch) -> None:
    def broken_meta():
        raise app_module.ScreenError("Sentetik acil vaka dosyasında gerekli sütunlar eksik.")

    monkeypatch.setattr(app_module, "meta", broken_meta)

    assert app_module.meta_response() == (
        400,
        {"error": "Sentetik acil vaka dosyasında gerekli sütunlar eksik."},
    )


def test_saved_plan_reuses_emergency_event_read_back_from_database(app_module, monkeypatch) -> None:
    monkeypatch.setattr(app_module, "pool", one_appointment)
    cfg = run_config()
    cfg["persist_plan"] = True
    expected_event = {
        "event_id": "SIM-TEST-001",
        "date": "2016-01-04",
        "kind": "life_threatening",
        "arrival": 2.0,
        "duration": 3.0,
        "time": "08:02",
        "session_index": 0,
        "synthetic": True,
    }
    stored_event = {
        **expected_event,
        "kind": "life_threatening",
        "arrival": 4.0,
        "duration": 5.0,
        "time": "08:04",
    }

    def plan(n_slots: int) -> SimpleNamespace:
        return SimpleNamespace(
            booked_slots=[[0]] + [[] for _ in range(n_slots - 1)], appointment_minutes={0: 0}
        )

    monkeypatch.setattr(app_module, "emergency_for_date", lambda _: expected_event)

    def save_and_reload(**kwargs):
        parameters = kwargs["parameters"].copy()
        assert parameters["emergency_event"] == expected_event
        parameters["emergency_event"] = stored_event
        # the baseline keeps the default 40 x 12 template; the rule uses run_config's 32 slots
        plans = {("baseline", 0): plan(app_module.BASELINE_N_SLOTS), ("rule", 0): plan(32)}
        return 17, plans, parameters

    monkeypatch.setattr(app_module, "persist_and_load_plan", save_and_reload)
    result = app_module.run(cfg)

    assert result["simulation_run_id"] == 17
    assert result["emergency"]["time"] == "08:04"
    assert result["emergency"]["events"][0]["baseline"]["start"] == 4.0

    assert result["emergency"]["event_id"] == "SIM-TEST-001"
    assert result["emergency"]["events"][0]["baseline"]["interruption_count"] == 1
