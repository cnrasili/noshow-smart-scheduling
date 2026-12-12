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


@pytest.mark.parametrize("threshold", [-0.1, 1.5])
def test_invalid_rule_is_rejected(threshold):
    with pytest.raises(ValueError):
        OverbookingRule(threshold=threshold)
