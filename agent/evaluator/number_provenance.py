"""Number provenance: explain every number in an LLM narrative that
matches no computed figure.

For each stray number, try to re-derive it from the computed figures
(a percentage share, a sum, a difference, a rescale, a rounding, an
aggregate over the counterparty records). A stray with a derivation
path is 'derived' and carries the arithmetic as its receipt; a stray
with no path is 'invented'. A found derivation is a *possible* path,
not proof of the model's intent - small round numbers can match by
coincidence - so 'derived' means explainable and 'invented' is the
hard floor. Uses the justification checker's own helpers, so
'allowed' means exactly what the groundedness check means.
"""
from __future__ import annotations

from typing import Any, Dict, List

from agent.evaluator.justification_checks import (
    REQUIRED_KEYS, _global_allowed, _matches, _numbers)


def classify_strays(narrative: Dict[str, Any], findings: Dict[str, Any],
                    key_figures: Dict[str, float],
                    policy: Dict[str, Any]) -> List[Dict[str, Any]]:
    text = "\n".join(str(narrative.get(k, "")) for k in REQUIRED_KEYS)
    allowed = _global_allowed(findings, key_figures, policy)
    strays = [n for n in _numbers(text) if not _matches(n, allowed)]
    parties = findings.get("counterparties", [])
    aggregates = {}
    if parties:
        aggregates[round(sum(float(r["alerted_count"]) for r in parties), 6)] = \
            "sum of the counterparties' alerted counts (total alerted transactions)"
        aggregates[round(sum(float(r["alerted_total"]) for r in parties), 6)] = \
            "sum of the counterparties' alerted totals"
        aggregates[float(len(parties))] = "the number of counterparties"
    vals = sorted({float(a) for a in allowed if a not in (0.0, 1.0)})
    out = []
    for v in sorted(set(strays)):
        hit = None
        for agg, label in aggregates.items():
            if _matches(v, {agg}):
                hit = ("derived_aggregate", label)
                break
        if hit is None:
            for a in vals:
                if _matches(v, {a * 100.0}) or _matches(v, {a / 100.0}):
                    hit = ("derived_rescale", f"{a:g} rescaled by 100 (fraction <-> percent)")
                    break
        if hit is None:
            for a in vals:
                for figs in (2, 3):
                    if _matches(v, {float(f"{a:.{figs}g}")}):
                        hit = ("derived_rounded", f"{a:g} rounded to {figs} significant figures")
                        break
                if hit:
                    break
        if hit is None:
            for a in vals:
                for b in vals:
                    if b and _matches(v, {a / b * 100.0}):
                        hit = ("derived_ratio", f"{a:g} / {b:g} * 100 (a percentage share)")
                        break
                    if b and _matches(v, {a / b}):
                        hit = ("derived_ratio", f"{a:g} / {b:g} (a ratio)")
                        break
                if hit:
                    break
        if hit is None:
            for a in vals:
                for b in vals:
                    if _matches(v, {a + b}):
                        hit = ("derived_sum", f"{a:g} + {b:g}")
                        break
                    if _matches(v, {abs(a - b)}):
                        hit = ("derived_diff", f"|{a:g} - {b:g}|")
                        break
                if hit:
                    break
        klass, derivation = hit if hit else ("invented", "no derivation from the computed figures")
        out.append({"value": v, "count": strays.count(v),
                    "class": klass, "derivation": derivation})
    return out
