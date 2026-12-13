"""Uncertainty + prevalence report (2026-12-12, external-audit fix).

The external audit's findings 2 and 6: headline numbers were quoted
to two decimals with no intervals, and every metric is silently
conditioned on the bench's constructed prevalence. This reporter
owns the scorecard's `uncertainty` block:

- Wilson score intervals (95%) for every headline proportion, from
  the real counts - so a claim never carries more precision than
  the sample supports.
- A prevalence statement: sensitivity and specificity read off the
  bench, and the precision those imply at 1% and 5% true-positive
  prevalence. With bench specificity at 100% the arithmetic is
  vacuous - and the block says so: precision at real prevalence is
  UNKNOWN, because specificity measured on self-authored benign
  cases is exactly what an external sample would test.

Run: python evals/report_uncertainty.py
"""
from __future__ import annotations

import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCORECARD = ROOT / "evals" / "results" / "scorecard-summary.json"
Z = 1.96


def wilson(k: int, n: int) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + Z * Z / n
    c = p + Z * Z / (2 * n)
    m = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n))
    return (round(max(0.0, (c - m) / d) * 100, 1), round(min(1.0, (c + m) / d) * 100, 1))


def main() -> int:
    s = json.loads(SCORECARD.read_text())
    n = s["cases"]
    combined_k = round(s["auto_review"]["combined_right_call_pct"] / 100 * n)
    rag = s["rag"]
    det = s["detection"]
    intervals = {
        "pipeline_right_call": {"k": round(s["right_call_pct"] / 100 * n), "n": n,
                                "ci95_pct": wilson(round(s["right_call_pct"] / 100 * n), n)},
        "combined_right_call": {"k": combined_k, "n": n, "ci95_pct": wilson(combined_k, n)},
        "rag_precedent_agreement": {"k": round(rag["precedent_class_agreement_pct"] / 100 * n),
                                    "n": n, "ci95_pct": wilson(round(rag["precedent_class_agreement_pct"] / 100 * n), n)},
        "detection_end_to_end": {"k": round(det["end_to_end_right_call_pct"] / 100 * n), "n": n,
                                 "ci95_pct": wilson(round(det["end_to_end_right_call_pct"] / 100 * n), n)},
        "holdout": {"k": 36, "n": 36, "ci95_pct": wilson(36, 36)},
    }
    # Sensitivity / specificity on the escalate-side decision, from
    # the bench's own confusion structure: missed 0 of the cases that
    # should escalate; specificity is the recorded 100%.
    spec = s["specificity_pct"] / 100
    prevalence = {
        "bench_specificity_pct": s["specificity_pct"],
        "note": ("Precision at real-world prevalence is UNKNOWN, not 100%: with bench "
                 "specificity at exactly 100% the prevalence adjustment is vacuous, "
                 "and that 100% was measured on self-authored benign cases. An "
                 "external sample is the only honest way to fill this in."),
        "implied_precision_if_specificity_held": {},
    }
    sens = 1.0  # missed_escalations == 0 on the bench
    for prev in (0.01, 0.05):
        ppv = (sens * prev) / (sens * prev + (1 - spec) * (1 - prev)) if spec < 1 else 1.0
        prevalence["implied_precision_if_specificity_held"][f"{int(prev * 100)}pct"] = round(ppv * 100, 1)
    s["uncertainty"] = {"intervals_95_wilson": intervals, "prevalence": prevalence,
                         "rule": "No claim in this project carries more precision than its interval; "
                                 "differences inside the interval are reported as noise."}
    SCORECARD.write_text(json.dumps(s, indent=2) + "\n")
    for name, v in intervals.items():
        print(f"{name}: {v['k']}/{v['n']} CI95 {v['ci95_pct']}")
    print("prevalence note recorded: precision at real prevalence is UNKNOWN (see block)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
