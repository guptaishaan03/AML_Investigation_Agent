"""Storage correctness: WAL + busy-timeout under concurrent writers, event
replay fidelity for the queue, integrity checks, and the queueable-set fix
(L1_REVIEW creates a work item)."""
import sqlite3
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.audit.audit_log import record_run, _connect as audit_connect  # noqa: E402
from agent.review.review_queue import enqueue, get_state, list_pending, record_review  # noqa: E402
from agent.storage_check import check_store  # noqa: E402


def _final_state(case_id):
    return {"enriched_case": {"case_id": case_id, "customer_id": "cust"},
            "policy_decision": {"decision": "ESCALATE_L2", "reasons": ["r"], "policy_version": "GT_V1"},
            "llm_justification_meta": {}, "validation_ok": True, "validation_errors": []}


def test_wal_mode_active(tmp_path):
    db = tmp_path / "a.db"
    conn = audit_connect(db)
    try:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    finally:
        conn.close()


def test_concurrent_audit_appends_lose_nothing(tmp_path):
    db = tmp_path / "audit.db"
    errors = []

    def worker(n):
        try:
            for i in range(25):
                record_run(_final_state(f"C-{n}-{i}"), db_path=db)
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    conn = sqlite3.connect(db)
    try:
        assert conn.execute("SELECT COUNT(*) FROM investigation_runs").fetchone()[0] == 200
    finally:
        conn.close()
    assert check_store(db)["integrity"] == "ok"


def test_l1_review_is_queueable(tmp_path):
    db = tmp_path / "q.db"
    qid = enqueue("CASE-L1", "L1_REVIEW", {}, db_path=db)
    assert qid is not None
    assert [i["case_id"] for i in list_pending(db_path=db)] == ["CASE-L1"]


def test_replay_matches_folded_events(tmp_path):
    db = tmp_path / "q.db"
    qid = enqueue("CASE-R", "ESCALATE_L2", {}, db_path=db)
    record_review(qid, "UPGRADED_TO_SAR", "SAR_WARRANTED_PATTERN", "rev", db_path=db)
    state = get_state(qid, db_path=db)
    assert state["status"] == "REVIEWED" and state["decision"] == "SAR_REVIEW_L2"
    assert [h["event"] for h in state["history"]] == ["ENQUEUED", "UPGRADED_TO_SAR"]
    # One verdict per item, by design: a second review is rejected, so the
    # recorded history can never be rewritten by a later action.
    import pytest
    with pytest.raises(ValueError, match="not PENDING"):
        record_review(qid, "CONFIRMED", "CONFIRMED_AS_ESCALATED", "rev", db_path=db)
    # Independent fold of the raw event table must agree with get_state.
    conn = sqlite3.connect(db)
    try:
        rows = conn.execute(
            "SELECT event_type FROM review_events WHERE queue_id = ? ORDER BY event_id",
            (qid,)).fetchall()
    finally:
        conn.close()
    assert [r[0] for r in rows] == ["ENQUEUED", "UPGRADED_TO_SAR"]
    assert check_store(db)["integrity"] == "ok"


def test_concurrent_queue_writes(tmp_path):
    db = tmp_path / "q.db"
    errors = []

    def worker(n):
        try:
            qid = enqueue(f"CASE-W{n}", "ESCALATE_L2", {}, db_path=db)
            record_review(qid, "CONFIRMED", "CONFIRMED_AS_ESCALATED", "rev", db_path=db)
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    conn = sqlite3.connect(db)
    try:
        assert conn.execute("SELECT COUNT(*) FROM review_events").fetchone()[0] == 16
    finally:
        conn.close()
