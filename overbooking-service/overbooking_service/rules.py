from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import BaseModel, Field


class OverbookingRule(BaseModel):
    """Slot-level overbooking parameters."""

    threshold: float = Field(ge=0, le=1)
    # Last slots of each block without extra bookings; the default serves an older config.yaml
    closed_last_slots: int = Field(default=3, ge=0)


@dataclass(frozen=True)
class Decision:
    allow: bool
    overbook: bool
    reason: str


def decide(
    booked_risks: Sequence[float],
    max_patients: int,
    rule: OverbookingRule,
    slots_after: int | None = None,
) -> Decision:
    """Decide whether a patient may be booked into a slot of max_patients capacity.

    slots_after counts the later slots of the slot's block; without it the last slots are not
    checked.
    """
    if not booked_risks:
        return Decision(allow=True, overbook=False, reason="Slot is empty")

    patients = len(booked_risks)
    if patients >= max_patients:
        return Decision(
            allow=False,
            overbook=False,
            reason=f"Slot is full ({patients}/{max_patients} patients)",
        )

    if slots_after is not None and slots_after < rule.closed_last_slots:
        return Decision(
            allow=False,
            overbook=False,
            reason=(
                "Slot is booked; no extra booking in the last "
                f"{rule.closed_last_slots} slots of a block"
            ),
        )

    # Every booked patient must be likely to miss the appointment
    risk = min(booked_risks)
    if risk < rule.threshold:
        return Decision(
            allow=False,
            overbook=False,
            reason=f"Slot is booked; booked patient risk {risk:.2f} < {rule.threshold:.2f}",
        )

    return Decision(
        allow=True,
        overbook=True,
        reason=f"Slot is booked; booked patient risk {risk:.2f} >= {rule.threshold:.2f}",
    )
