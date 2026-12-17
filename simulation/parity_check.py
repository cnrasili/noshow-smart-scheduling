"""Check that the simulation's threshold rule and the overbooking service decide the same way.

The service (overbooking-service/overbooking_service/rules.py) is imported, not changed. Random
slots (place in the session, risks of the booked patients, capacity, overbooks so far) are fed to
both and the answers compared. Also prints the setting differences between config.yaml and
docs/decisions.json.

    python simulation/parity_check.py
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SERVICE = HERE.parent / "overbooking-service"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(SERVICE))

import clinic_sim as cs  # noqa: E402

from overbooking_service.rules import OverbookingRule, SlotContext, decide  # noqa: E402


def main() -> int:
    path = HERE.parent / "docs" / "decisions.json"
    decisions = json.loads(path.read_text(encoding="utf-8"))
    n_slots = decisions["n_slots"]
    rng = np.random.default_rng(7)
    mismatches, total = [], 20000
    for _ in range(total):
        threshold = float(rng.choice([0.1, 0.2, 0.3, 0.4, 0.5]))
        capacity = int(rng.integers(1, 4))
        n = int(rng.integers(0, capacity + 1))
        risks = [float(x) for x in rng.beta(2, 4, n)]
        used = int(rng.integers(0, 9))
        slot = int(rng.integers(0, n_slots))
        occupied = set(int(i) for i in rng.choice(n_slots, size=used, replace=False)) - {slot}
        before_lunch = bool(rng.integers(0, 2))
        rule = OverbookingRule(threshold=threshold)
        service = decide(
            risks, capacity, rule, SlotContext(slot, n_slots, before_lunch, frozenset(occupied))
        ).allow
        if not risks:
            sim = True  # the simulation books an empty slot without asking the policy
        else:
            # Neither the service nor the simulation has a daily limit
            policy = cs.threshold_rule(threshold, max_per_slot=capacity)
            sim = not cs.slot_rejection(slot, n_slots, before_lunch, occupied) and policy(
                risks, used
            )
        if service != sim:
            mismatches.append((slot, risks, capacity, used, threshold, service, sim))
    print(f"{total} random slots compared: {len(mismatches)} differences")
    for m in mismatches[:5]:
        print("  slot, risks, capacity, used, threshold, service, sim =", m)

    text = (SERVICE / "config.yaml").read_text(encoding="utf-8")

    def setting(key: str) -> str:
        return re.search(rf"^\s*{key}:\s*(\S+)", text, re.M).group(1)

    wanted = {
        "threshold": decisions["threshold"],
        "service_minutes": decisions["service_mean_min"],
    }
    print("\nSettings: service config.yaml vs docs/decisions.json")
    for key, value in wanted.items():
        have = float(setting(key))
        flag = "ok" if have == value else "DIFFERS: CEN must update config.yaml and its tests"
        print(f"  {key:22s} service {have:g}  decision {value:g}  {flag}")
    return 1 if mismatches else 0


if __name__ == "__main__":
    raise SystemExit(main())
