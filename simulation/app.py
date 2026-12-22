"""Interactive daily simulation: choose a date, risk source, booking rule and template,
then SimPy assigns that day's real appointment records across a synthetic 08:00–17:00 schedule.

    python app.py              # opens the simulation in its own window (like a desktop program)
    python app.py --browser    # open it in a normal browser tab instead
    python app.py --no-open    # only start the server
    python app.py --port 8800  # another port

The window is Edge or Chrome in "app mode": no address bar and no tabs, so nothing else of the web distracts you.
Closing the window stops the program.

Needs ml/data/processed/risks_all_days.csv (created by ml/build_reports.py). Stop the server with Ctrl+C.

The baseline is always "no rule": fixed 12-minute slots, one patient per slot. The default day has 40 slots
and 50 booking requests. Both runs see the same patients, show-ups, lateness and consultation lengths (common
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
from itertools import groupby
from pathlib import Path
from urllib.parse import parse_qs

import interpret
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
    lunch_break_after_noon_work,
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
# Default full clinic day (08:00-17:00, lunch 12:00-13:00): 40 slots of 12 minutes, 50 booking
# requests (25 % excess demand), no daily overbook limit; consultation mean 10.7 min, underlying SD 4.64 min.
BASELINE_N_SLOTS, BASELINE_SLOT_MIN = 40, 12.0
DEFAULT_REQUESTS = 50
DEFAULT_SERVICE_MEAN, DEFAULT_SERVICE_CV = 10.7, 4.64 / 10.7
# Columns of a day record: the room, then per plan the slot (+ ready, start, end, extra booking)
# and the consultation times
ROOM, ROOM_COLUMNS = 12, {"baseline": (13, 23), "rule": (18, 24)}
SESSION_COUNTS = (
    "long_waits",
    "long_waits_noon",
    "extra_booked",
    "extra_seen",
    "extra_filled",
    "extra_morning",
)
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


def decisions() -> dict:
    """Decided values of the project (docs/decisions.json)."""
    return json.loads((HERE.parent / "docs" / "decisions.json").read_text(encoding="utf-8"))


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
    if kind == "threshold":
        return threshold_rule(float(rule.get("threshold", 0.3)), cap)
    if kind == "cost":
        return cost_rule(float(rule.get("r", 0.5)), cap)
    if kind == "ev":
        return expected_value_rule(cap)
    return fixed_interval()


def build_layout(t: dict) -> Layout:
    n = int(t.get("n_slots", BASELINE_N_SLOTS))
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
    n_slots = int(t.get("n_slots", BASELINE_N_SLOTS))
    slot_min = float(t.get("slot_min", BASELINE_SLOT_MIN))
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
        service_mean=float(s.get("service_mean", DEFAULT_SERVICE_MEAN)),
        service_cv=float(s.get("service_cv", DEFAULT_SERVICE_CV)),
        punctuality_sd=float(s.get("lateness_sd", 4)),
        requests=int(s.get("requests", DEFAULT_REQUESTS)),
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
        "max_wait": 0.0,
        "idle_min": 0.0,
        "ot_min": 0.0,
        "busy": 0.0,
        "ob_slots": 0,
        "both_attend_slots": 0,
        "used_slots": 0,
        "shifted_slots": 0,
        "slot_shift_sum": 0.0,
        "slot_shift_max": 0.0,
        "planned_shift_count": 0,
        "planned_shift_sum": 0.0,
        "planned_shift_max": 0.0,
        "delay_sum": 0.0,
        "delay_max": 0.0,
        "rejection_reasons": {},
        "rejections_available": True,
        "sessions": 0,
        "planned_min": 0.0,
        **dict.fromkeys(SESSION_COUNTS, 0),
    }


def session_counts(r: dict, cfg: SessionConfig, wait_limit: float) -> dict:
    """Waits above the limit and the outcome of the extra bookings of one session."""
    noon = cfg.lunch_break[0] if cfg.lunch_break else 0.0  # a half day has no morning part
    long = [p for p in r["detail"] if p["start"] - max(p["appointment"], p["arrival"]) > wait_limit]
    extra = set(r["extra_bookings"])
    extra_slots = {p["patient"]: p["slot"] for p in r["detail"] if p["patient"] in extra}
    first_slots = {p["slot"] for p in r["detail"] if p["patient"] not in extra}
    return {
        "long_waits": len(long),
        "long_waits_noon": int(sum(p["appointment"] < noon <= p["arrival"] for p in long)),
        "extra_booked": len(extra),
        "extra_seen": len(extra_slots),
        "extra_filled": len(set(extra_slots.values()) - first_slots),
        "extra_morning": sum(r["appointment_minutes"][i] < noon for i in extra),
    }


def add(acc, r, n_requests, session_min):
    acc["appointments"] += n_requests
    acc["seen"] += r["seen"]
    acc["booked"] += r["booked"]
    acc["late_rejected"] += r["late_rejected"]
    acc["noslot"] += r["deferred"]
    acc["wait_min"] += r["mean_wait"] * r["seen"]
    acc["max_wait"] = max(acc["max_wait"], r["max_wait"])
    acc["idle_min"] += r["idle"]
    acc["ot_min"] += r["overtime"]
    planned_min = r.get("planned_min", session_min)
    acc["busy"] += r["utilization"] * planned_min
    acc["ob_slots"] += r["overbooked_slots"]
    for key in (
        "both_attend_slots",
        "used_slots",
        "shifted_slots",
        "slot_shift_sum",
        "planned_shift_count",
        "planned_shift_sum",
        "delay_sum",
        *SESSION_COUNTS,
    ):
        acc[key] += r[key]
    for key in ("slot_shift_max", "planned_shift_max", "delay_max"):
        acc[key] = max(acc[key], r[key])
    reasons = r.get("rejection_reasons")
    if reasons is None:
        acc["rejections_available"] = False
    else:
        for reason, count in reasons.items():
            acc["rejection_reasons"][reason] = acc["rejection_reasons"].get(reason, 0) + count
    acc["sessions"] += 1
    acc["planned_min"] += planned_min


def kpis(a):
    return {
        "appointments": a["appointments"],
        "seen": a["seen"],
        "noshow": a["booked"] - a["seen"] - a["late_rejected"],
        "late_rejected": a["late_rejected"],
        "noslot": a["noslot"],
        "wait": a["wait_min"] / max(a["seen"], 1),
        "max_wait": a["max_wait"],
        "wait_h": a["wait_min"] / 60,
        "idle_h": a["idle_min"] / 60,
        "ot_h": a["ot_min"] / 60,
        "utilization": a["busy"] / max(a["planned_min"], 1),
        "ob_slots": a["ob_slots"],
        "both_attend_slots": a["both_attend_slots"],
        "shifted_slots": a["shifted_slots"],
        "slot_shift_mean": a["slot_shift_sum"] / max(a["used_slots"], 1),
        "slot_shift_max": a["slot_shift_max"],
        "planned_shift_count": a["planned_shift_count"],
        "planned_shift_mean": a["planned_shift_sum"] / max(a["planned_shift_count"], 1),
        "planned_shift_max": a["planned_shift_max"],
        "delay_mean": a["delay_sum"] / max(a["seen"], 1),
        "delay_max": a["delay_max"],
        "rejection_reasons": a["rejection_reasons"] if a["rejections_available"] else None,
        "sessions": a["sessions"],
        **{key: a[key] for key in SESSION_COUNTS},
    }


def simulate_dates(
    dates,
    cfg: dict,
    detail: bool,
    persist_plan: bool = False,
    room_rejections: dict | None = None,
    room_shifts: dict | None = None,
):
    risk_col = SOURCES[cfg.get("risk", "rf")][0]
    base_cfg = session_config(cfg)
    rule_cfg = base_cfg
    base_layout, rule_layout = Layout(), build_layout(cfg.get("template", {}))
    base_cfg = dataclasses.replace(
        base_cfg, n_slots=BASELINE_N_SLOTS, slot_min=BASELINE_SLOT_MIN
    )  # baseline template: 40 x 12 min across the full clinic day, no rule
    policy = build_policy(cfg.get("rule", {}))
    wait_limit = decisions()["individual_wait_limit_min"]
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
                detail=True,
                layout=base_layout,
                emergency=session_emergency,
                **plan_kwargs[0],
            )
            r1 = simulate_session(
                c1,
                policy,
                draws,
                detail=True,
                layout=rule_layout,
                emergency=session_emergency,
                **plan_kwargs[1],
            )
            r0.update(session_counts(r0, c0, wait_limit))
            r1.update(session_counts(r1, c1, wait_limit))
            if room_rejections is not None and detail:
                room_rejections[s] = {
                    "baseline": r0["rejection_reasons"],
                    "rule": r1["rejection_reasons"],
                }
            if room_shifts is not None and detail:
                room_shifts[s] = {"baseline": r0["slot_shifts"], "rule": r1["slot_shifts"]}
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
                            r0["appointment_minutes"].get(i),
                            r1["appointment_minutes"].get(i),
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
            {
                "date": f"{pd.Timestamp(date):%d %b %Y}",
                "iso_date": f"{pd.Timestamp(date):%Y-%m-%d}",
                "baseline": kpis(a0),
                "rule": kpis(a1),
            }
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


def auc(d: pd.DataFrame, risk_col: str) -> float | None:
    """AUC of one risk source; None when every appointment has the same outcome."""
    return float(roc_auc_score(d["y"], d[risk_col])) if d["y"].nunique() > 1 else None


def risk_stats(dates, risk_col: str, rule: dict):
    d = pool()[pool()["AppointmentDay"].isin(dates)]
    thr = float(rule.get("threshold", 0.5)) if rule.get("type") == "threshold" else None
    out = {
        "n": int(len(d)),
        "no_show_rate": float(d["y"].mean()),
        "mean_risk": float(d[risk_col].mean()),
        "auc": auc(d, risk_col),
        "max_risk": float(d[risk_col].max()),
    }
    if thr is not None:
        out["threshold"] = thr
        out["flagged_share"] = float((d[risk_col] >= thr).mean())
    return out


def prediction_stats(dates, risk_col: str) -> dict:
    """Summaries for the confidence-interval and distribution charts of the Statistics card.

    Per source: n, mean and standard deviation of the predicted no-show probability, AUC, the
    observed no-show count, and the mean and standard deviation of the paired difference
    y - p (observed minus predicted, per appointment). The calibration-in-the-large interval
    is mean(y - p) +/- z * sd(y - p) / sqrt(n); it covers 0 when the source is calibrated
    on average. For the selected source also histogram counts and mean by outcome and percentiles,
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
            "auc": auc(d, col),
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
        "mean_show": float(p[y == 0].mean()) if (y == 0).any() else None,
        "mean_noshow": float(p[y == 1].mean()) if (y == 1).any() else None,
        "percentiles": np.percentile(p, np.arange(0, 100.25, 0.25)).tolist() if len(p) else [],
    }


