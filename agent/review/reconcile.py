"""Level-triggered reconciliation of the review queue (Burns'
reconciliation pattern): do not trust that every trigger arrived -
periodically recompute what the queue SHOULD contain from the
decision record and compare it with what it DOES contain.

Expected state: for each case, its latest decision in the decision
store. An escalate-side latest decision should have a queue item;
a case whose latest decision is CLOSE should not be pending (a
review already recorded stands as history - reconciliation never
rewrites verdicts). Drift classes:
  missing  - decided escalate-side, never enqueued (a lost trigger)
  stale    - pending in queue, but the latest decision is CLOSE
             (superseded before review; report only - a human may
             already be looking at it)
  phantom  - queued with no decision record at all (another
             producer, e.g. the bench loader; report only)
With fix=True, `missing` items are enqueued from their recorded
decision - the self-healing half of the pattern. Stale and phantom
items are never auto-touched: they need a human's eyes, which is
the honest boundary of automation here.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Optional

ESCALATE_SIDE = {"L1_REVIEW", "ESCALATE_L2", "SAR_REVIEW_L2"}


def _latest_decisions(store_path: Optional[Path]) -> dict:
    from ..audit.decision_store import _connect  # internal: same store family
    conn = _connect(store_path)
    try:
        rows = conn.execute(
            "SELECT case_id, decision_json FROM decisions ORDER BY recorded_at").fetchall()
    finally:
        conn.close()
    latest = {}
    for r in rows:  # ordered oldest -> newest; later rows supersede
        latest[r["case_id"]] = json.loads(r["decision_json"])
    return latest


def reconcile(store_path: Optional[Path] = None, queue_path: Optional[Path] = None,
              fix: bool = False) -> dict:
    from .review_queue import enqueue, get_state
    from ..audit.decision_store import DEFAULT_DB as STORE_DB
    from .review_queue import _db_path as queue_db_path
    latest = _latest_decisions(store_path)
    qpath = queue_db_path(queue_path)
    queued_ids = set()
    if Path(qpath).exists():
        conn = sqlite3.connect(str(qpath))
        try:
            queued_ids = {r[0] for r in conn.execute(
                "SELECT DISTINCT case_id FROM review_events WHERE event_type='ENQUEUED'")}
        finally:
            conn.close()
    missing, stale, phantom = [], [], []
    for case_id, decision in latest.items():
        final = decision.get("decision")
        if final in ESCALATE_SIDE and case_id not in queued_ids:
            missing.append(case_id)
        elif final not in ESCALATE_SIDE and case_id in queued_ids:
            state = get_state(f"Q-{case_id}", db_path=queue_path)
            if state and state["status"] == "PENDING":
                stale.append(case_id)
    for case_id in queued_ids - set(latest):
        phantom.append(case_id)
    fixed = []
    if fix:
        for case_id in missing:
            enqueue(case_id, latest[case_id]["decision"], latest[case_id], db_path=queue_path)
            fixed.append(case_id)
    return {"missing": sorted(missing), "stale": sorted(stale),
            "phantom": sorted(phantom), "fixed": sorted(fixed),
            "ok": not missing and not stale}
