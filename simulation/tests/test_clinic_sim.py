from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from simulation.clinic_sim import (
    Draws,
    SessionConfig,
    book,
    cost_rule,
    draw_session,
    expected_value_rule,
    fixed_interval,
    simulate_session,
    slot_rejection_reason,
    threshold_rule,
)

DECISIONS = Path(__file__).resolve().parents[2] / "docs" / "decisions.json"


def draws(
    risk: list[float],
    service: list[float],
    arrival: list[float] | None = None,
    priority: list[int] | None = None,
    life_threatening: list[bool] | None = None,
) -> Draws:
    size = len(risk)
    return Draws(
        risk=np.array(risk, dtype=float),
        shows=np.ones(size, dtype=bool),
        arrival_offset=np.array(arrival or [0.0] * size, dtype=float),
        service=np.array(service, dtype=float),
        priority_rank=None if priority is None else np.array(priority, dtype=int),
        life_threatening=(
            None if life_threatening is None else np.array(life_threatening, dtype=bool)
        ),
    )


def test_analytical_kpis_for_one_punctual_patient() -> None:
    cfg = SessionConfig(n_slots=1, slot_min=15.0, requests=1)
    result = simulate_session(cfg, fixed_interval(), draws([0.0], [5.0]))
    assert result["seen"] == 1
    assert result["mean_wait"] == 0.0
    assert result["idle"] == 10.0
    assert result["overtime"] == 0.0
    assert result["utilization"] == 1 / 3


def test_late_patient_waits_for_patient_in_consultation() -> None:
    cfg = SessionConfig(n_slots=1, requests=2)
    result = simulate_session(
        cfg,
        threshold_rule(0.0, daily_limit=1),
        draws([0.0, 0.0], [10.0, 10.0], [0.0, 5.0]),
        detail=True,
    )
    assert result["seen"] == 2
    assert result["late_rejected"] == 0
    assert result["detail"][1]["start"] == 10.0
    assert result["detail"][1]["start"] - result["detail"][1]["arrival"] == 5.0


def test_grace_period_includes_deadline_and_rejects_after_it() -> None:
    cfg = SessionConfig(n_slots=1, requests=1)
    at_deadline = simulate_session(cfg, fixed_interval(), draws([0.0], [5.0], [15.0]), detail=True)
    after_deadline = simulate_session(cfg, fixed_interval(), draws([0.0], [5.0], [15.01]))
    assert at_deadline["seen"] == 1
    assert at_deadline["detail"][0]["start"] == 15.0
    assert after_deadline["seen"] == 0
    assert after_deadline["late_rejected"] == 1


def test_patients_waiting_at_noon_are_seen_before_the_break() -> None:
    cfg = SessionConfig(
        n_slots=40,
        slot_min=12.0,
        lunch_after_min=240.0,
        lunch_duration_min=60.0,
        requests=2,
    )
    booked = [[] for _ in range(cfg.n_slots)]
    booked[19] = [0, 1]  # both have the 11:48 appointment
    result = simulate_session(
        cfg,
        fixed_interval(),
        draws([0.0, 0.0], [17.0, 5.0]),
        booked_slots=booked,
        detail=True,
    )

    rows = {row["patient"]: row for row in result["detail"]}
    assert rows[0]["end"] == 245.0  # 12:05; the active consultation is not interrupted
    assert rows[1]["start"] == 245.0  # the patient waiting at noon is seen before the break
    assert rows[1]["end"] == 250.0
    assert result["max_wait"] == 17.0
    assert result["lunch_break"] == (250.0, 300.0)  # the clinician still returns at 13:00
    assert result["planned_min"] == 490.0
    assert result["idle"] == 468.0
    assert result["utilization"] == 22.0 / 490.0


def test_patient_ready_after_noon_waits_for_the_1300_return() -> None:
    cfg = SessionConfig(
        n_slots=40,
        slot_min=12.0,
        lunch_after_min=240.0,
        lunch_duration_min=60.0,
        requests=1,
    )
    booked = [[] for _ in range(cfg.n_slots)]
    booked[19] = [0]  # 11:48 appointment, arrival at 12:02 within the grace period
    result = simulate_session(
        cfg,
        fixed_interval(),
        draws([0.0], [5.0], arrival=[14.0]),
        booked_slots=booked,
        detail=True,
    )

    assert result["detail"][0]["start"] == 300.0
    assert result["lunch_break"] == (240.0, 300.0)


