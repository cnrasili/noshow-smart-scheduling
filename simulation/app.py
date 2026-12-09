"""Interactive daily simulation: choose a date, risk source, booking rule and template,
then SimPy assigns that day's real appointment records across a synthetic 08:00–17:00 schedule.

    python app.py              # opens the simulation in its own window (like a desktop program)
    python app.py --browser    # open it in a normal browser tab instead
    python app.py --no-open    # only start the server
    python app.py --port 8800  # another port

The window is Edge or Chrome in "app mode": no address bar and no tabs, so nothing else of the web distracts you.
Closing the window stops the program.

Needs ml/data/processed/risks_all_days.csv (created by ml/build_reports.py). Stop the server with Ctrl+C.

The baseline is always "no rule": fixed 15-minute slots, one patient per slot. The default day has 32 slots
and 40 booking requests. Both runs see the same patients, show-ups, lateness and consultation lengths (common
random numbers), so every difference comes from your choices.
"""

import argparse
import dataclasses
import json
import mimetypes
import os
import shutil
import subprocess
import tempfile
import threading
import time
import webbrowser
from datetime import datetime, timedelta
from datetime import time as time_of_day
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
import pandas as pd
from clinic_sim import (
    Layout,
    SessionConfig,
    book,
    cost_rule,
    draw_session,
    expected_value_rule,
    fixed_interval,
    simulate_session,
    threshold_rule,
)
from database_plan import PlanAssignment, persist_and_load_plan
from sklearn.metrics import roc_auc_score

HERE = Path(__file__).resolve().parent
UI = HERE / "ui" / "app.html"
OUT = HERE / "output"
SIMULATION_EMERGENCIES = HERE / "data" / "synthetic_emergency_events.csv"
RISKS = HERE.parent / "ml" / "data" / "processed" / "risks_all_days.csv"
SOURCES = {  # key: (column, label)
    "rf": ("p", "Random forest"),
    "lr": ("p_lr", "Logistic regression"),
    "r1": ("p_r1", "Rule R1: patient history"),
    "r2": ("p_r2", "Rule R2: gender"),
    "r3": ("p_r3", "Rule R3: age group"),
    "r4": ("p_r4", "Rule R4: combined rules"),
    "paper": ("p_paper", "Paper-style classifier (rebalanced training)"),
}
RISK_COLUMNS = ["p", "p_lr", "p_r1", "p_r2", "p_r3", "p_r4", "p_paper"]
_pool = None
_lock = threading.Lock()


class ScreenError(ValueError):
    """Error whose Turkish message is shown on the simulation screen as it is."""


def plan_save_error(exc: Exception) -> str:
    """Turkish screen message for a failed database plan save."""
    if isinstance(exc.__cause__, ImportError):
        return (
            "Planı veritabanına kaydetmek için veritabanı paketi gerekli: depo kökünde "
            "pip install -e db komutunu çalıştırın (Python 3.12 veya üstü)."
        )
    if "dataset_appointments" in str(exc):
        return (
            "Bu günün randevuları veritabanında bulunamadı; önce veri setini veritabanına yükleyin."
        )
    try:
        from sqlalchemy.exc import OperationalError, ProgrammingError
    except ImportError:
        return f"Plan veritabanına kaydedilemedi: {exc}"
    if isinstance(exc, OperationalError):
        return "Veritabanına bağlanılamadı. Veritabanının çalıştığını (Docker) ve DATABASE_URL ayarını kontrol edin."
    if isinstance(exc, ProgrammingError):
        return "Veritabanında simülasyon tabloları bulunamadı; önce veritabanı migration'larını çalıştırın."
    return f"Plan veritabanına kaydedilemedi: {exc}"


def save_plan(**kwargs):
    """Save a simulation plan and report a failure in Turkish."""
    # Fail after 5 s instead of hanging when the database is down
    os.environ.setdefault("PGCONNECT_TIMEOUT", "5")
    try:
        return persist_and_load_plan(**kwargs)
    except Exception as exc:
        raise ScreenError(plan_save_error(exc)) from exc


def error_response(exc: Exception) -> tuple[int, dict]:
    """HTTP status and Turkish error body for the simulation screen."""
    if isinstance(exc, ScreenError):
        return 400, {"error": str(exc)}
    return 500, {"error": f"Beklenmeyen bir hata oluştu ({type(exc).__name__}: {exc})"}


def pool() -> pd.DataFrame:
    global _pool
    with _lock:
        if _pool is None:
            if not RISKS.exists():
                raise SystemExit(
                    f"{RISKS} not found. Run ml/build_reports.py first (it needs the Kaggle data in ml/data/raw)."
                )
            _pool = pd.read_csv(RISKS, parse_dates=["ScheduledDay", "AppointmentDay"])
            for c in RISK_COLUMNS:
                if c not in _pool.columns:
                    raise SystemExit(
                        f"Column {c} missing in {RISKS.name}. Re-run ml/build_reports.py."
                    )
        return _pool


