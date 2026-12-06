"""CRM pipeline: deterministic demo or model-selected tools with Python guards."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
from contextlib import AsyncExitStack
from datetime import timedelta
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from rich.console import Console

ROOT = Path(__file__).resolve().parent
console = Console(highlight=False)


async def call(session, name, arguments):
    result = await asyncio.wait_for(session.call_tool(name, arguments), timeout=8)
    if result.isError:
        message = " ".join(c.text for c in result.content if c.type == "text")
        raise RuntimeError(message)
    if result.structuredContent is not None:
        return result.structuredContent
    return json.loads("".join(c.text for c in result.content if c.type == "text"))


async def pipeline(session, query, fail=False):
    """Gate every next step on the actual preceding response, not model prose."""
    before = await call(session, "pipeline_stats", {})
    stage, artifact = "search", None
    try:
        found = await call(session, "search_tickets", {"query": query})
        console.print(f"  MCP search_tickets -> {found['count']} tickets")
        if not found["tickets"] or not found["snapshot_ref"] or found["count"] == 0:
            reason = "EMPTY_SEARCH: no tickets; process/save skipped"
        else:
            if found["count"] != len(found["tickets"]):
                raise RuntimeError("Search count mismatch")
            stage = "process"
            processed = await call(session, "process_tickets", {
                "snapshot_ref": found["snapshot_ref"], "demo_fail": fail})
            if (processed["snapshot_ref"] != found["snapshot_ref"]
                    or processed["ticket_ids"] != [t["id"] for t in found["tickets"]]
                    or processed["count"] != found["count"]
                    or hashlib.sha256(processed["summary"].encode()).hexdigest()
                    != processed["sha256"]):
                raise RuntimeError("Processed report integrity mismatch")
            console.print(f"  MCP process_tickets -> IDs: {', '.join(processed['ticket_ids'])}")
            stage = "save"
            saved = await call(session, "save_report", {"report_ref": processed["report_ref"]})
            artifact = saved["path"]
            path = ROOT / artifact
            if (not path.resolve().is_relative_to((ROOT / "mcp_workspace").resolve())
                    or path.read_text() != processed["summary"]
                    or saved["sha256"] != processed["sha256"]):
                raise RuntimeError("Saved artifact verification failed")
            console.print(f"  MCP save_report -> {artifact}")
            console.print("  Artifact verified: exact report text + SHA-256", style="green")
            stage, reason = "complete", "SUCCESS"
    except Exception as error:
        reason = str(error)
    after = await call(session, "pipeline_stats", {})
    counts = {name: after[name] - before[name] for name in before}
    console.print(f"  STOP stage={stage}; reason={reason}",
                  style="green" if stage == "complete" else "yellow", markup=False)
    console.print(f"  Actual MCP calls: {counts}", markup=False)
    return {"stage": stage, "reason": reason, "calls": counts, "artifact": artifact}


async def run(args):
    parameters = StdioServerParameters(command=sys.executable,
        args=["-m", "app.crm_mcp"] + (["--demo"] if args.demo else []), cwd=str(ROOT))
    async with AsyncExitStack() as stack:
        read, write = await stack.enter_async_context(stdio_client(parameters))
        session = await stack.enter_async_context(ClientSession(
            read, write, read_timeout_seconds=timedelta(seconds=8)))
        await session.initialize()
        catalogue = await session.list_tools()
        console.print("Day19 | OWN MCP + local HTTP mock CRM", style="bold cyan")
        console.print("Controller: coder tool_calls + Python guards" if args.agent else
                      "Controller: deterministic, no LLM / no credentials")
        console.print("Tools: " + ", ".join(t.name for t in catalogue.tools))
        results = []
        scenarios = [("SUCCESS", "open", False), ("EMPTY", "no-such-ticket", False),
                     ("PROCESS ERROR (demo-only)", "open", True)] if args.demo else [
                         ("PIPELINE", args.query, False)]
        for label, query, fail in scenarios:
            console.print(f"\n{label}", style="bold")
            existing = set((ROOT / "mcp_workspace/day19").glob("*.md"))
            if args.agent:
                from app.agent_pipeline import agent_pipeline
                result = await agent_pipeline(session, catalogue, query, fail,
                    root=ROOT, console=console, call=call)
            else:
                result = await pipeline(session, query, fail)
            results.append(result)
            created = set((ROOT / "mcp_workspace/day19").glob("*.md")) - existing
            expected = 1 if result["stage"] == "complete" else 0
            assert len(created) == expected, "Unexpected report side effects"
            if args.demo:
                await asyncio.sleep(args.pause)
        if args.demo:
            assert [r["stage"] for r in results] == ["complete", "search", "process"]
            assert [r["calls"] for r in results] == [
                {"search": 1, "process": 1, "save": 1},
                {"search": 1, "process": 0, "save": 0},
                {"search": 1, "process": 1, "save": 0}]
            assert "DEMO_PROCESS_FAILURE" in results[2]["reason"]
            console.print("\nPASS: 3 live MCP scenarios; forbidden downstream calls = 0",
                          style="bold green")
        if args.json:
            Path(args.json).write_text(json.dumps(results, indent=2))
        return 0 if args.demo or results[0]["stage"] == "complete" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Run all three live scenarios")
    parser.add_argument("--agent", action="store_true", help="Let coder select MCP tool_calls")
    parser.add_argument("--query", default="open")
    parser.add_argument("--pause", type=float, default=0, help="Demo presentation pause")
    parser.add_argument("--json", help="Optional verification results path")
    args = parser.parse_args()
    try:
        return asyncio.run(asyncio.wait_for(run(args), timeout=420 if args.agent else 60))
    except (Exception, KeyboardInterrupt) as error:
        console.print(f"Pipeline failed: {error}", style="red")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
