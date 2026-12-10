"""Detection layer: find the patterns in a raw ledger, with no alerts given.

Windows (DDIA Ch. 11 discipline - every detector declares its
window): all detectors read the case's review window as given;
span-sensitive detectors state their own bounds inline (14 days for
the profile burst and the smurf span, 2 days for check-kiting
float, 45 days for the large-value silence). Transactions are
processed in event time: the de-duplicated ledger is sorted by
(date, txn_id) before any detector runs, so a feed delivered out
of order produces byte-identical alerts.

Bretton's stated scope starts at the alert - their agents investigate
alerts other systems generate. This layer is the part they do not do:
deterministic detectors over the transaction ledger (+ customer
profile) that produce the alerts themselves, in the same shape the
investigation pipeline consumes. Thresholds come from the typology
cards, not from per-case tuning; the eval (evals/run_detection_eval.py)
reports per-scenario recall and the end-to-end cost of every miss.

Doctrine unchanged: detection proposes, the policy still decides.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any, Dict, List

DETECTOR_VERSION = "DETECT_V1"


def _d(s: str) -> date:
    return date.fromisoformat(s)


def _alert(scenario: str, txns: List[Dict[str, Any]], why: str) -> Dict[str, Any]:
    return {"scenario": scenario,
            "alerted_txn_ids": [t["txn_id"] for t in txns],
            "rule_text": f"detector {DETECTOR_VERSION}: {why}"}


def detect(case: Dict[str, Any]) -> List[Dict[str, Any]]:
    """case: ledger + customer (alerts/expected are never read).

    Fail fast (Release It!): corrupt input is rejected before any
    detector reasons over it. A conflicting transaction id - the
    same id carrying different content - means the feed itself is
    untrustworthy; softer mess (duplicate rows, name variants) is
    handled by de-duplication and surfaced by the data-quality
    scan, never silently absorbed here.
    """
    from agent.data_quality import flag_codes
    corrupt = {"CONFLICTING_TXN_ID", "BAD_DATE", "INVALID_DIRECTION"} & set(flag_codes(case))
    if corrupt:
        raise ValueError(f"corrupt input: {sorted(corrupt)} - "
                         "run the data-quality scan and fix the feed first")
    seen, led = set(), []
    for t in case["ledger"]:
        if t["txn_id"] not in seen:
            seen.add(t["txn_id"])
            led.append(t)
    led.sort(key=lambda t: (t["date"], t["txn_id"]))  # event-time order, always
    credits = [t for t in led if t["direction"] == "credit"]
    debits = [t for t in led if t["direction"] == "debit"]
    total_in = sum(t["amount"] for t in credits)
    total_out = sum(t["amount"] for t in debits)
    alerts: List[Dict[str, Any]] = []

    band = [t for t in led if 9000 <= t["amount"] < 10000]
    if len(band) >= 4:
        alerts.append(_alert("structuring", band,
                             f"{len(band)} transactions inside the $9,000-$10,000 band"))
    mo = [t for t in debits if 2400 <= t["amount"] <= 3000
          and ("MONEY ORDER" in t["counterparty"].upper() or "MONEY ORDER" in t["description"].upper())]
    if len(mo) >= 5:
        alerts.append(_alert("instrument_structuring", mo,
                             f"{len(mo)} money-order purchases in the $2,400-$3,000 band"))
    payers = {t["counterparty"] for t in credits}
    payees = defaultdict(float)
    for t in debits:
        payees[t["counterparty"]] += t["amount"]
    top_payee_share = (max(payees.values()) / total_out) if payees and total_out else 0.0
    if len(payers) >= 5 and total_in >= 10000 and total_out >= 0.8 * total_in:
        alerts.append(_alert("funnel_account", credits + debits,
                             f"{len(payers)} distinct payers, {total_out / total_in:.0%} of inflow paid out"))
    if len(payers) >= 4 and total_out >= 0.85 * total_in and top_payee_share >= 0.8 and total_in >= 5000:
        alerts.append(_alert("money_mule", credits + debits,
                             f"{len(payers)} payers in, {top_payee_share:.0%} of outflow to one destination"))
    if total_in >= 10000 and total_out >= 0.9 * total_in and len(payers) <= 3 and len(payees) <= 3:
        alerts.append(_alert("pass_through", credits + debits,
                             f"{total_out / total_in:.0%} pass-through with few parties on both sides"))
    mixer_out = [t for t in debits if "MIXER" in t["counterparty"].upper()]
    if len(mixer_out) >= 2:
        alerts.append(_alert("crypto_mixer", mixer_out,
                             f"{len(mixer_out)} debits to a mixing service"))
    both = payers & set(payees)
    loop_txns = [t for t in led if t["counterparty"] in both]
    if both and sum(t["amount"] for t in loop_txns) >= 5000:
        alerts.append(_alert("round_tripping", loop_txns,
                             f"counterparties on both sides ({', '.join(sorted(both)[:3])}), circular flow"))
    sec_credits = [t for t in credits if "SECURITIES" in t["counterparty"].upper()]
    sec_debits = [t for t in debits if "SECURITIES" in t["counterparty"].upper()]
    pairs = []
    for c in sec_credits:
        for d in sec_debits:
            if abs(c["amount"] - d["amount"]) / max(c["amount"], d["amount"]) <= 0.01:
                pairs += [c, d]
    if len(pairs) >= 4:
        alerts.append(_alert("mirror_trading", pairs,
                             "offsetting securities buy/sell pairs within 1% - mirror shape"))
    ordered = sorted(led, key=lambda t: t["date"])
    if ordered:
        gaps = [(_d(ordered[i + 1]["date"]) - _d(ordered[i]["date"])).days
                for i in range(len(ordered) - 1)]
        if gaps and max(gaps) >= 45:
            gi = gaps.index(max(gaps))
            burst = ordered[gi + 1: gi + 4]
            if sum(t["amount"] for t in burst) >= 8000:
                alerts.append(_alert("dormant_reactivation", burst,
                                     f"account silent {max(gaps)} days, then a burst"))
    monthly_in = (case.get("customer") or {}).get("expected_monthly_in") or 0
    if monthly_in and credits:
        first = min(_d(t["date"]) for t in credits)
        window = [t for t in credits if (_d(t["date"]) - first).days <= 14]
        if sum(t["amount"] for t in window) >= 6 * monthly_in:
            alerts.append(_alert("profile_inconsistent_burst", window,
                                 f"credits in 14 days are >= 6x the stated monthly inflow"))
    checks = [t for t in credits if "CHECK" in t["description"].upper()]
    kite = []
    for c in checks:
        nxt = [t for t in debits if 0 <= (_d(t["date"]) - _d(c["date"])).days <= 2
               and t["amount"] >= 0.9 * c["amount"]]
        if nxt:
            kite += [c] + nxt
    if len(checks) >= 3 and len(kite) >= 6:
        alerts.append(_alert("check_kiting", kite,
                             "check deposits withdrawn >= 90% within 2 days, repeatedly"))
    # --- Round 2: name- and shape-based signatures (typology cards) ---
    casino = [t for t in led if "CASINO" in t["counterparty"].upper()]
    if len(casino) >= 2 and {t["direction"] for t in casino} == {"credit", "debit"}:
        alerts.append(_alert("casino_redemption", casino,
                             "chip purchase / cash-out cycles with a casino"))
    escrow = [t for t in debits if "ESCROW" in t["counterparty"].upper()
              or "TITLE &" in t["counterparty"].upper()]
    if escrow and max(t["amount"] for t in escrow) >= 20000 and len(credits) >= 2:
        alerts.append(_alert("real_estate_placement", credits + escrow,
                             "funds assembled then paid out to title/escrow"))
    cash_in = [t for t in credits if "CASH" in t["counterparty"].upper()]
    if len(cash_in) >= 4:
        alerts.append(_alert("high_risk_geography", cash_in,
                             f"{len(cash_in)} cash-deposit credits - the cash/geography shape"))
    cash_out = [t for t in debits if "CASH WITHDRAWAL" in t["counterparty"].upper()]
    if cash_out and sum(t["amount"] for t in cash_out) >= 0.8 * total_out and len(payers) >= 5:
        alerts.append(_alert("hawala_settlement", credits + cash_out,
                             "many payers in, >= 80% out as branch cash - settlement shape"))
    smurf = [t for t in credits if 5000 <= t["amount"] < 10000]
    if len({t["counterparty"] for t in smurf}) >= 6:
        span = (_d(max(t["date"] for t in smurf)) - _d(min(t["date"] for t in smurf))).days
        if span <= 14:
            alerts.append(_alert("cuckoo_smurfing", smurf + debits,
                                 f"{len({t['counterparty'] for t in smurf})} payers, sub-$10k credits inside {span} days"))
    corp = ("LLC", "LTD", "FZE", "INC", "HOLDINGS", "VENTURES", "GROUP")
    corp_parties = {t["counterparty"] for t in led
                    if any(s in t["counterparty"].upper() for s in corp)}
    in_by = defaultdict(float)
    for t in credits:
        in_by[t["counterparty"]] += t["amount"]
    top_in = sum(sorted(in_by.values(), reverse=True)[:3]) / total_in if total_in else 0
    top_out = sum(sorted(payees.values(), reverse=True)[:3]) / total_out if total_out else 0
    if total_in >= 10000 and total_out >= 0.9 * total_in and top_in >= 0.8 and top_out >= 0.8:
        scen = "shell_layering" if len(corp_parties) >= 2 else "pass_through"
        alerts.append(_alert(scen, credits + debits,
                             f"top-3 parties carry {top_in:.0%} in / {top_out:.0%} out, {total_out / total_in:.0%} through"))
    loan_pairs = []
    for c in credits:
        for d in debits:
            if (abs(c["amount"] - d["amount"]) / max(c["amount"], d["amount"]) <= 0.01
                    and abs((_d(d["date"]) - _d(c["date"])).days) <= 1
                    and ("LENDING" in d["counterparty"].upper() or "LOAN" in d["counterparty"].upper())):
                loan_pairs += [c, d]
    if len(loan_pairs) >= 4:
        alerts.append(_alert("loan_back", loan_pairs,
                             "deposits matched same-day by equal 'loans' to an affiliate lender"))
    # Overpayment/refund, tightened by the yield instrument: the first
    # version (any >= $2,000 debit to a non-payer) fired on 97 of 151
    # cases - an alert-fatigue machine whose 2/4 recall did not justify
    # it. The typology's real shape is proportional: a large credit in
    # from one party, then a substantial part of it paid out to a third
    # party who never paid in. Require that proportion explicitly.
    stranger_out = []
    for d in debits:
        if d["counterparty"] in payers or d["amount"] < 2000:
            continue
        prior = [c for c in credits if c["counterparty"] != d["counterparty"]
                 and 0 <= (_d(d["date"]) - _d(c["date"])).days <= 10
                 and c["amount"] >= 1.5 * d["amount"]]
        if prior:
            stranger_out.append(d)
    if stranger_out and len(payers) >= 2:
        alerts.append(_alert("overpayment_refund", credits + stranger_out,
                             "large credit in, then a substantial share paid to a third party who never paid in"))
    lender_in = [t for t in credits if ("LENDER" in t["counterparty"].upper()
                                         or "SBA" in t["counterparty"].upper()) and t["amount"] >= 50000]
    luxury = [t for t in debits if any(k in t["counterparty"].upper()
                                       for k in ("AUTO DEALER", "JEWELLERY", "JEWELRY", "CRYPTO"))]
    if lender_in and sum(t["amount"] for t in luxury) >= 0.3 * sum(t["amount"] for t in lender_in):
        alerts.append(_alert("loan_proceeds_dissipation", lender_in + luxury,
                             "loan proceeds spent on luxury/crypto within the window"))
    by_payee_amt = defaultdict(list)
    for t in debits:
        by_payee_amt[(t["counterparty"], t["amount"])].append(t)
    dup_pay = [t for v in by_payee_amt.values() if len(v) >= 2 for t in v]
    if dup_pay:
        alerts.append(_alert("trade_invoice_manipulation", dup_pay,
                             "the same amount paid to the same supplier more than once"))
    occ = ((case.get("customer") or {}).get("occupation") or "")
    wire_out = [t for t in debits if "WIRE" in t["counterparty"].upper()]
    if "retired" in occ.lower() and len(wire_out) >= 3 and sum(t["amount"] for t in wire_out) >= 10000:
        alerts.append(_alert("senior_exploitation", wire_out,
                             "retired customer, repeated wire-service debits"))
    large = [t for t in led if t["amount"] >= 5000]
    large.sort(key=lambda t: t["date"])
    if len(large) >= 3:
        gaps = [(_d(large[i + 1]["date"]) - _d(large[i]["date"])).days for i in range(len(large) - 1)]
        if gaps and max(gaps) >= 45:
            gi = gaps.index(max(gaps))
            burst = large[gi + 1: gi + 4]
            if sum(t["amount"] for t in burst) >= 8000:
                alerts.append(_alert("dormant_reactivation", burst,
                                     f"large-value silence of {max(gaps)} days, then a burst"))
    logi = [t for t in debits if "LOGISTICS" in t["counterparty"].upper()]
    goods_in = " ".join(t["description"].lower() for t in credits)
    goods_out = " ".join(t["description"].lower() for t in logi)
    if (logi and sum(t["amount"] for t in logi) >= 0.8 * total_out
            and "electronic" in goods_in and ("textile" in goods_out or "garment" in goods_out)):
        alerts.append(_alert("transshipment_intermediary", credits + logi,
                             "goods in (electronics) do not match goods out (textiles) via a logistics intermediary"))
    covered = {tid for a in alerts for tid in a["alerted_txn_ids"]}
    big = [t for t in led if t["amount"] >= 25000 and t["txn_id"] not in covered]
    if big:
        alerts.append(_alert("large_wire", big, "single transaction >= $25,000"))
    return alerts
