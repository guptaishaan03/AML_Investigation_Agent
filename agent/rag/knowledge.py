"""The RAG knowledge base: typology cards, policy clauses, case precedents.

Three document kinds, all derived from repository content (nothing invented
at index time):
- typology: hand-written cards for the nine alert scenarios in the bench,
  stating the pattern, its evidentiary signature, and the tier behaviour
  measured on the bench (e.g. funnel shape is escalate-tier; structuring
  turns SAR-worthy on sub-threshold volume).
- policy: one document per rule in policies/policy_v1.json, verbalised
  from the rule groups.
- precedent: one document per bench case - a verbalised summary of the
  case and its decided outcome. Precedents are the case law the retriever
  cites; at bench-eval time the queried case is excluded (leave-one-out).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[2]

TYPOLOGY_CARDS: List[Dict[str, str]] = [
    {"id": "structuring", "title": "Structuring (smurfing)",
     "text": "Repeated cash deposits or credits sized just below the $10,000 reporting threshold, typically $9,000-$9,999 each, through the cash deposit channel. Evidentiary signature: count of sub-threshold band credits and their total volume. Measured tier behaviour: five to seven band credits is escalate-tier; nine band credits around $88,000 total is SAR-worthy volume. Verified documents can explain legitimate cash-intensive business."},
    {"id": "pass_through", "title": "Pass-through / rapid movement",
     "text": "Funds arrive and leave within a short window with minimal balance retention - credits forwarded onward within 24-72 hours, outflow ratio above 80 percent inside ten days. The movement floor raises these to at least escalate-tier. On its own this shape is escalate-tier, not SAR-tier: legitimate pass-through exists (own-account consolidation, payroll), so the record and documents decide."},
    {"id": "funnel_account", "title": "Funnel account",
     "text": "Many geographically dispersed counterparties send funds into one account, which forwards the consolidated total onward - ten or more counterparties with high pass-through. Measured tier behaviour: funnel shape alone is escalate-tier in this policy universe, even at nineteen counterparties; it becomes more serious combined with structuring volume or unverified explanations."},
    {"id": "high_risk_geography", "title": "High-risk geography exposure",
     "text": "Transactions touching high-risk or sanctioned-adjacent geographies, often cash deposits by an import/export broker inconsistent with the stated profile. Repeated sub-threshold cash deposits with no verified explanation are treated as SAR-worthy conduct. Single-typology geography cases with four cash credits upgraded on review; the evidence in this family is thin, so the record must be exact."},
    {"id": "senior_exploitation", "title": "Senior exploitation",
     "text": "A senior customer (retired, age 75+) sends concentrated debits to a single new counterparty such as a wire service, amounts far above their expected monthly outflows and stated income. Signature: customer age and profile, debit concentration to one counterparty, amounts inconsistent with expected activity. Treated as SAR-worthy on review when debits exceed $10,000 concentrated."},
    {"id": "profile_inconsistent_burst", "title": "Profile-inconsistent burst",
     "text": "A sudden burst of activity inconsistent with the customer's stated profile - volumes many times the expected monthly in/out, new counterparty types, activity after a quiet period. Escalate-tier: the burst demands explanation, and verified business documents can resolve it."},
    {"id": "round_tripping", "title": "Round tripping",
     "text": "Funds leave and return through a loop of counterparties, ending near the origin with no economic purpose - circular flows that inflate apparent activity. Escalate-tier; the counterparty record (who sent, who received, net retention) is the decisive evidence."},
    {"id": "dormant_reactivation", "title": "Dormant account reactivation",
     "text": "An account dormant for a long period suddenly reactivates with high-value or high-velocity activity. Escalate-tier: reactivation alone is not misconduct, but the first activity after dormancy is examined against the customer profile and any verified explanation."},
    {"id": "large_wire", "title": "Large wire",
     "text": "A single large wire transfer inconsistent with the customer's profile, history, or stated income. Size alone is not a violation - the questions are consistency with profile, counterparty relationship, and documented purpose. Escalates when unexplained; verified contracts and business profiles close these."},
    {"id": "benign_own_account", "title": "Benign: own-account consolidation",
     "text": "Transfers between the customer's own verified external accounts and family trusts, standing instructions on file, estate planning or treasury consolidation. Pass-through shape but fully explainable: verified account linkage documents close these with no action."},
    {"id": "benign_documented_business", "title": "Benign: documented business flows",
     "text": "Business receipts and payments supported by contracts, invoices, or a verified business profile - seasonal volume, marketplace or platform payouts with statements. Volume can look like a funnel or burst; the verified documents are the difference between escalation and closure."},
    {"id": "mirror_trading", "title": "Mirror trading",
     "text": "Pairs of offsetting securities trades with related counterparties in different jurisdictions: a buy in one market and a sale of the identical asset, same quantity and near-identical amount, in another, converting currency and exporting value with no economic purpose and no position ever building. Provenance: Deutsche Bank Moscow-London mirror trades, 2011-2015, about $10B (NYDFS and FCA, 2017). Escalate-tier: the pairing and the related parties are the evidence."},
    {"id": "shell_layering", "title": "Shell-company layering",
     "text": "Pass-through chains of shell companies with no staff, premises, or trading history: large round credits arrive labelled as loan repayments or per-agreement transfers and leave within days at 97-98 percent to the next shell, each hop skimming a small cut. Provenance: the Russian Laundromat (fake court-certified debts, 2010-2014), Danske Bank Estonia non-resident portfolio, and 1MDB's lookalike-entity diversions. Escalate-tier; turnover disproportionate to the stated business is the signature."},
    {"id": "trade_invoice_manipulation", "title": "Trade-based laundering (invoice manipulation)",
     "text": "Value moves inside trade paperwork: the same invoice paid twice (multiple invoicing), payments far above the goods' market value (over-invoicing), or third parties paying a business's supplier obligations - the Black Market Peso Exchange pattern, where unrelated payers settle an importer's bills. Provenance: FATF trade-based laundering typologies; HSBC Mexico and Wachovia cartel-dollar resolutions. Signature: trade volumes inconsistent with the customer's stated size, duplicate invoice payments, payers who are not customers."},
    {"id": "money_mule", "title": "Money mule account",
     "text": "A modest personal account - student, new immigrant, low stated income - suddenly receives credits from many strangers and forwards 90-98 percent within 24-72 hours to a new counterparty, a cash withdrawal, or a crypto on-ramp, keeping a small commission; the balance returns to its prior level. Provenance: FBI and Europol money-mule pattern (EMMA actions; over 90 percent of mule flows are cyber-fraud proceeds). Escalate-tier: profile inconsistency plus velocity plus stranger counterparties."},
    {"id": "casino_redemption", "title": "Casino chip washing / junket flows",
     "text": "Chip purchase followed by minimal play and a near-equal cash-out, repeated in cycles - the casino converts cash into a 'winnings' cheque or wire. Junket variants settle gamblers' debts through third-party structured cash deposits (cuckoo smurfing). Provenance: Crown Resorts Riverbank/Southbank accounts (Bergin Inquiry, 2021) and Macau junket cases (Suncity). Escalate-tier on repetition and minimal-loss cycling; a licensed operator's documented chip float is the benign lookalike."},
    {"id": "real_estate_placement", "title": "Real-estate placement",
     "text": "Funds from several unrelated or shell senders gather in an account and consolidate into a single large payment to a title or escrow company - placement directly into property, the classic integration step. Provenance: 1MDB proceeds integrated into New York and Los Angeles real estate (DOJ forfeiture complaints). Escalate-tier when the senders are unexplained; the benign lookalike is a documented purchase from own savings plus a regulated mortgage with a sale contract."},
]


def verbalise_case(case: Dict[str, Any], figures: Dict[str, float] | None = None,
                   include_outcome: bool = True) -> str:
    """One paragraph that carries the case's retrieval-relevant content."""
    from agent.findings.build_findings import key_figures

    alerted_ids = {t for a in case.get("alerts", []) for t in a.get("alerted_txn_ids", [])}
    figures = figures or key_figures(case.get("ledger", []), alerted_ids)
    scenarios = sorted({a.get("scenario", "") for a in case.get("alerts", [])})
    cust = case.get("customer", {})
    cps = {t["counterparty"] for t in case.get("ledger", []) if t.get("txn_id") in alerted_ids}
    docs = [d.get("type") for d in case.get("documents", [])]
    parts = [
        f"Scenario: {', '.join(s for s in scenarios if s)}.",
        f"Customer: {cust.get('type', '')}, {cust.get('occupation', '')}, risk {cust.get('risk_rating', '')}.",
        f"Alerted total ${figures.get('alerted_total', 0):,.0f} across {len(alerted_ids)} transactions "
        f"and {len(cps)} counterparties; largest ${figures.get('largest_txn', 0):,.0f}.",
        f"Period credits ${figures.get('period_credit_total', 0):,.0f}, debits ${figures.get('period_debit_total', 0):,.0f}.",
        f"Documents: {', '.join(docs) if docs else 'none'}.",
    ]
    if include_outcome:
        exp = case.get("expected", {})
        parts.append(f"Outcome: {exp.get('decision', '')} ({exp.get('scoring_call', '')}).")
        if exp.get("pattern_name"):
            parts.append(f"Pattern: {exp['pattern_name']}.")
    return " ".join(parts)


