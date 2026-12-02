import importlib
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from overbooking_service.kpi import SlotLoad, compute_kpis

SIMULATION = Path(__file__).resolve().parents[2] / "simulation"
SERVICE_MINUTES = 7.5
DAY_START = datetime(2026, 1, 5, 8, 0)


@pytest.mark.parametrize("threshold", [1.0, 0.30, 0.0])
def test_kpi_screen_matches_the_simulation_with_the_same_assumptions(
    threshold: float, monkeypatch: pytest.MonkeyPatch
):
    """With patients on time and fixed consultations the replay and the SimPy model agree."""
    pytest.importorskip("simpy")
    # The simulation scripts import each other as top-level modules
    monkeypatch.syspath_prepend(str(SIMULATION))
    cs = importlib.import_module("clinic_sim")

    cfg = cs.SessionConfig()
    policy = cs.threshold_rule(threshold, max_per_slot=2, daily_limit=4)
    for rep in range(30):
        draws = cs.draw_session(cfg, np.random.default_rng([2026, rep]), None)
        draws = replace(
            draws,
            arrival_offset=np.zeros_like(draws.arrival_offset),
            service=np.full_like(draws.service, SERVICE_MINUTES),
        )
        plan, _ = cs.book(cfg, policy, draws)
        sim = cs.simulate_session(cfg, policy, draws, booked_slots=plan)
        loads = [
            SlotLoad(
                DAY_START + timedelta(minutes=slot * cfg.slot_min),
                DAY_START + timedelta(minutes=(slot + 1) * cfg.slot_min),
                len(patients),
                sum(bool(draws.shows[i]) for i in patients),
            )
            for slot, patients in enumerate(plan)
        ]
        kpis = compute_kpis(loads, SERVICE_MINUTES)
        assert kpis.patients_seen == sim["seen"]
        assert kpis.overbooked_slots == sim["overbooked_slots"]
        assert kpis.mean_wait_minutes == pytest.approx(sim["mean_wait"])
        assert kpis.idle_minutes == pytest.approx(sim["idle"])
        assert kpis.overtime_minutes == pytest.approx(sim["overtime"])
        assert kpis.utilization == pytest.approx(sim["utilization"])
