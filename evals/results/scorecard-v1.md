# Scorecard v1 — policy engine vs the 67-case eval set
Run: 2026-12-01 · `PYTHONPATH=. python evals/run_eval.py` · predictions in `predictions-v1.jsonl`
Engine: PolicyEngine, policy GT_V1 (`policies/policy_v1.json`), via `evals/bridge.py`.

## Headline numbers
| Metric | Result | Reference |
|---|---|---|
| Gate pass rate | **100%** | Bridge totals reconcile with every case's expected figures — the plumbing is correct |
| Right-call rate | **58.2%** | Bretton's L1 Bench: frontier models average 65% right calls |
| Record-pass rate | **0%** | Bretton pooled pass: 28.3% — ours is 0 because the engine produces no counterparty record at all |
| Mean call score | **+0.418** | Asymmetric: missed escalation −1, over-escalation −0.25 |
| Missed escalations | 8 of 38 | The expensive error |
| Over-escalations | 12 of 29 benign | Specificity 58.6% — fails the ≥90% specificity gate |
| Engine errors | 0 of 67 | |

By tier — right-call: obvious 56.0%, moderate 58.3%, ambiguous 61.1%. Flat: the engine's rules key off
aggregated score and severity, not pattern clarity, so "obvious" cases are not easier for it.

## What this actually says (the Bretton gap map, now measured)
1. **Decisioning is real but uncalibrated.** 58% right calls with both error types present — 8 misses
   (thresholds too high for single-alert cases: policy GT_V1 was calibrated for multi-alert clusters
   with aggregated scores up to 2550; our cases carry one alert each) and 12 over-escalations.
2. **The specificity failure is architectural, not tuning.** The policy engine has no input for
   documents or explanations — the very thing that makes the benign cases benign (sale contract,
   own-account linkage, business profile). No threshold change fixes an input that doesn't exist.
   Fix path: bridge/engine must consume explanation evidence (Chunk 2 checklist gate + case documents).
3. **Record-pass 0% is the findings-substrate gap (Chunk 4).** The engine outputs a decision and
   reasons, never a per-counterparty record, so the Record stage scores ~0 even on right calls.
   This is exactly Bretton's headline split (65% right call vs 28% pass) — in our case the gap is total.
4. **The Gate at 100% matters.** Bretton's most common model failure was invented totals; our
   deterministic figures reconcile perfectly because numbers are computed, never narrated.

## Next fixes, in leverage order
1. Findings substrate: emit a per-counterparty record from the flagged transactions (deterministic
   aggregation) so Record becomes scoreable at all (Chunk 4).
2. Explanation inputs: pass case documents/history into the decision path (documented-explanation
   downgrade rule) to attack the 12 over-escalations.
3. Calibration: revisit GT_V1 thresholds for single-alert cases — or generate multi-alert cluster
   cases in dataset v2 so both regimes are measured separately.
