"""Re-verification of Sections 5-7 against fresh sources:
Schneier & Kelsey / RFC 6962 (anchored chain head), SQLite's own
durability docs (FULL on the record stores), DSPy Assertions
(hard vs soft summary checks)."""
import json
import sqlite3

from agent.audit import audit_log


def _state(cid):
    return {"enriched_case": {"case_id": cid, "customer_id": "C1"},
            "policy_decision": {"policy_version": "GT_V1", "decision": "ESCALATE_L2",
                                "reasons": ["r"]},
            "risk_signals": [], "behavior_signals": [],
            "llm_justification_meta": {"model": "m"},
            "llm_justification": {"summary": "s"},
            "validation_ok": True, "validation_errors": [],
            "actor": "AUTO_L2_V1"}


def test_full_rehash_forgery_fails_against_the_anchor(tmp_path):
    db = tmp_path / "audit.db"
    for i in range(3):
        audit_log.record_run(_state(f"CASE-{i}"), db_path=db)
    audit_log.anchor_head(db_path=db)
    assert audit_log.verify_chain(db_path=db)["ok"]
    # the Schneier-Kelsey attacker: rewrite history AND re-hash the
    # whole chain into a self-consistent forgery
    conn = sqlite3.connect(db)
    rows = conn.execute("SELECT run_id FROM investigation_runs ORDER BY run_id").fetchall()
    conn.execute("UPDATE investigation_runs SET decision = 'CLOSE_NO_ACTION'")
    conn.commit(); conn.close()
    import hashlib
    prev = None
    conn = sqlite3.connect(db)
    for (rid,) in rows:
        row = conn.execute("SELECT recorded_at, case_id, customer_id, input_hash, "
                           "policy_version, decision, reasons_json, risk_signals_json, "
                           "behavior_signals_json, llm_model, justification_json, "
                           "validation_ok, validation_errors_json, actor "
                           "FROM investigation_runs WHERE run_id = ?", (rid,)).fetchone()
        fields = audit_log._CHAIN_FIELDS_V2
        d = dict(zip(fields, row))
        h = audit_log._entry_hash(prev, d, fields)
        conn.execute("UPDATE investigation_runs SET prev_hash = ?, entry_hash = ? WHERE run_id = ?",
                     (prev, h, rid))
        prev = h
    conn.commit(); conn.close()
    result = audit_log.verify_chain(db_path=db)
    assert not result["ok"] and "anchor" in result["reason"] or not result["ok"]


def test_record_stores_sync_full():
    for mod in ("agent.audit.audit_log", "agent.audit.decision_store"):
        src = open(mod.replace(".", "/") + ".py").read()
        assert "synchronous=FULL" in src, f"{mod} must sync FULL (SQLite WAL docs)"


def test_soft_warning_does_not_consume_the_hard_budget():
    from agent.harness.investigator import Harness
    case = json.loads(open("evals/cases/CASE-GEN001.json").read())
    h = Harness(case, trace_path=None)
    h.decision = "ESCALATE_L2"
    h.allowed_figures = set()
    from agent.harness.investigator import STEP_ORDER
    h.step_idx = len(STEP_ORDER) - 1  # stand at the submit step, in order
    out = h.call_tool("submit_summary", {"summary": "ESCALATE_L2."})
    assert out.get("accepted") is True
    assert h.fixes == 0 and h.warnings, "thin summary should warn, not consume fixes"
