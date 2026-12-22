from __future__ import annotations

import importlib
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy.stats import binomtest

SIMULATION = Path(__file__).resolve().parents[1]
DECISIONS = SIMULATION.parent / "docs" / "decisions.json"
# One likely show and one likely no-show patient
POOL = pd.DataFrame({"p": [0.1, 0.6], "y": [0, 1]})


@pytest.fixture
def ex(monkeypatch):
    # The simulation scripts import each other as top-level modules
    monkeypatch.syspath_prepend(str(SIMULATION))
    return importlib.import_module("experiments")


@pytest.fixture
def waits(ex):
    return importlib.import_module("wait_distribution")


@pytest.fixture
def decisions(ex) -> dict:
    return ex.load_decisions(DECISIONS)


def can_overbook(policy) -> bool:
    """A patient who is sure to miss lets every overbooking rule add a second one."""
    return policy([1.0], 0)


def test_day_constraints_apply_to_every_template(ex, decisions) -> None:
    cfg = replace(ex.session_config(decisions), requests=40)
    draws = ex.cs.Draws(np.ones(40), np.zeros(40, dtype=bool), np.zeros(40), np.full(40, 10.0))
    plan, _ = ex.cs.book(cfg, ex.rule_of(decisions), draws, ex.layout_of(decisions, cfg))
    over = {i for i, patients in enumerate(plan) if len(patients) > 1}
    assert all(i + 1 not in over for i in over)
    assert len(over & set(range(cfg.n_slots - 3, cfg.n_slots))) <= 1
    assert cfg.n_slots - 1 not in over  # four-hour morning ends at noon


@pytest.mark.parametrize(
    "experiment", ["exp_main", "exp_grid", "exp_templates", "exp_sensitivity", "exp_reminder"]
)
def test_every_overbooking_case_obeys_constraints(ex, decisions, monkeypatch, experiment) -> None:
    cases = []
    run_cases = ex.run_cases

    def record(named_cases, *args, **kwargs):
        cases.extend(named_cases.values())
        return run_cases(named_cases, *args, **kwargs)

    monkeypatch.setattr(ex, "run_cases", record)
    getattr(ex, experiment)(ex.session_config(decisions), POOL, 2, decisions)
    for cfg, policy, layout in cases:
        if not can_overbook(policy):
            continue
        cfg = replace(cfg, requests=cfg.n_slots * 2)
        n = cfg.n_requests
        draws = ex.cs.Draws(np.ones(n), np.ones(n, dtype=bool), np.zeros(n), np.full(n, 10.0))
        plan, _ = ex.cs.book(cfg, policy, draws, layout)
        over = {i for i, patients in enumerate(plan) if len(patients) > 1}
        assert all(i + 1 not in over for i in over)
        assert len(over & set(range(cfg.n_slots - 3, cfg.n_slots))) <= 1
        assert not (set(layout.blocked) & over)


def test_waiting_times_come_from_the_decided_layout(
    ex, waits, decisions, monkeypatch, tmp_path
) -> None:
    risks = tmp_path / "risks.csv"
    POOL.to_csv(risks, index=False)
    layouts = set()
    simulate_session = ex.cs.simulate_session

    def record(cfg, policy, draws, **kwargs):
        if can_overbook(policy):
            layouts.add(kwargs.get("layout"))
        return simulate_session(cfg, policy, draws, **kwargs)

    monkeypatch.setattr(ex.cs, "simulate_session", record)
    monkeypatch.setattr(waits, "REPORT", tmp_path / "report.md")
    monkeypatch.setattr(sys, "argv", ["wait_distribution.py", "--quick", "--risks", str(risks)])
    waits.main()

    assert layouts == {ex.layout_of(decisions, ex.session_config(decisions))}
    assert "Left out in this run" in (tmp_path / "report.md").read_text(encoding="utf-8")


def test_limit_checks_count_patients_and_sessions(ex) -> None:
    res = pd.DataFrame(
        {
            "case": ["a"] * 4 + ["b"] * 4,
            "seen": [10] * 8,
            "long_waits": [0, 2, 0, 1, 0, 0, 0, 0],
            "max_wait": [5.0, 70.0, 3.0, 61.0, 1.0, 2.0, 3.0, 4.0],
        }
    )
    a, b = ex.limit_checks(res).to_dict("records")
    exact = binomtest(2, 4).proportion_ci(0.95)
    assert (a["seen"], a["above"], a["longest"], a["share_pct"]) == (40, 3, 70.0, 7.5)
    assert a["sessions_pct"] == 50
    assert (a["ci_low"], a["ci_high"]) == pytest.approx((100 * exact.low, 100 * exact.high))
    assert (b["above"], b["sessions_pct"], b["ci_low"]) == (0, 0, 0)
    assert b["ci_high"] > 0  # none in four sessions does not prove that there are none


