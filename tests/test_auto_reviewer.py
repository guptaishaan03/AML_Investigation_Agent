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


def _raw_case(ledger, alerts, docs=None):
    return {"case_id": "CASE-T", "customer": {"type": "personal", "occupation": "Clerk"},
            "alerts": alerts, "ledger": ledger, "documents": docs or [],
            "expected": {"decision": "ESCALATE_L2"}}


def test_cross_check_catches_corrupted_pipeline_figures():
    # The four-eyes check: pipeline claims $10,000 alerted; the ledger
    # itself only supports $9,500. No verdict on contested numbers.
    ledger = [{"txn_id": "T1", "date": "2026-10-05", "direction": "credit",
               "amount": 9500, "counterparty": "CASH DEPOSIT", "description": "Cash deposit"}]
    case = _raw_case(ledger, [{"scenario": "structuring", "alerted_txn_ids": ["T1"]}])
    v = review(case, "ESCALATE_L2", [], {"alerted_total": 10000.0})
    assert v["action"] == "STILL_PENDING"
    assert v["reason_code"] == "AUTO_EVIDENCE_MISMATCH"
    assert v["evidence"]["cross_check"] == "mismatch"
    ok = review(case, "ESCALATE_L2", [], {"alerted_total": 9500.0})
    assert ok["evidence"]["cross_check"] == "passed"
    assert ok["action"] != "STILL_PENDING"


def test_duplicated_txn_ids_are_deduped_and_flagged():
    # A duplicated ledger row (planted feed mess) must count once - the
    # substrate's semantics - and be named in the evidence pack.
    row = {"txn_id": "T1", "date": "2026-10-05", "direction": "credit",
           "amount": 9500, "counterparty": "CASH DEPOSIT", "description": "Cash deposit"}
    case = _raw_case([row, dict(row)], [{"scenario": "structuring", "alerted_txn_ids": ["T1"]}])
    v = review(case, "ESCALATE_L2", [], {"alerted_total": 9500.0})
    assert v["evidence"]["in_band_credits"] == 1
    assert v["evidence"]["recomputed_total"] == 9500.0
    assert v["evidence"]["duplicate_txn_ids"] == ["T1"]
    assert v["evidence"]["cross_check"] == "passed"


def test_circular_flow_evidence_is_computed():
    ledger = [
        {"txn_id": "T1", "date": "2026-10-05", "direction": "credit", "amount": 20000,
         "counterparty": "LOOP LLC", "description": "Incoming"},
        {"txn_id": "T2", "date": "2026-10-07", "direction": "debit", "amount": 19000,
         "counterparty": "LOOP LLC", "description": "Outgoing"},
    ]
    case = _raw_case(ledger, [{"scenario": "round_tripping", "alerted_txn_ids": ["T1", "T2"]}])
    v = review(case, "ESCALATE_L2", [], {"alerted_total": 39000.0})
    assert v["evidence"]["circular_counterparties"] == ["LOOP LLC"]
    assert v["evidence"]["loop_volume"] == 19000.0
