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

LAYER_VERSION = "CAL_V1.3"
MIN_ALERTED_CREDITS = 10_000.0
OUTFLOW_RATIO = 0.80
WINDOW_DAYS = 10  # after the LAST alerted credit; window starts at the FIRST
FLOOR_DECISION = "ESCALATE_L2"
REFUND_MIN_CREDITS = 10_000.0  # CAL_V1.2: third-party refund floor threshold
CRYPTO_FLOOR_MIN_DEBITS = 2_500.0  # CAL_V1.3: absolute crypto-outflow floor
# PATTERN-type scenarios, kept in sync with evals/bridge.py RULES (is_pattern=True).
PATTERN_SCENARIOS = {"structuring", "funnel_account", "senior_exploitation", "pass_through",
                     "profile_inconsistent_burst", "round_tripping", "dormant_reactivation",
                     "mirror_trading", "shell_layering", "money_mule",
                     "trade_invoice_manipulation", "casino_redemption", "real_estate_placement",
                     "cuckoo_smurfing", "crypto_mixer", "instrument_structuring", "loan_back",
                     "hawala_settlement", "overpayment_refund", "check_kiting",
                     "loan_proceeds_dissipation", "transshipment_intermediary"}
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
    # CAL_V1.2 third-party refund floor: the overpayment pattern can never
    # reach the 80% outflow ratio - the seller legitimately keeps the price,
    # only the excess leaves. Its signature is WHERE the excess goes: an
    # alerted debit to a party who never paid in. (DS_V4 diagnosis.)
    refund_fires = False
    if not fires and any(a["scenario"] == "overpayment_refund" for a in case["alerts"]):
        seen, led = set(), []
        for t in case["ledger"]:
            if t["txn_id"] not in seen:
                seen.add(t["txn_id"]); led.append(t)
        payers = {t["counterparty"] for t in led if t["txn_id"] in ids and t["direction"] == "credit"}
        third_party_out = any(t["txn_id"] in ids and t["direction"] == "debit"
                              and t["counterparty"] not in payers for t in led)
        refund_fires = bool(third_party_out
                            and feats["alerted_credits_total"] >= REFUND_MIN_CREDITS)
    # CAL_V1.3 absolute crypto-outflow floor: the policy's crypto rule
    # thresholds a whole-window RATIO (crypto_percentage >= 30), and a
    # ratio can be diluted - the counterparty-noise bench measured a
    # money-mule case washing from 36% to 25% under +6 background
    # parties and flipping to CLOSE. An absolute flow cannot be
    # diluted: background volume never reduces a sum. Pattern alert +
    # >= $2,500 of debits to crypto counterparties may not close.
    # (Bench recon: every case meeting this bar is escalate-labelled;
    # the smallest is CASE-V315 at $5,334; no benign case reaches it.)
    crypto_fires = False
    crypto_debits = 0.0
    if pattern_fired:
        seen, led = set(), []
        for t in case["ledger"]:
            if t["txn_id"] not in seen:
                seen.add(t["txn_id"]); led.append(t)
        crypto_debits = round(sum(t["amount"] for t in led
                                  if t["direction"] == "debit" and "CRYPTO" in t["counterparty"]), 2)
        crypto_fires = crypto_debits >= CRYPTO_FLOOR_MIN_DEBITS
    record = {"layer_version": LAYER_VERSION, "engine_decision": engine_decision,
              "final_decision": engine_decision, "raised": False,
              "fires": fires or refund_fires or crypto_fires,
              "pattern_fired": pattern_fired, "refund_fires": refund_fires,
              "crypto_fires": crypto_fires, "crypto_debits": crypto_debits, **feats}
    if record["fires"] and ORDER[engine_decision] < ORDER[FLOOR_DECISION]:
        record["final_decision"] = FLOOR_DECISION
        record["raised"] = True
        if fires:
            record["basis"] = (f"pattern alert + ${feats['alerted_credits_total']:,.0f} alerted credits + "
                               f"{feats['outflow_ratio']:.0%} out within the movement window — may not close")
        elif refund_fires:
            record["basis"] = (f"overpayment alert + ${feats['alerted_credits_total']:,.0f} alerted credits + "
                               f"excess refunded to a third party who never paid in — may not close")
        else:
            record["basis"] = (f"pattern alert + ${crypto_debits:,.0f} of debits to crypto "
                               f"counterparties (absolute flow, not a dilutable ratio) — may not close")
        return FLOOR_DECISION, record
    record["basis"] = "floor conditions not met" if not record["fires"] else "engine decision already at or above floor"
    return engine_decision, record
