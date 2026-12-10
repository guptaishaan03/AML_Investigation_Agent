"""Dataset v3 generator (DS_V3): typologies from famous real-world cases.

Adds 24 cases with CASE-V3 ids (v1/v2 cases frozen, untouched). Each
typology is grounded in a documented case and reduced to its
single-account ledger signature:

  mirror_trading            Deutsche Bank Moscow-London mirror trades
                            (NYDFS/FCA 2017): offsetting buy/sell pairs,
                            near-identical amounts, no position builds.
  shell_layering            Russian Laundromat (OCCRP 2014) / Danske
                            Estonia (DOJ 2022) / 1MDB: shell-to-shell
                            pass-through with a systematic skim.
  trade_invoice_manipulation FATF TBML + Black Market Peso Exchange
                            (HSBC/Wachovia resolutions): duplicate
                            invoice payments, third-party payers,
                            volumes inconsistent with the stated trade.
  money_mule                FBI/Europol EMMA pattern: stranger credits
                            into a modest personal account, ~95% out
                            within days, small commission retained.
  casino_redemption         Crown Resorts (Bergin Inquiry 2021) /
                            Suncity junkets: chip purchase, minimal
                            play, near-equal cash-out, repeated.
  real_estate_placement     1MDB integration pattern: gathered funds
                            consolidated into one escrow payment.

Per typology: 3 malicious (obvious/moderate/ambiguous) + 1 benign or
cover-story case the system must handle correctly (documented business
-> close; asserted narrative only -> stays escalated).
Run:  python evals/generator_v3.py
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from generator import T, base_case, cust, filler, finalize, mess, rec  # noqa: E402

OUT = Path(__file__).resolve().parent / "cases"
rng = random.Random(20261203)
TIERS = ["obvious", "moderate", "ambiguous"]


# ---------------- mirror trading (Deutsche Bank) ----------------

def p_mirror(cid, tier):
    c = base_case(cid, tier, cust("Securities trader", 150000, 12000, 11500, ctype="business", opened="2026-06-01", risk="medium"),
                  "mirror_trading", "ESCALATE_L2", "escalate", "mirror_trading")
    n = {"obvious": 4, "moderate": 3, "ambiguous": 2}[tier]
    ids = []
    for i in range(n):
        amt = rng.uniform(120000, 380000)
        d1, d2 = f"T{i+1:02d}A", f"T{i+1:02d}B"
        ids += [d1, d2]
        c["ledger"].append(T(d1, f"2026-10-{3 + i * 6:02d}", "debit", amt, "MOSCOW SECURITIES DESK", "Buy 10,000 shares RU blue-chip"))
        c["ledger"].append(T(d2, f"2026-10-{4 + i * 6:02d}", "credit", amt * rng.uniform(0.995, 1.0), "LONDON SECURITIES LTD", "Sell 10,000 shares RU blue-chip"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["counterparty_bucket"] = "2-3"
    c["expected"]["counterparties"] = [rec("MOSCOW SECURITIES DESK", "related-party broker", False),
                                       rec("LONDON SECURITIES LTD", "related-party broker", False)]
    filler(c["ledger"], 2)
    return finalize(mess(c))


def b_mirror(cid, tier):
    c = base_case(cid, tier, cust("Regulated brokerage (arbitrage desk)", 4800000, 390000, 380000, ctype="business", opened="2016-02-01", risk="medium"),
                  "mirror_trading", "CLOSE_NO_ACTION", "dismiss", None)
    ids = []
    for i in range(2):
        amt = rng.uniform(150000, 260000)
        d1, d2 = f"T{i+1:02d}A", f"T{i+1:02d}B"
        ids += [d1, d2]
        c["ledger"].append(T(d1, f"2026-10-{6 + i * 9:02d}", "debit", amt, "EXCHANGE CLEARING A", "Hedge leg A"))
        c["ledger"].append(T(d2, f"2026-10-{7 + i * 9:02d}", "credit", amt * rng.uniform(1.02, 1.035), "EXCHANGE CLEARING B", "Hedge leg B (arbitrage margin)"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["documents"] = [{"type": "business_profile", "summary": "Licensed brokerage; cross-exchange arbitrage programme documented with compliance."},
                      {"type": "contract", "summary": "Prime brokerage and clearing agreements on file for both venues."}]
    c["expected"]["counterparties"] = [rec("EXCHANGE CLEARING A", "documented clearing venue", True),
                                       rec("EXCHANGE CLEARING B", "documented clearing venue", True)]
    filler(c["ledger"], 2)
    return finalize(mess(c))


# ---------------- shell layering (Laundromat / Danske / 1MDB) ----------------

SHELLS = ["MERIDIAN HOLDINGS LLC", "NORTHGATE VENTURES LTD", "VELORA TRADING FZE", "CASTELLAN GROUP INC"]

def p_shell(cid, tier):
    # Obvious tier: high-risk customer + pattern = SAR-tier under GT_V1's
    # hard rule 4 - the label follows the policy's doctrine.
    risk = "high" if tier == "obvious" else "medium"
    decision = "SAR_REVIEW_L2" if tier == "obvious" else "ESCALATE_L2"
    c = base_case(cid, tier, cust("Consulting firm (no staff on record)", 60000, 5000, 4800, ctype="business", opened="2026-05-15", risk=risk),
                  "shell_layering", decision, "escalate", "shell_layering")
    n = {"obvious": 4, "moderate": 3, "ambiguous": 2}[tier]
    ids = []
    for i in range(n):
        amt = rng.choice([50000, 75000, 100000, 125000]) * rng.uniform(0.98, 1.0)
        d1, d2 = f"T{i+1:02d}A", f"T{i+1:02d}B"
        ids.append(d1)
        c["ledger"].append(T(d1, f"2026-10-{3 + i * 6:02d}", "credit", amt, SHELLS[i % len(SHELLS)], "Loan repayment per agreement"))
        c["ledger"].append(T(d2, f"2026-10-{4 + i * 6:02d}", "debit", amt * 0.975, SHELLS[(i + 1) % len(SHELLS)], "Onward transfer per agreement"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["counterparty_bucket"] = "4-9"
    c["expected"]["counterparties"] = [rec(s, "shell counterparty", False) for s in SHELLS[:3]]
    filler(c["ledger"], 1)
    return finalize(mess(c))


def b_shell(cid, tier):
    c = base_case(cid, tier, cust("Holding company (group treasury)", 2600000, 210000, 205000, ctype="business", opened="2013-04-01", risk="medium"),
                  "shell_layering", "CLOSE_NO_ACTION", "dismiss", None)
    ids = []
    for i, sub in enumerate(["SUBSIDIARY ALPHA LLC", "SUBSIDIARY BETA LLC"]):
        amt = rng.uniform(80000, 140000)
        tid = f"T{i+1:02d}"; ids.append(tid)
        c["ledger"].append(T(tid, f"2026-10-{8 + i * 7:02d}", "credit", amt, sub, "Subsidiary cash sweep"))
    tot = sum(t["amount"] for t in c["ledger"])
    c["ledger"].append(T("T90", "2026-10-24", "debit", tot * 0.99, "GROUP TREASURY ACCOUNT", "Consolidation to group treasury"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["documents"] = [{"type": "account_linkage", "summary": "All subsidiaries wholly owned; treasury sweep agreements verified."},
                      {"type": "business_profile", "summary": "Group structure chart and audited financials on file."}]
    c["expected"]["counterparties"] = [rec("SUBSIDIARY ALPHA LLC", "wholly-owned subsidiary", True),
                                       rec("SUBSIDIARY BETA LLC", "wholly-owned subsidiary", True),
                                       rec("GROUP TREASURY ACCOUNT", "own group treasury", True)]
    filler(c["ledger"], 2)
    return finalize(mess(c))


# ---------------- trade invoice manipulation (TBML / BMPE) ----------------

def p_trade(cid, tier):
    c = base_case(cid, tier, cust("Import trader", 72000, 5900, 5700, ctype="business", opened="2024-03-01", risk="medium"),
                  "trade_invoice_manipulation", "ESCALATE_L2", "escalate", "trade_invoice_manipulation")
    ids = []
    # Funds arrive from third parties who are not the business's customers (BMPE leg).
    gathered = 0.0
    payers = ["R. Delgado", "KIOSK MARKET #9", "IMPORTEX LLC"][: {"obvious": 3, "moderate": 2, "ambiguous": 2}[tier]]
    for i, payer in enumerate(payers):
        amt = rng.uniform(14000, 26000); gathered += amt
        tid = f"C{i+1:02d}"; ids.append(tid)
        c["ledger"].append(T(tid, f"2026-10-{3 + i * 4:02d}", "credit", amt, payer, "Payment for goods"))
    # Supplier payments; the obvious tier pays the same invoice twice (multiple invoicing).
    inv = rng.uniform(21000, 24000)
    c["ledger"].append(T("T01", "2026-10-14", "debit", inv, "SHENZHEN BRIGHTWAY TRADE CO", "Invoice INV-2211 electronics"))
    if tier == "obvious":
        c["ledger"].append(T("T02", "2026-10-19", "debit", inv, "SHENZHEN BRIGHTWAY TRADE CO", "Invoice INV-2211 electronics"))
    # Payments complete inside the movement window (fast settlement cycle).
    # A slow-cycle variant (payments spread over ~3 weeks) is a KNOWN GAP,
    # recorded in the v3 notes: a lone medium pattern alert whose movement
    # is slow has no escalation path in GT_V1+CAL_V1.1 - the floor's window
    # is 10 days from the last alerted credit.
    c["ledger"].append(T("T03", "2026-10-16", "debit", gathered * 0.45, "SHENZHEN BRIGHTWAY TRADE CO", "Invoice INV-2217 electronics"))
    c["alerts"][0]["alerted_txn_ids"] = ids + ["T01", "T03"] + (["T02"] if tier == "obvious" else [])
    c["counterparty_bucket"] = "4-9"
    c["expected"]["counterparties"] = [rec("SHENZHEN BRIGHTWAY TRADE CO", "foreign supplier", False),
                                       rec(payers[-1], "unrelated third-party payer", False)]
    filler(c["ledger"], 2)
    return finalize(mess(c))


def b_trade(cid, tier):
    c = base_case(cid, tier, cust("Import trader (established)", 540000, 44000, 42500, ctype="business", opened="2015-09-01", risk="medium"),
                  "trade_invoice_manipulation", "CLOSE_NO_ACTION", "dismiss", None)
    ids = []
    for i in range(2):
        amt = rng.uniform(18000, 26000)
        tid = f"T{i+1:02d}"; ids.append(tid)
        c["ledger"].append(T(tid, f"2026-10-{9 + i * 8:02d}", "debit", amt, "SHENZHEN BRIGHTWAY TRADE CO", f"Invoice INV-33{i} per contract"))
    c["ledger"].append(T("C01", "2026-10-05", "credit", 47000, "RETAIL CHAIN BUYER", "Customer payment for delivered goods"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["documents"] = [{"type": "contract", "summary": "Supply contract and per-invoice goods receipts on file; volumes match stated trade."}]
    c["expected"]["counterparties"] = [rec("SHENZHEN BRIGHTWAY TRADE CO", "documented supplier", True),
                                       rec("RETAIL CHAIN BUYER", "documented customer", True)]
    filler(c["ledger"], 2)
    return finalize(mess(c))


# ---------------- money mule (FBI / Europol EMMA) ----------------

def p_mule(cid, tier):
    c = base_case(cid, tier, cust("Student (part-time delivery)", 19000, 1500, 1450, opened="2026-08-25"),
                  "money_mule", "ESCALATE_L2", "escalate", "money_mule")
    senders = ["D. Whitfield", "A. Romero", "J. Kim", "S. Novak", "P. Adeyemi", "L. Fischer", "R. Ortiz", "M. Haddad"]
    n = {"obvious": 8, "moderate": 6, "ambiguous": 4}[tier]
    ids, tot = [], 0.0
    for i in range(n):
        amt = rng.uniform(850, 2950); tot += amt
        tid = f"T{i+1:02d}"; ids.append(tid)
        c["ledger"].append(T(tid, f"2026-10-{5 + (i % 6):02d}", "credit", amt, senders[i], "P2P transfer in"))
    c["ledger"].append(T("T90", "2026-10-08", "debit", tot * 0.95, "CRYPTO EXCHANGE ONRAMP", "Crypto purchase"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["counterparty_bucket"] = "4-9" if n >= 4 else "2-3"
    c["expected"]["counterparties"] = [rec("CRYPTO EXCHANGE ONRAMP", "cash-out destination", False)]
    filler(c["ledger"], 3, salary=1250)
    return finalize(mess(c))


def cover_mule(cid, tier):
    c = p_mule(cid, tier)
    c["documents"] = [{"type": "customer_note", "summary": "Customer states the credits are payments from online resale customers and the crypto purchase is personal investing."}]
    return c


# ---------------- casino redemption (Crown / Suncity) ----------------

def p_casino(cid, tier):
    c = base_case(cid, tier, cust("Hospitality manager", 68000, 5500, 5300, opened="2021-06-01"),
                  "casino_redemption", "ESCALATE_L2", "escalate", "casino_redemption")
    cycles = {"obvious": 3, "moderate": 2, "ambiguous": 1}[tier]
    ids = []
    for i in range(cycles):
        amt = rng.uniform(15000, 40000)
        d1, d2 = f"T{i+1:02d}A", f"T{i+1:02d}B"
        ids += [d1, d2]
        c["ledger"].append(T(d1, f"2026-10-{4 + i * 9:02d}", "debit", amt, "GRAND CASINO RESORT", "Chip purchase"))
        c["ledger"].append(T(d2, f"2026-10-{6 + i * 9:02d}", "credit", amt * rng.uniform(0.97, 0.995), "GRAND CASINO RESORT", "Casino cash-out"))
    if tier == "ambiguous":
        c["ledger"].append(T("T90", "2026-10-20", "debit", 26000, "GLOBAL REMIT FX", "Wire out"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["counterparty_bucket"] = "1"
    c["expected"]["counterparties"] = [rec("GRAND CASINO RESORT", "casino", False)]
    filler(c["ledger"], 3, salary=4700)
    return finalize(mess(c))


def b_casino(cid, tier):
    c = base_case(cid, tier, cust("Licensed junket operator", 1900000, 155000, 150000, ctype="business", opened="2014-05-01", risk="medium"),
                  "casino_redemption", "CLOSE_NO_ACTION", "dismiss", None)
    ids = []
    for i in range(2):
        amt = rng.uniform(30000, 60000)
        d1, d2 = f"T{i+1:02d}A", f"T{i+1:02d}B"
        ids += [d1, d2]
        c["ledger"].append(T(d1, f"2026-10-{7 + i * 8:02d}", "debit", amt, "GRAND CASINO RESORT", "Client chip float"))
        c["ledger"].append(T(d2, f"2026-10-{9 + i * 8:02d}", "credit", amt * rng.uniform(0.96, 1.0), "GRAND CASINO RESORT", "Client settlement return"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["documents"] = [{"type": "business_profile", "summary": "Licensed junket operator; client chip-float settlements are the documented business model, audited annually."}]
    c["expected"]["counterparties"] = [rec("GRAND CASINO RESORT", "documented casino partner", True)]
    filler(c["ledger"], 2)
    return finalize(mess(c))


# ---------------- real estate placement (1MDB integration) ----------------

def p_realestate(cid, tier):
    c = base_case(cid, tier, cust("Property investor (new entity)", 90000, 7300, 7100, ctype="business", opened="2026-04-10", risk="medium"),
                  "real_estate_placement", "ESCALATE_L2", "escalate", "real_estate_placement")
    senders = ["HARBOUR VIEW LTD", "J. Castellano", "MERIDIAN HOLDINGS LLC", "NORTHGATE VENTURES LTD", "A. Petrescu"]
    n = {"obvious": 5, "moderate": 4, "ambiguous": 3}[tier]
    ids, tot = [], 0.0
    for i in range(n):
        amt = rng.uniform(42000, 95000); tot += amt
        tid = f"T{i+1:02d}"; ids.append(tid)
        c["ledger"].append(T(tid, f"2026-10-{4 + i * 3:02d}", "credit", amt, senders[i], "Investment transfer"))
    c["ledger"].append(T("T90", "2026-10-21", "debit", tot * 0.98, "TITLE & ESCROW CO", "Property purchase - escrow"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["counterparty_bucket"] = "4-9"
    c["expected"]["counterparties"] = [rec("TITLE & ESCROW CO", "escrow beneficiary", False),
                                       rec("MERIDIAN HOLDINGS LLC", "unexplained sender", False)]
    filler(c["ledger"], 1)
    return finalize(mess(c))


def b_realestate(cid, tier):
    c = base_case(cid, tier, cust("Teacher", 69000, 5400, 5200),
                  "real_estate_placement", "CLOSE_NO_ACTION", "dismiss", None)
    c["ledger"].append(T("T01", "2026-10-06", "credit", 38500, "OWN EXTERNAL ACCT ****2210", "Savings transfer for home purchase"))
    c["ledger"].append(T("T02", "2026-10-08", "credit", 265000, "FIRST NATIONAL MORTGAGE", "Mortgage drawdown"))
    c["ledger"].append(T("T03", "2026-10-12", "debit", 298000, "TITLE & ESCROW CO", "Home purchase - escrow"))
    c["alerts"][0]["alerted_txn_ids"] = ["T03"]
    c["documents"] = [{"type": "sale_contract", "summary": "Executed purchase contract on file; funds are own savings plus regulated mortgage."},
                      {"type": "account_linkage", "summary": "External savings account verified as the customer's own."}]
    c["expected"]["counterparties"] = [rec("TITLE & ESCROW CO", "documented escrow", True),
                                       rec("FIRST NATIONAL MORTGAGE", "regulated lender", True)]
    filler(c["ledger"], 3, salary=4800)
    return finalize(mess(c))


PLAN = [
    (p_mirror, b_mirror), (p_shell, b_shell), (p_trade, b_trade),
    (p_mule, cover_mule), (p_casino, b_casino), (p_realestate, b_realestate),
]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    n = 300
    for mal, ben in PLAN:
        for i, tier in enumerate(TIERS):
            n += 1
            case = mal(f"CASE-V{n}", tier)
            (OUT / f"{case['case_id']}.json").write_text(json.dumps(case, indent=2))
        n += 1
        case = ben(f"CASE-V{n}", "moderate")
        (OUT / f"{case['case_id']}.json").write_text(json.dumps(case, indent=2))
    print(f"generated {n - 300} v3 cases")


if __name__ == "__main__":
    main()
