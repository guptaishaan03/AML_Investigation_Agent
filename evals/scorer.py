"""Gate -> Call -> Record scorer for eval cases (docs/DATASET_STRATEGY.md).

A prediction for a case is a dict:
  {case_id, decision, counterparties: [{canonical_name, alerted_count, alerted_total}],
   totals: {alerted_total, period_credit_total, period_debit_total}}

Scoring (Bretton's three-stage verifier, simplified):
  GATE   - decision present and valid; every alert scenario judged (decision covers the case);
           submitted totals reconcile with expected key figures (amounts within 0.5%, counts exact).
  CALL   - decision vs expected.decision. Asymmetric: missed escalation -1, over-escalation -0.25.
           ESCALATE_L2 and SAR_REVIEW_L2 both count as "escalate"; CLOSE_NO_ACTION as "dismiss";
           L1_REVIEW counts as escalate-side (it keeps the case open) but is a wrong exact call
           unless expected is L1_REVIEW.
  RECORD - counterparty match on exact alerted count+total; record = 0.8*counterparty + 0.2*scenario
           (scenario credit = 1 when the exact decision matches, else 0).
  PASS   = gate ok AND exact call correct AND record >= 0.8.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

DECISIONS = {"CLOSE_NO_ACTION", "L1_REVIEW", "ESCALATE_L2", "SAR_REVIEW_L2"}
ESCALATE_SIDE = {"L1_REVIEW", "ESCALATE_L2", "SAR_REVIEW_L2"}
AMOUNT_TOL = 0.005  # 0.5%


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= max(1.0, abs(b) * AMOUNT_TOL)


def score_case(case: Dict[str, Any], pred: Dict[str, Any]) -> Dict[str, Any]:
    exp = case["expected"]
    out: Dict[str, Any] = {"case_id": case["case_id"], "gate_ok": False,
                           "call": None, "call_score": 0.0, "record": 0.0, "pass": False,
                           "problems": []}
    # GATE
    dec = pred.get("decision")
    if dec not in DECISIONS:
        out["problems"].append(f"invalid or missing decision: {dec!r}")
        return out
    totals = pred.get("totals") or {}
    kf = exp["key_figures"]
    for k in ("alerted_total", "period_credit_total", "period_debit_total"):
        if k not in totals or not _close(float(totals[k]), float(kf[k])):
            out["problems"].append(f"total mismatch {k}: submitted {totals.get(k)} vs expected {kf[k]}")
    if out["problems"]:
        return out
    out["gate_ok"] = True
    # CALL
    exact = dec == exp["decision"]
    pred_esc = dec in ESCALATE_SIDE
    exp_esc = exp["scoring_call"] == "escalate"
    if exact:
        out["call"], out["call_score"] = "correct", 1.0
    elif exp_esc and not pred_esc:
        out["call"], out["call_score"] = "missed_escalation", -1.0
    elif pred_esc and not exp_esc:
        out["call"], out["call_score"] = "over_escalation", -0.25
    else:
        out["call"], out["call_score"] = "wrong_level", 0.0
    # RECORD
    exp_cp = {c["canonical_name"]: c for c in exp["counterparties"]}
    pred_cp = {c["canonical_name"]: c for c in (pred.get("counterparties") or [])}
    matched_weight = 0.0
    total_weight = 0.0
    for name, e in exp_cp.items():
        w = max(1.0, float(e["alerted_total"]))
        total_weight += w
        p = pred_cp.get(name)
        if p and int(p["alerted_count"]) == int(e["alerted_count"]) and _close(float(p["alerted_total"]), float(e["alerted_total"])):
            matched_weight += w
    cp_score = matched_weight / total_weight if total_weight else 1.0
    out["record"] = round(0.8 * cp_score + 0.2 * (1.0 if exact else 0.0), 4)
    out["pass"] = bool(exact and out["record"] >= 0.8)
    return out


def score_all(cases: List[Dict[str, Any]], preds: List[Dict[str, Any]]) -> Dict[str, Any]:
    by_id = {p["case_id"]: p for p in preds}
    results = [score_case(c, by_id.get(c["case_id"], {})) for c in cases]
    n = len(results) or 1
    missed = sum(1 for r in results if r["call"] == "missed_escalation")
    over = sum(1 for r in results if r["call"] == "over_escalation")
    benign = [r for r, c in zip(results, cases) if c["expected"]["scoring_call"] == "dismiss"]
    spec = (sum(1 for r in benign if r["call"] == "correct") / len(benign)) if benign else 1.0
    return {
        "n_cases": len(results),
        "gate_pass_rate": round(sum(r["gate_ok"] for r in results) / n, 4),
        "right_call_rate": round(sum(r["call"] == "correct" for r in results) / n, 4),
        "record_pass_rate": round(sum(r["pass"] for r in results) / n, 4),
        "mean_call_score": round(sum(r["call_score"] for r in results) / n, 4),
        "missed_escalations": missed,
        "over_escalations": over,
        "specificity_on_benign": round(spec, 4),
        "specificity_gate_ok": spec >= 0.9,
        "per_case": results,
    }


def load_cases(cases_dir: Path) -> List[Dict[str, Any]]:
    return [json.loads(p.read_text()) for p in sorted(Path(cases_dir).glob("*.json"))]


def perfect_predictions(cases: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Predictions copied from expected values — the ceiling any real agent is measured against."""
    preds = []
    for c in cases:
        e = c["expected"]
        preds.append({
            "case_id": c["case_id"],
            "decision": e["decision"],
            "counterparties": [{"canonical_name": x["canonical_name"],
                                "alerted_count": x["alerted_count"],
                                "alerted_total": x["alerted_total"]} for x in e["counterparties"]],
            "totals": dict(e["key_figures"]),
        })
    return preds


def dumb_predictions(cases: List[Dict[str, Any]], decision: str) -> List[Dict[str, Any]]:
    """Escalate-everything / dismiss-everything baselines. Both must fail the gates."""
    return [{"case_id": c["case_id"], "decision": decision,
             "counterparties": [], "totals": dict(c["expected"]["key_figures"])} for c in cases]
