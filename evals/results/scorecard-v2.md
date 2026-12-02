# Scorecard v2 — with findings substrate (Chunk 4)
Run: 2026-12-01 · predictions in `predictions-v2.jsonl` · v1 in `scorecard-v1.md`

## Delta vs v1
| Metric | v1 | v2 |
|---|---|---|
| Gate pass rate | 100% | 100% |
| Right-call rate | 58.2% | 58.2% (unchanged — decisions untouched) |
| **Record-pass rate** | **0%** | **58.2%** |
| Mean call score | +0.418 | +0.418 |
| Missed / over | 8 / 12 | 8 / 12 |

## What changed
`agent/findings/build_findings.py` now computes the per-counterparty record
(full + alerted counts/totals) and the canonical key figures deterministically
from the de-duplicated ledger. CI proves the substrate reproduces the expected
record on all 67 cases, including planted duplicates.

Record-pass now equals right-call exactly: on every right call the record is
perfect (record score 1.0). Bretton's models lose most of their record points
on counterparty matching (56–68% of reasoning score); a deterministic substrate
loses none. **The entire remaining gap is the Call.**

## Remaining gap = decision quality only
1. **12 over-escalations (specificity 58.6%)** — the engine still has no input for
   documents/explanations. Next chunk: explanation evidence in the decision path.
2. **8 missed escalations** — GT_V1 thresholds were calibrated for multi-alert
   clusters; dataset v2 should add cluster cases, and calibration should be
   revisited with both regimes measured separately.