def full_day(plan: dict[int, list[int]]) -> tuple[SessionConfig, list[list[int]]]:
    """Clinic day with a lunch break and the patients of `plan` in their slots."""
    booked = [plan.get(slot, []) for slot in range(40)]
    cfg = SessionConfig(n_slots=40, lunch_after_min=240.0, requests=sum(map(len, booked)))
    return cfg, booked


def test_wait_through_lunch_includes_the_break() -> None:
    cfg, booked = full_day({19: [0, 1]})  # 11:48 appointments, both arrive at 12:02
    result = simulate_session(
        cfg, fixed_interval(), draws([0.0] * 2, [10.0] * 2, [14.0] * 2), booked_slots=booked
    )

    assert result["max_wait"] == 68.0  # 58 minutes of the break and 10 of the first patient
    assert result["mean_wait"] == 63.0
    assert (result["long_waits"], result["long_waits_noon"]) == (1, 1)


def test_overloaded_morning_is_seen_in_full_and_its_waits_are_not_cut() -> None:
    # two patients of 10 minutes in every morning slot: the queue grows by 8 minutes per slot
    cfg, booked = full_day({slot: [2 * slot, 2 * slot + 1] for slot in range(20)})
    result = simulate_session(
        cfg, fixed_interval(), draws([0.0] * 40, [10.0] * 40), booked_slots=booked, detail=True
    )

    assert result["seen"] == len(result["detail"]) == 40  # nobody is dropped
    waits = [8.0 * slot + extra for slot in range(20) for extra in (0.0, 10.0)]
    assert [p["start"] - p["appointment"] for p in result["detail"]] == waits
    assert result["max_wait"] == 162.0
    assert result["long_waits"] == sum(wait > 60 for wait in waits) == 25
    assert result["long_waits_noon"] == 0  # everyone was in the queue before noon
    assert result["lunch_break"] is None  # the last morning patient leaves at 14:40


def test_ordinary_priority_only_reorders_waiting_patients() -> None:
    cfg = SessionConfig(n_slots=1, requests=3)
    result = simulate_session(
        cfg,
        threshold_rule(0.0, max_per_slot=3, daily_limit=2),
        draws(
            [0.0, 0.0, 0.0],
            [5.0, 5.0, 5.0],
            [0.0, 0.0, 3.0],
            [11, 11, 1],
        ),
        detail=True,
        booked_slots=[[0, 1, 2]],  # replay an existing plan
    )
    starts = {row["patient"]: row["start"] for row in result["detail"]}
    ends = {row["patient"]: row["end"] for row in result["detail"]}
    assert starts == {0: 0.0, 1: 10.0, 2: 5.0}
    assert ends[0] == 5.0  # the current consultation is not interrupted


def test_life_threatening_emergency_pauses_and_resumes_consultation() -> None:
    cfg = SessionConfig(n_slots=1, slot_min=15.0, requests=3)
    result = simulate_session(
        cfg,
        threshold_rule(0.0, max_per_slot=3, daily_limit=2),
        draws(
            [0.0, 0.0, 0.0],
            [10.0, 5.0, 3.0],
            [0.0, 0.0, 2.0],
            [11, 11, 11],
            [False, False, True],
        ),
        detail=True,
        booked_slots=[[0, 1, 2]],  # replay an existing plan
    )
    rows = {row["patient"]: row for row in result["detail"]}
    assert rows[0]["start"] == 0.0
    assert rows[0]["end"] == 13.0
    assert rows[0]["interruptions"] == 1
    assert rows[2]["start"] == 2.0
    assert rows[2]["end"] == 5.0
    assert rows[1]["start"] == 13.0  # resumed care comes before ordinary waiting patients
    assert rows[0]["service_intervals"] == [[0.0, 2.0], [5.0, 13.0]]
    assert result["emergency"] is None
    assert result["overtime"] == 3.0


def test_synthetic_emergency_event_is_reported_separately() -> None:
    cfg = SessionConfig(n_slots=1, requests=1)
    result = simulate_session(
        cfg,
        fixed_interval(),
        draws([0.0], [10.0]),
        detail=True,
        emergency={"arrival": 2.0, "duration": 3.0},
    )

    assert result["detail"][0]["service_intervals"] == [[0.0, 2.0], [5.0, 13.0]]
    assert result["detail"][0]["interruptions"] == 1
    assert result["emergency"] == {
        "arrival": 2.0,
        "duration": 3.0,
        "start": 2.0,
        "end": 5.0,
        "interrupted_patient": 0,
        "interruption_count": 1,
    }


