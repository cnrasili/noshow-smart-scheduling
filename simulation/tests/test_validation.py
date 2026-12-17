import importlib
from pathlib import Path

SIMULATION = Path(__file__).resolve().parents[1]


def test_deterministic_checks_pass(monkeypatch) -> None:
    # The simulation scripts import each other as top-level modules
    monkeypatch.syspath_prepend(str(SIMULATION))
    importlib.import_module("validate_simulation").main()