def calibration_stats(risk_col: str = "p", level: float = 0.95) -> dict:
    """95 % confidence intervals of the mean prediction error (observed - predicted, percentage points).

    Per day: t interval, mean +/- t(n-1) * sd / sqrt(n); a day with fewer than two appointments
    or no spread gets no interval. All days together: appointment-weighted mean with a
    cluster-robust standard error that treats each day as a cluster (CR1), t(G-1) with G days.
    """
    from scipy import stats

    data = pool()
    err = (data["y"] - data[risk_col]) * 100.0
    day = data["AppointmentDay"].dt.normalize()
    q = 1 - (1 - level) / 2
    days = []
    for date, e in err.groupby(day):
        n = len(e)
        mean, sd = float(e.mean()), float(e.std(ddof=1)) if n > 1 else 0.0
        row = {"date": pd.Timestamp(date).strftime("%Y-%m-%d"), "n": n, "mean": mean}
        if n > 1 and sd > 0:
            df = n - 1
            se = sd / np.sqrt(n)
            half = float(stats.t.ppf(q, df)) * se
            row.update(se=se, df=df, lo=mean - half, hi=mean + half)
        days.append(row)
    n, groups = len(err), len(days)
    mean = float(err.mean())
    overall = {"n": n, "days": groups, "mean": mean}
    if groups > 1:
        resid = (err - mean).groupby(day).sum()
        se = float(np.sqrt(groups / (groups - 1) * (resid**2).sum()) / n)
        if se > 0:
            half = float(stats.t.ppf(q, groups - 1)) * se
            overall.update(se=se, df=groups - 1, lo=mean - half, hi=mean + half)
    source = dict(SOURCES.values())[risk_col]
    return {"source": source, "level": level, "overall": overall, "days": days}


