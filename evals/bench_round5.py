"""Round 5: fact-based precedent matching.

Rounds 1-4 established that the residual precedent errors are
lookalike twins: prose near-identical, facts different (a verified
document exists, the refund went to a stranger, the money sat in the
$9-10k band). This round ignores prose entirely and ranks precedents
by distance over structured facts computed from each case's own
alerted, de-duplicated ledger - the same facts the reviewer uses.

  F1 facts only (scenario mismatch adds distance)
  F2 facts, hard-filtered to the same scenario
  F3 rank fusion of F1 with the production hashing rank

Run:  ~/workspace/.venvs/api/bin/python evals/bench_round5.py
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))

from bench_embedders import CASES, PRECS, queries_for, cosine_rank  # noqa: E402
from bench_round2 import doc_text, majority, PREC_IDS  # noqa: E402
from agent.rag.embeddings import HashingEmbedder  # noqa: E402
from agent.reviewer.auto_reviewer import VERIFIED_DOC_TYPES as VERIFIED_TYPES  # noqa: E402

BY_ID = {c["case_id"]: c for c in CASES}


def facts(case):
    seen, ledger = set(), []
    for t in case["ledger"]:
        if t["txn_id"] not in seen:
            seen.add(t["txn_id"])
            ledger.append(t)
    alert_ids = {tid for a in case["alerts"] for tid in a["alerted_txn_ids"]}
    alerted = [t for t in ledger if t["txn_id"] in alert_ids] or ledger
    credits = [t for t in alerted if t["direction"] == "credit"]
    debits = [t for t in alerted if t["direction"] == "debit"]
    tc = sum(t["amount"] for t in credits)
    td = sum(t["amount"] for t in debits)
    payers = {t["counterparty"] for t in ledger if t["direction"] == "credit"}
    cp_all = {t["counterparty"] for t in alerted}
    docs = case.get("documents", [])
    dates = sorted(t["date"] for t in alerted)
    from datetime import date
    span = (date.fromisoformat(dates[-1]) - date.fromisoformat(dates[0])).days if len(dates) > 1 else 0
    return [
        len(credits),                                        # alerted credit count
        len(debits),                                         # alerted debit count
        math.log1p(tc),                                      # alerted credit volume
        math.log1p(td),                                      # alerted debit volume
        td / (tc + 1.0),                                     # outflow ratio
        sum(1 for t in credits if 9000 <= t["amount"] < 10000),   # band credits
        sum(1 for t in credits if 3000 <= t["amount"] < 10000),   # sub-threshold credits
        math.log1p(max((t["amount"] for t in alerted), default=0.0)),
        len(cp_all),                                         # distinct counterparties
        sum(1 for t in credits if "CASH" in t["counterparty"].upper()) / max(len(credits), 1),
        1.0 if any(d["type"] in VERIFIED_TYPES for d in docs) else 0.0,   # verified doc
        sum(1 for d in docs if d["type"] in VERIFIED_TYPES),
        1.0 if any(d["type"] == "customer_note" for d in docs) else 0.0,  # asserted note
        1.0 if any(t["counterparty"] not in payers for t in debits) else 0.0,  # paid a stranger
        1.0 if cp_all & payers and any(
            t["counterparty"] in {d["counterparty"] for d in debits} for t in credits) else 0.0,  # circular
        float(span),                                         # pattern span in days
    ]


FEATURES = {c["case_id"]: facts(c) for c in CASES}
DIMS = len(next(iter(FEATURES.values())))
MEANS = [sum(FEATURES[c][i] for c in FEATURES) / len(FEATURES) for i in range(DIMS)]
STDS = []
for i in range(DIMS):
    var = sum((FEATURES[c][i] - MEANS[i]) ** 2 for c in FEATURES) / len(FEATURES)
    STDS.append(math.sqrt(var) or 1.0)


def dist(a_id, b_id, scenario_penalty=2.0):
    a, b = FEATURES[a_id], FEATURES[b_id]
    d = sum(((a[i] - b[i]) / STDS[i]) ** 2 for i in range(DIMS))
    if BY_ID[a_id]["alerts"][0]["scenario"] != BY_ID[b_id]["alerts"][0]["scenario"]:
        d += scenario_penalty ** 2
    return math.sqrt(d)


def rank_facts(case, same_scenario_only=False):
    cid = case["case_id"]
    scen = case["alerts"][0]["scenario"]
    ids = [c["case_id"] for c in CASES if c["case_id"] != cid]
    if same_scenario_only:
        same = [i for i in ids if BY_ID[i]["alerts"][0]["scenario"] == scen]
        if len(same) >= 5:
            ids = same
    return sorted(ids, key=lambda i: dist(cid, i))


def meta_of(case_id):
    return {"decision": BY_ID[case_id]["expected"]["decision"]}


def main():
    hash_embed = HashingEmbedder().embed
    prec_vecs = [hash_embed([doc_text(d)])[0] for d in PRECS]
    prec_index = {pid: i for i, pid in enumerate(PREC_IDS)}
    agree = {"F1": 0, "F2": 0, "F3": 0}
    for case in CASES:
        cid = case["case_id"]
        f1 = rank_facts(case)
        if majority([meta_of(i) for i in f1[:5]], case):
            agree["F1"] += 1
        f2 = rank_facts(case, same_scenario_only=True)
        if majority([meta_of(i) for i in f2[:5]], case):
            agree["F2"] += 1
        # F3: RRF of fact rank and hashing rank
        _, expanded, _ = queries_for(case)
        qv = hash_embed([expanded])[0]
        hash_rank = [PREC_IDS[i].split(":", 1)[1] for i in cosine_rank(qv, prec_vecs)
                     if PREC_IDS[i] != f"precedent:{cid}"]
        fused = {}
        for rank in (f1[:20], hash_rank[:20]):
            for r, i in enumerate(rank):
                fused[i] = fused.get(i, 0.0) + 1.0 / (60 + r)
        top = sorted(fused, key=lambda i: -fused[i])[:5]
        if majority([meta_of(i) for i in top], case):
            agree["F3"] += 1
    n = len(CASES)
    for k, label in (("F1", "F1 facts only"), ("F2", "F2 facts, same scenario"), ("F3", "F3 facts + hashing fusion")):
        print(f"{label:28s} precedent agreement {agree[k]}/{n} = {agree[k] / n:.1%}")


if __name__ == "__main__":
    main()
