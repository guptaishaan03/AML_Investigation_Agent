"""Movement floor (calibration layer CAL_V1): some shapes may not close.

Scorecard v3 diagnosis: all 8 missed escalations were funnel / pass-through
cases the engine closed outright — a pattern alert fired, third-party money
arrived, and >=80% of it left within days, yet the aggregated alert score (40)
sat under every escalation threshold while a close rule fired. GT_V1's
thresholds were calibrated on multi-alert clusters; a single-alert case with
this movement signature should never depend on them.

The floor is a raise-only, deterministic layer between the engine and the
explanation layer. It fires only when ALL hold:
  1. a PATTERN-type alert fired on the case,
  2. alerted credits total >= $10,000,
  3. debits within the movement window >= 80% of alerted credits, where the
     window runs from the first alerted credit to 10 days after the last one
     (the consolidation-and-out / pass-through signature — money may leave
     per-credit or in one consolidated wire, so the window spans the whole
     arrival period, not just the last credit),
and then sets a minimum decision of ESCALATE_L2. It never lowers a decision,
never touches SAR_REVIEW_L2, and a verified explanation (next layer) may still
close the case — documented evidence outranks the floor.

Features are computed from the ledger, never from the label.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Set, Tuple

LAYER_VERSION = "CAL_V1.1"
MIN_ALERTED_CREDITS = 10_000.0
OUTFLOW_RATIO = 0.80
WINDOW_DAYS = 10  # after the LAST alerted credit; window starts at the FIRST
FLOOR_DECISION = "ESCALATE_L2"
# PATTERN-type scenarios, kept in sync with evals/bridge.py RULES (is_pattern=True).
PATTERN_SCENARIOS = {"structuring", "funnel_account", "senior_exploitation", "pass_through",
                     "profile_inconsistent_burst", "round_tripping", "dormant_reactivation",
                     "mirror_trading", "shell_layering", "money_mule",
                     "trade_invoice_manipulation", "casino_redemption", "real_estate_placement"}
ORDER = {"CLOSE_NO_ACTION": 0, "L1_REVIEW": 1, "ESCALATE_L2": 2, "SAR_REVIEW_L2": 3}


def _d(s: str) -> date:
    return date.fromisoformat(s)


def movement_features(ledger: List[Dict[str, Any]], alerted_txn_ids: Set[str]) -> Dict[str, Any]:
    seen, led = set(), []
    for t in ledger:
        if t["txn_id"] not in seen:
            seen.add(t["txn_id"])
            led.append(t)
    alerted_credits = [t for t in led if t["txn_id"] in alerted_txn_ids and t["direction"] == "credit"]
    total_in = round(sum(t["amount"] for t in alerted_credits), 2)
    if not alerted_credits or total_in == 0:
        return {"alerted_credits_total": 0.0, "outflow_within_window": 0.0, "outflow_ratio": 0.0}
    first_credit = min(_d(t["date"]) for t in alerted_credits)
    last_credit = max(_d(t["date"]) for t in alerted_credits)
    out = sum(t["amount"] for t in led
              if t["direction"] == "debit" and first_credit <= _d(t["date"])
              and (_d(t["date"]) - last_credit).days <= WINDOW_DAYS)
    return {"alerted_credits_total": total_in,
            "outflow_within_window": round(out, 2),
            "outflow_ratio": round(out / total_in, 4)}


def apply_movement_floor(case: Dict[str, Any], engine_decision: str) -> Tuple[str, Dict[str, Any]]:
    """case is an eval case (ledger + alerts + expected is NEVER read here)."""
    ids = {t for a in case["alerts"] for t in a["alerted_txn_ids"]}
    feats = movement_features(case["ledger"], ids)
    pattern_fired = any(a["scenario"] in PATTERN_SCENARIOS for a in case["alerts"])
    fires = bool(pattern_fired
                 and feats["alerted_credits_total"] >= MIN_ALERTED_CREDITS
                 and feats["outflow_ratio"] >= OUTFLOW_RATIO)
    record = {"layer_version": LAYER_VERSION, "engine_decision": engine_decision,
              "final_decision": engine_decision, "raised": False, "fires": fires,
              "pattern_fired": pattern_fired, **feats}
    if fires and ORDER[engine_decision] < ORDER[FLOOR_DECISION]:
        record["final_decision"] = FLOOR_DECISION
        record["raised"] = True
        record["basis"] = (f"pattern alert + ${feats['alerted_credits_total']:,.0f} alerted credits + "
                           f"{feats['outflow_ratio']:.0%} out within the movement window — may not close")
        return FLOOR_DECISION, record
    record["basis"] = "floor conditions not met" if not fires else "engine decision already at or above floor"
    return engine_decision, record
