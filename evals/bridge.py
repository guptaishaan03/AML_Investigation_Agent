"""Bridge: eval case (evals/cases/*.json) -> enriched case (policy engine input).

Faithful to the original generator's semantics (Generate_Data/generate_cases/
case_builder.py): aggregated_score = sum of alert base_scores; priority = high
if any high-severity or pattern alert, else medium if aggregated > 100, else low;
pattern_present = the fired rule is a PATTERN-type rule. Base scores use the
original data's observed values (medium 35-40, high 70-85).

Severity is a property of the RULE that fired, not of the label: the benign
cash-business case fires the same structuring rule at the same severity as the
malicious one. The bridge never reads `expected` — no label leakage.
"""
from __future__ import annotations

from typing import Any, Dict, List

# scenario -> (severity, base_score, is_pattern_rule)
RULES = {
    "structuring": ("high", 85, True),
    "funnel_account": ("high", 75, True),
    "senior_exploitation": ("high", 85, True),
    "high_risk_geography": ("high", 70, False),
    "pass_through": ("medium", 40, True),
    "profile_inconsistent_burst": ("medium", 40, True),
    "round_tripping": ("medium", 40, True),
    "dormant_reactivation": ("medium", 35, True),
    "large_wire": ("medium", 35, False),
    # DS_V3 typologies (famous-case derived, evals/generator_v3.py)
    "mirror_trading": ("high", 75, True),
    "shell_layering": ("high", 75, True),
    "money_mule": ("high", 75, True),
    "trade_invoice_manipulation": ("medium", 40, True),
    "casino_redemption": ("medium", 40, True),
    "real_estate_placement": ("medium", 40, True),
    # DS_V4 typologies (famous-case derived, evals/generator_v4.py)
    "cuckoo_smurfing": ("high", 80, True),
    "crypto_mixer": ("high", 80, True),
    "instrument_structuring": ("high", 85, True),
    "loan_back": ("medium", 40, True),
    "hawala_settlement": ("medium", 40, True),
    "overpayment_refund": ("medium", 40, True),
    "check_kiting": ("medium", 40, True),
    "loan_proceeds_dissipation": ("medium", 40, True),
    "transshipment_intermediary": ("medium", 40, True),
}
RISK_MAP = {"low": "Low", "medium": "Medium", "high": "High"}


def dedup(ledger: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen, out = set(), []
    for t in ledger:
        if t["txn_id"] not in seen:
            seen.add(t["txn_id"])
            out.append(t)
    return out


def to_enriched(case: Dict[str, Any]) -> Dict[str, Any]:
    led = dedup(case["ledger"])
    cust = case["customer"]
    alerts, flagged = [], []
    by_id = {t["txn_id"]: t for t in led}
    pattern_present = False
    agg = 0
    for i, a in enumerate(case["alerts"]):
        sev, base, is_pat = RULES.get(a["scenario"], ("medium", 40, False))
        pattern_present = pattern_present or is_pat
        agg += base
        aid = f"{case['case_id']}-A{i + 1}"
        alerts.append({"alert_id": aid, "rule_id": ("PATTERN_" if is_pat else "TXN_") + a["scenario"].upper(),
                       "rule_name": a["rule_text"], "severity": sev, "base_score": base,
                       "triggered_transaction_ids": list(a["alerted_txn_ids"])})
        for tid in a["alerted_txn_ids"]:
            t = by_id[tid]
            flagged.append({"transaction_id": tid, "linked_alert_ids": [aid],
                            "timestamp": t["date"] + "T09:00:00", "amount": t["amount"], "currency": "USD",
                            "counterparty_country": "US",
                            "is_crypto": "CRYPTO" in t["counterparty"],
                            "rule_trigger_reason": {
                                "threshold_exceeded": t["amount"] >= 9000,
                                "velocity_violation": False,
                                "pattern_detected": is_pat}})
    volume = round(sum(t["amount"] for t in led), 2)
    crypto_vol = sum(t["amount"] for t in led if "CRYPTO" in t["counterparty"])
    has_high = any(a["severity"] == "high" for a in alerts)
    priority = "high" if (has_high or pattern_present) else ("medium" if agg > 100 else "low")
    return {
        "case_id": case["case_id"],
        "customer_id": "CUST-" + case["case_id"],
        "customer_snapshot": {
            "risk_rating": RISK_MAP[cust["risk_rating"]],
            "customer_type": "business" if cust["type"] == "business" else "individual",
            "account_status": "active",
            "onboarding_date": cust["account_opened"],
            "historical_alert_count": case["history"]["prior_alerts"],
        },
        "case_metadata": {
            "priority": priority,
            "aggregated_score": agg,
            "total_alerts": len(alerts),
            "rule_types_triggered": [a["rule_id"] for a in alerts],
            "pattern_present": pattern_present,
            "time_window": {"start": case["review_period"]["start"] + "T00:00:00",
                            "end": case["review_period"]["end"] + "T23:59:59"},
        },
        "alerts_in_case": alerts,
        "flagged_transactions": flagged,
        # Explanation-layer inputs (fix #2): evidence the original format dropped.
        "documents": case.get("documents", []),
        "history": case.get("history", {}),
        "behavior_snapshot": {
            "total_tx_in_window": len(led),
            "total_volume_in_window": volume,
            "avg_tx_amount": round(volume / len(led), 2) if led else 0.0,
            "max_tx_amount": max(t["amount"] for t in led) if led else 0.0,
            "crypto_percentage": round(100.0 * crypto_vol / volume, 2) if volume else 0.0,
        },
    }


def system_totals(case: Dict[str, Any]) -> Dict[str, float]:
    """Totals as the system computes them from the ledger (used as the scorer submission)."""
    led = dedup(case["ledger"])
    ids = {t for a in case["alerts"] for t in a["alerted_txn_ids"]}
    return {
        "alerted_total": round(sum(t["amount"] for t in led if t["txn_id"] in ids), 2),
        "period_credit_total": round(sum(t["amount"] for t in led if t["direction"] == "credit"), 2),
        "period_debit_total": round(sum(t["amount"] for t in led if t["direction"] == "debit"), 2),
    }
