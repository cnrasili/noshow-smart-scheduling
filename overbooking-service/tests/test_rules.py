from itertools import permutations

import pytest

from overbooking_service.rules import OverbookingRule, SlotContext, decide

RULE = OverbookingRule(threshold=0.30)


@pytest.mark.parametrize(
    ("booked_risks", "allow", "overbook", "reason"),
    [
        ([], True, False, "Slot is empty"),
        ([0.41], True, True, "Slot is booked; booked patient risk 0.41 >= 0.30"),
        ([0.30], True, True, "Slot is booked; booked patient risk 0.30 >= 0.30"),
        ([0.29], False, False, "Slot is booked; booked patient risk 0.29 < 0.30"),
        ([0.80, 0.90], False, False, "Slot is full (2/2 patients)"),
    ],
)
def test_decide(booked_risks, allow, overbook, reason):
    decision = decide(booked_risks, 2, RULE)
    assert (decision.allow, decision.overbook, decision.reason) == (allow, overbook, reason)


def test_lowest_booked_risk_is_used():
    decision = decide([0.80, 0.10], 3, RULE)
    assert not decision.allow
    assert "0.10 < 0.30" in decision.reason


@pytest.mark.parametrize(
    ("index", "before_lunch", "occupied", "allow"),
    [
        (18, True, set(), False),  # last slot before lunch
        (17, False, set(), True),
        (10, False, {9}, False),
        (10, False, {11}, False),  # reverse booking order
        (10, False, {8, 12}, True),
        (37, False, {39}, False),  # final three, nonadjacent
        (39, False, {37}, False),
        (38, False, {37}, False),
        (39, False, {38}, False),
        (37, False, {38}, False),
        (38, False, {39}, False),
        (38, False, set(), True),
        (39, False, set(), True),
    ],
)
def test_day_slot_constraints(index, before_lunch, occupied, allow):
    context = SlotContext(index, 40, before_lunch, frozenset(occupied))
    assert decide([0.30], 2, RULE, context).allow is allow
    assert decide([], 2, RULE, context).allow  # normal booking remains possible


@pytest.mark.parametrize("risk", [0.29, 0.30, 0.75, 0.76, 0.99])
def test_risk_threshold_has_no_extra_75_percent_rule(risk):
    assert decide([risk], 2, RULE, SlotContext(10, 40, False, frozenset())).allow == (risk >= 0.30)


def test_one_of_three_slots_stays_without_an_extra_patient():
    # 16 December 2026: above 75% in total, one of three slots is not overbooked
    for order in permutations((10, 11, 12)):
        overbooked = set()
        for index in order:
            context = SlotContext(index, 40, False, frozenset(overbooked))
            if decide([0.99], 2, RULE, context).overbook:
                overbooked.add(index)
        assert 1 <= len(overbooked) <= 2


@pytest.mark.parametrize("values", [{"threshold": -0.1}, {"threshold": 1.5}])
def test_invalid_rule_is_rejected(values):
    with pytest.raises(ValueError):
        OverbookingRule(**values)
