from __future__ import annotations

import json
import re
from decimal import Decimal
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


def source(auc: float, error: float = 0.0) -> dict:
    return {"auc": auc, "diff_mean": error, "diff_se": 0.004}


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
            "critical": {99: 2.575829, 95: 1.959964, 90: 1.644854, 80: 1.281552},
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
    # halves go up by the written number (toLocaleString), a Decimal by its binary value (toFixed)
    assert interpret.num(5992.25, 1) == "5.992,3"
    assert interpret.num(35.15, 1) == "35,2" and interpret.num(Decimal(35.15), 1) == "35,1"
    assert interpret.share_of(23, 80) == "%28,8"  # 100 * (23 / 80) is a little less than 28.75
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
    # an interval that just misses 0 shows it with a third decimal
    run["stats"]["sources"]["rf"] = source(0.728, -0.007846)
    values = {"m": "−0,785", "lo": "−1,569", "hi": "−0,001"}
    line = say("ci_off", conf="%95", dir="fazla", **values)
    assert interpret.statistics(run, SETTING, 95)[0] == line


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


ROOM = {  # end of the day in one room without a rule
    "seen": 3,
    "noslot": 2,
    "waits": [0.0, 1.0, 2.0],
    "extra_booked": 0,
    "extra_seen": 0,
    "extra_filled": 0,
    "idle": 152.4,
    "overtime": 0.0,
    "close": 540,
    "lunch": (240, 240, 300),
    "emergency": None,
    "rejection_reasons": {"policy": 2, "lunch": 2},
}
ROOM_RULE = {
    "seen": 5,
    "noslot": 0,
    "waits": [0.0, 4.5, 8.9, 0.0, 6.6],
    "extra_booked": 4,
    "extra_seen": 3,
    "extra_filled": 1,
    "idle": 97.5,
    "overtime": 7.6,
    "lunch": (240, 242.1, 300),
}


def room(changes: dict | None = None, **setting) -> tuple[list[str], list[str]]:
    """Sentences of the only room of a day in both views; `changes` apply to the shown setting."""
    numbers = {"rule": {**ROOM, **ROOM_RULE, **(changes or {})}, "baseline": ROOM}
    (lines,) = interpret.rooms(make_run(), [numbers], {**SETTING, **setting}, DECIDED)
    return lines["rule"], lines["baseline"]


def test_room_summary_follows_the_shown_plan() -> None:
    with_rule, without = room()

    assert with_rule == [
        "Bu odada kuralla 5 hasta görüldü, kuralsız 3 hasta görülürdü.",
        "Kural 4 ek randevu verdi: 1 hasta gelmeyenin yerini doldurdu, "
        "2 hasta slotu başka bir hastayla paylaştı, 1 hasta muayene olmadı.",
        "Hastalar ortalama 4,0 dakika bekledi, 15 dakikalık sınırın altında.",
        "En uzun bekleyen hasta 8,9 dakika bekledi, 60 dakikalık üst sınır aşılmadı.",
        "Oda gün boyunca 98 dakika boş kaldı.",
        "Son muayene, mesai bitiminden (17:00) 8 dakika sonra bitti.",
        "12:00 olduğunda içeride ya da sırada olan hastalar önce görüldü, "
        "öğle arası 2 dakika geç başladı.",
    ]
    assert without == [
        "Bu odada kuralsız 3 hasta görüldü, kuralla 5 hasta görülürdü.",
        "Hastalar ortalama 1,0 dakika bekledi, 15 dakikalık sınırın altında.",
        "En uzun bekleyen hasta 2,0 dakika bekledi, 60 dakikalık üst sınır aşılmadı.",
        "Oda gün boyunca 152 dakika boş kaldı.",
        "Muayeneler mesai bitmeden (17:00) tamamlandı.",
    ]


