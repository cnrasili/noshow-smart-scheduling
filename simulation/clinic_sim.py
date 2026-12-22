"""Discrete-event simulation of one outpatient clinic session (SimPy).

Compares fixed-interval booking with no-show-aware overbooking on the KPIs in
docs/kpi-definitions.md: patient waiting time, idle time, overtime, utilization.

All policies see the same booking requests, show-ups, arrival offsets and service times
(common random numbers), so differences between policies are not sampling noise.

Usage:
    python clinic_sim.py                      # compare the default policies
    python clinic_sim.py --sweep              # sweep the threshold rule
    python clinic_sim.py --risks risks.csv    # use empirical risks (columns: p [, y])
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import pandas as pd
import simpy


# --------------------------------------------------------------------------- configuration
@dataclass(frozen=True)
class SessionConfig:
    n_slots: int = 20  # slots in the session (4 hours of 12-minute slots)
    slot_min: float = 12.0  # slot length (minutes)
    lunch_after_min: float | None = None  # active minutes after session start
    lunch_duration_min: float = 60.0
    service_mean: float = 10.7  # mean of the bounded normal distribution
    service_cv: float = 4.64 / 10.7  # underlying normal SD / requested mean
    service_min: float = 5.0  # simulation lower bound (minutes)
    service_max: float = 15.0  # simulation upper bound (minutes; one consultation at most 15)
    arrival_grace_min: float = 15.0  # a patient may arrive up to 15 minutes after the slot start
    wait_limit_min: float = 60.0  # individual waiting limit; longer waits are counted, not cut
    punctuality_sd: float = 4.0  # sd of arrival offset around the slot start (minutes)
    extra_requests: int = 5  # booking requests beyond the number of slots (25 % demand pressure)
    risk_alpha: float = 2.0  # Beta(a, b) no-show risk of a patient; mean = a / (a + b)
    risk_beta: float = 8.0
    requests: int | None = None  # booking requests per session; default n_slots + extra_requests

    @property
    def n_requests(self) -> int:
        return self.requests if self.requests is not None else self.n_slots + self.extra_requests

    @property
    def session_min(self) -> float:
        return self.n_slots * self.slot_min

    @property
    def lunch_break(self) -> tuple[float, float] | None:
        start = self.lunch_after_min
        if start is None or not 0 < start < self.session_min or self.lunch_duration_min <= 0:
            return None
        return start, start + self.lunch_duration_min

    @property
    def session_wall_min(self) -> float:
        return self.session_min + (self.lunch_duration_min if self.lunch_break else 0)

    def slot_time_min(self, slot: int, position: int = 0, offset: float = 0.0) -> float:
        lunch = self.lunch_break
        if lunch:
            morning_slots = int(lunch[0] // self.slot_min)
            if slot >= morning_slots:
                return lunch[1] + (slot - morning_slots + position * offset) * self.slot_min
        return (slot + position * offset) * self.slot_min


# --------------------------------------------------------------------------- booking policies
# A policy gets the no-show risks of patients already in a slot and the number of overbooked
# slots so far; it returns True when one more patient may be added to that slot.
Policy = Callable[[Sequence[float], int], bool]


def fixed_interval() -> Policy:
    """One patient per slot, never overbook."""
    return lambda booked, overbooks: False


def threshold_rule(
    threshold: float, max_per_slot: int = 2, daily_limit: int | None = None
) -> Policy:
    """Same logic as overbooking-service rules.decide.

    Overbook only if every booked patient is risky. No daily limit unless one is given.
    """

    def allow(booked: Sequence[float], overbooks: int) -> bool:
        return (
            len(booked) < max_per_slot
            and min(booked) >= threshold
            and (daily_limit is None or overbooks < daily_limit)
        )

    return allow


def lunch_break_after_noon_work(
    busy: list[tuple[float, float]], lunch: tuple[float, float] | None
) -> tuple[float, float] | None:
    """Delay the lunch start until the work running at noon finishes.

    That is the active consultation, its interruptions and the patients seen right after it."""
    if lunch is None:
        return None
    start, end = lunch
    intervals = sorted((begin, finish) for begin, finish in busy if finish > begin)
    for index, (begin, finish) in enumerate(intervals):
        if begin <= start < finish:
            occupied_until = finish
            for next_begin, next_finish in intervals[index + 1 :]:
                if next_begin > occupied_until + 1e-9:
                    break
                occupied_until = max(occupied_until, next_finish)
            delayed_start = min(occupied_until, end)
            return (delayed_start, end) if delayed_start < end else None
    return lunch


def cost_rule(
    r: float, max_per_slot: int = 2, daily_limit: int | None = None, capacity: int = 1
) -> Policy:
    """Cost-based rule R5-A: add a patient if P(shows >= C) < 1/(1+r)."""

    def q(booked: Sequence[float]) -> float:
        dist = np.array([1.0])  # P(number of shows = m), Poisson-binomial DP
        for p in booked:
            dist = np.convolve(dist, [p, 1 - p])  # index 0 = no show, 1 = show
        return float(dist[capacity:].sum())

    def allow(booked: Sequence[float], overbooks: int) -> bool:
        return (
            len(booked) < max_per_slot
            and (daily_limit is None or overbooks < daily_limit)
            and q(booked) < 1 / (1 + r)
        )

    return allow


def expected_value_rule(
    max_per_slot: int = 2, daily_limit: int | None = None, capacity: int = 1
) -> Policy:
    """Airline-style baseline R5-B (docs/formulas/overbooking.md).

    Add a patient while the expected number of arrivals of the slot stays below its capacity
    (sum of show-up probabilities < capacity)."""

    def allow(booked: Sequence[float], overbooks: int) -> bool:
        return (
            len(booked) < max_per_slot
            and (daily_limit is None or overbooks < daily_limit)
            and sum(1 - p for p in booked) < capacity
        )

    return allow


@dataclass(frozen=True)
class Layout:
    """Appointment template details beyond slot count and length."""

    blocked: frozenset = frozenset()  # slots that stay empty (buffer)
    overbook_slots: frozenset | None = None  # slots where overbooking is allowed (None = all)
    offset: float = 0.0  # start of the k-th patient of a slot = k * offset * slot length


# --------------------------------------------------------------------------- one replication
@dataclass
class Draws:
    """Random inputs of one session, shared by all policies."""

    risk: np.ndarray  # no-show risk per request
    shows: np.ndarray  # True if the patient attends
    arrival_offset: np.ndarray
    service: np.ndarray
    priority_rank: np.ndarray | None = None  # 1 = highest priority; 11 = standard
    life_threatening: np.ndarray | None = None  # explicit synthetic emergency interruptions


@lru_cache(maxsize=128)
def normal_location(mean: float, cv: float, low: float, high: float) -> tuple[float, float]:
    """Calibrate the underlying normal location to the truncated distribution mean."""
    from scipy.optimize import brentq
    from scipy.stats import truncnorm

    if not all(np.isfinite(v) for v in (mean, cv, low, high)) or not low < high:
        raise ValueError("invalid consultation distribution bounds")
    if not low < mean < high or cv < 0:
        raise ValueError("consultation mean must lie inside the bounds and CV must be nonnegative")
    sd = mean * cv
    if sd == 0:
        return mean, 0.0

    def error(location):
        return (
            float(
                truncnorm.mean(
                    (low - location) / sd, (high - location) / sd, loc=location, scale=sd
                )
            )
            - mean
        )

    span = max(high - low, sd)
    for _ in range(24):
        if error(mean - span) <= 0 <= error(mean + span):
            return brentq(error, mean - span, mean + span), sd
        span *= 2
    raise ValueError("cannot calibrate consultation mean within bounds")


def service_draws(cfg: SessionConfig, rng: np.random.Generator, n: int) -> np.ndarray:
    from scipy.stats import truncnorm

    loc, sd = normal_location(cfg.service_mean, cfg.service_cv, cfg.service_min, cfg.service_max)
    # One uniform per request keeps common random numbers across policies and scenarios.
    u = rng.random(n)
    if sd == 0:
        return np.full(n, loc)
    return truncnorm.ppf(
        u, (cfg.service_min - loc) / sd, (cfg.service_max - loc) / sd, loc=loc, scale=sd
    )


def slot_rejection_reason(
    index: int, n_slots: int, before_lunch: bool, overbooked: set[int]
) -> str | None:
    """Return the first full-day constraint that prevents an extra booking."""
    if before_lunch:
        return "lunch"
    if index - 1 in overbooked or index + 1 in overbooked:
        return "adjacent"
    if index >= n_slots - 3 and any(i >= n_slots - 3 for i in overbooked):
        return "final_three"
    return None


def slot_rejection(index: int, n_slots: int, before_lunch: bool, overbooked: set[int]) -> bool:
    return slot_rejection_reason(index, n_slots, before_lunch, overbooked) is not None


def draw_session(cfg: SessionConfig, rng: np.random.Generator, pool: pd.DataFrame | None) -> Draws:
    n = cfg.n_requests
    if pool is None:
        risk = rng.beta(cfg.risk_alpha, cfg.risk_beta, n)
        shows = rng.random(n) >= risk  # risks are assumed calibrated
    else:
        rows = pool.iloc[rng.integers(0, len(pool), n)]
        risk = rows["p"].to_numpy()
        shows = (rows["y"].to_numpy() == 0) if "y" in rows else rng.random(n) >= risk
    service = service_draws(cfg, rng, n)
    return Draws(risk, shows, rng.normal(0, cfg.punctuality_sd, n), service)


# Shared default; the layout is never modified
DEFAULT_LAYOUT = Layout()


def book(
    cfg: SessionConfig,
    policy: Policy,
    d: Draws,
    layout: Layout = DEFAULT_LAYOUT,
    rejection_counts: dict[str, int] | None = None,
) -> tuple[list[list[int]], int]:
    """Fill base slots first, then spread permitted extra bookings across both halves."""
    slots: list[list[int]] = [[] for _ in range(cfg.n_slots)]
    overbooks, deferred = 0, 0
    available = [s for s in range(cfg.n_slots) if s not in layout.blocked]
    base_count = min(len(available), len(d.risk))
    for i, s in enumerate(available[:base_count]):
        slots[s].append(i)

    half = (cfg.n_slots + 1) // 2
    slot_order = [
        s
        for offset in range(half)
        for s in (offset, offset + half)
        if s < cfg.n_slots and s in available
    ]
    overbooked: set[int] = set()
    lunch = cfg.lunch_break
    before_lunch = (
        int(lunch[0] // cfg.slot_min) - 1
        if lunch
        else (cfg.n_slots - 1 if cfg.session_min == 240 else None)
    )
    for i in range(base_count, len(d.risk)):
        reasons: set[str] = set()
        for s in slot_order:
            booked = slots[s]
            reason = slot_rejection_reason(s, cfg.n_slots, s == before_lunch, overbooked)
            if reason:
                reasons.add(reason)
                continue
            if layout.overbook_slots is not None and s not in layout.overbook_slots:
                reasons.add("template")
                continue
            if policy([d.risk[j] for j in booked], overbooks):
                booked.append(i)
                overbooks += 1
                overbooked.add(s)
                break
            reasons.add("policy")
        else:
            deferred += 1  # no slot available: booked another day
            if rejection_counts is not None:
                for reason in reasons or {"no_slots"}:
                    rejection_counts[reason] = rejection_counts.get(reason, 0) + 1
    return slots, deferred


def slot_shifts(
    cfg: SessionConfig, log: Sequence[Mapping], busy: Sequence[tuple[float, float]]
) -> dict[int, float]:
    """Minutes the room stays busy past a slot's planned start, per slot with a seen patient.

    The lateness of the slot's own patient is not a shift."""
    first_start: dict[int, float] = {}
    for p in log:
        first_start[p["slot"]] = min(p["start"], first_start.get(p["slot"], p["start"]))
    work = sorted(busy)
    shifts = {}
    for slot, start in sorted(first_start.items()):
        planned = free = cfg.slot_time_min(slot)
        while work and work[0][1] <= planned:
            work.pop(0)
        for begin, end in work:
            if begin > free + 1e-9 or end > start:
                break
            free = end
        shifts[slot] = float(free - planned)
    return shifts


