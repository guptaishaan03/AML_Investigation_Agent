"""Optional cross-encoder reranker - the 'AI judge' stage.

Decision (embedder bake-off follow-up, user-directed): production
precedent retrieval is word-matching (hashing) FIRST STAGE plus this
judge as the second stage. On today's 151-case bench the judge is
neutral (agreement 90.1% vs 90.7% word-matching alone - inside noise),
but the bench is small and deliberately lookalike-heavy; the judge
reads a query and a candidate TOGETHER, which is the mechanism expected
to earn its keep as the case library grows more diverse at scale.

The judge is therefore wired but OPTIONAL: it activates only when
AML_RERANK_MODEL names a sentence-transformers CrossEncoder model
(e.g. cross-encoder/ms-marco-MiniLM-L-6-v2). Without it, retrieval is
exactly the measured offline path - CI never needs torch.
"""
from __future__ import annotations

import os
from typing import Any, Dict, List, Optional


class CrossEncoderReranker:
    def __init__(self, model_name: str):
        from sentence_transformers import CrossEncoder  # lazy: heavy dep
        self.name = model_name
        self._model = CrossEncoder(model_name)

    def rerank(self, query: str, docs: List[Dict[str, Any]], k: int = 5) -> List[Dict[str, Any]]:
        if not docs:
            return docs
        pairs = [(query, f"{d['title']}. {d['text']}") for d in docs]
        scores = self._model.predict(pairs)
        order = sorted(range(len(docs)), key=lambda i: -float(scores[i]))
        out = []
        for i in order[:k]:
            d = dict(docs[i])
            d["rerank_score"] = round(float(scores[i]), 4)
            out.append(d)
        return out


_RERANKER: Optional[CrossEncoderReranker] = None
_TRIED = False


def get_reranker() -> Optional[CrossEncoderReranker]:
    """The configured judge, or None. Constructed once, lazily."""
    global _RERANKER, _TRIED
    if _TRIED:
        return _RERANKER
    _TRIED = True
    model = os.environ.get("AML_RERANK_MODEL", "").strip()
    if model:
        _RERANKER = CrossEncoderReranker(model)
    return _RERANKER
