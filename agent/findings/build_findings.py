"""Findings substrate (improvement Chunk 4): the per-counterparty record.

Bretton's core lesson: a decision without a record is half a case. The policy
engine decides; this module builds the *record* the decision stands on —
deterministically, from the ledger, never from the LLM's narrative:

  for every counterparty in the (de-duplicated) ledger:
    full_count / full_total       — all activity in the review period
    alerted_count / alerted_total — the subset the alerts fired on

Findings are computed, not written: every number here can be re-derived from
the ledger, which is what lets the scorer's Gate reconcile them exactly.
"""
from __future__ import annotations

from typing import Any, Dict, List, Set


def dedup(ledger: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen, out = set(), []
    for t in ledger:
        if t["txn_id"] not in seen:
            seen.add(t["txn_id"])
            out.append(t)
    return out


def build_counterparty_record(ledger: List[Dict[str, Any]], alerted_txn_ids: Set[str]) -> List[Dict[str, Any]]:
    """One record per counterparty, sorted by alerted_total desc then name."""
    led = dedup(ledger)
    records: Dict[str, Dict[str, Any]] = {}
    for t in led:
        r = records.setdefault(t["counterparty"], {
            "canonical_name": t["counterparty"],
            "alerted_count": 0, "alerted_total": 0.0,
            "full_count": 0, "full_total": 0.0,
        })
        r["full_count"] += 1
        r["full_total"] += float(t["amount"])
        if t["txn_id"] in alerted_txn_ids:
            r["alerted_count"] += 1
            r["alerted_total"] += float(t["amount"])
    out = list(records.values())
    for r in out:
        r["alerted_total"] = round(r["alerted_total"], 2)
        r["full_total"] = round(r["full_total"], 2)
    out.sort(key=lambda r: (-r["alerted_total"], r["canonical_name"]))
    return out


def key_figures(ledger: List[Dict[str, Any]], alerted_txn_ids: Set[str]) -> Dict[str, float]:
    """The canonical numbers a narrative must bind to (computed, never narrated)."""
    led = dedup(ledger)
    return {
        "alerted_total": round(sum(t["amount"] for t in led if t["txn_id"] in alerted_txn_ids), 2),
        "period_credit_total": round(sum(t["amount"] for t in led if t["direction"] == "credit"), 2),
        "period_debit_total": round(sum(t["amount"] for t in led if t["direction"] == "debit"), 2),
        "largest_txn": max((t["amount"] for t in led), default=0.0),
    }