def test_room_with_the_most_waiting_is_named_in_each_view() -> None:
    def day(rule: list[float], base: list[float]) -> dict:
        return {"rule": {**ROOM, "waits": rule}, "baseline": {**ROOM, "waits": base}}

    # equal in tenths of a minute, apart in the last bits of the sum
    numbers = [
        day([0.1, 0.2], [0.0, 5.0]),
        day([0.3, 0.0], [0.0, 1.0]),
        day([0.2, 0.0], [0.0, 5.0]),
    ]
    rooms = interpret.rooms(make_run(), numbers, SETTING, DECIDED)
    top, usual = say("rm_top", avg="6,5"), say("rm_avg", avg="6,5")
    assert [lines["rule"][0] for lines in rooms] == [top, top, usual]
    top, usual = say("rm_top", avg="1,4"), say("rm_avg", avg="1,4")
    assert [lines["baseline"][0] for lines in rooms] == [top, usual, top]

    nobody = interpret.rooms(make_run(), [day([0.0], [0.0])] * 2, SETTING, DECIDED)
    assert {lines["rule"][0] for lines in nobody} == {say("rm_avg", avg="6,5")}


@pytest.mark.parametrize(
    ("rule", "setting", "expected"),
    [
        ({"extra_booked": 0}, {}, [say("rm_fits")]),
        ({"extra_booked": 0, "noslot": 2}, {}, [say("rm_noone")]),
        ({"extra_booked": 0, "noslot": 2}, {"max_per_slot": 1}, [say("rm_noone")]),
        (
            {
                "extra_booked": 0,
                "noslot": 2,
                "rejection_reasons": {"template": 2, "policy": 2, "lunch": 2},
            },
            {"zone": True},
            [say("rm_blocked", why="kuralın koşulu, slot kuralları ya da şablon")],
        ),
        ({"extra_booked": 0, "noslot": 2, "rejection_reasons": None}, {}, [say("rm_noone")]),
        ({}, {"rule": "none"}, []),
        (
            {"extra_booked": 2, "extra_seen": 2, "extra_filled": 0},
            {},
            [say("rm_extra", n=2, parts=say("rm_extra_shared", x=2))],
        ),
    ],
)
def test_room_extra_bookings_are_explained(rule, setting, expected) -> None:
    with_rule, without = room(rule, **setting)
    extra = [line for line in with_rule if "ek randevu" in line]

    assert extra == expected
    assert not any("ek randevu" in line for line in without)


def test_room_names_what_is_compared() -> None:
    seen = {"seen": 3}
    assert (
        room(seen)[0][0] == room(seen)[1][0] == "Bu odada kuralla da kuralsız da 3 hasta görüldü."
    )
    assert room(seen, rule="none")[0][0] == room(seen, rule="none")[1][0]
    assert room(seen, rule="none")[0][0] == "Bu odada 3 hasta görüldü."
    # another template counts as a plan of its own, with and without a rule
    expected = "Bu odada bu ayarla 5 hasta görüldü, kuralsız 3 hasta görülürdü."
    assert room(n_slots=32, slot_min=15.0)[0][0] == expected
    with_template, without = room(rule="none", n_slots=32, slot_min=15.0)
    assert with_template[0] == "Bu odada bu şablonla 5 hasta görüldü, kuralsız 3 hasta görülürdü."
    assert without[0] == "Bu odada kuralsız 3 hasta görüldü, bu şablonla 5 hasta görülürdü."
    assert with_template[1].startswith("Hastalar ortalama")


@pytest.mark.parametrize(
    ("waits", "expected"),
    [
        ([], []),
        ([0.0, 0.0], [say("rm_no_wait")]),
        ([0.0, 0.0, 0.1], ["0,03", "altında", "0,1"]),  # does not look like 0
        ([0.0, 0.1, 0.2, 2.3], ["0,7", "altında", "2,3"]),  # 0.65 without rounding noise
        ([14.9, 15.0], ["14,95", "altında", "15,0"]),  # does not look like the limit
        ([15.0, 15.0], ["15,0", "altında değil", "15,0"]),
        ([15.0, 15.0, 15.1], ["15,03", "üstünde", "15,1"]),
        ([0.3, 60.0], ["30,2", "üstünde", "60,0"]),  # 30.15 goes up, 60 minutes are allowed
        ([60.1, 70.0, 5.0], ["45,0", "üstünde", "70,0", 2]),
    ],
)
def test_room_waits_are_compared_with_both_limits(waits, expected) -> None:
    lines = [line for line in room({"waits": waits})[0] if "bekle" in line]
    if len(expected) > 1:
        mean, side, longest, *over = expected
        wait = say("rm_wait", w=mean, lim=15, where=side)
        key = "rm_long_over" if over else "rm_long_ok"
        expected = [wait, say(key, m=longest, lim=60, n=over[0] if over else 0)]
    assert lines == expected


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        ({"overtime": 0.4}, say("rm_ot", t="17:00", o="0,4")),
        ({"overtime": 0.5}, say("rm_ot", t="17:00", o="1")),
        ({"overtime": 0.0, "close": 510}, say("rm_ot_none", t="16:30")),
        ({"overtime": 0.0, "waits": []}, None),  # nobody was seen
    ],
)
def test_room_tells_when_the_day_ended(day, expected) -> None:
    lines = [line for line in room(day)[0] if "uayene" in line and "mesai" in line]
    assert lines == ([expected] if expected else [])


