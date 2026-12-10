"""MCP server: a real protocol client drives the tools over stdio."""
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_mcp_tools_over_stdio():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def drive():
        params = StdioServerParameters(
            command=sys.executable, args=["-m", "mcp_server.server"],
            cwd=str(ROOT))
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                names = {t.name for t in tools.tools}
                assert {"investigate_case", "get_case_record", "get_rag_context",
                        "run_auto_review", "scan_data_quality", "get_scorecard",
                        "list_cases"} <= names
                lst = await session.call_tool("list_cases", {})
                assert not lst.is_error and "151" in lst.content[0].text
                prev = await session.call_tool("run_auto_review", {})
                assert not prev.is_error and "preview" in prev.content[0].text
                res = await session.call_tool("scan_data_quality", {"case_id": "CASE-FUN03"})
                assert not res.is_error
                res = await session.call_tool("investigate_case", {"case_id": "CASE-GEN001"})
                assert not res.is_error
                text = res.content[0].text
                assert "ESCALATE_L2" in text or "SAR_REVIEW_L2" in text
                bad = await session.call_tool("scan_data_quality", {"case_id": "CASE-NOPE"})
                assert bad.is_error

    asyncio.run(drive())
