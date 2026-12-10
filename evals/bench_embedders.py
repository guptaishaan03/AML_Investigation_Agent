"""Embedder bake-off for the RAG layer (innovation-strategy rule).

Same frozen bench, same retrieval protocol as evals/run_rag_eval.py,
leave-one-out over all cases - only the embedder changes:

  control   the production HashingEmbedder (must reproduce the
            scorecard: typology hit@3 97.4%, precedent agreement 90.7%)
  minilm    sentence-transformers all-MiniLM-L6-v2 (384d)
  bge-small BAAI/bge-small-en-v1.5 (384d)
  bge-base  BAAI/bge-base-en-v1.5 (768d, instruction prefix on queries)
  +rerank   cross-encoder/ms-marco-MiniLM-L-6-v2 reranking the best
            dense model's top-20 precedents down to the top-5

Metrics: typology hit@3 (guardrail, expanded-query track) and precedent
decision-class agreement (primary - the metric the hashing embedder
caps). Differences under ~2 points at n=151 are noise.

Run:  ~/workspace/.venvs/nlp/bin/python evals/bench_embedders.py [names...]
"""
from __future__ import annotations

import json
import math
import sys
from array import array
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.rag.embeddings import HashingEmbedder  # noqa: E402
from agent.rag.knowledge import build_documents, verbalise_case  # noqa: E402
from agent.rag.retriever import _SYNONYMS, _confidence, ESCALATE_SIDE  # noqa: E402

CASES = [json.loads(p.read_text()) for p in sorted((ROOT / "evals" / "cases").glob("*.json"))]
DOCS = build_documents()
TYPOS = [d for d in DOCS if d["kind"] == "typology"]
PRECS = [d for d in DOCS if d["kind"] == "precedent"]


def queries_for(case):
    summary = verbalise_case(case, include_outcome=False)
    scenarios = sorted({a.get("scenario", "") for a in case.get("alerts", [])})
    alerted_ids = {t for a in case.get("alerts", []) for t in a.get("alerted_txn_ids", [])}
    txns = [t for t in case.get("ledger", []) if t.get("txn_id") in alerted_ids] or case.get("ledger", [])
    ledger_terms = " ".join(sorted({f"{t.get('counterparty', '')} {t.get('description', '')}" for t in txns}))
    syn = " ".join(_SYNONYMS.get(s, "") for s in scenarios)
    return summary, f"{summary} {syn} {ledger_terms}", ledger_terms or summary


def cosine_rank(qv, vecs):
    return sorted(range(len(vecs)), key=lambda i: -sum(a * b for a, b in zip(qv, vecs[i])))


def evaluate(embed_fn, label):
    # Index-time text is "Title. text" - exactly what agent/rag/build.py embeds.
    typo_vecs = [embed_fn([f"{d['title']}. {d['text']}"])[0] for d in TYPOS]
    prec_vecs = [embed_fn([f"{d['title']}. {d['text']}"])[0] for d in PRECS]
    prec_ids = [d["doc_id"] for d in PRECS]
    hit = agree = 0
    for case in CASES:
        scen = case["alerts"][0]["scenario"]
        _, expanded, _ = queries_for(case)
        tops = cosine_rank(embed_fn([expanded])[0], typo_vecs)[:3]
        if scen in {TYPOS[i]["meta"].get("scenario") for i in tops}:
            hit += 1
        # precedent track: multi-attempt, confidence-gated, like the retriever
        best, best_conf = None, -1.0
        for q in queries_for(case):
            qv = embed_fn([q])[0]
            ranked = [i for i in cosine_rank(qv, prec_vecs) if prec_ids[i] != f"precedent:{case['case_id']}"][:5]
            pack = [{"meta": PRECS[i]["meta"], "score": sum(a * b for a, b in zip(qv, prec_vecs[i]))} for i in ranked]
            conf = _confidence(pack)
            if conf > best_conf:
                best, best_conf = pack, conf
            if conf >= 0.45:
                break
        classes = ["esc" if p["meta"].get("decision") in ESCALATE_SIDE else "dis" for p in best]
        majority = max(set(classes), key=classes.count)
        if majority == ("esc" if case["expected"]["decision"] in ESCALATE_SIDE else "dis"):
            agree += 1
    n = len(CASES)
    print(f"{label:12s} typology hit@3 {hit}/{n} = {hit / n:.1%}   precedent agreement {agree}/{n} = {agree / n:.1%}")
    return hit, agree


def st_embedder(model_name, prefix=""):
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer(model_name)

    def embed(texts):
        vecs = model.encode([prefix + t for t in texts], normalize_embeddings=True)
        return [array("f", v.tolist()) for v in vecs]
    return embed


def main():
    names = sys.argv[1:] or ["control", "minilm", "bge-small", "bge-base"]
    results = {}
    if "control" in names:
        results["control"] = evaluate(HashingEmbedder().embed, "control")
    if "minilm" in names:
        results["minilm"] = evaluate(st_embedder("sentence-transformers/all-MiniLM-L6-v2"), "minilm")
    if "bge-small" in names:
        results["bge-small"] = evaluate(st_embedder("BAAI/bge-small-en-v1.5"), "bge-small")
    if "bge-base" in names:
        results["bge-base"] = evaluate(st_embedder("BAAI/bge-base-en-v1.5"), "bge-base")
    print(json.dumps({k: {"hit3": v[0], "agree": v[1]} for k, v in results.items()}, indent=1))


if __name__ == "__main__":
    main()
