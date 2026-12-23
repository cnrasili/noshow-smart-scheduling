from __future__ import annotations

import dataclasses
import importlib
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from scipy import stats
from simulation.clinic_sim import Draws
from sklearn.metrics import roc_auc_score

DAY = pd.Timestamp("2016-01-04")
SINGLE_DAY = pd.Timestamp("2016-01-05")


@pytest.fixture
def app_module(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1]))
    return importlib.import_module("app")


@pytest.fixture
def data(app_module, monkeypatch) -> pd.DataFrame:
    """60 appointments on DAY and one on SINGLE_DAY, with every risk column."""
    rng = np.random.default_rng(3)
    days = pd.Series([DAY] * 60 + [SINGLE_DAY])
    frame = pd.DataFrame(
        {
            "AppointmentID": np.arange(len(days)),
            "ScheduledDay": days - pd.to_timedelta(rng.integers(1, 30, len(days)), unit="D"),
            "AppointmentDay": days,
            "Age": rng.integers(1, 90, len(days)),
            "LeadDays": rng.integers(1, 30, len(days)),
            "y": rng.integers(0, 2, len(days)),
        }
    )
    for column in app_module.RISK_COLUMNS:
        frame[column] = rng.uniform(0.0, 0.6, len(days))
    monkeypatch.setattr(app_module, "pool", lambda: frame)
    monkeypatch.setattr(app_module, "_rep_jobs", {})
    return frame


def replication_config(rule: dict, n_slots: int = 40) -> dict:
    return {
        "day": "2016-01-04",
        "risk": "rf",
        "rule": rule,
        "template": {"n_slots": n_slots, "slot_min": 12},
        "session": {
            "requests": 50,
            "service_mean": 10,
            "service_cv": 0.43,
            "lateness_sd": 4,
            "seed": 5,
        },
    }


THRESHOLD_RULE = {"type": "threshold", "threshold": 0.3, "max_per_slot": 2}


def test_random_forest_risks_come_from_the_decided_model(app_module, monkeypatch, tmp_path) -> None:
    every, decided = tmp_path / "every.csv", tmp_path / "decided.csv"
    frame = pd.DataFrame({"AppointmentID": [7, 8], "y": [0, 1]})
    frame[["ScheduledDay", "AppointmentDay"]] = "2016-01-04"
    frame[app_module.RISK_COLUMNS] = 0.5
    frame.to_csv(every, index=False)
    monkeypatch.setattr(app_module, "RISKS", every)
    monkeypatch.setattr(app_module, "DECIDED_RISKS", decided)
    monkeypatch.setattr(app_module, "_pool", None)

    with pytest.raises(SystemExit, match="Run ml/apply_decisions.py first"):
        app_module.pool()
    pd.DataFrame({"AppointmentID": [8], "p": [0.2]}).to_csv(decided, index=False)
    with pytest.raises(SystemExit, match="does not cover every appointment"):
        app_module.pool()
    pd.DataFrame({"AppointmentID": [8, 7], "p": [0.2, 0.1]}).to_csv(decided, index=False)
    assert app_module.pool()["p"].tolist() == [0.1, 0.2]
    assert app_module.pool()["p_lr"].tolist() == [0.5, 0.5]


def test_the_screen_starts_with_the_risk_files_of_the_repository(app_module, monkeypatch) -> None:
    monkeypatch.setattr(app_module, "_pool", None)

    data = app_module.pool()

    assert (len(data), data["AppointmentDay"].nunique()) == (110_521, 27)
    assert data[app_module.RISK_COLUMNS].apply(lambda risk: risk.between(0, 1)).all(axis=None)


def test_prediction_stats_summarise_every_source(app_module, data) -> None:
    day = data[data["AppointmentDay"] == DAY]

    result = app_module.prediction_stats([DAY], "p_lr")

    assert set(result["sources"]) == set(app_module.SOURCES)
    for key, (column, _) in app_module.SOURCES.items():
        source = result["sources"][key]
        assert source["n"] == len(day)
        assert source["observed"] == day["y"].sum()
        assert source["mean"] == pytest.approx(day[column].mean())
        assert source["sd"] == pytest.approx(day[column].std(ddof=1))
        assert source["auc"] == pytest.approx(roc_auc_score(day["y"], day[column]))
        assert source["diff_mean"] == pytest.approx(day["y"].mean() - day[column].mean())
        assert source["diff_se"] == pytest.approx((day["y"] - day[column]).sem())
    assert result["days"] == 1
    assert result["observed_se"] == pytest.approx(day["y"].sem())
    assert result["critical"][95] == pytest.approx(stats.norm.ppf(0.975))
    assert len(result["bins"]) == 41
    assert sum(result["hist_show"]) == (day["y"] == 0).sum()
    assert sum(result["hist_noshow"]) == (day["y"] == 1).sum()
    means = day.groupby("y")["p_lr"].mean()
    assert (result["mean_show"], result["mean_noshow"]) == pytest.approx((means[0], means[1]))
    percentiles = result["percentiles"]
    assert len(percentiles) == 401
    assert percentiles == sorted(percentiles)
    assert percentiles[0] == pytest.approx(day["p_lr"].min())
    assert percentiles[-1] == pytest.approx(day["p_lr"].max())


