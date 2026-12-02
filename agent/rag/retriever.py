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
from .knowledge import verbalise_case
from .store import search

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


def retrieve_for_case(case: Dict[str, Any], db_path: Optional[Path] = None,
                      k_typology: int = 3, k_precedent: int = 5,
                      k_policy: int = 3) -> Dict[str, Any]:
    """Multi-attempt retrieval for one bench-shape case. Returns the context
    pack: typologies, precedents, policy clauses, and the attempts log."""
    embedder = get_embedder()
    exclude = f"precedent:{case['case_id']}"
    summary = verbalise_case(case, include_outcome=False)
    scenarios = sorted({a.get("scenario", "") for a in case.get("alerts", [])})

    ledger_terms = " ".join(sorted({
        f"{t.get('counterparty', '')} {t.get('description', '')}"
        for t in case.get("ledger", [])}))
    syn = " ".join(_SYNONYMS.get(s, "") for s in scenarios)
    queries = [
        ("summary", summary),
        ("expanded", f"{summary} {syn} {ledger_terms}"),
        ("behaviour_text", ledger_terms or summary),
    ]

    # Two tracks, because the bench measured them differently:
    # - Typology matching is a vocabulary problem. The expanded query
    #   (synonyms + the ledger's own language) lifted typology hit@3 from
    #   87.9% (summary query) to 96.7% delivered, while typology similarity
    #   scores cannot separate hits from misses (means 0.105 vs 0.110) -
    #   so typologies are always retrieved with the expanded query, by
    #   design, not by gate.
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
    return {"case_id": case["case_id"], "attempts": attempts,
            "typology_query": "expanded (fixed track - see module docstring)",
            "attempts_used": len(attempts), "confidence": best["confidence"],
            "winning_query": best["query_kind"],
            "typologies": [{"doc_id": d["doc_id"], "title": d["title"], "score": d["score"]}
                           for d in best["typologies"]],
            "precedents": [{"doc_id": d["doc_id"], "decision": d["meta"].get("decision"),
                            "score": d["score"]} for d in best["precedents"]],
            "policy": [{"doc_id": d["doc_id"], "title": d["title"], "score": d["score"]}
                       for d in best["policy"]],
            "embedder": embedder.name}
