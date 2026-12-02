"""Append-only audit log for investigation runs (Chunk 1 of the improvement plan).

Design principle (from docs/DATASET_STRATEGY.md and the Bretton harness research):
the record is the product. Every agent run writes exactly one immutable row:
what went in (hash + signals), which policy version decided, what it decided and
why, what the LLM wrote, and whether validation passed. Rows are never updated
or deleted by this module — there is deliberately no update/delete API.

Storage: SQLite file, default `agent/eval_results/investigation_runs.db`
(overridable via AML_AUDIT_DB env var or the db_path argument).
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parents[2]
DEFAULT_DB = BASE_DIR / "agent" / "eval_results" / "investigation_runs.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS investigation_runs (
    run_id            INTEGER PRIMARY KEY AUTOINCREMENT,
    recorded_at       TEXT NOT NULL,
    case_id           TEXT,
    customer_id       TEXT,
    input_hash        TEXT NOT NULL,
    policy_version    TEXT,
    decision          TEXT,
    reasons_json      TEXT,
    risk_signals_json TEXT,
    behavior_signals_json TEXT,
    llm_model         TEXT,
    justification_json TEXT,
    validation_ok     INTEGER,
    validation_errors_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_runs_case ON investigation_runs(case_id);
CREATE INDEX IF NOT EXISTS idx_runs_time ON investigation_runs(recorded_at);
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
    env = os.environ.get("AML_AUDIT_DB")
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


def input_hash(enriched_case: Dict[str, Any]) -> str:
    """Stable hash of the case as submitted, so a run can be tied to its exact input."""
    canonical = json.dumps(enriched_case, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def record_run(final_state: Dict[str, Any], db_path: Optional[Path] = None) -> int:
    """Append one run record built from a LangGraph final state. Returns run_id."""
    enriched_case = final_state.get("enriched_case") or {}
    decision = final_state.get("policy_decision") or {}
    if not isinstance(decision, dict):  # PolicyDecision dataclass
        decision = vars(decision)
    meta = final_state.get("llm_justification_meta") or {}
    if not isinstance(meta, dict):
        meta = vars(meta)
    row = {
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "case_id": enriched_case.get("case_id") or decision.get("case_id"),
        "customer_id": enriched_case.get("customer_id"),
        "input_hash": input_hash(enriched_case),
        "policy_version": decision.get("policy_version"),
        "decision": decision.get("decision"),
        "reasons_json": json.dumps(decision.get("reasons"), default=str),
        "risk_signals_json": json.dumps(final_state.get("risk_signals"), default=str),
        "behavior_signals_json": json.dumps(final_state.get("behavior_signals"), default=str),
        "llm_model": meta.get("model"),
        "justification_json": json.dumps(final_state.get("llm_justification"), default=str),
        "validation_ok": None if final_state.get("validation_ok") is None else int(bool(final_state.get("validation_ok"))),
        "validation_errors_json": json.dumps(final_state.get("validation_errors"), default=str),
    }
    conn = _connect(db_path)
    try:
        cur = conn.execute(
            "INSERT INTO investigation_runs (recorded_at, case_id, customer_id, input_hash,"
            " policy_version, decision, reasons_json, risk_signals_json, behavior_signals_json,"
            " llm_model, justification_json, validation_ok, validation_errors_json)"
            " VALUES (:recorded_at, :case_id, :customer_id, :input_hash, :policy_version,"
            " :decision, :reasons_json, :risk_signals_json, :behavior_signals_json, :llm_model,"
            " :justification_json, :validation_ok, :validation_errors_json)",
            row,
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def list_runs(case_id: Optional[str] = None, db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Read-only examiner view: runs in recording order, optionally for one case."""
    conn = _connect(db_path)
    try:
        if case_id:
            rows = conn.execute(
                "SELECT * FROM investigation_runs WHERE case_id = ? ORDER BY run_id", (case_id,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM investigation_runs ORDER BY run_id").fetchall()
        cols = [d[0] for d in conn.execute("SELECT * FROM investigation_runs LIMIT 0").description]
        return [dict(zip(cols, r)) for r in rows]
    finally:
        conn.close()
