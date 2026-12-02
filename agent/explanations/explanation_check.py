"""Explanation layer (improvement fix #2): documented evidence in the decision path.

Scorecard v1/v2 diagnosis: every over-escalation was a case carrying a VERIFIED
document (business profile, executed contract, account linkage, sale contract,
remittance history) that the policy engine had no input for. This layer is the
input. It is deterministic and conservative by design:

  - Only verified document types count. An asserted explanation (customer note,
    "a friend online") is evidence of nothing and never downgrades anything.
  - It may downgrade L1_REVIEW / ESCALATE_L2 to CLOSE_NO_ACTION.
  - It may NEVER downgrade SAR_REVIEW_L2 — hard escalations go to a human
    (the L1->L2 review queue), documents or not.
  - Every application is recorded with its basis, so the audit log can show
    the raw engine decision and the layer's decision side by side.

Layer version: EXPL_V2 (versioned separately from the policy, per Chunk 6 —
doctrine and policy are layered, frozen, and independently versioned).
EXPL_V2 change: adds platform_payout_statement to the verified types (dataset
v2's marketplace cases carry documented platform payouts). Nothing else changed.
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

LAYER_VERSION = "EXPL_V2"

VERIFIED_TYPES = {
    "business_profile",    # licensed cash-intensive business, pattern documented
    "account_linkage",     # external accounts verified as the customer's own
    "sale_contract",       # executed contract on file (e.g. home sale, CTR filed)
    "contract",            # executed commercial contract on file
    "remittance_history",  # long-standing documented remittance pattern
    "platform_payout_statement",  # EXPL_V2: marketplace/platform seller statement on file
}
ASSERTED_TYPES = {"customer_note", "account_note"}  # never sufficient, by design

DOWNGRADABLE = {"L1_REVIEW", "ESCALATE_L2"}


def evaluate_explanation(documents: List[Dict[str, Any]]) -> Dict[str, Any]:
    types = [d.get("type") for d in documents or []]
    verified = [t for t in types if t in VERIFIED_TYPES]
    return {
        "layer_version": LAYER_VERSION,
        "verified": bool(verified),
        "verified_types": verified,
        "asserted_only": bool(types) and not verified,
        "document_types": types,
    }


def apply_explanation_layer(documents: List[Dict[str, Any]], engine_decision: str) -> Tuple[str, Dict[str, Any]]:
    """Returns (final_decision, record). The record always states the basis."""
    ev = evaluate_explanation(documents)
    record = {**ev, "engine_decision": engine_decision, "final_decision": engine_decision,
              "downgraded": False, "basis": "no verified explanation"}
    if not ev["verified"]:
        record["basis"] = "asserted explanation only — never sufficient" if ev["asserted_only"] else "no explanation documents"
        return engine_decision, record
    if engine_decision == "SAR_REVIEW_L2":
        record["basis"] = "verified explanation present but SAR-level decisions are never auto-downgraded — human review"
        return engine_decision, record
    if engine_decision in DOWNGRADABLE:
        record["final_decision"] = "CLOSE_NO_ACTION"
        record["downgraded"] = True
        record["basis"] = f"verified explanation on file: {', '.join(ev['verified_types'])}"
        return "CLOSE_NO_ACTION", record
    record["basis"] = "verified explanation present; engine already closed the case"
    return engine_decision, record
