"""Score arm S4 (Round 8): the grouped v2 extraction (3 calls per
case, every score carrying its evidence) under the EXACT protocol
that scored S3 in run_semantic_llm.py - same bench harness, same
zrank fusion of mechanical + semantic facts, same RRF with the
hashing text rank, same majority rule. The only difference is the
cache the factors are read from.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))

CACHE = ROOT / "evals" / "results" / "semantic-llm-v2.jsonl"


def main() -> int:
    from run_semantic_llm import FIELDS
    done = {}
    for line in CACHE.read_text().splitlines():
        if line.strip():
            row = json.loads(line)
            done[row["case_id"]] = row["factors"]
    from bench_embedders import CASES, queries_for, cosine_rank
    from bench_round2 import doc_text, majority, PREC_IDS, PRECS
    from bench_round5 import meta_of
    from bench_round6 import zrank
    from agent.rag.embeddings import HashingEmbedder
    from agent.rag.facts import case_facts

    missing = [c["case_id"] for c in CASES if c["case_id"] not in done]
    if missing:
        print(f"cache incomplete: {len(done)}/{len(CASES)}; missing {missing[:5]}")
        return 1
    bad = [cid for cid, f in done.items() if set(f) != set(FIELDS)]
    if bad:
        print(f"rows with incomplete factor sets: {bad[:5]}")
        return 1
    sem = [[float(done[c["case_id"]][f]) for f in FIELDS] for c in CASES]
    mech = [case_facts(c) for c in CASES]
    scenarios = [c["alerts"][0]["scenario"] for c in CASES]
    ids = [c["case_id"] for c in CASES]
    rank_both = zrank([m + s for m, s in zip(mech, sem)], scenarios, None)
    hash_embed = HashingEmbedder().embed
    prec_vecs = [hash_embed([doc_text(d)])[0] for d in PRECS]
    agree = 0
    for qi, case in enumerate(CASES):
        _, expanded, _ = queries_for(case)
        qv = hash_embed([expanded])[0]
        hash_rank = [PREC_IDS[i].split(":", 1)[1] for i in cosine_rank(qv, prec_vecs)
                     if PREC_IDS[i] != f"precedent:{case['case_id']}"]
        fact_ids = [ids[j] for j in rank_both(qi)]
        fused = {}
        for rank in (fact_ids[:20], hash_rank[:20]):
            for r, i in enumerate(rank):
                fused[i] = fused.get(i, 0.0) + 1.0 / (60 + r)
        top = sorted(fused, key=lambda i: -fused[i])[:5]
        if majority([meta_of(i) for i in top], case):
            agree += 1
    n = len(CASES)
    print(f"S4 mechanical + v2 grouped LLM facts  {agree}/{n} = {agree / n:.1%}")
    print("bar: S3 single-call LLM facts          147/151 = 97.4%")
    print("bar: F3 mechanical facts only          146/151 = 96.7%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
