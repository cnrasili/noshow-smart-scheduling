"""Waiting-time distribution of the decided policy: tails, long waits and the cost per extra patient.

The mean wait hides the patients who wait long. This script simulates the same sessions with fixed
intervals and with the decided rule (common random numbers) and looks at every single patient:
percentiles, shares above 5, 10, 15 and 60 minutes, sessions exceeding the individual 60-minute
ceiling, who waits (overbooked slots or not) and what one extra patient costs. The last section
runs the replication test of the simulation screen for the same check on full days (about two
minutes; --quick leaves it out). Output: docs/waiting-time-distribution.md

    python simulation/wait_distribution.py [--risks PATH] [--quick]
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from itertools import repeat
from pathlib import Path

import app
import clinic_sim as cs
import experiments as ex
import numpy as np
import pandas as pd
from scipy.stats import binomtest

HERE = Path(__file__).resolve().parent
REPORT = HERE.parent / "docs" / "waiting-time-distribution.md"
CUTS = (5, 10, 15, 60)
GAMMA = 0.10  # defaults of the replication test on the simulation screen
ALPHA = 0.05 / len(app.REP_PRIMARY)
FULL_DAY = {  # measure of the replication test: (label, decimals)
    "seen": ("Patients seen (room and day)", 2),
    "mean_wait": ("Mean wait (min)", 2),
    "max_wait": ("Longest wait of a room's day (min)", 2),
    "long_waits": ("Patients above {limit:g} min ({days} days)", 1),
    "long_share": ("Share of patients above {limit:g} min (%)", 3),
    "long_waits_noon": ("Above {limit:g} min because of the lunch break ({days} days)", 1),
}


def collect(cfg, policy, reps, seed, pool, layout=cs.DEFAULT_LAYOUT):
    """Every seen patient's wait and the per-session totals."""
    rows, sessions = [], []
    for rep in range(reps):
        d = cs.draw_session(cfg, np.random.default_rng([seed, rep]), pool)
        res = cs.simulate_session(cfg, policy, d, detail=True, layout=layout)
        waits = [x["start"] - max(x["appointment"], x["arrival"]) for x in res["detail"]]
        for x, w in zip(res["detail"], waits, strict=True):
            rows.append({"rep": rep, "wait": w, "overbooked": x["overbooked"]})
        sessions.append(
            {
                "rep": rep,
                "seen": res["seen"],
                "total_wait": float(sum(waits)),
                "max_wait": float(max(waits, default=0.0)),
                "overtime": res["overtime"],
            }
        )
    return pd.DataFrame(rows), pd.DataFrame(sessions)


def summary(w: pd.Series) -> dict:
    out = {
        "Patients (total)": len(w),
        "Mean (min)": w.mean(),
        "Median (min)": w.median(),
        "90% (min)": w.quantile(0.90),
        "95% (min)": w.quantile(0.95),
        "99% (min)": w.quantile(0.99),
        "Longest (min)": w.max(),
    }
    for c in CUTS:
        out[f"> {c} min (%)"] = 100 * float((w > c).mean())
    return out


def session_bound(hit: int, sessions: int) -> float:
    """Exact one-sided 95 % upper limit (%) for the share of sessions with a too long wait."""
    exact = binomtest(hit, sessions, alternative="less").proportion_ci(0.95)
    return 100 * exact.high


def screen_settings(d: dict) -> dict:
    """The decided setting as the simulation screen sends it: a day of two sessions."""
    return {
        "day": "all",
        "risk": "rf",
        "rule": {"type": d["rule"], "threshold": d["threshold"], "max_per_slot": d["max_per_slot"]},
        "template": {"n_slots": 2 * d["n_slots"], "slot_min": d["slot_min"]},
        "session": {
            "requests": 2 * (d["n_slots"] + d["extra_requests"]),
            "service_mean": d["service_mean_min"],
            "service_cv": d["service_cv"],
            "lateness_sd": d["lateness_sd_min"],
        },
    }


