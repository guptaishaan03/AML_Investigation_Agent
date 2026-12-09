"""Section 10: batch enqueue keeps enqueue's semantics (escalate-
side only, idempotent per case) at one commit per batch; sparse
two-pass search returns identical rankings to the dense scan."""
import sqlite3
from array import array

from agent.rag import store
from agent.review.review_queue import enqueue_many, list_pending


def test_enqueue_many_semantics(tmp_path):
    db = tmp_path / "q.db"
    items = [("CASE-1", "ESCALATE_L2", {"a": 1}),
             ("CASE-2", "CLOSE_NO_ACTION", {"a": 2}),   # not queued
             ("CASE-3", "SAR_REVIEW_L2", {"a": 3})]
    ids = enqueue_many(items, db_path=db)
    assert sorted(ids) == ["Q-CASE-1", "Q-CASE-3"]
    assert len(list_pending(db_path=db)) == 2
    # idempotent: the same batch again adds nothing
    enqueue_many(items, db_path=db)
    assert len(list_pending(db_path=db)) == 2


def test_sparse_search_matches_dense(tmp_path):
    docs = [{"doc_id": f"d{i}", "kind": "precedent", "title": f"t{i}",
             "text": f"text {i}", "meta": {}} for i in range(6)]
    vecs = []
    for i in range(6):
        v = array("f", [0.0] * 8)
        v[i % 8] = 1.0
        v[(i + 1) % 8] = 0.5
        vecs.append(v)
    db = tmp_path / "rag.db"
    store.upsert(docs, vecs, db_path=db)
    q = vecs[3]
    sparse_hits = [(h["doc_id"], h["score"]) for h in store.search(q, k=3, db_path=db)]
    conn = sqlite3.connect(db)
    conn.execute("UPDATE rag_docs SET vec_sparse = NULL")
    conn.commit(); conn.close()
    dense_hits = [(h["doc_id"], h["score"]) for h in store.search(q, k=3, db_path=db)]
    assert sparse_hits == dense_hits
    assert sparse_hits[0][0] == "d3"
