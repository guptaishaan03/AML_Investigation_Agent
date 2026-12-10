"""Input-distribution drift monitoring (Section 9; parked here
from Section 1).

Detection and decision quality are only meaningful while the input
distribution resembles the one the system was validated on. This
module watches the INPUT side - never the decisions - with the
credit-risk industry's standard instrument, the Population
Stability Index (PSI), computed per input feature:

  PSI < 0.10   stable
  0.10 - 0.25  watch
  PSI > 0.25   drift - investigate the upstream data first

Features are per-case input facts only (ledger shape, amounts,
counterparty spread, data-quality load). Nothing here reads alerts'
expected outcomes or decisions: drift in what the world sends is a
data-contract question before it is a model question, and the
runbook's first move on a drift alarm is to check the feed, not to
retune the rules.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List

from agent.data_quality import flag_codes

WATCH = 0.10
DRIFT = 0.25
_EPS = 1e-4


def case_features(case: Dict[str, Any]) -> Dict[str, float]:
    ledger = case.get("ledger", [])
    amounts = [float(t.get("amount", 0) or 0) for t in ledger]
    alerted = {tid for a in case.get("alerts", []) for tid in a.get("alerted_txn_ids", [])}
    credits = sum(1 for t in ledger if t.get("direction") == "credit")
    return {
        "txn_count": float(len(ledger)),
        "counterparty_count": float(len({t.get("counterparty") for t in ledger})),
        "mean_log_amount": (sum(math.log10(a) for a in amounts if a > 0) / len(amounts)) if amounts else 0.0,
        "credit_share": (credits / len(ledger)) if ledger else 0.0,
        "alerted_share": (len(alerted) / len(ledger)) if ledger else 0.0,
        "dq_flag_count": float(len(flag_codes(case))),
    }


def _buckets(values: List[float], edges: List[float]) -> List[float]:
    counts = [0] * (len(edges) + 1)
    for v in values:
        i = 0
        while i < len(edges) and v > edges[i]:
            i += 1
        counts[i] += 1
    total = max(len(values), 1)
    return [max(c / total, _EPS) for c in counts]


def _edges(baseline: List[float], n: int = 10) -> List[float]:
    s = sorted(baseline)
    if not s:
        return []
    return [s[min(len(s) - 1, (i + 1) * len(s) // n)] for i in range(n - 1)]


def psi(baseline: List[float], batch: List[float]) -> float:
    edges = _edges(baseline)
    b = _buckets(baseline, edges)
    q = _buckets(batch, edges)
    return sum((qi - bi) * math.log(qi / bi) for bi, qi in zip(b, q))


def assess(baseline_cases: List[Dict[str, Any]],
           batch_cases: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Per-feature PSI of a batch against the baseline population,
    with the industry verdicts. Returns the features over the drift
    line by name - an alarm that cannot name its feature is a cause
    alert, not a symptom alert, and this system alerts on symptoms."""
    base = [case_features(c) for c in baseline_cases]
    new = [case_features(c) for c in batch_cases]
    features: Dict[str, Dict[str, Any]] = {}
    drifted, watching = [], []
    for name in base[0]:
        value = psi([f[name] for f in base], [f[name] for f in new])
        verdict = "drift" if value > DRIFT else "watch" if value > WATCH else "stable"
        features[name] = {"psi": round(value, 4), "verdict": verdict}
        if verdict == "drift":
            drifted.append(name)
        elif verdict == "watch":
            watching.append(name)
    return {"features": features, "drifted": drifted, "watching": watching,
            "status": "drift" if drifted else "watch" if watching else "stable"}
