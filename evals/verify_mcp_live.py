"""End-to-end verification of the MCP server over the real protocol.

Not a unit test of the tool functions: this spawns the server as a
subprocess, speaks MCP over stdio, and works three cases the way a
host would - discovery, data quality, record, investigation, evidence,
and the state-changing review tool's preview guard. Decisions are
checked against the bench pipeline's recorded decisions for the
same cases. Run: python evals/verify_mcp_live.py
"""
from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

EXPECTED = {"CASE-GEN001": "ESCALATE_L2", "CASE-V320": "CLOSE_NO_ACTION",
            "CASE-FUN03": None}  # FUN03: decision just has to be a valid one
DECISIONS = {"CLOSE_NO_ACTION", "L1_REVIEW", "ESCALATE_L2", "SAR_REVIEW_L2"}


async def main() -> int:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(command=sys.executable,
                                   args=["-m", "mcp_server.server"], cwd=str(ROOT))
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as s:
            await s.initialize()
            tools = await s.list_tools()
            names = {t.name for t in tools.tools}
            print(f"tools on the wire: {sorted(names)}")
            # Annotations are declared for every tool (MCP spec: hints
            # for hosts, never the enforcement - the confirm guard is).
            ann = {t.name: t.annotations for t in tools.tools}
            assert all(a is not None for a in ann.values()), "every tool must carry annotations"
            assert ann["run_auto_review"].read_only_hint is False, "the mutating tool must not claim read-only"
            assert all(a.read_only_hint for n, a in ann.items() if n != "run_auto_review"), \
                "every other tool must declare read-only"
            print("annotations on the wire: all 8 tools declared; mutating tool honestly marked")
            import sys as _sys
            _sys.path.insert(0, ".")
            from mcp_server.server import TOOL_RISK
            assert set(TOOL_RISK) == names, "every wire tool must carry a risk label"
            assert [n for n, r in TOOL_RISK.items() if r == "high"] == ["run_auto_review"], \
                "run_auto_review must stay the only high-risk tool"
            print("risk labels: all 8 tools labelled; run_auto_review is the only high")
            assert "list_cases" in names

            t0 = time.time()
            r = await s.call_tool("list_cases", {})
            listing = json.loads(r.content[0].text)
            print(f"list_cases: {listing['count']} cases in {time.time() - t0:.2f}s")
            assert listing["count"] == 151

            for case_id, expected in EXPECTED.items():
                t0 = time.time()
                dq = await s.call_tool("scan_data_quality", {"case_id": case_id})
                assert not dq.is_error, dq.content[0].text
                rec = await s.call_tool("get_case_record", {"case_id": case_id})
                assert not rec.is_error
                inv = await s.call_tool("investigate_case", {"case_id": case_id})
                assert not inv.is_error, inv.content[0].text
                payload = json.loads(inv.content[0].text)
                decision = payload["decision"]
                assert decision in DECISIONS, decision
                if expected:
                    assert decision == expected, f"{case_id}: {decision} != {expected}"
                rag = await s.call_tool("get_rag_context", {"case_id": case_id})
                assert not rag.is_error
                print(f"{case_id}: decision {decision} "
                      f"(expected {expected or 'any valid'}) in {time.time() - t0:.2f}s")

            prev = await s.call_tool("run_auto_review", {})
            body = json.loads(prev.content[0].text)
            assert body.get("preview") is True and "pending_items" in body
            print(f"run_auto_review preview guard: {body['pending_items']} pending, "
                  "nothing recorded")
            bad = await s.call_tool("investigate_case", {"case_id": "CASE-NOPE"})
            assert bad.is_error
            print("unknown case id: protocol error, as required")
    print("MCP LIVE VERIFICATION: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
