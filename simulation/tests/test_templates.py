from __future__ import annotations

import importlib
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

SIMULATION = Path(__file__).resolve().parents[1]
DECIDED = json.loads((SIMULATION.parent / "docs" / "decisions.json").read_text(encoding="utf-8"))
# Words of the old template contest
CONTEST = re.compile(r"winn|feasible|15-minute slot|16 slots|≤ 5 min|220 clinic", re.IGNORECASE)


@pytest.fixture
def load(monkeypatch):
    # The simulation scripts import each other as top-level modules
    for folder in (SIMULATION, SIMULATION / "templates"):
        monkeypatch.syspath_prepend(str(folder))
    return importlib.import_module


@pytest.fixture
def rows(load) -> list:
    return load("day_by_day").scenarios(has_paper_risk=True)


def test_decided_template_comes_from_the_decisions(load) -> None:
    base = load("template_base")
    template = base.decided_template()

    assert template.n_slots == DECIDED["n_slots"]
    assert template.slot_min == DECIDED["slot_min"]
    assert template.threshold == DECIDED["threshold"]
    assert (template.offset, template.blocked, template.overbook_slots) == (0.0, (), None)
    assert base.REQUESTS == DECIDED["n_slots"] + DECIDED["extra_requests"]


def test_rows_share_the_decided_slots_and_start_with_the_baseline(load, rows) -> None:
    base = load("template_base")
    templates = [what for _, what in rows if isinstance(what, base.Template)]
    baseline, decided, staggered, staggered_decided, buffered = templates[:5]

    assert len({label for label, _ in rows}) == len(rows)
    assert {(t.n_slots, t.slot_min) for t in templates} == {(DECIDED["n_slots"], 12)}
    assert {t.config().n_requests for t in templates} == {base.REQUESTS}
    assert baseline.threshold is None
    assert rows[1][1] is decided and decided == base.decided_template()
    # The second threshold leaves the start of the second patient as the only difference
    assert (staggered.threshold, staggered_decided.threshold) == (0.40, DECIDED["threshold"])
    assert staggered.offset == staggered_decided.offset == 0.5
    assert (buffered.blocked, buffered.overbook_slots) == ((9,), tuple(range(10, 19)))


def test_picture_marks_exactly_the_slots_that_can_be_overbooked(load, rows) -> None:
    base, sim = load("template_base"), load("clinic_sim")
    for template in [what for _, what in rows if isinstance(what, base.Template)]:
        cfg = template.config()
        open_slots = [s for s in range(cfg.n_slots) if s not in template.blocked]
        overbooked = []
        for i, slot in enumerate(open_slots):
            # Only the patient of this slot is likely to miss the appointment
            risk = np.zeros(cfg.n_requests)
            risk[i] = 1.0
            nothing = np.zeros(cfg.n_requests)
            draws = sim.Draws(risk, nothing == 0, nothing, nothing)
            slots, _ = sim.book(cfg, template.policy(), draws, template.layout())
            overbooked += [slot] if len(slots[slot]) > 1 else []

        assert template.extra_slots() == overbooked


