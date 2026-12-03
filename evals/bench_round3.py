"""Round 3: is the judge the wrong shape for our task?

The wired judge (cross-encoder/ms-marco-MiniLM-L-6-v2) is trained for
QUERY -> DOCUMENT matching (web search: a short question, a passage).
Our precedent task is CASE -> CASE: two symmetric case summaries.
Round 2 measured the MS MARCO judge at 90.1% - no gain over the 90.7%
first stage - consistent with a task mismatch.

This round benchmarks judges trained for symmetric text-pair
similarity (STS-B cross-encoders) in the identical slot: hashing
first stage top-20, judge re-orders, top-5 majority class decides.

Run:  ~/workspace/.venvs/nlp/bin/python evals/bench_round3.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))

from bench_embedders import CASES, PRECS, queries_for, cosine_rank  # noqa: E402
from bench_round2 import doc_text, majority, PREC_IDS  # noqa: E402
from agent.rag.embeddings import HashingEmbedder  # noqa: E402


def run_judge(model_name, label, top_n=20):
    from sentence_transformers import CrossEncoder
    ce = CrossEncoder(model_name)
    embed = HashingEmbedder().embed
    prec_vecs = [embed([doc_text(d)])[0] for d in PRECS]
    prec_texts = [doc_text(d) for d in PRECS]
    agree = 0
    for case in CASES:
        _, expanded, _ = queries_for(case)
        qv = embed([expanded])[0]
        cand = [i for i in cosine_rank(qv, prec_vecs) if PREC_IDS[i] != f"precedent:{case['case_id']}"][:top_n]
        scores = ce.predict([(expanded, prec_texts[i]) for i in cand])
        top5 = [cand[i] for i in sorted(range(len(cand)), key=lambda j: -float(scores[j]))[:5]]
        if majority([PRECS[i]["meta"] for i in top5], case):
            agree += 1
    print(f"{label:22s} precedent agreement {agree}/{len(CASES)} = {agree / len(CASES):.1%}")


if __name__ == "__main__":
    # cross-encoder/stsb-distilbert-base does not exist on the Hub
    # (verified 2026-12-02); the roberta STSB judges are the real arms.
    run_judge("cross-encoder/stsb-roberta-base", "stsb-roberta judge")