@pytest.mark.parametrize(
    ("lunch", "expected"),
    [
        (None, []),  # half day
        ((240, 240.4, 300), []),  # the clock on the page still shows 12:00
        ((240, 240.5, 300), [say("rm_lunch_late", l="1")]),
        ((240, 299.4, 300), [say("rm_lunch_late", l="59")]),
        ((240, 299.5, 300), [say("rm_lunch_none")]),
        ((240, 300, 300), [say("rm_lunch_none")]),
    ],
)
def test_room_lunch_break_follows_the_clock(lunch, expected) -> None:
    assert [line for line in room({"lunch": lunch})[0] if "öğle arası" in line] == expected


@pytest.mark.parametrize(("count", "key"), [(0, "rm_emergency"), (1, "rm_emergency_cut")])
def test_room_names_the_emergency_case(count, key) -> None:
    event = {"arrival": 16.0, "duration": 5.0, "interruption_count": count}
    assert room({"emergency": event})[0][-1] == say(key, t="08:16", d="5")
    assert not any("acil" in line for line in room({"emergency": event})[1])


def error_stats(total: float, *days: float, level: float = 0.95) -> dict:
    """Prediction error of all days and of one day per value; every interval is ± 1 point."""

    def row(mean: float) -> dict:
        return {"n": 2000, "mean": mean, "lo": mean - 1, "hi": mean + 1}

    dated = [{"date": f"2016-05-{i + 1:02d}", **row(mean)} for i, mean in enumerate(days)]
    return {"level": level, "overall": {"days": len(days), **row(total)}, "days": dated}


def test_prediction_error_of_all_days_and_of_every_date() -> None:
    lines = interpret.prediction_error(error_stats(0.02, 0.4, 3.1, -1.92, 1.5, level=0.9))

    assert lines["all"] == [
        say("err_ok", g=4, m="+0,02", conf="%90"),
        say("err_days_both", u=2, o=1),
    ]
    assert lines["days"] == {
        "2016-05-01": [say("err_day_ok", d="1 Mayıs", m="+0,40")],
        "2016-05-02": [say("err_day_off", d="2 Mayıs", n="2.000", k="62", dir="fazla", m="+3,10")],
        "2016-05-03": [say("err_day_off", d="3 Mayıs", n="2.000", k="38", dir="az", m="−1,92")],
        "2016-05-04": [say("err_day_off", d="4 Mayıs", n="2.000", k="30", dir="fazla", m="+1,50")],
    }
    one_side = interpret.prediction_error(error_stats(0.02, 0.4, 3.1))
    assert one_side["all"] == [say("err_ok", g=2, m="+0,02", conf="%95")]


def test_prediction_error_that_is_off_or_has_no_interval() -> None:
    # days on both sides do not cancel out when the total is off
    off = interpret.prediction_error(error_stats(-24.61, -40.0, 5.0))
    assert off["all"] == [say("err_off", g=2, dir="fazla", m="−24,61", conf="%95")]

    single = {"n": 1, "mean": 40.0}
    stats = {"level": 0.95, "overall": {"days": 1, **single}, "days": [{"date": "x", **single}]}
    assert interpret.prediction_error(stats) == {"all": [], "days": {}}


def chart(*rates: float, sigma_z: float = 2.23, laney: float = 0.1) -> dict:
    """Control chart around 20 % with classic limits of ± 3 points, starting on 23 May."""
    dates = [f"2016-05-{d}" for d in range(23, 32)] + [f"2016-06-{d:02d}" for d in range(1, 20)]
    high = [rate > 0.2 for rate in rates]
    days = [
        {
            "date": dates[i],
            "p": rate,
            "p_lcl": 0.17,
            "p_ucl": 0.23,
            "laney_lcl": 0.2 - laney,
            "laney_ucl": 0.2 + laney,
            "run8": any(
                len(set(high[j : j + 8])) == 1 and len(high[j : j + 8]) == 8
                for j in range(max(0, i - 7), i + 1)
            ),
        }
        for i, rate in enumerate(rates)
    ]
    return {"p_bar": 0.2, "sigma_z": sigma_z, "days": days}


