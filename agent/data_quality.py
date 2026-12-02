"""Data-quality scanner: the standard database error classes, as code.

Born from a real find: 24 of 91 bench cases carry duplicated transaction
rows (planted feed mess). The findings substrate de-duplicates by txn_id;
the automated reviewer originally did not, so two layers derived
different totals from the same case. The lesson generalises - these
error classes are standard in real databases and ledgers, so they are a
checklist, run per case here and across the whole bench in
evals/run_data_quality.py:

  DUPLICATE_TXN_ID          same txn_id repeated with identical values
  CONFLICTING_TXN_ID        same txn_id, different amount/direction/party
                            (worse than a duplicate: the id cannot be
                            trusted to name one transaction)
  MISSING_FIELD             amount, counterparty, or date absent/empty
  NONPOSITIVE_AMOUNT        amount <= 0 in a money ledger
  AMOUNT_PRECISION          more than 2 decimal places (rounding drift)
  INVALID_DIRECTION         direction outside {credit, debit}
  BAD_DATE                  date not ISO YYYY-MM-DD
  COUNTERPARTY_NAME_VARIANT one party under near-identical names
                            ("M Chen" vs "M. Chen") - splits per-party
                            totals; flagged, never auto-merged
  DANGLING_ALERT_REFERENCE  an alert cites a txn_id the ledger lacks
  EMPTY_ALERT               an alert that cites no transactions

A flag is a fact about the record, not a verdict: callers decide what a
flag means for their decision (the reviewer reports them in its evidence
pack; only a figures mismatch blocks its verdict).
"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Dict, List

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DIRECTIONS = {"credit", "debit"}


def _norm_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def scan_case(case: Dict[str, Any]) -> List[Dict[str, str]]:
    """All data-quality flags for one bench-shape case."""
    flags: List[Dict[str, str]] = []
    ledger = case.get("ledger", [])

    by_id: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for t in ledger:
        by_id[t.get("txn_id")].append(t)
    for tid, rows in by_id.items():
        if len(rows) > 1:
            sigs = {(r.get("direction"), r.get("amount"), r.get("counterparty")) for r in rows}
            code = "CONFLICTING_TXN_ID" if len(sigs) > 1 else "DUPLICATE_TXN_ID"
            flags.append({"code": code, "detail": f"{tid} x{len(rows)}"})

    for t in ledger:
        tid = str(t.get("txn_id"))
        amt = t.get("amount")
        if amt is None or amt == "" or not t.get("counterparty") or not t.get("date"):
            flags.append({"code": "MISSING_FIELD", "detail": tid})
        elif isinstance(amt, (int, float)):
            if amt <= 0:
                flags.append({"code": "NONPOSITIVE_AMOUNT", "detail": f"{tid} {amt}"})
            if round(float(amt), 2) != float(amt):
                flags.append({"code": "AMOUNT_PRECISION", "detail": f"{tid} {amt}"})
        if t.get("direction") not in _DIRECTIONS:
            flags.append({"code": "INVALID_DIRECTION", "detail": f"{tid} {t.get('direction')}"})
        if t.get("date") and not _DATE.match(str(t["date"])):
            flags.append({"code": "BAD_DATE", "detail": f"{tid} {t.get('date')}"})

    norm: Dict[str, set] = defaultdict(set)
    for t in ledger:
        if t.get("counterparty"):
            norm[_norm_name(t["counterparty"])].add(t["counterparty"])
    for variants in norm.values():
        if len(variants) > 1:
            flags.append({"code": "COUNTERPARTY_NAME_VARIANT",
                          "detail": " vs ".join(sorted(variants))})

    ledger_ids = set(by_id)
    for a in case.get("alerts", []):
        ids = a.get("alerted_txn_ids", [])
        if not ids:
            flags.append({"code": "EMPTY_ALERT", "detail": str(a.get("scenario"))})
        for tid in ids:
            if tid not in ledger_ids:
                flags.append({"code": "DANGLING_ALERT_REFERENCE", "detail": str(tid)})
    return flags


def flag_codes(case: Dict[str, Any]) -> List[str]:
    return sorted({f["code"] for f in scan_case(case)})
