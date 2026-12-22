from __future__ import annotations

import importlib
from dataclasses import replace
from pathlib import Path

import numpy as np

SIMULATION = Path(__file__).resolve().parents[1]


def test_event_log_prints_a_no_show_at_its_slot_time(monkeypatch, capsys) -> None:
    # The simulation scripts import each other as top-level modules
    monkeypatch.syspath_prepend(str(SIMULATION))
    live = importlib.import_module("live_day")
    cfg = live.SessionConfig()
    draws = live.draw_session(cfg, np.random.default_rng(1), None)
    shows = np.ones(cfg.n_requests, dtype=bool)
    shows[4] = False  # the patient of slot 5
    draws = replace(draws, risk=np.full(cfg.n_requests, 0.1), shows=shows)
    day = live.run_day(cfg, live.fixed_interval(), draws)

    live.print_trace("Fixed interval", day, cfg.slot_min)

    log = capsys.readouterr().out
    assert "08:48  patient  5 does NOT show up (slot 5, risk 0.10)" in log
    assert log.count("does NOT show up") == 1
