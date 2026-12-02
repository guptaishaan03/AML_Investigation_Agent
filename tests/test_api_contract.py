"""FE<->BE contract tests: pin the exact response shapes the UI consumes.

The frontend (frontend/src/App.tsx) reads specific fields from /api/cases,
/api/run-stream's final payload (same shape as /api/run), and
/api/review-queue. If the backend renames or drops one, the UI breaks
silently — these tests make that a CI failure instead. They run the real
FastAPI app (TestClient); the graph runs for real, without LM Studio the
justification is honestly absent and the decision still returns.
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

pytest.importorskip("fastapi")
pytest.importorskip("langgraph")

from fastapi.testclient import TestClient  # noqa: E402

from api.main import app  # noqa: E402

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["policy_file_present"] is True


def test_cases_shape():
    r = client.get("/api/cases?limit=2")
    assert r.status_code == 200
    cases = r.json()["cases"]
    assert len(cases) >= 1
    case = cases[0]
    # Fields the UI sends back to /api/run and renders in the picker.
    for field in ("case_id", "customer_id", "alerts_in_case", "customer_snapshot"):
        assert field in case, f"case missing {field}"


def test_run_shape_matches_ui_consumption():
    case = client.get("/api/cases?limit=1").json()["cases"][0]
    r = client.post("/api/run", json={"enriched_case": case})
    assert r.status_code == 200
    body = r.json()
    for field in ("case_id", "validation_ok", "validation_errors", "policy_decision",
                  "llm_justification", "llm_justification_meta", "risk_signals", "behavior_signals"):
        assert field in body, f"run response missing {field}"
    assert "case_record" in body and body["case_record"]["flagged_count"] >= 0
    assert "flagged_total" in body["case_record"] and "groups" in body["case_record"]
    decision = body["policy_decision"]
    assert decision["decision"] in ("CLOSE_NO_ACTION", "L1_REVIEW", "ESCALATE_L2", "SAR_REVIEW_L2")
    assert "reasons" in decision or "policy_reasons" in decision or "debug_signals" in decision


def test_review_queue_shape():
    r = client.get("/api/review-queue")
    assert r.status_code == 200
    assert "pending" in r.json()


def test_first_enriched_case_file_is_valid_jsonl():
    path = ROOT / "Generate_Data" / "enriched_cases" / "enriched_cases.jsonl"
    first = json.loads(path.read_text().splitlines()[0])
    assert "case_id" in first and "alerts_in_case" in first


def test_scorecard_shape():
    r = client.get("/api/scorecard")
    assert r.status_code == 200
    body = r.json()
    for field in ("pipeline", "cases", "right_call_pct", "record_pass_pct",
                  "missed_escalations", "over_escalations", "specificity_pct", "note"):
        assert field in body, f"scorecard missing {field}"
