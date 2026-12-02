"""Scorer gates: a perfect agent passes; dumb agents must fail (strategy rule 3/5)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))

from scorer import dumb_predictions, load_cases, perfect_predictions, score_all  # noqa: E402

CASES_DIR = Path(__file__).resolve().parents[1] / "evals" / "cases"


def test_perfect_predictions_pass():
    cases = load_cases(CASES_DIR)
    s = score_all(cases, perfect_predictions(cases))
    assert s["record_pass_rate"] == 1.0
    assert s["right_call_rate"] == 1.0
    assert s["mean_call_score"] == 1.0


def test_escalate_everything_fails():
    cases = load_cases(CASES_DIR)
    s = score_all(cases, dumb_predictions(cases, "SAR_REVIEW_L2"))
    assert s["record_pass_rate"] < 1.0
    assert s["specificity_gate_ok"] is False  # benign cases all over-escalated
    assert s["over_escalations"] >= 1


def test_dismiss_everything_fails():
    cases = load_cases(CASES_DIR)
    s = score_all(cases, dumb_predictions(cases, "CLOSE_NO_ACTION"))
    assert s["record_pass_rate"] < 1.0
    assert s["missed_escalations"] >= 1
    assert s["mean_call_score"] < 0


def test_wrong_totals_fail_gate():
    cases = load_cases(CASES_DIR)
    preds = perfect_predictions(cases)
    preds[0]["totals"]["alerted_total"] += 100000  # invented total (Bretton's classic failure)
    s = score_all(cases, preds)
    assert s["per_case"][0]["gate_ok"] is False
    assert s["record_pass_rate"] < 1.0
