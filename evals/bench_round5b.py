"""Round 5b: robustness of the fact-based win before adopting it.

- vote size k = 3 / 5 / 7 for the F3 fusion
- per-scenario agreement for F3 vs the production hashing rank
- F4: the MS MARCO judge, but finally handed the FACT pool (top-20)

Run:  api venv for the first part; the F4 part needs the nlp venv
(sentence-transformers). Run with the nlp venv to get everything.
"""
from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))

from bench_embedders import CASES, PRECS, queries_for, cosine_rank  # noqa: E402
from bench_round2 import doc_text, majority, PREC_IDS  # noqa: E402
from bench_round5 import rank_facts, meta_of, BY_ID  # noqa: E402
from agent.rag.embeddings import HashingEmbedder  # noqa: E402


def main():
    hash_embed = HashingEmbedder().embed
    prec_vecs = [hash_embed([doc_text(d)])[0] for d in PRECS]
    prec_text = {PREC_IDS[i].split(":", 1)[1]: doc_text(PRECS[i]) for i in range(len(PRECS))}
    ks = {3: 0, 5: 0, 7: 0}
    f4 = 0
    per_scen_f3, per_scen_hash, per_n = defaultdict(int), defaultdict(int), defaultdict(int)
    ce = None
    try:
        from sentence_transformers import CrossEncoder
        ce = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
    except Exception:
        print("(no sentence-transformers in this venv - F4 skipped)")
    for case in CASES:
        cid = case["case_id"]
        scen = case["alerts"][0]["scenario"]
        per_n[scen] += 1
        f1 = rank_facts(case)
        _, expanded, _ = queries_for(case)
        qv = hash_embed([expanded])[0]
        hash_rank = [PREC_IDS[i].split(":", 1)[1] for i in cosine_rank(qv, prec_vecs)
                     if PREC_IDS[i] != f"precedent:{cid}"]
        if majority([meta_of(i) for i in hash_rank[:5]], case):
            per_scen_hash[scen] += 1
        fused = {}
        for rank in (f1[:20], hash_rank[:20]):
            for r, i in enumerate(rank):
                fused[i] = fused.get(i, 0.0) + 1.0 / (60 + r)
        fused_rank = sorted(fused, key=lambda i: -fused[i])
        for k in ks:
            if majority([meta_of(i) for i in fused_rank[:k]], case):
                ks[k] += 1
        if majority([meta_of(i) for i in fused_rank[:5]], case):
            per_scen_f3[scen] += 1
        if ce is not None:
            pool = f1[:20]
            scores = ce.predict([(expanded, prec_text[i]) for i in pool])
            top = [pool[j] for j in sorted(range(len(pool)), key=lambda j: -float(scores[j]))[:5]]
            if majority([meta_of(i) for i in top], case):
                f4 += 1
    n = len(CASES)
    for k, v in ks.items():
        print(f"F3 fusion, vote k={k}: {v}/{n} = {v / n:.1%}")
    if ce is not None:
        print(f"F4 fact pool + judge:  {f4}/{n} = {f4 / n:.1%}")
    print("\nper-scenario (hashing -> F3):")
    for scen in sorted(per_n):
        print(f"  {scen:28s} {per_scen_hash[scen]}/{per_n[scen]} -> {per_scen_f3[scen]}/{per_n[scen]}")


if __name__ == "__main__":
    main()
