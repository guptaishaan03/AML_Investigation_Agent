"""RAG layer: embedder sanity, store round-trip, typology retrieval, and
the multi-attempt behaviour (a case phrased unlike any precedent must
trigger reformulation, and the attempts log must show it)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.rag.build import build_index  # noqa: E402
from agent.rag.embeddings import HashingEmbedder  # noqa: E402
from agent.rag.retriever import retrieve_for_case  # noqa: E402
from agent.rag.store import search  # noqa: E402


def _cos(a, b):
    return sum(x * y for x, y in zip(a, b))


def test_embedder_ranks_similar_text_closer():
    emb = HashingEmbedder()
    a, b, c = emb.embed([
        "repeated cash deposits just below the reporting threshold structuring",
        "many sub-threshold cash deposits sized 9500 each, structuring pattern",
        "monthly salary payment from employer, ordinary payroll credit",
    ])
    assert _cos(a, b) > _cos(a, c)


def test_index_and_typology_retrieval(tmp_path):
    db = tmp_path / "rag.db"
    n = build_index(db_path=db)
    assert n > 100  # typologies + policy clauses + 91 precedents
    emb = HashingEmbedder()
    qv = emb.embed(["elderly retired customer sending wires to a single wire service"])[0]
    tops = search(qv, k=3, kind="typology", db_path=db)
    assert tops[0]["meta"]["scenario"] == "senior_exploitation"


def test_multi_attempt_retrieval_pack(tmp_path):
    db = tmp_path / "rag.db"
    build_index(db_path=db)
    case = {
        "case_id": "CASE-STR01",
        "customer": {"type": "personal", "occupation": "Cashier", "risk_rating": "medium"},
        "alerts": [{"scenario": "structuring", "alerted_txn_ids": ["T1"]}],
        "ledger": [{"txn_id": "T1", "date": "2026-10-05", "direction": "credit",
                    "amount": 9800, "counterparty": "CASH DEPOSIT",
                    "description": "Cash deposit"}],
        "documents": [],
        "expected": {"decision": "SAR_REVIEW_L2"},
    }
    pack = retrieve_for_case(case, db_path=db)
    assert pack["attempts_used"] >= 1 and len(pack["attempts"]) == pack["attempts_used"]
    assert any(t["doc_id"] == "typology:structuring" for t in pack["typologies"])
    # Leave-one-out: the case never retrieves its own precedent.
    assert all(p["doc_id"] != "precedent:CASE-STR01" for p in pack["precedents"])


def test_fact_fusion_stage_runs_and_excludes_self(tmp_path):
    # Round-5 adoption: precedent selection fuses the structured-fact
    # rank with the text rank. The stage must appear in the attempts
    # log, and leave-one-out still holds through it.
    db = tmp_path / "rag.db"
    build_index(db_path=db)
    case = {
        "case_id": "CASE-STR01",
        "customer": {"type": "personal", "occupation": "Cashier", "risk_rating": "medium"},
        "alerts": [{"scenario": "structuring", "alerted_txn_ids": ["T1"]}],
        "ledger": [{"txn_id": "T1", "date": "2026-10-05", "direction": "credit",
                    "amount": 9800, "counterparty": "CASH DEPOSIT",
                    "description": "Cash deposit"}],
        "documents": [],
        "expected": {"decision": "SAR_REVIEW_L2"},
    }
    pack = retrieve_for_case(case, db_path=db)
    assert any(a.get("attempt") == "fact_fusion" for a in pack["attempts"])
    assert all(p["doc_id"] != "precedent:CASE-STR01" for p in pack["precedents"])
    assert len(pack["precedents"]) == 5


def test_case_facts_dedupes_and_counts_band():
    from agent.rag.facts import case_facts
    case = {
        "alerts": [{"scenario": "structuring", "alerted_txn_ids": ["T1", "T2"]}],
        "ledger": [
            {"txn_id": "T1", "date": "2026-10-05", "direction": "credit",
             "amount": 9800, "counterparty": "CASH DEPOSIT", "description": "Cash"},
            {"txn_id": "T1", "date": "2026-10-05", "direction": "credit",
             "amount": 9800, "counterparty": "CASH DEPOSIT", "description": "Cash"},
            {"txn_id": "T2", "date": "2026-10-06", "direction": "credit",
             "amount": 9500, "counterparty": "CASH DEPOSIT", "description": "Cash"},
        ],
        "documents": [{"type": "contract", "summary": "verified"}],
    }
    f = case_facts(case)
    assert f[0] == 2.0   # two alerted credits after dedup, not three
    assert f[5] == 2.0   # both sit in the $9-10k band
    assert f[10] == 1.0  # a verified document is present


def test_every_bench_scenario_has_synonym_expansion():
    # Phase-3 lesson, made permanent: the expansion map silently lacked
    # every scenario added after the original nine, and three typologies
    # scored 0/4 before anyone noticed. A new scenario without expansion
    # vocabulary must now fail loudly here, not quietly in production.
    import json
    from pathlib import Path
    from agent.rag.retriever import _SYNONYMS
    scenarios = {a["scenario"] for p in Path("evals/cases").glob("*.json")
                 for a in json.loads(p.read_text())["alerts"]}
    missing = scenarios - set(_SYNONYMS)
    assert not missing, f"scenarios without synonym expansion: {sorted(missing)}"


def test_reranker_stage_is_optional_and_logged():
    # The AI judge stage must not exist unless configured - and when a
    # (stub) judge is configured, it re-orders the pack and logs itself.
    import agent.rag.retriever as R

    class StubJudge:
        name = "stub-judge"

        def rerank(self, query, docs, k=5):
            out = []
            for d in reversed(docs[:k]):
                d = dict(d)
                d["rerank_score"] = 1.0
                out.append(d)
            return out

    orig = R.get_reranker
    R.get_reranker = lambda: StubJudge()
    try:
        import json as _json
        case_file = sorted((ROOT / "evals" / "cases").glob("*.json"))[0]
        pack = R.retrieve_for_case(_json.loads(case_file.read_text()))
    finally:
        R.get_reranker = orig
    assert any(a.get("attempt") == "rerank" for a in pack["attempts"])
    assert all("rerank_score" in p for p in pack["precedents"])


def test_semantic_factors_come_from_the_shipped_cache():
    import json as _j
    from agent.rag.semantic import FIELDS, semantic_factors
    case = _j.loads((ROOT / "evals" / "cases" / "CASE-GEN001.json").read_text())
    vec = semantic_factors(case)
    assert vec is not None and len(vec) == len(FIELDS) == 10
    assert all(0.0 <= v <= 2.0 for v in vec)


def test_semantic_factors_absent_for_unknown_case_without_endpoint(monkeypatch):
    from agent.rag import semantic
    monkeypatch.delenv("AML_LLM_BASE", raising=False)
    ghost = {"case_id": "CASE-NOPE-999", "ledger": [], "alerts": [], "documents": []}
    assert semantic.semantic_factors(ghost) is None
