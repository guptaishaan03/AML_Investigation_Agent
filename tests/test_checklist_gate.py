"""Checklist gate: DONE / NA / visibly-FAILED, never silently skipped."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))

from agent.checklist.checklist_gate import run_checklist  # noqa: E402
from agent.findings.build_findings import build_counterparty_record, key_figures  # noqa: E402
from scorer import load_cases  # noqa: E402

CASE = next(c for c in load_cases(ROOT / "evals" / "cases") if c["case_id"] == "CASE-STR01")


def good_kwargs(case):
    alerted = {t for a in case["alerts"] for t in a["alerted_txn_ids"]}
    return dict(risk_signals={"x": 1}, behavior_signals={"y": 1}, decision="ESCALATE_L2",
                decision_reasons=["r1"], records=build_counterparty_record(case["ledger"], alerted),
                figures=key_figures(case["ledger"], alerted))


def test_complete_run_passes_with_visible_na():
    out = run_checklist(CASE, **good_kwargs(CASE))
    assert out["pass"] is True
    na = [i for i in out["items"] if i["status"] == "NA"]
    assert [i["item"] for i in na] == ["justification_checked"]  # visible, not skipped


def test_missing_findings_fails_visibly():
    kw = good_kwargs(CASE); kw["records"] = []
    out = run_checklist(CASE, **kw)
    assert out["pass"] is False and "findings_built" in out["failed"]


def test_tampered_figures_fail_reconciliation():
    kw = good_kwargs(CASE); kw["figures"] = dict(kw["figures"], period_credit_total=1.0)
    out = run_checklist(CASE, **kw)
    assert "totals_reconcile" in out["failed"]


def test_alert_referencing_missing_txn_fails():
    case = json.loads(json.dumps(CASE))
    case["alerts"][0]["alerted_txn_ids"] = ["NOPE-404"]
    out = run_checklist(case, **good_kwargs(case))
    assert "alerted_txns_accounted" in out["failed"]


def test_justification_present_is_done():
    kw = good_kwargs(CASE); kw["justification"] = {"case_summary": "s"}
    out = run_checklist(CASE, **kw)
    assert all(i["status"] != "NA" for i in out["items"]) and out["pass"] is True