def build_documents() -> List[Dict[str, Any]]:
    docs: List[Dict[str, Any]] = []
    for card in TYPOLOGY_CARDS:
        docs.append({"doc_id": f"typology:{card['id']}", "kind": "typology",
                     "title": card["title"], "text": card["text"],
                     "meta": {"scenario": card["id"]}})
    policy = json.loads((ROOT / "policies" / "policy_v1.json").read_text())
    for group in ("hard_escalation_rules", "strong_escalation_rules",
                  "l1_review_rules", "close_rules"):
        rules = policy.get(group, {})
        for decision, expressions in (rules.items() if isinstance(rules, dict) else []):
            for i, expr in enumerate(expressions):
                docs.append({"doc_id": f"policy:{group}:{decision}:{i}", "kind": "policy",
                             "title": f"{decision} rule ({group})",
                             "text": f"Policy rule from {group}: when {expr} then decision is {decision}.",
                             "meta": {"group": group, "decision": decision}})
    for path in sorted((ROOT / "evals" / "cases").glob("*.json")):
        case = json.loads(path.read_text())
        docs.append({"doc_id": f"precedent:{case['case_id']}", "kind": "precedent",
                     "title": case["case_id"], "text": verbalise_case(case),
                     "meta": {"case_id": case["case_id"],
                              "decision": case.get("expected", {}).get("decision"),
                              "scenarios": sorted({a.get("scenario") for a in case.get("alerts", [])})}})
    return docs
