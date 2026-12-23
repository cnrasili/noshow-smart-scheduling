from __future__ import annotations

import gzip

import pandas as pd
from ml import risk_files
from sklearn.ensemble import RandomForestClassifier


def test_one_thread_adds_up_the_trees_of_a_forest() -> None:
    features = pd.DataFrame({"LeadDays": range(30)})
    missed = [day % 3 == 0 for day in range(30)]
    forest = RandomForestClassifier(n_estimators=5, n_jobs=-1, random_state=0)
    forest.fit(features, missed)

    risks = risk_files.predicted_risks(forest, features)

    assert forest.n_jobs == 1
    assert (risks == forest.predict_proba(features)[:, 1]).all()


def test_the_packed_copy_holds_the_generated_risks(monkeypatch, tmp_path) -> None:
    processed, packed = tmp_path / "processed", tmp_path / "packed"
    processed.mkdir()
    packed.mkdir()
    monkeypatch.setattr(risk_files, "PROCESSED", processed)
    monkeypatch.setattr(risk_files, "PACKED", packed)
    risks = pd.DataFrame({"AppointmentID": [7, 8], "p": [0.1, 1 / 3]})

    risk_files.write_risks(risks, "risks.csv")

    generated = (processed / "risks.csv").read_bytes().replace(b"\r\n", b"\n")
    copy = (packed / "risks.csv.gz").read_bytes()
    assert gzip.decompress(copy) == generated
    # No time stamp: the same risks give the same file
    assert copy[4:8] == bytes(4)
