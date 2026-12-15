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


def test_last_slots_take_no_extra_booking(ex, decisions) -> None:
    cfg = replace(ex.session_config(decisions), requests=40)
    draws = ex.cs.Draws(
        risk=np.ones(40),
        shows=np.zeros(40, dtype=bool),
        arrival_offset=np.zeros(40),
        service=np.full(40, 10.0),
    )

    plan, deferred = ex.cs.book(cfg, ex.rule_of(decisions), draws, ex.layout_of(decisions, cfg))

    assert [len(patients) for patients in plan] == [2] * 17 + [1] * 3
    assert deferred == 3


@pytest.mark.parametrize(
    "experiment", ["exp_main", "exp_grid", "exp_templates", "exp_sensitivity", "exp_reminder"]
)
def test_every_overbooking_case_closes_the_last_slots(
    ex, decisions, monkeypatch, experiment: str
) -> None:
    cases = []
    run_cases = ex.run_cases

    def record(named_cases, *args, **kwargs):
        cases.extend(named_cases.values())
        return run_cases(named_cases, *args, **kwargs)

    monkeypatch.setattr(ex, "run_cases", record)
    getattr(ex, experiment)(ex.session_config(decisions), POOL, 2, decisions)

    overbooking = [(cfg, layout) for cfg, policy, layout in cases if can_overbook(policy)]
    assert overbooking
    for cfg, layout in overbooking:
        assert layout.overbook_slots == frozenset(range(cfg.n_slots - 3))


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