def test_threshold_fills_empty_slot_blocks_low_risk_and_obeys_daily_limit() -> None:
    cfg = SessionConfig(n_slots=2, requests=4)
    d = draws([0.1, 0.8, 0.8, 0.8], [5.0] * 4)
    slots, deferred = book(
        cfg,
        threshold_rule(0.3, max_per_slot=2, daily_limit=1),
        d,
    )
    assert slots == [[0], [1, 2]]
    assert deferred == 1


def test_overbooks_fill_base_slots_then_balance_across_day_halves() -> None:
    cfg = SessionConfig(n_slots=32, requests=40)
    d = draws([0.9] * 40, [5.0] * 40)

    slots, deferred = book(cfg, threshold_rule(0.3, daily_limit=8), d)

    overbooked = {i for i, patients in enumerate(slots) if len(patients) > 1}
    assert all(slots)
    assert overbooked == {0, 2, 4, 6, 16, 18, 20, 22}
    assert sum(i < 16 for i in overbooked) == sum(i >= 16 for i in overbooked) == 4
    assert deferred == 0


def test_extra_bookings_only_marks_added_patients_including_no_shows() -> None:
    cfg = SessionConfig(n_slots=6, requests=8)
    d = draws([0.0] * 8, [5.0] * 8)
    d.shows = np.array([True, False, True, False, False, False, True, False])

    result = simulate_session(
        cfg,
        threshold_rule(0.0, max_per_slot=2, daily_limit=2),
        d,
        detail=True,
    )

    assert result["overbooked_slots"] == 2
    assert result["extra_bookings"] == [6, 7]


def test_generated_service_times_stay_in_configured_bounds() -> None:
    cfg = SessionConfig(requests=10_000)
    service = draw_session(cfg, np.random.default_rng(42), None).service
    assert service.min() >= cfg.service_min == 5.0
    assert service.max() <= cfg.service_max == 15.0
    assert abs(service.mean() - 10.7) < 0.1
    assert np.array_equal(service, draw_session(cfg, np.random.default_rng(42), None).service)


def test_rules_have_no_daily_limit_by_default() -> None:
    for policy in (threshold_rule(0.3), cost_rule(0.5), expected_value_rule()):
        assert policy([0.9], 1_000)


def test_decided_setting_has_no_daily_limit_and_15_minute_consultations() -> None:
    decisions = json.loads(DECISIONS.read_text(encoding="utf-8"))
    assert "daily_limit" not in decisions
    assert decisions["service_simulation_bounds_min"] == [5, 15]


def test_planned_offsets_and_actual_delay_are_separate_on_replay() -> None:
    cfg = SessionConfig(n_slots=4, slot_min=12, requests=2)
    d = draws([0.9, 0.9], [10.0, 5.0])
    plan = [[0, 1], [], [], []]
    result = simulate_session(
        cfg,
        fixed_interval(),
        d,
        detail=True,
        booked_slots=plan,
        appointment_times={0: 0.0, 1: 6.0},
    )
    assert result["appointment_minutes"] == {0: 0.0, 1: 6.0}
    assert result["planned_shift_sum"] == 6.0
    assert result["delay_sum"] == 4.0
    assert result["mean_wait"] == 2.0
    assert result["both_attend_slots"] == 1

    d.shows[1] = False
    result = simulate_session(
        cfg,
        fixed_interval(),
        d,
        detail=True,
        booked_slots=plan,
        appointment_times={0: 0.0, 1: 6.0},
    )
    assert result["planned_shift_sum"] == 6.0
    assert result["delay_sum"] == 0.0
    assert result["both_attend_slots"] == 0
    assert result["no_shows"] == [(1, 0)]


def test_deferred_requests_record_each_blocking_reason_once() -> None:
    cfg = SessionConfig(n_slots=6, requests=8)
    d = draws([0.0] * 8, [5.0] * 8)
    result = simulate_session(cfg, threshold_rule(0.3), d)
    assert result["deferred"] == 2
    assert result["rejection_reasons"] == {"policy": 2}

    cfg = SessionConfig(n_slots=6, requests=10)
    d = draws([0.9] * 10, [5.0] * 10)
    result = simulate_session(cfg, threshold_rule(0.3), d)
    assert result["deferred"] > 0
    assert result["rejection_reasons"]["adjacent"] <= result["deferred"]
    assert result["rejection_reasons"]["final_three"] <= result["deferred"]

    replay = simulate_session(cfg, fixed_interval(), d, booked_slots=[[0], [], [], [], [], []])
    assert replay["rejection_reasons"] is None


def test_two_attendees_count_even_when_third_patient_misses() -> None:
    cfg = SessionConfig(n_slots=6, requests=3)
    d = draws([0.9] * 3, [5.0] * 3)
    d.shows[2] = False
    result = simulate_session(
        cfg, fixed_interval(), d, booked_slots=[[0, 1, 2], [], [], [], [], []]
    )
    assert result["both_attend_slots"] == 1