def appointments(sessions: int, requests: int) -> pd.DataFrame:
    """Two days of made-up records with the columns of risks_all_days.csv."""
    rng = np.random.default_rng(3)
    n = 2 * sessions * requests
    risk = rng.uniform(0.05, 0.6, n)
    booked = pd.Timestamp("2016-05-01") + pd.to_timedelta(rng.integers(0, 10_000, n), unit="min")
    return pd.DataFrame(
        {
            "ScheduledDay": booked,
            "AppointmentDay": np.repeat(["2016-05-30", "2016-05-31"], n // 2),
            "p": risk,
            "y": (rng.random(n) < risk).astype(int),
            "p_paper": risk + 0.3,
        }
    )


@pytest.fixture
def compared(load, monkeypatch, tmp_path) -> dict:
    """Comparison of a small data set, written to a temporary folder."""
    compare, base = load("compare_templates"), load("template_base")
    monkeypatch.setattr(compare, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(base, "HTML_DIR", tmp_path / "html")
    risks = tmp_path / "risks.csv"
    appointments(sessions=4, requests=base.REQUESTS).to_csv(risks, index=False)
    monkeypatch.setattr("sys.argv", ["compare_templates.py", "--risks", str(risks)])
    compare.main()
    results = pd.read_csv(tmp_path / "results" / "results.csv").set_index("label")
    page = (tmp_path / "results" / "comparison.html").read_text(encoding="utf-8")
    decided = json.loads((tmp_path / "results" / "decided.json").read_text(encoding="utf-8"))
    return {"folder": tmp_path, "results": results, "page": page, "decided": decided}


def test_comparison_marks_the_decided_template_and_names_no_winner(compared, rows) -> None:
    page, labels = compared["page"], [label for label, _ in rows]
    marked = re.findall(r'<tr class="decided"><td>(.*?)</td>', page)

    assert list(compared["results"].index) == labels
    assert set(marked) == {labels[1]} and labels[1].startswith("Decided template")
    # One table per session, one for all days and one for each of the two days
    assert len(marked) == 4
    assert "Longest wait (min)" in page and "Patients above 60 min" in page
    assert f"a mean wait below {DECIDED['mean_wait_target_min']} min" in page
    assert not CONTEST.search(page)
    assert not CONTEST.search((compared["folder"] / "html" / "decided.html").read_text("utf-8"))


def test_comparison_tables_hold_the_same_sessions(load, compared, rows) -> None:
    results, page = compared["results"], compared["page"]
    baseline, decided = (results.loc[label] for label, _ in rows[:2])
    info = compared["decided"]

    assert info["sessions"] == 8 and info["requests"] == 25
    assert info["metrics"]["seen"] == pytest.approx(decided.seen, abs=1e-3)
    assert info["vs_no_rule"]["seen"] == pytest.approx(decided.seen - baseline.seen, abs=1e-3)
    assert info["vs_no_rule"]["idle"] == pytest.approx(decided.idle - baseline.idle, abs=1e-3)
    # The day tables add up the same sessions
    cards = re.findall(r"<h4>Patients seen</h4><div class='v'>([\d,]+)</div>", page)
    assert [int(value.replace(",", "")) for value in cards] == [int(decided.patients)]


def test_waits_above_the_limit_are_counted_for_every_row(load) -> None:
    compare = load("compare_templates")
    session = {"mean_wait": 5.0, "idle": 50.0, "overtime": 1.0, "utilization": 0.8}
    session |= {"overbooked_slots": 4}
    res = pd.DataFrame(
        [
            {
                "label": label,
                "rep": rep,
                "seen": 20,
                "max_wait": wait,
                "long_waits": above,
                **session,
            }
            for label, waits in {"No rule": [(9, 0), (7, 0)], "Decided": [(61, 1), (70, 2)]}.items()
            for rep, (wait, above) in enumerate(waits)
        ]
    )
    s = compare.summary(res, "No rule")
    page = compare.comparison_html(s, DECIDED, "")

    assert s.longest_wait.tolist() == [9, 70] and s.above_limit.tolist() == [0, 3]
    assert "<td>70.0</td><td>3 of 40</td>" in page and "<td>9.0</td><td>0 of 40</td>" in page


def test_main_pages_show_the_decided_template(load, monkeypatch, tmp_path, compared) -> None:
    main = load("main")
    pictures = ["t1_short_slots", "t2_staggered_overbooking", "t3_buffer_late_overbooking"]
    monkeypatch.setattr(main, "OUT", tmp_path / "output")
    monkeypatch.setattr(main, "TEMPLATES", tmp_path)
    index = main.write_index().read_text(encoding="utf-8")
    pages = {path.name: path.read_text("utf-8") for path in (tmp_path / "output").glob("*.html")}

    assert compared["decided"]["template"] in index
    assert f"extra booking from a no-show risk of {DECIDED['threshold']:.2f}" in index
    assert not [name for name, page in pages.items() if CONTEST.search(page)]
    # Every link to a template page has a script that writes it
    links = {
        link for page in pages.values() for link in re.findall(r"\.\./templates/([\w/.]+)", page)
    }
    assert links == {"html/decided.html", "results/comparison.html"} | {
        f"html/{name}.html" for name in pictures
    }
    assert [load(name).TEMPLATE.key for name in pictures] == pictures
