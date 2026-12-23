"""Risk files for the simulation: the generated CSV and a packed copy in the repository."""

from pathlib import Path

import numpy as np
import pandas as pd

PROCESSED = Path(__file__).resolve().parent / "data" / "processed"
# Committed, so that the simulation pages show the same numbers on every computer
PACKED = Path(__file__).resolve().parents[1] / "simulation" / "data"


def predicted_risks(model, features: pd.DataFrame) -> np.ndarray:
    """No-show risk of every row."""
    # Several threads add up the trees in a changing order, which changes the last digit
    if hasattr(model, "n_jobs"):
        model.n_jobs = 1
    return model.predict_proba(features)[:, 1]


def write_risks(risks: pd.DataFrame, name: str) -> None:
    """Write data/processed/<name> and simulation/data/<name>.gz."""
    risks.to_csv(PROCESSED / name, index=False)
    # Without a time stamp and with one line ending, the same risks give the same file
    packing = {"method": "gzip", "mtime": 0}
    risks.to_csv(PACKED / f"{name}.gz", index=False, lineterminator="\n", compression=packing)
