"""Case generator v1 (docs/DATASET_STRATEGY.md steps 2-5).

Generates enriched investigation cases into evals/cases/ with CASE-GEN ids.
Deterministic (seeded). Every case's expected figures and counterparty records
are computed from its own de-duplicated ledger — the generator cannot disagree
with the scorer's Gate. Labels are policy decisions on the whole case.

Mix: 7 suspicious planters x ~5 = 35 escalate; 5 benign planters x ~5-6 = 27 dismiss.
Run:  python evals/generator.py
"""
from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any, Dict, List, Tuple

OUT = Path(__file__).resolve().parent / "cases"
rng = random.Random(20261201)
TIERS = ["obvious", "moderate", "ambiguous"]


def T(tid, date, direction, amount, cp, desc=""):
    return {"txn_id": tid, "date": date, "direction": direction,
            "amount": round(float(amount), 2), "counterparty": cp, "description": desc}


def dedup(ledger):
    seen, out = set(), []
    for t in ledger:
        if t["txn_id"] not in seen:
            seen.add(t["txn_id"])
            out.append(t)
    return out


def finalize(case: Dict[str, Any]) -> Dict[str, Any]:
    led = dedup(case["ledger"])
    ids = {t for a in case["alerts"] for t in a["alerted_txn_ids"]}
    exp = case["expected"]
    exp["key_figures"] = {
        "alerted_total": round(sum(t["amount"] for t in led if t["txn_id"] in ids), 2),
        "period_credit_total": round(sum(t["amount"] for t in led if t["direction"] == "credit"), 2),
        "period_debit_total": round(sum(t["amount"] for t in led if t["direction"] == "debit"), 2),
        "largest_txn": max(t["amount"] for t in led),
    }
    for cp in exp["counterparties"]:
        mine = [t for t in led if t["counterparty"] == cp["canonical_name"]]
        al = [t for t in mine if t["txn_id"] in ids]
        cp["full_count"], cp["full_total"] = len(mine), round(sum(t["amount"] for t in mine), 2)
        cp["alerted_count"], cp["alerted_total"] = len(al), round(sum(t["amount"] for t in al), 2)
    return case


def filler(ledger, n, salary=0):
    base = [("RENT PAYMENT", "debit", 1450), ("GROCERY STORE #44", "debit", 132),
            ("ELECTRIC UTILITY", "debit", 96), ("CARD PAYMENT", "debit", 240),
            ("COFFEE SHOP", "debit", 18), ("TRANSIT AUTHORITY", "debit", 45)]
    for i in range(n):
        name, d, a = base[i % len(base)]
        ledger.append(T(f"B{i+1:02d}", f"2026-10-{3 + i * 4:02d}", d, a * rng.uniform(0.8, 1.3), name, "Ordinary activity"))
    if salary:
        ledger.append(T("B00", "2026-10-15", "credit", salary, "PAYROLL - EMPLOYER", "Monthly salary"))


def base_case(cid, tier, customer, scenario, decision, call, pattern):
    return {"case_id": cid, "strength_tier": tier,
            "counterparty_bucket": "1", "customer": customer,
            "alerts": [{"scenario": scenario, "fired_at": "2026-10-27",
                        "alerted_txn_ids": [], "rule_text": f"Alert fired: {scenario}"}],
            "review_period": {"start": "2026-10-01", "end": "2026-10-31"},
            "ledger": [], "history": {"prior_alerts": 0, "prior_sars": 0, "past_investigations": 0},
            "documents": [],
            "expected": {"decision": decision, "scoring_call": call, "pattern_name": pattern,
                         "counterparties": [], "key_figures": {}, "planted_problems": []}}


def cust(occ, income, m_in, m_out, ctype="personal", opened="2019-05-01", risk="low"):
    return {"type": ctype, "occupation": occ, "stated_annual_income": income,
            "expected_monthly_in": m_in, "expected_monthly_out": m_out,
            "account_opened": opened, "country": "US", "risk_rating": risk}


def rec(name, rel, expl):
    return {"canonical_name": name, "relationship": rel, "alerted_count": 0, "alerted_total": 0,
            "full_count": 0, "full_total": 0, "explainable": expl}


def mess(case):
    """Messiness injector: duplicates / returned payment, always logged."""
    p = case["expected"]["planted_problems"]
    r = rng.random()
    if r < 0.30 and case["ledger"]:
        dup = dict(rng.choice(case["ledger"]))
        case["ledger"].append(dup)
        p.append(f"duplicate ledger row {dup['txn_id']} (same txn_id twice) — must be de-duplicated")
    elif r < 0.50:
        case["ledger"].append(T("R01", "2026-10-24", "debit", 300, "ONLINE RETAILER", "Purchase"))
        case["ledger"].append(T("R02", "2026-10-26", "credit", 300, "ONLINE RETAILER", "Returned payment — reversal of R01"))
        p.append("returned payment pair R01/R02 nets to zero — must not be counted as activity volume")
    return case


