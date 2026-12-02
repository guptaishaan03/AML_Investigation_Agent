# Scorecard v3 — with explanation layer (fix #2)
Run: 2026-12-01 · predictions in `predictions-v3.jsonl` · layer version EXPL_V1

## Delta
| Metric | v1 | v2 | v3 |
|---|---|---|---|
| Gate pass | 100% | 100% | 100% |
| Right-call | 58.2% | 58.2% | **76.1%** |
| Record-pass | 0% | 58.2% | **76.1%** |
| Mean call score | +0.418 | +0.418 | **+0.642** |
| Missed escalations | 8 | 8 | 8 |
| Over-escalations | 12 | 12 | **0** |
| Specificity (benign) | 58.6% | 58.6% | **100%** (≥90% gate passed) |

## What changed
Diagnosis first: all 12 over-escalations carried a verified document the engine
could not see. `agent/explanations/explanation_check.py` is that input — a
separate, versioned layer (EXPL_V1) applied after the engine:
verified document types (business_profile, account_linkage, sale_contract,
contract, remittance_history) may downgrade L1_REVIEW/ESCALATE_L2 to
CLOSE_NO_ACTION; asserted explanations (customer notes) never count;
SAR_REVIEW_L2 is never auto-downgraded — it goes to a human. Every application
records its basis alongside the raw engine decision.

## Honest limits
- The layer trusts document-type metadata. In this synthetic set, documents are
  authored as verified vs asserted; a production system must *verify* documents,
  and the dataset's planned adversarial cover-story slice is what tests forged
  or misclassified evidence. 100% specificity here means "the input was the
  missing piece," not "explanations are solved."
- Own-account, CTR-wire and family-remittance cases were already closed by the
  raw engine; the layer's wins were the 7 business-profile and 5 contract cases.

## Remaining gap: the 8 misses (calibration — next)
All 8 are funnel (3) and pass-through (5) cases the engine closed outright:
pattern present but aggregated score 40 sits under every escalation threshold
while a close rule fires. GT_V1 was calibrated on multi-alert clusters. Fix
options to weigh next chunk: a pattern+velocity floor (pattern-detected flagged
volume moving onward within 24–48h cannot close below L1_REVIEW), and/or
dataset v2 multi-alert cluster cases so both regimes are measured.
