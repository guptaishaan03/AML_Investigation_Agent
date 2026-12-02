"""The standard database error classes, detected: duplicates, conflicting
ids, name variants, dangling references - and a clean case stays clean."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.data_quality import flag_codes, scan_case  # noqa: E402


def _txn(tid, amount=100.0, direction="credit", cp="ACME", date="2026-10-05"):
    return {"txn_id": tid, "amount": amount, "direction": direction,
            "counterparty": cp, "date": date, "description": "x"}


def _case(ledger, alerts=None):
    return {"case_id": "CASE-T", "ledger": ledger,
            "alerts": alerts if alerts is not None else [{"scenario": "s", "alerted_txn_ids": [t["txn_id"] for t in ledger]}]}


def test_clean_case_has_no_flags():
    assert scan_case(_case([_txn("T1"), _txn("T2", direction="debit")])) == []


def test_conflicting_id_is_worse_than_duplicate():
    dup = _case([_txn("T1"), _txn("T1")])
    assert flag_codes(dup) == ["DUPLICATE_TXN_ID"]
    conflict = _case([_txn("T1", amount=100.0), _txn("T1", amount=250.0)])
    assert flag_codes(conflict) == ["CONFLICTING_TXN_ID"]


def test_name_variant_and_dangling_reference():
    case = _case([_txn("T1", cp="M Chen"), _txn("T2", cp="M. Chen")],
                 alerts=[{"scenario": "s", "alerted_txn_ids": ["T1", "T9"]}])
    codes = flag_codes(case)
    assert "COUNTERPARTY_NAME_VARIANT" in codes
    assert "DANGLING_ALERT_REFERENCE" in codes


def test_field_and_value_errors():
    case = _case([_txn("T1", amount=-5), _txn("T2", amount=10.005, direction="sideways", date="10/05/2026")])
    codes = flag_codes(case)
    assert "NONPOSITIVE_AMOUNT" in codes and "AMOUNT_PRECISION" in codes
    assert "INVALID_DIRECTION" in codes and "BAD_DATE" in codes