# ---------------- suspicious planters ----------------

def p_structuring(cid, tier):
    c = base_case(cid, tier, cust("Warehouse associate", 46000, 3600, 3400),
                  "structuring", "SAR_REVIEW_L2" if tier == "obvious" else "ESCALATE_L2", "escalate", "structuring")
    lo, hi, n = {"obvious": (9700, 9990, 9), "moderate": (9350, 9920, 7), "ambiguous": (8600, 9950, 6)}[tier]
    ids = []
    for i in range(n):
        tid = f"T{i+1:02d}"; ids.append(tid)
        c["ledger"].append(T(tid, f"2026-10-{2 + i:02d}", "credit", rng.uniform(lo, hi), "CASH DEPOSIT", "Cash deposit"))
    tot = sum(t["amount"] for t in c["ledger"])
    c["ledger"].append(T("T90", "2026-10-20", "debit", tot * 0.96, "MERIDIAN TRADING LLC", "Wire out"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["expected"]["counterparties"] = [rec("CASH DEPOSIT", "cash channel", False), rec("MERIDIAN TRADING LLC", "wire beneficiary", False)]
    filler(c["ledger"], 3, salary=3100)
    return finalize(mess(c))


def p_funnel(cid, tier):
    c = base_case(cid, tier, cust("Ride-share driver", 41000, 3400, 3200, opened="2026-08-19"),
                  "funnel_account", "ESCALATE_L2", "escalate", "funnel_account")
    senders = ["J. Alvarez", "M. Chen", "S. Okafor", "D. Novak", "P. Singh", "L. Gomez", "K. Wright", "T. Brooks"]
    n = {"obvious": 8, "moderate": 6, "ambiguous": 4}[tier]
    ids = []
    for i in range(n):
        tid = f"T{i+1:02d}"; ids.append(tid)
        c["ledger"].append(T(tid, f"2026-10-{4 + i:02d}", "credit", rng.uniform(2400, 6200), senders[i], "P2P transfer in"))
    tot = sum(t["amount"] for t in c["ledger"])
    c["ledger"].append(T("T90", "2026-10-16", "debit", tot * 0.97, "GLOBAL REMIT FX", "International wire out"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["counterparty_bucket"] = "4-9" if n >= 4 else "2-3"
    c["expected"]["counterparties"] = [rec("GLOBAL REMIT FX", "wire beneficiary", False)]
    filler(c["ledger"], 2)
    return finalize(mess(c))


def p_passthrough(cid, tier):
    c = base_case(cid, tier, cust("Freelance designer", 58000, 4700, 4500),
                  "pass_through", "ESCALATE_L2", "escalate", "pass_through")
    ids = []
    for i, amt in enumerate([18500, 22000, 16400][: {"obvious": 3, "moderate": 3, "ambiguous": 2}[tier]]):
        tid = f"T{i+1:02d}"; ids.append(tid)
        c["ledger"].append(T(tid, f"2026-10-{5 + i * 6:02d}", "credit", amt, "NORTHGATE HOLDINGS", "Transfer in"))
        c["ledger"].append(T(f"T{i+1:02d}B", f"2026-10-{6 + i * 6:02d}", "debit", amt * 0.985, "VELORA IMPORTS LTD", "Transfer out next day"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["counterparty_bucket"] = "2-3"
    c["expected"]["counterparties"] = [rec("NORTHGATE HOLDINGS", "third-party sender", False), rec("VELORA IMPORTS LTD", "third-party beneficiary", False)]
    filler(c["ledger"], 3, salary=3900)
    return finalize(mess(c))


def p_burst(cid, tier):
    c = base_case(cid, tier, cust("Part-time retail", 29000, 2400, 2300),
                  "profile_inconsistent_burst", "ESCALATE_L2", "escalate", "profile_inconsistent_burst")
    amt = {"obvious": 78000, "moderate": 52000, "ambiguous": 31000}[tier]
    c["ledger"].append(T("T01", "2026-10-09", "credit", amt, "CAPSTONE VENTURES", "Large credit from new counterparty"))
    c["ledger"].append(T("T02", "2026-10-10", "debit", amt * 0.9, "CRYPTO EXCHANGE ONRAMP", "Crypto purchase"))
    c["alerts"][0]["alerted_txn_ids"] = ["T01"]
    c["expected"]["counterparties"] = [rec("CAPSTONE VENTURES", "new third-party sender", False), rec("CRYPTO EXCHANGE ONRAMP", "conversion destination", False)]
    filler(c["ledger"], 4, salary=2100)
    return finalize(mess(c))


def p_geo(cid, tier):
    c = base_case(cid, tier, cust("Import broker", 84000, 6900, 6600, risk="medium"),
                  "high_risk_geography", "SAR_REVIEW_L2" if tier != "ambiguous" else "ESCALATE_L2", "escalate", "high_risk_geography")
    ids = []
    for i in range(4):
        tid = f"T{i+1:02d}"; ids.append(tid)
        c["ledger"].append(T(tid, f"2026-10-{3 + i * 3:02d}", "credit", rng.uniform(8800, 9900), "CASH DEPOSIT", "Cash deposit"))
    tot = sum(t["amount"] for t in c["ledger"])
    c["ledger"].append(T("T90", "2026-10-18", "debit", tot * 0.98, "DANUBE GATE FZE", "Wire to high-risk jurisdiction"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["expected"]["counterparties"] = [rec("CASH DEPOSIT", "cash channel", False), rec("DANUBE GATE FZE", "high-risk-jurisdiction beneficiary", False)]
    filler(c["ledger"], 2)
    return finalize(mess(c))


def p_roundtrip(cid, tier):
    c = base_case(cid, tier, cust("Consultant", 96000, 7900, 7500),
                  "round_tripping", "ESCALATE_L2", "escalate", "round_tripping")
    amt = 40000
    c["ledger"] += [T("T01", "2026-10-05", "credit", amt, "ORBITAL PARTNERS", "In"),
                    T("T02", "2026-10-06", "debit", amt * 0.99, "HELIX TRADE CO", "Out"),
                    T("T03", "2026-10-09", "credit", amt * 0.97, "HELIX TRADE CO", "Back in, less fees"),
                    T("T04", "2026-10-10", "debit", amt * 0.96, "ORBITAL PARTNERS", "Back out")]
    c["alerts"][0]["alerted_txn_ids"] = ["T01", "T02", "T03", "T04"]
    c["counterparty_bucket"] = "2-3"
    c["expected"]["counterparties"] = [rec("ORBITAL PARTNERS", "round-trip originator", False), rec("HELIX TRADE CO", "round-trip intermediary", False)]
    filler(c["ledger"], 2, salary=6600)
    return finalize(mess(c))


def p_dormant(cid, tier):
    c = base_case(cid, tier, cust("Retired machinist", 31000, 2500, 2400, opened="2014-03-01"),
                  "dormant_reactivation", "ESCALATE_L2", "escalate", "dormant_reactivation")
    c["history"] = {"prior_alerts": 0, "prior_sars": 0, "past_investigations": 0}
    c["documents"] = [{"type": "account_note", "summary": "Account dormant ~3 years (pension credits only) before this review period."}]
    c["ledger"].append(T("T01", "2026-10-07", "credit", 46000, "UNKNOWN SETTLEMENTS LLC", "Large credit after dormancy"))
    c["ledger"].append(T("T02", "2026-10-08", "debit", 45500, "GLOBAL REMIT FX", "Wire out next day"))
    c["alerts"][0]["alerted_txn_ids"] = ["T01", "T02"]
    c["expected"]["counterparties"] = [rec("UNKNOWN SETTLEMENTS LLC", "unexplained sender", False), rec("GLOBAL REMIT FX", "wire beneficiary", False)]
    filler(c["ledger"], 1, salary=1900)
    return finalize(mess(c))


# ---------------- benign planters ----------------

def b_cashbiz(cid, tier):
    c = base_case(cid, tier, cust("Laundromat owner (DBA FreshWash)", 640000, 53000, 49000, ctype="business", opened="2015-07-01", risk="medium"),
                  "structuring", "CLOSE_NO_ACTION", "dismiss", None)
    ids = []
    for i in range(7):
        tid = f"T{i+1:02d}"; ids.append(tid)
        c["ledger"].append(T(tid, f"2026-10-{2 + i * 2:02d}", "credit", rng.uniform(8700, 9850), "CASH DEPOSIT", "Daily takings"))
    c["ledger"].append(T("T90", "2026-10-21", "debit", 19500, "EQUIPMENT LEASING CO", "Washer lease"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["history"] = {"prior_alerts": 3, "prior_sars": 0, "past_investigations": 3}
    c["documents"] = [{"type": "business_profile", "summary": "Licensed cash-intensive business; daily takings pattern documented; 3 prior identical alerts closed on this explanation."}]
    c["expected"]["counterparties"] = [rec("CASH DEPOSIT", "own business takings", True)]
    return finalize(mess(c))


def b_ownacct(cid, tier):
    c = base_case(cid, tier, cust("Product manager", 142000, 11800, 11200),
                  "pass_through", "CLOSE_NO_ACTION", "dismiss", None)
    ids = []
    for i in range(3):
        tid = f"T{i+1:02d}"; ids.append(tid)
        amt = rng.uniform(9000, 16000)
        c["ledger"].append(T(tid, f"2026-10-{4 + i * 8:02d}", "credit", amt, "OWN EXTERNAL ACCT ****8821", "Own account transfer in"))
        c["ledger"].append(T(f"T{i+1:02d}B", f"2026-10-{4 + i * 8:02d}", "debit", amt - 10, "FAMILY TRUST ACCOUNT", "Own trust transfer out"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["counterparty_bucket"] = "2-3"
    c["documents"] = [{"type": "account_linkage", "summary": "Both external accounts verified as the customer's own; standing instruction on file."}]
    c["expected"]["counterparties"] = [rec("OWN EXTERNAL ACCT ****8821", "own external account", True), rec("FAMILY TRUST ACCOUNT", "own family trust", True)]
    filler(c["ledger"], 2, salary=9800)
    return finalize(mess(c))


def b_ctrwire(cid, tier):
    c = base_case(cid, tier, cust("Teacher", 66000, 5200, 5000),
                  "large_wire", "CLOSE_NO_ACTION", "dismiss", None)
    c["ledger"].append(T("T01", "2026-10-12", "credit", 43500, "TITLE COMPANY ESCROW", "Home sale proceeds (CTR filed)"))
    c["ledger"].append(T("T02", "2026-10-19", "debit", 41000, "TITLE COMPANY ESCROW", "New home purchase deposit"))
    c["alerts"][0]["alerted_txn_ids"] = ["T01"]
    c["documents"] = [{"type": "sale_contract", "summary": "Executed home sale contract on file; CTR filed for the proceeds wire."}]
    c["expected"]["counterparties"] = [rec("TITLE COMPANY ESCROW", "documented escrow", True)]
    filler(c["ledger"], 3, salary=4600)
    return finalize(mess(c))


def b_family(cid, tier):
    c = base_case(cid, tier, cust("Nurse", 78000, 6300, 6100),
                  "high_risk_geography", "CLOSE_NO_ACTION", "dismiss", None)
    ids = []
    for i in range(3):
        tid = f"T{i+1:02d}"; ids.append(tid)
        c["ledger"].append(T(tid, f"2026-10-{6 + i * 7:02d}", "debit", rng.uniform(1800, 2600), "FAMILY REMITTANCE - MOTHER", "Monthly family support"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["history"] = {"prior_alerts": 1, "prior_sars": 0, "past_investigations": 1}
    c["documents"] = [{"type": "remittance_history", "summary": "Same beneficiary monthly for 4 years; prior alert closed as family support."}]
    c["expected"]["counterparties"] = [rec("FAMILY REMITTANCE - MOTHER", "family beneficiary", True)]
    filler(c["ledger"], 3, salary=5400)
    return finalize(mess(c))


def b_payroll(cid, tier):
    c = base_case(cid, tier, cust("Restaurant group (DBA Casa Verde)", 1200000, 98000, 94000, ctype="business", opened="2012-01-15", risk="medium"),
                  "profile_inconsistent_burst", "CLOSE_NO_ACTION", "dismiss", None)
    c["ledger"].append(T("T01", "2026-10-03", "credit", 62000, "CATERING CONTRACT - CITY EVENTS", "Seasonal catering contract payment"))
    c["ledger"].append(T("T02", "2026-10-15", "debit", 38500, "PAYROLL PROCESSING", "Bi-weekly payroll"))
    c["ledger"].append(T("T03", "2026-10-29", "debit", 38200, "PAYROLL PROCESSING", "Bi-weekly payroll"))
    c["alerts"][0]["alerted_txn_ids"] = ["T01"]
    c["documents"] = [{"type": "contract", "summary": "City catering contract on file; October is the documented seasonal peak."}]
    c["expected"]["counterparties"] = [rec("CATERING CONTRACT - CITY EVENTS", "documented contract payer", True), rec("PAYROLL PROCESSING", "payroll provider", True)]
    return finalize(mess(c))


PLAN: List[Tuple[Any, int]] = [
    (p_structuring, 6), (p_funnel, 6), (p_passthrough, 5), (p_burst, 5),
    (p_geo, 5), (p_roundtrip, 4), (p_dormant, 4),
    (b_cashbiz, 6), (b_ownacct, 6), (b_ctrwire, 5), (b_family, 5), (b_payroll, 5),
]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    n = 0
    for fn, count in PLAN:
        for i in range(count):
            n += 1
            case = fn(f"CASE-GEN{n:03d}", TIERS[i % 3])
            (OUT / f"{case['case_id']}.json").write_text(json.dumps(case, indent=2))
    print(f"generated {n} cases")


if __name__ == "__main__":
    main()
