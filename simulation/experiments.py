"""Replicated, paired simulation experiments for the IEN report.

Adds to clinic_sim.py (which is not changed): many replications on the same random sessions
(common random numbers), 95 % confidence intervals and effect sizes of the paired differences,
a threshold comparison, short-slot and offset templates combined with overbooking,
sensitivity analyses, a hypothetical reminder scenario, the patients above the individual
waiting limit and the number of sessions that each experiment needs.

Session settings, threshold and the waiting limits come from docs/decisions.json; the decided
setting has no daily overbook limit, and every rule keeps the slot rules of clinic_sim.book.

    python simulation/experiments.py            # full run (about a minute)
    python simulation/experiments.py --quick    # small run to check the code
    python simulation/experiments.py --risks ml/data/processed/risks_decision_model.csv

Risks and show-ups come from out-of-sample predictions of all 27 days. Slot length, consultation
time, lateness and demand are decisions or assumptions (docs/decision-list.md).
"""

from __future__ import annotations

import argparse
import json
import platform
from dataclasses import replace
from pathlib import Path

import clinic_sim as cs
import numpy as np
import pandas as pd
import scipy
import simpy
from scipy.stats import binomtest
from sklearn.metrics import roc_auc_score

HERE = Path(__file__).resolve().parent
DOCS = HERE.parent / "docs"
RISKS = HERE.parent / "ml" / "data" / "processed" / "risks_all_days.csv"
OUT = HERE / "results_experiments"
REPORT = DOCS / "experiment-results.md"
SUMMARY = DOCS / "results-summary.md"
METRICS = [
    "seen",
    "mean_wait",
    "max_wait",
    "slot_shift_mean",
    "idle",
    "overtime",
    "utilization",
    "late_rejected",
]
LABELS = {
    "seen": "Patients seen",
    "mean_wait": "Mean wait (min)",
    "max_wait": "Longest wait of a session (min)",
    "slot_shift_mean": "Mean slot shift (min)",
    "idle": "Idle time (min)",
    "overtime": "Overtime (min)",
    "utilization": "Utilization",
    "late_rejected": "Late arrivals rejected",
}
PRIMARY = ["seen", "mean_wait", "idle"]
MARGIN = 0.10  # wanted half width of a 95 % interval, as a share of the difference
SEED = 20261016
MODEL_NAMES = {"random_forest": "Random forest", "decision_tree": "Decision tree"}


