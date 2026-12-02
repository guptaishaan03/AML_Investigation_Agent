# Scorecard v6 — Dataset v2 (DS_V2)
Run: 2026-12-02 · pipeline `GT_V1+CAL_V1.1+EXPL_V2+DS_V2` · predictions in `predictions-v5.jsonl`
EXPL_V2 change (versioned, per docs/VERSIONING.md): adds `platform_payout_statement`
to the explanation layer's verified types. DS_V1 cases are frozen and untouched.

## Headline (91 cases)
| Metric | DS_V1 (67) | DS_V2 (91) |
|---|---|---|
| Gate pass | 100% | 100% |
| Right-call | 88.1% | **91.2%** |
| Record-pass | 88.1% | **91.2%** |
| Mean call score | +0.881 | **+0.912** |
| Missed / over | 0 / 0 | 0 / 0 |
| Specificity | 100% | 100% |

## The v2 regimes, separately (this is the point of v2)
| Subset | n | Right-call | Record-pass |
|---|---|---|---|
| v1 cases (unchanged) | 67 | 88.1% | 88.1% |
| v2 additions | 24 | **100%** | **100%** |
| Counterparty bucket 10+ | 10 | **100%** | **100%** |
| Multi-alert clusters | 8 | **100%** | **100%** |
| Cover-story slice (asserted narratives) | 6 | **100%** | **100%** |

## Reading these numbers honestly
- **No 10+ cliff.** Bretton's models fell from ~47% pass (1–3 counterparties) to
  ~13% (10+) because counterparty work was reasoning. Ours is aggregation —
  computed, not reasoned — so the cliff does not appear. Caveat: our 10+ cases
  are funnel/marketplace shapes, not Bretton's full investigative complexity;
  the claim is "deterministic aggregation removes this failure mode," not
  "our cases are as hard as theirs."
- **Cover stories changed nothing.** All 6 pass-through cases carrying a
  plausible asserted narrative still escalated: the explanation layer requires
  verified evidence, and a good story is not evidence. That was the design;
  now it's measured.
- **The only wrong calls are the same 8 SAR-boundary cases** from v1
  (expected SAR_REVIEW_L2, got ESCALATE_L2), unchanged and sitting in the
  human review queue where SAR assignment belongs. Every point of the
  remaining gap is that one documented policy boundary.