def test_prediction_stats_of_several_days_treat_the_days_as_clusters(app_module, data) -> None:
    result = app_module.prediction_stats([DAY, SINGLE_DAY], "p")

    assert result["days"] == 2
    source = result["sources"]["rf"]
    err = data["y"] - data["p"]
    assert source["diff_se"] != pytest.approx(err.sem())
    assert list(result["critical"]) == list(app_module.interpret.CONFIDENCE)
    for confidence, critical in result["critical"].items():
        assert critical == pytest.approx(stats.t.ppf(0.5 + confidence / 200, 1))
        # the statistics tab shows the same interval in percentage points
        overall = app_module.calibration_stats("p", level=confidence / 100)["overall"]
        half = critical * source["diff_se"]
        assert 100 * (source["diff_mean"] - half) == pytest.approx(overall["lo"])
        assert 100 * (source["diff_mean"] + half) == pytest.approx(overall["hi"])
    residual = data["y"] - data["y"].mean()
    by_day = residual.groupby(data["AppointmentDay"]).sum()
    assert result["observed_se"] == pytest.approx(np.sqrt(2 * (by_day**2).sum()) / len(data))


def test_prediction_stats_of_one_appointment_have_no_spread(app_module, data) -> None:
    source = app_module.prediction_stats([SINGLE_DAY], "p")["sources"]["rf"]

    assert source["n"] == 1
    assert source["sd"] == 0.0
    assert source["diff_se"] == 0.0
    assert source["auc"] is None


def test_calibration_intervals_are_t_intervals_and_skip_days_without_spread(
    app_module, data
) -> None:
    result = app_module.calibration_stats("p")

    err = (data["y"] - data["p"]) * 100
    day = err[data["AppointmentDay"] == DAY]
    first, single = result["days"]
    half = stats.t.ppf(0.975, len(day) - 1) * day.std(ddof=1) / np.sqrt(len(day))
    assert first["n"] == 60
    assert first["mean"] == pytest.approx(day.mean())
    assert (first["lo"], first["hi"]) == pytest.approx((day.mean() - half, day.mean() + half))
    assert single["n"] == 1
    assert "lo" not in single and "hi" not in single  # one appointment: no interval is invented

    overall = result["overall"]
    resid = (err - err.mean()).groupby(data["AppointmentDay"]).sum()
    se = np.sqrt(2 / 1 * (resid**2).sum()) / len(err)
    assert overall["n"] == 61 and overall["days"] == 2 and overall["df"] == 1
    assert overall["mean"] == pytest.approx(err.mean())
    assert overall["hi"] - overall["mean"] == pytest.approx(stats.t.ppf(0.975, 1) * se)


def test_calibration_level_widens_the_interval_and_rejects_other_levels(
    app_module, data, monkeypatch
) -> None:
    monkeypatch.setattr(app_module, "_calibration", {})
    widths = {}
    for level in ("0.90", "0.95", "0.99"):
        status, body = app_module.calibration_response(level)
        assert status == 200 and body["level"] == pytest.approx(float(level))
        day = body["days"][0]
        widths[level] = day["hi"] - day["lo"]
        assert day["hi"] - day["mean"] == pytest.approx(
            stats.t.ppf(1 - (1 - float(level)) / 2, day["df"]) * day["se"]
        )
        texts = body["interpretation"]
        assert (
            texts["all"][0].startswith("2 günün toplamında") and f"%{level[2:]}" in texts["all"][0]
        )
        assert list(texts["days"]) == ["2016-01-04"]  # the other day has no interval
        assert isinstance(texts["control"], list)
    assert widths["0.90"] < widths["0.95"] < widths["0.99"]
    assert app_module.calibration_response("0.80")[0] == 400


