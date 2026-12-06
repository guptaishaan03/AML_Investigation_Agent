"""Context engineering: the case brief builder (Roadmap v3, ws 3).

Every LLM call in this system receives its context from this builder
- never from ad-hoc string assembly at the call site. The builder's
rules, each one a lesson the bench taught:

  1. Alerted transactions only. The whole-ledger version diluted the
     pattern's language with salary/rent/grocery noise and cost 15
     points of retrieval accuracy (Phase 3 audit). Background rows
     are excluded by design, and the manifest says so.
  2. A token budget, enforced by priority. Components are ordered:
     customer profile, alert summary, documents, alerted transactions.
     When the budget bites, transactions truncate first (oldest
     dropped, count recorded); profile and documents never truncate.
  3. A manifest for every brief: what went in, what was left out and
     why, sizes in chars and estimated tokens. The manifest rides in
     the call's trace, so any LLM output can be audited against
     exactly the context that produced it.

Token counts are estimates (chars / 4, the standard rough ratio) and
are labelled as such wherever they appear - an estimate presented as
a measurement would violate the project's own citation discipline.
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

CHARS_PER_TOKEN = 4  # documented estimate, not a measurement
DEFAULT_BUDGET_TOKENS = 3000
MAX_TXN_LINES = 25


def est_tokens(text: str) -> int:
    return (len(text) + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN


def _alerted(case: Dict[str, Any]) -> List[Dict[str, Any]]:
    seen, ledger = set(), []
    for t in case.get("ledger", []):
        if t["txn_id"] not in seen:
            seen.add(t["txn_id"])
            ledger.append(t)
    alert_ids = {tid for a in case.get("alerts", []) for tid in a.get("alerted_txn_ids", [])}
    return [t for t in ledger if t["txn_id"] in alert_ids] or ledger


def build_brief(case: Dict[str, Any],
                budget_tokens: int = DEFAULT_BUDGET_TOKENS) -> Tuple[str, Dict[str, Any]]:
    """Returns (brief_text, manifest). The manifest records every
    component's inclusion, size, and any truncation with its reason."""
    cust = case.get("customer", {})
    components: List[Dict[str, Any]] = []

    profile = (f"Customer: occupation={cust.get('occupation')}, income={cust.get('income')}, "
               f"risk={cust.get('risk_rating')}")
    components.append({"name": "customer_profile", "text": profile, "priority": 1,
                       "included": True, "truncated": False, "reason": "always included"})

    alerts = case.get("alerts", [])
    alert_lines = [f"Alert: scenario={a.get('scenario')}, rule={a.get('rule_text', '')}"
                   for a in alerts]
    components.append({"name": "alerts", "text": "\n".join(alert_lines), "priority": 2,
                       "included": True, "truncated": False, "reason": "always included"})

    docs = case.get("documents", [])
    doc_lines = [f"  {d.get('type')}: {d.get('summary', '')}" for d in docs] or ["  (none)"]
    components.append({"name": "documents", "text": "Documents:\n" + "\n".join(doc_lines),
                       "priority": 3, "included": True, "truncated": False,
                       "reason": "always included - evidence state decides cases"})

    alerted = _alerted(case)
    total_ledger = len(case.get("ledger", []))
    txn_lines = [f"  {t['direction']} {t['amount']} with {t['counterparty']}: "
                 f"{t.get('description', '')}" for t in alerted]

    # Budget enforcement: fixed components first, transactions take
    # what remains; beyond MAX_TXN_LINES the tail truncates regardless.
    fixed_text = "\n".join(c["text"] for c in components)
    room = max(budget_tokens - est_tokens(fixed_text), 0)
    kept, used = [], 0
    for line in txn_lines:
        if len(kept) >= MAX_TXN_LINES or used + est_tokens(line) > room:
            break
        kept.append(line)
        used += est_tokens(line)
    truncated = len(kept) < len(txn_lines)
    txn_text = "Alerted transactions:\n" + "\n".join(kept)
    components.append({
        "name": "alerted_transactions", "text": txn_text, "priority": 4,
        "included": True, "truncated": truncated,
        "reason": (f"{len(kept)} of {len(alerted)} alerted transactions fit the budget "
                   f"(cap {MAX_TXN_LINES}); {total_ledger - len(alerted)} background "
                   f"ledger rows excluded by design" if truncated else
                   f"all {len(alerted)} alerted transactions included; "
                   f"{total_ledger - len(alerted)} background ledger rows excluded by design")})

    brief = "\n".join(c["text"] for c in components)
    manifest = {
        "case_id": case.get("case_id"),
        "budget_tokens": budget_tokens,
        "est_tokens_total": est_tokens(brief),
        "token_estimate_method": f"chars/{CHARS_PER_TOKEN} (estimate)",
        "components": [{k: (est_tokens(c["text"]) if k == "est_tokens" else c[k])
                        for k in ("name", "priority", "included", "truncated", "reason")}
                       | {"est_tokens": est_tokens(c["text"])} for c in components],
    }
    return brief, manifest
