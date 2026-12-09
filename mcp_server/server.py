"""MCP server for the AML Investigation Agent (Roadmap v3, workstream 1).

Exposes the system's capabilities as Model Context Protocol tools so
any agent host (Claude, an IDE, another agent) can drive an
investigation through the same governed surface the API uses:

  investigate_case   run the deterministic pipeline on a bench case
  get_case_record    the computed record (aggregates, never narrated)
  get_rag_context    typology + precedent evidence pack for a case
  run_auto_review    the automated L2 reviewer over the bench queue
  scan_data_quality  the 10-class data-quality scan for a case
  get_scorecard      the current measured scorecard

Doctrine (Bretton): the tools compute and retrieve; the policy engine
inside investigate_case is the only thing that decides. An LLM host
calling these tools can orchestrate and narrate, never decide.

Every tool call is trace-logged (tool, case, latency, ok) to
evals/results/mcp-calls.jsonl - the same mechanical trace discipline
as the LLM runs.

Run:  python -m mcp_server.server        (stdio transport)
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations  # noqa: E402
from pydantic import BaseModel  # noqa: E402

MCP_SERVER_VERSION = "MCP_V2"

INSTRUCTIONS = """This server exposes a governed AML investigation system.
Doctrine for the calling agent:
- investigate_case is the only tool that decides, and it decides by running a
  deterministic policy stack. Your role is to orchestrate and narrate, never
  to override or restate a different decision.
- Figures you cite must come from get_case_record or investigate_case output.
- get_rag_context returns evidence only; it never decides anything.
- run_auto_review changes state (it records verdicts in the review queue):
  call it first without confirm to preview, then with confirm=true.
