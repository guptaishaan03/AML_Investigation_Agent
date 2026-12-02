"""Shortcut audit (strategy rule 3): trivial baselines must NOT recover the label.

Baselines tried on the full case set:
  amount_band   - escalate iff any transaction amount in [9000, 10000) (structuring threshold sniff)
  amount_big    - escalate iff largest transaction >= 25000
  any_cash      - escalate iff any CASH DEPOSIT transaction exists
  total_volume  - escalate iff period credit total >= 40000
A baseline 'recovers much of the label' if its right-call rate >= 0.85.
Run:  python evals/shortcut_audit.py   (exit 1 if any baseline recovers the label)
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scorer import load_cases  # noqa: E402

CASES_DIR = Path(__file__).resolve().parent / "cases"


def dedup(ledger):
    seen, out = set(), []
    for t in ledger:
        if t["txn_id"] not in seen:
            seen.add(t["txn_id"])
            out.append(t)
    return out


BASELINES = {
    "amount_band": lambda led, kf: any(9000 <= t["amount"] < 10000 for t in led),
    "amount_big": lambda led, kf: kf["largest_txn"] >= 25000,
    "any_cash": lambda led, kf: any(t["counterparty"] == "CASH DEPOSIT" for t in led),
    "total_volume": lambda led, kf: kf["period_credit_total"] >= 40000,
}


def audit(cases):
    rows = {}
    for name, fn in BASELINES.items():
        right = 0
        for c in cases:
            led = dedup(c["ledger"])
            pred_esc = fn(led, c["expected"]["key_figures"])
            if pred_esc == (c["expected"]["scoring_call"] == "escalate"):
                right += 1
        rows[name] = round(right / len(cases), 4)
    return rows


if __name__ == "__main__":
    cases = load_cases(CASES_DIR)
    rows = audit(cases)
    for k, v in rows.items():
        flag = "  <-- RECOVERS THE LABEL, REGENERATE" if v >= 0.85 else ""
        print(f"{k:14s} right-call {v:.2%}{flag}")
    bad = [k for k, v in rows.items() if v >= 0.85]
    sys.exit(1 if bad else 0)
