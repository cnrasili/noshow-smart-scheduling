import pytest

from overbooking_service.rules import OverbookingRule, decide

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


CLOSED = "Slot is booked; no extra booking in the last 3 slots of a block"


@pytest.mark.parametrize(
    ("booked_risks", "slots_after", "allow", "overbook", "reason"),
    [
        # The fourth slot from the end is open
        ([0.41], 3, True, True, "Slot is booked; booked patient risk 0.41 >= 0.30"),
        ([0.41], 2, False, False, CLOSED),
        ([0.41], 0, False, False, CLOSED),
        # A last slot keeps its normal booking
        ([], 0, True, False, "Slot is empty"),
        ([0.80, 0.90], 0, False, False, "Slot is full (2/2 patients)"),
    ],
)
def test_last_slots_take_no_extra_booking(booked_risks, slots_after, allow, overbook, reason):
    decision = decide(booked_risks, 2, RULE, slots_after)
    assert (decision.allow, decision.overbook, decision.reason) == (allow, overbook, reason)


def test_rule_without_closed_slots_opens_the_last_slot():
    assert decide([0.41], 2, OverbookingRule(threshold=0.30, closed_last_slots=0), 0).overbook


@pytest.mark.parametrize(
    "values",
    [{"threshold": -0.1}, {"threshold": 1.5}, {"threshold": 0.30, "closed_last_slots": -1}],
)
def test_invalid_rule_is_rejected(values):
    with pytest.raises(ValueError):
        OverbookingRule(**values)
