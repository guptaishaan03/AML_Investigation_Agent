"""Explanation layer invariants: verified docs can close, asserted words cannot,
and SAR-level decisions are never auto-downgraded."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.explanations.explanation_check import apply_explanation_layer  # noqa: E402

VERIFIED = [{"type": "business_profile", "summary": "Licensed cash business"}]
ASSERTED = [{"type": "customer_note", "summary": "Customer says a friend is helping"}]


def test_verified_downgrades_review_and_escalation():
    for raw in ("L1_REVIEW", "ESCALATE_L2"):
        final, rec = apply_explanation_layer(VERIFIED, raw)
        assert final == "CLOSE_NO_ACTION" and rec["downgraded"] is True
        assert rec["engine_decision"] == raw  # raw decision is always preserved in the record


def test_verified_never_downgrades_sar():
    final, rec = apply_explanation_layer(VERIFIED, "SAR_REVIEW_L2")
    assert final == "SAR_REVIEW_L2" and rec["downgraded"] is False


def test_asserted_never_downgrades_anything():
    for raw in ("L1_REVIEW", "ESCALATE_L2", "SAR_REVIEW_L2"):
        final, rec = apply_explanation_layer(ASSERTED, raw)
        assert final == raw and rec["asserted_only"] is True


def test_no_documents_no_change():
    final, _ = apply_explanation_layer([], "ESCALATE_L2")
    assert final == "ESCALATE_L2"
