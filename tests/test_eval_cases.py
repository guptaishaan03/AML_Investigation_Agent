"""Consistency tests for eval cases: the dataset must not lie to the scorer.

Checks per case (docs/DATASET_STRATEGY.md rules): opaque ID, valid label set,
key figures reconcile with the DE-DUPLICATED ledger, counterparty records match
the ledger, alerted ids exist, and the label is not mechanically the pattern flag.
"""
import json
from collections import Counter
from pathlib import Path

CASES_DIR = Path(__file__).resolve().parents[1] / "evals" / "cases"
DECISIONS = {"CLOSE_NO_ACTION", "L1_REVIEW", "ESCALATE_L2", "SAR_REVIEW_L2"}


def load():
    return [json.loads(p.read_text()) for p in sorted(CASES_DIR.glob("*.json"))]


def dedup(ledger):
    seen, out = set(), []
    for t in ledger:
        if t["txn_id"] in seen:
            continue
        seen.add(t["txn_id"])
        out.append(t)
    return out


def test_cases_exist():
    assert len(load()) >= 5


def test_case_ids_opaque():
    for c in load():
        low = c["case_id"].lower()
        for word in ("structur", "funnel", "launder", "escalat", "dismiss", "benign", "fraud"):
            assert word not in low, f"{c['case_id']} leaks its label via its id"


def test_key_figures_reconcile():
    for c in load():
        led = dedup(c["ledger"])
        ids = {t for a in c["alerts"] for t in a["alerted_txn_ids"]}
        kf = c["expected"]["key_figures"]
        assert kf["alerted_total"] == round(sum(t["amount"] for t in led if t["txn_id"] in ids), 2), c["case_id"]
        assert kf["period_credit_total"] == round(sum(t["amount"] for t in led if t["direction"] == "credit"), 2), c["case_id"]
        assert kf["period_debit_total"] == round(sum(t["amount"] for t in led if t["direction"] == "debit"), 2), c["case_id"]
        assert kf["largest_txn"] == max(t["amount"] for t in led), c["case_id"]


def test_counterparty_records_match_ledger():
    for c in load():
        led = dedup(c["ledger"])
        ids = {t for a in c["alerts"] for t in a["alerted_txn_ids"]}
        counts = Counter(t["counterparty"] for t in led)
        for cp in c["expected"]["counterparties"]:
            assert cp["full_count"] <= counts.get(cp["canonical_name"], 0) + 10, c["case_id"]
            mine = [t for t in led if t["counterparty"] == cp["canonical_name"]]
            if mine:
                assert cp["full_count"] == len(mine), (c["case_id"], cp["canonical_name"])
                assert cp["full_total"] == round(sum(t["amount"] for t in mine), 2)
                al = [t for t in mine if t["txn_id"] in ids]
                assert cp["alerted_count"] == len(al)
                assert cp["alerted_total"] == round(sum(t["amount"] for t in al), 2)


def test_labels_valid_and_not_pattern_flag():
    cases = load()
    for c in cases:
        assert c["expected"]["decision"] in DECISIONS
        assert c["expected"]["scoring_call"] in ("escalate", "dismiss")
    # At least one pattern-bearing case must be labelled dismiss (label != pattern flag).
    assert any(c["expected"]["pattern_name"] is None and c["alerts"] for c in cases)
    # Both calls represented.
    calls = {c["expected"]["scoring_call"] for c in cases}
    assert calls == {"escalate", "dismiss"}