def control_chart() -> dict:
    """p chart and Laney p' chart of the daily no-show rate.

    p chart: centre p_bar = total no-shows / total appointments, limits p_bar +/- 3 sigma_i with
    sigma_i = sqrt(p_bar (1 - p_bar) / n_i). Laney p': z_i = (p_i - p_bar) / sigma_i, sigma_z =
    mean moving range of consecutive z / 1.128, limits p_bar +/- 3 sigma_i sigma_z (Laney 2002).
    Rule 2: eight consecutive days on the same side of the centre line.
    """
    data = pool()
    day = data["AppointmentDay"].dt.normalize()
    g = data.groupby(day)["y"].agg(["size", "sum"])
    n, x = g["size"].to_numpy(float), g["sum"].to_numpy(float)
    p_bar = float(x.sum() / n.sum())
    p = x / n
    sigma = np.sqrt(p_bar * (1 - p_bar) / n)
    z = (p - p_bar) / sigma
    mr = np.abs(np.diff(z))
    sigma_z = float(mr.mean() / 1.128) if len(mr) else 1.0
    side, run, in_run = np.sign(p - p_bar), 0, np.zeros(len(p), bool)
    for i in range(len(p)):
        run = run + 1 if i and side[i] == side[i - 1] and side[i] != 0 else 1
        if run >= 8:
            in_run[i - run + 1 : i + 1] = True
    days = [
        {
            "date": pd.Timestamp(d).strftime("%Y-%m-%d"),
            "n": int(n[i]),
            "no_show": int(x[i]),
            "p": float(p[i]),
            "z": float(z[i]),
            "p_lcl": float(max(0.0, p_bar - 3 * sigma[i])),
            "p_ucl": float(min(1.0, p_bar + 3 * sigma[i])),
            "laney_lcl": float(max(0.0, p_bar - 3 * sigma[i] * sigma_z)),
            "laney_ucl": float(min(1.0, p_bar + 3 * sigma[i] * sigma_z)),
            "run8": bool(in_run[i]),
        }
        for i, d in enumerate(g.index)
    ]
    return {
        "p_bar": p_bar,
        "n": int(n.sum()),
        "no_show": int(x.sum()),
        "sigma_z": sigma_z,
        "days": days,
    }


# Calibration check limits (project choice, tied to the 0.30 threshold; awaiting the advisor's
# approval): a mean calibration error of 2 points moves the effective threshold to about 0.28-0.32,
# 5 points to 0.25-0.35, which changes the rule's decisions noticeably.
CALIBRATION_ECE_OK, CALIBRATION_ECE_URGENT = 2.0, 5.0
CALIBRATION_SLOPE_RANGE = (0.8, 1.2)