@pytest.mark.parametrize("policy", [threshold_rule(0.3), cost_rule(0.5), expected_value_rule()])
def test_full_day_plans_keep_the_slot_rules(policy) -> None:
    cfg = SessionConfig(
        n_slots=40, requests=80, lunch_after_min=240.0, risk_alpha=6.0, risk_beta=2.0
    )
    for seed in range(50):
        slots, _ = book(cfg, policy, draw_session(cfg, np.random.default_rng(seed), None))
        extra = {s for s, patients in enumerate(slots) if len(patients) > 1}
        assert len(extra) >= 10
        assert not extra & {s + 1 for s in extra}  # never back to back
        assert 19 not in extra  # last slot before lunch
        assert len(extra & {37, 38, 39}) <= 1  # final three slots of the day
        assert all(not {s, s + 1, s + 2} <= extra for s in range(38))  # one of three stays free


@pytest.mark.parametrize("neighbour", [9, 11])
def test_both_neighbours_of_an_overbooked_slot_are_closed(neighbour) -> None:
    assert slot_rejection_reason(neighbour, 40, False, {10}) == "adjacent"


@pytest.mark.parametrize(("n_slots", "lunch"), [(40, 240.0), (20, None)])
def test_last_slot_before_lunch_takes_no_extra_patient(n_slots, lunch) -> None:
    cfg = SessionConfig(n_slots=n_slots, requests=n_slots + 1, lunch_after_min=lunch)
    for risky, deferred in ((19, 1), (18, 0)):  # only this slot's patient is likely to miss
        risk = [0.9 if i == risky else 0.0 for i in range(n_slots + 1)]
        slots, left = book(cfg, threshold_rule(0.3), draws(risk, [5.0] * (n_slots + 1)))
        assert (left, len(slots[risky])) == (deferred, 2 - deferred)


@pytest.mark.parametrize(("first", "second"), [(37, 38), (37, 39), (38, 39)])
def test_final_three_slots_take_one_extra_patient_in_either_order(first, second) -> None:
    for taken, other in ((first, second), (second, first)):
        assert slot_rejection_reason(taken, 40, False, set()) is None
        assert slot_rejection_reason(other, 40, False, {taken}) is not None


def test_two_patients_in_a_slot_shift_the_following_slots() -> None:
    cfg = SessionConfig(n_slots=6, slot_min=12, requests=7)
    d = draws([0.9] * 7, [10.0] * 7)
    plan = [[0, 1], [2], [3], [4], [5], [6]]
    result = simulate_session(cfg, fixed_interval(), d, detail=True, booked_slots=plan)
    # The first slot lasts 20 minutes; each later consultation wins 2 minutes back
    assert result["slot_shifts"] == {0: 0.0, 1: 8.0, 2: 6.0, 3: 4.0, 4: 2.0, 5: 0.0}
    assert (result["used_slots"], result["shifted_slots"]) == (6, 4)
    assert (result["slot_shift_sum"], result["slot_shift_max"]) == (20.0, 8.0)
    assert result["slot_shift_mean"] == pytest.approx(20 / 6)

    d.shows[1] = False  # only one of the two patients comes
    result = simulate_session(cfg, fixed_interval(), d, detail=True, booked_slots=plan)
    assert (result["both_attend_slots"], result["shifted_slots"]) == (0, 0)
    assert result["slot_shift_max"] == 0.0


def test_slot_shift_leaves_out_the_patients_own_lateness() -> None:
    cfg = SessionConfig(n_slots=2, slot_min=12, requests=2)
    for first_service, shift in ((10.0, 0.0), (14.0, 2.0)):  # room free at 10 or 14, patient at 17
        d = draws([0.9] * 2, [first_service, 5.0], [0.0, 5.0])
        result = simulate_session(cfg, fixed_interval(), d, detail=True, booked_slots=[[0], [1]])
        assert result["slot_shifts"] == {0: 0.0, 1: shift}
        assert result["delay_max"] == 5.0


def test_slot_without_a_seen_patient_has_no_shift() -> None:
    cfg = SessionConfig(n_slots=3, slot_min=12, requests=4)
    d = draws([0.9] * 4, [15.0] * 4)
    d.shows[2] = False
    result = simulate_session(
        cfg, fixed_interval(), d, detail=True, booked_slots=[[0, 1], [2], [3]]
    )
    assert result["slot_shifts"] == {0: 0.0, 2: 6.0}  # the missed slot takes up part of the delay