def test_control_chart_names_the_days_outside_and_the_shift() -> None:
    falling = interpret.control(chart(*[0.24, 0.21] * 4, *[0.19, 0.16, 0.18, 0.19] * 2))

    assert falling == [
        say("cc_classic_out", n=6, u=4, d=2),
        say("cc_laney_in"),
        say("cc_sigma", z="2,23"),
        say(
            "cc_shift",
            a="23–30 Mayıs",
            sa="üstünde",
            b="31 Mayıs – 7 Haziran",
            sb="altında",
            dir="düşmüş",
        ),
        say("cc_followup"),
    ]
    rising = interpret.control(chart(*[0.19] * 8, *[0.21] * 9, sigma_z=1.0))
    assert rising == [
        say(
            "cc_shift",
            a="23–30 Mayıs",
            sa="altında",
            b="31 Mayıs – 8 Haziran",
            sb="üstünde",
            dir="yükselmiş",
        ),
        say("cc_followup"),
    ]


def test_control_chart_claims_nothing_without_a_clear_shift() -> None:
    assert interpret.control(chart(*[0.21, 0.19] * 8, sigma_z=0.9)) == []
    # two long runs on the same side, parted by a short one
    assert interpret.control(chart(*[0.21] * 8, 0.19, *[0.21] * 8, sigma_z=0.9)) == []
    outside = interpret.control(chart(0.24, 0.2, sigma_z=0.9, laney=0.03))
    assert outside == [say("cc_classic_out", n=1, u=1, d=0)]


USUAL = {  # difference to no rule per room and day, and half of its interval
    "threshold": {
        "seen": (7.9, 0.2),
        "idle": (-77, 2),
        "mean_wait": (4.7, 0.2),
        "overtime": (0.7, 0.2),
    },
    "cost": {"seen": (5.6, 0.2), "idle": (-56, 2), "mean_wait": (3.1, 0.2), "overtime": (0.2, 0.3)},
    "ev": {"seen": (9.5, 0.2), "idle": (-96, 2), "mean_wait": (8.6, 0.3), "overtime": (4.7, 0.7)},
}


def effect(selected: str = "threshold", **changes) -> list[str]:
    """Sentences of the rule effect; `changes` holds other differences per rule."""
    rules = {rule: {**diffs, **changes.get(rule, {})} for rule, diffs in USUAL.items()}
    metrics = {
        key: {
            rule: {
                "mean": 1.4 + diffs[key][0],
                "diff": {
                    "mean": diffs[key][0],
                    "lo": diffs[key][0] - diffs[key][1],
                    "hi": diffs[key][0] + diffs[key][1],
                },
            }
            for rule, diffs in rules.items()
        }
        for key in interpret.METRICS
    }
    answer = {"selected": selected, "reps": 500, "level": 0.95, "metrics": metrics}
    return interpret.rule_effect(answer, DECIDED)


SOURCE = say("ef_source", reps=500)
THREE = [
    say(
        "ef_three",
        reps=500,
        seen="havayolu +9,5; eşik +7,9; maliyet +5,6",
        wait="havayolu +8,6; eşik +4,7; maliyet +3,1",
    ),
    say("ef_tradeoff"),
    say("ef_limit_ok", lim=15),
]


def test_rule_effect_names_the_gain_and_its_price() -> None:
    gain = say("ef_good", rule="Eşik kuralı", n="7,9", nr="7,7–8,1", i="77", ir="75–79")
    price = say("ef_cost", w="4,7", wr="4,5–4,9", o="0,7", or_="0,5–0,9")
    assert effect() == [gain, price, say("sig_all", conf="%95"), *THREE, SOURCE]

    # an overtime difference that may be chance is left out of the price
    gain = say("ef_good", rule="Maliyet kuralı", n="5,6", nr="5,4–5,8", i="56", ir="54–58")
    price = say("ef_cost_wait", w="3,1", wr="2,9–3,3")
    unsure = say("sig_not", names="mesai aşımı")
    assert effect("cost") == [gain, price, unsure, *THREE, SOURCE]
    # the tiles of the chart show 7.85 as 7,8
    assert "ortalama 7,8 hasta" in effect(threshold={"seen": (7.85, 0.2)})[0]
    # a clear difference never shows an interval that starts at 0
    price = say("ef_cost", w="4,7", wr="4,5–4,9", o="0,12", or_="0,03–0,21")
    assert effect(threshold={"overtime": (0.12, 0.09)})[1] == price
    assert effect("none") == [say("ef_none"), *THREE, SOURCE]


