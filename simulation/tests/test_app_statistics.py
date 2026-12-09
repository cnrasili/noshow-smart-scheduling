from __future__ import annotations

import importlib
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy import stats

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


def replication_config(rule: dict, n_slots: int = 32) -> dict:
    return {
        "day": "2016-01-04",
        "risk": "rf",
        "rule": rule,
        "template": {"n_slots": n_slots, "slot_min": 15},
        "session": {
            "requests": 40,
            "service_mean": 7.5,
            "service_cv": 0.5,
            "lateness_sd": 4,
            "seed": 5,
        },
    }


THRESHOLD_RULE = {"type": "threshold", "threshold": 0.3, "max_per_slot": 2, "daily_limit": 8}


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
        assert source["diff_mean"] == pytest.approx(day["y"].mean() - day[column].mean())
        assert source["diff_sd"] == pytest.approx((day["y"] - day[column]).std(ddof=1))
    assert len(result["bins"]) == 41
    assert sum(result["hist_show"]) == (day["y"] == 0).sum()
    assert sum(result["hist_noshow"]) == (day["y"] == 1).sum()
    percentiles = result["percentiles"]
    assert len(percentiles) == 401
    assert percentiles == sorted(percentiles)
    assert percentiles[0] == pytest.approx(day["p_lr"].min())
    assert percentiles[-1] == pytest.approx(day["p_lr"].max())


def test_prediction_stats_of_one_appointment_have_no_spread(app_module, data) -> None:
    source = app_module.prediction_stats([SINGLE_DAY], "p")["sources"]["rf"]

    assert source["n"] == 1
    assert source["sd"] == 0.0
    assert source["diff_sd"] == 0.0


def test_run_returns_the_statistics_of_the_chosen_day(app_module, data) -> None:
    result = app_module.run(replication_config(THRESHOLD_RULE))

    assert result["stats"]["sources"]["rf"]["n"] == 60
    assert sum(result["stats"]["hist_show"]) + sum(result["stats"]["hist_noshow"]) == 60


def test_replication_sessions_are_reproducible(app_module, data) -> None:
    cfg = replication_config(THRESHOLD_RULE, n_slots=16)

    first = app_module.replication_sessions(cfg, 5, seed=11)
    again = app_module.replication_sessions(cfg, 5, seed=11)
    other = app_module.replication_sessions(cfg, 5, seed=12)

    assert first.shape == (5, 2 * len(app_module.REP_METRICS))
    assert list(first["base"].columns) == list(app_module.REP_METRICS)
    pd.testing.assert_frame_equal(first, again)
    assert not first.equals(other)


def test_replication_without_a_rule_repeats_the_baseline(app_module, data) -> None:
    # Both policies see the same sessions (common random numbers), so no rule changes nothing
    result = app_module.replication_sessions(replication_config({"type": "none"}), 4, seed=11)

    pd.testing.assert_frame_equal(result["base"], result["rule"])


def paired_results(app_module, replications: int = 50) -> pd.DataFrame:
    rng = np.random.default_rng(0)
    keys = list(app_module.REP_METRICS)
    base = pd.DataFrame({k: rng.normal(10, 2, replications) for k in keys})
    rule = base + pd.DataFrame({k: rng.normal(1.0, 0.5, replications) for k in keys})
    rule["overtime"] = base["overtime"]  # a KPI the rule leaves unchanged
    return pd.concat({"base": base, "rule": rule}, axis=1)


def test_replication_stats_match_a_paired_t_test(app_module) -> None:
    res = paired_results(app_module)
    replications, gamma = len(res), 0.05

    out = app_module.replication_stats(res, alpha=0.05, gamma=gamma, bonferroni=False)

    t_crit = stats.t.ppf(0.975, replications - 1)
    assert out["t_crit"] == pytest.approx(t_crit)
    rows = {row["key"]: row for row in out["metrics"]}
    for key in app_module.REP_METRICS:
        row, base, rule = rows[key], res["base"][key], res["rule"][key]
        d = (rule - base).to_numpy()
        if key == "overtime":
            assert row["diff"] == 0.0
            assert row["p"] is row["rel"] is row["d_z"] is row["need_R"] is None
            continue
        sd = d.std(ddof=1)
        half = t_crit * sd / np.sqrt(replications)
        assert row["diff"] == pytest.approx(d.mean())
        assert (row["lo"], row["hi"]) == pytest.approx((d.mean() - half, d.mean() + half))
        assert row["p"] == pytest.approx(stats.ttest_rel(rule, base).pvalue)
        assert row["d_z"] == pytest.approx(d.mean() / sd)
        assert row["rel"] == pytest.approx(half / abs(d.mean()))
        assert row["need_R"] == int(np.ceil((t_crit * sd / (gamma * abs(d.mean()))) ** 2))
    primary = [rows[k] for k in app_module.REP_PRIMARY]
    assert out["criterion_met"] == all(row["rel"] <= gamma for row in primary)
    assert out["need_R"] == max(row["need_R"] for row in primary)
    for key in app_module.REP_PRIMARY:
        last = out["trace"][key][-1]
        assert last == pytest.approx([replications, rows[key]["diff"], rows[key]["half"]])


def test_replication_stats_split_alpha_with_bonferroni(app_module) -> None:
    res = paired_results(app_module)

    out = app_module.replication_stats(res, alpha=0.05, gamma=0.05, bonferroni=True)

    assert out["alpha_used"] == pytest.approx(0.05 / len(app_module.REP_PRIMARY))
    assert out["t_crit"] == pytest.approx(stats.t.ppf(1 - 0.05 / 6, len(res) - 1))


@pytest.mark.parametrize("reps", [1, 20001])
def test_replication_test_rejects_a_count_out_of_range(app_module, reps) -> None:
    with pytest.raises(app_module.ScreenError):
        app_module.start_replication({"cfg": {}, "reps": reps})


def wait_for(app_module, job: int) -> dict:
    deadline = time.time() + 60
    while time.time() < deadline:
        code, body = app_module.replication_status(job)
        assert code == 200
        if body["state"] != "running":
            return body
        time.sleep(0.05)
    raise AssertionError("replication test did not finish")


def test_replication_test_runs_in_the_background(app_module, data) -> None:
    body = {"cfg": replication_config(THRESHOLD_RULE, 16), "reps": 30, "bonferroni": True}

    job = app_module.start_replication(body)["job"]
    status = wait_for(app_module, job)

    assert status["state"] == "done"
    assert status["done"] == 30
    assert status["result"]["R"] == 30
    assert "cancel" not in status
    assert app_module.replication_status(job + 1)[0] == 404


def test_replication_test_can_be_stopped(app_module, data) -> None:
    body = {"cfg": replication_config(THRESHOLD_RULE, 16), "reps": 20000}

    job = app_module.start_replication(body)["job"]
    app_module._rep_jobs[job]["cancel"] = True
    status = wait_for(app_module, job)

    assert status["state"] == "error"
    assert status["error"] == "Test durduruldu."
