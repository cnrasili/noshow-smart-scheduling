"""Template 3: a buffer slot in the middle, overbooking only after it and not in the last slot.

Idea: delays caused by overbooking spread to all later patients. A buffer slot lets the clinic room
catch up, and keeping overbooking away from the first half and the last slot limits cascades and
overtime.
"""

from template_base import Template, render_html

TEMPLATE = Template(
    key="t3_buffer_late_overbooking",
    name="Template 3 - Buffer slot + overbooking in the second half",
    idea="Slot 10 stays empty to absorb delays; overbooking is allowed only in slots 11-19.",
    n_slots=20,
    slot_min=12,
    threshold=0.30,
    blocked=(9,),
    overbook_slots=tuple(range(10, 19)),
)

if __name__ == "__main__":
    print("Saved:", render_html(TEMPLATE))
