"""Compare the decided template with its alternatives on identical sessions.

    python compare_templates.py --risks ../../ml/data/processed/risks_random_forest.csv

The template is a decision of the project (docs/decisions.json): it is the marked row, and the other rows
show what a different rule or template would change. The paired differences to the same slots without a rule
are reported with a 95 % confidence interval.
"""

import argparse
import html
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

# Simulation modules live in the parent folder
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import day_by_day  # noqa: E402
from clinic_sim import SessionConfig, draw_session  # noqa: E402
from template_base import REQUESTS, decided_template, decisions, render_html  # noqa: E402

HERE = Path(__file__).parent
RESULTS = HERE / "results"
METRICS = ["seen", "mean_wait", "idle", "overtime", "utilization", "overbooked_slots"]


def evaluate(rows: list[tuple[str, object]], sessions: list, base: SessionConfig) -> pd.DataFrame:
    """Every rule and template on the same sessions; a session is (draws, requests, other risk columns)."""
    return pd.DataFrame(
        {"label": label, "rep": rep, **day_by_day.run_policy(what, base, draws, plen, alt)}
        for rep, (draws, plen, alt) in enumerate(sessions)
        for label, what in rows
    )


def summary(res: pd.DataFrame, baseline: str) -> pd.DataFrame:
    """Means, paired differences to the baseline, the longest wait and the waits above the limit."""
    ref = res[res.label == baseline].set_index("rep")
    out = []
    for label, g in res.groupby("label", sort=False):
        g = g.set_index("rep")
        row = {
            "label": label,
            "longest_wait": g.max_wait.max(),
            "above_limit": g.long_waits.sum(),
            "patients": g.seen.sum(),
        }
        for m in METRICS:
            row[m] = g[m].mean()
            row[m + "_ci"] = 1.96 * g[m].std(ddof=1) / np.sqrt(len(g))
            diff = g[m] - ref[m]
            row[m + "_d"] = diff.mean()
            row[m + "_dci"] = 1.96 * diff.std(ddof=1) / np.sqrt(len(g))
        out.append(row)
    return pd.DataFrame(out).set_index("label")


def fmt(v, ci=None, sign=False):
    s = f"{v:+.1f}" if sign else f"{v:.1f}"
    return s + (f" ±{ci:.1f}" if ci is not None else "")


def comparison_html(
    s: pd.DataFrame, d: dict, intro: str, overall: str = "", extra: str = ""
) -> str:
    """s: summary with the baseline in the first and the decided template in the second row."""
    limit = f"{d['individual_wait_limit_min']:g}"
    head = "".join(
        f"<th>{h}</th>"
        for h in [
            "Rule or template",
            "Patients seen",
            "Mean wait (min)",
            "Longest wait (min)",
            f"Patients above {limit} min",
            "Idle (min)",
            "Overtime (min)",
            "Utilization",
        ]
    )
    body = ""
    for label, r in s.iterrows():
        cls = ' class="decided"' if label == s.index[1] else ""
        mean = {
            m: fmt(r[m], r[m + "_ci"])
            + ("" if label == s.index[0] else f"<br>({fmt(r[m + '_d'], r[m + '_dci'], True)})")
            for m in ("seen", "mean_wait", "idle", "overtime")
        }
        body += (
            f"<tr{cls}><td>{html.escape(label)}</td><td>{mean['seen']}</td><td>{mean['mean_wait']}</td>"
            f"<td>{r['longest_wait']:.1f}</td><td>{r['above_limit']:,.0f} of {r['patients']:,.0f}</td>"
            f"<td>{mean['idle']}</td><td>{mean['overtime']}</td><td>{r['utilization'] * 100:.1f}%</td></tr>"
        )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Template comparison</title><style>
