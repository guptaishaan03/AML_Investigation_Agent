"""Outbox relay: deliver decision intents to the review queue.

The decision store's outbox (written atomically with each decision)
is drained here: every undelivered intent for an escalate-side
decision is enqueued, then marked delivered. Delivery is
at-least-once and safe to repeat - the queue's enqueue is
idempotent per case, and delivered intents are never re-read.
A process that dies between deciding and draining loses nothing:
the intent survives in the outbox and the next drain delivers it.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

ESCALATE_SIDE = {"L1_REVIEW", "ESCALATE_L2", "SAR_REVIEW_L2"}


def drain(store_path: Optional[Path] = None, queue_path: Optional[Path] = None) -> dict:
    from ..audit import decision_store
    from .review_queue import enqueue
    delivered, queued = 0, 0
    for row in decision_store.pending_outbox(db_path=store_path):
        if row["decision"] in ESCALATE_SIDE:
            enqueue(row["case_id"], row["decision"],
                    json.loads(row["decision_json"]), db_path=queue_path)
            queued += 1
        decision_store.mark_delivered(row["id"], db_path=store_path)
        delivered += 1
    return {"intents_delivered": delivered, "cases_queued": queued}
