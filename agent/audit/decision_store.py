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
        conn.execute(
            "INSERT OR IGNORE INTO decisions (case_id, input_hash, pipeline_version, "
            "decision_json, recorded_at) VALUES (?, ?, ?, ?, ?)",
            (case_id, input_hash, pipeline_version, json.dumps(decision, default=str),
             datetime.now(timezone.utc).isoformat()))
        conn.commit()
    finally:
        conn.close()
