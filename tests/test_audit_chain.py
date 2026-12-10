"""Section 5: the audit log is tamper-evident. Append-only was a
module convention; the hash chain makes any edit, deletion or
insertion into history detectable by verify_chain()."""
import sqlite3

from agent.audit import audit_log


def _state(cid, decision="ESCALATE_L2"):
    return {"enriched_case": {"case_id": cid, "customer_id": "C1"},
            "policy_decision": {"policy_version": "GT_V1", "decision": decision,
                                "reasons": ["r"]},
            "risk_signals": [], "behavior_signals": [],
            "llm_justification_meta": {"model": "m"},
            "llm_justification": {"summary": "s"},
            "validation_ok": True, "validation_errors": []}


def test_chain_verifies_on_fresh_log(tmp_path):
    db = tmp_path / "audit.db"
    for i in range(3):
        audit_log.record_run(_state(f"CASE-{i}"), db_path=db)
    result = audit_log.verify_chain(db_path=db)
    assert result["ok"] and result["checked"] == 3 and result["legacy_rows"] == 0


def test_tampered_row_is_detected_and_named(tmp_path):
    db = tmp_path / "audit.db"
    audit_log.record_run(_state("CASE-1"), db_path=db)
    bad_id = audit_log.record_run(_state("CASE-2"), db_path=db)
    audit_log.record_run(_state("CASE-3"), db_path=db)
    conn = sqlite3.connect(db)
    conn.execute("UPDATE investigation_runs SET decision = 'CLOSE_NO_ACTION' WHERE run_id = ?",
                 (bad_id,))
    conn.commit(); conn.close()
    result = audit_log.verify_chain(db_path=db)
    assert not result["ok"] and result["first_bad_run_id"] == bad_id


def test_deleted_row_breaks_the_chain(tmp_path):
    db = tmp_path / "audit.db"
    audit_log.record_run(_state("CASE-1"), db_path=db)
    mid = audit_log.record_run(_state("CASE-2"), db_path=db)
    audit_log.record_run(_state("CASE-3"), db_path=db)
    conn = sqlite3.connect(db)
    conn.execute("DELETE FROM investigation_runs WHERE run_id = ?", (mid,))
    conn.commit(); conn.close()
    result = audit_log.verify_chain(db_path=db)
    assert not result["ok"]


def test_legacy_rows_are_counted_not_failed(tmp_path):
    db = tmp_path / "audit.db"
    # a pre-chain row, written the old way (no hashes)
    conn = sqlite3.connect(db)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(audit_log._SCHEMA)
    conn.execute("INSERT INTO investigation_runs (recorded_at, input_hash) VALUES ('2026-01-01', 'x')")
    conn.commit(); conn.close()
    audit_log.record_run(_state("CASE-NEW"), db_path=db)
    result = audit_log.verify_chain(db_path=db)
    assert result["ok"] and result["legacy_rows"] == 1 and result["checked"] == 1