def full_day_test(cfg: dict) -> tuple[list[np.ndarray], dict]:
    """Replication test of the simulation screen: pilot, pass count, then the missing passes."""
    app.pool()  # a missing risk file is reported here, not in a worker
    with ProcessPoolExecutor(app.REP_WORKERS) as workers:

        def run(start: int, stop: int) -> list[np.ndarray]:
            passes = range(start, stop)
            return list(workers.map(app.full_data_pass, repeat(cfg), repeat(ex.SEED), passes))

        passes = run(0, app.REP_PILOT)
        plan = app.replication_plan(passes, GAMMA, ALPHA)
        wanted = plan["R"]
        while len(passes) < wanted:
            passes += run(len(passes), wanted)
            wanted = app.next_pass_count(passes, GAMMA, ALPHA)
    return passes, app.replication_result(passes, plan, ALPHA)


def full_day_text(passes: list[np.ndarray], result: dict, d: dict) -> str:
    """Section on the individual limit for full days."""
    limit = d["individual_wait_limit_min"]
    keys = list(app.REP_METRICS)
    found = {m["key"]: m for m in result["metrics"]}

    def under_rule(p: np.ndarray, key: str) -> np.ndarray:
        i = 1 + keys.index(key)
        return p[:, i] + p[:, i + len(keys)]  # difference + baseline

    counts = [under_rule(p, "long_waits").mean() for p in passes]
    longest = max(under_rule(p, "max_wait").max() for p in passes)
    rows = []
    for key, (label, digits) in FULL_DAY.items():
        m = found[key]
        low, high = (ex.format_number(m[k], digits, signed=True) for k in ("lo", "hi"))
        rows.append(
            {
                "Measure": label.format(limit=limit, days=result["G"]),
                "No rule": f"{m['base_mean']:.{digits}f}",
                "Decided setting": f"{m['rule_mean']:.{digits}f}",
                f"Difference [{100 * (1 - ALPHA):.1f}% interval]": (
                    f"{ex.format_number(m['diff'], digits, signed=True)} [{low}; {high}]"
                ),
            }
        )
    long, noon = found["long_waits"], found["long_waits_noon"]
    seen = found["seen"]["rule_mean"] * result["sessions"]
    return f"""All appointments of the {result["G"]} days are dealt to clinic rooms with {2 * d["n_slots"]} slots, {2 * (d["n_slots"] + d["extra_requests"])} requests and a lunch break, in the order in which they were booked. One pass through the data gives {result["sessions"]:,} room days; consultation times, arrivals and the dealing are random, so one pass is not enough. The numbers are means over **{result["R"]} passes**. This is the replication test of the simulation screen with its default settings: the pass count follows from `docs/formulas/probability.md`, section 2, and the interval is the 95% interval for three primary measures together (Bonferroni) over the days.

{ex.md_table(pd.DataFrame(rows))}

- With the rule, **{long["rule_mean"]:.1f} of about {seen:,.0f} patients ({found["long_share"]["rule_mean"]:.3f}%)** wait longer than {limit} min on average; the passes lie between {min(counts):.0f} and {max(counts):.0f}. The longest wait of all passes is {longest:.1f} min. Without the rule the mean is {long["base_mean"]:.1f}.
- **Queue:** {long["rule_mean"] - noon["rule_mean"]:.1f} of them wait because earlier patients delay the room. Appointments booked long before the visit have the higher risks and take the first slots, so most extra bookings lie in the morning, and the queue grows until noon.
- **Lunch break:** {noon["rule_mean"]:.1f} of them come after 12:00 for a morning slot, when the last patient of the morning has already been seen, and wait until 13:00. This also happens without the rule ({noon["base_mean"]:.1f}).
- These patients are counted, not removed: no wait is cut, the clock is not reset at noon, and no booking or queue rule is added for them."""


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--risks", type=Path, default=ex.RISKS)
    ap.add_argument("--decisions", type=Path, default=ex.DOCS / "decisions.json")
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args()
    d = ex.load_decisions(args.decisions)
    cfg = ex.session_config(d)
    pool = pd.read_csv(args.risks)
    reps = 100 if args.quick else 3000

    fw, fs = collect(cfg, cs.fixed_interval(), reps, ex.SEED + 7, pool)
    rw, rs = collect(cfg, ex.rule_of(d), reps, ex.SEED + 7, pool, ex.layout_of(d, cfg))

    tab = pd.DataFrame(
        {
            "Fixed intervals": summary(fw["wait"]),
            ex.rule_name(d): summary(rw["wait"]),
            "Rule, patients in overbooked slots": summary(rw.loc[rw.overbooked, "wait"]),
            "Rule, other patients": summary(rw.loc[~rw.overbooked, "wait"]),
        }
    ).T.reset_index(names="Group")
    tab["Patients (total)"] = tab["Patients (total)"].astype(int)

    extra = rs["seen"].mean() - fs["seen"].mean()
    dwait = rs["total_wait"].mean() - fs["total_wait"].mean()
    dover = rs["overtime"].mean() - fs["overtime"].mean()
    individual_limit = d["individual_wait_limit_min"]
    mean_target = d["mean_wait_target_min"]
    over_15 = 100 * float((rw["wait"] > mean_target).mean())
    long_f, long_r = (int((w["wait"] > individual_limit).sum()) for w in (fw, rw))
    hit = int((rs["max_wait"] > individual_limit).sum())
    full = (
        "Left out in this run (`--quick`)."
        if args.quick
        else full_day_text(*full_day_test(screen_settings(d)), d)
    )
    text = f"""# Waiting-time distribution and cost–benefit (generated)

This file is generated by `simulation/wait_distribution.py`; do not edit it by hand. The settings come from `docs/decisions.json`: {ex.assumptions_line(d, cfg)}. {reps} paired sessions; every row is the wait of one **patient** (patients seen).

## 1. Distribution

{ex.md_table(tab)}

Wait = start of the consultation − max(appointment time, patient's arrival). The **mean target is below {mean_target} min**. Individual waits may exceed 15 min, but must not exceed {individual_limit} min.

- Under the rule, **{over_15:.2f}%** of patients wait longer than 15 min; this is allowed if their wait stays within 60 min.
- **{long_r:,} of {len(rw):,}** patients ({100 * long_r / len(rw):.2f}%) wait longer than {individual_limit} min under the rule, {long_f:,} of {len(fw):,} with fixed intervals.
- {hit:,} of the {reps:,} sessions have such a patient under the rule. The share of such sessions is therefore at most **{session_bound(hit, reps):.2f}%** (exact 95% upper limit). This sets the number of sessions: showing a share below 0.1% needs at least ln 0.05 / ln 0.999 = 2,995 sessions without such a patient.
- Patients in overbooked slots wait longer on average and exceed 15 min more often (third row).

## 2. Cost per extra patient (per session)

| Item | Fixed intervals | Decided setting | Difference |
|---|---|---|---|
| Patients seen | {fs["seen"].mean():.2f} | {rs["seen"].mean():.2f} | {extra:+.2f} |
| Total patient waiting time (patient-min) | {fs["total_wait"].mean():.1f} | {rs["total_wait"].mean():.1f} | {dwait:+.1f} |
| Overtime (min) | {fs["overtime"].mean():.2f} | {rs["overtime"].mean():.2f} | {dover:+.2f} |

The rule sees **{extra:.2f} extra patients** per session; the cost is **{dwait:.1f} patient-minutes** of extra waiting in total and **{dover:.2f} min** of overtime. Per extra patient that is about **{dwait / extra:.1f} min** of total waiting and about **{dover / extra:.2f} min** of overtime.

These figures depend on the simulation assumptions; `docs/experiment-results.md` section 4 shows how the consultation time, demand and lateness change them.

## 3. Individual limit on full days

{full}
"""
    REPORT.write_text(text, encoding="utf-8")
    print("Saved:", REPORT)
    print(tab.round(2).to_string(index=False))


if __name__ == "__main__":
    main()
