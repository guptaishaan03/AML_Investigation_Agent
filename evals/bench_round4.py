"""Round 4: other judge strategies, aimed at the real diagnosis.

Round 3 showed two differently-trained judges tie at 90.1%: the
ceiling is the candidate set the judge may shuffle, not the judge.
So round 4 attacks the pool and the fusion, not just the judge:

  A  wider pool: hashing top-50 -> MS MARCO judge -> top-5
  B  diverse pool, no judge: reciprocal-rank fusion of hashing +
     MiniLM + bge top-20 lists -> top-5 by fused rank
  C  diverse pool + judge: fused union pool -> MS MARCO judge -> top-5
  D  score fusion: hashing top-20, final score = cosine + judge
     score (both min-max normalised per query) -> top-5

Control: production hashing top-5 = 137/151 = 90.7%.

Run:  ~/workspace/.venvs/nlp/bin/python evals/bench_round4.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))

from bench_embedders import (  # noqa: E402
    CASES, PRECS, queries_for, cosine_rank, st_embedder,
)
from bench_round2 import doc_text, majority, PREC_IDS  # noqa: E402
from agent.rag.embeddings import HashingEmbedder  # noqa: E402

PREC_TEXTS = [doc_text(d) for d in PRECS]


def loo(ranked_ids, case):
    return [i for i in ranked_ids if PREC_IDS[i] != f"precedent:{case['case_id']}"]


def report(label, agree):
    print(f"{label:34s} precedent agreement {agree}/{len(CASES)} = {agree / len(CASES):.1%}", flush=True)


def main():
    from sentence_transformers import CrossEncoder
    ce = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")

    hash_embed = HashingEmbedder().embed
    hash_vecs = [hash_embed([t])[0] for t in PREC_TEXTS]
    minilm_embed = st_embedder("sentence-transformers/all-MiniLM-L6-v2")
    minilm_vecs = minilm_embed(PREC_TEXTS)
    bge_embed = st_embedder("BAAI/bge-small-en-v1.5")
    bge_vecs = bge_embed(PREC_TEXTS)

    agree = {"A": 0, "B": 0, "C": 0, "D": 0}
    for case in CASES:
        _, expanded, _ = queries_for(case)
        hv = hash_embed([expanded])[0]
        hash_rank = loo(cosine_rank(hv, hash_vecs), case)
        mv = minilm_embed([expanded])[0]
        mini_rank = loo(cosine_rank(mv, minilm_vecs), case)
        bv = bge_embed([expanded])[0]
        bge_rank = loo(cosine_rank(bv, bge_vecs), case)

        # A: wider pool through the judge
        cand_a = hash_rank[:50]
        scores = ce.predict([(expanded, PREC_TEXTS[i]) for i in cand_a])
        top_a = [cand_a[j] for j in sorted(range(len(cand_a)), key=lambda j: -float(scores[j]))[:5]]
        if majority([PRECS[i]["meta"] for i in top_a], case):
            agree["A"] += 1

        # B: RRF fusion of the three retrievers, no judge
        fused = {}
        for rank in (hash_rank[:20], mini_rank[:20], bge_rank[:20]):
            for r, i in enumerate(rank):
                fused[i] = fused.get(i, 0.0) + 1.0 / (60 + r)
        top_b = sorted(fused, key=lambda i: -fused[i])[:5]
        if majority([PRECS[i]["meta"] for i in top_b], case):
            agree["B"] += 1

        # C: judge over the fused union pool
        pool_c = sorted(fused, key=lambda i: -fused[i])[:30]
        scores_c = ce.predict([(expanded, PREC_TEXTS[i]) for i in pool_c])
        top_c = [pool_c[j] for j in sorted(range(len(pool_c)), key=lambda j: -float(scores_c[j]))[:5]]
        if majority([PRECS[i]["meta"] for i in top_c], case):
            agree["C"] += 1

        # D: score fusion on the hashing top-20
        cand_d = hash_rank[:20]
        cos = {}
        qv = hv
        for i in cand_d:
            pv = hash_vecs[i]
            cos[i] = sum(a * b for a, b in zip(qv, pv))
        scores_d = ce.predict([(expanded, PREC_TEXTS[i]) for i in cand_d])
        ce_map = {cand_d[j]: float(scores_d[j]) for j in range(len(cand_d))}
        def norm(m):
            lo, hi = min(m.values()), max(m.values())
            return {k: (v - lo) / (hi - lo + 1e-9) for k, v in m.items()}
        fused_d = {i: norm(cos)[i] + norm(ce_map)[i] for i in cand_d}
        top_d = sorted(fused_d, key=lambda i: -fused_d[i])[:5]
        if majority([PRECS[i]["meta"] for i in top_d], case):
            agree["D"] += 1

    report("A wider pool (top-50) + judge", agree["A"])
    report("B diverse pool (RRF), no judge", agree["B"])
    report("C diverse pool + judge", agree["C"])
    report("D score fusion (cosine + judge)", agree["D"])


if __name__ == "__main__":
    main()