def calibration_check(risk_col: str = "p", groups: int = 10, level: float = 0.95) -> dict:
    """Reliability diagram of a risk source and a verdict on whether it needs recalibration.

    Appointments are cut into `groups` equal-sized groups by predicted risk. Per group: mean
    prediction, observed no-show rate with a Wilson interval. ECE = appointment-weighted mean of
    |observed - predicted| in percentage points. Intercept (calibration-in-the-large, slope fixed
    at 1) and slope come from a logistic recalibration on logit(p), as in ml/build_reports.py.
    Verdict: ok if ECE <= 2 and slope in [0.8, 1.2]; urgent if ECE > 5; otherwise recommended.
    """
    from scipy import stats
    from scipy.optimize import brentq
    from sklearn.linear_model import LogisticRegression

    data = pool()
    p = data[risk_col].to_numpy(float)
    y = data["y"].to_numpy(float)
    n = len(p)
    z_crit = float(stats.norm.ppf(1 - (1 - level) / 2))
    group = pd.qcut(pd.Series(p).rank(method="first"), groups, labels=False).to_numpy()
    rows = []
    for g in range(groups):
        mask = group == g
        k, x = int(mask.sum()), float(y[mask].sum())
        rate = x / k
        centre = (rate + z_crit**2 / (2 * k)) / (1 + z_crit**2 / k)
        half = (
            z_crit * np.sqrt(rate * (1 - rate) / k + z_crit**2 / (4 * k * k)) / (1 + z_crit**2 / k)
        )
        rows.append(
            {
                "group": g + 1,
                "n": k,
                "p_min": float(p[mask].min()),
                "p_max": float(p[mask].max()),
                "predicted": float(p[mask].mean()),
                "observed": rate,
                "lo": float(centre - half),
                "hi": float(centre + half),
            }
        )
    ece = sum(r["n"] * abs(r["observed"] - r["predicted"]) for r in rows) / n * 100
    logit = np.log(np.clip(p, 1e-3, 1 - 1e-3) / (1 - np.clip(p, 1e-3, 1 - 1e-3)))
    intercept = float(brentq(lambda a: np.mean(1 / (1 + np.exp(-(logit + a)))) - y.mean(), -5, 5))
    slope = float(LogisticRegression(C=1e6).fit(logit.reshape(-1, 1), y).coef_[0][0])
    slope_ok = CALIBRATION_SLOPE_RANGE[0] <= slope <= CALIBRATION_SLOPE_RANGE[1]
    if ece > CALIBRATION_ECE_URGENT:
        verdict = "urgent"
    elif ece > CALIBRATION_ECE_OK or not slope_ok:
        verdict = "recommended"
    else:
        verdict = "ok"
    return {
        "source": dict(SOURCES.values())[risk_col],
        "n": n,
        "level": level,
        "groups": rows,
        "ece": float(ece),
        "intercept": intercept,
        "slope": slope,
        "slope_ok": slope_ok,
        "brier": float(np.mean((p - y) ** 2)),
        "verdict": verdict,
        "limits": {
            "ece_ok": CALIBRATION_ECE_OK,
            "ece_urgent": CALIBRATION_ECE_URGENT,
            "slope": list(CALIBRATION_SLOPE_RANGE),
        },
    }


_calibration_check: dict[str, dict] = {}


def calibration_check_response(source: str = "rf") -> tuple[int, dict]:
    """Calibration check of the random forest or the logistic regression, once per server start.

    Both models are checked at once because the interpretation compares them.
    """
    try:
        if source not in ("rf", "lr"):
            return 400, {"error": "Kaynak rf veya lr olmalıdır."}
        if source not in _calibration_check:
            checks = {key: calibration_check(SOURCES[key][0]) for key in ("rf", "lr")}
            errors = {key: check["ece"] for key, check in checks.items()}
            for check in checks.values():
                check["interpretation"] = interpret.calibration(check, errors, decisions())
            _calibration_check.update(checks)
        return 200, _calibration_check[source]
    except Exception as exc:
        return error_response(exc)


CALIBRATION_LEVELS = (0.90, 0.95, 0.99)
_calibration: dict[float, dict] = {}


def calibration_response(level: str | float = 0.95) -> tuple[int, dict]:
    """The random forest's calibration intervals at a 90, 95 or 99 % confidence level and the
    daily no-show control chart, computed once per level and server start."""
    try:
        level = float(level)
        if not any(abs(level - allowed) < 1e-9 for allowed in CALIBRATION_LEVELS):
            return 400, {"error": "Güven düzeyi 0.90, 0.95 veya 0.99 olmalıdır."}
        level = min(CALIBRATION_LEVELS, key=lambda allowed: abs(allowed - level))
        if level not in _calibration:
            result = {**calibration_stats(level=level), "control": control_chart()}
            texts = interpret.prediction_error(result)
            result["interpretation"] = {**texts, "control": interpret.control(result["control"])}
            _calibration[level] = result
        return 200, _calibration[level]
    except Exception as exc:
        return error_response(exc)


def run_setting(cfg: dict, rule_cfg: SessionConfig) -> dict:
    """The run's choices with the defaults filled in, as the interpretation reads them."""
    rule, template = cfg.get("rule", {}), cfg.get("template", {})
    buffer = int(template.get("buffer") or 0)
    return {
        "risk": cfg.get("risk", "rf"),
        "rule": rule.get("type", "none"),
        "threshold": float(rule.get("threshold", 0.3)),
        "r": float(rule.get("r", 0.5)),
        "max_per_slot": int(rule.get("max_per_slot", 2)),
        "n_slots": rule_cfg.n_slots,
        "slot_min": rule_cfg.slot_min,
        "offset": float(template.get("offset") or 0.0),
        "buffer": buffer if buffer <= rule_cfg.n_slots else 0,
        "zone": bool(template.get("zone_start") or template.get("zone_end")),
        "requests": rule_cfg.n_requests,
        "service_mean": rule_cfg.service_mean,
        "service_cv": rule_cfg.service_cv,
        "lateness_sd": rule_cfg.punctuality_sd,
    }


