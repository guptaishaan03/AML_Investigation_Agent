"""Build (or rebuild) the RAG index from repository content.

Run:  python -m agent.rag.build
Deterministic with the default hashing embedder: same repo content, same
index, every time. The index is a runtime artifact (agent/eval_results/
rag_index.db); this builder is the deliverable.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Optional

from .embeddings import get_embedder
from .knowledge import build_documents
from .store import upsert


def build_index(db_path: Optional[Path] = None) -> int:
    docs = build_documents()
    embedder = get_embedder()
    vectors = embedder.embed([f"{d['title']}. {d['text']}" for d in docs])
    n = upsert(docs, vectors, db_path=db_path)
    # Provenance stamp: which dataset this index was built from, so a
    # stale index (cases moved on, index didn't) is detectable instead
    # of silent - the registry's drift check reads this sidecar.
    from ..registry import dataset_fingerprint
    from .store import DEFAULT_DB
    meta_path = (Path(db_path) if db_path else DEFAULT_DB).with_suffix(".meta.json")
    meta_path.write_text(json.dumps(
        {"dataset_fingerprint": dataset_fingerprint(), "documents": n,
         "embedder": embedder.name}, indent=1))
    print(f"indexed {n} documents with {embedder.name} "
          f"({sum(1 for d in docs if d['kind'] == 'typology')} typologies, "
          f"{sum(1 for d in docs if d['kind'] == 'policy')} policy clauses, "
          f"{sum(1 for d in docs if d['kind'] == 'precedent')} precedents)")
    return n


if __name__ == "__main__":
    sys.exit(0 if build_index() else 1)
