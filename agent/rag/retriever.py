"""Agentic multi-attempt retrieval over the case knowledge base.

One query is rarely the right query. The retriever behaves like an analyst
with a filing cabinet:

  Attempt 1 - the case summary (scenario, customer, key figures).
  Attempt 2 - if confidence is low, a reformulated query: the summary plus
              the ledger's own language (counterparty names, transaction
              descriptions) and typology vocabulary.
  Attempt 3 - if still low, the behavioural text alone (descriptions and
              counterparties), which matches precedents whose summaries
              were phrased differently.

Confidence is measured, not vibes: the mean similarity of the top
precedents combined with how much they agree on the decision class
(escalate-side vs dismiss). Every attempt is logged with its query kind,
top hits, and confidence, so a weak retrieval is visible in the record
instead of silently shaping it.

Doctrine: retrieval output is *evidence for the record*. It is never an
input to the policy decision or to the automated reviewer's rules.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from .embeddings import get_embedder
from .facts import FactRanker, case_facts, primary_scenario
from .semantic import semantic_factors
from .knowledge import verbalise_case
from .reranker import get_reranker
from .store import all_doc_meta, fetch_docs, search

CONFIDENCE_THRESHOLD = 0.45
ESCALATE_SIDE = {"L1_REVIEW", "ESCALATE_L2", "SAR_REVIEW_L2"}

_SYNONYMS = {
    "structuring": "sub-threshold cash deposits below the reporting threshold smurfing",
    "pass_through": "rapid movement forwarded onward minimal balance retention",
    "funnel_account": "many counterparties consolidate dispersed senders",
    "high_risk_geography": "sanctioned geography cash deposits import broker",
    "senior_exploitation": "elder senior retired wire service exploitation",
    "round_tripping": "circular flows return to origin no economic purpose",
    "dormant_reactivation": "dormant account suddenly active reactivation",
    "profile_inconsistent_burst": "burst inconsistent with profile sudden volume",
    "large_wire": "large wire transfer inconsistent profile",
    # DS_V3 / DS_V4 scenarios - the map must cover every scenario in the
    # bench; the Phase-3 audit found hit@3 at 0/4 for scenarios missing
    # from this map (mirror_trading, instrument_structuring,
    # transshipment_intermediary) before they were added.
    "mirror_trading": "offsetting buy sell same security identical amount moscow london currency conversion wash",
    "shell_layering": "shell companies chain no staff pass-through next shell skim holding",
    "trade_invoice_manipulation": "invoice paid twice over-invoicing third party pays supplier peso exchange trade",
    "money_mule": "student strangers forward commission crypto onramp recruited mule",
    "casino_redemption": "casino chips purchase minimal play cash out winnings cheque junket",
    "real_estate_placement": "escrow title property purchase consolidate senders real estate integration",
    "cuckoo_smurfing": "third party cash deposits many depositors settle debt casino unrelated depositors",
    "loan_back": "deposit matched loan disbursement related party no interest collateral own money borrowed back",
    "hawala_settlement": "hawala broker settlement cash withdrawal netting zero informal value transfer senders",
    "crypto_mixer": "mixer mixing fixed denomination round amounts sever link fresh address tumbler",
    "overpayment_refund": "overpayment excess refund third party different account overpaid mistake",
    "check_kiting": "check kite float two banks deposit covers withdrawal escalating returned check",
    "instrument_structuring": "money order cashier check purchases under 3000 recordkeeping instruments split",
    "loan_proceeds_dissipation": "program loan sba ppp luxury spend dissipation payroll purpose car dealer jewellery",
    "transshipment_intermediary": "transshipment intermediary third country goods mismatch re-export sanctions middleman logistics",
}


def _confidence(precedents: List[Dict[str, Any]]) -> float:
    if not precedents:
        return 0.0
    sims = [p["score"] for p in precedents]
    classes = [{"esc" if p["meta"].get("decision") in ESCALATE_SIDE else "dis"}
               for p in precedents]
    top_class = max(classes, key=classes.count)
    agreement = classes.count(top_class) / len(classes)
    return round((sum(sims) / len(sims)) * (0.5 + 0.5 * agreement), 4)


RETRIEVER_VERSION = "RETRIEVER_V2"  # fused fact+semantic+lexical architecture (bake-off rounds 5+7)
RRF_K = 60        # reciprocal-rank-fusion constant, both fusion stages
POOL_SIZE = 20    # candidates carried into fusion

def retrieve_for_case(case: Dict[str, Any], db_path: Optional[Path] = None,
                      k_typology: int = 3, k_precedent: int = 5,
                      k_policy: int = 3) -> Dict[str, Any]:
    """Multi-attempt retrieval for one bench-shape case. Returns the context
    pack: typologies, precedents, policy clauses, and the attempts log."""
    embedder = get_embedder()
    exclude = f"precedent:{case['case_id']}"
    summary = verbalise_case(case, include_outcome=False)
    scenarios = sorted({a.get("scenario", "") for a in case.get("alerts", [])})

    # Ledger language comes from the ALERTED transactions only: the flagged
    # behaviour is the retrieval signal; background transactions (salary,
    # rent, groceries) appear in nearly every case and dilute it. Phase-3
    # audit: alerted-only terms alone lifted typology hit@3 82.1% -> 85.4%,
    # and combined with the completed synonym map -> 97.4% on DS_V4.
    alerted_ids = {tid for a in case.get("alerts", []) for tid in a.get("alerted_txn_ids", [])}
    pattern_txns = [t for t in case.get("ledger", []) if t.get("txn_id") in alerted_ids] or case.get("ledger", [])
    ledger_terms = " ".join(sorted({
        f"{t.get('counterparty', '')} {t.get('description', '')}"
        for t in pattern_txns}))
    syn = " ".join(_SYNONYMS.get(s, "") for s in scenarios)
    queries = [
        ("summary", summary),
        ("expanded", f"{summary} {syn} {ledger_terms}"),
        ("behaviour_text", ledger_terms or summary),
    ]

    # Two tracks, because the bench measured them differently:
    # - Typology matching is a vocabulary problem. The expanded query
    #   (synonyms + the flagged transactions' own language) is the fixed
    #   track: on DS_V2 it lifted hit@3 from 87.9% to 96.7%; on DS_V4 the
    #   Phase-3 audit measured 82.1% before the synonym map covered the
    #   new scenarios and ledger terms were restricted to alerted
    #   transactions, and 97.4% after. Typology similarity scores cannot
    #   separate hits from misses, so this track is never gated.
    # - Precedent matching is an agreement problem: the multi-attempt loop
    #   below reformulates while precedent confidence is low.
    expanded_vec = embedder.embed([queries[1][1]])[0]
    typologies = search(expanded_vec, k=k_typology, kind="typology", db_path=db_path)

    attempts: List[Dict[str, Any]] = []
    best: Optional[Dict[str, Any]] = None
    for i, (kind, query) in enumerate(queries):
        qv = embedder.embed([query])[0]
        precedents = search(qv, k=k_precedent, kind="precedent",
                            exclude_doc_id=exclude, db_path=db_path)
        conf = _confidence(precedents)
        attempts.append({"attempt": i + 1, "query_kind": kind,
                         "confidence": conf,
                         "top_precedents": [(p["doc_id"], p["score"]) for p in precedents[:3]]})
        pack = {"typologies": typologies,
                "precedents": precedents,
                "policy": search(qv, k=k_policy, kind="policy", db_path=db_path),
                "confidence": conf, "query_kind": kind}
        if best is None or conf > best["confidence"]:
            best = pack
        if conf >= CONFIDENCE_THRESHOLD:
            break

    assert best is not None
    wide = search(expanded_vec, k=20, kind="precedent",
                  exclude_doc_id=exclude, db_path=db_path)
    # Fact-fusion stage (bake-off rounds 5 and 7): the precedent pack
    # is re-selected by fusing the structured-fact rank
    # (agent/rag/facts.py - distance over the alerted ledger's facts,
    # plus the LLM semantic factors from agent/rag/semantic.py when
    # both sides carry them) with the expanded-query text rank above.
    # Measured on DS_V4: 97.4% precedent agreement with semantic
    # factors, 96.7% mechanical facts alone, 90.7% text alone; the
    # residual text-only errors are lookalike twins that separate on
    # facts and meanings, not prose. Indexes built before fact
    # fingerprints shipped carry no facts in their precedent meta and
    # simply skip this stage.
    fusion_pool: Optional[List[Dict[str, Any]]] = None
    # Round 7: when the query case has LLM semantic factors and the
    # stored precedents carry theirs, the fingerprint is mechanical +
    # semantic (26 dims, z-scored jointly) - 97.4% vs 96.7% mechanical
    # alone. When either side lacks them, mechanical-only, as before.
    query_semantic = semantic_factors(case)
    entries = []
    for m in all_doc_meta("precedent", db_path=db_path):
        facts = m["meta"].get("facts")
        if not facts:
            continue
        sem = m["meta"].get("semantic")
        if query_semantic is not None:
            if not sem:
                continue
            facts = list(facts) + list(sem)
        entries.append({"doc_id": m["doc_id"], "facts": facts,
                        "scenario": m["meta"].get("scenario", "")})
    ranker = FactRanker(entries)
    if ranker:
        query_facts = case_facts(case)
        if query_semantic is not None:
            query_facts = query_facts + list(query_semantic)
        fact_rank = ranker.rank(query_facts, primary_scenario(case),
                                exclude_doc_id=exclude)
        fused: Dict[str, float] = {}
        for rank in (fact_rank[:POOL_SIZE], [d["doc_id"] for d in wide]):
            for r, doc_id in enumerate(rank):
                fused[doc_id] = fused.get(doc_id, 0.0) + 1.0 / (RRF_K + r)
        fused_ids = sorted(fused, key=lambda d: -fused[d])
        fetched = {d["doc_id"]: d for d in fetch_docs(fused_ids[:POOL_SIZE], db_path=db_path)}
        wide_by_id = {d["doc_id"]: d for d in wide}
        fusion_pool = []
        for doc_id in fused_ids[:POOL_SIZE]:
            doc = dict(fetched.get(doc_id) or wide_by_id.get(doc_id) or {})
            if not doc:
                continue
            doc["score"] = wide_by_id.get(doc_id, {}).get("score", 0.0)
            fusion_pool.append(doc)
        best["precedents"] = fusion_pool[:k_precedent]
        attempts.append({"attempt": "fact_fusion",
                         "query_kind": "facts+semantic+expanded" if query_semantic is not None
                                       else "facts+expanded",
                         "top_precedents": [(d["doc_id"], round(fused[d["doc_id"]], 4))
                                            for d in fusion_pool[:3]]})
    # Optional final stage - the AI judge (agent/rag/reranker.py). When
    # configured, it re-reads the top-20 precedents jointly with the
    # expanded query and re-orders them; the pack keeps the judge's
    # top-5. Its pool is the fact-fused pool when fusion ran, else the
    # text top-20. Measured on DS_V4: agreement 90.1% vs 90.7%
    # first-stage alone (inside noise today; adopted for scale, where
    # pair-level reading is expected to separate diverse cases better).
    # Unconfigured (the default, and CI): this stage does not exist.
    reranker = get_reranker()
    if reranker is not None:
        pool = fusion_pool if fusion_pool is not None else wide
        judged = reranker.rerank(queries[1][1], pool, k=k_precedent)
        best["precedents"] = judged
        attempts.append({"attempt": "rerank", "query_kind": "expanded",
                         "model": reranker.name,
                         "top_precedents": [(p["doc_id"], p.get("rerank_score")) for p in judged[:3]]})
    return {"case_id": case["case_id"], "attempts": attempts,
            "typology_query": "expanded (fixed track - see module docstring)",
            "attempts_used": len(attempts), "confidence": best["confidence"],
            "winning_query": best["query_kind"],
            "typologies": [{"doc_id": d["doc_id"], "title": d["title"], "score": d["score"]}
                           for d in best["typologies"]],
            "precedents": [{"doc_id": d["doc_id"], "decision": d["meta"].get("decision"),
                            "score": d["score"],
                            **({"rerank_score": d["rerank_score"]} if "rerank_score" in d else {})}
                           for d in best["precedents"]],
            "policy": [{"doc_id": d["doc_id"], "title": d["title"], "score": d["score"]}
                       for d in best["policy"]],
            "embedder": embedder.name}