:root{{--bg:#f6f7f9;--card:#fff;--ink:#1d2433;--mute:#667085;--line:#e4e7ec;--mark:#e6f4ea}}
@media (prefers-color-scheme:dark){{:root:not([data-theme=light]){{--bg:#0f141c;--card:#171e29;--ink:#e8ecf3;--mute:#93a0b4;--line:#2a3445;--mark:#173a26}}}}
body{{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,Segoe UI,sans-serif}}main{{max-width:1180px;margin:0 auto;padding:24px 16px}}
h1{{font-size:21px;margin:0 0 4px}}p,small{{color:var(--mute)}}table{{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);font-size:13px}}
th,td{{padding:9px 10px;text-align:right;border-bottom:1px solid var(--line)}}th:first-child,td:first-child{{text-align:left}}td+td{{white-space:nowrap}}th{{color:var(--mute)}}tr.decided td{{background:var(--mark);font-weight:600}}
.wrap{{overflow-x:auto}}{day_by_day.CSS}</style></head><body><main><a class="backbtn" href="../../output/index.html">&larr; Back to Main page</a><h1>Template comparison</h1>
<h2>Overall</h2>{overall}<h3>All rules and templates, per clinic session</h3><p>{intro}</p>
<p>The template is decided (docs/decisions.json) and is the marked row; the other rows show what a different rule or template would change. Decided waiting limits: a mean wait below {d["mean_wait_target_min"]:g} min and no patient above {limit} min; longer waits are counted here, not cut. Overtime has no limit.</p>
<div class="wrap"><table><tr>{head}</tr>{body}</table></div>
<p><small>Results hold for the simulation parameters in clinic_sim.py.</small></p>{extra}</main></body></html>"""


def main() -> None:
    ap = argparse.ArgumentParser()
    _proc = HERE.parents[1] / "ml" / "data" / "processed"
    ap.add_argument(
        "--risks",
        default=str(
            _proc / "risks_all_days.csv"
            if (_proc / "risks_all_days.csv").exists()
            else _proc / "risks_random_forest.csv"
        ),
    )
    ap.add_argument("--reps", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    d = decisions()
    base = SessionConfig(requests=REQUESTS, wait_limit_min=d["individual_wait_limit_min"])
    pool = pd.read_csv(args.risks) if Path(args.risks).exists() else None
    real_days = pool is not None and "AppointmentDay" in pool.columns
    if real_days:
        pool["AppointmentDay"] = pd.to_datetime(pool["AppointmentDay"])
        pool["ScheduledDay"] = pd.to_datetime(pool["ScheduledDay"])
    print(
        "Risk source:", "random forest predictions" if pool is not None else "synthetic Beta risks"
    )
    if real_days:
        by_date = day_by_day.build_sessions(pool, base)
        sessions = [s for key in by_date for s in by_date[key]]
        intro = (
            f"Built from every real appointment record: {len(pool):,} appointments on {len(by_date)} days dealt to {len(sessions):,} clinic sessions "
            f"of up to {REQUESTS} booking requests"
        )
        print(
            f"Real appointment records: {len(pool):,} appointments, {len(by_date)} days, {len(sessions):,} clinic sessions"
        )
    else:
        # every rule and template gets the same requests, attendance, arrival offsets and service times
        sessions = [
            (draw_session(base, np.random.default_rng([args.seed, rep]), pool), REQUESTS, {})
            for rep in range(args.reps)
        ]
        intro = f"{args.reps} simulated sessions, {REQUESTS} booking requests per session"
    intro += (
        "; identical sessions for every row. Values per session: mean ±95% CI "
        "(difference to the same slots without a rule)."
    )

    rows = day_by_day.scenarios(has_paper_risk=bool(sessions[0][2]))
    labels = [label for label, _ in rows]
    res = evaluate(rows, sessions, base)
    s = summary(res, labels[0])
    overall = extra = ""
    if real_days:
        data = day_by_day.compute(res, [date for date in by_date for _ in by_date[date]])
        overall = day_by_day.overall_cards(labels, data)
        extra = day_by_day.section_html(labels, data, "random forest")

    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "comparison.html").write_text(
        comparison_html(s, d, intro, overall, extra), encoding="utf-8"
    )
    s.to_csv(RESULTS / "results.csv")
    columns = ["seen", "mean_wait", "longest_wait", "above_limit", "idle", "overtime"]
    print(s[columns].round(2).to_string())

    # the decided template for the main page
    decided = decided_template()
    r = s.loc[labels[1]]
    info = {
        "template": decided.name,
        "threshold": decided.threshold,
        "slots": decided.n_slots,
        "slot_min": decided.slot_min,
        "requests": REQUESTS,
        "sessions": len(sessions),
        "metrics": {m: round(float(r[m]), 3) for m in METRICS},
        "vs_no_rule": {m: round(float(r[m + "_d"]), 3) for m in METRICS},
    }
    (RESULTS / "decided.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    print("\nSaved:", RESULTS / "comparison.html", "and", render_html(decided))


if __name__ == "__main__":
    main()
