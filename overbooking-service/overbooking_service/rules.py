from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import BaseModel, Field


class OverbookingRule(BaseModel):
    """Slot-level overbooking parameters."""

    threshold: float = Field(ge=0, le=1)


@dataclass(frozen=True)
class SlotContext:
    index: int
    day_slots: int
    before_lunch: bool
    overbooked: frozenset[int]

    def rejection(self) -> str | None:
        if self.before_lunch:
            return "Slot is immediately before lunch"
        if self.index - 1 in self.overbooked or self.index + 1 in self.overbooked:
            return "Adjacent slots cannot be overbooked"
        if self.index >= self.day_slots - 3 and any(
            i >= self.day_slots - 3 for i in self.overbooked
        ):
            return "Only one of the final three slots may be overbooked"
        return None


@dataclass(frozen=True)
class Decision:
    allow: bool
    overbook: bool
    reason: str


def decide(
    booked_risks: Sequence[float],
    max_patients: int,
    rule: OverbookingRule,
    context: SlotContext | None = None,
) -> Decision:
    """Decide whether a patient may be booked into a slot of max_patients capacity.

    Context describes the full day, including bookings made in either order.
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

    if context is not None and (reason := context.rejection()):
        return Decision(allow=False, overbook=False, reason=reason)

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
