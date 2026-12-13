"""Justification gate: verify-and-repair for the LLM narrative.

The narration eval (Dec 2026) proved the failure modes of an
unverified justification: numbers that match nothing the system
computed (some invented outright, some the model derived itself)
and required next actions paraphrased away. This gate is the
production answer, Bretton's doctrine applied to the narrative:
the LLM may write, but a justification is only *presented* once
deterministic checks verify it against the computed record.

Flow: draft -> evaluate_justification -> if a check fails, build
repair notes from the failures themselves (stray numbers carry
their provenance classification, so the model is told exactly what
to restate and what to remove) -> regenerate -> re-verify. After
MAX_REPAIRS the gate FAILS CLOSED: no justification is returned,
and the failure is stated in the result - an unverified narrative
is never dressed up as a verified one.

Security properties: the repair notes contain only checker-derived
numbers and action labels, never raw case text; the checker is
never relaxed to make a draft pass; every attempt is counted.
Transport-agnostic: `generate` is injected, so the node, a test
stub, or any future driver can use the same gate.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from agent.evaluator.justification_checks import evaluate_justification
from agent.evaluator.number_provenance import classify_strays

MAX_REPAIRS = 2

GenerateFn = Callable[[Optional[str]], Dict[str, Any]]


def _repair_notes(result: Dict[str, Any], strays: List[Dict[str, Any]],
                  policy: Dict[str, Any]) -> str:
    lines = ["Your previous draft failed verification against the computed record. "
             "Rewrite the full justification fixing exactly these problems:"]
    for s in strays:
        if s["class"] == "invented":
            lines.append(f"- Remove the number {s['value']:g}: it matches nothing in "
                         "the record and cannot be derived from it.")
        else:
            lines.append(f"- The number {s['value']:g} is your own arithmetic "
                         f"({s['derivation']}). Do not compute: state the underlying "
                         "figures exactly as given instead.")
    checks = result["checks"]
    if not checks.get("trajectory", True):
        actions = policy.get("required_next_actions") or []
        plain = [a.replace("_", " ").lower() for a in actions]
        lines.append("- Name the required next actions using these exact phrases: "
                     + "; ".join(plain) + ".")
    if not checks.get("completeness_decision", True):
        lines.append(f"- State the decision exactly: {policy.get('decision')}.")
    if not checks.get("completeness_reasons", True):
        lines.append("- Cite at least one of the policy reasons, using its own words.")
    if not checks.get("groundedness_names", True):
        lines.append("- In any sentence naming a counterparty, use only that "
                     "counterparty's own figures.")
    if not checks.get("format", True):
        lines.append("- Return all four keys, each non-empty: case_summary, "
                     "risk_assessment_summary, policy_alignment_explanation, "
                     "recommended_action_rationale.")
    return "\n".join(lines)


def verify_and_repair(generate: GenerateFn, policy: Dict[str, Any],
                      findings: Dict[str, Any], key_figures: Dict[str, float],
                      max_repairs: int = MAX_REPAIRS) -> Dict[str, Any]:
    """Run generate -> verify -> repair until verified or out of repairs.

    Returns {status: 'verified'|'failed', justification (None when
    failed), attempts, checks, failures, stray_numbers}."""
    notes: Optional[str] = None
    attempts = 0
    result: Dict[str, Any] = {}
    strays: List[Dict[str, Any]] = []
    while True:
        draft = generate(notes)
        attempts += 1
        result = evaluate_justification(draft, findings, key_figures, policy)
        if result["passed"]:
            return {"status": "verified", "justification": draft,
                    "attempts": attempts, "checks": result["checks"],
                    "failures": [], "stray_numbers": []}
        strays = [] if result["checks"].get("groundedness_numbers", True) \
            else classify_strays(draft, findings, key_figures, policy)
        if attempts > max_repairs:
            return {"status": "failed", "justification": None,
                    "attempts": attempts, "checks": result["checks"],
                    "failures": result["failures"], "stray_numbers": strays}
        notes = _repair_notes(result, strays, policy)
