from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from simulation import interpret
from simulation.interpret import say

SIMULATION = Path(__file__).resolve().parents[1]
DECIDED = json.loads((SIMULATION.parent / "docs" / "decisions.json").read_text(encoding="utf-8"))
PAGE = (SIMULATION / "ui" / "app.html").read_text(encoding="utf-8")
# The decided setting as the screen sends it
SETTING = {
    "risk": "rf",
    "rule": "threshold",
    "threshold": 0.3,
    "r": 0.5,
    "max_per_slot": 2,
    "n_slots": 40,
    "slot_min": 12.0,
    "offset": 0.0,
    "buffer": 0,
    "zone": False,
    "requests": 50,
    "service_mean": 10.7,
    "service_cv": 0.4336448598,
    "lateness_sd": 4.0,
}
# Two rooms of one day without a rule
PLAN = {
    "sessions": 2,
    "appointments": 100,
    "seen": 64,
    "noshow": 16,
    "late_rejected": 0,
    "noslot": 20,
    "wait": 1.4,
    "max_wait": 20.0,
    "wait_h": 1.5,
    "idle_h": 6.0,
    "ot_h": 0.1,
    "utilization": 0.67,
    "shifted_slots": 30,
    "slot_shift_mean": 1.9,
    "slot_shift_max": 15.0,
    "delay_mean": 3.0,
    "rejection_reasons": {"policy": 20, "lunch": 20},
    "long_waits": 0,
    "long_waits_noon": 0,
    "extra_booked": 0,
    "extra_seen": 0,
    "extra_filled": 0,
    "extra_morning": 0,
}
WITH_RULE = {
    "seen": 80,
    "noshow": 17,
    "noslot": 3,
    "wait": 6.5,
    "max_wait": 48.2,
    "wait_h": 8.7,
    "idle_h": 3.1,
    "ot_h": 0.2,
    "extra_booked": 17,
    "extra_seen": 16,
    "extra_filled": 6,
    "extra_morning": 14,
}


def source(auc: float, error: float = 0.0, sd: float = 0.4, n: int = 10_000) -> dict:
    return {"auc": auc, "diff_mean": error, "diff_sd": sd, "n": n}


def make_run(rule: dict | None = None, base: dict | None = None, **values) -> dict:
    """Answer of one run; `rule` and `base` change the two plans."""
    return {
        "days": 1,
        "baseline_template": {"n_slots": 40, "slot_min": 12.0},
        "baseline": {**PLAN, **(base or {})},
        "rule": {**PLAN, **WITH_RULE, **(rule or {})},
        "risk": {
            "auc": 0.728,
            "mean_risk": 0.202,
            "no_show_rate": 0.202,
            "max_risk": 0.57,
            "threshold": 0.3,
            "flagged_share": 0.267,
        },
        "stats": {
            "sources": {
                "rf": source(0.728),
                "lr": source(0.7),
                "r2": source(0.496),
                "paper": source(0.45, -0.246),
            },
            "mean_show": 0.181,
            "mean_noshow": 0.282,
            "percentiles": [i / 400 for i in range(401)],
        },
        **values,
    }


def result(run: dict, **setting) -> tuple[list[str], list[str]]:
    return interpret.result(run, {**SETTING, **setting}, DECIDED)


def test_numbers_have_the_turkish_format() -> None:
    assert interpret.num(17441) == "17.441"
    assert interpret.num(5992.25, 1) == "5.992,3"  # halves go up, as on the page
    assert interpret.num(-0.2, 2) == "−0,20"
    assert interpret.num(-0.04, 1) == "0,0"
    assert interpret.signed(0.024, 2) == "+0,02"
    assert interpret.pct(0.7281) == "%72,8"
    assert interpret.day_name("2016-05-14") == "14 Mayıs"


@pytest.mark.parametrize(
    ("rule", "base", "expected"),
    [
        ({}, {}, say("v_good", who="Kuralla")),
        ({"long_waits": 3}, {"long_waits": 1}, say("v_long", who="Kuralla", n="3", lim=60)),
        ({"long_waits": 1}, {"long_waits": 1}, say("v_long_same", who="Kuralla", lim=60)),
        ({"wait": 15.0, "long_waits": 3}, {}, say("v_mean", who="Kuralla", lim=15)),
        ({"seen": 60}, {}, say("v_fewer", who="Kuralla")),
        ({"seen": 64}, {}, say("v_equal", who="Kuralla")),
    ],
)
def test_headline_names_the_gain_and_the_waiting_limits(rule, base, expected) -> None:
    main, _ = result(make_run(rule, base))

    assert main[0] == expected


