"""Compare the KPI screen with the simulation on the same booking plans.

Run from the repository root after `ml/apply_decisions.py` has written the decided model's risks:

    python overbooking-service/analysis/kpi_comparison.py

The sessions are those of the simulation's main experiment: the same seed, risk file, decided
settings and number of sessions. Each session is booked once with fixed intervals and once with
the decided rule, and the KPIs of every booking plan are computed three ways:

- KPI screen: the admin service's replay (`overbooking_service.kpi.compute_kpis`).
- Simulation with the screen's assumptions: patients on time, every consultation as long as
  `kpi.service_minutes`.
- Simulation with its own assumptions: arrival offsets and variable consultation times.

The first two must agree; the third shows what the screen's assumptions leave out.
Writes `docs/kpi-comparison.md`.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import simpy

from overbooking_service.config import settings
from overbooking_service.kpi import SlotLoad, compute_kpis

ROOT = Path(__file__).resolve().parents[2]
# The simulation scripts import each other as top-level modules
sys.path.insert(0, str(ROOT / "simulation"))
import clinic_sim as cs  # noqa: E402
import experiments as ex  # noqa: E402

OUT = ROOT / "docs" / "kpi-comparison.md"
# Out-of-fold risks of the decided model, the risks of `docs/results-summary.md`
RISKS = ROOT / "ml" / "data" / "processed" / "risks_decision_model.csv"
# Only differences between times matter, so any day works
DAY_START = datetime(2026, 1, 5, 8, 0)
# Label, field of the KPI screen, field of the simulation
KPIS = [
    ("Patients seen", "patients_seen", "seen"),
    ("Mean wait (min)", "mean_wait_minutes", "mean_wait"),
    ("Idle time (min)", "idle_minutes", "idle"),
    ("Overtime (min)", "overtime_minutes", "overtime"),
    ("Utilization", "utilization", "utilization"),
    ("Overbooked slots", "overbooked_slots", "overbooked_slots"),
]
SCREEN, SIM_ON_TIME, SIM = "screen", "simulation_on_time", "simulation"
TOLERANCE = 1e-9


def screen_kpis(cfg: cs.SessionConfig, plan: list[list[int]], shows: np.ndarray) -> dict:
    """KPIs of a booking plan as the KPI screen computes them."""
    loads = []
    for slot, patients in enumerate(plan):
        start = DAY_START + timedelta(minutes=slot * cfg.slot_min)
        end = start + timedelta(minutes=cfg.slot_min)
        loads.append(SlotLoad(start, end, len(patients), sum(bool(shows[i]) for i in patients)))
    kpis = compute_kpis(loads, settings.kpi.service_minutes)
    return {sim: float(getattr(kpis, field)) for _, field, sim in KPIS}


def simulation_kpis(cfg: cs.SessionConfig, policy, plan: list[list[int]], draws) -> dict:
    result = cs.simulate_session(cfg, policy, draws, booked_slots=plan)
    return {sim: float(result[sim]) for _, _, sim in KPIS}


def on_time(draws):
    """The screen's assumptions: every patient on time, every consultation equally long."""
    return replace(
        draws,
        arrival_offset=np.zeros_like(draws.arrival_offset),
        service=np.full_like(draws.service, settings.kpi.service_minutes),
    )


def run(cfg: cs.SessionConfig, cases: dict, reps: int, pool: pd.DataFrame) -> pd.DataFrame:
    """KPIs of every session and method; `cases` maps name -> (policy, layout)."""
    rows = []
    for rep in range(reps):
        # The draws of the main experiment (`experiments.run_cases`)
        draws = cs.draw_session(cfg, np.random.default_rng([ex.SEED, rep]), pool)
        for case, (policy, layout) in cases.items():
            plan, _ = cs.book(cfg, policy, draws, layout)
            for method, kpis in (
                (SCREEN, screen_kpis(cfg, plan, draws.shows)),
                (SIM_ON_TIME, simulation_kpis(cfg, policy, plan, on_time(draws))),
                (SIM, simulation_kpis(cfg, policy, plan, draws)),
            ):
                rows.append({"rep": rep, "case": case, "method": method, **kpis})
    return pd.DataFrame(rows)


def by_rep(res: pd.DataFrame, case: str, method: str) -> pd.DataFrame:
    return res[(res.case == case) & (res.method == method)].set_index("rep").sort_index()


def interval(diff: pd.Series, fmt: str) -> str:
    half = 1.96 * diff.std(ddof=1) / np.sqrt(len(diff))
    mean = diff.mean()
    return f"{mean:+{fmt}} [{mean - half:+{fmt}}; {mean + half:+{fmt}}]"


def fmt_of(sim: str) -> str:
    return ".3f" if sim == "utilization" else ".2f"


