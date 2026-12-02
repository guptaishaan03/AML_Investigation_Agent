"""Evaluator-lite (improvement Chunk 7): deterministic checks on the LLM's justification.

Bretton's Evaluator layer, minus the LLM judge. The LLM writes the narrative;
these checks verify it against the computed record — no model opinion involved:

  format        — all four required keys present and non-empty
                  (case_summary, risk_assessment_summary,
                   policy_alignment_explanation, recommended_action_rationale)
  groundedness  — every number in the text must match a computed value
                  (key figures, counterparty counts/totals, policy signals);
                  a number that matches nothing is an invented number.
                  Sentence-level: a number in a sentence naming a counterparty
                  must match THAT counterparty's figures or the global figures.
  completeness  — the text states the decision and cites at least one
                  policy reason (a reason string or its metric/value)
  trajectory    — the required next actions from the policy output are
                  reflected in the rationale

Returns per-check booleans plus the specific failures, so a failing
justification is debuggable, not just scored.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Set

REQUIRED_KEYS = ["case_summary", "risk_assessment_summary",
                 "policy_alignment_explanation", "recommended_action_rationale"]
NUM_RE = re.compile(r"\$?\d[\d,]*\.?\d*%?")
TOL = 0.005


def _numbers(text: str) -> List[float]:
    out = []
    for m in NUM_RE.finditer(text):
        raw = m.group(0).replace("$", "").replace(",", "").rstrip("%")
        try:
            out.append(float(raw))
        except ValueError:
            pass
    return out


def _matches(value: float, allowed: Set[float]) -> bool:
    return any(abs(value - a) <= max(1.0, abs(a) * TOL) for a in allowed)


def _global_allowed(findings: Dict[str, Any], key_figures: Dict[str, float],
                    policy: Dict[str, Any]) -> Set[float]:
    allowed: Set[float] = set()
    for v in key_figures.values():
        allowed.add(float(v))
    for r in findings.get("counterparties", []):
        for k in ("alerted_count", "alerted_total", "full_count", "full_total"):
            allowed.add(float(r[k]))
    for v in (policy.get("debug_signals") or {}).values():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            allowed.add(float(v))
    if isinstance(policy.get("confidence"), (int, float)):
        allowed.add(float(policy["confidence"]))
        allowed.add(float(policy["confidence"]) * 100)  # stated as a percentage
    allowed |= {0.0, 1.0, 100.0}  # trivially grounded
    return allowed


def evaluate_justification(justification: Dict[str, Any], findings: Dict[str, Any],
                           key_figures: Dict[str, float], policy: Dict[str, Any]) -> Dict[str, Any]:
    checks: Dict[str, bool] = {}
    failures: List[str] = []

    # format
    fmt_ok = isinstance(justification, dict) and all(
        isinstance(justification.get(k), str) and justification[k].strip() for k in REQUIRED_KEYS)
    checks["format"] = fmt_ok
    if not fmt_ok:
        failures.append("missing or empty justification keys")
        return {"checks": checks, "passed": False, "failures": failures}
    text = "\n".join(justification[k] for k in REQUIRED_KEYS)

    # groundedness — global, then per-counterparty sentences
    allowed = _global_allowed(findings, key_figures, policy)
    invented = [n for n in _numbers(text) if not _matches(n, allowed)]
    checks["groundedness_numbers"] = not invented
    if invented:
        failures.append(f"invented numbers (match no computed value): {invented[:5]}")
    by_name = {r["canonical_name"]: {float(r[k]) for k in
               ("alerted_count", "alerted_total", "full_count", "full_total")}
               for r in findings.get("counterparties", [])}
    signal_vals = {float(v) for v in (policy.get("debug_signals") or {}).values()
                   if isinstance(v, (int, float)) and not isinstance(v, bool)}
    name_bad = []
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        named = [name for name in by_name if name.lower() in sentence.lower()]
        if len(named) != 1:
            continue  # multi-party sentences are covered by the global check only
        name = named[0]
        # A sentence about ONE party may use that party's figures, the case's
        # largest transaction, and signal values — never another party's totals.
        local = by_name[name] | {float(key_figures.get("largest_txn", 0))} | signal_vals | {0.0, 1.0, 100.0}
        for n in _numbers(sentence):
            if not _matches(n, local):
                name_bad.append((name, n))
    checks["groundedness_names"] = not name_bad
    if name_bad:
        failures.append(f"numbers attached to the wrong counterparty: {name_bad[:3]}")

    # completeness — decision stated + at least one policy reason cited
    decision = str(policy.get("decision", ""))
    dec_forms = {decision.lower(), decision.replace("_", " ").lower()}
    checks["completeness_decision"] = any(f in text.lower() for f in dec_forms)
    if not checks["completeness_decision"]:
        failures.append("justification never states the decision")
    reasons = policy.get("reasons") or []
    reason_hit = False
    for r in reasons:
        metric = re.split(r"[ >=<!]", str(r))[0].strip()
        if metric and metric.lower() in text.lower():
            reason_hit = True
        for n in _numbers(str(r)):
            if _matches(n, set(_numbers(text))):
                reason_hit = True
    checks["completeness_reasons"] = reason_hit
    if not reason_hit:
        failures.append("justification cites no policy reason")

    # trajectory — required next actions reflected
    actions = policy.get("required_next_actions") or []
    if actions:
        hit = any(a.replace("_", " ").lower() in text.lower() for a in actions)
        checks["trajectory"] = hit
        if not hit:
            failures.append("required next actions not reflected in the rationale")
    else:
        checks["trajectory"] = True

    return {"checks": checks, "passed": all(checks.values()), "failures": failures}
