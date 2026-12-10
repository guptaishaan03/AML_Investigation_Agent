"""Dataset v4 generator (DS_V4): nine more famous-case typologies.

Adds 36 cases with CASE-V4 ids (earlier datasets frozen, untouched),
bringing the case-derived typology count to 15. Each typology is
grounded in a documented case/typology and reduced to its
single-account ledger signature:

  cuckoo_smurfing           Crown Resorts (AUSTRAC): many unrelated
                            third parties make sub-threshold cash
                            deposits into one account to settle debts.
  loan_back                 BCCI (Kerry-Brown): a deposit immediately
                            matched by an equal 'loan' to a related
                            party; no interest pattern ever develops.
  hawala_settlement         FATF / Khanani network: many local credits
                            settled out as cash, netting near zero.
  crypto_mixer              Tornado Cash (OFAC 2022) / ChipMixer:
                            round-denomination flows into and out of
                            a mixer, amounts preserved, trail broken.
  overpayment_refund        Overpayment fraud: a too-large credit,
                            then the 'excess' refunded to a DIFFERENT
                            account than the payer.
  check_kiting              Classic float fraud: check deposits
                            between accounts withdrawn before clearing,
                            amounts escalating, reversals at the end.
  instrument_structuring    Structuring via monetary instruments:
                            repeated money-order purchases just under
                            the $3,000 recordkeeping threshold.
  loan_proceeds_dissipation PPP-fraud pattern (DOJ): a program loan
                            credit rapidly spent on luxury/personal
                            counterparties unrelated to the business.
  transshipment_intermediary Sanctions-evasion trade: payments to a
                            third-country middleman whose business
                            does not match the goods described.

Per typology: 3 malicious (obvious/moderate/ambiguous) + 1 benign or
cover-story case.
Run:  python evals/generator_v4.py
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from generator import T, base_case, cust, filler, finalize, mess, rec  # noqa: E402

OUT = Path(__file__).resolve().parent / "cases"
rng = random.Random(20261204)
TIERS = ["obvious", "moderate", "ambiguous"]


# ---------------- cuckoo smurfing (Crown / AUSTRAC) ----------------

def p_cuckoo(cid, tier):
    c = base_case(cid, tier, cust("VIP services host", 54000, 4400, 4300, opened="2023-02-01"),
                  "cuckoo_smurfing", "ESCALATE_L2", "escalate", "cuckoo_smurfing")
    depositors = ["T. Nguyen", "W. Zhang", "K. Patel", "S. Rossi", "D. Kim", "A. Haddad",
                  "J. O'Brien", "L. Tran", "M. Kaur", "P. Novak", "R. Singh", "E. Yilmaz"]
    n = {"obvious": 12, "moderate": 9, "ambiguous": 6}[tier]
    ids, tot = [], 0.0
    for i in range(n):
        amt = rng.uniform(7200, 9900); tot += amt
        tid = f"T{i+1:02d}"; ids.append(tid)
        c["ledger"].append(T(tid, f"2026-10-{2 + (i % 12):02d}", "credit", amt, depositors[i], "Cash deposit - third party"))
    c["ledger"].append(T("T90", "2026-10-16", "debit", tot * 0.99, "GRAND CASINO RESORT", "Settlement transfer"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["counterparty_bucket"] = "10+" if n >= 10 else "4-9"
    c["expected"]["counterparties"] = [rec("GRAND CASINO RESORT", "settlement beneficiary", False)]
    filler(c["ledger"], 2, salary=3800)
    return finalize(mess(c))


def b_cuckoo(cid, tier):
    c = base_case(cid, tier, cust("Registered charity (relief fund)", 380000, 31000, 30000, ctype="business", opened="2017-01-10", risk="medium"),
                  "cuckoo_smurfing", "CLOSE_NO_ACTION", "dismiss", None)
    ids = []
    for i in range(7):
        tid = f"T{i+1:02d}"; ids.append(tid)
        c["ledger"].append(T(tid, f"2026-10-{3 + i * 3:02d}", "credit", rng.uniform(1500, 8400), f"DONOR {i+1:02d}", "Cash donation - fundraiser"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["counterparty_bucket"] = "4-9"
    c["documents"] = [{"type": "business_profile", "summary": "Registered charity; October is the annual public fundraiser, cash donations from many individuals are the documented norm and are receipted."}]
    c["expected"]["counterparties"] = []
    filler(c["ledger"], 2)
    return finalize(mess(c))


# ---------------- loan-back (BCCI) ----------------

def p_loanback(cid, tier):
    c = base_case(cid, tier, cust("Investment client", 210000, 17000, 16500, opened="2020-08-01", risk="medium"),
                  "loan_back", "ESCALATE_L2", "escalate", "loan_back")
    n = {"obvious": 3, "moderate": 2, "ambiguous": 1}[tier]
    ids = []
    for i in range(n):
        amt = rng.choice([150000, 200000, 250000, 300000])
        d1, d2 = f"T{i+1:02d}A", f"T{i+1:02d}B"
        ids += [d1, d2]
        c["ledger"].append(T(d1, f"2026-10-{5 + i * 8:02d}", "credit", amt, "OFFSHORE TRUST SERVICES", "Deposit"))
        c["ledger"].append(T(d2, f"2026-10-{5 + i * 8:02d}", "debit", amt, "AFFILIATE LENDING LTD", "Loan disbursement"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["counterparty_bucket"] = "2-3"
    c["expected"]["counterparties"] = [rec("OFFSHORE TRUST SERVICES", "related-party depositor", False),
                                       rec("AFFILIATE LENDING LTD", "related-party borrower", False)]
    filler(c["ledger"], 2, salary=12000)
    return finalize(mess(c))


def b_loanback(cid, tier):
    c = base_case(cid, tier, cust("Real-estate developer", 890000, 72000, 70000, ctype="business", opened="2015-05-01", risk="medium"),
                  "loan_back", "CLOSE_NO_ACTION", "dismiss", None)
    c["ledger"].append(T("T01", "2026-10-06", "credit", 240000, "FIRST NATIONAL BANK", "CD-secured credit line drawdown"))
    c["ledger"].append(T("T02", "2026-10-06", "debit", 240000, "FIRST NATIONAL BANK", "Certificate of deposit pledged as collateral"))
    c["ledger"].append(T("T03", "2026-10-20", "debit", 3120, "FIRST NATIONAL BANK", "Interest payment on credit line"))
    c["alerts"][0]["alerted_txn_ids"] = ["T01", "T02"]
    c["documents"] = [{"type": "contract", "summary": "CD-secured lending agreement with the bank on file; the matched deposit/pledge and interest payments are the documented mechanics."}]
    c["expected"]["counterparties"] = [rec("FIRST NATIONAL BANK", "regulated lender", True)]
    filler(c["ledger"], 2)
    return finalize(mess(c))


# ---------------- hawala settlement (FATF / Khanani) ----------------

def p_hawala(cid, tier):
    c = base_case(cid, tier, cust("Corner-shop owner", 47000, 3900, 3800, ctype="business", opened="2019-09-01"),
                  "hawala_settlement", "ESCALATE_L2", "escalate", "hawala_settlement")
    senders = ["F. Ahmed", "S. Iqbal", "M. Rahman", "O. Farouk", "H. Syed", "N. Qureshi", "B. Chaudhry", "Y. Aziz"]
    n = {"obvious": 8, "moderate": 6, "ambiguous": 4}[tier]
    ids, tot = [], 0.0
    for i in range(n):
        amt = rng.uniform(900, 4200); tot += amt
        tid = f"T{i+1:02d}"; ids.append(tid)
        c["ledger"].append(T(tid, f"2026-10-{3 + (i % 8):02d}", "credit", amt, senders[i], "Transfer in"))
    c["ledger"].append(T("T90", "2026-10-12", "debit", tot * 0.985, "CASH WITHDRAWAL - BRANCH", "Cash withdrawal"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["counterparty_bucket"] = "4-9"
    c["expected"]["counterparties"] = [rec("CASH WITHDRAWAL - BRANCH", "cash settlement leg", False)]
    filler(c["ledger"], 3, salary=0)
    return finalize(mess(c))


def cover_hawala(cid, tier):
    c = p_hawala(cid, tier)
    c["documents"] = [{"type": "customer_note", "summary": "Customer states the credits are repayments from friends and family and the cash is for shop suppliers."}]
    return c


# ---------------- crypto mixer (Tornado Cash / ChipMixer) ----------------

def p_mixer(cid, tier):
    c = base_case(cid, tier, cust("Software contractor", 83000, 6800, 6600, opened="2022-03-01"),
                  "crypto_mixer", "ESCALATE_L2", "escalate", "crypto_mixer")
    denoms = {"obvious": [10000, 10000, 10000, 1000, 1000], "moderate": [10000, 10000, 1000], "ambiguous": [10000, 1000]}[tier]
    ids = []
    for i, amt in enumerate(denoms):
        d1, d2 = f"T{i+1:02d}A", f"T{i+1:02d}B"
        ids += [d1, d2]
        c["ledger"].append(T(d1, f"2026-10-{4 + i * 5:02d}", "debit", amt, "CRYPTO MIXER SERVICE", "Crypto transfer out - fixed denomination"))
        c["ledger"].append(T(d2, f"2026-10-{6 + i * 5:02d}", "credit", amt, "CRYPTO EXCHANGE ONRAMP", "Crypto transfer in - fixed denomination"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["counterparty_bucket"] = "2-3"
    c["expected"]["counterparties"] = [rec("CRYPTO MIXER SERVICE", "anonymising mixer", False),
                                       rec("CRYPTO EXCHANGE ONRAMP", "exchange", False)]
    filler(c["ledger"], 2, salary=5600)
    return finalize(mess(c))


def cover_mixer(cid, tier):
    c = p_mixer(cid, tier)
    c["documents"] = [{"type": "customer_note", "summary": "Customer states mixer use is for personal financial privacy and the funds are consulting income."}]
    return c


# ---------------- overpayment refund ----------------

def p_overpay(cid, tier):
    c = base_case(cid, tier, cust("Online equipment seller", 61000, 5000, 4800, ctype="business", opened="2023-06-01"),
                  "overpayment_refund", "ESCALATE_L2", "escalate", "overpayment_refund")
    n = {"obvious": 3, "moderate": 2, "ambiguous": 1}[tier]
    ids = []
    for i in range(n):
        price = rng.uniform(3000, 6000)
        paid = price * rng.uniform(2.2, 3.1)
        d1, d2 = f"T{i+1:02d}A", f"T{i+1:02d}B"
        ids += [d1, d2]
        c["ledger"].append(T(d1, f"2026-10-{5 + i * 7:02d}", "credit", paid, f"BUYER {i+1:02d} LLC", "Payment for equipment"))
        c["ledger"].append(T(d2, f"2026-10-{7 + i * 7:02d}", "debit", paid - price, "RAPID SETTLE LLC", "Refund of overpayment"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["counterparty_bucket"] = "2-3"
    c["expected"]["counterparties"] = [rec("RAPID SETTLE LLC", "third-party refund recipient", False)]
    filler(c["ledger"], 2)
    return finalize(mess(c))


def b_overpay(cid, tier):
    c = base_case(cid, tier, cust("Online equipment seller (established)", 420000, 34000, 33000, ctype="business", opened="2016-08-01", risk="medium"),
                  "overpayment_refund", "CLOSE_NO_ACTION", "dismiss", None)
    c["ledger"].append(T("T01", "2026-10-09", "credit", 12400, "BUYER PRIME LLC", "Payment for equipment (overpaid in error)"))
    c["ledger"].append(T("T02", "2026-10-11", "debit", 4900, "BUYER PRIME LLC", "Refund of overpayment to original payer"))
    c["alerts"][0]["alerted_txn_ids"] = ["T01", "T02"]
    c["documents"] = [{"type": "contract", "summary": "Sales contract and corrected invoice on file; the overpayment was refunded to the original payer's own account."}]
    c["expected"]["counterparties"] = [rec("BUYER PRIME LLC", "documented customer", True)]
    filler(c["ledger"], 2)
    return finalize(mess(c))


# ---------------- check kiting ----------------

def p_kiting(cid, tier):
    c = base_case(cid, tier, cust("Bookkeeper", 52000, 4300, 4200, opened="2021-01-15"),
                  "check_kiting", "ESCALATE_L2", "escalate", "check_kiting")
    rounds = {"obvious": 4, "moderate": 3, "ambiguous": 2}[tier]
    ids = []
    amt = rng.uniform(4000, 6000)
    for i in range(rounds):
        amt *= rng.uniform(1.25, 1.45)
        d1, d2 = f"T{i+1:02d}A", f"T{i+1:02d}B"
        ids += [d1, d2]
        c["ledger"].append(T(d1, f"2026-10-{3 + i * 5:02d}", "credit", amt, "CHECK DEPOSIT - OWN ACCT BANK B", "Check deposit"))
        c["ledger"].append(T(d2, f"2026-10-{4 + i * 5:02d}", "debit", amt * 0.99, "CASH WITHDRAWAL - ATM", "Cash withdrawal"))
    if tier == "obvious":
        c["ledger"].append(T("T99", "2026-10-26", "debit", amt * 0.4, "RETURNED CHECK FEE", "Returned deposited item"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["counterparty_bucket"] = "2-3"
    c["expected"]["counterparties"] = [rec("CHECK DEPOSIT - OWN ACCT BANK B", "float source", False)]
    filler(c["ledger"], 2, salary=3600)
    return finalize(mess(c))


def b_kiting(cid, tier):
    c = base_case(cid, tier, cust("Payroll manager (employer account use)", 76000, 6200, 6000, opened="2018-04-01"),
                  "check_kiting", "CLOSE_NO_ACTION", "dismiss", None)
    ids = []
    for i in range(2):
        tid = f"T{i+1:02d}"; ids.append(tid)
        c["ledger"].append(T(tid, f"2026-10-{6 + i * 9:02d}", "credit", 4300, "CHECK DEPOSIT - OWN ACCT BANK B", "Own-account check deposit"))
        c["ledger"].append(T(f"T{i+1:02d}B", f"2026-10-{8 + i * 9:02d}", "debit", 2100, "ELECTRIC UTILITY", "Bill payment"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["documents"] = [{"type": "account_linkage", "summary": "Both accounts verified as the customer's own; deposits are payroll checks, withdrawals are ordinary bill payments at normal cadence, no escalation or reversals."}]
    c["expected"]["counterparties"] = [rec("CHECK DEPOSIT - OWN ACCT BANK B", "own external account", True)]
    filler(c["ledger"], 3, salary=5200)
    return finalize(mess(c))


# ---------------- instrument structuring ----------------

def p_instruments(cid, tier):
    c = base_case(cid, tier, cust("Courier", 38000, 3100, 3000, opened="2024-01-20"),
                  "instrument_structuring", "ESCALATE_L2", "escalate", "instrument_structuring")
    n = {"obvious": 9, "moderate": 7, "ambiguous": 5}[tier]
    # The funding lands first; the instrument purchases are what it buys.
    # The alert cites the whole chain - funding credit and purchases.
    c["ledger"].append(T("T90", "2026-10-02", "credit", 26000, "UNKNOWN SETTLEMENTS LLC", "Transfer in"))
    ids = ["T90"]
    for i in range(n):
        tid = f"T{i+1:02d}"; ids.append(tid)
        c["ledger"].append(T(tid, f"2026-10-{3 + (i % 10):02d}", "debit", rng.uniform(2400, 2980), "MONEY ORDER PURCHASE", "Money order purchase"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["counterparty_bucket"] = "1"
    c["expected"]["counterparties"] = [rec("MONEY ORDER PURCHASE", "instrument channel", False)]
    filler(c["ledger"], 2, salary=2600)
    return finalize(mess(c))


def b_instruments(cid, tier):
    c = base_case(cid, tier, cust("Property manager (40 units)", 210000, 17000, 16500, ctype="business", opened="2016-03-01", risk="medium"),
                  "instrument_structuring", "CLOSE_NO_ACTION", "dismiss", None)
    ids = []
    for i in range(5):
        tid = f"T{i+1:02d}"; ids.append(tid)
        c["ledger"].append(T(tid, f"2026-10-{4 + i * 4:02d}", "debit", rng.uniform(1800, 2900), "MONEY ORDER PURCHASE", "Money order - utility payments for units"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["documents"] = [{"type": "business_profile", "summary": "Property management company; several utility providers accept only money orders, purchases documented per unit in the management ledger."}]
    c["expected"]["counterparties"] = [rec("MONEY ORDER PURCHASE", "documented payment channel", True)]
    filler(c["ledger"], 2)
    return finalize(mess(c))


# ---------------- loan proceeds dissipation (PPP pattern) ----------------

def p_ppp(cid, tier):
    c = base_case(cid, tier, cust("Restaurant owner (no operating history)", 55000, 4500, 4400, ctype="business", opened="2026-02-01", risk="medium"),
                  "loan_proceeds_dissipation", "ESCALATE_L2", "escalate", "loan_proceeds_dissipation")
    loan = {"obvious": 180000, "moderate": 120000, "ambiguous": 64000}[tier]
    c["ledger"].append(T("T01", "2026-10-02", "credit", loan, "SBA PROGRAM LENDER", "Program loan disbursement"))
    ids = ["T01"]
    spends = [("LUXURY AUTO DEALER", 0.34), ("JEWELLERY STORE", 0.18), ("CRYPTO EXCHANGE ONRAMP", 0.30)] \
        if tier != "ambiguous" else [("LUXURY AUTO DEALER", 0.41), ("CRYPTO EXCHANGE ONRAMP", 0.33)]
    for i, (cp, share) in enumerate(spends):
        tid = f"T{i+2:02d}"; ids.append(tid)
        c["ledger"].append(T(tid, f"2026-10-{4 + i * 2:02d}", "debit", loan * share, cp, "Purchase"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["counterparty_bucket"] = "2-3"
    c["expected"]["counterparties"] = [rec("LUXURY AUTO DEALER", "non-business spend", False),
                                       rec("CRYPTO EXCHANGE ONRAMP", "non-business spend", False)]
    filler(c["ledger"], 1)
    return finalize(mess(c))


def b_ppp(cid, tier):
    c = base_case(cid, tier, cust("Bakery owner (established)", 390000, 32000, 30500, ctype="business", opened="2013-07-01", risk="medium"),
                  "loan_proceeds_dissipation", "CLOSE_NO_ACTION", "dismiss", None)
    c["ledger"].append(T("T01", "2026-10-02", "credit", 95000, "SBA PROGRAM LENDER", "Program loan disbursement"))
    c["ledger"].append(T("T02", "2026-10-06", "debit", 41000, "COMMERCIAL OVEN SUPPLIER", "Equipment purchase per loan purpose"))
    c["ledger"].append(T("T03", "2026-10-15", "debit", 22600, "PAYROLL PROCESSING", "Payroll"))
    c["ledger"].append(T("T04", "2026-10-29", "debit", 21900, "PAYROLL PROCESSING", "Payroll"))
    c["alerts"][0]["alerted_txn_ids"] = ["T01"]
    c["documents"] = [{"type": "contract", "summary": "Loan agreement and equipment invoices on file; disbursements match the stated purpose (equipment + payroll)."}]
    c["expected"]["counterparties"] = [rec("COMMERCIAL OVEN SUPPLIER", "documented supplier", True),
                                       rec("SBA PROGRAM LENDER", "program lender", True)]
    filler(c["ledger"], 2)
    return finalize(mess(c))


# ---------------- transshipment intermediary ----------------

def p_transship(cid, tier):
    c = base_case(cid, tier, cust("Electronics wholesaler", 130000, 10600, 10300, ctype="business", opened="2024-06-01", risk="medium"),
                  "transshipment_intermediary", "ESCALATE_L2", "escalate", "transshipment_intermediary")
    n = {"obvious": 4, "moderate": 3, "ambiguous": 2}[tier]
    ids, tot = [], 0.0
    for i in range(n):
        amt = rng.uniform(19000, 34000); tot += amt
        tid = f"C{i+1:02d}"; ids.append(tid)
        c["ledger"].append(T(tid, f"2026-10-{3 + i * 5:02d}", "credit", amt, "DOMESTIC RETAIL BUYER", "Payment for electronics order"))
    pays = []
    for i in range(n):
        tid = f"T{i+1:02d}"; pays.append(tid)
        c["ledger"].append(T(tid, f"2026-10-{6 + i * 5:02d}", "debit", tot / n * 0.99, "CAUCASUS LOGISTICS FZE", "Textiles and garments - invoice"))
    c["alerts"][0]["alerted_txn_ids"] = ids + pays
    c["counterparty_bucket"] = "2-3"
    c["expected"]["counterparties"] = [rec("CAUCASUS LOGISTICS FZE", "third-country intermediary, goods mismatch", False)]
    filler(c["ledger"], 2)
    return finalize(mess(c))


def b_transship(cid, tier):
    c = base_case(cid, tier, cust("Electronics wholesaler (established)", 980000, 80000, 77500, ctype="business", opened="2014-02-01", risk="medium"),
                  "transshipment_intermediary", "CLOSE_NO_ACTION", "dismiss", None)
    ids = []
    for i in range(2):
        amt = rng.uniform(22000, 31000)
        tid = f"T{i+1:02d}"; ids.append(tid)
        c["ledger"].append(T(tid, f"2026-10-{8 + i * 7:02d}", "debit", amt, "REGIONAL DISTRIBUTION HUB", "Electronics consignment per distribution agreement"))
    c["ledger"].append(T("C01", "2026-10-05", "credit", 54000, "DOMESTIC RETAIL BUYER", "Payment for electronics order"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["documents"] = [{"type": "contract", "summary": "Distribution agreement on file; the intermediary is the manufacturer's regional hub and goods descriptions match the trade."}]
    c["expected"]["counterparties"] = [rec("REGIONAL DISTRIBUTION HUB", "documented distributor", True),
                                       rec("DOMESTIC RETAIL BUYER", "documented customer", True)]
    filler(c["ledger"], 2)
    return finalize(mess(c))


PLAN = [
    (p_cuckoo, b_cuckoo), (p_loanback, b_loanback), (p_hawala, cover_hawala),
    (p_mixer, cover_mixer), (p_overpay, b_overpay), (p_kiting, b_kiting),
    (p_instruments, b_instruments), (p_ppp, b_ppp), (p_transship, b_transship),
]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    n = 400
    for mal, ben in PLAN:
        for tier in TIERS:
            n += 1
            case = mal(f"CASE-V{n}", tier)
            (OUT / f"{case['case_id']}.json").write_text(json.dumps(case, indent=2))
        n += 1
        case = ben(f"CASE-V{n}", "moderate")
        (OUT / f"{case['case_id']}.json").write_text(json.dumps(case, indent=2))
    print(f"generated {n - 400} v4 cases")


if __name__ == "__main__":
    main()
