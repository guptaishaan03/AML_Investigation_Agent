"""Round 2 of the embedder bake-off: WHY do dense models fail precedents?

Round 1 (bench_embedders.py): hashing 90.7% agreement; MiniLM 69.5%;
bge-small 65.6% - while both dense models scored typology 100%.
Hypotheses tested here:
  H1 gate scale: dense similarities are high, so the confidence gate
     (calibrated on hashing's low scores) stops at attempt 1 and the
     multi-attempt best-pack selection never engages.
     Arm: minilm-bestof3 (no early stop, best-confidence pack wins).
  H2 query choice: the expanded query alone serves precedents better.
     Arm: minilm-expanded (single expanded query).
  H3 joint pair reading rescues precision: a cross-encoder reranking
     the hashing first stage's top-20 can catch the small decisive
     differences (documents line, refund destination) that pooled
     vectors wash out. Arm: hash+rerank.
  H4 same rerank on the dense first stage. Arm: minilm+rerank.

Run:  ~/workspace/.venvs/nlp/bin/python evals/bench_round2.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))

from bench_embedders import CASES, TYPOS, PRECS, queries_for, cosine_rank, st_embedder  # noqa: E402
from agent.rag.embeddings import HashingEmbedder  # noqa: E402
from agent.rag.retriever import _confidence, ESCALATE_SIDE  # noqa: E402

PREC_IDS = [d["doc_id"] for d in PRECS]


def doc_text(d):
    return f"{d['title']}. {d['text']}"


def majority(pack_meta, case):
    classes = ["esc" if m.get("decision") in ESCALATE_SIDE else "dis" for m in pack_meta]
    maj = max(set(classes), key=classes.count)
    return maj == ("esc" if case["expected"]["decision"] in ESCALATE_SIDE else "dis")


def run_dense_variant(embed_fn, mode, label):
    prec_vecs = [embed_fn([doc_text(d)])[0] for d in PRECS]
    agree = 0
    for case in CASES:
        qs = queries_for(case)
        if mode == "expanded":
            cand = [qs[1]]
        else:
            cand = list(qs)
        best, best_conf = None, -1.0
        for q in cand:
            qv = embed_fn([q])[0]
            ranked = [i for i in cosine_rank(qv, prec_vecs) if PREC_IDS[i] != f"precedent:{case['case_id']}"][:5]
            pack = [{"meta": PRECS[i]["meta"], "score": sum(a * b for a, b in zip(qv, prec_vecs[i]))} for i in ranked]
            conf = _confidence(pack)
            if conf > best_conf:
                best, best_conf = pack, conf
        if majority([p["meta"] for p in best], case):
            agree += 1
    print(f"{label:16s} precedent agreement {agree}/{len(CASES)} = {agree / len(CASES):.1%}")


def run_rerank(embed_fn, label, top_n=20):
    from sentence_transformers import CrossEncoder
    ce = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
    prec_vecs = [embed_fn([doc_text(d)])[0] for d in PRECS]
    prec_texts = [doc_text(d) for d in PRECS]
    agree = 0
    for case in CASES:
        _, expanded, _ = queries_for(case)
        qv = embed_fn([expanded])[0]
        cand = [i for i in cosine_rank(qv, prec_vecs) if PREC_IDS[i] != f"precedent:{case['case_id']}"][:top_n]
        scores = ce.predict([(expanded, prec_texts[i]) for i in cand])
        top5 = [cand[i] for i in sorted(range(len(cand)), key=lambda j: -scores[j])[:5]]
        if majority([PRECS[i]["meta"] for i in top5], case):
            agree += 1
    print(f"{label:16s} precedent agreement {agree}/{len(CASES)} = {agree / len(CASES):.1%}")


def main():
    minilm = st_embedder("sentence-transformers/all-MiniLM-L6-v2")
    run_dense_variant(minilm, "bestof3", "minilm-bestof3")
    run_dense_variant(minilm, "expanded", "minilm-expanded")
    run_rerank(HashingEmbedder().embed, "hash+rerank")
    run_rerank(minilm, "minilm+rerank")


if __name__ == "__main__":
    main()