def test_rule_effect_in_another_direction_lists_every_difference() -> None:
    other = {"seen": (-1.1, 0.2), "idle": (0, 2), "overtime": (0, 0)}

    lines = effect(threshold=other)

    listed = "görülen hasta −1,1 (−1,3 … −0,9); boş oda süresi 0 dakika (−2 … +2); "
    listed += "ortalama bekleme +4,7 dakika (+4,5 … +4,9)"
    assert lines[:3] == [
        say("ef_other", rule="Eşik kuralı", list=listed),
        say("sig_not", names="boş oda süresi"),
        say("sig_same", names="mesai aşımı"),
    ]


def test_rule_effect_of_a_rule_that_hardly_changes_anything() -> None:
    nothing = dict.fromkeys(interpret.METRICS, (0, 0))
    tiny = {**nothing, "seen": (0.01, 0.01)}

    assert effect(threshold=nothing)[0] == say("ef_zero", rule="eşik kuralı")
    assert effect(threshold=tiny)[0] == say("ef_tiny", rule="eşik kuralı", n="+0,01")
    unchanged = dict.fromkeys(USUAL, nothing)
    assert effect(**unchanged) == [say("ef_zero", rule="eşik kuralı"), SOURCE]


def test_three_rules_are_compared_by_the_numbers_on_the_screen() -> None:
    slow = effect(threshold={"mean_wait": (14.0, 0.2)})
    assert slow[4:6] == [
        say("ef_best", a="havayolu kuralı", b="eşik kuralı"),
        say("ef_limit_over", lim=15, names="eşik"),
    ]
    both = {rule: {"mean_wait": (wait, 0.2)} for rule, wait in (("threshold", 14), ("ev", 20))}
    assert effect(**both)[5] == say("ef_limit_over", lim=15, names="havayolu ve eşik")
    # no order when two rules look the same, or when one rule leads in both and the others swap
    for change in ({"seen": (9.52, 0.2)}, {"mean_wait": (2.0, 0.2)}):
        assert effect(threshold=change)[4] == say("ef_limit_ok", lim=15)


def check(*rates: tuple[float, float], errors: tuple[float, float], **values) -> list[str]:
    """Sentences of groups of 1,000 with (predicted, observed); every interval is ± 2 points."""
    groups = [
        {
            "group": i + 1,
            "n": 1000,
            "p_max": predicted + 0.05,
            "predicted": predicted,
            "observed": observed,
            "lo": observed - 0.02,
            "hi": observed + 0.02,
        }
        for i, (predicted, observed) in enumerate(rates)
    ]
    usual = {"slope": 1.08, "slope_ok": True, "brier": 0.1442, "limits": {"slope": [0.8, 1.2]}}
    answer = {"groups": groups, "n": 1000 * len(rates), "level": 0.95, **usual, **values}
    return interpret.calibration(answer, dict(zip(("rf", "lr"), errors, strict=True)), DECIDED)


def test_calibration_names_the_groups_the_scores_and_the_better_model() -> None:
    lines = check((0.05, 0.06), (0.15, 0.12), (0.27, 0.28), (0.37, 0.42), errors=(0.58, 3.43))

    assert lines == [
        say("cal_some", g=4, n=2, conf="%95"),
        say("cal_worst", i=4, p="%37,0", o="%42,0"),
        say("cal_threshold", thr="%30", i=3, p="%27,0", o="%28,0"),
        say("cal_slope_in", s="1,08", lo="0,80", hi="1,20"),
        say("cal_brier", b="0,1442", rate="%22,0", ref="0,1716"),
        say("cal_compare", rf="0,58", lr="3,43", best="rastgele orman"),
    ]