def test_calibration_check_groups_wilson_intervals_and_verdict(
    app_module, data, monkeypatch
) -> None:
    result = app_module.calibration_check("p", groups=4)

    groups = result["groups"]
    assert [g["n"] for g in groups] == [16, 15, 15, 15]  # 61 appointments in equal-sized groups
    order = np.argsort(data["p"].to_numpy(), kind="stable")
    first = data.iloc[order[:16]]
    assert groups[0]["predicted"] == pytest.approx(first["p"].mean())
    assert groups[0]["observed"] == pytest.approx(first["y"].mean())
    assert groups[0]["lo"] <= groups[0]["observed"] <= groups[0]["hi"]
    ece = sum(g["n"] * abs(g["observed"] - g["predicted"]) for g in groups) / len(data) * 100
    assert result["ece"] == pytest.approx(ece)

    # the verdict follows the limits: ECE above the urgent limit is urgent whatever the slope
    monkeypatch.setattr(app_module, "CALIBRATION_ECE_URGENT", ece - 1e-6)
    monkeypatch.setattr(app_module, "CALIBRATION_ECE_OK", ece - 2e-6)
    assert app_module.calibration_check("p", groups=4)["verdict"] == "urgent"
    monkeypatch.setattr(app_module, "CALIBRATION_ECE_URGENT", ece + 2.0)
    monkeypatch.setattr(app_module, "CALIBRATION_ECE_OK", ece + 1.0)
    monkeypatch.setattr(app_module, "CALIBRATION_SLOPE_RANGE", (-1e9, 1e9))
    assert app_module.calibration_check("p", groups=4)["verdict"] == "ok"
    assert app_module.calibration_check_response("r4")[0] == 400


def test_calibration_check_interprets_both_models(app_module, data, monkeypatch) -> None:
    monkeypatch.setattr(app_module, "_calibration_check", {})
    checks = {key: app_module.calibration_check_response(key)[1] for key in ("lr", "rf")}

    errors = {key: check["ece"] for key, check in checks.items()}
    for check in checks.values():
        text = app_module.interpret.calibration(check, errors, app_module.decisions())
        assert check["interpretation"] == text
    assert checks["rf"]["interpretation"][:2] != checks["lr"]["interpretation"][:2]
    json.dumps(checks)  # the screen receives them as JSON


def test_control_chart_has_binomial_and_laney_limits(app_module, data) -> None:
    result = app_module.control_chart()

    p_bar = data["y"].sum() / len(data)
    first, single = result["days"]
    assert result["p_bar"] == pytest.approx(p_bar)
    assert first["n"] == 60 and single["n"] == 1
    sigma = np.sqrt(p_bar * (1 - p_bar) / 60)
    assert first["p_ucl"] == pytest.approx(min(1.0, p_bar + 3 * sigma))
    assert first["p_lcl"] == pytest.approx(max(0.0, p_bar - 3 * sigma))
    sigma_z = abs(first["z"] - single["z"]) / 1.128  # one moving range with two days
    assert result["sigma_z"] == pytest.approx(sigma_z)
    assert first["laney_ucl"] == pytest.approx(min(1.0, p_bar + 3 * sigma * sigma_z))
    assert not first["run8"]


def test_run_returns_the_statistics_of_the_chosen_day(app_module, data) -> None:
    result = app_module.run(replication_config(THRESHOLD_RULE))

    assert result["stats"]["sources"]["rf"]["n"] == 60
    assert sum(result["stats"]["hist_show"]) + sum(result["stats"]["hist_noshow"]) == 60


def test_run_reports_the_slot_shifts_of_every_room(app_module, data) -> None:
    result = app_module.run(replication_config(THRESHOLD_RULE))

    assert len(result["room_shifts"]) == result["rule"]["sessions"] == 2
    for policy in ("baseline", "rule"):
        shifts = [m for room in result["room_shifts"].values() for m in room[policy].values()]
        assert result[policy]["shifted_slots"] == sum(m > 0 for m in shifts) > 0
        assert result[policy]["slot_shift_mean"] == pytest.approx(np.mean(shifts))
        assert result[policy]["slot_shift_max"] == max(shifts)
    json.dumps(result)  # the screen receives this as JSON


def test_run_interprets_its_own_numbers(app_module, data) -> None:
    result = app_module.run(replication_config(THRESHOLD_RULE))
    text = result["interpretation"]
    gain = result["rule"]["seen"] - result["baseline"]["seen"]

    assert gain > 0
    assert text["result"][1].startswith(f"Kuralla o gün {gain} hasta daha görüldü")
    assert text["details"] and text["setup"] and text["days"] == []
    assert text["risk"].keys() == text["statistics"].keys() == {99, 95, 90, 80}
    assert result["rule"]["extra_booked"] == result["rule"]["ob_slots"]

    every_day = app_module.run({**replication_config(THRESHOLD_RULE), "day": "all"})
    assert every_day["interpretation"]["days"][0].startswith("2 günün 1 tanesinde")


