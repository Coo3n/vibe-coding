"""Application-owned periodic scheduler. Every data operation goes through MCP."""

import argparse
import asyncio
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import signal
import sys
from uuid import uuid4

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from rich.console import Console

from app.scheduler_mcp import utc


ROOT = Path(__file__).resolve().parent.parent
console = Console(highlight=False)


async def call(session, name, arguments):
    console.print(f"  MCP → {name}", style="yellow")
    result = await asyncio.wait_for(session.call_tool(name, arguments), timeout=12)
    if result.isError:
        raise RuntimeError(f"{name}: {result.content}")
    if result.structuredContent is not None:
        return result.structuredContent
    text = "".join(part.text for part in result.content if part.type == "text")
    return json.loads(text)


async def report(session, args):
    end = args.end or datetime.now(timezone.utc).isoformat()
    start = args.start or (
        datetime.fromisoformat(utc(end)) - timedelta(hours=args.hours)
    ).isoformat()
    data = await call(session, "read_runs", {"start": start, "end": end})
    console.print(
        f"REPORT · runs={data['run_count']} · snapshot records={data['record_count']}"
        f" · unique leads={len(data['unique_lead_ids'])}", style="bold cyan",
    )
    console.print("  IDs: " + ", ".join(data["run_ids"]), overflow="fold")
    console.print(f"  UTC [{data['start']}, {data['end']})", style="dim")
    if args.report_json:
        args.report_json.parent.mkdir(parents=True, exist_ok=True)
        args.report_json.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


async def run(args):
    stopped = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stopped.set)
    failures = 0
    console.print("DAY 18 · Python scheduler → own MCP → LOCAL MOCK CRM", style="bold blue")
    console.print(f"SQLite: {args.db.name} · interval={args.interval:g}s · no LLM/credentials")
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "app.scheduler_mcp", "--db", str(args.db)],
        cwd=str(ROOT),
    )
    try:
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await asyncio.wait_for(session.initialize(), timeout=15)
                tools = await asyncio.wait_for(session.list_tools(), timeout=12)
                if {tool.name for tool in tools.tools} != {"get_data", "save_run", "read_runs"}:
                    raise RuntimeError("Unexpected MCP tool catalogue")
                if args.report_only:
                    console.print("RESTART · read persisted SQLite, no new samples", style="green")
                    await report(session, args)
                    return 0
                deadline = loop.time()
                tick = 0
                while not stopped.is_set() and (args.ticks is None or tick < args.ticks):
                    delay = deadline - loop.time()
                    if delay > 0:
                        try:
                            await asyncio.wait_for(stopped.wait(), timeout=delay)
                            break
                        except TimeoutError:
                            pass
                    tick += 1
                    run_id = str(uuid4())
                    console.print(f"TRIGGER {tick} · run={run_id}", style="bold green")
                    try:
                        sample = await call(session, "get_data", {})
                        saved = await call(session, "save_run", {"run_id": run_id, "sample": sample})
                        console.print(f"  saved={saved['inserted']} · records={saved['records']}")
                        if tick % args.report_every == 0 or tick == args.ticks:
                            await report(session, args)
                    except Exception as exc:
                        failures += 1
                        console.print(f"FAILED · {exc}", style="red", markup=False)
                    deadline += args.interval
                    # Fixed cadence; skip missed slots rather than overlap/catch-up storms.
                    if deadline < loop.time():
                        skipped = math.floor((loop.time() - deadline) / args.interval) + 1
                        deadline += skipped * args.interval
                        console.print(f"  skipped late slots={skipped}", style="yellow")
        console.print(f"Stopped · failed ticks={failures} · MCP child closed", style="dim")
        return int(failures > 0)
    finally:
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.remove_signal_handler(sig)


def positive(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("must be finite and positive")
    return number


def positive_int(value):
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=ROOT / "local_data" / "scheduler.sqlite3")
    parser.add_argument("--interval", type=positive, help="seconds (default 60; demo 2)")
    parser.add_argument("--ticks", type=positive_int, help="default: run continuously")
    parser.add_argument("--demo", action="store_true", help="default 3 ticks, 2 seconds apart")
    parser.add_argument("--report-every", type=positive_int, default=3)
    parser.add_argument("--hours", type=positive, default=24, help="report lookback, default 24h")
    parser.add_argument("--report-only", action="store_true", help="read persisted runs, no fetch/write")
    parser.add_argument("--start", help="inclusive ISO timestamp with UTC offset")
    parser.add_argument("--end", help="exclusive ISO timestamp with UTC offset")
    parser.add_argument("--report-json", type=Path, help="optional report export")
    args = parser.parse_args()
    args.interval = args.interval or (2 if args.demo else 60)
    if args.demo and args.ticks is None:
        args.ticks = 3
    if bool(args.start) != bool(args.end):
        parser.error("--start and --end must be supplied together")
    if args.start:
        try:
            if utc(args.start) >= utc(args.end):
                raise ValueError("start must be earlier than end")
        except ValueError as exc:
            parser.error(str(exc))
    args.db = args.db.expanduser().resolve()
    try:
        return asyncio.run(run(args))
    except (Exception, KeyboardInterrupt) as exc:
        console.print(f"Scheduler failed: {exc}", style="red", markup=False)
        return 1
