"""Review queue: escalate-side only, idempotent enqueue, reason-coded human
actions, SAR assignment happens here, nothing reviewed twice."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.review.review_queue import enqueue, get_state, list_pending, record_review  # noqa: E402


def test_only_escalate_side_is_queued(tmp_path):
    # Semantics updated in the storage pass (product-v2): L1_REVIEW is a
    # review work item (the API has always treated it as queueable, and the
    # automated reviewer downgrades INTO it), so it queues. Only the
    # dismiss-side CLOSE_NO_ACTION stays out.
    db = tmp_path / "q.db"
    assert enqueue("C1", "CLOSE_NO_ACTION", {}, db_path=db) is None
    assert enqueue("C2", "L1_REVIEW", {}, db_path=db) == "Q-C2"
    assert enqueue("C3", "ESCALATE_L2", {}, db_path=db) == "Q-C3"
    assert [s["case_id"] for s in list_pending(db_path=db)] == ["C2", "C3"]


def test_enqueue_idempotent(tmp_path):
    db = tmp_path / "q.db"
    enqueue("C3", "ESCALATE_L2", {}, db_path=db)
    enqueue("C3", "ESCALATE_L2", {}, db_path=db)
    assert len(list_pending(db_path=db)) == 1


def test_human_upgrades_to_sar_with_reason(tmp_path):
    db = tmp_path / "q.db"
    qid = enqueue("C3", "ESCALATE_L2", {}, db_path=db)
    state = record_review(qid, "UPGRADED_TO_SAR", "SAR_WARRANTED_PATTERN", "reviewer-1", db_path=db)
    assert state["decision"] == "SAR_REVIEW_L2"
    assert state["status"] == "REVIEWED"
    assert list_pending(db_path=db) == []
    assert [h["event"] for h in state["history"]] == ["ENQUEUED", "UPGRADED_TO_SAR"]


def test_reason_codes_enforced(tmp_path):
    db = tmp_path / "q.db"
    qid = enqueue("C3", "ESCALATE_L2", {}, db_path=db)
    with pytest.raises(ValueError):
        record_review(qid, "CONFIRMED", "BECAUSE_I_SAID_SO", "r", db_path=db)
    with pytest.raises(ValueError):
        record_review(qid, "CONFIRMED", "OTHER", "r", note="", db_path=db)
    with pytest.raises(ValueError):
        record_review(qid, "DELETE", "CONFIRMED_AS_ESCALATED", "r", db_path=db)


def test_no_double_review(tmp_path):
    db = tmp_path / "q.db"
    qid = enqueue("C3", "ESCALATE_L2", {}, db_path=db)
    record_review(qid, "CONFIRMED", "CONFIRMED_AS_ESCALATED", "r", db_path=db)
    with pytest.raises(ValueError):
        record_review(qid, "CONFIRMED", "CONFIRMED_AS_ESCALATED", "r", db_path=db)
    assert get_state(qid, db_path=db)["status"] == "REVIEWED"