@pytest.mark.parametrize(
    ("setting", "base", "expected"),
    [
        ({"rule": "none"}, {}, "v_none"),
        ({}, {"noslot": 0}, "v_fits"),
        ({"max_per_slot": 1}, {}, "v_cap"),
        ({"threshold": 0.6}, {}, "v_noone"),
    ],
)
def test_a_rule_without_extra_bookings_is_explained(setting, base, expected) -> None:
    assert result(make_run({**PLAN, **base}, base), **setting) == ([say(expected)], [])


def test_a_blocked_slot_range_is_named_as_the_reason() -> None:
    reasons = {"policy": 1, "lunch": 1, "template": 1}

    main, _ = result(make_run({**PLAN, "rejection_reasons": reasons}), zone=True)

    assert main == [say("v_blocked", why="kuralın koşulu, slot kuralları ya da şablon")]


def test_result_lines_carry_the_numbers_of_the_two_plans() -> None:
    main, details = result(make_run())

    assert main[1:] == [
        say("gain_more", who="Kuralla", period="o gün", n="16", p="%25,0"),
        say("placed_part", b="20", n="17"),
        say("idle", b="6,0", k="3,1", p="%48,3", dir="azalış")
        + " "
        + say("per_room", bm="180", km="93"),
        say("wait_up_ok", b="1,4", k="6,5", lim=15),
        say("long_none", lim=60, m="48,2"),
        say("ot", b="0,1", k="0,2", dir="çıktı") + " " + say("per_room", bm="3,0", km="6,0"),
        say("one_day"),
    ]
    # 6 fill a place, 10 share a slot and 1 is not seen: the 17 extra bookings
    parts = [say("extra_filled", x=6), say("extra_shared", x=10), say("extra_unseen", x=1)]
    assert details[:3] == [
        say("extra_split", n="17", parts=", ".join(parts)),
        say("extra_morning", p="%82"),
        say("rest_why", n="3", why="kuralın koşulu ya da slot kuralları"),
    ]
    assert say("cost_per_patient", b="1,5", k="8,7", m="27") in details


@pytest.mark.parametrize(
    ("setting", "extra", "expected"),
    [
        ({"n_slots": 32, "slot_min": 15.0}, 17, "other_template"),
        ({"n_slots": 32, "slot_min": 15.0, "rule": "none"}, 0, "only_template"),
        ({"buffer": 20}, 17, "buffer_rule"),
        ({"buffer": 20}, 0, "buffer_only"),
    ],
)
def test_another_template_is_named_as_a_cause(setting, extra, expected) -> None:
    main, _ = result(make_run({"extra_booked": extra}), **setting)

    sizes = {"bs": 40, "bl": "12", "ks": setting.get("n_slots"), "kl": "15"}
    assert main[1] == say(expected, n=20, **sizes)


@pytest.mark.parametrize(
    ("noon", "queue", "expected"),
    [
        (2, 0, say("long_why_noon")),
        (0, 3, say("long_why_queue")),
        (1, 11, say("long_why_both", n="1", rest="11")),
    ],
)
def test_long_waits_are_split_by_their_cause(noon, queue, expected) -> None:
    _, details = result(make_run({"long_waits": noon + queue, "long_waits_noon": noon}))

    assert details[0] == expected


def test_only_the_decided_setting_is_called_decided() -> None:
    run = make_run()
    demand = say("demand_over", req="50", cap="40", gap="10")

    assert interpret.setup(run, SETTING, DECIDED) == [demand, say("decided")]
    other = interpret.setup(run, {**SETTING, "threshold": 0.31, "lateness_sd": 6}, DECIDED)
    assert other[1] == say("not_decided", thr="%30", slots=40, len="12", cap=2)
    assert other[2] == say("assumptions", list="geç kalma sapması 6 dakika (projede 4)")


def test_setup_says_when_everyone_has_a_place() -> None:
    small = make_run(base={"sessions": 1, "appointments": 39})

    assert interpret.setup(small, SETTING, DECIDED)[0] == say("demand_day", n="39", cap="40")
    fits = interpret.setup(make_run(), {**SETTING, "requests": 39, "buffer": 20}, DECIDED)
    assert fits[0] == say("demand_fits", req="39", cap="39")


