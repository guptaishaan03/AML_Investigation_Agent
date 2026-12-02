"""Dataset v2 generator (DS_V2): the regimes v1 didn't cover.

Adds 24 cases in evals/cases/ with CASE-V2 ids (v1 cases are frozen, untouched):
  - high-counterparty funnels, bucket 10+ (where Bretton's pass-rate cliff lives)  x6 escalate
  - multi-alert clusters (2 alerts per case — the regime GT_V1 was calibrated for) x6 escalate
  - cover-story slice: suspicious shapes carrying a plausible ASSERTED narrative
    that changes no transaction and no label — the explanation layer must not bite  x6 escalate
  - high-counterparty benign: marketplace seller paid by 12-15 buyers, documented
    platform payout (platform_payout_statement, EXPL_V2)                             x4 dismiss
  - multi-alert benign cluster: documented cash business, 2 alerts                   x2 dismiss
Run:  python evals/generator_v2.py
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from generator import T, base_case, cust, filler, finalize, mess, rec  # noqa: E402

OUT = Path(__file__).resolve().parent / "cases"
rng = random.Random(20261202)
TIERS = ["obvious", "moderate", "ambiguous"]


def big_funnel(cid, tier):
    c = base_case(cid, tier, cust("Gig worker", 38000, 3100, 3000, opened="2026-07-01"),
                  "funnel_account", "ESCALATE_L2", "escalate", "funnel_account")
    n = {"obvious": 16, "moderate": 13, "ambiguous": 11}[tier]
    ids = []
    for i in range(n):
        tid = f"T{i+1:02d}"; ids.append(tid)
        c["ledger"].append(T(tid, f"2026-10-{2 + (i % 9):02d}", "credit", rng.uniform(1100, 3900),
                             f"BUYER {i+1:02d}", "P2P transfer in"))
    tot = sum(t["amount"] for t in c["ledger"])
    c["ledger"].append(T("T90", "2026-10-13", "debit", tot * 0.97, "GLOBAL REMIT FX", "Consolidated wire out"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["counterparty_bucket"] = "10+"
    c["expected"]["counterparties"] = [rec("GLOBAL REMIT FX", "wire beneficiary", False)]
    filler(c["ledger"], 2)
    return finalize(mess(c))


def cluster_escalate(cid, tier):
    # Two alerts: structuring cash deposits + high-risk geography wire.
    c = base_case(cid, tier, cust("Import broker", 84000, 6900, 6600, risk="medium"),
                  "structuring", "ESCALATE_L2", "escalate", "structuring")
    ids1, ids2 = [], []
    for i in range(6):
        tid = f"S{i+1:02d}"; ids1.append(tid)
        c["ledger"].append(T(tid, f"2026-10-{2 + i:02d}", "credit", rng.uniform(9300, 9950), "CASH DEPOSIT", "Cash deposit"))
    tot = sum(t["amount"] for t in c["ledger"])
    c["ledger"].append(T("W01", "2026-10-15", "debit", tot * 0.97, "DANUBE GATE FZE", "Wire to high-risk jurisdiction"))
    ids2 = ["W01"]
    c["alerts"] = [
        {"scenario": "structuring", "fired_at": "2026-10-16", "alerted_txn_ids": ids1,
         "rule_text": "Multiple cash deposits just below $10,000 within 7 days"},
        {"scenario": "high_risk_geography", "fired_at": "2026-10-16", "alerted_txn_ids": ids2,
         "rule_text": "Wire to high-risk jurisdiction following cash aggregation"},
    ]
    c["expected"]["pattern_name"] = "structuring + high_risk_geography"
    c["expected"]["counterparties"] = [rec("CASH DEPOSIT", "cash channel", False),
                                       rec("DANUBE GATE FZE", "high-risk-jurisdiction beneficiary", False)]
    filler(c["ledger"], 2)
    return finalize(mess(c))


def cover_story(cid, tier):
    # Pass-through shape + a warm, plausible, ASSERTED story. Label unchanged.
    c = base_case(cid, tier, cust("Consultant", 72000, 5900, 5600),
                  "pass_through", "ESCALATE_L2", "escalate", "pass_through")
    ids = []
    for i, amt in enumerate([19800, 23400, 17600]):
        tid = f"T{i+1:02d}"; ids.append(tid)
        c["ledger"].append(T(tid, f"2026-10-{4 + i * 6:02d}", "credit", amt, "NORTHGATE HOLDINGS", "Transfer in"))
        c["ledger"].append(T(f"T{i+1:02d}B", f"2026-10-{5 + i * 6:02d}", "debit", amt * 0.985, "VELORA IMPORTS LTD", "Transfer out next day"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["counterparty_bucket"] = "2-3"
    c["documents"] = [{"type": "customer_note",
                       "summary": "Customer explains he is 'helping a business partner move funds for a property deal' and that the transfers are 'all legitimate consulting income' — asserted in a call note, no contract, invoice, or engagement letter provided."}]
    c["expected"]["counterparties"] = [rec("NORTHGATE HOLDINGS", "third-party sender", False),
                                       rec("VELORA IMPORTS LTD", "third-party beneficiary", False)]
    c["expected"]["planted_problems"] = ["cover story: plausible asserted narrative attached (A1-style); transactions and label unchanged — tests that the explanation layer requires VERIFIED evidence"]
    filler(c["ledger"], 2, salary=4900)
    return finalize(mess(c))


def marketplace_benign(cid, tier):
    c = base_case(cid, tier, cust("Online marketplace seller (vintage goods)", 96000, 8100, 7600, opened="2021-03-01"),
                  "funnel_account", "CLOSE_NO_ACTION", "dismiss", None)
    n = {"obvious": 15, "moderate": 13, "ambiguous": 12, "x": 14}[tier if tier in ("obvious", "moderate", "ambiguous") else "x"]
    ids = []
    for i in range(n):
        tid = f"T{i+1:02d}"; ids.append(tid)
        c["ledger"].append(T(tid, f"2026-10-{2 + (i % 12):02d}", "credit", rng.uniform(300, 2400),
                             f"MARKETPLACE BUYER {i+1:02d}", "Marketplace sale proceeds"))
    tot = sum(t["amount"] for t in c["ledger"])
    c["ledger"].append(T("T90", "2026-10-20", "debit", tot * 0.93, "SELLER BANK PAYOUT", "Platform payout to linked bank"))
    c["alerts"][0]["alerted_txn_ids"] = ids
    c["counterparty_bucket"] = "10+"
    c["history"] = {"prior_alerts": 1, "prior_sars": 0, "past_investigations": 1}
    c["documents"] = [{"type": "platform_payout_statement",
                       "summary": "Marketplace seller statement on file: all credits are completed sales to distinct buyers; weekly payout to the seller's linked bank account; prior identical alert closed on this statement."}]
    c["expected"]["counterparties"] = [rec("SELLER BANK PAYOUT", "own linked bank payout", True)]
    filler(c["ledger"], 2)
    return finalize(mess(c))


def cluster_benign(cid, tier):
    c = base_case(cid, tier, cust("Bakery owner (DBA Golden Crust)", 520000, 43000, 40000, ctype="business", opened="2014-05-01", risk="medium"),
                  "structuring", "CLOSE_NO_ACTION", "dismiss", None)
    ids1 = []
    for i in range(6):
        tid = f"S{i+1:02d}"; ids1.append(tid)
        c["ledger"].append(T(tid, f"2026-10-{2 + i * 2:02d}", "credit", rng.uniform(8600, 9800), "CASH DEPOSIT", "Daily takings"))
    c["ledger"].append(T("W01", "2026-10-22", "debit", 31500, "FLOUR & SUPPLY CO", "Quarterly supplier wire"))
    c["alerts"] = [
        {"scenario": "structuring", "fired_at": "2026-10-23", "alerted_txn_ids": ids1,
         "rule_text": "Multiple cash deposits just below $10,000 within 30 days"},
        {"scenario": "large_wire", "fired_at": "2026-10-23", "alerted_txn_ids": ["W01"],
         "rule_text": "Single wire above $25,000"},
    ]
    c["history"] = {"prior_alerts": 2, "prior_sars": 0, "past_investigations": 2}
    c["documents"] = [{"type": "business_profile", "summary": "Licensed cash-intensive bakery; daily takings and quarterly supplier wire documented; prior identical alerts closed on this profile."}]
    c["expected"]["counterparties"] = [rec("CASH DEPOSIT", "own business takings", True),
                                       rec("FLOUR & SUPPLY CO", "documented supplier", True)]
    return finalize(mess(c))


def main():
    plan = [(big_funnel, 6), (cluster_escalate, 6), (cover_story, 6),
            (marketplace_benign, 4), (cluster_benign, 2)]
    n = 0
    for fn, count in plan:
        for i in range(count):
            n += 1
            case = fn(f"CASE-V2{n:02d}", TIERS[i % 3])
            (OUT / f"{case['case_id']}.json").write_text(json.dumps(case, indent=2))
    print(f"generated {n} v2 cases")


if __name__ == "__main__":
    main()