def synthetic_emergency_events() -> list[dict]:
    columns = {
        "event_id",
        "appointment_date",
        "kind",
        "arrival_time",
        "duration_min",
        "session_index",
        "synthetic",
    }
    data = pd.read_csv(SIMULATION_EMERGENCIES, dtype=str, keep_default_na=False)
    if not columns.issubset(data.columns):
        raise ScreenError("Sentetik acil vaka dosyasında gerekli sütunlar eksik.")
    if data["event_id"].duplicated().any() or data["appointment_date"].duplicated().any():
        raise ScreenError(
            "Sentetik acil vaka dosyasında her kaydın kimliği ve tarihi tekil olmalı."
        )

    events = []
    for row in data.to_dict("records"):
        if row["kind"] != "life_threatening" or row["synthetic"].lower() != "true":
            raise ScreenError("Acil vaka kayıtları sentetik ve hayatı tehdit eden vakalar olmalı.")
        try:
            event_date = pd.Timestamp(row["appointment_date"]).strftime("%Y-%m-%d")
            time_text = row["arrival_time"]
            parsed_time = datetime.strptime(time_text, "%H:%M")
            arrival = parsed_time.hour * 60 + parsed_time.minute - 8 * 60
            duration = float(row["duration_min"])
            session_index = int(row["session_index"])
        except (TypeError, ValueError) as exc:
            raise ScreenError(
                "Sentetik acil vaka dosyasında geçersiz bir tarih, saat ya da süre var."
            ) from exc
        if not 0 <= arrival < 540 or 240 <= arrival < 300:
            raise ScreenError(
                "Sentetik acil vakanın saati mesai içinde ve öğle arası dışında olmalı."
            )
        if not 3 <= duration <= 15 or session_index < 0:
            raise ScreenError(
                "Sentetik acil vakanın süresi 3–15 dakika, oturum numarası 0 ya da daha "
                "büyük olmalı."
            )
        events.append(
            {
                "event_id": row["event_id"],
                "date": event_date,
                "kind": row["kind"],
                "time": time_text,
                "arrival": float(arrival),
                "duration": duration,
                "session_index": session_index,
                "synthetic": True,
            }
        )
    return events


def emergency_for_date(date) -> dict | None:
    date_text = pd.Timestamp(date).strftime("%Y-%m-%d")
    return next(
        (event for event in synthetic_emergency_events() if event["date"] == date_text), None
    )


# ---------------------------------------------------------------------------------------------- configuration
def build_policy(rule: dict):
    kind = rule.get("type", "none")
    cap = int(rule.get("max_per_slot", 2))
    limit = int(rule.get("daily_limit", 8))
    if kind == "threshold":
        return threshold_rule(float(rule.get("threshold", 0.3)), cap, limit)
    if kind == "cost":
        return cost_rule(float(rule.get("r", 0.5)), cap, limit)
    if kind == "ev":
        return expected_value_rule(cap, limit)
    return fixed_interval()


def build_layout(t: dict) -> Layout:
    n = int(t.get("n_slots", 32))
    buffer = t.get("buffer")
    zone = t.get("zone_start")
    zone_end = t.get("zone_end")
    overbook_slots = None
    if zone or zone_end:
        first_overbook_slot = int(zone) - 1 if zone else 0
        last_overbook_slot = min(int(zone_end), n) if zone_end else n
        overbook_slots = frozenset(range(first_overbook_slot, last_overbook_slot))
    return Layout(
        blocked=frozenset([int(buffer) - 1] if buffer else []),
        overbook_slots=overbook_slots,
        offset=float(t.get("offset", 0.0)),
    )


