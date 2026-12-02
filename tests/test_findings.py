"""Findings substrate: records are computed from the ledger, duplicates never double-counted."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))

from agent.findings.build_findings import build_counterparty_record, key_figures  # noqa: E402
from scorer import load_cases  # noqa: E402


def test_findings_match_expected_on_all_cases():
    """On every eval case, the substrate must reproduce the expected record for
    every expected counterparty (this is what makes Record scoreable)."""
    for case in load_cases(ROOT / "evals" / "cases"):
        ids = {t for a in case["alerts"] for t in a["alerted_txn_ids"]}
        recs = {r["canonical_name"]: r for r in build_counterparty_record(case["ledger"], ids)}
        for exp in case["expected"]["counterparties"]:
            got = recs.get(exp["canonical_name"])
            assert got is not None, (case["case_id"], exp["canonical_name"])
            assert got["alerted_count"] == exp["alerted_count"], (case["case_id"], exp["canonical_name"])
            assert got["alerted_total"] == exp["alerted_total"], (case["case_id"], exp["canonical_name"])
            assert got["full_count"] == exp["full_count"], (case["case_id"], exp["canonical_name"])
            assert got["full_total"] == exp["full_total"], (case["case_id"], exp["canonical_name"])


def test_key_figures_match_expected():
    for case in load_cases(ROOT / "evals" / "cases"):
        ids = {t for a in case["alerts"] for t in a["alerted_txn_ids"]}
        kf = key_figures(case["ledger"], ids)
        exp = case["expected"]["key_figures"]
        for k in ("alerted_total", "period_credit_total", "period_debit_total", "largest_txn"):
            assert kf[k] == exp[k], (case["case_id"], k)


def test_duplicate_rows_never_double_counted():
    led = [{"txn_id": "T1", "date": "2026-10-01", "direction": "debit", "amount": 100.0, "counterparty": "X"},
           {"txn_id": "T1", "date": "2026-10-01", "direction": "debit", "amount": 100.0, "counterparty": "X"}]
    recs = build_counterparty_record(led, {"T1"})
    assert recs[0]["full_count"] == 1 and recs[0]["full_total"] == 100.0
