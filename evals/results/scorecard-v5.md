# Scorecard v5 — human review queue routing (Chunk 5)
Run: 2026-12-01 · scores unchanged from v4 (Gate 100%, right-call 88.1%, record-pass 88.1%,
missed 0, over 0, specificity 100%). What v5 adds is the routing layer.

## Routing
- **38 of 67 cases** end escalate-side and are routed to the human review queue.
- **0 of them arrive SAR-tier.** The pipeline (engine + floor) never emits
  SAR_REVIEW_L2 in the single-alert regime — so every SAR determination is now
  explicitly a human act in the queue, with a reason code, exactly the Bretton
  split: agents escalate enriched cases; humans keep the risk decision.
- The 8 v4 "level errors" (expected SAR, got ESCALATE_L2) are inside those 38:
  they are no longer scored as machine mistakes waiting on a threshold — they
  are queue items awaiting a reviewer's SAR_WARRANTED_* decision. The bench
  still reports them as level differences so the machine/human boundary stays
  measurable.

## The queue (agent/review/review_queue.py)
Event-sourced, append-only, same doctrine as the audit log. Enqueue is
idempotent per case and escalate-side only. Reviewer actions: CONFIRMED,
UPGRADED_TO_SAR, DOWNGRADED_TO_L1, CLOSED_WITH_EXPLANATION — each requires a
reason code from a fixed vocabulary (OTHER requires a note). No item can be
reviewed twice. Exposed via GET /api/review-queue and
POST /api/review-queue/{id}/review.