def room_numbers(rows: list[list], plan: str, cfg: SessionConfig, emergency: dict | None) -> dict:
    """End of the day in one room, from the rounded times of its records as on the page."""
    first, times = ROOM_COLUMNS[plan]
    slot, ready, start, _, extra = range(first, first + 5)
    seen = [row for row in rows if row[start] is not None]
    busy = [(begin, end) for row in seen for begin, end in row[times]]
    if emergency:
        busy.append((emergency["start"], emergency["end"]))
    noon, close = cfg.lunch_break, cfg.session_wall_min
    lunch = lunch_break_after_noon_work(busy, noon)
    hours = [(0, lunch[0]), (lunch[1], close)] if lunch else [(0, close)]
    used = [max(0, min(end, b) - max(begin, a)) for begin, end in busy for a, b in hours]
    regular = {row[slot] for row in seen if not row[extra]}
    return {
        "seen": len(seen),
        "noslot": sum(row[slot] < 0 for row in rows),
        "waits": [round(row[start] - row[ready], 1) for row in seen],
        "extra_booked": sum(row[extra] for row in rows),
        "extra_seen": sum(row[extra] for row in seen),
        "extra_filled": len({row[slot] for row in seen if row[extra]} - regular),
        "idle": round(max(0, sum(b - a for a, b in hours) - sum(used)), 9),
        "overtime": round(max([close, *(end for _, end in busy)]) - close, 9),
        "close": close,
        "lunch": noon and (noon[0], lunch[0] if lunch else noon[1], noon[1]),
        "emergency": emergency,
    }


def room_days(run: dict, configs: dict[str, SessionConfig]) -> list[dict]:
    """Numbers of every room and plan for the interpretation of the day view."""
    events = {event["session"]: event for event in run["emergency"]["events"]}
    rooms = []
    for s, group in groupby(run["records"], key=lambda row: row[ROOM]):
        rows, reasons = list(group), run["room_rejections"][s]
        rooms.append(
            {
                plan: room_numbers(rows, plan, cfg, events.get(s, {}).get(plan))
                | {"rejection_reasons": reasons[plan]}
                for plan, cfg in configs.items()
            }
        )
    return rooms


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
    room_rejections, room_shifts = {}, {}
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
    ) = simulate_dates(
        dates,
        cfg,
        detail,
        persist_plan=persist_plan,
        room_rejections=room_rejections,
        room_shifts=room_shifts,
    )
    result = {
        "baseline": base,
        "rule": rule,
        "per_day": per_day,
        "records": records,
        "room_rejections": room_rejections,
        "room_shifts": room_shifts,
        "baseline_template": {"n_slots": base_cfg.n_slots, "slot_min": base_cfg.slot_min},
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
    }
    setting, decided = run_setting(cfg, rule_cfg), decisions()
    result["interpretation"] = interpret.overview(result, setting, decided)
    if detail:
        rooms = room_days(result, {"rule": rule_cfg, "baseline": base_cfg})
        result["interpretation"]["rooms"] = interpret.rooms(result, rooms, setting, decided)
    result["seconds"] = round(time.time() - started, 1)
    return result


def meta() -> dict:
    d = pool()
    dates = sorted(d["AppointmentDay"].unique())
    aucs = {k: float(roc_auc_score(d["y"], d[col])) for k, (col, _) in SOURCES.items()}
    means = {k: float(d[col].mean()) for k, (col, _) in SOURCES.items()}
    decided = decisions()
    return {
        "dates": [pd.Timestamp(x).strftime("%Y-%m-%d") for x in dates],
        "synthetic_emergency_events": synthetic_emergency_events(),
        "records": int(len(d)),
        "no_show_rate": float(d["y"].mean()),
        "waiting_criteria": {
            "mean_wait_target_min": decided["mean_wait_target_min"],
            "individual_wait_limit_min": decided["individual_wait_limit_min"],
        },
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
    "slot_shift_mean": "Ortalama slot kayması (dk)",
    "late_rejected": "Geç gelip reddedilen",
    "deferred": "Yeri olmayan",
}
REP_PRIMARY = ["seen", "mean_wait", "idle"]
REP_MAX = 20000
_rep_jobs: dict[int, dict] = {}
_rep_lock = threading.Lock()


def replication_sessions(cfg: dict, reps: int, seed: int, job: dict | None = None) -> pd.DataFrame:
    """`reps` independent sessions with the screen's settings, each run without and with the rule.

    A session is a random sample of `requests` real appointments of one date, in booking order,
    with fresh random service times and lateness. With all days selected, each session first draws
    its date, weighted by the appointments per date. Both policies see the same session (common
    random numbers), so the per-session differences are paired.
    """
    risk_col = SOURCES[cfg.get("risk", "rf")][0]
    rule_cfg = session_config(cfg)
    base_cfg = dataclasses.replace(rule_cfg, n_slots=BASELINE_N_SLOTS, slot_min=BASELINE_SLOT_MIN)
    base_layout, rule_layout = Layout(), build_layout(cfg.get("template", {}))
    policy = build_policy(cfg.get("rule", {}))
    data = pool()
    day = cfg.get("day", "all")
    if day != "all":
        data = data[data["AppointmentDay"] == pd.Timestamp(day)]
    if min(rule_cfg.n_requests, len(data)) == 0:
        raise ScreenError("Seçilen günde randevu yok.")
    dates = data["AppointmentDay"].to_numpy()
    rows_of = {date: np.flatnonzero(dates == date) for date in np.unique(dates)}
    sched = data["ScheduledDay"].to_numpy()
    risk = data[risk_col].to_numpy()
    shows = data["y"].to_numpy() == 0
    keys = list(REP_METRICS)
    out = np.empty((reps, 2, len(keys)))
    for i in range(reps):
        if job is not None and job.get("cancel"):
            raise ScreenError("Test durduruldu.")
        rng = np.random.default_rng([seed, i])
        date = dates[rng.integers(len(dates))] if len(rows_of) > 1 else dates[0]
        n = min(rule_cfg.n_requests, len(rows_of[date]))
        c0 = dataclasses.replace(base_cfg, requests=n)
        c1 = dataclasses.replace(rule_cfg, requests=n)
        idx = rng.choice(rows_of[date], n, replace=False)
        idx = idx[np.argsort(sched[idx], kind="stable")]
        draws = dataclasses.replace(draw_session(c0, rng, None), risk=risk[idx], shows=shows[idx])
        r0 = simulate_session(c0, fixed_interval(), draws, layout=base_layout)
        r1 = simulate_session(c1, policy, draws, layout=rule_layout)
        out[i, 0] = [r0[k] for k in keys]
        out[i, 1] = [r1[k] for k in keys]
        if job is not None and i % 25 == 0:
            job["done"] = i
            time.sleep(0.001)  # let the page's other requests through
    out = out.round(9)  # rounding noise is no difference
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