def test_run_interprets_every_room_of_a_single_day(app_module, data, monkeypatch) -> None:
    numbers = []
    rooms_of = app_module.room_days
    monkeypatch.setattr(app_module, "room_days", lambda *a: numbers.extend(rooms_of(*a)) or numbers)
    result = app_module.run(replication_config(THRESHOLD_RULE))
    rooms = result["interpretation"]["rooms"]

    assert len(rooms) == len(numbers) == result["rule"]["sessions"] == 2
    for plan in ("rule", "baseline"):
        for key in ("seen", "noslot", "extra_booked", "extra_seen", "extra_filled"):
            assert sum(room[plan][key] for room in numbers) == result[plan][key]
        waits = [wait for room in numbers for wait in room[plan]["waits"]]
        assert np.mean(waits) == pytest.approx(result[plan]["wait"], abs=0.1)
        assert sum(room[plan]["idle"] for room in numbers) / 60 == pytest.approx(
            result[plan]["idle_h"], abs=0.05
        )
        assert sum(room[plan]["overtime"] for room in numbers) / 60 == pytest.approx(
            result[plan]["ot_h"], abs=0.01
        )
    first, second = rooms
    seen, before = numbers[0]["rule"]["seen"], numbers[0]["baseline"]["seen"]
    assert seen > before
    assert f"kuralla {seen} hasta görüldü, kuralsız {before} hasta görülürdü" in first["rule"][1]
    assert f"kuralsız {before} hasta görüldü, kuralla {seen} hasta" in first["baseline"][1]
    # ten appointments in the second room: everyone has a place
    seen = numbers[1]["rule"]["seen"]
    assert second["rule"][1:3] == [
        f"Bu odada kuralla da kuralsız da {seen} hasta görüldü.",
        "Bu odada ek randevu yok, çünkü herkese yer vardı.",
    ]
    every_day = app_module.run({**replication_config(THRESHOLD_RULE), "day": "all"})
    assert "rooms" not in every_day["interpretation"]


def test_rooms_follow_their_own_template_reasons_and_event(app_module, data, monkeypatch) -> None:
    event = {
        "event_id": "SIM-TEST-002",
        "date": "2016-01-04",
        "kind": "life_threatening",
        "time": "08:16",
        "arrival": 16.0,
        "duration": 5.0,
        "session_index": 0,
        "synthetic": True,
    }
    monkeypatch.setattr(app_module, "emergency_for_date", lambda _: event)
    config = replication_config(THRESHOLD_RULE)
    # extra bookings only in the slot before lunch, where the slot rules forbid them
    config["template"] = {"n_slots": 30, "slot_min": 13, "zone_start": 18, "zone_end": 18}
    first, second = app_module.run(config)["interpretation"]["rooms"]

    assert (
        "Bu odada ek randevu yok, çünkü slot kuralları ya da şablon ikinci hastaya izin vermedi."
        in first["rule"]
    )
    for plan, close in (("rule", "(15:30)"), ("baseline", "(17:00)")):
        assert sum(close in line for line in first[plan]) == 1
        assert first[plan][-1].startswith("Saat 08:16")
        assert not any("acil" in line for line in second[plan])


def test_room_numbers_come_from_the_rounded_records(app_module) -> None:
    cfg = app_module.session_config({})

    def record(slot, ready=None, start=None, end=None, extra=0, parts=()) -> list:
        """Record with the plan under test in the columns of the rule."""
        row = [0] * 29
        row[13:18], row[18:23] = [-1, None, None, None, 0], [slot, ready, start, end, extra]
        row[23], row[24] = [], list(parts)
        return row

    rows = [
        record(0, 0.0, 0.2, 16.0, parts=[[0.2, 16.0]]),
        record(0, 0.0, 21.0, 30.0, extra=1, parts=[[21.0, 30.0]]),
        record(5),  # did not come: the extra patient fills the place
        record(5, 60.0, 60.0, 70.0, extra=1, parts=[[60.0, 70.0]]),
        record(6, extra=1),
        record(19, 228.0, 236.0, 246.5, parts=[[236.0, 246.5]]),
        record(18, 231.1, 246.5, 250.4, parts=[[246.5, 250.4]]),
        record(39, 528.0, 535.0, 545.3, parts=[[535.0, 545.3]]),
        record(-1),
    ]
    event = {"start": 16.0, "end": 21.0}
    day = app_module.room_numbers(rows, "rule", cfg, event)

    assert day == {
        "seen": 6,
        "noslot": 1,
        "waits": [0.2, 21.0, 0.0, 8.0, 15.4, 7.0],
        "extra_booked": 3,
        "extra_seen": 2,
        "extra_filled": 1,
        "idle": 431.2,  # open for 250.4 + 240 minutes, in use for 59.2
        "overtime": 5.3,
        "close": 540.0,
        "lunch": (240.0, 250.4, 300.0),
        "emergency": event,
    }
    nobody = app_module.room_numbers(rows, "baseline", cfg, None)
    assert (nobody["seen"], nobody["noslot"], nobody["waits"]) == (0, 9, [])
    assert (nobody["idle"], nobody["overtime"], nobody["lunch"]) == (480, 0, (240.0, 240.0, 300.0))
    # the morning lasts until the end of the break: no break, and its time counts as work
    long = [record(19, 228.0, 239.0, 310.0, parts=[[239.0, 310.0]])]
    day = app_module.room_numbers(long, "rule", cfg, None)
    assert (day["idle"], day["lunch"]) == (469.0, (240.0, 300.0, 300.0))
    half = app_module.session_config({"template": {"n_slots": 20, "slot_min": 12}})
    assert app_module.room_numbers(rows[:2], "rule", half, None)["lunch"] is None


