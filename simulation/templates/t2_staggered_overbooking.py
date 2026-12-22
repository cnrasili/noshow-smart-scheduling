"""Template 2: risk-based overbooking, second patient staggered by half a slot.

Idea: a second patient booked at the same minute waits a whole consultation if both attend.
Starting the second patient half a slot later halves the collision.
"""

from template_base import Template, render_html

TEMPLATE = Template(
    key="t2_staggered_overbooking",
    name="Template 2 - Staggered overbooking (second patient +6 min)",
    idea="The same 12-minute slots, but the overbooked patient starts in the middle of the slot.",
    n_slots=20,
    slot_min=12,
    threshold=0.40,
    offset=0.5,
)

if __name__ == "__main__":
    print("Saved:", render_html(TEMPLATE))