EFFECT_METRICS = ["seen", "mean_wait", "idle", "overtime", "utilization"]
EFFECT_NONNEGATIVE = {"mean_wait", "overtime"}  # densities are reflected at 0 for these
EFFECT_RULES = ("threshold", "cost", "ev")
EFFECT_REPS = 500
_effect_cache: dict[str, dict] = {}


def rule_effect(
    cfg: dict, reps: int = EFFECT_REPS, level: float = 0.95, grid_points: int = 120
) -> dict:
    """Day-level KPI distributions without a rule and with each rule, on the screen's settings.

    Every rule runs on the same `reps` sessions as the no-rule baseline (common random numbers),
    so each rule's difference to the baseline is paired. Per series: mean with a t interval, and a
    Gaussian kernel density of the day values on a grid shared by all series (no normal shape
    is assumed). The rules use the screen's threshold, r and slot cap, with no daily limit.
    """
    from scipy import stats

    key = json.dumps({**cfg, "_reps": reps, "_level": level}, sort_keys=True)
    if key in _effect_cache:
        return _effect_cache[key]
    seed = int(cfg.get("session", {}).get("seed", 0)) + 20261016
    rule = cfg.get("rule", {})
    values, diffs = {}, {}
    for kind in EFFECT_RULES:
        res = replication_sessions({**cfg, "rule": {**rule, "type": kind}}, reps, seed)
        values.setdefault("none", {k: res["base"][k].to_numpy() for k in EFFECT_METRICS})
        values[kind] = {k: res["rule"][k].to_numpy() for k in EFFECT_METRICS}
        diffs[kind] = {k: (res["rule"][k] - res["base"][k]).to_numpy() for k in EFFECT_METRICS}
    q = 1 - (1 - level) / 2

    def interval(v):
        m = float(v.mean())
        if len(v) < 2:
            return m, None, None
        half = float(stats.t.ppf(q, len(v) - 1)) * float(v.std(ddof=1)) / np.sqrt(len(v))
        return m, m - half, m + half

    metrics = {}
    for k in EFFECT_METRICS:
        pooled = np.concatenate([values[s][k] for s in values])
        lo, hi = (float(x) for x in np.quantile(pooled, [0.002, 0.998]))
        pad = max(hi - lo, 1e-9) * 0.05
        lo, hi = lo - pad, hi + pad
        if k in EFFECT_NONNEGATIVE:
            lo = 0.0
        grid = np.linspace(lo, hi, grid_points)
        out = {"grid": [lo, hi]}
        for s, vals in values.items():
            v = vals[k]
            if np.ptp(v) > 0:
                kde = stats.gaussian_kde(v)
                dens = kde(grid) + (kde(-grid) if k in EFFECT_NONNEGATIVE else 0.0)
            else:
                dens = np.zeros_like(grid)
            m, a, b = interval(v)
            row = {
                "density": [float(x) for x in dens],
                "mean": m,
                "lo": a,
                "hi": b,
                "skew": float(stats.skew(v)) if np.ptp(v) > 0 else 0.0,
            }
            if s in diffs:
                dm, da, db = interval(diffs[s][k])
                row["diff"] = {"mean": dm, "lo": da, "hi": db}
            out[s] = row
        metrics[k] = out
    result = {
        "reps": reps,
        "level": level,
        "selected": rule.get("type", "none"),
        "rule": {
            "threshold": rule.get("threshold"),
            "r": rule.get("r"),
            "max_per_slot": rule.get("max_per_slot"),
        },
        "metrics": metrics,
    }
    result["interpretation"] = interpret.rule_effect(result, decisions())
    if len(_effect_cache) > 20:
        _effect_cache.clear()
    _effect_cache[key] = result
    return result


REP_PILOT = 5  # pilot passes that estimate the simulation noise
REP_CHECK = 200  # a longer plan is calculated again after this many passes
REP_STEP = 10  # fewest passes added at a time
REP_PASS_MAX = 1000
REP_GAMMAS = (0.05, 0.10, 0.20)
REP_WORKERS = max(1, min(7, (os.cpu_count() or 2) - 1))