def test_session_counts_long_waits_and_the_outcome_of_extra_bookings(app_module) -> None:
    cfg = app_module.session_config({})
    assert cfg.wait_limit_min == 60
    cfg = dataclasses.replace(cfg, wait_limit_min=30)
    plan = [[] for _ in range(cfg.n_slots)]
    plan[0] = [0, 1]  # the first patient misses: the second one fills the place
    plan[2] = [2, 3]  # both come
    plan[19] = [4, 5]  # both arrive at 12:00 and wait for 13:00
    plan[21] = [6, 7]  # the extra patient misses
    plan[30] = [8, 9, 10, 11, 12]  # a queue: 0, 10, 20, 30 and 40 minutes
    shows = np.ones(13, dtype=bool)
    shows[[0, 7]] = False
    late = np.zeros(13)
    late[[4, 5]] = 12.0
    draws = Draws(np.zeros(13), shows, late, np.full(13, 10.0))
    session = app_module.simulate_session(
        cfg, app_module.fixed_interval(), draws, detail=True, booked_slots=plan
    )

    counts = app_module.session_counts(session, cfg)

    assert counts == {
        "long_waits": 3,
        "long_waits_noon": 2,
        "extra_booked": 8,
        "extra_seen": 7,
        "extra_filled": 1,
        "extra_morning": 3,
    }
    json.dumps(counts)  # the screen receives them as JSON


def test_empty_slot_beyond_the_last_one_is_no_part_of_the_setting(app_module) -> None:
    def buffer(slot: int) -> int:
        cfg = {"template": {"n_slots": 20, "buffer": slot}}
        return app_module.run_setting(cfg, app_module.session_config(cfg))["buffer"]

    assert (buffer(20), buffer(21)) == (20, 0)


def test_replication_sessions_are_reproducible(app_module, data) -> None:
    cfg = replication_config(THRESHOLD_RULE, n_slots=16)

    first = app_module.replication_sessions(cfg, 5, seed=11)
    again = app_module.replication_sessions(cfg, 5, seed=11)
    other = app_module.replication_sessions(cfg, 5, seed=12)

    assert first.shape == (5, 2 * len(app_module.SESSION_KPIS))
    assert list(first["base"].columns) == app_module.SESSION_KPIS
    pd.testing.assert_frame_equal(first, again)
    assert not first.equals(other)


def test_replication_without_a_rule_repeats_the_baseline(app_module, data) -> None:
    # Both policies see the same sessions (common random numbers), so no rule changes nothing
    result = app_module.replication_sessions(replication_config({"type": "none"}), 4, seed=11)

    pd.testing.assert_frame_equal(result["base"], result["rule"])


def test_a_session_takes_its_patients_from_one_date(app_module, data, monkeypatch) -> None:
    sessions = []

    def record(cfg, policy, draws, layout) -> dict:
        sessions.append((cfg.requests, *np.unique(draws.risk)))
        return dict.fromkeys(app_module.REP_METRICS, 0.0)

    monkeypatch.setattr(app_module, "simulate_session", record)
    data["p"] = data["AppointmentDay"].dt.day  # the risk tells the date

    cfg = {**replication_config(THRESHOLD_RULE), "day": "all"}
    app_module.replication_sessions(cfg, 1000, seed=1)

    assert set(sessions) == {(50, 4), (1, 5)}
    # dates are weighted by their appointments: 60 and 1
    assert sessions.count((1, 5)) / len(sessions) == pytest.approx(1 / 61, abs=0.01)


