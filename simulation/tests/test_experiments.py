from __future__ import annotations

import importlib
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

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


def test_waiting_times_come_from_the_decided_layout(ex, decisions, monkeypatch, tmp_path) -> None:
    wait_distribution = importlib.import_module("wait_distribution")
    risks = tmp_path / "risks.csv"
    POOL.to_csv(risks, index=False)
    layouts = set()
    simulate_session = ex.cs.simulate_session

    def record(cfg, policy, draws, **kwargs):
        if can_overbook(policy):
            layouts.add(kwargs.get("layout"))
        return simulate_session(cfg, policy, draws, **kwargs)

    monkeypatch.setattr(ex.cs, "simulate_session", record)
    monkeypatch.setattr(wait_distribution, "REPORT", tmp_path / "report.md")
    monkeypatch.setattr(sys, "argv", ["wait_distribution.py", "--quick", "--risks", str(risks)])
    wait_distribution.main()

    assert layouts == {ex.layout_of(decisions, ex.session_config(decisions))}
