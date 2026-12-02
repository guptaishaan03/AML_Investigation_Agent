# Scorecard v4 — with movement floor (calibration layer CAL_V1.1)
Run: 2026-12-01 · predictions in `predictions-v4.jsonl`
Pipeline: PolicyEngine GT_V1 → movement floor CAL_V1.1 → explanation layer EXPL_V1 → findings record

## Delta
| Metric | v1 | v2 | v3 | v4 |
|---|---|---|---|---|
| Gate pass | 100% | 100% | 100% | 100% |
| Right-call | 58.2% | 58.2% | 76.1% | **88.1%** |
| Record-pass | 0% | 58.2% | 76.1% | **88.1%** |
| Mean call score | +0.418 | +0.418 | +0.642 | **+0.881** |
| Missed escalations | 8 | 8 | 8 | **0** |
| Over-escalations | 12 | 12 | 0 | 0 |
| Specificity | 58.6% | 58.6% | 100% | 100% |

By tier: ambiguous 94.4%, moderate 91.7%, obvious 80.0% right-call.

## What changed
The floor: a PATTERN alert + ≥$10k alerted credits + ≥80% of that money out
within the movement window (first alerted credit → last + 10 days) may not
close — minimum ESCALATE_L2. Raise-only; verified explanations still outrank it.
First version anchored the window on the last credit only and caught 1 of 8 —
staggered pass-throughs move money per-credit. The window fix caught all 8.
Zero missed escalations and zero over-escalations on the full set.

## The one remaining error class (8 cases, all the same shape)
Every remaining wrong call is **expected SAR_REVIEW_L2, got ESCALATE_L2**
(STR01, HRD05, and six generated structuring/geography cases). This is a level
boundary, not a detection failure — the cases are caught and escalated, just
not to the SAR tier. Structurally: GT_V1's SAR rules require aggregated scores
of 300–450, unreachable for any single-alert case (max 85), so in the
single-alert regime the SAR tier effectively does not exist.

That is a policy-design question, not a tuning knob: *should* a single
high-severity pattern case (e.g. $88k of sub-threshold cash deposits wired out
next day) be SAR-tier at L1, or is SAR correctly an L2 decision after human
review — Bretton's model, where agents escalate with enriched cases and humans
keep the risk decision? Recommendation: leave the boundary, document it, and
let the human-review queue chunk (Chunk 5) own SAR-tier assignment. Chasing
100% here by lowering SAR thresholds would be fitting the policy to the bench.