def session_config(cfg: dict) -> SessionConfig:
    s, t = cfg.get("session", {}), cfg.get("template", {})
    n_slots = int(t.get("n_slots", 32))
    slot_min = float(t.get("slot_min", 15))
    lunch_after = 240.0
    lunch_duration = 60.0
    available_slots = int(lunch_after // slot_min) + int((480 - lunch_after) // slot_min)
    if n_slots > available_slots:
        raise ScreenError(
            f"{n_slots} slot, {slot_min:g} dakikalık slotlarla 08:00–17:00 arasına "
            f"(12:00–13:00 öğle arası hariç) sığmıyor; en fazla {available_slots} slot olabilir."
        )
    return SessionConfig(
        n_slots=n_slots,
        slot_min=slot_min,
        lunch_after_min=lunch_after,
        lunch_duration_min=lunch_duration,
        service_mean=float(s.get("service_mean", 7.5)),
        service_cv=float(s.get("service_cv", 0.5)),
        punctuality_sd=float(s.get("lateness_sd", 4)),
        requests=int(s.get("requests", 40)),
    )


def deal_sessions(day: pd.DataFrame, requests: int, seed: int):
    """All records of a date dealt to sessions of `requests` booking requests, in real booking order."""
    idx = np.random.default_rng(seed).permutation(len(day))
    for s, start in enumerate(range(0, len(day), requests)):
        yield (
            s,
            day.iloc[np.sort(idx[start : start + requests])].sort_values(
                "ScheduledDay", kind="stable"
            ),
        )


# ---------------------------------------------------------------------------------------------- simulation
def empty_acc():
    return {
        "appointments": 0,
        "seen": 0,
        "booked": 0,
        "late_rejected": 0,
        "noslot": 0,
        "wait_min": 0.0,
        "idle_min": 0.0,
        "ot_min": 0.0,
        "busy": 0.0,
        "ob_slots": 0,
        "sessions": 0,
        "planned_min": 0.0,
    }


def add(acc, r, n_requests, session_min):
    acc["appointments"] += n_requests
    acc["seen"] += r["seen"]
    acc["booked"] += r["booked"]
    acc["late_rejected"] += r["late_rejected"]
    acc["noslot"] += r["deferred"]
    acc["wait_min"] += r["mean_wait"] * r["seen"]
    acc["idle_min"] += r["idle"]
    acc["ot_min"] += r["overtime"]
    acc["busy"] += r["utilization"] * session_min
    acc["ob_slots"] += r["overbooked_slots"]
    acc["sessions"] += 1
    acc["planned_min"] += session_min


def kpis(a):
    return {
        "appointments": a["appointments"],
        "seen": a["seen"],
        "noshow": a["booked"] - a["seen"] - a["late_rejected"],
        "late_rejected": a["late_rejected"],
        "noslot": a["noslot"],
        "wait": a["wait_min"] / max(a["seen"], 1),
        "wait_h": a["wait_min"] / 60,
        "idle_h": a["idle_min"] / 60,
        "ot_h": a["ot_min"] / 60,
        "utilization": a["busy"] / max(a["planned_min"], 1),
        "ob_slots": a["ob_slots"],
        "sessions": a["sessions"],
    }


def simulate_dates(
    dates,
    cfg: dict,
    detail: bool,
    persist_plan: bool = False,
):
    risk_col = SOURCES[cfg.get("risk", "rf")][0]
    base_cfg = session_config(cfg)
    rule_cfg = base_cfg
    base_layout, rule_layout = Layout(), build_layout(cfg.get("template", {}))
    base_cfg = dataclasses.replace(
        base_cfg, n_slots=32, slot_min=15.0
    )  # baseline template: 32 x 15 min across the full clinic day, no rule
    policy = build_policy(cfg.get("rule", {}))
    seed0 = int(cfg.get("session", {}).get("seed", 0))
    data = pool()
    per_day, records, emergency_events, tot0, tot1 = [], [], [], empty_acc(), empty_acc()
    simulation_run_id = None
    effective_emergency = None
    for date in dates:
        data_emergency = emergency_for_date(date) if detail else None
        day = data[data["AppointmentDay"] == date]
        seed = int(pd.Timestamp(date).strftime("%Y%m%d")) + seed0
        rng = np.random.default_rng(seed + 1)
        a0, a1 = empty_acc(), empty_acc()

        def simulate_part(
            s,
            part,
            draws,
            c0,
            c1,
            day_accumulators,
            totals,
            stored_plans=None,
            emergency_event=None,
        ):
            session_emergency = (
                {key: emergency_event[key] for key in ("arrival", "duration")}
                if emergency_event is not None and s == emergency_event["session_index"]
                else None
            )
            plan_kwargs = (
                (
                    {
                        "booked_slots": stored_plans[0].booked_slots,
                        "appointment_times": stored_plans[0].appointment_minutes,
                    },
                    {
                        "booked_slots": stored_plans[1].booked_slots,
                        "appointment_times": stored_plans[1].appointment_minutes,
                    },
                )
                if stored_plans is not None
                else ({}, {})
            )
            r0 = simulate_session(
                c0,
                fixed_interval(),
                draws,
                detail=detail,
                layout=base_layout,
                emergency=session_emergency,
                **plan_kwargs[0],
            )
            r1 = simulate_session(
                c1,
                policy,
                draws,
                detail=detail,
                layout=rule_layout,
                emergency=session_emergency,
                **plan_kwargs[1],
            )
            if session_emergency is not None:

                def event_for(result):
                    event = result["emergency"].copy()
                    interrupted = event["interrupted_patient"]
                    event["interrupted_appointment_id"] = (
                        int(part.iloc[interrupted]["AppointmentID"])
                        if interrupted is not None
                        else None
                    )
                    return event

                emergency_events.append(
                    {
                        "session": s,
                        "event_id": emergency_event["event_id"],
                        "date": emergency_event["date"],
                        "baseline": event_for(r0),
                        "rule": event_for(r1),
                    }
                )
            for acc, tot, r, c in (
                (day_accumulators[0], totals[0], r0, base_cfg),
                (day_accumulators[1], totals[1], r1, rule_cfg),
            ):
                add(acc, r, len(part), c.session_min)
                add(tot, r, len(part), c.session_min)
            if detail:
                rows = [[-1, None, None, None, 0] * 2 for _ in range(len(part))]
                service_intervals = {
                    0: [[] for _ in range(len(part))],
                    5: [[] for _ in range(len(part))],
                }
                interruption_counts = {0: [0] * len(part), 5: [0] * len(part)}
                for off, r in ((0, r0), (5, r1)):
                    extra_bookings = set(r["extra_bookings"])
                    for p in r["detail"]:
                        rows[p["patient"]][off : off + 5] = [
                            p["slot"],
                            round(max(p["appointment"], p["arrival"]), 1),
                            round(p["start"], 1),
                            round(p["end"], 1),
                            int(p["patient"] in extra_bookings),
                        ]
                        service_intervals[off][p["patient"]] = [
                            [round(start, 1), round(end, 1)]
                            for start, end in p["service_intervals"]
                        ]
                        interruption_counts[off][p["patient"]] = p["interruptions"]
                    for i, slot in r["no_shows"]:
                        rows[i][off] = int(slot)
                    for i, slot, _, arrival in r["late_rejected_patients"]:
                        rows[i][off : off + 2] = [int(slot), round(arrival, 1)]
                    for i in extra_bookings:
                        rows[i][off + 4] = 1
                for i, (_, rec) in enumerate(part.iterrows()):
                    records.append(
                        [
                            int(rec["AppointmentID"]),
                            rec["ScheduledDay"].strftime("%m-%d %H:%M"),
                            int(rec["Age"]),
                            int(rec["LeadDays"]),
                            *[round(float(rec[c]), 3) for c in RISK_COLUMNS],
                            int(rec["y"]),
                            s,
                            *rows[i],
                            service_intervals[0][i],
                            service_intervals[5][i],
                            interruption_counts[0][i],
                            interruption_counts[5][i],
                        ]
                    )

        if persist_plan:
            prepared = []
            assignment_rows = []
            appointment_numbers_by_session = {}
            for s, part in deal_sessions(day, rule_cfg.n_requests, seed):
                c0 = dataclasses.replace(base_cfg, requests=len(part))
                c1 = dataclasses.replace(rule_cfg, requests=len(part))
                draws = dataclasses.replace(
                    draw_session(c0, rng, None),
                    risk=part[risk_col].to_numpy(),
                    shows=(part["y"].to_numpy() == 0),
                )
                appointment_numbers = [int(value) for value in part["AppointmentID"]]
                appointment_numbers_by_session[s] = appointment_numbers
                prepared.append((s, part, draws, c0, c1))

                for policy_key, session_policy, session_cfg, layout in (
                    ("baseline", fixed_interval(), c0, base_layout),
                    ("rule", policy, c1, rule_layout),
                ):
                    slots, _ = book(session_cfg, session_policy, draws, layout)
                    by_patient = {}
                    for slot_index, patients in enumerate(slots):
                        for position_in_slot, patient_index in enumerate(patients):
                            scheduled_at = datetime.combine(
                                pd.Timestamp(date).date(), time_of_day(8)
                            ) + timedelta(
                                minutes=session_cfg.slot_time_min(
                                    slot_index, position_in_slot, layout.offset
                                )
                            )
                            by_patient[patient_index] = (
                                slot_index,
                                position_in_slot,
                                scheduled_at,
                            )
                    for patient_index, appointment_number in enumerate(appointment_numbers):
                        slot = by_patient.get(patient_index)
                        assignment_rows.append(
                            PlanAssignment(
                                policy_key=policy_key,
                                session_index=s,
                                appointment_number=appointment_number,
                                slot_index=None if slot is None else slot[0],
                                position_in_slot=None if slot is None else slot[1],
                                scheduled_at=None if slot is None else slot[2],
                            )
                        )

            simulation_run_id, stored_plans, stored_parameters = save_plan(
                appointment_date=pd.Timestamp(date).date(),
                parameters={
                    "request": {k: v for k, v in cfg.items() if k != "persist_plan"},
                    "session_start": "08:00",
                    "clinic_end": "17:00",
                    "lunch_after_min": rule_cfg.lunch_after_min,
                    "lunch_duration_min": rule_cfg.lunch_duration_min,
                    "baseline_template": {
                        "n_slots": base_cfg.n_slots,
                        "slot_min": base_cfg.slot_min,
                    },
                    "emergency_event": data_emergency,
                },
                appointment_numbers_by_session=appointment_numbers_by_session,
                assignments=assignment_rows,
                slot_counts={"baseline": base_cfg.n_slots, "rule": rule_cfg.n_slots},
            )
            if data_emergency is not None:
                stored_event = stored_parameters.get("emergency_event")
                if (
                    not isinstance(stored_event, dict)
                    or stored_event.get("event_id") != data_emergency["event_id"]
                    or stored_event.get("kind") != "life_threatening"
                ):
                    raise ScreenError(
                        "Kaydedilen simülasyon koşusunda acil vaka bilgisi bulunamadı."
                    )
                effective_emergency = stored_event
            else:
                effective_emergency = None
            for s, part, draws, c0, c1 in prepared:
                simulate_part(
                    s,
                    part,
                    draws,
                    c0,
                    c1,
                    (a0, a1),
                    (tot0, tot1),
                    (stored_plans[("baseline", s)], stored_plans[("rule", s)]),
                    emergency_event=effective_emergency,
                )
        else:
            effective_emergency = data_emergency
            for s, part in deal_sessions(day, rule_cfg.n_requests, seed):
                c0 = dataclasses.replace(base_cfg, requests=len(part))
                c1 = dataclasses.replace(rule_cfg, requests=len(part))
                draws = dataclasses.replace(
                    draw_session(c0, rng, None),
                    risk=part[risk_col].to_numpy(),
                    shows=(part["y"].to_numpy() == 0),
                )
                simulate_part(
                    s,
                    part,
                    draws,
                    c0,
                    c1,
                    (a0, a1),
                    (tot0, tot1),
                    emergency_event=effective_emergency,
                )
        per_day.append(
            {"date": f"{pd.Timestamp(date):%d %b %Y}", "baseline": kpis(a0), "rule": kpis(a1)}
        )
    return (
        per_day,
        kpis(tot0),
        kpis(tot1),
        records,
        emergency_events,
        base_cfg,
        rule_cfg,
        risk_col,
        simulation_run_id,
        effective_emergency,
    )


def risk_stats(dates, risk_col: str, rule: dict):
    d = pool()[pool()["AppointmentDay"].isin(dates)]
    thr = float(rule.get("threshold", 0.5)) if rule.get("type") == "threshold" else None
    out = {
        "n": int(len(d)),
        "no_show_rate": float(d["y"].mean()),
        "mean_risk": float(d[risk_col].mean()),
        "auc": float(roc_auc_score(d["y"], d[risk_col])) if d["y"].nunique() > 1 else None,
        "max_risk": float(d[risk_col].max()),
    }
    if thr is not None:
        out["threshold"] = thr
        out["flagged_share"] = float((d[risk_col] >= thr).mean())
    return out


def prediction_stats(dates, risk_col: str) -> dict:
    """Summaries for the confidence-interval and distribution charts of the Statistics card.

    Per source: n, mean and standard deviation of the predicted no-show probability, the
    observed no-show count, and the mean and standard deviation of the paired difference
    y - p (observed minus predicted, per appointment). The calibration-in-the-large interval
    is mean(y - p) +/- z * sd(y - p) / sqrt(n); it covers 0 when the source is calibrated
    on average. For the selected source also histogram counts by outcome and percentiles,
    so the screen can draw intervals for any alpha without another run.
    """
    d = pool()[pool()["AppointmentDay"].isin(dates)]
    y = d["y"].to_numpy()
    many = len(d) > 1
    sources = {
        k: {
            "n": int(len(d)),
            "mean": float(d[col].mean()),
            "sd": float(d[col].std(ddof=1)) if many else 0.0,
            "observed": int(y.sum()),
            "diff_mean": float((y - d[col].to_numpy()).mean()) if len(d) else 0.0,
            "diff_sd": float((y - d[col].to_numpy()).std(ddof=1)) if many else 0.0,
        }
        for k, (col, _) in SOURCES.items()
    }
    p = d[risk_col].to_numpy()
    edges = np.linspace(0.0, 1.0, 41)
    return {
        "sources": sources,
        "bins": edges.tolist(),
        "hist_show": np.histogram(p[y == 0], bins=edges)[0].tolist(),
        "hist_noshow": np.histogram(p[y == 1], bins=edges)[0].tolist(),
        "percentiles": np.percentile(p, np.arange(0, 100.25, 0.25)).tolist() if len(p) else [],
    }


def run(cfg: dict) -> dict:
    started = time.time()
    data = pool()
    all_dates = sorted(data["AppointmentDay"].unique())
    day = cfg.get("day", "all")
    dates = all_dates if day == "all" else [pd.Timestamp(day)]
    detail = day != "all"
    persist_plan = bool(cfg.get("persist_plan", False))
    if persist_plan and not detail:
        raise ScreenError("DB planı kaydetmek için tek gün seçin.")
    (
        per_day,
        base,
        rule,
        records,
        emergency_events,
        base_cfg,
        rule_cfg,
        risk_col,
        simulation_run_id,
        effective_emergency,
    ) = simulate_dates(dates, cfg, detail, persist_plan=persist_plan)
    return {
        "baseline": base,
        "rule": rule,
        "per_day": per_day,
        "records": records,
        "session_min": {"baseline": base_cfg.session_min, "rule": rule_cfg.session_min},
        "session_wall_min": {
            "baseline": base_cfg.session_wall_min,
            "rule": rule_cfg.session_wall_min,
        },
        "risk": risk_stats(dates, risk_col, cfg.get("rule", {})),
        "stats": prediction_stats(dates, risk_col),
        "days": len(dates),
        "requests": rule_cfg.n_requests,
        "simulation_run_id": simulation_run_id,
        "emergency": {
            "enabled": effective_emergency is not None,
            "event_id": effective_emergency["event_id"] if effective_emergency else None,
            "date": effective_emergency["date"] if effective_emergency else None,
            "time": effective_emergency["time"] if effective_emergency else None,
            "duration": effective_emergency["duration"] if effective_emergency else None,
            "events": emergency_events,
        },
        "seconds": round(time.time() - started, 1),
    }


def meta() -> dict:
    d = pool()
    dates = sorted(d["AppointmentDay"].unique())
    aucs = {k: float(roc_auc_score(d["y"], d[col])) for k, (col, _) in SOURCES.items()}
    means = {k: float(d[col].mean()) for k, (col, _) in SOURCES.items()}
    return {
        "dates": [pd.Timestamp(x).strftime("%Y-%m-%d") for x in dates],
        "synthetic_emergency_events": synthetic_emergency_events(),
        "records": int(len(d)),
        "no_show_rate": float(d["y"].mean()),
        "sources": {
            k: {"label": lab, "auc": aucs[k], "mean": means[k]} for k, (_, lab) in SOURCES.items()
        },
    }


# ---------------------------------------------------------------------------------------------- replication test
REP_METRICS = {
    "seen": "Görülen hasta",
    "mean_wait": "Ortalama bekleme (dk)",
    "idle": "Boş oda süresi (dk)",
    "overtime": "Mesai aşımı (dk)",
    "utilization": "Oda doluluğu",
    "late_rejected": "Geç gelip reddedilen",
    "deferred": "Yeri olmayan",
}
REP_PRIMARY = ["seen", "mean_wait", "idle"]
REP_MAX = 20000
_rep_jobs: dict[int, dict] = {}
_rep_lock = threading.Lock()


def replication_sessions(cfg: dict, reps: int, seed: int, job: dict | None = None) -> pd.DataFrame:
    """`reps` independent sessions with the screen's settings, each run without and with the rule.

    A session is a random sample of `requests` real appointments of the selected day(s), in booking
    order, with fresh random service times and lateness; both policies see the same session
    (common random numbers), so the per-session differences are paired.
    """
    risk_col = SOURCES[cfg.get("risk", "rf")][0]
    rule_cfg = session_config(cfg)
    base_cfg = dataclasses.replace(rule_cfg, n_slots=32, slot_min=15.0)
    base_layout, rule_layout = Layout(), build_layout(cfg.get("template", {}))
    policy = build_policy(cfg.get("rule", {}))
    data = pool()
    day = cfg.get("day", "all")
    if day != "all":
        data = data[data["AppointmentDay"] == pd.Timestamp(day)]
    n = min(rule_cfg.n_requests, len(data))
    if n == 0:
        raise ScreenError("Seçilen günde randevu yok.")
    c0 = dataclasses.replace(base_cfg, requests=n)
    c1 = dataclasses.replace(rule_cfg, requests=n)
    sched = data["ScheduledDay"].to_numpy()
    risk = data[risk_col].to_numpy()
    shows = data["y"].to_numpy() == 0
    keys = list(REP_METRICS)
    out = np.empty((reps, 2, len(keys)))
    for i in range(reps):
        if job is not None and job.get("cancel"):
            raise ScreenError("Test durduruldu.")
        rng = np.random.default_rng([seed, i])
        idx = rng.choice(len(data), n, replace=False)
        idx = idx[np.argsort(sched[idx], kind="stable")]
        draws = dataclasses.replace(draw_session(c0, rng, None), risk=risk[idx], shows=shows[idx])
        r0 = simulate_session(c0, fixed_interval(), draws, layout=base_layout)
        r1 = simulate_session(c1, policy, draws, layout=rule_layout)
        out[i, 0] = [r0[k] for k in keys]
        out[i, 1] = [r1[k] for k in keys]
        if job is not None and i % 25 == 0:
            job["done"] = i
            time.sleep(0.001)  # let the page's other requests through
    base = pd.DataFrame(out[:, 0], columns=keys)
    rule = pd.DataFrame(out[:, 1], columns=keys)
    return pd.concat({"base": base, "rule": rule}, axis=1)


def replication_stats(res: pd.DataFrame, alpha: float, gamma: float, bonferroni: bool) -> dict:
    """Paired-difference statistics per KPI, required replications and the convergence trace."""
    from scipy import stats

    R = len(res)
    a = alpha / len(REP_PRIMARY) if bonferroni else alpha
    tcrit = float(stats.t.ppf(1 - a / 2, R - 1))
    rows = []
    for k, label in REP_METRICS.items():
        b, r = res["base"][k].to_numpy(), res["rule"][k].to_numpy()
        d = r - b
        mean, sd = float(d.mean()), float(d.std(ddof=1))
        se = sd / np.sqrt(R)
        half = tcrit * se
        tstat = mean / se if se > 0 else None
        p = float(2 * stats.t.sf(abs(tstat), R - 1)) if tstat is not None else None
        need = None
        if mean != 0 and sd > 0:
            need = int(np.ceil((tcrit * sd / (gamma * abs(mean))) ** 2))
        rows.append(
            {
                "key": k,
                "label": label,
                "primary": k in REP_PRIMARY,
                "base_mean": float(b.mean()),
                "base_sd": float(b.std(ddof=1)),
                "rule_mean": float(r.mean()),
                "rule_sd": float(r.std(ddof=1)),
                "diff": mean,
                "sd": sd,
                "se": se,
                "lo": mean - half,
                "hi": mean + half,
                "half": half,
                "rel": half / abs(mean) if mean else None,
                "t": tstat,
                "p": p,
                "d_z": mean / sd if sd > 0 else None,
                "q05": float(np.quantile(d, 0.05)),
                "q50": float(np.quantile(d, 0.5)),
                "q95": float(np.quantile(d, 0.95)),
                "need_R": need,
            }
        )
    # convergence of the primary KPIs: running mean and half width at ~60 checkpoints
    step = max(10, R // 60)
    points = sorted({*range(step, R + 1, step), R})
    trace = {}
    for k in REP_PRIMARY:
        d = (res["rule"][k] - res["base"][k]).to_numpy()
        cs_, cs2 = np.cumsum(d), np.cumsum(d * d)
        pts = []
        for n in points:
            if n < 2:
                continue
            m = cs_[n - 1] / n
            var = max((cs2[n - 1] - n * m * m) / (n - 1), 0.0)
            h = float(stats.t.ppf(1 - a / 2, n - 1)) * np.sqrt(var / n)
            pts.append([n, float(m), float(h)])
        trace[k] = pts
    prim = [x for x in rows if x["primary"]]
    met = all(x["rel"] is not None and x["rel"] <= gamma for x in prim)
    stable = None
    for i in range(len(points)):
        if all(
            all(abs(p[1]) > 0 and p[2] / abs(p[1]) <= gamma for p in trace[k][i:])
            for k in REP_PRIMARY
        ):
            stable = trace[REP_PRIMARY[0]][i][0]
            break
    return {
        "R": R,
        "alpha": alpha,
        "alpha_used": a,
        "bonferroni": bonferroni,
        "t_crit": tcrit,
        "gamma": gamma,
        "metrics": rows,
        "trace": trace,
        "criterion_met": met,
        "stable_R": stable,
        "need_R": max((x["need_R"] or 0) for x in prim),
    }


def start_replication(body: dict) -> dict:
    cfg = body.get("cfg", {})
    reps = int(body.get("reps", 2000))
    if not 2 <= reps <= REP_MAX:
        raise ScreenError(f"Replikasyon sayısı 2 ile {REP_MAX} arasında olmalı.")
    alpha = float(body.get("alpha", 0.05))
    gamma = float(body.get("gamma", 0.05))
    bonferroni = bool(body.get("bonferroni", True))
    seed = int(cfg.get("session", {}).get("seed", 0)) + 20261016
    session_config(cfg)  # report a bad template now, not in the worker
    with _rep_lock:
        for j in _rep_jobs.values():
            j["cancel"] = True  # one test at a time
        job_id = max(_rep_jobs, default=0) + 1
        job = {"id": job_id, "state": "running", "done": 0, "total": reps, "started": time.time()}
        _rep_jobs.clear()
        _rep_jobs[job_id] = job

    def work():
        try:
            res = replication_sessions(cfg, reps, seed, job)
            job["result"] = replication_stats(res, alpha, gamma, bonferroni)
            job["result"]["seconds"] = round(time.time() - job["started"], 1)
            job["result"]["cfg"] = cfg
            job["done"] = reps
            job["state"] = "done"
        except Exception as exc:
            job["state"] = "error"
            job["error"] = error_response(exc)[1]["error"]

    threading.Thread(target=work, daemon=True).start()
    return {"job": job_id}


def replication_status(job_id: int) -> tuple[int, dict]:
    job = _rep_jobs.get(job_id)
    if job is None:
        return 404, {"error": "Test bulunamadı."}
    return 200, {k: v for k, v in job.items() if k not in ("cancel", "started")}


def meta_response() -> tuple[int, dict]:
    """HTTP status and body of the screen's start data, with errors in Turkish."""
    try:
        return 200, meta()
    except Exception as exc:
        return error_response(exc)


# ---------------------------------------------------------------------------------------------- server
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            return self.send(200, UI.read_bytes(), "text/html; charset=utf-8")
        if path == "/api/meta":
            return self.send(*meta_response())
        if path == "/api/replication":
            query = dict(
                p.split("=", 1) for p in self.path.partition("?")[2].split("&") if "=" in p
            )
            try:
                return self.send(*replication_status(int(query.get("job", 0))))
            except ValueError:
                return self.send(400, {"error": "Geçersiz test numarası."})
        if path.startswith("/output/"):  # the static result pages, so the Back buttons keep working
            f = (OUT / path[len("/output/") :]).resolve()
            if OUT.resolve() in f.parents and f.is_file():
                return self.send(
                    200,
                    f.read_bytes(),
                    mimetypes.guess_type(str(f))[0] or "application/octet-stream",
                )
        self.send(404, {"error": "not found"})

    def do_POST(self):
        if self.path not in ("/api/run", "/api/replication", "/api/replication/cancel"):
            return self.send(404, {"error": "not found"})
        try:
            cfg = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or "{}")
            if self.path == "/api/replication":
                return self.send(200, start_replication(cfg))
            if self.path == "/api/replication/cancel":
                for job in _rep_jobs.values():
                    job["cancel"] = True
                return self.send(200, {"ok": True})
            self.send(200, run(cfg))
        except (
            Exception
        ) as exc:  # report the problem to the page instead of dropping the connection
            self.send(*error_response(exc))


def find_app_browser():
    """Edge or Chrome, which can open a page as a standalone window (app mode)."""
    candidates = [
        os.path.expandvars(p)
        for p in (
            r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
            r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
            r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
            r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
            r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe",
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        )
    ]
    candidates += [shutil.which(n) or "" for n in ("msedge", "google-chrome", "chromium", "chrome")]
    return next((c for c in candidates if c and Path(c).exists()), None)


def open_window(url: str):
    """Start the page as a separate app window. Returns (process, profile dir) or (None, None) when no Edge/Chrome is found."""
    exe = find_app_browser()
    if not exe:
        return None, None
    profile = tempfile.mkdtemp(
        prefix="noshow-sim-"
    )  # own profile: the process lives exactly as long as the window
    proc = subprocess.Popen(
        [
            exe,
            f"--app={url}?app=1",
            f"--user-data-dir={profile}",
            "--window-size=1700,1000",
            "--no-first-run",
            "--no-default-browser-check",
        ]
    )
    return proc, profile


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--port", type=int, default=8770)
    ap.add_argument("--no-open", action="store_true", help="only start the server")
    ap.add_argument(
        "--browser",
        action="store_true",
        help="open in a normal browser tab instead of an app window",
    )
    args = ap.parse_args()
    pool()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    url = f"http://127.0.0.1:{args.port}/"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    print(f"Interactive simulation running at {url}")
    proc = profile = None
    if not args.no_open and not args.browser:
        proc, profile = open_window(url)
    try:
        if proc is not None:
            print(
                "Opened in its own window. Close the window to stop the program (or press Ctrl+C here)."
            )
            proc.wait()
            print("Window closed.")
        else:
            if not args.no_open:
                webbrowser.open(url)
            print("Press Ctrl+C to stop.")
            while thread.is_alive():
                thread.join(1)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        if proc is not None and proc.poll() is None:
            proc.terminate()
        if profile:
            shutil.rmtree(profile, ignore_errors=True)
        print("Stopped.")


if __name__ == "__main__":
    main()
