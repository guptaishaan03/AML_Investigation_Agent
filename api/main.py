"""
FastAPI backend for AML LangGraph Agent.
Serves case options and runs the agent on selected cases.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Dict, List

# How long (seconds) to show each progress step so the user can read it (deterministic steps finish very fast)
PROGRESS_STEP_DELAY_SECONDS = 0.9

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

# Project root (parent of api/)
BASE_DIR = Path(__file__).resolve().parents[1]
ENRICHED_CASES_PATH = BASE_DIR / "Generate_Data" / "enriched_cases" / "enriched_cases.jsonl"
CUSTOMER_PROFILES_PATH = BASE_DIR / "Generate_Data" / "customer_engine" / "customer_profiles.jsonl"
POLICY_PATH = BASE_DIR / "policies" / "policy_v1.json"
OUT_DIR = BASE_DIR / "agent" / "eval_results"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def _load_customer_names() -> Dict[str, str]:
    """Build customer_id -> display name from customer_profiles.jsonl (first_name last_name)."""
    names: Dict[str, str] = {}
    if not CUSTOMER_PROFILES_PATH.exists():
        return names
    try:
        with CUSTOMER_PROFILES_PATH.open("r") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                row = json.loads(line)
                cid = row.get("customer_id")
                first = (row.get("first_name") or "").strip()
                last = (row.get("last_name") or "").strip()
                if cid:
                    names[cid] = f"{first} {last}".strip() or f"Customer {cid[:8]}…"
    except Exception:
        pass
    return names


def load_cases(limit: int = 5) -> List[Dict[str, Any]]:
    """Load up to `limit` cases from enriched_cases.jsonl, one per customer (no duplicate customer_id).
    Attach customer_name when available."""
    # Scan the whole file (2.6k lines is cheap): cases cluster by customer,
    # so a shallow read returns near-duplicates. Keep the first case per
    # customer, then interleave aggregated-score bands so the picker shows a
    # spread (quiet cases and loud ones), not just the first cluster.
    raw_cases: List[Dict[str, Any]] = []
    with ENRICHED_CASES_PATH.open("r") as f:
        for line in f:
            line = line.strip()
            if line:
                raw_cases.append(json.loads(line))

    seen_customer_ids: set = set()
    unique: List[Dict[str, Any]] = []
    for c in raw_cases:
        cid = c.get("customer_id")
        if cid is not None and cid not in seen_customer_ids:
            seen_customer_ids.add(cid)
            unique.append(c)

    def _band(c: Dict[str, Any]) -> int:
        score = (c.get("case_metadata") or {}).get("aggregated_score") or 0
        return 0 if score < 200 else (1 if score < 450 else 2)

    bands: Dict[int, List[Dict[str, Any]]] = {0: [], 1: [], 2: []}
    for c in unique:
        bands[_band(c)].append(c)
    cases: List[Dict[str, Any]] = []
    while len(cases) < limit and any(bands.values()):
        for b in (0, 1, 2):
            if bands[b] and len(cases) < limit:
                cases.append(bands[b].pop(0))

    customer_names = _load_customer_names()
    for c in cases:
        cid = c.get("customer_id")
        c["customer_name"] = customer_names.get(cid) if cid else None
    return cases


# Order of graph nodes for progress messages (must match build_graph.py)
_STEP_ORDER = ("tool1_risk", "tool2_behavior", "policy_engine", "llm_justify", "validate")
_STEP_MESSAGES = {
    "tool1_risk": "Calculating risk signals…",
    "tool2_behavior": "Extracting behavior…",
    "policy_engine": "Running policy…",
    "llm_justify": "Generating justification…",
    "validate": "Validating output…",
}


def run_agent_on_case(enriched_case: Dict[str, Any]) -> Dict[str, Any]:
    """Run the LangGraph agent on a single enriched case. Returns final state."""
    from agent.graph.build_graph import build_aml_graph
    from agent.policy_engine.policy_engine import PolicyEngine

    policy_engine = PolicyEngine(
        policy_path=POLICY_PATH,
        audit_log_path=OUT_DIR / "policy_audit_api.jsonl",
        decision_output_path=OUT_DIR / "policy_decisions_api.jsonl",
        append_outputs=True,
    )
    graph = build_aml_graph(policy_engine)

    state: Dict[str, Any] = {"enriched_case": enriched_case}
    final_state = graph.invoke(state)

    # Chunk 1: append-only audit record of every run (never blocks the response).
    try:
        from agent.audit.audit_log import record_run

        record_run(dict(final_state))
    except Exception:
        pass

    return dict(final_state)


def _run_agent_stream(enriched_case: Dict[str, Any]):
    """Generator: yield SSE progress events then final result. Uses graph.stream(stream_mode='values')."""
    from agent.graph.build_graph import build_aml_graph
    from agent.policy_engine.policy_engine import PolicyEngine

    policy_engine = PolicyEngine(
        policy_path=POLICY_PATH,
        audit_log_path=OUT_DIR / "policy_audit_api.jsonl",
        decision_output_path=OUT_DIR / "policy_decisions_api.jsonl",
        append_outputs=True,
    )
    graph = build_aml_graph(policy_engine)
    state: Dict[str, Any] = {"enriched_case": enriched_case}

    step_list = list(_STEP_ORDER)
    try:
        for i, state_snapshot in enumerate(graph.stream(state, stream_mode="values")):
            step = step_list[i] if i < len(step_list) else "validate"
            msg = _STEP_MESSAGES.get(step, "Running…")
            yield f"data: {json.dumps({'type': 'progress', 'step': step, 'message': msg, 'index': i + 1, 'total': len(step_list)})}\n\n"
            time.sleep(PROGRESS_STEP_DELAY_SECONDS)

        final = dict(state_snapshot)
        result = _result_payload(enriched_case, final)
        yield f"data: {json.dumps({'type': 'done', 'result': result})}\n\n"
    except Exception as e:
        yield f"data: {json.dumps({'type': 'error', 'detail': str(e)})}\n\n"


def _case_record(enriched_case: Dict[str, Any]) -> Dict[str, Any]:
    """The case record for the demo surface: deterministic aggregates over the
    flagged transactions (computed, never narrated). Groups by counterparty
    country and crypto flag - the counterparty dimensions these cases carry.
    """
    txns = enriched_case.get("flagged_transactions") or []
    groups: Dict[str, Dict[str, Any]] = {}
    total = 0.0
    largest = 0.0
    for t in txns:
        amt = float(t.get("amount") or 0)
        total += amt
        largest = max(largest, amt)
        key = f"{t.get('counterparty_country') or 'Unknown'}{' · crypto' if t.get('is_crypto') else ''}"
        g = groups.setdefault(key, {"group": key, "count": 0, "total": 0.0})
        g["count"] += 1
        g["total"] = round(g["total"] + amt, 2)
    return {
        "flagged_count": len(txns),
        "flagged_total": round(total, 2),
        "largest_flagged": round(largest, 2),
        "groups": sorted(groups.values(), key=lambda g: -g["total"]),
    }


def _result_payload(enriched_case: Dict[str, Any], final: Dict[str, Any]) -> Dict[str, Any]:
    """The single run-response shape both /api/run and /api/run-stream return."""
    payload = {
        "case_id": enriched_case.get("case_id"),
        "customer_id": enriched_case.get("customer_id"),
        "validation_ok": final.get("validation_ok", False),
        "validation_errors": final.get("validation_errors", []),
        "policy_decision": final.get("policy_decision"),
        "llm_justification": final.get("llm_justification"),
        "llm_justification_meta": final.get("llm_justification_meta"),
        "risk_signals": final.get("risk_signals"),
        "behavior_signals": final.get("behavior_signals"),
        "case_record": _case_record(enriched_case),
    }
    # Escalate-side finals join the human review queue (never blocks the response).
    try:
        decision = (final.get("policy_decision") or {}).get("decision")
        if decision in ("L1_REVIEW", "ESCALATE_L2", "SAR_REVIEW_L2"):
            from agent.review.review_queue import enqueue

            enqueue(enriched_case.get("case_id"), decision,
                    {"source": "api", "via": "run"})
    except Exception:
        pass
    return payload

app = FastAPI(title="AML Investigation Agent API")


@app.get("/health")
def health() -> Dict[str, Any]:
    """Liveness: the process is up. (Readiness lives at /health/ready -
    liveness must never depend on downstream state, or an orchestrator
    will restart a healthy process for an unhealthy dependency.)"""
    return {
        "status": "ok",
        "policy_file_present": POLICY_PATH.exists(),
        "cases_file_present": ENRICHED_CASES_PATH.exists(),
    }


def _readiness_checks() -> Dict[str, Any]:
    """Readiness = the system can still prove its invariants:
    storage integrity, registry drift, the RAG index, and the
    regression gate over the recorded scorecard."""
    checks: Dict[str, Any] = {}
    try:
        from agent.storage_check import check_store
        from agent.review.review_queue import DEFAULT_DB as QUEUE_DB
        from agent.audit.audit_log import DEFAULT_DB as AUDIT_DB
        stores = {}
        for label, path in (("audit_log", AUDIT_DB), ("review_queue", QUEUE_DB)):
            r = check_store(path)
            stores[label] = bool(r.get("present") and r.get("integrity") == "ok"
                                 and r.get("foreign_key_violations") == 0)
        checks["storage"] = stores
    except Exception as e:
        checks["storage"] = {"error": f"{type(e).__name__}: {e}"}
    try:
        from agent.registry import verify_drift
        drift = verify_drift()
        checks["registry_drift"] = drift
    except Exception as e:
        checks["registry_drift"] = [f"check failed: {e}"]
    from agent.rag.store import DEFAULT_DB as RAG_DB
    checks["rag_index"] = RAG_DB.exists()
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "gate", BASE_DIR / "evals" / "check_scorecard.py")
        gate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gate)
        summary = json.loads((BASE_DIR / "evals" / "results" / "scorecard-summary.json").read_text())
        checks["regression_gate"] = gate.check(summary)
    except Exception as e:
        checks["regression_gate"] = [f"check failed: {e}"]
    ok = (all(checks.get("storage", {}).values()) if isinstance(checks.get("storage"), dict)
          else False) and checks.get("registry_drift") == [] \
        and bool(checks.get("rag_index")) and checks.get("regression_gate") == []
    return {"ready": ok, "checks": checks}


@app.get("/health/ready")
def health_ready():
    """Readiness probe: 200 only when every invariant check passes."""
    from fastapi.responses import JSONResponse
    result = _readiness_checks()
    return JSONResponse(result, status_code=200 if result["ready"] else 503)


@app.get("/metrics")
def metrics():
    """Prometheus exposition: live traffic series plus derived
    invariant gauges (queue depth, drift, gate, storage)."""
    from fastapi.responses import PlainTextResponse
    from agent import observability as obs

    def _queue_pending() -> float:
        try:
            from agent.review.review_queue import list_pending
            bench_db = BASE_DIR / "evals" / "results" / "review_queue.db"
            return float(len(list_pending(db_path=bench_db)))
        except Exception:
            return -1.0

    def _drift() -> float:
        try:
            from agent.registry import verify_drift
            return float(len(verify_drift()))
        except Exception:
            return -1.0

    def _gate() -> float:
        try:
            return 1.0 if _readiness_checks()["checks"]["regression_gate"] == [] else 0.0
        except Exception:
            return -1.0

    obs.gauge_fn("aml_review_queue_pending", "Bench review items awaiting a verdict", _queue_pending)
    obs.gauge_fn("aml_registry_drift_problems", "Registry drift problems (0 = manifest matches code)", _drift)
    obs.gauge_fn("aml_regression_gate_passing", "1 when every scorecard floor holds", _gate)
    return PlainTextResponse(obs.render(), media_type="text/plain")


@app.middleware("http")
async def _metrics_middleware(request, call_next):
    from agent import observability as obs
    t0 = time.time()
    response = await call_next(request)
    route = request.url.path
    obs.counter("aml_http_requests_total", "HTTP requests by route and status",
                route=route, status=str(response.status_code))
    obs.observe("aml_http_request_seconds", "HTTP request latency", time.time() - t0)
    return response


@app.get("/")
def root():
    return {
        "message": "AML Investigation Agent API",
        "docs": "/docs",
        "cases": "/api/cases",
        "run": "POST /api/run",
        "frontend": "Open http://localhost:5173 for the UI",
    }
import os as _os

_CORS_ORIGINS = _os.environ.get(
    "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in _CORS_ORIGINS if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class RunRequest(BaseModel):
    enriched_case: Dict[str, Any]


@app.get("/api/scorecard")
def get_scorecard() -> Dict[str, Any]:
    """The measured bench results (committed summary of the frozen DS_V2 run)."""
    path = BASE_DIR / "evals" / "results" / "scorecard-summary.json"
    if not path.exists():
        raise HTTPException(status_code=500, detail="scorecard summary not found")
    return json.loads(path.read_text())


@app.get("/api/cases")
def get_cases(limit: int = 5) -> Dict[str, Any]:
    """Return up to 5 case options for the frontend dropdown."""
    if not ENRICHED_CASES_PATH.exists():
        raise HTTPException(status_code=500, detail="enriched_cases.jsonl not found")
    cases = load_cases(limit=limit)
    # Return full cases so frontend can send selected one to /api/run
    return {"cases": cases}


@app.post("/api/run")
def run_case(req: RunRequest) -> Dict[str, Any]:
    """Run the LangGraph agent on the selected case. Returns the final output."""
    try:
        final_state = run_agent_on_case(req.enriched_case)
        return _result_payload(req.enriched_case, final_state)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


class ReviewRequest(BaseModel):
    action: str
    reason_code: str
    reviewer: str
    note: str = ""


@app.get("/api/review-queue")
def get_review_queue() -> Dict[str, Any]:
    """Cases the pipeline escalated that are waiting on a human (Chunk 5)."""
    from agent.review.review_queue import list_pending

    return {"pending": list_pending()}


@app.post("/api/review-queue/{queue_id}/review")
def post_review(queue_id: str, req: ReviewRequest) -> Dict[str, Any]:
    """Record a human review action (reason code required; SAR upgrades live here)."""
    from agent.review.review_queue import record_review

    try:
        return record_review(queue_id, req.action, req.reason_code, req.reviewer, req.note)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/bench-queue")
def get_bench_queue() -> Dict[str, Any]:
    """Pending items in the bench review queue (the frozen bench's
    escalate-side finals), kept separate from the live demo queue above."""
    from agent.review.review_queue import list_pending

    bench_db = BASE_DIR / "evals" / "results" / "review_queue.db"
    if not bench_db.exists():
        raise HTTPException(status_code=503,
                            detail="bench review queue not found - run evals/run_eval.py first")
    pending = list_pending(db_path=bench_db)
    return {"pending": [{"queue_id": i["queue_id"], "case_id": i["case_id"],
                         "decision": i["decision"], "status": i["status"]}
                        for i in pending],
            "total": len(pending)}


@app.post("/api/review-queue/auto-review")
def post_auto_review() -> Dict[str, Any]:
    """Run the automated L2 reviewer (AUTO_REVIEW_V1) over the bench review
    queue. This is the engineered replacement for a human review shift: every
    pending item with bench case data gets a verdict recorded as a queue
    event under reviewer AUTO_L2_V1. Items it cannot resolve stay pending."""
    from agent.reviewer.auto_reviewer import run_auto_reviews

    bench_db = BASE_DIR / "evals" / "results" / "review_queue.db"
    if not bench_db.exists():
        raise HTTPException(status_code=503,
                            detail="bench review queue not found - run evals/run_eval.py first")
    cases = {}
    for path in (BASE_DIR / "evals" / "cases").glob("*.json"):
        case = json.loads(path.read_text())
        cases[case["case_id"]] = case
    preds = {}
    pred_path = BASE_DIR / "evals" / "results" / "predictions-v5.jsonl"
    for line in pred_path.read_text().splitlines():
        if line.strip():
            pred = json.loads(line)
            preds[pred["case_id"]] = pred
    verdicts = run_auto_reviews(cases, preds, db_path=bench_db)
    from agent.review.review_queue import list_pending

    # Attach the RAG evidence pack to each verdict for the record. The
    # reviewer's rules never see it (doctrine: retrieval is evidence,
    # not a decision input) - it answers "what does the case law say?"
    try:
        from agent.rag.build import build_index
        from agent.rag.retriever import retrieve_for_case
        from agent.rag.store import count as rag_count

        if rag_count() == 0:
            build_index()
        for v in verdicts:
            pack = retrieve_for_case(cases[v["case_id"]])
            v["rag_context"] = {"confidence": pack["confidence"],
                                "attempts_used": pack["attempts_used"],
                                "typologies": pack["typologies"],
                                "precedents": pack["precedents"]}
    except Exception:
        pass
    return {"reviewed": len(verdicts), "verdicts": verdicts,
            "still_pending": len(list_pending(db_path=bench_db))}


@app.get("/api/rag/context/{case_id}")
def get_rag_context(case_id: str) -> Dict[str, Any]:
    """The RAG evidence pack for one bench case: typology cards, precedent
    cases (leave-one-out), policy clauses, and the retrieval attempts log.
    Evidence for the record - never an input to any decision."""
    from agent.rag.build import build_index
    from agent.rag.retriever import retrieve_for_case
    from agent.rag.store import count as rag_count

    case_path = BASE_DIR / "evals" / "cases" / f"{case_id}.json"
    if not case_path.exists():
        raise HTTPException(status_code=404, detail=f"bench case {case_id} not found")
    if rag_count() == 0:
        build_index()
    return retrieve_for_case(json.loads(case_path.read_text()))


@app.post("/api/run-stream")
def run_case_stream(req: RunRequest):
    """Stream progress events (SSE) then final result. For UI progress updates."""
    return StreamingResponse(
        _run_agent_stream(req.enriched_case),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
