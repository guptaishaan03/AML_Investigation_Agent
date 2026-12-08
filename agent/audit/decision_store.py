"""Decision replay store: idempotency for the decision path.

Stripe's idempotency principle, applied to investigations: a
retried decision request must replay the recorded result, never
re-decide. The key is content-addressed - (case_id, input_hash,
pipeline_version) - so the same input under the same pipeline
always returns the same decision, and a changed input (different
hash) or a changed pipeline (different version) is a genuinely new
decision, computed fresh and stored alongside the old one. History
is never overwritten: both rows stay, which is what makes the
replay auditable.

This store is a derived cache, not the system of record: the
append-only audit log remains authoritative. The table can be
dropped safely - it rebuilds by RECOMPUTATION (the pipeline is
deterministic, so re-deciding an input reproduces its row), not by
log replay; that distinction is deliberate and stated plainly.

Atomicity, stated precisely (the exactly-once critique - Treat;
Kleppmann et al., CACM 2019): the lookup and the insert are not one
transaction, and two concurrent calls for the same input can both
compute. That race is harmless HERE, for three reasons that must
stay true: the computation is deterministic (both racers produce
the identical decision), the insert is INSERT OR IGNORE under the
content-addressed primary key (one row ever exists per key), and
keys are content addresses, not caller-chosen labels - so the
classic failure, one key reused with a different payload silently
replaying the first result, cannot occur: a different payload IS
a different key. If any of the three stops being true, the store
must move to insert-first-then-compute inside one transaction.

Known boundary: the key trusts pipeline_version to change whenever
decision-relevant code changes. The registry drift check guards the
mirrored constants; the version string itself is a discipline, and
this store is where that discipline pays off - or doesn't.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

BASE_DIR = Path(__file__).resolve().parents[2]
DEFAULT_DB = BASE_DIR / "agent" / "eval_results" / "decision_store.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT NOT NULL,
    input_hash TEXT NOT NULL,
    pipeline_version TEXT NOT NULL,
    decision TEXT NOT NULL,
    decision_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    delivered_at TEXT,
    UNIQUE (case_id, input_hash, pipeline_version)
);
CREATE TABLE IF NOT EXISTS decisions (
    case_id TEXT NOT NULL,
    input_hash TEXT NOT NULL,
    pipeline_version TEXT NOT NULL,
    decision_json TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    PRIMARY KEY (case_id, input_hash, pipeline_version)
);
"""

_LOCK = threading.Lock()
_INITIALIZED: set = set()


def _connect(db_path: Optional[Path] = None) -> sqlite3.Connection:
    path = Path(db_path) if db_path else DEFAULT_DB
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    key = str(path)
    with _LOCK:
        if key not in _INITIALIZED:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=5000")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.executescript(_SCHEMA)
            _INITIALIZED.add(key)
    return conn


def list_decisions(case_id: str, db_path: Optional[Path] = None) -> list:
    """The supersession chain for one case, oldest first. A late
    transaction or a corrected feed produces a NEW row under a new
    input hash - the Dataflow answer to changed answers: never
    overwrite, supersede, so "why was this closed on Tuesday and
    reopened on Friday?" is answerable from the store itself."""
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            "SELECT input_hash, pipeline_version, decision_json, recorded_at "
            "FROM decisions WHERE case_id=? ORDER BY recorded_at", (case_id,)).fetchall()
        return [{"input_hash": r["input_hash"], "pipeline_version": r["pipeline_version"],
                 "recorded_at": r["recorded_at"], "decision": json.loads(r["decision_json"])}
                for r in rows]
    finally:
        conn.close()


def get_decision(case_id: str, input_hash: str, pipeline_version: str,
                 db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    conn = _connect(db_path)
    try:
        row = conn.execute(
            "SELECT decision_json FROM decisions WHERE case_id=? AND input_hash=? "
            "AND pipeline_version=?", (case_id, input_hash, pipeline_version)).fetchone()
        return json.loads(row["decision_json"]) if row else None
    finally:
        conn.close()


def put_decision(case_id: str, input_hash: str, pipeline_version: str,
                 decision: Dict[str, Any], db_path: Optional[Path] = None) -> None:
    conn = _connect(db_path)
    try:
        now = datetime.now(timezone.utc).isoformat()
        payload = json.dumps(decision, default=str)
        conn.execute(
            "INSERT OR IGNORE INTO decisions (case_id, input_hash, pipeline_version, "
            "decision_json, recorded_at) VALUES (?, ?, ?, ?, ?)",
            (case_id, input_hash, pipeline_version, payload, now))
        # Transactional outbox (Richardson): the queue-delivery intent
        # is written in the SAME transaction as the decision itself.
        # There is no crash window in which a decision exists but its
        # delivery intent does not - the orphan-decision failure of the
        # naive dual-write is closed structurally, not by care.
        conn.execute(
            "INSERT OR IGNORE INTO outbox (case_id, input_hash, pipeline_version, "
            "decision, decision_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (case_id, input_hash, pipeline_version, decision.get("decision", ""), payload, now))
        conn.commit()
    finally:
        conn.close()


def pending_outbox(db_path: Optional[Path] = None) -> list:
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM outbox WHERE delivered_at IS NULL ORDER BY id").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def mark_delivered(outbox_id: int, db_path: Optional[Path] = None) -> None:
    conn = _connect(db_path)
    try:
        conn.execute("UPDATE outbox SET delivered_at=? WHERE id=?",
                     (datetime.now(timezone.utc).isoformat(), outbox_id))
        conn.commit()
    finally:
        conn.close()
