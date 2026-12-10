"""The gate holds the recorded numbers - and catches a doctored one."""
import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUMMARY = json.loads((ROOT / "evals" / "results" / "scorecard-summary.json").read_text())


def test_recorded_scorecard_passes_the_gate():
    import importlib.util
    spec = importlib.util.spec_from_file_location("gate", ROOT / "evals" / "check_scorecard.py")
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    assert gate.check(SUMMARY) == []


def test_a_dropped_number_fails_by_name():
    import importlib.util
    spec = importlib.util.spec_from_file_location("gate", ROOT / "evals" / "check_scorecard.py")
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    bad = copy.deepcopy(SUMMARY)
    bad["rag"]["precedent_class_agreement_pct"] = 91.0
    bad["missed_escalations"] = 1
    failures = gate.check(bad)
    assert any("precedent agreement" in f for f in failures)
    assert any("missed escalations" in f for f in failures)
