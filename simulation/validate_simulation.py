"""Run deterministic checks for the outpatient clinic simulation."""

from __future__ import annotations

import numpy as np
from clinic_sim import Draws, SessionConfig, fixed_interval, simulate_session, threshold_rule


def fixed_draws(
    cfg: SessionConfig,
    risk: float,
    service: float,
    arrival_offset: np.ndarray | None = None,
    priority_rank: np.ndarray | None = None,
    life_threatening: np.ndarray | None = None,
) -> Draws:
    n = cfg.n_requests
    return Draws(
        risk=np.full(n, risk, dtype=float),
        shows=np.ones(n, dtype=bool),
        arrival_offset=(np.zeros(n, dtype=float) if arrival_offset is None else arrival_offset),
        service=np.full(n, service, dtype=float),
        priority_rank=priority_rank,
        life_threatening=life_threatening,
    )


def display(value: int | float) -> str:
    return f"{value:.6g}" if isinstance(value, float) else str(value)


def check(name: str, result: dict, expected: dict[str, int | float]) -> None:
    measurements = []
    failures = []
    for key, target in expected.items():
        actual = result[key]
        matches = (
            bool(np.isclose(actual, target, rtol=0.0, atol=1e-9))
            if isinstance(target, float)
            else actual == target
        )
        measurements.append(f"{key}: {display(actual)} (expected {display(target)})")
        if not matches:
            failures.append(f"{key} was {actual}; expected {target}")

    print(f"{'PASS' if not failures else 'FAIL'} {name}: {'; '.join(measurements)}")
    if failures:
        raise AssertionError("; ".join(failures))


def main() -> None:
    analytic_cfg = SessionConfig(n_slots=1, slot_min=15.0, requests=1)
    analytic = simulate_session(
        analytic_cfg,
        fixed_interval(),
        fixed_draws(analytic_cfg, risk=0.0, service=5.0),
    )
    check(
        "one punctual patient, 5-minute consultation in a 15-minute slot",
        analytic,
        {
            "seen": 1,
            "mean_wait": 0.0,
            "idle": 10.0,
            "overtime": 0.0,
            "utilization": 1 / 3,
        },
    )

    cfg = SessionConfig(n_slots=16, requests=20)  # 4 requests more than slots, daily limit 4
    no_risk = simulate_session(
        cfg,
        threshold_rule(0.30, daily_limit=4),
        fixed_draws(cfg, risk=0.0, service=1.0),
    )
    check(
        "zero predicted no-show risk never triggers overbooking",
        no_risk,
        {"booked": 16, "deferred": 4, "overbooked_slots": 0},
    )

    zero_threshold = simulate_session(
        cfg,
        threshold_rule(0.0, daily_limit=4),
        fixed_draws(cfg, risk=0.0, service=1.0),
    )
    check(
        "zero threshold overbooks up to the daily limit",
        zero_threshold,
        {"booked": 20, "deferred": 0, "overbooked_slots": 4},
    )

    late_cfg = SessionConfig(n_slots=1, slot_min=15.0, requests=2)
    late_arrival = simulate_session(
        late_cfg,
        threshold_rule(0.0, daily_limit=1),
        fixed_draws(late_cfg, 0.0, 10.0, arrival_offset=np.array([0.0, 5.0])),
        detail=True,
    )
    check(
        "08:05 arrival waits for the patient already in consultation",
        late_arrival,
        {"seen": 2, "mean_wait": 2.5, "late_rejected": 0, "overtime": 5.0},
    )
    assert [item["start"] for item in late_arrival["detail"]] == [0.0, 10.0]

    deadline_cfg = SessionConfig(n_slots=1, slot_min=15.0, requests=1)
    at_deadline = simulate_session(
        deadline_cfg,
        fixed_interval(),
        fixed_draws(deadline_cfg, 0.0, 5.0, arrival_offset=np.array([15.0])),
        detail=True,
    )
    check(
        "arrival exactly at 08:15 remains eligible for the 08:00 slot",
        at_deadline,
        {"seen": 1, "late_rejected": 0, "overtime": 5.0},
    )
    assert at_deadline["detail"][0]["start"] == 15.0

    after_deadline = simulate_session(
        deadline_cfg,
        fixed_interval(),
        fixed_draws(deadline_cfg, 0.0, 5.0, arrival_offset=np.array([15.01])),
    )
    check(
        "arrival after 08:15 is rejected",
        after_deadline,
        {"seen": 0, "late_rejected": 1, "idle": 15.0, "overtime": 0.0},
    )

    priority_cfg = SessionConfig(n_slots=1, slot_min=15.0, requests=3)
    priority = simulate_session(
        priority_cfg,
        threshold_rule(0.0, max_per_slot=3, daily_limit=2),
        fixed_draws(
            priority_cfg,
            0.0,
            5.0,
            arrival_offset=np.array([0.0, 0.0, 3.0]),
            priority_rank=np.array([11, 11, 1]),
        ),
        detail=True,
        booked_slots=[[0, 1, 2]],  # replay an existing plan
    )
    check(
        "ordinary rank-1 priority reorders waiting patients without preemption",
        priority,
        {"seen": 3, "mean_wait": 4.0, "overtime": 0.0},
    )
    starts = {item["patient"]: item["start"] for item in priority["detail"]}
    ends = {item["patient"]: item["end"] for item in priority["detail"]}
    assert starts == {0: 0.0, 1: 10.0, 2: 5.0}
    assert ends[0] == 5.0

    emergency_cfg = SessionConfig(n_slots=1, slot_min=15.0, requests=3)
    emergency_draws = fixed_draws(
        emergency_cfg,
        0.0,
        5.0,
        arrival_offset=np.array([0.0, 0.0, 2.0]),
        priority_rank=np.array([11, 11, 11]),
        life_threatening=np.array([False, False, True]),
    )
    emergency_draws.service = np.array([10.0, 5.0, 3.0])
    emergency = simulate_session(
        emergency_cfg,
        threshold_rule(0.0, max_per_slot=3, daily_limit=2),
        emergency_draws,
        detail=True,
        booked_slots=[[0, 1, 2]],  # replay an existing plan
    )
    check(
        "life-threatening emergency interrupts and resumes active consultation",
        emergency,
        {"seen": 3, "mean_wait": 13.0 / 3.0, "idle": 0.0, "overtime": 3.0},
    )
    emergency_starts = {item["patient"]: item["start"] for item in emergency["detail"]}
    emergency_ends = {item["patient"]: item["end"] for item in emergency["detail"]}
    emergency_interruptions = {
        item["patient"]: item["interruptions"] for item in emergency["detail"]
    }
    assert emergency_starts == {0: 0.0, 2: 2.0, 1: 13.0}
    assert emergency_ends == {2: 5.0, 0: 13.0, 1: 18.0}
    assert emergency_interruptions == {2: 0, 0: 1, 1: 0}


if __name__ == "__main__":
    main()
