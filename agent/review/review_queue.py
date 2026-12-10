"""L1 -> L2 human review queue (improvement Chunk 5).

Doctrine (Bretton): agents escalate with enriched cases; humans keep the risk
decision. Everything the pipeline produces that needs a human lands here:
  - every ESCALATE_L2 / SAR_REVIEW_L2 final decision (a human owns what happens next)
  - SAR-tier assignment for escalated cases lives HERE, not in thresholds —
    a reviewer upgrades ESCALATE_L2 -> SAR_REVIEW_L2 with a reason code.

Event-sourced and append-only, like the audit log: a case enters the queue
once per run (ENQUEUED event); reviewer actions are events (CONFIRMED,
UPGRADED_TO_SAR, DOWNGRADED_TO_L1, CLOSED_WITH_EXPLANATION), each requiring a
reason code from a fixed vocabulary. Current state is derived from events;
nothing is ever edited or deleted.
"""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parents[2]
DEFAULT_DB = BASE_DIR / "agent" / "eval_results" / "review_queue.db"

REASON_CODES = {
    "SAR_WARRANTED_PATTERN",      # typology is SAR-worthy on its face
    "SAR_WARRANTED_AMOUNT",       # volume/velocity makes it SAR-worthy
    "CONFIRMED_AS_ESCALATED",     # agree with the pipeline, no SAR
    "INSUFFICIENT_EVIDENCE",      # needs more information before any SAR call
    "DOCUMENTED_EXPLANATION",     # verified evidence closes it after all
    "DUPLICATE_OR_SYSTEM_ALERT",  # alert artefact, not a case
    "OTHER",                      # requires a note
    # Machine reason codes (automated L2 reviewer, AUTO_REVIEW_V2). Only
    # events whose reviewer is AUTO_L2_V1 may carry these; the human UI
    # offers the human subset above.
    "AUTO_SAR_STRUCTURING_VOLUME",
    "AUTO_SAR_CASH_GEO",
    "AUTO_SAR_SENIOR_EXPLOITATION",
    "AUTO_CONFIRMED_EVIDENCE",
    "AUTO_CONFIRMED_SAR_TIER",
    "AUTO_WEAK_ESCALATION",
    "AUTO_EVIDENCE_MISMATCH",
}
ACTIONS = {
    "CONFIRMED": None,                    # stays at its current decision
    "UPGRADED_TO_SAR": "SAR_REVIEW_L2",
    "DOWNGRADED_TO_L1": "L1_REVIEW",
    "CLOSED_WITH_EXPLANATION": "CLOSE_NO_ACTION",
}
# Decisions that create a review-queue work item. L1_REVIEW belongs here:
# it is work for a reviewer (human or AUTO_L2_V1) exactly like an escalation,
# and the API has always treated it as queueable - the set now matches.
ESCALATE_SIDE = {"L1_REVIEW", "ESCALATE_L2", "SAR_REVIEW_L2"}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS review_events (
    event_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    queue_id   TEXT NOT NULL,
    event_type TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    case_id    TEXT,
    decision   TEXT,
    payload_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_review_queue ON review_events(queue_id, event_id);
"""

# One-time-per-process initialisation: racing connections on a fresh file
# can fail at the journal_mode pragma / schema creation with "database is
# locked" before busy_timeout ever applies (observed flake under an
# 8-thread append test). WAL + schema are set once per path, under a lock;
# every connection still gets busy_timeout for write waits.
import threading as _threading
_INIT_LOCK = _threading.Lock()
_INITIALIZED: set = set()



def _db_path(db_path: Optional[Path] = None) -> Path:
    if db_path is not None:
        return Path(db_path)
    env = os.environ.get("AML_REVIEW_DB")
    return Path(env) if env else DEFAULT_DB


def _connect(db_path: Optional[Path] = None) -> sqlite3.Connection:
    path = _db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA foreign_keys=ON")
    key = str(path)
    if key not in _INITIALIZED:
        with _INIT_LOCK:
            if key not in _INITIALIZED:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA synchronous=NORMAL")
                conn.executescript(_SCHEMA)
                _INITIALIZED.add(key)
    return conn


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def enqueue(case_id: str, final_decision: str, pipeline_record: Dict[str, Any],
            db_path: Optional[Path] = None) -> Optional[str]:
    """Add a case to the queue. Only escalate-side finals are queued.
    Returns queue_id, or None if the decision does not need a human."""
    if final_decision not in ESCALATE_SIDE:
        return None
    queue_id = f"Q-{case_id}"
    conn = _connect(db_path)
    try:
        existing = conn.execute(
            "SELECT 1 FROM review_events WHERE queue_id = ? AND event_type = 'ENQUEUED'",
            (queue_id,)).fetchone()
        if existing:
            return queue_id  # already queued — enqueue is idempotent per case
        conn.execute(
            "INSERT INTO review_events (queue_id, event_type, recorded_at, case_id, decision, payload_json)"
            " VALUES (?, 'ENQUEUED', ?, ?, ?, ?)",
            (queue_id, _now(), case_id, final_decision, json.dumps(pipeline_record, default=str)))
        conn.commit()
        return queue_id
    finally:
        conn.close()


def enqueue_many(items: List[tuple], db_path: Optional[Path] = None) -> List[str]:
    """Batch enqueue (Section 10 scale fix): one connection, one
    transaction, one commit for the whole batch - the per-item
    enqueue's commit-per-case was the slowest stage at scale
    (~1.1 ms/write of pure fsync and connection overhead). Same
    semantics as enqueue(): escalate-side only, idempotent per case.
    Items are (case_id, final_decision, pipeline_record) tuples;
    returns the queue ids actually present after the batch."""
    conn = _connect(db_path)
    try:
        wanted = [(f"Q-{cid}", cid, dec, rec) for cid, dec, rec in items
                  if dec in ESCALATE_SIDE]
        if not wanted:
            return []
        marks = ",".join("?" for _ in wanted)
        existing = {r[0] for r in conn.execute(
            f"SELECT queue_id FROM review_events WHERE event_type = 'ENQUEUED' "
            f"AND queue_id IN ({marks})", [w[0] for w in wanted]).fetchall()}
        now = _now()
        conn.executemany(
            "INSERT INTO review_events (queue_id, event_type, recorded_at, case_id, decision, payload_json)"
            " VALUES (?, 'ENQUEUED', ?, ?, ?, ?)",
            [(qid, now, cid, dec, json.dumps(rec, default=str))
             for qid, cid, dec, rec in wanted if qid not in existing])
        conn.commit()
        return [w[0] for w in wanted]
    finally:
        conn.close()


def record_review(queue_id: str, action: str, reason_code: str, reviewer: str,
                  note: str = "", db_path: Optional[Path] = None,
                  extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Append a reviewer action. Raises ValueError on bad action/reason or a
    review of a case that is not pending."""
    if action not in ACTIONS:
        raise ValueError(f"unknown action {action!r}; expected one of {sorted(ACTIONS)}")
    if reason_code not in REASON_CODES:
        raise ValueError(f"unknown reason_code {reason_code!r}; expected one of {sorted(REASON_CODES)}")
    if reason_code == "OTHER" and not note.strip():
        raise ValueError("reason_code OTHER requires a note")
    state = get_state(queue_id, db_path=db_path)
    if state is None:
        raise ValueError(f"queue item {queue_id} not found")
    if state["status"] != "PENDING":
        raise ValueError(f"queue item {queue_id} is {state['status']}, not PENDING")
    new_decision = ACTIONS[action] or state["decision"]
    conn = _connect(db_path)
    try:
        conn.execute(
            "INSERT INTO review_events (queue_id, event_type, recorded_at, case_id, decision, payload_json)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (queue_id, action, _now(), state["case_id"], new_decision,
             json.dumps({"reason_code": reason_code, "reviewer": reviewer, "note": note,
                         **(extra or {})})))
        conn.commit()
    finally:
        conn.close()
    return get_state(queue_id, db_path=db_path)