def test_rule_effect_needs_a_booking_request(app_module, data) -> None:
    cfg = replication_config(THRESHOLD_RULE)
    cfg["session"] = {**cfg["session"], "requests": 0}

    with pytest.raises(app_module.ScreenError):
        app_module.rule_effect(cfg)


@pytest.fixture
def rounding_noise(app_module, monkeypatch) -> None:
    """Every session has the same KPIs apart from rounding noise."""
    noise = iter(np.random.default_rng(0).uniform(-1e-13, 1e-13, 1000))
    monkeypatch.setattr(
        app_module,
        "simulate_session",
        lambda *args, **kwargs: dict.fromkeys(app_module.REP_METRICS, 0.1 + next(noise)),
    )


def test_rule_effect_ignores_rounding_noise(app_module, data, rounding_noise) -> None:
    result = app_module.rule_effect(replication_config(THRESHOLD_RULE), reps=20)

    for metric in result["metrics"].values():
        assert metric["threshold"]["diff"] == {"mean": 0.0, "lo": 0.0, "hi": 0.0}
        assert not any(metric["none"]["density"])
    assert result["interpretation"][0] == "Bu ayarda eşik kuralı hiçbir ölçütü değiştirmiyor."


def test_rule_effect_pairs_each_rule_with_the_same_baseline(app_module, data, monkeypatch) -> None:
    monkeypatch.setattr(app_module, "_effect_cache", {})
    rule = {"type": "threshold", "threshold": 0.3, "r": 0.5, "max_per_slot": 2}
    cfg = replication_config(rule)
    result = app_module.rule_effect(cfg, reps=20, grid_points=40)

    assert result["selected"] == "threshold" and result["reps"] == 20
    seed = cfg["session"]["seed"] + 20261016
    for kind in ("threshold", "cost", "ev"):
        res = app_module.replication_sessions({**cfg, "rule": {**rule, "type": kind}}, 20, seed)
        for k in app_module.EFFECT_METRICS:
            series = result["metrics"][k]
            assert series["none"]["mean"] == pytest.approx(res["base"][k].mean())
            d = (res["rule"][k] - res["base"][k]).to_numpy()
            assert series[kind]["diff"]["mean"] == pytest.approx(d.mean())
            if d.std() > 0:
                half = stats.t.ppf(0.975, 19) * d.std(ddof=1) / np.sqrt(20)
                assert series[kind]["diff"]["hi"] == pytest.approx(d.mean() + half)
            assert len(series[kind]["density"]) == 40
            assert min(series[kind]["density"]) >= 0
    assert result["metrics"]["mean_wait"]["grid"][0] == 0.0  # waits cannot be negative
    gain = f"{result['metrics']['seen']['threshold']['diff']['mean']:.1f}".replace(".", ",")
    assert any(f"eşik +{gain}" in line for line in result["interpretation"])
    json.dumps(result)  # the screen receives this as JSON


@pytest.mark.parametrize("gamma", [0.01, 0.5])
def test_replication_test_rejects_other_targets(app_module, gamma) -> None:
    with pytest.raises(app_module.ScreenError):
        app_module.start_replication({"cfg": {}, "gamma": gamma})


def test_waits_above_the_limit_are_totals_and_a_share_of_all_patients(app_module) -> None:
    sessions = pd.DataFrame(0.0, index=range(4), columns=app_module.SESSION_KPIS)
    sessions["seen"] = [10, 20, 30, 20]
    sessions["long_waits"] = [0, 1, 3, 0]
    sessions["long_waits_noon"] = [0, 1, 0, 0]

    columns = app_module.pass_columns(sessions)

    assert list(columns) == list(app_module.REP_METRICS)
    assert columns["long_waits"].mean() == 4
    assert columns["long_waits_noon"].mean() == 1
    assert columns["long_share"].mean() == pytest.approx(5)  # 4 of 80 patients, in percent
    # error of the ratio: residuals long - 0.05 seen, summed to -0.5 and 0.5 on the two days
    error = app_module.clustered_se([0, 0, 1, 1], columns["long_share"].to_numpy())
    assert error == pytest.approx(100 * np.sqrt(2 * (0.5**2 + 0.5**2)) / 80)


def test_full_data_pass_uses_every_record_once_per_pass(app_module, data) -> None:
    cfg = replication_config(THRESHOLD_RULE, 16)

    first = app_module.full_data_pass(cfg, 7, 0)
    again = app_module.full_data_pass(cfg, 7, 0)
    other = app_module.full_data_pass(cfg, 7, 1)

    # 60 records on DAY -> sessions of 50 and 10; 1 record on SINGLE_DAY -> one session
    assert first[:, 0].tolist() == [0, 0, 1]
    np.testing.assert_array_equal(first, again)
    assert not np.array_equal(first, other)