def test_risk_card_explains_the_rule() -> None:
    def lines(rule: str) -> list[str]:
        return interpret.risk_estimate(make_run(), {**SETTING, "rule": rule}, 95)

    first = [say("auc", auc="0,728", share="%72,8"), say("level_same", rate="%20,2")]
    last = say("max_risk", come="%43")
    assert lines("threshold") == [*first, say("flagged", share="%26,7", thr="%30"), last]
    assert lines("cost") == [*first, say("cost_rule", r="0,5", thr="%33,3"), last]
    assert lines("ev") == [*first, say("ev_rule"), last]
    assert lines("none") == [*first, say("risk_unused")]


def test_risk_card_warns_of_a_source_that_is_off_on_average() -> None:
    run = make_run()
    run["risk"].update(mean_risk=0.448, auc=0.5)
    run["stats"]["sources"]["rf"] = source(0.5, -0.246)

    lines = interpret.risk_estimate(run, SETTING, 95)

    off = say("level_off", pred="%44,8", rate="%20,2", dir="fazla")
    assert lines[:2] == [
        say("auc_chance", auc="0,500"),
        off + " " + say("level_off_rule", dir="çok"),
    ]
    run["risk"]["flagged_share"] = 0.0
    assert interpret.risk_estimate(run, SETTING, 95)[1:] == [
        off,
        say("flagged_none", max="%57", thr="%30"),
    ]


def test_statistics_follow_the_chosen_confidence_level() -> None:
    run = make_run()
    run["stats"]["sources"]["rf"] = source(0.728, 0.006)  # standard error 0.4 points

    wide = interpret.statistics(run, SETTING, 95)
    narrow = interpret.statistics(run, SETTING, 80)

    assert wide == [
        say("ci_ok", m="+0,60", conf="%95", lo="−0,18", hi="+1,38"),
        say("ci_other_blind", name="Kural R2: cinsiyet", auc="0,496"),
        say("dist_split", n="%28,2", s="%18,1"),
        say("dist_range", conf="%95", lo="%2,5", hi="%97,5"),
    ]
    assert narrow[0] == say("ci_off", m="+0,60", conf="%80", lo="+0,09", hi="+1,11", dir="az")
    assert interpret.risk_estimate(run, SETTING, 80)[1].endswith(say("level_off_rule", dir="az"))


def test_days_name_the_extremes_and_the_unchanged_day() -> None:
    def day(date: str, gain: int, wait: float, long: int = 0, noslot: int = 20) -> dict:
        rule = {**PLAN, "seen": 64 + gain, "wait": wait, "long_waits": long}
        return {"iso_date": date, "baseline": {**PLAN, "noslot": noslot}, "rule": rule}

    per_day = [
        day("2016-05-13", 16, 6.5, long=1),
        day("2016-05-14", 0, 1.1, noslot=0),
        day("2016-05-16", 20, 15.0),
    ]

    lines = interpret.days(make_run(days=3, per_day=per_day), SETTING, DECIDED)

    assert lines == [
        say("days_some", g=3, n=2, who="kuralla"),
        say("days_equal", d="14 Mayıs", n="100"),
        say("days_range", hi="16 Mayıs", hp="%31,3", lo="13 Mayıs", lp="%25,0"),
        say("days_wait_over", n=1, lim=15, d="16 Mayıs", w="15,0"),
        say("days_long", lim=60, k=1, b=0),
    ]
    same = [day("2016-05-13", 0, 1.4), day("2016-05-14", 0, 1.1)]
    assert interpret.days(make_run(days=2, per_day=same), SETTING, DECIDED) == []


def test_page_offers_the_levels_and_the_names_of_the_sentences() -> None:
    levels = re.search(r'<select id="alpha">(.*?)</select>', PAGE)[1]
    alphas = [float(value) for value in re.findall(r'value="([\d.]+)"', levels)]
    names = re.search(r"const SRC_TR=\{(.*?)\};", PAGE)[1]

    assert tuple(round(100 * (1 - alpha)) for alpha in alphas) == interpret.CONFIDENCE
    assert dict(re.findall(r"(\w+):'(.*?)'", names)) == interpret.SOURCES
