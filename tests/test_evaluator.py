"""Evaluator-lite: clean narratives pass; invented numbers and wrong-party
figures are caught deterministically."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.evaluator.justification_checks import evaluate_justification  # noqa: E402

FINDINGS = {"counterparties": [
    {"canonical_name": "MERIDIAN TRADING LLC", "alerted_count": 0, "alerted_total": 0,
     "full_count": 1, "full_total": 85000},
    {"canonical_name": "CASH DEPOSIT", "alerted_count": 9, "alerted_total": 88600,
     "full_count": 9, "full_total": 88600}]}
FIGURES = {"alerted_total": 88600, "period_credit_total": 89800,
           "period_debit_total": 85000, "largest_txn": 85000}
POLICY = {"decision": "SAR_REVIEW_L2", "confidence": 0.9,
          "reasons": ["aggregated_score >= 300"], "required_next_actions": ["file_sar", "escalate_l2"],
          "debug_signals": {"aggregated_score": 320.0, "total_alerts": 1}}


def J(**over):
    base = {
        "case_summary": "Nine cash deposits totalling 88600 were made in six days. A wire of 85000 went to MERIDIAN TRADING LLC.",
        "risk_assessment_summary": "The aggregated_score reached 320 across the review period.",
        "policy_alignment_explanation": "The pattern meets the SAR review threshold, so the decision is SAR REVIEW L2.",
        "recommended_action_rationale": "Escalate L2 review and file SAR documentation as required.",
    }
    base.update(over)
    return base


def test_clean_justification_passes():
    r = evaluate_justification(J(), FINDINGS, FIGURES, POLICY)
    assert r["passed"], r["failures"]


def test_invented_number_fails():
    r = evaluate_justification(J(case_summary="Deposits totalling 999999 were observed."), FINDINGS, FIGURES, POLICY)
    assert not r["checks"]["groundedness_numbers"] and not r["passed"]


def test_wrong_counterparty_figure_fails():
    # 88600 is a real case number — but it belongs to CASH DEPOSIT, not to
    # MERIDIAN. Global groundedness passes it; the sentence-level check must not.
    bad = J(case_summary="MERIDIAN TRADING LLC was credited 88600 across 9 deposits.")
    r = evaluate_justification(bad, FINDINGS, FIGURES, POLICY)
    assert r["checks"]["groundedness_numbers"] is True
    assert r["checks"]["groundedness_names"] is False
    assert r["passed"] is False


def test_missing_decision_and_actions_fail():
    r = evaluate_justification(
        J(policy_alignment_explanation="The pattern looks bad.", recommended_action_rationale="We should do something."),
        FINDINGS, FIGURES, POLICY)
    assert r["checks"]["completeness_decision"] is False
    assert r["checks"]["trajectory"] is False


def test_format_failure_short_circuits():
    r = evaluate_justification({"case_summary": "x"}, FINDINGS, FIGURES, POLICY)
    assert r["checks"]["format"] is False and r["passed"] is False