def get_state(queue_id: str, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            "SELECT event_type, recorded_at, case_id, decision, payload_json FROM review_events"
            " WHERE queue_id = ? ORDER BY event_id", (queue_id,)).fetchall()
    finally:
        conn.close()
    if not rows:
        return None
    state: Dict[str, Any] = {"queue_id": queue_id, "status": "PENDING", "history": []}
    for event_type, ts, case_id, decision, payload in rows:
        state["case_id"] = case_id
        state["decision"] = decision
        state["history"].append({"event": event_type, "at": ts, "decision": decision,
                                 **(json.loads(payload) if payload and event_type != "ENQUEUED" else {})})
        if event_type != "ENQUEUED":
            state["status"] = "REVIEWED"
    return state


def list_pending(db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    conn = _connect(db_path)
    try:
        ids = [r[0] for r in conn.execute(
            "SELECT DISTINCT queue_id FROM review_events WHERE event_type = 'ENQUEUED'").fetchall()]
    finally:
        conn.close()
    return [s for s in (get_state(q, db_path=db_path) for q in ids) if s and s["status"] == "PENDING"]


OVERRIDE_REASON_CODES = {
    "OVERRIDE_NEW_EVIDENCE",    # evidence the reviewer never saw
    "OVERRIDE_RULE_ERROR",      # the rule itself misfired - feeds rule review
    "OVERRIDE_POLICY_CALL",     # a human authority's judgment call
}


def record_override(queue_id: str, new_decision: str, reason_code: str,
                    reviewer: str, note: str = "",
                    db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Supersede a recorded verdict with a human authority's decision.

    The appeal path (the Oversight-Board lesson): an auto-verdict that
    cannot be overturned is a dead end, and a reversal that changes
    nothing upstream is a pressure valve, not a correction. An
    override is a first-class event appended to the same history - the
    original verdict stays visible beneath it - and OVERRIDE_RULE_ERROR
    overrides are the designed feed into rule review. Only a REVIEWED
    item can be overridden, and only to a valid decision.
    """
    if reason_code not in OVERRIDE_REASON_CODES:
        raise ValueError(f"unknown override reason_code {reason_code!r}")
    if new_decision not in ESCALATE_SIDE | {"CLOSE_NO_ACTION"}:
        raise ValueError(f"unknown decision {new_decision!r}")
    if reason_code == "OVERRIDE_POLICY_CALL" and not note.strip():
        raise ValueError("OVERRIDE_POLICY_CALL requires a note")
    state = get_state(queue_id, db_path=db_path)
    if state is None:
        raise ValueError(f"queue item {queue_id} not found")
    if state["status"] != "REVIEWED":
        raise ValueError(f"queue item {queue_id} is {state['status']}, not REVIEWED - "
                         "only a recorded verdict can be overridden")
    conn = _connect(db_path)
    try:
        conn.execute(
            "INSERT INTO review_events (queue_id, event_type, recorded_at, case_id, decision, payload_json)"
            " VALUES (?, 'OVERRIDE', ?, ?, ?, ?)",
            (queue_id, _now(), state["case_id"], new_decision,
             json.dumps({"reason_code": reason_code, "reviewer": reviewer, "note": note,
                         "supersedes": state["decision"]})))
        conn.commit()
    finally:
        conn.close()
    return get_state(queue_id, db_path=db_path)


def pending_stats(db_path: Optional[Path] = None, max_wait_hours: float = 72.0) -> Dict[str, Any]:
    """Queue health under Little's Law (L = lambda * W): depth alone
    hides starvation, so report the oldest pending item's age and how
    many items have waited past the maximum - the population a
    priority scheme without aging silently abandons."""
    items = list_pending(db_path=db_path)
    now = datetime.now(timezone.utc)
    ages = []
    for it in items:
        hist = it.get("history") or []
        ts = hist[0]["at"] if hist else None
        if ts:
            ages.append((now - datetime.fromisoformat(ts)).total_seconds() / 3600.0)
    return {"pending": len(items),
            "oldest_age_hours": round(max(ages), 1) if ages else 0.0,
            "over_max_wait": sum(1 for a in ages if a > max_wait_hours),
            "max_wait_hours": max_wait_hours}
