"""Round 6: meaning-facts by vectors, not dictionaries.

User direction: deciding "this party is a casino / this language is a
conduit moving other people's money / this paper proves rather than
claims" is understanding, not classification - a fixed word list is
the wrong tool. So the semantic factors are computed by an embedding
model scoring case text against plain-language prototype statements
(zero-shot): no dictionary, no trained classifier. The LLM extractor
is the stronger engine behind the same seam; the embedding engine is
the one that runs offline here.

Arms (all fused with the hashing text rank, RRF, vote k=5):
  S1  16 mechanical facts + semantic facts (party kinds, conduit
      language, purpose concreteness, document proof-vs-claim,
      cover-story specificity, trade coherence)
  S2  semantic facts alone
Bar: F3 production fusion = 146/151 = 96.7%.

Run:  ~/workspace/.venvs/nlp/bin/python evals/bench_round6.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))

from bench_embedders import CASES, queries_for, cosine_rank, st_embedder  # noqa: E402
from bench_round2 import doc_text, majority, PREC_IDS, PRECS  # noqa: E402
from bench_round5 import rank_facts, meta_of, BY_ID, FEATURES  # noqa: E402
from agent.rag.embeddings import HashingEmbedder  # noqa: E402
from agent.rag.facts import case_facts  # noqa: E402

PROTOTYPES = {
    "casino": "a casino or gambling business",
    "crypto": "a cryptocurrency exchange or crypto service",
    "escrow": "a real estate escrow, title, or mortgage company",
    "lender": "a bank or lending company giving loans",
    "cashbiz": "a cash handling, money order, or cheque cashing business",
    "conduit": "settling or forwarding money on behalf of other people for a commission",
    "concrete_purpose": "a payment for a specific named business purpose such as payroll, rent, or an invoice",
    "vague_purpose": "a vague transfer with no stated purpose",
    "proof": "an independently verifiable third-party record or document",
    "claim": "the customer's own unverified explanation or note",
    "specific_story": "a specific explanation naming who paid and exactly why",
    "vague_story": "a vague generic explanation that cannot be checked",
}


def semantic_facts(case, embed, proto_vecs):
    seen, ledger = set(), []
    for t in case["ledger"]:
        if t["txn_id"] not in seen:
            seen.add(t["txn_id"])
            ledger.append(t)
    alert_ids = {tid for a in case["alerts"] for tid in a["alerted_txn_ids"]}
    alerted = [t for t in ledger if t["txn_id"] in alert_ids] or ledger
    parties = sorted({t["counterparty"] for t in alerted})
    descs = [t.get("description", "") for t in alerted if t.get("description")]

    def sim(text, proto):
        v = embed([text])[0]
        pv = proto_vecs[proto]
        return sum(a * b for a, b in zip(v, pv))

    def best_party(proto):
        return max((sim(p, proto) for p in parties), default=0.0)

    desc_conduit = max((sim(d, "conduit") for d in descs), default=0.0)
    purpose = 0.0
    if descs:
        purpose = sum(sim(d, "concrete_purpose") - sim(d, "vague_purpose") for d in descs) / len(descs)
    docs = case.get("documents", [])
    proof = claim = 0.0
    story = 0.0
    for d in docs:
        text = f"{d.get('type', '')}: {d.get('summary', '')}"
        proof = max(proof, sim(text, "proof"))
        claim = max(claim, sim(text, "claim"))
        if d.get("type") == "customer_note":
            story = sim(text, "specific_story") - sim(text, "vague_story")
    # trade coherence: occupation words vs the goods/services in descriptions
    occ = str(case.get("customer", {}).get("occupation", ""))
    coherence = 0.0
    if occ and descs:
        coherence = sim(" ".join(descs[:12]), "concrete_purpose") * 0.0 + \
            sum(a * b for a, b in zip(embed([occ])[0], embed([" ".join(descs[:12])])[0]))
    return [
        best_party("casino"), best_party("crypto"), best_party("escrow"),
        best_party("lender"), best_party("cashbiz"),
        desc_conduit, purpose, proof - claim, story, coherence,
    ]


def zrank(vectors, scenarios, query_idx_scenario):
    import math
    dims = len(vectors[0])
    means = [sum(v[i] for v in vectors) / len(vectors) for i in range(dims)]
    stds = []
    for i in range(dims):
        var = sum((v[i] - means[i]) ** 2 for v in vectors) / len(vectors)
        stds.append(math.sqrt(var) or 1.0)

    def rank(qi):
        q = vectors[qi]
        def dist(j):
            d = sum(((q[i] - vectors[j][i]) / stds[i]) ** 2 for i in range(dims))
            if scenarios[j] != scenarios[qi]:
                d += 4.0
            return d
        return sorted((j for j in range(len(vectors)) if j != qi), key=dist)
    return rank


def main():
    embed = st_embedder("sentence-transformers/all-MiniLM-L6-v2")
    proto_vecs = {k: embed([v])[0] for k, v in PROTOTYPES.items()}
    sem = [semantic_facts(c, embed, proto_vecs) for c in CASES]
    mech = [case_facts(c) for c in CASES]
    scenarios = [c["alerts"][0]["scenario"] for c in CASES]
    ids = [c["case_id"] for c in CASES]

    rank_sem = zrank(sem, scenarios, None)
    rank_both = zrank([m + s for m, s in zip(mech, sem)], scenarios, None)

    hash_embed = HashingEmbedder().embed
    prec_vecs = [hash_embed([doc_text(d)])[0] for d in PRECS]
    agree = {"S1": 0, "S2": 0}
    for qi, case in enumerate(CASES):
        _, expanded, _ = queries_for(case)
        qv = hash_embed([expanded])[0]
        hash_rank = [PREC_IDS[i].split(":", 1)[1] for i in cosine_rank(qv, prec_vecs)
                     if PREC_IDS[i] != f"precedent:{case['case_id']}"]
        for key, ranker in (("S1", rank_both), ("S2", rank_sem)):
            fact_ids = [ids[j] for j in ranker(qi)]
            fused = {}
            for rank in (fact_ids[:20], hash_rank[:20]):
                for r, i in enumerate(rank):
                    fused[i] = fused.get(i, 0.0) + 1.0 / (60 + r)
            top = sorted(fused, key=lambda i: -fused[i])[:5]
            if majority([meta_of(i) for i in top], case):
                agree[key] += 1
    n = len(CASES)
    print(f"S1 mechanical + semantic facts  {agree['S1']}/{n} = {agree['S1'] / n:.1%}")
    print(f"S2 semantic facts alone         {agree['S2']}/{n} = {agree['S2'] / n:.1%}")
    print(f"bar: F3 production fusion        146/{n} = 96.7%")


if __name__ == "__main__":
    main()