def test_needed_sessions_follow_the_sample_size_formula(ex) -> None:
    def table(case: str, diff: float, sd: float) -> pd.DataFrame:
        rows = [{"case": case, "metric": m, "diff": diff, "sd": sd} for m in ex.PRIMARY]
        return pd.DataFrame([*rows, {"case": case, "metric": "overtime", "diff": 0.1, "sd": 99.0}])

    decided = table("decided", -4.0, 4.0)
    tabs = {"large": decided, "small": table("almost nothing", 0.1, 1.0)}
    out = ex.needed_sessions(tabs, {"large": 400, "small": 100}, decided).set_index("experiment")
    # E = 10 % of 4 in both: (1.96 * 4 / 0.4)^2 = 384.2 and (1.96 * 1 / 0.4)^2 = 24.01
    assert out["margin"].tolist() == pytest.approx([0.4, 0.4])
    assert out["needed"].tolist() == [385, 25]
    assert out.loc["large", "half"] == pytest.approx(1.96 * 4 / 20)


def test_experiments_report_the_limit_and_the_sessions(ex, decisions, monkeypatch, tmp_path):
    risks = tmp_path / "risks.csv"
    POOL.to_csv(risks, index=False)
    for name, path in {"REPORT": "report.md", "SUMMARY": "summary.md", "OUT": "csv"}.items():
        monkeypatch.setattr(ex, name, tmp_path / path)
    monkeypatch.setattr(sys, "argv", ["experiments.py", "--quick", "--risks", str(risks)])
    ex.main()

    report = (tmp_path / "report.md").read_text(encoding="utf-8")
    limits = report.split("## 6. ")[1].split("## 7. ")[0]
    assert "waiting limit (60 min)" in limits
    assert f"| {ex.rule_name(decisions)} |" in limits
    assert "| Consultation time 12.5 min |" in limits
    sessions = report.split("## 7. ")[1]
    assert sessions.count("\n| ") == 6  # heading and five experiments
    assert "Too few sessions" in sessions  # a quick run is no result
    summary = (tmp_path / "summary.md").read_text(encoding="utf-8")
    assert re.search(r"limit check:\*\* 0 of \d{3} patients wait longer than 60 min", summary)
    assert "| Longest wait of a session (min) |" in summary


def test_three_thousand_sessions_show_a_share_below_one_in_a_thousand(waits) -> None:
    assert waits.session_bound(0, 2994) > 0.1 > waits.session_bound(0, 2995)
    assert waits.session_bound(3, 3000) > waits.session_bound(0, 3000)


def test_full_days_use_the_settings_of_the_screen(waits, decisions) -> None:
    settings = waits.screen_settings(decisions)
    assert waits.app.session_config(settings) == waits.app.session_config({})
    assert settings["rule"] == {"type": "threshold", "threshold": 0.30, "max_per_slot": 2}


def full_day_pass(waits, long: int, noon: int) -> np.ndarray:
    """Two days with two rooms each and 100 patients per room; the long waits are in one room."""
    keys = waits.app.SESSION_KPIS
    base = pd.DataFrame(0.0, index=range(4), columns=keys).assign(seen=100.0, max_wait=50.0)
    rule = base.assign(seen=110.0)
    base.loc[0, ["long_waits", "long_waits_noon", "max_wait"]] = [noon, noon, 65.0]
    rule.loc[0, ["long_waits", "long_waits_noon", "max_wait"]] = [long, noon, 60.0 + long]
    base, rule = (waits.app.pass_columns(x) for x in (base, rule))
    return np.column_stack([[0, 0, 1, 1], rule - base, base])


def test_full_day_text_gives_number_share_and_cause(waits, decisions) -> None:
    passes = [full_day_pass(waits, long, noon) for long, noon in ((2, 1), (6, 1), (4, 1))]
    plan = waits.app.replication_plan(passes, waits.GAMMA, waits.ALPHA)
    result = waits.app.replication_result(passes, plan, waits.ALPHA)
    text = waits.full_day_text(passes, result, decisions)
    assert "means over **3 passes**" in text
    # 4 of 440 patients on average
    assert "**4.0 of about 440 patients (0.909%)**" in text
    assert "the passes lie between 2 and 6" in text
    assert "The longest wait of all passes is 66.0 min. Without the rule the mean is 1.0." in text
    assert "**Queue:** 3.0 of them" in text
    assert "**Lunch break:** 1.0 of them" in text
    assert "| Patients above 60 min (2 days) | 1.0 | 4.0 | +3.0 [" in text
    assert "98.3% interval" in text


def test_full_day_test_adds_passes_until_the_criterion_is_met(ex, waits, monkeypatch) -> None:
    app, calls = waits.app, []

    def one_pass(cfg, seed, index):
        calls.append((seed, index))
        p = full_day_pass(waits, 2, 1)
        rng = np.random.default_rng(index)
        primary = [1 + list(app.REP_METRICS).index(k) for k in app.REP_PRIMARY]
        # noise between the days and a smaller noise of the pass
        p[:, primary] += np.array([0, 0, 1, 1])[:, None] + 0.03 * rng.standard_normal()
        return p

    monkeypatch.setattr(waits, "ProcessPoolExecutor", ThreadPoolExecutor)
    monkeypatch.setattr(app, "pool", lambda: None)
    monkeypatch.setattr(app, "full_data_pass", one_pass)
    passes, result = waits.full_day_test({})
    assert result["R"] == len(passes) >= app.REP_PILOT
    assert result["criterion_met"]
    assert sorted(calls) == [(ex.SEED, i) for i in range(len(passes))]
