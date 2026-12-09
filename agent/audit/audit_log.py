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
                conn.execute("PRAGMA synchronous=FULL")
                conn.executescript(_SCHEMA)
                # Hash-chain columns (Section 5): added by migration so
                # existing logs keep working - their rows stay legacy
                # (NULL hashes) and the chain anchors at the first new row.
                cols = {r[1] for r in conn.execute("PRAGMA table_info(investigation_runs)")}
                for col, typ in (("prev_hash", "TEXT"), ("entry_hash", "TEXT"),
                                 ("actor", "TEXT"), ("chain_version", "INTEGER")):
                    if col not in cols:
                        conn.execute(f"ALTER TABLE investigation_runs ADD COLUMN {col} {typ}")
                conn.commit()
                _INITIALIZED.add(key)
    return conn


_CHAIN_FIELDS = ("recorded_at", "case_id", "customer_id", "input_hash",
                 "policy_version", "decision", "reasons_json",
                 "risk_signals_json", "behavior_signals_json", "llm_model",
                 "justification_json", "validation_ok", "validation_errors_json")
# Chain v2 adds the actor (who/what produced the run - the audit
# trail's attribution, SEC 17a-4 shape) to the hashed content. Rows
# written under v1 keep verifying under the v1 field set.
_CHAIN_FIELDS_V2 = _CHAIN_FIELDS + ("actor",)


def _entry_hash(prev_hash: Optional[str], row: Dict[str, Any],
                fields=_CHAIN_FIELDS) -> str:
    """Hash of one audit row chained to its predecessor: editing,
    deleting or inserting history breaks every later link.

    THREAT MODEL, stated plainly (Schneier & Kelsey 1998; RFC 6962):
    an UNKEYED chain detects accidents, partial edits and deletions
    - it does not survive an attacker who holds the DB file and
    re-hashes the whole chain into a self-consistent forgery. The
    countermeasure is the anchored head: anchor_head() exports the
    chain head off the database, and verify_chain() checks the live
    chain against it. A full re-hash changes the head and fails
    against any anchor taken before the forgery."""
    canonical = json.dumps({f: row.get(f) for f in fields},
                           sort_keys=True, default=str)
    return hashlib.sha256(((prev_hash or "GENESIS") + canonical).encode("utf-8")).hexdigest()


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
        # Chain to the current tail inside the same transaction: two
        # racing appends serialise on the write lock, so the chain
        # can never fork.
        last = conn.execute(
            "SELECT entry_hash FROM investigation_runs ORDER BY run_id DESC LIMIT 1").fetchone()
        prev_hash = last[0] if last else None
        row["actor"] = final_state.get("actor") or "pipeline"
        row["chain_version"] = 2
        row["prev_hash"] = prev_hash
        row["entry_hash"] = _entry_hash(prev_hash, row, _CHAIN_FIELDS_V2)
        cur = conn.execute(
            "INSERT INTO investigation_runs (recorded_at, case_id, customer_id, input_hash,"
            " policy_version, decision, reasons_json, risk_signals_json, behavior_signals_json,"
            " llm_model, justification_json, validation_ok, validation_errors_json,"
            " prev_hash, entry_hash, actor, chain_version)"
            " VALUES (:recorded_at, :case_id, :customer_id, :input_hash, :policy_version,"
            " :decision, :reasons_json, :risk_signals_json, :behavior_signals_json, :llm_model,"
            " :justification_json, :validation_ok, :validation_errors_json,"
            " :prev_hash, :entry_hash, :actor, :chain_version)",
            row,
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def _anchor_path(db_path: Optional[Path] = None) -> Path:
    return Path(str(_db_path(db_path)) + ".anchor.json")


def anchor_head(db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Export the chain head OFF the database (RFC 6962's signed
    tree head, minus the signature infrastructure): a small JSON
    file recording how many rows existed and what the chain head
    was. Stored anywhere the DB attacker cannot also rewrite -
    another machine, a repo, an email - it converts verify_chain
    from "trust the file" into "verify against the anchored head":
    a full re-hash forgery changes the head and fails."""
    conn = _connect(db_path)
    try:
        total = conn.execute("SELECT COUNT(*) FROM investigation_runs").fetchone()[0]
        head = conn.execute(
            "SELECT entry_hash FROM investigation_runs WHERE entry_hash IS NOT NULL "
            "ORDER BY run_id DESC LIMIT 1").fetchone()
    finally:
        conn.close()
    anchor = {"total_rows": total, "head_hash": head[0] if head else None,
              "anchored_at": datetime.now(timezone.utc).isoformat()}
    _anchor_path(db_path).write_text(json.dumps(anchor, indent=1))
    return anchor


def verify_chain(db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Prove the audit log's history is untampered: every chained row
    must hash to its recorded entry_hash and link to its predecessor.
    Legacy rows (written before chaining) are counted, not failed;
    the chain anchors at the first chained row. When an anchor file
    exists (see anchor_head), the head at the anchored row count
    must also match it - that is what defeats a full re-hash."""
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            "SELECT run_id, prev_hash, entry_hash, chain_version, actor, " +
            ", ".join(_CHAIN_FIELDS) +
            " FROM investigation_runs ORDER BY run_id").fetchall()
    finally:
        conn.close()
    legacy = chained = 0
    prev: Optional[str] = None
    anchored = False
    head_at: Dict[int, Optional[str]] = {}
    for idx, r in enumerate(rows, start=1):
        run_id, prev_hash, entry_hash = r[0], r[1], r[2]
        head_at[idx] = entry_hash if entry_hash is not None else prev
        if entry_hash is None:
            if anchored:
                return {"ok": False, "checked": chained, "legacy_rows": legacy,
                        "first_bad_run_id": run_id,
                        "reason": "unchained row after the chain started"}
            legacy += 1
            continue
        anchored = True
        row = dict(zip(_CHAIN_FIELDS, r[5:]))
        row["actor"] = r[4]
        fields = _CHAIN_FIELDS_V2 if (r[3] or 1) >= 2 else _CHAIN_FIELDS
        if prev is not None and prev_hash != prev:
            return {"ok": False, "checked": chained, "legacy_rows": legacy,
                    "first_bad_run_id": run_id, "reason": "prev_hash does not link to predecessor"}
        if _entry_hash(prev_hash, row, fields) != entry_hash:
            return {"ok": False, "checked": chained, "legacy_rows": legacy,
                    "first_bad_run_id": run_id, "reason": "entry_hash mismatch - row content was altered"}
        prev = entry_hash
        chained += 1
    result: Dict[str, Any] = {"ok": True, "checked": chained, "legacy_rows": legacy,
                              "first_bad_run_id": None, "reason": None}
    anchor_file = _anchor_path(db_path)
    if anchor_file.exists():
        anchor = json.loads(anchor_file.read_text())
        n = anchor["total_rows"]
        head_ok = n <= len(rows) and head_at.get(n) == anchor["head_hash"]
        result["anchor"] = {"total_rows": n, "head_matches": bool(head_ok),
                            "anchored_at": anchor.get("anchored_at")}
        if not head_ok:
            result.update({"ok": False,
                           "reason": "chain head does not match the anchored head - "
                                     "history was rewritten and re-hashed, or rows were lost"})
    return result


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
