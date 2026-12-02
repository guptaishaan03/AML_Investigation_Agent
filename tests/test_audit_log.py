"""Audit log: append-only, one immutable row per run, examiner read view."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.audit.audit_log import input_hash, list_runs, record_run  # noqa: E402


def _state(case_id="CASE-X1", decision="ESCALATE_L2"):
    return {
        "enriched_case": {"case_id": case_id, "customer_id": "CUST-1", "alerts": []},
        "policy_decision": {"case_id": case_id, "policy_version": "GT_V1",
                            "decision": decision, "reasons": ["rule_a"]},
        "risk_signals": {"score": 10},
        "behavior_signals": {"burst": True},
        "llm_justification": {"summary": "text"},
        "llm_justification_meta": {"model": "local-test"},
        "validation_ok": True,
        "validation_errors": [],
    }


def test_record_and_read_back(tmp_path):
    db = tmp_path / "runs.db"
    rid = record_run(_state(), db_path=db)
    assert rid == 1
    rows = list_runs(db_path=db)
    assert len(rows) == 1
    r = rows[0]
    assert r["case_id"] == "CASE-X1"
    assert r["decision"] == "ESCALATE_L2"
    assert r["policy_version"] == "GT_V1"
    assert r["validation_ok"] == 1
    assert r["input_hash"] == input_hash({"case_id": "CASE-X1", "customer_id": "CUST-1", "alerts": []})


def test_append_only_accumulates(tmp_path):
    db = tmp_path / "runs.db"
    record_run(_state(), db_path=db)
    record_run(_state(decision="CLOSE_NO_ACTION"), db_path=db)
    rows = list_runs(case_id="CASE-X1", db_path=db)
    assert [r["decision"] for r in rows] == ["ESCALATE_L2", "CLOSE_NO_ACTION"]


def test_input_hash_stable_and_sensitive():
    a = {"x": 1, "y": [1, 2]}
    assert input_hash(a) == input_hash({"y": [1, 2], "x": 1})
    assert input_hash(a) != input_hash({"x": 2, "y": [1, 2]})