def test_calibration_claims_only_what_the_check_shows() -> None:
    # every group is off, no group holds the threshold, the scores show no strength
    poor = {"slope": 1.3, "slope_ok": False, "brier": 0.09}
    lines = check((0.05, 0.12), (0.15, 0.07), errors=(1.004, 0.996), **poor)
    assert lines == [
        say("cal_no_group", g=2, conf="%95"),
        say("cal_worst", i=2, p="%15,0", o="%7,0"),
    ]

    better = check((0.05, 0.12), (0.15, 0.07), errors=(1.2, 0.9), **poor)
    assert better[2:] == [say("cal_compare", rf="1,20", lr="0,90", best="lojistik regresyon")]


CLEAR = {  # difference per room and day, half of its interval, mean with the rule, passes needed
    "seen": (7.85, 0.26, 35.2, 8),
    "mean_wait": (4.97, 0.39, 6.33, 12),
    "idle": (-77.18, 2.65, 60.0, 23),
    "overtime": (0.54, 0.2, 0.9, 400),
    "long_waits": (26.2, 9.5, 28.3, 60),
    "long_waits_noon": (0.1, 0.2, 2.2, 90),
    "long_share": (0.031, 0.01, 0.0333, 60),
}


def replication(
    rule: str = "threshold",
    changes: dict | None = None,
    plan: dict | None = None,
    pilot: tuple[float, ...] = (7.83, 7.88, 7.85, 7.84, 7.86),
    **values,
) -> list[str]:
    """Sentences of a finished replication test; `changes` holds other differences."""
    metrics = [
        {
            "key": key,
            "primary": key in ("seen", "mean_wait", "idle"),
            "diff": diff,
            "lo": diff - half,
            "hi": diff + half,
            "base_mean": mean - diff,
            "rule_mean": mean,
            "need_R": need,
            "pilot": pilot if key == "seen" else (99.0,),
        }
        for key, (diff, half, mean, need) in {**CLEAR, **(changes or {})}.items()
    ]
    usual = {"k0": 5, "R": 23, "need_R": 23, "capped": False, "gamma": 0.1, "metrics": metrics}
    test = {"R": 23, "G": 27, "alpha_used": 0.05 / 3, "criterion_met": True, "metrics": metrics}
    test |= {"cfg": {"rule": {"type": rule}}, "plan": {**usual, **(plan or {})}, **values}
    return interpret.replication(test, DECIDED)


PASSES = [
    say("rep_pilot", k=5, lo="+7,83", hi="+7,88"),
    say("rep_need", g="%10", n="23", m="boş oda süresi"),
    say("rep_met", n="23", g=27),
]


def long_waits(queue: str, noon: str) -> str:
    causes = [say("rep_long_queue", x=queue)] if queue else []
    return say("rep_long_why", parts=", ".join([*causes, say("rep_long_noon", x=noon)]))


LIMIT = [
    say("rep_long", lim=60, g=27, n="28,3", p="%0,033", b="2,1"),
    long_waits(queue="26,1", noon="2,2"),
]


def test_replication_test_explains_its_passes_and_the_differences() -> None:
    assert replication() == [
        *PASSES,
        say("rep_seen", d="7,85", dir="çok", r="7,59–8,11"),
        say("rep_idle", d="77,18", dir="az", r="74,53–79,83"),
        say("rep_wait_up", d="4,97", r="4,58–5,36", w="6,33", lim=15, where="altında"),
        say("sig_all", conf="%98,3"),
        *LIMIT,
    ]
    assert say("sig_all", conf="%95,0") in replication(alpha_used=0.05)


def test_replication_test_explains_the_waits_above_the_limit() -> None:
    nobody = {key: (0.0, 0.0, 0.0, None) for key in ("long_waits", "long_waits_noon", "long_share")}
    assert replication(changes=nobody)[-1] == say("rep_long_none", lim=60)
    # new with the rule, rare, and all of them through lunch
    rare = {key: (0.04, 0.05, 0.04, 9) for key in ("long_waits", "long_waits_noon")}
    assert replication(changes=rare)[-2:] == [
        say("rep_long", lim=60, g=27, n="0,04", p="%0,033", b="0"),
        long_waits(queue="", noon="0,04"),
    ]


