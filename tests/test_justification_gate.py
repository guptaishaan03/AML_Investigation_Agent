"""Justification gate: verify-and-repair, fail closed (2026-12-10).

Stub generators stand in for the LLM: the gate's contract is what is
tested - a clean draft passes untouched, a stray number produces
provenance-aware repair notes, and a draft that never verifies is
never presented as a justification.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent.graph.justification_gate import verify_and_repair

POLICY = {"decision": "ESCALATE_L2", "confidence": 0.87,
          "reasons": ["Structuring pattern detected"],
          "required_next_actions": ["FILE_SAR", "COLLECT_CUSTOMER_DOCUMENTS"],
          "debug_signals": {"score": 28520.0}}
FINDINGS = {"counterparties": [
    {"canonical_name": "ACME LLC", "alerted_count": 5, "alerted_total": 28520.0,
     "full_count": 9, "full_total": 46000.0}]}
FIGURES = {"alerted_total": 46000.0}

CLEAN = {
    "case_summary": "ACME LLC moved 46000 in alerted credits. Decision: ESCALATE_L2.",
    "risk_assessment_summary": "Structuring pattern detected across the alerted set.",
    "policy_alignment_explanation": "The decision ESCALATE_L2 follows the policy reasons.",
    "recommended_action_rationale": "Next: file sar and collect customer documents.",
}
INVENTED = dict(CLEAN, case_summary="ACME LLC moved 46000 plus a 25000 side payment. "
                                     "Decision: ESCALATE_L2.")
DERIVED = dict(CLEAN, case_summary="ACME LLC moved 46000; 62 percent of the period "
                                   "volume was alerted. Decision: ESCALATE_L2.")
NO_ACTIONS = dict(CLEAN, recommended_action_rationale="We should look closer soon.")


def stub(*drafts):
    queue = list(drafts)
    seen_notes = []

    def generate(notes):
        seen_notes.append(notes)
        return queue.pop(0) if len(queue) > 1 else queue[0]

    generate.seen_notes = seen_notes
    return generate


def test_clean_draft_passes_untouched():
    g = stub(CLEAN)
    out = verify_and_repair(g, POLICY, FINDINGS, FIGURES)
    assert out["status"] == "verified" and out["attempts"] == 1
    assert out["justification"] == CLEAN
    assert g.seen_notes == [None]


def test_invented_number_is_named_in_repair_notes():
    g = stub(INVENTED, CLEAN)
    out = verify_and_repair(g, POLICY, FINDINGS, FIGURES)
    assert out["status"] == "verified" and out["attempts"] == 2
    assert "25000" in g.seen_notes[1] and "Remove the number" in g.seen_notes[1]


def test_derived_number_gets_restate_instruction():
    g = stub(DERIVED, CLEAN)
    out = verify_and_repair(g, POLICY, FINDINGS, FIGURES)
    assert out["status"] == "verified" and out["attempts"] == 2
    assert "Do not compute" in g.seen_notes[1]


def test_missing_actions_are_named_exactly():
    g = stub(NO_ACTIONS, CLEAN)
    out = verify_and_repair(g, POLICY, FINDINGS, FIGURES)
    assert out["status"] == "verified"
    assert "file sar" in g.seen_notes[1] and "collect customer documents" in g.seen_notes[1]


def test_unverifiable_draft_fails_closed():
    g = stub(INVENTED)
    out = verify_and_repair(g, POLICY, FINDINGS, FIGURES)
    assert out["status"] == "failed"
    assert out["justification"] is None
    assert out["attempts"] == 3  # 1 draft + MAX_REPAIRS
    assert out["stray_numbers"] and out["stray_numbers"][0]["class"] == "invented"