def agreement_table(res: pd.DataFrame, cases: list[str]) -> tuple[str, float]:
    lines = ["| KPI | " + " | ".join(cases) + " |", "|---" * (len(cases) + 1) + "|"]
    largest = 0.0
    for label, _, sim in KPIS:
        cells = []
        for case in cases:
            diff = (by_rep(res, case, SCREEN)[sim] - by_rep(res, case, SIM_ON_TIME)[sim]).abs()
            largest = max(largest, float(diff.max()))
            cells.append(f"{diff.max():.2e}")
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    return "\n".join(lines), largest


def assumption_table(res: pd.DataFrame, case: str) -> str:
    lines = [
        "| KPI | KPI screen | Simulation | Simulation − screen [95% interval] |",
        "|---|---|---|---|",
    ]
    for label, _, sim in KPIS:
        f = fmt_of(sim)
        screen, simulation = by_rep(res, case, SCREEN)[sim], by_rep(res, case, SIM)[sim]
        lines.append(
            f"| {label} | {screen.mean():{f}} | {simulation.mean():{f}} | "
            f"{interval(simulation - screen, f)} |"
        )
    return "\n".join(lines)


def effect_table(res: pd.DataFrame, base: str, rule: str) -> str:
    lines = ["| KPI | KPI screen | Simulation |", "|---|---|---|"]
    for label, _, sim in KPIS:
        f = fmt_of(sim)
        cells = [
            interval(by_rep(res, rule, method)[sim] - by_rep(res, base, method)[sim], f)
            for method in (SCREEN, SIM)
        ]
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def report(res: pd.DataFrame, cfg, d: dict, reps: int, base: str, rule: str) -> str:
    agreement, largest = agreement_table(res, [base, rule])
    verdict = (
        "agree in every session"
        if largest <= TOLERANCE
        else f"differ by up to {largest:.2e}; the definitions are no longer the same"
    )
    versions = (
        f"Python {platform.python_version()}, numpy {np.__version__}, "
        f"pandas {pd.__version__}, simpy {simpy.__version__}"
    )
    return f"""# KPI Screen and Simulation Compared

This file is generated by `overbooking-service/analysis/kpi_comparison.py`; do not edit it by \
hand. {reps} sessions of the simulation's main experiment (seed {ex.SEED}, out-of-fold risks of \
the decided model, the same sessions as `docs/results-summary.md`): {cfg.n_slots} slots \
of {cfg.slot_min:g} min and {cfg.n_requests} booking requests per session; decided rule: \
threshold {round(100 * d["threshold"])}%, no daily overbook limit, \
at most {d["max_per_slot"]} patients per slot, no adjacent overbooked slots, no extra booking \
immediately before lunch, and at most one overbooked slot in the final three. {versions}.

Each session is booked with fixed intervals and with the decided rule. The KPIs of each booking \
plan come from three methods:

- **KPI screen**: the replay of the admin service's KPI screen \
(`overbooking_service.kpi.compute_kpis`): patients on time, every consultation \
{settings.kpi.service_minutes:g} min (`kpi.service_minutes`).
- **Simulation with the screen's assumptions**: the same booking plan in the SimPy model with \
arrival offset 0 and a fixed consultation time of {settings.kpi.service_minutes:g} min.
- **Simulation**: the same booking plan with the simulation's own assumptions (arrival offset \
SD {cfg.punctuality_sd:g} min, truncated-normal consultation time with mean \
{cfg.service_mean:g} min and underlying CV {cfg.service_cv:g}, bounded to \
{cfg.service_min:g}–{cfg.service_max:g} min, {cfg.arrival_grace_min:g} min late-arrival grace).

## 1. Same Assumptions, Same Result

Largest absolute difference between the KPI screen and the simulation with the screen's \
assumptions over all {reps} sessions:

{agreement}

The two methods {verdict}: the KPI screen and the simulation compute the KPIs with the same \
definitions.

## 2. What the Screen's Assumptions Leave Out

Mean per session; the difference is paired over the same sessions.

**{rule}**

{assumption_table(res, rule)}

**{base}**

{assumption_table(res, base)}

Both methods see the same booking plans, so the differences come only from late arrivals and \
consultation times that vary.

## 3. The Rule's Effect as Each Method Reports It

Decided rule minus fixed intervals, mean per session [95% interval]:

{effect_table(res, base, rule)}
"""


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--reps", type=int, default=2000, help="sessions (the main experiment's)")
    ap.add_argument("--risks", type=Path, default=RISKS)
    ap.add_argument("--decisions", type=Path, default=ROOT / "docs" / "decisions.json")
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()

    d = json.loads(args.decisions.read_text(encoding="utf-8"))
    cfg = ex.session_config(d)
    base, rule = ex.BASE_NAME, ex.rule_name(d)
    pool = pd.read_csv(args.risks)
    cases = {
        base: (cs.fixed_interval(), cs.DEFAULT_LAYOUT),
        rule: (ex.rule_of(d), ex.layout_of(d, cfg)),
    }
    res = run(cfg, cases, args.reps, pool)
    args.out.write_text(report(res, cfg, d, args.reps, base, rule), encoding="utf-8")
    print(f"Wrote {args.out}")


if __name__ == "__main__":
    main()
