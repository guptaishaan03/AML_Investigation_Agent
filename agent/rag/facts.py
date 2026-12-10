"""Structured-fact matching for precedents.

Why this exists (bake-off rounds 1-5, docs/EMBEDDER_BAKEOFF.md): the
bench's benign cases are designed lookalikes of the malicious ones -
same typology, same shape, opposite label. They differ in a few exact
facts: a verified document exists, the refund went back to the payer,
the credits sat in the $9-10k band. Every text-similarity method
tried (hashing, SBERT, BGE, two cross-encoder judges, wider and
diverse pools) plateaued at 83-91% precedent agreement because prose
cannot separate the twins. Ranking precedents by distance over the
structured facts below - computed from each case's own alerted,
de-duplicated ledger, the same facts the reviewer uses - measured
95.4% alone and 96.7% fused with the text rank (round 5). Facts are
evidence for the record, like everything in this layer: never an
input to the policy decision or the reviewer's rules.
"""
from __future__ import annotations

import math
from datetime import date
from typing import Any, Dict, List, Optional

from ..reviewer.auto_reviewer import VERIFIED_DOC_TYPES

SCENARIO_PENALTY = 2.0  # in z-score units, added in quadrature


def case_facts(case: Dict[str, Any]) -> List[float]:
    """The 16-fact fingerprint of a case's alerted behaviour."""
    seen, ledger = set(), []
    for t in case.get("ledger", []):
        if t["txn_id"] not in seen:
            seen.add(t["txn_id"])
            ledger.append(t)
    alert_ids = {tid for a in case.get("alerts", []) for tid in a.get("alerted_txn_ids", [])}
    alerted = [t for t in ledger if t["txn_id"] in alert_ids] or ledger
    credits = [t for t in alerted if t["direction"] == "credit"]
    debits = [t for t in alerted if t["direction"] == "debit"]
    tc = sum(t["amount"] for t in credits)
    td = sum(t["amount"] for t in debits)
    payers = {t["counterparty"] for t in ledger if t["direction"] == "credit"}
    debit_parties = {t["counterparty"] for t in debits}
    cp_all = {t["counterparty"] for t in alerted}
    docs = case.get("documents", [])
    dates = sorted(t["date"] for t in alerted if t.get("date"))
    span = 0
    if len(dates) > 1:
        try:
            span = (date.fromisoformat(dates[-1]) - date.fromisoformat(dates[0])).days
        except ValueError:
            span = 0
    return [
        float(len(credits)),
        float(len(debits)),
        math.log1p(tc),
        math.log1p(td),
        td / (tc + 1.0),
        float(sum(1 for t in credits if 9000 <= t["amount"] < 10000)),
        float(sum(1 for t in credits if 3000 <= t["amount"] < 10000)),
        math.log1p(max((t["amount"] for t in alerted), default=0.0)),
        float(len(cp_all)),
        sum(1 for t in credits if "CASH" in t["counterparty"].upper()) / max(len(credits), 1),
        1.0 if any(d.get("type") in VERIFIED_DOC_TYPES for d in docs) else 0.0,
        float(sum(1 for d in docs if d.get("type") in VERIFIED_DOC_TYPES)),
        1.0 if any(d.get("type") == "customer_note" for d in docs) else 0.0,
        1.0 if any(t["counterparty"] not in payers for t in debits) else 0.0,
        1.0 if cp_all & debit_parties & payers and (cp_all & debit_parties) else 0.0,
        float(span),
    ]


def primary_scenario(case: Dict[str, Any]) -> str:
    alerts = case.get("alerts", [])
    return alerts[0].get("scenario", "") if alerts else ""


class FactRanker:
    """Ranks stored precedents by z-scored fact distance to a query case."""

    def __init__(self, entries: List[Dict[str, Any]]):
        """entries: [{doc_id, facts, scenario}] for every stored precedent."""
        self.entries = [e for e in entries if e.get("facts")]
        dims = len(self.entries[0]["facts"]) if self.entries else 0
        self.means: List[float] = []
        self.stds: List[float] = []
        for i in range(dims):
            vals = [e["facts"][i] for e in self.entries]
            mean = sum(vals) / len(vals)
            var = sum((v - mean) ** 2 for v in vals) / len(vals)
            self.means.append(mean)
            self.stds.append(math.sqrt(var) or 1.0)

    def __bool__(self) -> bool:
        return bool(self.entries)

    def rank(self, query_facts: List[float], query_scenario: str,
             exclude_doc_id: Optional[str] = None) -> List[str]:
        def dist(e: Dict[str, Any]) -> float:
            d = sum(((query_facts[i] - e["facts"][i]) / self.stds[i]) ** 2
                    for i in range(len(query_facts)))
            if e.get("scenario") != query_scenario:
                d += SCENARIO_PENALTY ** 2
            return math.sqrt(d)
        ranked = sorted((e for e in self.entries if e["doc_id"] != exclude_doc_id),
                        key=dist)
        return [e["doc_id"] for e in ranked]