def load_decisions(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def session_config(d: dict) -> cs.SessionConfig:
    service_min, service_max = d.get("service_simulation_bounds_min", [5, 15])
    return cs.SessionConfig(
        n_slots=int(d["n_slots"]),
        slot_min=float(d["slot_min"]),
        service_mean=float(d["service_mean_min"]),
        service_cv=float(d["service_cv"]),
        service_min=float(service_min),
        service_max=float(service_max),
        arrival_grace_min=float(d.get("arrival_grace_min", d["slot_min"])),
        wait_limit_min=float(d["individual_wait_limit_min"]),
        punctuality_sd=float(d["lateness_sd_min"]),
        extra_requests=int(d["extra_requests"]),
    )


def run_cases(cases, ref_cfg, reps, seed, pool, transform=None) -> pd.DataFrame:
    """Every case sees the same random session; `cases` maps name -> (cfg, policy, layout)."""
    rows = []
    for rep in range(reps):
        d = cs.draw_session(ref_cfg, np.random.default_rng([seed, rep]), pool)
        if transform is not None:
            d = transform(d, np.random.default_rng([seed, rep, 1]))
        for name, (cfg, policy, layout) in cases.items():
            rows.append(
                {"case": name, "rep": rep, **cs.simulate_session(cfg, policy, d, layout=layout)}
            )
    return pd.DataFrame(rows)


def paired(res: pd.DataFrame, base: str) -> pd.DataFrame:
    """Paired difference to `base`: mean, 95 % CI, relative change and Cohen's d_z."""
    b = res[res.case == base].set_index("rep")
    rows = []
    for name, g in res.groupby("case", sort=False):
        if name == base:
            continue
        g = g.set_index("rep")
        for m in METRICS:
            diff = g[m] - b[m]
            sd = diff.std(ddof=1)
            half = 1.96 * sd / np.sqrt(len(diff))
            rows.append(
                {
                    "case": name,
                    "metric": m,
                    "base_mean": b[m].mean(),
                    "case_mean": g[m].mean(),
                    "diff": diff.mean(),
                    "ci_low": diff.mean() - half,
                    "ci_high": diff.mean() + half,
                    "sd": sd,
                    "rel_pct": (
                        100 * diff.mean() / b[m].mean()
                        if m != "late_rejected" and b[m].mean()
                        else np.nan
                    ),
                    "d_z": diff.mean() / sd if sd > 0 else np.nan,
                }
            )
    return pd.DataFrame(rows)


def means(res: pd.DataFrame) -> pd.DataFrame:
    return res.groupby("case", sort=False)[METRICS + ["overbooked_slots", "deferred"]].mean()


def limit_checks(res: pd.DataFrame) -> pd.DataFrame:
    """Longest wait and the patients above the individual limit, one row per case."""
    rows = []
    for name, g in res.groupby("case", sort=False):
        hit = int((g["long_waits"] > 0).sum())
        exact = binomtest(hit, len(g)).proportion_ci(0.95)  # sessions are independent, patients not
        rows.append(
            {
                "case": name,
                "seen": int(g["seen"].sum()),
                "longest": g["max_wait"].max(),
                "above": int(g["long_waits"].sum()),
                "share_pct": 100 * g["long_waits"].sum() / max(g["seen"].sum(), 1),
                "sessions_pct": 100 * hit / len(g),
                "ci_low": 100 * exact.low,
                "ci_high": 100 * exact.high,
            }
        )
    return pd.DataFrame(rows)


def needed_sessions(tabs: dict, sessions: dict, decided: pd.DataFrame) -> pd.DataFrame:
    """The comparison of each experiment that needs the most sessions: n = (1.96 s / E)^2.

    E is MARGIN x the difference, but at least MARGIN x the decided setting's difference; without
    this floor a setting that changes almost nothing asks for ever more sessions.
    """
    floor = MARGIN * decided.set_index("metric")["diff"].abs()
    rows = []
    for name, tab in tabs.items():
        t = tab[tab.metric.isin(PRIMARY)].reset_index(drop=True)
        margin = np.maximum(MARGIN * t["diff"].abs(), t["metric"].map(floor))
        need = np.ceil((1.96 * t["sd"] / margin) ** 2)
        i = need.idxmax()
        rows.append(
            {
                "experiment": name,
                "sessions": sessions[name],
                "comparison": f"{t.case[i]}: {LABELS[t.metric[i]]}",
                "sd": t.sd[i],
                "margin": margin[i],
                "needed": int(need[i]),
                "half": 1.96 * t.sd[i] / np.sqrt(sessions[name]),
            }
        )
    return pd.DataFrame(rows)


def md_table(df: pd.DataFrame, fmt: str = "{:,.2f}") -> str:
    head = "| " + " | ".join(str(c) for c in df.columns) + " |"
    sep = "|" + "|".join("---" for _ in df.columns) + "|"
    body = [
        "| "
        + " | ".join(fmt.format(v) if isinstance(v, float | np.floating) else str(v) for v in row)
        + " |"
        for row in df.itertuples(index=False)
    ]
    return "\n".join([head, sep, *body])


def format_number(value: float, digits: int, *, signed: bool = False) -> str:
    """Format small simulation metrics without displaying rounded negative zero."""
    if abs(value) < 0.5 * 10**-digits:
        value = 0.0
    return f"{value:+.{digits}f}" if signed else f"{value:.{digits}f}"


def paired_md(tab: pd.DataFrame) -> str:
    """One row per case, one cell per metric: difference [95 % CI] (d_z)."""
    out = []
    for name, g in tab.groupby("case", sort=False):
        row = {"Scenario": name}
        for r in g.itertuples():
            digits = 3 if r.metric == "late_rejected" else 2
            effect = f"{r.d_z:+.2f}" if np.isfinite(r.d_z) else "n/a"
            row[LABELS[r.metric]] = (
                f"{format_number(r.diff, digits, signed=True)} "
                f"[{format_number(r.ci_low, digits, signed=True)}; "
                f"{format_number(r.ci_high, digits, signed=True)}] (d={effect})"
            )
        out.append(row)
    return md_table(pd.DataFrame(out))


def pareto(df: pd.DataFrame) -> pd.Series:
    """Non-dominated cases: more patients seen, less waiting, idle time and overtime."""
    keep = []
    for i, a in df.iterrows():
        dominated = False
        for j, b in df.iterrows():
            if i == j:
                continue
            better = (
                b.seen >= a.seen
                and b.mean_wait <= a.mean_wait
                and b.idle <= a.idle
                and b.overtime <= a.overtime
            )
            strictly = (
                b.seen > a.seen
                or b.mean_wait < a.mean_wait
                or b.idle < a.idle
                or b.overtime < a.overtime
            )
            if better and strictly:
                dominated = True
                break
        keep.append(not dominated)
    return pd.Series(keep, index=df.index)


# --------------------------------------------------------------------------- experiments
def rule_of(d: dict):
    return cs.threshold_rule(d["threshold"], max_per_slot=d["max_per_slot"])


def layout_of(d: dict, cfg: cs.SessionConfig, offset: float = 0.0) -> cs.Layout:
    """Day-wide constraints are applied by book; preserve template offsets."""
    return cs.Layout(offset=offset)


def rule_name(d: dict) -> str:
    return f"Decided setting (threshold {round(100 * d['threshold'])}%)"


BASE_NAME = "Fixed intervals (no rule)"


def exp_main(cfg, pool, reps, d):
    mps = d["max_per_slot"]
    lay = layout_of(d, cfg)
    cases = {
        BASE_NAME: (cfg, cs.fixed_interval(), lay),
        rule_name(d): (cfg, rule_of(d), lay),
        "Threshold 20%": (cfg, cs.threshold_rule(0.20, mps), lay),
        "Threshold 40%": (cfg, cs.threshold_rule(0.40, mps), lay),
        "Cost rule r=0.5": (cfg, cs.cost_rule(0.5, mps), lay),
        "Cost rule r=1.0": (cfg, cs.cost_rule(1.0, mps), lay),
        "Airline rule": (cfg, cs.expected_value_rule(mps), lay),
    }
    res = run_cases(cases, cfg, reps, SEED, pool)
    return res, paired(res, BASE_NAME)


def grid_key(thr: float) -> str:
    return f"thr{round(100 * thr)}"


def exp_grid(cfg, pool, reps, d):
    thresholds = sorted({0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50, d["threshold"]})
    cases = {"fixed": (cfg, cs.fixed_interval(), cs.DEFAULT_LAYOUT)}
    for thr in thresholds:
        cases[grid_key(thr)] = (
            cfg,
            cs.threshold_rule(thr, max_per_slot=d["max_per_slot"]),
            layout_of(d, cfg),
        )
    res = run_cases(cases, cfg, reps, SEED + 1, pool)
    m = means(res)
    m["pareto"] = pareto(m)
    return res, m


def exp_templates(cfg, pool, reps, d):
    n, s = cfg.n_slots, cfg.slot_min
    short = replace(
        cfg, n_slots=round(n * 1.25), slot_min=round(s * 0.8, 2), requests=cfg.n_requests
    )
    cfg = replace(cfg, requests=cfg.n_requests)  # same demand for every layout
    rule, fixed = rule_of(d), cs.fixed_interval()
    base = f"{n}x{s:g} fixed (base)"
    sn, ss = short.n_slots, short.slot_min
    cases = {
        base: (cfg, fixed, cs.DEFAULT_LAYOUT),
        f"{n}x{s:g} + decided setting": (cfg, rule, layout_of(d, cfg)),
        f"{n}x{s:g} + decided setting + offset 0.5": (cfg, rule, layout_of(d, cfg, offset=0.5)),
        f"{sn}x{ss:g} short slots fixed": (short, fixed, cs.DEFAULT_LAYOUT),
        f"{sn}x{ss:g} short slots + decided setting": (short, rule, layout_of(d, short)),
        f"{sn}x{ss:g} short slots + decided setting + offset 0.5": (
            short,
            rule,
            layout_of(d, short, offset=0.5),
        ),
    }
    res = run_cases(cases, cfg, reps, SEED + 2, pool)
    return res, paired(res, base)


def exp_sensitivity(cfg, pool, reps, d):
    tabs, limits = [], []
    lo, hi = d["service_range_min"]
    extra = d["extra_requests"]
    alt_slot = 10.0 if cfg.slot_min != 10.0 else 15.0  # the other usual slot length, same session
    alt_n = round(cfg.n_slots * cfg.slot_min / alt_slot)
    variants = {
        f"Consultation time {lo:g} min": replace(cfg, service_mean=float(lo)),
        f"Consultation time {hi:g} min": replace(cfg, service_mean=float(hi)),
        "Consultation variability 0.3": replace(cfg, service_cv=0.3),
        "Consultation variability 0.8": replace(cfg, service_cv=0.8),
        f"Demand {cfg.n_requests - 4} requests": replace(cfg, requests=cfg.n_requests - 4),
        f"Demand {cfg.n_requests + 4} requests": replace(cfg, requests=cfg.n_requests + 4),
        "Lateness deviation 8 min": replace(cfg, punctuality_sd=8.0),
        f"{alt_slot:g} min slots, {alt_n} slots": replace(
            cfg, slot_min=alt_slot, n_slots=alt_n, requests=alt_n + extra
        ),
    }
    rule = rule_of(d)
    for name, c in {"base": cfg, **variants}.items():
        cases = {
            "fixed": (c, cs.fixed_interval(), cs.DEFAULT_LAYOUT),
            "decided setting": (c, rule, layout_of(d, c)),
        }
        res = run_cases(cases, c, reps, SEED + 3, pool)
        tabs.append(paired(res, "fixed").assign(case=name))
        limits.append(limit_checks(res[res.case == "decided setting"]).assign(case=name))

    def scaled(factor):
        def tf(draws, rng):
            risk = np.clip(draws.risk * factor, 0.0, 0.95)
            return cs.Draws(
                risk,
                rng.random(len(risk)) >= risk,
                draws.arrival_offset,
                draws.service,
                priority_rank=draws.priority_rank,
                life_threatening=draws.life_threatening,
            )

        return tf

    for factor, name in ((0.7, "No-show rate x0.7"), (1.3, "No-show rate x1.3")):
        cases = {
            "fixed": (cfg, cs.fixed_interval(), cs.DEFAULT_LAYOUT),
            "decided setting": (cfg, rule, layout_of(d, cfg)),
        }
        res = run_cases(cases, cfg, reps, SEED + 4, pool, transform=scaled(factor))
        tabs.append(paired(res, "fixed").assign(case=name))
        limits.append(limit_checks(res[res.case == "decided setting"]).assign(case=name))
    return pd.concat(tabs, ignore_index=True), pd.concat(limits, ignore_index=True)


def exp_reminder(cfg, pool, reps, d):
    """Hypothetical: a reminder turns a share of the reminded no-shows into show-ups."""
    rows, tabs, limits = [], [], []
    rule = rule_of(d)
    for effect in (0.0, 0.10, 0.20, 0.30):

        def tf(draws, rng, effect=effect):
            reminded = rng.random(len(draws.risk)) < 0.5  # half of the patients (A/B design)
            flip = reminded & ~draws.shows & (rng.random(len(draws.risk)) < effect)
            risk = np.where(reminded, draws.risk * (1 - effect), draws.risk)
            return cs.Draws(
                risk,
                draws.shows | flip,
                draws.arrival_offset,
                draws.service,
                priority_rank=draws.priority_rank,
                life_threatening=draws.life_threatening,
            )

        cases = {
            "fixed": (cfg, cs.fixed_interval(), cs.DEFAULT_LAYOUT),
            "decided setting": (cfg, rule, layout_of(d, cfg)),
        }
        res = run_cases(cases, cfg, reps, SEED + 5, pool, transform=tf)
        m = means(res)
        for case in m.index:
            rows.append({"reminder effect": f"{int(effect * 100)}%", "policy": case, **m.loc[case]})
        name = f"Reminder effect {int(effect * 100)}%"
        tabs.append(paired(res, "fixed").assign(case=name))
        limits.append(limit_checks(res).assign(case=name))
    return (
        pd.DataFrame(rows),
        pd.concat(tabs, ignore_index=True),
        pd.concat(limits, ignore_index=True),
    )


# --------------------------------------------------------------------------- reports
def assumptions_line(d: dict, cfg: cs.SessionConfig) -> str:
    lo, hi = d["service_range_min"]
    return (
        f"{cfg.n_slots} slots x {cfg.slot_min:g} min, mean consultation "
        f"{cfg.service_mean:g} min truncated-normal mean (sensitivity {lo:g}–{hi:g} min; simulated "
        f"{cfg.service_min:g}–{cfg.service_max:g} min, variability {cfg.service_cv:g}), "
        f"lateness deviation {cfg.punctuality_sd:g} min, {cfg.n_requests} booking requests"
    )


def limit_md(tab: pd.DataFrame, limit: float) -> str:
    rows = [
        {
            "Scenario": r.case,
            "Patients seen": f"{r.seen:,}",
            "Longest wait of all (min)": f"{r.longest:.1f}",
            f"Patients above {limit:g} min": f"{r.above:,}",
            "Share of patients (%)": f"{r.share_pct:.2f}",
            "Sessions with such a patient (%) [95% interval]": (
                f"{r.sessions_pct:.2f} [{r.ci_low:.2f}; {r.ci_high:.2f}]"
            ),
        }
        for r in tab.itertuples()
    ]
    return md_table(pd.DataFrame(rows))


def sessions_md(tab: pd.DataFrame) -> str:
    rows = [
        {
            "Experiment": r.experiment,
            "Comparison that needs the most": r.comparison,
            "s": r.sd,
            "E": r.margin,
            "Sessions needed": f"{r.needed:,}",
            "Sessions run": f"{r.sessions:,}",
            "Half width reached": f"±{r.half:.2f}",
        }
        for r in tab.itertuples()
    ]
    return md_table(pd.DataFrame(rows))


def write_report(
    parts: dict, reps: dict, d: dict, cfg: cs.SessionConfig, pool: pd.DataFrame
) -> None:
    grid = parts["grid"]
    front = grid[grid.pareto & (grid.index != "fixed")].sort_values("seen", ascending=False)
    front = front[~front[["seen", "mean_wait", "idle", "overtime"]].round(2).duplicated()]
    limits = sorted({5.0, 10.0, float(d["mean_wait_target_min"])})
    cons = []
    for limit in limits:
        ok = grid[(grid.mean_wait < limit) & (grid.index != "fixed")]
        if len(ok):
            ranked = ok.sort_values(["seen", "overtime"], ascending=[False, True])
            best = ranked.iloc[0]
            cons.append(
                {
                    "Mean wait target (min)": f"< {limit:.0f}",
                    "Best setting": ranked.index[0],
                    "Seen": best.seen,
                    "Wait": best.mean_wait,
                    "Idle": best.idle,
                    "Overtime": best.overtime,
                }
            )
    cols = ["seen", "mean_wait", "idle", "overtime", "utilization", "overbooked_slots"]
    f = front[cols].reset_index().rename(columns={"case": "Setting"})
    f.columns = [
        "Setting",
        "Seen",
        "Wait min",
        "Idle min",
        "Overtime min",
        "Utilization",
        "Extra slots",
    ]
    sens_rows = []
    for name, g in parts["sens"].groupby("case", sort=False):
        t = g.set_index("metric")
        sens_rows.append(
            {
                "Scenario": name,
                "Seen": f"{t.loc['seen', 'diff']:+.2f}",
                "Wait (min)": f"{t.loc['mean_wait', 'diff']:+.2f}",
                "Idle (min)": f"{t.loc['idle', 'diff']:+.2f}",
                "Overtime (min)": f"{t.loc['overtime', 'diff']:+.2f}",
            }
        )
    rem = parts["reminder"][["reminder effect", "policy", "seen", "mean_wait", "idle", "overtime"]]
    rem.columns = [
        "Reminder effect",
        "Policy",
        "Seen",
        "Wait min",
        "Idle min",
        "Overtime min",
    ]
    model = MODEL_NAMES.get(d["model"], "Random forest (default risk file)")
    limit, others, needed = d["individual_wait_limit_min"], parts["other_limits"], parts["needed"]
    short = needed[needed.needed > needed.sessions].experiment.tolist()
    enough = (
        f"**Too few sessions:** {', '.join(short)}."
        if short
        else "Every experiment runs more sessions than it needs."
    )
    text = f"""# IEN experiment results (generated)

This file is generated by `simulation/experiments.py`; do not edit it by hand. Risk source: **{model}**. Seed {SEED}; Python {platform.python_version()}, numpy {np.__version__}, pandas {pd.__version__}, scipy {scipy.__version__}, simpy {simpy.__version__}. The settings come from `docs/decisions.json`.

**How to read it**

- Risks and show-ups come from real out-of-sample predictions and the real outcomes of the 27 days the model did not see. Session settings: {assumptions_line(d, cfg)}. The means {d["service_range_min"][0]:g} and {d["service_range_min"][1]:g} min are tested in section 4; the mean, bounded distribution, slot length, lateness and demand are **project assumptions** (`docs/decision-list.md`).
- All comparisons are **paired**: every policy sees the same random sessions (common random numbers). Differences are given against the base policy; brackets hold the 95% confidence interval, and `d` is the paired effect size (Cohen's d_z).
- Overbooked slots cannot be adjacent. The slot immediately before lunch is closed to extra bookings, and at most one of the final three slots may be overbooked. Template restrictions also apply.
- Times are minutes per session; "Seen" is the number of patients per session. The slot shift is how long the clinic room stays busy past a slot's planned start because of earlier patients (`docs/kpi-definitions.md`).

## 1. Policy comparison ({reps["main"]} sessions)

{paired_md(parts["main"])}

**Interpretation.** Overbooking raises the number of patients seen and cuts the idle time of the clinic room, but when two patients come to the same slot, the mean wait and, under most policies, the overtime grow as well. The improvement and its cost have to be reported together: the rule is not "free".

## 2. Threshold comparison ({reps["grid"]} sessions)

Every threshold runs without a daily overbook limit, as decided.

The settings below are the **Pareto** settings, which no other setting beats on all four measures (more patients seen; less waiting, idle time and overtime):

{md_table(f)}

The setting that sees the most patients within a given waiting limit:

{md_table(pd.DataFrame(cons)) if cons else "No setting meets the limit."}

{rule_name(d)} is the `{grid_key(d["threshold"])}` row of the comparison. The whole comparison is written to `simulation/results_experiments/grid_means.csv` when the script runs (the CSVs are not committed).

## 3. Templates and short slots + overbooking ({reps["templates"]} sessions)

Every template runs with the same number of requests; differences are against the base.

{paired_md(parts["templates"])}

## 4. Sensitivity analysis ({reps["sens"]} sessions per scenario)

Difference of the decided setting from fixed intervals (paired mean):

{md_table(pd.DataFrame(sens_rows))}

The confidence intervals are written to `simulation/results_experiments/sensitivity.csv`.

## 5. Reminder scenario (hypothetical, {reps["reminder"]} sessions)

**This is an assumption, not a measurement:** the reminder goes to half of the patients and turns the given share of those who would miss their appointment into patients who come. The real effect has to be measured with the A/B test; the dataset's `SMS_received` field does not come from a randomised experiment, so it cannot estimate the effect.

{md_table(rem)}

## 6. Patients above the individual waiting limit ({limit} min)

The policies of section 1:

{limit_md(parts["main_limits"], limit)}

The decided setting under the assumptions of section 4:

{limit_md(parts["sens_limits"], limit)}

In the sessions of sections 2, 3 and 5, {others.above.sum():,} of {others.seen.sum():,} patients wait longer than {limit} min; the longest wait there is {others.longest.max():.1f} min.

**Where long waits come from.** A long wait needs a queue of several patients. Where the mean consultation takes longer than the slot, the room falls behind with every slot, and the last patients of the session wait the longest. The limit is counted, not enforced: no wait is cut and no patient is left out. The interval treats the sessions as independent, not the patients (exact binomial interval). `docs/waiting-time-distribution.md` gives the same check for full days of {2 * cfg.n_slots} slots.

## 7. Number of sessions

One session is one replication. A 95% interval with the half width E needs n ≥ (1.96 · s / E)² sessions (`docs/formulas/probability.md`, section 2), where s is the standard deviation of the paired differences. E is {MARGIN:.0%} of the difference itself, but at least {MARGIN:.0%} of the decided setting's difference in section 1: an error below that has no practical meaning. The three primary measures are checked (patients seen, mean wait, idle time); the table shows the comparison that needs the most sessions in each experiment.

{sessions_md(needed)}

{enough}
"""
    REPORT.write_text(text, encoding="utf-8")
    write_summary(parts, d, cfg, pool, model)


def write_summary(
    parts: dict, d: dict, cfg: cs.SessionConfig, pool: pd.DataFrame, model: str
) -> None:
    """Short, regenerated summary that the hand-written documents point to."""
    tab = parts["main"]
    mine = tab[tab.case == rule_name(d)].set_index("metric")
    sens = parts["sens"]
    lo, hi = d["service_range_min"]
    s_lo = sens[(sens.case == f"Consultation time {lo:g} min") & (sens.metric == "mean_wait")]
    s_hi = sens[(sens.case == f"Consultation time {hi:g} min") & (sens.metric == "mean_wait")]
    wait = mine.loc["mean_wait", "case_mean"]
    mean_wait_target = d["mean_wait_target_min"]
    individual_wait_limit = d["individual_wait_limit_min"]
    ok = wait < mean_wait_target
    check = parts["main_limits"].set_index("case").loc[rule_name(d)]
    rows = []
    for m in METRICS:
        r = mine.loc[m]
        digits = 3 if m == "late_rejected" else 2
        rows.append(
            {
                "Measure": LABELS[m],
                "No rule": format_number(r.base_mean, digits),
                "Decided setting": format_number(r.case_mean, digits),
                "Difference [95% interval]": (
                    f"{format_number(r['diff'], digits, signed=True)} "
                    f"[{format_number(r.ci_low, digits, signed=True)}; "
                    f"{format_number(r.ci_high, digits, signed=True)}]"
                    if m == "late_rejected"
                    else f"{r['diff']:+.2f} [{r.ci_low:+.2f}; {r.ci_high:+.2f}]"
                ),
                "Change": f"{r.rel_pct:+.0f}%" if np.isfinite(r.rel_pct) else "—",
            }
        )
    auc = roc_auc_score(pool["y"], pool["p"])
    text = f"""# Results summary (generated)

This file is generated by `ml/apply_decisions.py` / `simulation/experiments.py`; do not edit it by hand. The hand-written documents take their numbers from here. Details: `docs/experiment-results.md`, `docs/model-comparison.md`.

## Current decided settings

- **Model:** {model}; ROC-AUC **{auc:.3f}** with out-of-fold predictions over the 27 days
- **Rule:** threshold {round(100 * d["threshold"])}%, no daily overbook limit, at most {d["max_per_slot"]} patients per slot, no adjacent overbooked slots, no extra booking immediately before lunch, and at most one overbooked slot in the final three
- **Session:** {assumptions_line(d, cfg)}
- **Mean waiting target:** < {mean_wait_target} min
- **Maximum individual wait:** ≤ {individual_wait_limit} min (checked in `docs/waiting-time-distribution.md`)

## Decided setting against fixed intervals (per session)

{md_table(pd.DataFrame(rows))}

**Mean waiting target check:** mean wait {wait:.2f} min; target < {mean_wait_target} min → **{"within the target" if ok else "OVER THE TARGET"}**.

**Individual limit check:** {check.above:,.0f} of {check.seen:,.0f} patients wait longer than {individual_wait_limit} min; the longest wait of all is {check.longest:.1f} min. `docs/waiting-time-distribution.md` gives the same check for full days.

**Consultation time sensitivity:** with a {lo:g} min consultation the difference in waiting is {s_lo["diff"].iloc[0]:+.2f} min, with {hi:g} min it is {s_hi["diff"].iloc[0]:+.2f} min.
"""
    SUMMARY.write_text(text, encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--quick", action="store_true", help="small run to check the code")
    ap.add_argument("--decisions", type=Path, default=DOCS / "decisions.json")
    ap.add_argument("--risks", type=Path, default=RISKS)
    args = ap.parse_args()
    reps = (
        {"main": 30, "grid": 20, "templates": 30, "sens": 20, "reminder": 20}
        if args.quick
        else {"main": 2000, "grid": 500, "templates": 1000, "sens": 600, "reminder": 600}
    )
    d = load_decisions(args.decisions)
    pool = pd.read_csv(args.risks)
    cfg = session_config(d)
    OUT.mkdir(exist_ok=True)

    parts, others = {}, []
    res, parts["main"] = exp_main(cfg, pool, reps["main"], d)
    parts["main"].to_csv(OUT / "main_paired.csv", index=False)
    parts["main_limits"] = limit_checks(res)
    res, grid = exp_grid(cfg, pool, reps["grid"], d)
    grid.to_csv(OUT / "grid_means.csv")
    parts["grid"], grid_paired = grid, paired(res, "fixed")
    others.append(limit_checks(res))
    res, parts["templates"] = exp_templates(cfg, pool, reps["templates"], d)
    parts["templates"].to_csv(OUT / "templates_paired.csv", index=False)
    others.append(limit_checks(res))
    parts["sens"], parts["sens_limits"] = exp_sensitivity(cfg, pool, reps["sens"], d)
    parts["sens"].to_csv(OUT / "sensitivity.csv", index=False)
    parts["reminder"], reminder_paired, limits = exp_reminder(cfg, pool, reps["reminder"], d)
    parts["reminder"].to_csv(OUT / "reminder_scenario.csv", index=False)
    parts["other_limits"] = pd.concat([*others, limits], ignore_index=True)
    experiments = {
        "1. Policy comparison": (parts["main"], reps["main"]),
        "2. Threshold comparison": (grid_paired, reps["grid"]),
        "3. Templates": (parts["templates"], reps["templates"]),
        "4. Sensitivity analysis": (parts["sens"], reps["sens"]),
        "5. Reminder scenario": (reminder_paired, reps["reminder"]),
    }
    parts["needed"] = needed_sessions(
        {name: tab for name, (tab, _) in experiments.items()},
        {name: n for name, (_, n) in experiments.items()},
        parts["main"][parts["main"].case == rule_name(d)],
    )
    write_report(parts, reps, d, cfg, pool)
    print("Saved:", REPORT, "and", SUMMARY)


if __name__ == "__main__":
    main()