def simulate_session(
    cfg: SessionConfig,
    policy: Policy,
    d: Draws,
    detail: bool = False,
    layout: Layout = DEFAULT_LAYOUT,
    booked_slots: Sequence[Sequence[int]] | None = None,
    appointment_times: Mapping[int, float] | None = None,
    emergency: Mapping[str, float] | None = None,
) -> dict:
    if emergency is not None:
        emergency_arrival = float(emergency["arrival"])
        emergency_duration = float(emergency["duration"])
        if not np.isfinite(emergency_arrival) or not 0 <= emergency_arrival < cfg.session_wall_min:
            raise ValueError("emergency arrival must be within clinic hours")
        if not np.isfinite(emergency_duration) or emergency_duration <= 0:
            raise ValueError("emergency duration must be positive")
        lunch = cfg.lunch_break
        if lunch and lunch[0] <= emergency_arrival < lunch[1]:
            raise ValueError("emergency arrival cannot fall during the lunch break")
    rejection_counts: dict[str, int] | None = None
    if booked_slots is None:
        if appointment_times is not None:
            raise ValueError("appointment_times requires a precomputed booking plan")
        rejection_counts = {}
        slots, deferred = book(cfg, policy, d, layout, rejection_counts)
    else:
        slots = [list(slot) for slot in booked_slots]
        if len(slots) != cfg.n_slots:
            raise ValueError("precomputed booking plan has the wrong number of slots")
        assigned = [patient for slot in slots for patient in slot]
        if len(assigned) != len(set(assigned)) or any(
            patient < 0 or patient >= len(d.risk) for patient in assigned
        ):
            raise ValueError("precomputed booking plan has invalid patient indexes")
        deferred = len(d.risk) - len(assigned)
        if appointment_times is not None and set(appointment_times) != set(assigned):
            raise ValueError("appointment_times must include every booked patient exactly once")
    env = simpy.Environment()
    room = simpy.PreemptiveResource(env, capacity=1)
    waits: list[float] = []
    busy: list[tuple[float, float]] = []
    log: list[dict] = []
    late_rejected: list[tuple[int, int, float, float]] = []
    lunch = cfg.lunch_break
    emergency_result = (
        {
            "arrival": emergency_arrival,
            "duration": emergency_duration,
            "start": None,
            "end": None,
            "interrupted_patient": None,
            "interruption_count": 0,
        }
        if emergency is not None
        else None
    )
    emergency_process = None

    def patient(i: int, slot: int, appt_time: float, arrival: float):
        ready = max(appt_time, arrival)  # a consultation never starts before the appointment time
        yield env.timeout(ready)
        priority = int(d.priority_rank[i]) if d.priority_rank is not None else 11
        life_threatening = bool(d.life_threatening[i]) if d.life_threatening is not None else False
        remaining = float(d.service[i])
        first_start = None
        interruptions = 0
        service_intervals: list[list[float]] = []
        # Patients already waiting at noon are seen before the break (#101)
        waiting_at_noon = lunch is not None and ready < lunch[0]
        while True:
            if lunch and lunch[0] <= env.now < lunch[1] and not waiting_at_noon:
                yield env.timeout(lunch[1] - env.now)
                continue
            request_priority = -1 if life_threatening else 0 if interruptions else priority
            with room.request(priority=request_priority, preempt=life_threatening) as req:
                try:
                    yield req
                except simpy.Interrupt:
                    continue
                if lunch and lunch[0] <= env.now < lunch[1] and not waiting_at_noon:
                    continue
                if first_start is None:
                    first_start = env.now
                    waits.append(first_start - ready)  # initial wait until care begins
                segment_start = env.now
                try:
                    yield env.timeout(remaining)
                except simpy.Interrupt as interruption:
                    elapsed = env.now - segment_start
                    busy.append((segment_start, env.now))
                    service_intervals.append([segment_start, env.now])
                    remaining = max(0.0, remaining - elapsed)
                    interruptions += 1
                    if (
                        emergency_result is not None
                        and emergency_process is not None
                        and getattr(interruption.cause, "by", None) is emergency_process
                    ):
                        emergency_result["interrupted_patient"] = i
                        emergency_result["interruption_count"] += 1
                    continue
                busy.append((segment_start, env.now))
                service_intervals.append([segment_start, env.now])
                remaining = 0.0
                log.append(
                    {
                        "patient": i,
                        "slot": slot,
                        "appointment": appt_time,
                        "arrival": arrival,
                        "start": first_start,
                        "end": env.now,
                        "priority_rank": priority,
                        "life_threatening": life_threatening,
                        "interruptions": interruptions,
                        "service_intervals": service_intervals,
                        "overbooked": len(slots[slot]) > 1,
                    }
                )
                break

    seen = 0
    accepted: set[int] = set()
    for s, booked in enumerate(slots):
        for k, i in enumerate(booked):
            if d.shows[i]:
                appt_time = (
                    appointment_times[i]
                    if appointment_times is not None
                    else cfg.slot_time_min(s, k, layout.offset)
                )
                arrival = max(0.0, appt_time + d.arrival_offset[i])
                if arrival > appt_time + cfg.arrival_grace_min:
                    late_rejected.append((i, s, appt_time, arrival))
                    continue
                env.process(patient(i, s, appt_time, arrival))
                seen += 1
                accepted.add(i)

    if emergency is not None:

        def life_threatening_emergency():
            yield env.timeout(emergency_arrival)
            with room.request(priority=-1, preempt=True) as req:
                yield req
                emergency_result["start"] = env.now
                yield env.timeout(emergency_duration)
                busy.append((env.now - emergency_duration, env.now))
                emergency_result["end"] = env.now

        emergency_process = env.process(life_threatening_emergency())
    env.run()

    session_end = cfg.session_wall_min
    last_end = max((e for _, e in busy), default=0.0)
    actual_lunch = lunch_break_after_noon_work(busy, lunch)
    if actual_lunch:
        work_intervals = [(0.0, actual_lunch[0]), (actual_lunch[1], session_end)]
    else:
        work_intervals = [(0.0, session_end)]
    planned_work_min = sum(end - start for start, end in work_intervals)
    busy_in_session = sum(
        max(0.0, min(end, interval_end) - max(start, interval_start))
        for start, end in busy
        for interval_start, interval_end in work_intervals
    )
    # work after closing time counts as busy time, as on the service's KPI screen
    busy_after_close = sum(max(0.0, end - max(start, session_end)) for start, end in busy)
    planned_offsets = [
        (
            appointment_times[i]
            if appointment_times is not None
            else cfg.slot_time_min(s, k, layout.offset)
        )
        - cfg.slot_time_min(s)
        for s, patients in enumerate(slots)
        for k, i in enumerate(patients)
        if k > 0
    ]
    delays = [p["start"] - p["appointment"] for p in log]
    shifts = slot_shifts(cfg, log, busy)
    long_waits = [
        p for p in log if p["start"] - max(p["appointment"], p["arrival"]) > cfg.wait_limit_min
    ]
    noon = lunch[0] if lunch else 0.0  # without a break no slot lies before noon
    result = {
        "booked": sum(len(b) for b in slots),
        "seen": seen,
        "deferred": deferred,
        "rejection_reasons": rejection_counts,
        "overbooked_slots": sum(len(b) > 1 for b in slots),
        "both_attend_slots": sum(sum(i in accepted for i in b) >= 2 for b in slots),
        "used_slots": len(shifts),
        "shifted_slots": sum(minutes > 0 for minutes in shifts.values()),
        "slot_shift_sum": float(sum(shifts.values())),
        "slot_shift_mean": float(np.mean(list(shifts.values()))) if shifts else 0.0,
        "slot_shift_max": float(max(shifts.values(), default=0.0)),
        "planned_shift_count": len(planned_offsets),
        "planned_shift_sum": float(sum(planned_offsets)),
        "planned_shift_max": float(max(planned_offsets, default=0.0)),
        "delay_sum": float(sum(delays)),
        "delay_max": float(max(delays, default=0.0)),
        "late_rejected": len(late_rejected),
        "mean_wait": float(np.mean(waits)) if waits else 0.0,
        "max_wait": float(np.max(waits)) if waits else 0.0,
        "long_waits": len(long_waits),
        # patients of a morning slot who arrived after noon and waited for the end of the break
        "long_waits_noon": int(sum(p["appointment"] < noon <= p["arrival"] for p in long_waits)),
        "idle": planned_work_min - busy_in_session,
        "overtime": max(0.0, last_end - session_end),
        "utilization": (busy_in_session + busy_after_close) / planned_work_min
        if planned_work_min
        else 0.0,
        "planned_min": planned_work_min,
        "lunch_break": actual_lunch,
        "emergency": emergency_result,
    }
    if detail:
        result["appointment_minutes"] = {
            i: appointment_times[i]
            if appointment_times is not None
            else cfg.slot_time_min(s, k, layout.offset)
            for s, patients in enumerate(slots)
            for k, i in enumerate(patients)
        }
        result["slot_shifts"] = shifts
        result["detail"] = log
        result["extra_bookings"] = [i for booked in slots for i in booked[1:]]
        result["no_shows"] = [(i, s) for s, b in enumerate(slots) for i in b if not d.shows[i]]
        result["late_rejected_patients"] = late_rejected
    return result