- Start with list_cases when you do not know which cases exist."""

server = MCPServer("aml-investigation-agent", instructions=INSTRUCTIONS)
TRACE = ROOT / "evals" / "results" / "mcp-calls.jsonl"
CASES = ROOT / "evals" / "cases"



# Per-tool risk labels (OpenAI's agent guide: rate every tool by
# read/write, reversibility, permissions, impact). Only
# run_auto_review writes, and it writes append-only verdicts behind
# a confirm guard - "high" here means "the one to watch", and the
# live verification asserts it stays the only one.
TOOL_RISK = {
    "list_cases": "low", "investigate_case": "low",
    "get_case_record": "low", "get_rag_context": "low",
    "scan_data_quality": "low", "detect_alerts": "low",
    "get_scorecard": "low", "run_auto_review": "high",
}

def _traced(tool: str, case_id: str, fn) -> Dict[str, Any]:
    t0 = time.time()
    try:
        out = fn()
        ok = True
    except Exception as e:  # surface as a tool error, but log first
        out, ok = {"error": f"{type(e).__name__}: {e}"}, False
    TRACE.parent.mkdir(parents=True, exist_ok=True)
    with TRACE.open("a") as fh:
        fh.write(json.dumps({"tool": tool, "case_id": case_id, "ok": ok,
                             "server_version": MCP_SERVER_VERSION,
                             "latency_s": round(time.time() - t0, 3)}) + "\n")
    if not ok:
        raise RuntimeError(out["error"])
    return out


def _load_case(case_id: str) -> Dict[str, Any]:
    path = CASES / f"{case_id}.json"
    if not path.exists():
        raise ValueError(f"unknown case_id {case_id!r} (bench cases live in evals/cases)")
    return json.loads(path.read_text())


_engine = None


@server.tool(annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False))
def list_cases() -> Dict[str, Any]:
    """List the bench cases this server can work, with their scenarios.
    Discovery first: a host should never have to guess a case id."""
    def go():
        out = []
        for p in sorted(CASES.glob("*.json")):
            c = json.loads(p.read_text())
            out.append({"case_id": c["case_id"],
                        "scenarios": sorted({a.get("scenario") for a in c.get("alerts", [])})})
        return {"cases": out, "count": len(out)}
    return _traced("list_cases", "", go)


class InvestigationResult(BaseModel):
    """The typed result of the deciding tool - hosts can rely on this shape."""
    case_id: str
    decision: str
    engine_decision: str
    reasons: list
    floor: Dict[str, Any]
    explanation: Dict[str, Any]
    replayed: bool = False


@server.tool(annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False))
def investigate_case(case_id: str) -> InvestigationResult:
    """Run the full measured investigation pipeline on a bench case:
    policy engine, then the calibration floor, then the explanation
    layer - the same composition the bench scores (GT_V1+CAL_V1.3+
    EXPL_V2), through the one shared implementation in the harness
    tools. Idempotent: the same case under the same pipeline replays
    the recorded decision (replayed=true) instead of re-deciding.
    Returns the final decision (the policy stack is the only
    decider), the engine's raw decision, and each layer's record.
    """
    def go():
        from agent.harness.tools import investigate
        r = investigate(_load_case(case_id))
        return InvestigationResult(case_id=case_id, decision=r["decision"],
                                   engine_decision=r["engine_decision"],
                                   reasons=r["reasons"], floor=r["floor"],
                                   explanation=r["explanation"],
                                   replayed=r.get("replayed", False))
    return _traced("investigate_case", case_id, go)


@server.tool(annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False))
def get_case_record(case_id: str) -> Dict[str, Any]:
    """The deterministic case record: aggregates over the flagged
    transactions, computed from the ledger (never narrated)."""
    def go():
        from api.main import _case_record
        return _case_record(_load_case(case_id))
    return _traced("get_case_record", case_id, go)


@server.tool(annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False))
def get_rag_context(case_id: str) -> Dict[str, Any]:
    """The evidence pack for a case: matching typologies and decided
    precedents with their decisions. Evidence only - never a decision
    input."""
    def go():
        from agent.rag.retriever import retrieve_for_case
        pack = retrieve_for_case(_load_case(case_id))
        return {"case_id": case_id,
                "typologies": [{"doc_id": d["doc_id"], "score": d.get("score")}
                               for d in pack.get("typologies", [])],
                "precedents": [{"doc_id": d["doc_id"],
                                "decision": d.get("meta", {}).get("decision"),
                                "score": d.get("score")}
                               for d in pack.get("precedents", [])],
                "attempts": pack.get("attempts", [])}
    return _traced("get_rag_context", case_id, go)


@server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False))
def run_auto_review(confirm: bool = False) -> Dict[str, Any]:
    """Run the automated L2 reviewer over the bench review queue.

    This tool CHANGES STATE: it records verdicts in the queue. Call
    it first with confirm=false (the default) to preview how many
    items are pending; call again with confirm=true to actually run.
    The reviewer refines tiers of escalate-side items only; it never
    touches a dismissal and never counts asserted documents.
    """
    def go():
        from agent.review.review_queue import list_pending
        bench_db = ROOT / "evals" / "results" / "review_queue.db"
        pending = list_pending(db_path=bench_db)
        if not confirm:
            return {"preview": True, "pending_items": len(pending),
                    "instruction": "Call again with confirm=true to record verdicts."}
        from agent.reviewer.auto_reviewer import run_auto_reviews
        from collections import Counter
        verdicts = run_auto_reviews()
        return {"reviewed": len(verdicts),
                "actions": dict(Counter(v["action"] for v in verdicts)),
                "still_pending": sum(1 for v in verdicts if v["action"] == "STILL_PENDING")}
    return _traced("run_auto_review", "", go)


@server.tool(annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False))
def scan_data_quality(case_id: str) -> Dict[str, Any]:
    """The 10-class data-quality scan for one case: duplicate or
    conflicting transaction ids, missing fields, bad amounts or dates,
    counterparty name variants, dangling alert references. Flags are
    facts, not verdicts."""
    def go():
        from agent.data_quality import flag_codes
        return {"case_id": case_id, "flags": flag_codes(_load_case(case_id))}
    return _traced("scan_data_quality", case_id, go)


@server.tool(annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False))
def detect_alerts(case_id: str) -> Dict[str, Any]:
    """Run the detection layer over a case's raw ledger: the patterns
    the system finds itself, with no alerts handed to it. Detection
    proposes alerts; the policy still decides (use investigate_case
    on the case for the alert-fed path)."""
    def go():
        from agent.detection.detector import detect
        found = detect(_load_case(case_id))
        return {"case_id": case_id, "detected": len(found),
                "alerts": [{"scenario": a["scenario"], "rule_text": a["rule_text"],
                            "alerted_txn_ids": a["alerted_txn_ids"]} for a in found]}
    return _traced("detect_alerts", case_id, go)


@server.tool(annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False))
def get_scorecard() -> Dict[str, Any]:
    """The current measured scorecard for the whole system (pipeline
    string, right-call, reviewer and RAG numbers as last measured)."""
    def go():
        return json.loads((ROOT / "evals" / "results" / "scorecard-summary.json").read_text())
    return _traced("get_scorecard", "", go)


if __name__ == "__main__":
    server.run(transport="stdio")