def test_full_data_pass_ignores_rounding_noise(app_module, data, rounding_noise) -> None:
    result = app_module.full_data_pass(replication_config(THRESHOLD_RULE), 7, 0)

    assert not result[:, 1 : 1 + len(app_module.REP_METRICS)].any()


def test_replication_plan_follows_the_pass_count_formula(app_module) -> None:
    keys = list(app_module.REP_METRICS)
    rng = np.random.default_rng(4)
    day = np.repeat(np.arange(6), 5)
    pilot = []
    for _ in range(5):
        diffs = rng.normal(2.0, 1.0, (len(day), len(keys)))
        pilot.append(np.column_stack([day, diffs, np.zeros_like(diffs)]))

    plan = app_module.replication_plan(pilot, gamma=0.10, alpha_used=0.05)

    t = stats.t.ppf(0.975, 4)
    avg = np.mean(pilot, axis=0)
    for i, row in enumerate(plan["metrics"]):
        s_sim = np.std([p[:, 1 + i].mean() for p in pilot], ddof=1)
        u = pd.Series(avg[:, 1 + i] - avg[:, 1 + i].mean()).groupby(day).sum()
        h = stats.t.ppf(0.975, 5) * np.sqrt(6 / 5 * (u**2).sum()) / len(day)
        assert row["s_sim"] == pytest.approx(s_sim)
        assert row["h_data"] == pytest.approx(h)
        assert row["need_R"] == max(1, int(np.ceil((t * s_sim / (0.10 * h)) ** 2)))
    primary = [r["need_R"] for r in plan["metrics"] if r["primary"]]
    assert plan["R"] == min(max(5, *primary), app_module.REP_PASS_MAX)
    # the other KPIs do not change the number of passes, however noisy they are
    others = [1 + i for i, key in enumerate(keys) if key not in app_module.REP_PRIMARY]
    for one_pass in pilot:
        one_pass[:, others] += rng.normal(0.0, 50.0)
    noisy = app_module.replication_plan(pilot, gamma=0.10, alpha_used=0.05)
    assert noisy["need_R"] == plan["need_R"]
    assert max(row["need_R"] for row in noisy["metrics"]) > plan["need_R"]


def wait_for(app_module, job: int) -> dict:
    deadline = time.time() + 60
    while time.time() < deadline:
        code, body = app_module.replication_status(job)
        assert code == 200
        if body["state"] != "running":
            return body
        time.sleep(0.05)
    raise AssertionError("replication test did not finish")


def test_replication_test_runs_pilot_then_the_computed_passes(
    app_module, data, monkeypatch
) -> None:
    # worker processes would not see the test data
    monkeypatch.setattr(app_module, "REP_WORKERS", 1)
    monkeypatch.setattr(app_module, "REP_PASS_MAX", 8)
    body = {"cfg": replication_config(THRESHOLD_RULE, 16), "gamma": 0.10, "bonferroni": True}

    job = app_module.start_replication(body)["job"]
    status = wait_for(app_module, job)

    assert status["state"] == "done", status.get("error")
    result = status["result"]
    assert result["R"] == result["plan"]["R"] == status["done"]
    assert 5 <= result["R"] <= 8
    assert result["G"] == 2 and result["sessions"] == 3
    assert result["alpha_used"] == pytest.approx(0.05 / 3)
    # the band of the charts has the level of the test and ends at the noise of the table
    quantiles = [stats.t.ppf(1 - 0.05 / 6, df) for df in range(1, result["R"])]
    assert result["t_passes"] == pytest.approx(quantiles)
    assert result["t_passes"][-1] == pytest.approx(result["t_mc"])
    for m in result["metrics"]:
        assert len(m["passes"]) == result["R"]
        assert m["lo"] <= m["diff"] <= m["hi"]
    labels = {m["key"]: m["label"] for m in result["metrics"] if not m["primary"]}
    assert labels["long_waits"] == "60 dk'dan uzun bekleyen hasta (2 günde)"
    assert {"max_wait", "long_share", "long_waits_noon"} < set(labels)
    text = app_module.interpret.replication(result, app_module.decisions())
    assert result["interpretation"] == text
    assert "cancel" not in status
    assert app_module.replication_status(job + 1)[0] == 404


