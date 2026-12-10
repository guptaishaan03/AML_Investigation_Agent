import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.review.review_queue import (enqueue, get_state, pending_stats,  # noqa: E402
                                       record_override, record_review)

ESC = {"decision": "ESCALATE_L2"}


def _reviewed_item(db):
    enqueue("C1", "ESCALATE_L2", ESC, db_path=db)
    record_review("Q-C1", "UPGRADED_TO_SAR", "AUTO_SAR_CASH_GEO",
                  reviewer="AUTO_L2_V1", db_path=db)


def test_override_supersedes_and_keeps_history(tmp_path):
    db = tmp_path / "q.db"
    _reviewed_item(db)
    state = record_override("Q-C1", "ESCALATE_L2", "OVERRIDE_RULE_ERROR",
                            reviewer="HUMAN_L2_LEAD", note="cash credits were salary, verified",
                            db_path=db)
    assert state["decision"] == "ESCALATE_L2" and state["status"] == "REVIEWED"
    events = [h["event"] for h in state["history"]]
    assert events == ["ENQUEUED", "UPGRADED_TO_SAR", "OVERRIDE"]  # nothing erased


def test_override_requires_a_reviewed_item(tmp_path):
    db = tmp_path / "q.db"
    enqueue("C2", "ESCALATE_L2", ESC, db_path=db)
    with pytest.raises(ValueError):
        record_override("Q-C2", "CLOSE_NO_ACTION", "OVERRIDE_NEW_EVIDENCE",
                        reviewer="HUMAN_L2_LEAD", db_path=db)


def test_pending_stats_sees_age_and_starvation(tmp_path):
    db = tmp_path / "q.db"
    enqueue("C3", "ESCALATE_L2", ESC, db_path=db)
    stats = pending_stats(db_path=db, max_wait_hours=72.0)
    assert stats["pending"] == 1 and stats["over_max_wait"] == 0
    stats0 = pending_stats(db_path=db, max_wait_hours=0.0)
    assert stats0["over_max_wait"] == 1  # any wait at all exceeds a zero budget
