import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

ROOT = Path(__file__).resolve().parents[1]


def test_semantic_cache_serves_only_matching_content():
    from agent.rag import semantic
    semantic._cache = None  # reload from the shipped, hash-stamped file
    case = json.loads((ROOT / "evals" / "cases" / "CASE-GEN001.json").read_text())
    assert semantic.semantic_factors(case) is not None  # hash matches: served
    changed = json.loads(json.dumps(case))
    changed["ledger"][0]["amount"] += 1.0  # same id, different content
    # stale factors must NOT be served; no endpoint is configured in
    # tests, so the honest answer is None
    assert semantic.semantic_factors(changed) is None


def test_retriever_constants_match_the_manifest():
    from agent.registry import verify_drift
    assert [p for p in verify_drift() if p.startswith("rag_retrieval")] == []
