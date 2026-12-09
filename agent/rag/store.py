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
                cols = {r[1] for r in conn.execute("PRAGMA table_info(rag_docs)")}
                if "vec_sparse" not in cols:
                    conn.execute("ALTER TABLE rag_docs ADD COLUMN vec_sparse TEXT")
                    conn.commit()
                _INITIALIZED.add(key)
    return conn


def _sparse(vec: array) -> str:
    """The non-zero dims of a vector as JSON. Hashing embeddings are
    mostly zeros, so the sparse form is small and the dot product
    over it is exact - the same cosine, computed only where the
    document vector is non-zero (Section 10 scale fix)."""
    return json.dumps({str(i): round(float(x), 6) for i, x in enumerate(vec) if x != 0.0})


def upsert(docs: List[Dict[str, Any]], vectors: Sequence[array],
           db_path: Optional[Path] = None) -> int:
    conn = _connect(db_path)
    try:
        conn.executemany(
            "INSERT OR REPLACE INTO rag_docs (doc_id, kind, title, text, meta_json, vec, vec_sparse)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(d["doc_id"], d["kind"], d["title"], d["text"],
              json.dumps(d.get("meta", {})), bytes(v), _sparse(v))
             for d, v in zip(docs, vectors)])
        conn.commit()
        return len(docs)
    finally:
        conn.close()


def fetch_docs(doc_ids: Sequence[str], db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Full rows for the named docs, in the order requested (missing skipped)."""
    if not doc_ids:
        return []
    conn = _connect(db_path)
    try:
        marks = ",".join("?" for _ in doc_ids)
        rows = conn.execute(
            f"SELECT doc_id, kind, title, text, meta_json FROM rag_docs WHERE doc_id IN ({marks})",
            list(doc_ids)).fetchall()
    finally:
        conn.close()
    by_id = {r[0]: {"doc_id": r[0], "kind": r[1], "title": r[2], "text": r[3],
                    "meta": json.loads(r[4] or "{}"), "score": 0.0} for r in rows}
    return [by_id[d] for d in doc_ids if d in by_id]


def all_doc_meta(kind: str, db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    """doc_id + meta for every doc of a kind (no vectors, no text)."""
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            "SELECT doc_id, meta_json FROM rag_docs WHERE kind = ?", (kind,)).fetchall()
    finally:
        conn.close()
    return [{"doc_id": r[0], "meta": json.loads(r[1] or "{}")} for r in rows]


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
        # Pass 1 (light): score from the vectors alone. Fetching the
        # full text and metadata for every row in the corpus was
        # most of the remaining latency at 15k docs - the winners
        # are the only rows whose text anyone reads.
        q = "SELECT doc_id, vec, vec_sparse FROM rag_docs"
        args: List[Any] = []
        if kind:
            q += " WHERE kind = ?"
            args.append(kind)
        rows = conn.execute(q, args).fetchall()
        scored = []
        for doc_id, blob, sparse_json in rows:
            if doc_id == exclude_doc_id:
                continue
            if sparse_json:
                # Exact dot over the non-zero dims only - identical
                # ranking, work proportional to what the document
                # actually contains instead of the full 768 dims.
                sparse = json.loads(sparse_json)
                score = sum(query_vec[int(i)] * v for i, v in sparse.items())
            else:
                vec = array("f")
                vec.frombytes(blob)
                score = sum(a * b for a, b in zip(query_vec, vec))
            scored.append((doc_id, round(score, 4)))
        scored.sort(key=lambda r: -r[1])
        winners = scored[:k]
        # Pass 2 (full rows, winners only), in ranked order.
        full = {d["doc_id"]: d for d in fetch_docs([w[0] for w in winners], db_path=db_path)}
        out = []
        for doc_id, score in winners:
            d = full.get(doc_id)
            if d is None:
                continue
            out.append({"doc_id": doc_id, "kind": d["kind"], "title": d["title"],
                        "text": d["text"], "meta": d["meta"], "score": score})
        return out
    finally:
        conn.close()