def test_replication_test_in_the_other_direction() -> None:
    fewer = {"seen": (-7.55, 0.05, 20, 1), "idle": (76.67, 0.5, 90, 1)}
    fewer["mean_wait"] = (-1.27, 0.03, 0.1, 1)

    assert replication(changes=fewer, plan={"R": 5}, pilot=(-7.551, -7.549), R=5) == [
        say("rep_pilot_same", k=5, d="−7,55"),
        say("rep_enough"),
        say("rep_met", n="5", g=27),
        say("rep_seen", d="7,55", dir="az", r="7,50–7,60"),
        say("rep_idle", d="76,67", dir="çok", r="76,17–77,17"),
        say("rep_wait_down", d="1,27", r="1,24–1,30"),
        say("sig_all", conf="%98,3"),
        *LIMIT,
    ]


def test_replication_test_tells_how_the_pass_count_changed() -> None:
    capped = replication(plan={"need_R": 2448, "R": 1000, "capped": True}, R=640)
    assert capped[1:5] == [
        say("rep_need", g="%10", n="2.448", m="boş oda süresi"),
        say("rep_capped", n="2.448", max="1.000"),
        say("rep_more", a="1.000", b="640"),
        say("rep_met", n="640", g=27),
    ]
    assert replication(R=1000, criterion_met=False)[2:4] == [
        say("rep_more", a="23", b="1.000"),
        say("rep_not_met", n="1.000"),
    ]


def test_replication_test_claims_only_clear_differences() -> None:
    changes = {
        "seen": (0.1, 0.2, 27, 8),
        "idle": (0, 0, 137, None),
        "mean_wait": (0.012, 0.01, 15, 9),
    }
    assert replication(changes=changes)[3:] == [
        # more decimals instead of an interval that starts at 0, and the limit itself is too much
        say("rep_wait_up", d="0,012", r="0,002–0,022", w="15,00", lim=15, where="üstünde"),
        say("sig_not", names="görülen hasta"),
        say("sig_same", names="boş oda süresi"),
        *LIMIT,
    ]


def test_replication_test_without_any_difference() -> None:
    nothing = dict.fromkeys(CLEAR, (0, 0, 1.4, None))

    assert replication("none", nothing) == [say("rep_zero")]
    assert replication("cost", nothing) == [say("ef_zero", rule="maliyet kuralı")]
    # a rule that changes another KPI does change something
    late = {**nothing, "overtime": (0.5, 0.1, 1, 9)}
    assert replication(changes=late, plan={"R": 5}, pilot=(0.0, 0.0), R=5) == [
        say("rep_pilot_same", k=5, d="0,00"),
        say("rep_enough"),
        say("rep_met", n="5", g=27),
        say("sig_same", names="görülen hasta, ortalama bekleme ve boş oda süresi"),
        say("rep_long", lim=60, g=27, n="1,4", p="%1,400", b="1,4"),
        long_waits(queue="", noon="1,4"),
    ]


def test_page_has_a_box_for_every_list() -> None:
    boxes = set(re.findall(r"showLines\('(\w+)'", PAGE))
    assert "inRoom" in boxes and boxes <= set(re.findall(r'id="(\w+)"', PAGE))


def test_control_chart_opens_with_the_classic_limits() -> None:
    classic, laney = (PAGE.index(f'<button id="{key}"') for key in ("stClassic", "stLaney"))
    assert classic < laney
    assert '<button id="stClassic" class="on"' in PAGE and "laney:false}" in PAGE


def test_page_has_no_inline_styles_or_handlers() -> None:
    assert "style=" not in PAGE
    assert not re.findall(r"\son[a-z]+\s*=\s*[\"'`{]", PAGE)


def test_calibration_note_names_the_file_of_each_model() -> None:
    forest, logistic = re.search(r"Kaynak: \$\{KC.source==='rf'\?'(.*?)':'(.*?)'\}", PAGE).groups()
    assert forest.endswith("simulation/data/risks_decision_model.csv.gz")
    assert logistic.endswith("simulation/data/risks_all_days.csv.gz")


def test_page_offers_the_levels_and_the_names_of_the_sentences() -> None:
    levels = re.search(r'<select id="alpha">(.*?)</select>', PAGE)[1]
    alphas = [float(value) for value in re.findall(r'value="([\d.]+)"', levels)]
    names = re.search(r"const SRC_TR=\{(.*?)\};", PAGE)[1]

    assert tuple(round(100 * (1 - alpha)) for alpha in alphas) == interpret.CONFIDENCE
    assert dict(re.findall(r"(\w+):'(.*?)'", names)) == interpret.SOURCES
