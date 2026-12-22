"""Template 1: slots close to the consultation length, no overbooking.

Idea: a slot much longer than the consultation builds idle time into the template. The 12-minute
slot is close to the 10.7-minute mean consultation, and nobody is double-booked. This template is
also the baseline without a rule.
"""

from template_base import Template, render_html

TEMPLATE = Template(
    key="t1_short_slots",
    name="Template 1 - Short slots (12 min), no overbooking",
    idea=(
        "Fit more patients by matching the slot length to the consultation length "
        "instead of overbooking. It is also the baseline without a rule."
    ),
    n_slots=20,
    slot_min=12,
)

if __name__ == "__main__":
    print("Saved:", render_html(TEMPLATE))
