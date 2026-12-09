"""Tool implementations for the investigator harness.

These are the same governed operations the MCP server exposes, in
plain function form for in-process use. Every tool computes or
retrieves; only investigate() decides, and it decides by running the
deterministic policy stack - never by asking a model.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parents[2]
_engine = None


class RetryableToolError(Exception):
    """The RETRYABLE class of the tool-error taxonomy: a transient
    failure (timeout, rate limit, a briefly unavailable dependency)
    where retrying the identical call is safe and sensible. Tools
    raise this only when the operation is idempotent - every tool
    here is a pure read or routes through the idempotent decision
    store, so the harness's single bounded retry cannot duplicate
    an effect. Every other exception is FATAL by default."""


def _get_engine():
    global _engine
    if _engine is None:
        import tempfile
        from ..policy_engine.policy_engine import PolicyEngine
        tmp = Path(tempfile.mkdtemp(prefix="aml-harness-"))
        _engine = PolicyEngine(policy_path=ROOT / "policies" / "policy_v1.json",
                               audit_log_path=tmp / "audit.jsonl",
                               decision_output_path=tmp / "decisions.jsonl",
                               append_outputs=False)
    return _engine


def scan_data_quality(case: Dict[str, Any]) -> Dict[str, Any]:
    from ..data_quality import flag_codes
    return {"flags": flag_codes(case)}


def get_case_record(case: Dict[str, Any]) -> Dict[str, Any]:
    from api.main import _case_record
    return _case_record(case)


def investigate(case: Dict[str, Any], store_path=None) -> Dict[str, Any]:
    """The measured pipeline composition: policy engine, calibration
    floor, explanation layer (GT_V1+CAL_V1.3+EXPL_V2).

    Idempotent (Stripe's principle, DDIA's exactly-once effect): the
    decision is keyed by (case_id, input_hash, pipeline_version) in
    the decision store. A retry of the same input under the same
    pipeline replays the recorded decision - it never re-decides.
    A changed input is a new decision, stored alongside the old.
    """
    sys.path.insert(0, str(ROOT / "evals"))
    from bridge import to_enriched
    from ..audit import decision_store
    from ..audit.audit_log import input_hash
    from ..calibration.movement_floor import apply_movement_floor
    from ..explanations.explanation_check import apply_explanation_layer
    from ..registry import pipeline_version
    enriched = to_enriched(case)
    key_hash = input_hash(enriched)
    version = pipeline_version()
    prior = decision_store.get_decision(case["case_id"], key_hash, version,
                                        db_path=store_path)
    if prior is not None:
        return {**prior, "replayed": True}
    decision = _get_engine().evaluate_enriched_case(enriched)
    raw = decision.decision if not isinstance(decision, dict) else decision["decision"]
    reasons = (decision.get("reasons") if isinstance(decision, dict)
               else getattr(decision, "reasons", None)) or []
    floored, floor_rec = apply_movement_floor(case, raw)
    final, expl = apply_explanation_layer(enriched.get("documents", []), floored)
    result = {"decision": final, "engine_decision": raw, "reasons": reasons,
              "floor": floor_rec, "explanation": expl,
              "input_completeness": "the case file is treated as the complete "
                                    "review window (batch); a late transaction "
                                    "changes the input hash and supersedes this "
                                    "decision with a new one - it never edits it"}
    decision_store.put_decision(case["case_id"], key_hash, version, result,
                                db_path=store_path)
    return {**result, "replayed": False}


def get_rag_context(case: Dict[str, Any]) -> Dict[str, Any]:
    from ..rag.retriever import retrieve_for_case
    pack = retrieve_for_case(case)
    return {"typologies": [{"doc_id": d["doc_id"], "score": d.get("score")}
                           for d in pack.get("typologies", [])],
            "precedents": [{"doc_id": d["doc_id"],
                            "decision": d.get("meta", {}).get("decision")}
                           for d in pack.get("precedents", [])]}


TOOLS = {
    "scan_data_quality": {
        "fn": scan_data_quality, "risk": "low",
        "description": "Scan the case's data for quality problems (duplicate or conflicting "
                       "transaction ids, missing fields, bad amounts/dates, name variants, "
                       "dangling alert references). Run this first: know the data's state "
                       "before trusting any figure from it.",
    },
    "get_case_record": {
        "fn": get_case_record, "risk": "low",
        "description": "Get the computed case record: deterministic aggregates over the "
                       "flagged transactions. These are the only figures you may cite.",
    },
    "investigate": {
        "fn": investigate, "risk": "low",
        "description": "Run the deterministic policy pipeline. Its decision is final - "
                       "your summary must agree with it exactly.",
    },
    "get_rag_context": {
        "fn": get_rag_context, "risk": "low",
        "description": "Get the evidence pack: matching typologies and decided precedents. "
                       "Evidence for the record; it does not decide anything.",
    },
}