def full_data_pass(cfg: dict, seed: int, index: int, progress=None, cancel=None) -> np.ndarray:
    """One pass over every real date: all of its appointments dealt to sessions in booking order.

    Each session runs without a rule (40 x 12 min) and with the screen's rule on the same draws
    (common random numbers). Rows: [day index, rule - baseline per REP_METRICS, baseline values].
    Passes differ only in their random numbers (service times, lateness, dealing to sessions).
    """
    risk_col = SOURCES[cfg.get("risk", "rf")][0]
    rule_cfg = session_config(cfg)
    base_cfg = dataclasses.replace(rule_cfg, n_slots=BASELINE_N_SLOTS, slot_min=BASELINE_SLOT_MIN)
    base_layout, rule_layout = Layout(), build_layout(cfg.get("template", {}))
    policy = build_policy(cfg.get("rule", {}))
    data = pool()
    keys = list(REP_METRICS)
    days = sorted(data["AppointmentDay"].unique())
    per_day = data.groupby("AppointmentDay").size()
    total = int(sum(-(-int(n) // rule_cfg.n_requests) for n in per_day))
    rows = []
    for g, date in enumerate(days):
        day = data[data["AppointmentDay"] == date]
        rng = np.random.default_rng([seed, index, g])
        for _, part in deal_sessions(day, rule_cfg.n_requests, int(rng.integers(1 << 31))):
            if cancel is not None and cancel():
                raise ScreenError("Test durduruldu.")
            c0 = dataclasses.replace(base_cfg, requests=len(part))
            c1 = dataclasses.replace(rule_cfg, requests=len(part))
            draws = dataclasses.replace(
                draw_session(c0, rng, None),
                risk=part[risk_col].to_numpy(),
                shows=part["y"].to_numpy() == 0,
            )
            r0 = simulate_session(c0, fixed_interval(), draws, layout=base_layout)
            r1 = simulate_session(c1, policy, draws, layout=rule_layout)
            rows.append([g] + [r1[k] - r0[k] for k in keys] + [r0[k] for k in keys])
            if progress is not None and len(rows) % 20 == 0:
                progress(len(rows) / total)
    return np.array(rows, dtype=float).round(9)  # rounding noise is no difference


def _cluster_half(day: np.ndarray, values: np.ndarray, tcrit: float) -> tuple[float, float]:
    """Mean and t half width with day-clustered (CR1) standard error."""
    n = len(values)
    mean = float(values.mean())
    _, codes = np.unique(day, return_inverse=True)
    groups = codes.max() + 1
    if groups < 2:
        return mean, float("nan")
    u = np.bincount(codes, weights=values - mean)
    se = float(np.sqrt(groups / (groups - 1) * np.sum(u**2)) / n)
    return mean, tcrit * se


def replication_plan(pilot: list[np.ndarray], gamma: float, alpha_used: float) -> dict:
    """Passes needed so that the simulation noise is at most gamma x the data uncertainty.

    R = ceil((t_{k0-1} * s_sim / (gamma * h_data))^2), where s_sim is the standard deviation of the
    pilot passes' mean differences and h_data the day-clustered half width of the 27-day interval.
    """
    from scipy import stats

    k0 = len(pilot)
    q = 1 - alpha_used / 2
    t_pilot = float(stats.t.ppf(q, k0 - 1))
    avg = np.mean(pilot, axis=0)
    groups = len(np.unique(avg[:, 0]))
    t_data = float(stats.t.ppf(q, groups - 1)) if groups > 1 else float("nan")
    rows, need = [], k0
    for i, (k, label) in enumerate(REP_METRICS.items()):
        means = [float(p[:, 1 + i].mean()) for p in pilot]
        s_sim = float(np.std(means, ddof=1))
        _, h_data = _cluster_half(avg[:, 0], avg[:, 1 + i], t_data)
        r_need = None
        if h_data > 0 and np.isfinite(h_data):
            r_need = max(1, int(np.ceil((t_pilot * s_sim / (gamma * h_data)) ** 2)))
        if k in REP_PRIMARY and r_need is not None:
            need = max(need, r_need)
        rows.append(
            {
                "key": k,
                "label": label,
                "primary": k in REP_PRIMARY,
                "pilot": means,
                "s_sim": s_sim,
                "h_data": h_data,
                "need_R": r_need,
            }
        )
    return {
        "k0": k0,
        "t_pilot": t_pilot,
        "gamma": gamma,
        "alpha_used": alpha_used,
        "G": groups,
        "R": min(need, REP_PASS_MAX),
        "need_R": need,
        "capped": need > REP_PASS_MAX,
        "check": REP_CHECK,
        "metrics": rows,
    }


def next_pass_count(passes: list[np.ndarray], gamma: float, alpha_used: float) -> int:
    """Total passes by the noise of all passes so far; len(passes) when they are enough."""
    done = len(passes)
    need = replication_plan(passes, gamma, alpha_used)["need_R"]
    return min(max(need, done + REP_STEP), REP_PASS_MAX) if need > done else done


def replication_result(passes: list[np.ndarray], plan: dict, alpha_used: float) -> dict:
    """Day-clustered interval of each KPI difference and the Monte Carlo half width of the passes."""
    from scipy import stats

    R = len(passes)
    q = 1 - alpha_used / 2
    avg = np.mean(passes, axis=0)
    groups = len(np.unique(avg[:, 0]))
    t_data = float(stats.t.ppf(q, groups - 1)) if groups > 1 else float("nan")
    t_mc = float(stats.t.ppf(q, R - 1))
    width = len(REP_METRICS)
    rows = []
    for i, prow in enumerate(plan["metrics"]):
        diff, h_data = _cluster_half(avg[:, 0], avg[:, 1 + i], t_data)
        means = [float(p[:, 1 + i].mean()) for p in passes]
        h_mc = t_mc * float(np.std(means, ddof=1)) / np.sqrt(R)
        base = float(avg[:, 1 + width + i].mean())
        ok = bool(h_mc <= plan["gamma"] * h_data if h_data > 0 else h_mc == 0)
        rows.append(
            {
                **prow,
                "base_mean": base,
                "rule_mean": base + diff,
                "diff": diff,
                "lo": diff - h_data,
                "hi": diff + h_data,
                "half": h_data,
                "h_mc": h_mc,
                "ratio": h_mc / h_data if h_data > 0 else None,
                "passes": means,
                "ok": ok,
            }
        )
    return {
        "R": R,
        "G": groups,
        "sessions": int(len(avg)),
        "t_data": t_data,
        "t_mc": t_mc,
        "metrics": rows,
        "criterion_met": all(r["ok"] for r in rows if r["primary"]),
    }


def start_replication(body: dict) -> dict:
    """Full-data replication test: pilot passes, the pass count, then passes until the criterion is met."""
    cfg = body.get("cfg", {})
    gamma = float(body.get("gamma", 0.10))
    if not any(abs(gamma - g) < 1e-9 for g in REP_GAMMAS):
        raise ScreenError("γ yalnızca 0,05, 0,10 veya 0,20 olabilir.")
    alpha = float(body.get("alpha", 0.05))
    bonferroni = bool(body.get("bonferroni", True))
    alpha_used = alpha / len(REP_PRIMARY) if bonferroni else alpha
    seed = int(cfg.get("session", {}).get("seed", 0)) + 20261016
    session_config(cfg)  # report a bad template now, not in the worker
    workers = REP_WORKERS
    with _rep_lock:
        for j in _rep_jobs.values():
            j["cancel"] = True  # one test at a time
        job_id = max(_rep_jobs, default=0) + 1
        job = {
            "id": job_id,
            "state": "running",
            "stage": "pilot",
            "done": 0,
            "frac": 0.0,
            "pilot": REP_PILOT,
            "R": None,
            "workers": workers,
            "started": time.time(),
        }
        _rep_jobs.clear()
        _rep_jobs[job_id] = job
    cancelled = lambda: bool(job.get("cancel"))  # noqa: E731

    def work():
        executor = None
        try:
            passes = []
            for j in range(REP_PILOT):
                job["frac"] = 0.0
                passes.append(
                    full_data_pass(cfg, seed, j, lambda f: job.__setitem__("frac", f), cancelled)
                )
                job["done"] = j + 1
            per_pass = (time.time() - job["started"]) / REP_PILOT
            plan = replication_plan(passes, gamma, alpha_used)
            rest = plan["R"] - REP_PILOT
            # parallel passes share the cores (measured ~0.3 x workers speed-up)
            if workers > 1 and rest > 0:
                eta = per_pass * rest / max(1.0, 0.3 * workers) + 4
            else:
                eta = per_pass * rest
            job.update(plan=plan, R=plan["R"], stage="test", frac=0.0, eta=round(eta, 1))
            if rest > 0 and workers > 1:
                from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait

                executor = ProcessPoolExecutor(max_workers=workers)
            while len(passes) < job["R"]:
                start = len(passes)
                stop = min(job["R"], REP_CHECK) if start < REP_CHECK else job["R"]
                if executor is not None:
                    pending = {
                        executor.submit(full_data_pass, cfg, seed, j) for j in range(start, stop)
                    }
                    while pending:
                        finished, pending = wait(pending, timeout=0.5, return_when=FIRST_COMPLETED)
                        if cancelled():
                            raise ScreenError("Test durduruldu.")
                        passes += [f.result() for f in finished]
                        job["done"] = len(passes)
                else:
                    for j in range(start, stop):
                        passes.append(full_data_pass(cfg, seed, j, cancel=cancelled))
                        job["done"] = j + 1
                # the pilot measures the noise only roughly
                job["R"] = next_pass_count(passes, gamma, alpha_used)
            result = replication_result(passes, plan, alpha_used)
            result.update(
                plan=plan,
                alpha=alpha,
                alpha_used=alpha_used,
                bonferroni=bonferroni,
                gamma=gamma,
                cfg=cfg,
                workers=workers,
                seconds=round(time.time() - job["started"], 1),
            )
            result["interpretation"] = interpret.replication(result, decisions())
            job.update(result=result, done=len(passes), stage="done", state="done")
        except Exception as exc:
            job["state"] = "error"
            job["error"] = error_response(exc)[1]["error"]
        finally:
            if executor is not None:
                # without waiting, the passes still in line run on in the background
                executor.shutdown(wait=True, cancel_futures=True)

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
        if path == "/api/calibration_check":
            query = parse_qs(self.path.partition("?")[2])
            return self.send(*calibration_check_response(query.get("source", ["rf"])[0]))
        if path == "/api/calibration":
            query = parse_qs(self.path.partition("?")[2])
            return self.send(*calibration_response(query.get("level", ["0.95"])[0]))
        if path == "/api/replication":
            query = dict(
                p.split("=", 1) for p in self.path.partition("?")[2].split("&") if "=" in p
            )
            try:
                return self.send(*replication_status(int(query.get("job", 0))))
            except ValueError:
                return self.send(400, {"error": "Geçersiz test numarası."})
            except Exception as exc:
                return self.send(*error_response(exc))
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
        if self.path not in (
            "/api/run",
            "/api/replication",
            "/api/replication/cancel",
            "/api/rule_effect",
        ):
            return self.send(404, {"error": "not found"})
        try:
            cfg = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or "{}")
            if self.path == "/api/rule_effect":
                return self.send(200, rule_effect(cfg))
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
        for job in _rep_jobs.values():
            job["cancel"] = True  # a running replication test ends with the program
        server.shutdown()
        if proc is not None and proc.poll() is None:
            proc.terminate()
        if profile:
            shutil.rmtree(profile, ignore_errors=True)
        print("Stopped.")


if __name__ == "__main__":
    main()