def run_noisy_test(
    app_module, monkeypatch, pilot_noise: float, later_noise: float, workers: int = 1, **limits: int
) -> dict:
    """Result of a replication test whose simulation noise changes after the pilot passes."""

    def one_pass(cfg, seed, index, progress=None, cancel=None) -> np.ndarray:
        day = np.repeat(np.arange(3), 2)
        noise = (pilot_noise if index < app_module.REP_PILOT else later_noise) * (-1) ** index
        diffs = np.repeat((day + noise)[:, None], len(app_module.REP_METRICS), axis=1)
        return np.column_stack([day, diffs, np.zeros_like(diffs)])

    monkeypatch.setattr(app_module, "full_data_pass", one_pass)
    monkeypatch.setattr(app_module, "REP_WORKERS", workers)
    # threads see the replaced pass, worker processes would not
    monkeypatch.setattr("concurrent.futures.ProcessPoolExecutor", ThreadPoolExecutor)
    for name, value in limits.items():
        monkeypatch.setattr(app_module, name, value)

    job = app_module.start_replication({"cfg": replication_config(THRESHOLD_RULE)})["job"]
    status = wait_for(app_module, job)

    assert status["state"] == "done", status.get("error")
    assert status["R"] == status["done"] == status["result"]["R"]
    return status["result"]


@pytest.mark.parametrize("workers", [1, 3])
def test_replication_test_adds_passes_until_the_criterion_is_met(
    app_module, data, monkeypatch, workers
) -> None:
    result = run_noisy_test(
        app_module, monkeypatch, pilot_noise=0.3, later_noise=1.0, workers=workers
    )

    assert app_module.REP_PILOT < result["plan"]["R"] < result["R"]
    assert result["criterion_met"] is True
    text = f"tur sayısı {result['plan']['R']} yerine {result['R']} oldu."
    assert any(text in line for line in result["interpretation"])


def test_replication_test_calculates_a_long_plan_again_on_the_way(
    app_module, data, monkeypatch
) -> None:
    result = run_noisy_test(app_module, monkeypatch, pilot_noise=2.0, later_noise=0.3, REP_CHECK=20)

    assert 20 <= result["R"] < result["plan"]["R"]
    assert result["criterion_met"] is True


def test_replication_test_ends_at_the_pass_limit(app_module, data, monkeypatch) -> None:
    result = run_noisy_test(
        app_module, monkeypatch, pilot_noise=0.3, later_noise=5.0, REP_PASS_MAX=12
    )

    assert result["R"] == 12
    assert result["criterion_met"] is False


def test_replication_test_of_a_rule_that_changes_nothing_reaches_the_screen(
    app_module, data, monkeypatch
) -> None:
    monkeypatch.setattr(app_module, "REP_WORKERS", 1)

    job = app_module.start_replication({"cfg": replication_config({"type": "none"})})["job"]
    status = wait_for(app_module, job)

    json.dumps(status)  # the screen receives this as JSON
    result = status["result"]
    assert result["R"] == app_module.REP_PILOT
    assert result["criterion_met"] is True
    assert all(m["ok"] is True and m["diff"] == m["half"] == 0 for m in result["metrics"])
    assert result["interpretation"] == ["Kural seçili değil, bu yüzden bütün farklar sıfır."]


def test_replication_answer_reports_an_unexpected_error(app_module, monkeypatch) -> None:
    monkeypatch.setattr(app_module, "_rep_jobs", {1: {"state": "done", "result": object()}})
    server = app_module.ThreadingHTTPServer(("127.0.0.1", 0), app_module.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    connection = HTTPConnection("127.0.0.1", server.server_port, timeout=10)
    try:
        connection.request("GET", "/api/replication?job=1")
        response = connection.getresponse()
        error = json.loads(response.read())["error"]
    finally:
        connection.close()
        server.shutdown()
        server.server_close()

    assert response.status == 500
    assert error.startswith("Beklenmeyen bir hata oluştu (TypeError")


def test_replication_test_can_be_stopped(app_module, data, monkeypatch) -> None:
    monkeypatch.setattr(app_module, "REP_WORKERS", 1)
    body = {"cfg": replication_config(THRESHOLD_RULE, 16)}

    job = app_module.start_replication(body)["job"]
    app_module._rep_jobs[job]["cancel"] = True
    status = wait_for(app_module, job)

    assert status["state"] == "error"
    assert status["error"] == "Test durduruldu."


def test_closing_the_window_stops_the_replication_test(app_module, data, monkeypatch) -> None:
    closed_window = SimpleNamespace(wait=lambda: None, poll=lambda: 0)
    monkeypatch.setattr(app_module, "open_window", lambda url: (closed_window, None))
    monkeypatch.setattr(app_module, "_rep_jobs", {1: {"state": "running"}})
    monkeypatch.setattr("sys.argv", ["app.py", "--port", "0"])

    app_module.main()

    assert app_module._rep_jobs[1]["cancel"] is True