# --------------------------------------------------------------------------- experiment
def run(
    cfg: SessionConfig,
    policies: dict[str, Policy],
    reps: int,
    seed: int,
    pool: pd.DataFrame | None = None,
) -> pd.DataFrame:
    rows = []
    for rep in range(reps):
        d = draw_session(cfg, np.random.default_rng([seed, rep]), pool)
        for name, policy in policies.items():
            rows.append({"policy": name, "rep": rep, **simulate_session(cfg, policy, d)})
    return pd.DataFrame(rows)


def summarize(res: pd.DataFrame, baseline: str) -> pd.DataFrame:
    metrics = [
        "seen",
        "mean_wait",
        "idle",
        "overtime",
        "utilization",
        "overbooked_slots",
        "deferred",
    ]
    out = {}
    for name, g in res.groupby("policy", sort=False):
        row = {}
        for m in metrics:
            half = 1.96 * g[m].std(ddof=1) / np.sqrt(len(g))
            row[m] = f"{g[m].mean():.2f} +/- {half:.2f}"
        out[name] = row
    return pd.DataFrame(out).T


def paired_difference(res: pd.DataFrame, baseline: str) -> pd.DataFrame:
    """Mean difference to the baseline over the same sessions, with a 95 % confidence interval."""
    base = res[res.policy == baseline].set_index("rep")
    rows = {}
    for name, g in res.groupby("policy", sort=False):
        if name == baseline:
            continue
        g = g.set_index("rep")
        row = {}
        for m in ["mean_wait", "idle", "overtime", "seen"]:
            diff = g[m] - base[m]
            row[f"d_{m}"] = (
                f"{diff.mean():+.2f} +/- {1.96 * diff.std(ddof=1) / np.sqrt(len(diff)):.2f}"
            )
        rows[name] = row
    return pd.DataFrame(rows).T


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--reps", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument(
        "--sweep", action="store_true", help="sweep the threshold of the threshold rule"
    )
    ap.add_argument(
        "--risks",
        help="CSV with empirical risks: column p (no-show probability), optional y (1 = no-show)",
    )
    ap.add_argument("--out", help="write per-session results to this CSV")
    args = ap.parse_args()

    cfg = SessionConfig()
    pool = pd.read_csv(args.risks) if args.risks else None
    if args.sweep:
        policies = {"fixed": fixed_interval()}
        policies.update(
            {
                f"threshold {t:.2f}": threshold_rule(t)
                for t in (0.10, 0.15, 0.20, 0.25, 0.30, 0.40, 0.50)
            }
        )
    else:
        policies = {
            "fixed": fixed_interval(),
            "threshold 0.30": threshold_rule(0.30),
            "cost r=1.0": cost_rule(1.0),
            "cost r=0.5": cost_rule(0.5),
        }

    res = run(cfg, policies, args.reps, args.seed, pool)
    pd.set_option("display.width", 200)
    print(
        f"{args.reps} sessions, {cfg.n_slots} slots x {cfg.slot_min:.0f} min, "
        f"{cfg.n_requests} booking requests per session\n"
    )
    print("Mean +/- 95% CI per session\n", summarize(res, "fixed").to_string(), "\n")
    print(
        "Difference to fixed-interval (paired over the same sessions)\n",
        paired_difference(res, "fixed").to_string(),
    )
    if args.out:
        res.to_csv(args.out, index=False)


if __name__ == "__main__":
    main()
