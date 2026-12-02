"""SQLite vector store for the RAG layer.

Deliberately boring storage: documents and their float32 vectors in one
table, brute-force cosine at query time. At this corpus size (~150 docs)
that is exact, fast (<10ms), and dependency-free; the interface (upsert /
search) is the seam where a real ANN index (sqlite-vec, FAISS, pgvector)
drops in when a deployment outgrows it. Same WAL/busy-timeout pragmas as
the other stores (Chunk 2)."""
from __future__ import annotations

import json
import sqlite3
from array import array
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

BASE_DIR = Path(__file__).resolve().parents[2]
DEFAULT_DB = BASE_DIR / "agent" / "eval_results" / "rag_index.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS rag_docs (
    doc_id TEXT PRIMARY KEY,
    kind   TEXT NOT NULL,
    title  TEXT NOT NULL,
    text   TEXT NOT NULL,
    meta_json TEXT,
    vec    BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_rag_kind ON rag_docs(kind);
"""

# One-time-per-process initialisation: racing connections on a fresh file
# can fail at the journal_mode pragma / schema creation with "database is
# locked" before busy_timeout ever applies (observed flake under an
# 8-thread append test). WAL + schema are set once per path, under a lock;
# every connection still gets busy_timeout for write waits.
import threading as _threading
_INIT_LOCK = _threading.Lock()
_INITIALIZED: set = set()



def _connect(db_path: Optional[Path] = None) -> sqlite3.Connection:
    path = Path(db_path) if db_path else DEFAULT_DB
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


def upsert(docs: List[Dict[str, Any]], vectors: Sequence[array],
           db_path: Optional[Path] = None) -> int:
    conn = _connect(db_path)
    try:
        conn.executemany(
            "INSERT OR REPLACE INTO rag_docs (doc_id, kind, title, text, meta_json, vec)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            [(d["doc_id"], d["kind"], d["title"], d["text"],
              json.dumps(d.get("meta", {})), bytes(v)) for d, v in zip(docs, vectors)])
        conn.commit()
        return len(docs)
    finally:
        conn.close()


def count(db_path: Optional[Path] = None) -> int:
    conn = _connect(db_path)
    try:
        return conn.execute("SELECT COUNT(*) FROM rag_docs").fetchone()[0]
    finally:
        conn.close()


def search(query_vec: array, k: int = 5, kind: Optional[str] = None,
           exclude_doc_id: Optional[str] = None,
           db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Top-k by cosine similarity (vectors are unit-normalised: dot = cosine)."""
    conn = _connect(db_path)
    try:
        q = "SELECT doc_id, kind, title, text, meta_json, vec FROM rag_docs"
        args: List[Any] = []
        if kind:
            q += " WHERE kind = ?"
            args.append(kind)
        rows = conn.execute(q, args).fetchall()
    finally:
        conn.close()
    scored = []
    for doc_id, knd, title, text, meta_json, blob in rows:
        if doc_id == exclude_doc_id:
            continue
        vec = array("f")
        vec.frombytes(blob)
        score = sum(a * b for a, b in zip(query_vec, vec))
        scored.append({"doc_id": doc_id, "kind": knd, "title": title, "text": text,
                       "meta": json.loads(meta_json or "{}"), "score": round(score, 4)})
    scored.sort(key=lambda r: -r["score"])
    return scored[:k]
