"""Automated L2 reviewer: typology-evidence rules, scope discipline, and the
regression that matters - the generic-shape rules from the first draft
produced 18 false SAR upgrades on the bench and were removed. These tests
pin the measured behaviour."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.reviewer.auto_reviewer import review, run_auto_reviews  # noqa: E402


def _case(scenario, credits=(), debits=(), docs=(), occupation="Analyst"):
    ledger, alerts_txns = [], []
    for i, amt in enumerate(credits):
        ledger.append({"txn_id": f"C{i}", "date": "2026-10-05", "direction": "credit",
                       "amount": amt, "counterparty": "CASH DEPOSIT", "description": ""})
        alerts_txns.append(f"C{i}")
    for i, (amt, cp) in enumerate(debits):
        ledger.append({"txn_id": f"D{i}", "date": "2026-10-06", "direction": "debit",
                       "amount": amt, "counterparty": cp, "description": ""})
        alerts_txns.append(f"D{i}")
    return {"case_id": "T", "customer": {"occupation": occupation},
            "alerts": [{"scenario": scenario, "alerted_txn_ids": alerts_txns}],
            "ledger": ledger, "documents": [{"type": d} for d in docs]}


def _fig(case):
    ids = {t for a in case["alerts"] for t in a["alerted_txn_ids"]}
    tot = sum(t["amount"] for t in case["ledger"] if t["txn_id"] in ids)
    return {"alerted_total": tot, "period_credit_total": tot, "period_debit_total": 0}


def test_structuring_volume_upgrades_to_sar():
    case = _case("structuring", credits=[9800] * 9)
    v = review(case, "ESCALATE_L2", [], _fig(case))
    assert v["action"] == "UPGRADED_TO_SAR" and v["reason_code"] == "AUTO_SAR_STRUCTURING_VOLUME"


def test_structuring_below_volume_confirms():
    case = _case("structuring", credits=[9800] * 7)
    v = review(case, "ESCALATE_L2", [], _fig(case))
    assert v["action"] == "CONFIRMED"


def test_funnel_shape_does_not_upgrade_regression():
    # v1's generic funnel rule false-upgraded 13 bench cases. Funnel shape
    # alone is ESCALATE-tier in this policy universe.
    case = _case("funnel_account", credits=[3000] * 12)
    records = [{"canonical_name": f"cp{i}"} for i in range(12)]
    v = review(case, "ESCALATE_L2", records, _fig(case))
    assert v["action"] == "CONFIRMED"


def test_verified_document_blocks_upgrade():
    case = _case("structuring", credits=[9800] * 9, docs=("contract",))
    v = review(case, "ESCALATE_L2", [], _fig(case))
    assert v["action"] == "CONFIRMED"


def test_senior_exploitation_upgrades():
    case = _case("senior_exploitation", debits=[(7000, "QUICKCASH"), (7200, "QUICKCASH")],
                 occupation="Retired, age 81")
    v = review(case, "ESCALATE_L2", [], _fig(case))
    assert v["action"] == "UPGRADED_TO_SAR" and v["reason_code"] == "AUTO_SAR_SENIOR_EXPLOITATION"


def test_dismiss_side_is_out_of_scope():
    case = _case("structuring", credits=[9800] * 9)
    v = review(case, "CLOSE_NO_ACTION", [], _fig(case))
    assert v["action"] == "STILL_PENDING"


def test_run_auto_reviews_records_verdicts(tmp_path):
    from agent.review.review_queue import enqueue, list_pending

    db = tmp_path / "q.db"
    case = _case("structuring", credits=[9800] * 9)
    case["case_id"] = "CASE-T1"
    enqueue("CASE-T1", "ESCALATE_L2", {}, db_path=db)
    verdicts = run_auto_reviews({"CASE-T1": case},
                                {"CASE-T1": {"counterparties": [], "totals": _fig(case)}},
                                db_path=db)
    assert len(verdicts) == 1 and verdicts[0]["action"] == "UPGRADED_TO_SAR"
    assert list_pending(db_path=db) == []  # resolved items leave the pending list
    assert json.dumps(verdicts[0]["evidence"])  # evidence pack is serialisable
