"""Own MCP server: HTTP mock CRM -> validated snapshot -> report -> exclusive save."""
from __future__ import annotations

import argparse
import hashlib
import json
import threading
import uuid
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from urllib.request import urlopen

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT / "mcp_workspace" / "day19"
mcp = FastMCP("Day19 · Own mock CRM pipeline", log_level="WARNING")
DEMO = False
API_URL = ""
snapshots: dict[str, list[dict]] = {}
reports: dict[str, dict] = {}
calls: Counter = Counter()

TICKETS = [
    {"id": "CRM-101", "status": "open", "priority": "high", "subject": "Payment declined"},
    {"id": "CRM-102", "status": "open", "priority": "normal", "subject": "Invoice copy needed"},
    {"id": "CRM-103", "status": "closed", "priority": "normal", "subject": "Address corrected"},
]


class MockCRM(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path != "/tickets":
            self.send_error(404)
            return
        query = parse_qs(parsed.query).get("query", [""])[0].casefold()
        tickets = [t for t in TICKETS if query in json.dumps(t).casefold()]
        body = json.dumps({"source": "local-http-mock-crm", "tickets": tickets}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


class Ticket(BaseModel):
    id: str
    status: str
    priority: str
    subject: str


class SearchResult(BaseModel):
    source: str
    snapshot_ref: str | None
    count: int
    tickets: list[Ticket]


class ReportResult(BaseModel):
    report_ref: str
    snapshot_ref: str
    count: int
    ticket_ids: list[str]
    summary: str
    sha256: str


class SaveResult(BaseModel):
    path: str
    count: int
    sha256: str


@mcp.tool()
def search_tickets(query: str = Field(min_length=1, max_length=120)) -> SearchResult:
    """Search the local HTTP mock CRM. Returns exact tickets and an opaque snapshot
    reference. Empty results have no reference and MUST NOT be processed."""
    calls["search"] += 1
    from urllib.parse import urlencode
    with urlopen(f"{API_URL}/tickets?{urlencode({'query': query})}", timeout=3) as response:
        payload = json.load(response)
    tickets = [Ticket.model_validate(item).model_dump() for item in payload["tickets"]]
    reference = uuid.uuid4().hex if tickets else None
    if reference:
        snapshots[reference] = tickets
    return SearchResult(source=payload["source"], snapshot_ref=reference,
                        count=len(tickets), tickets=tickets)


@mcp.tool()
def process_tickets(
    snapshot_ref: str,
    demo_fail: bool = False,
) -> ReportResult:
    """Process only a nonempty snapshot issued by search_tickets in this session.
    No refetch and no caller-provided ticket data. demo_fail is permitted only
    when the server was explicitly launched with --demo."""
    calls["process"] += 1
    tickets = snapshots.get(snapshot_ref)
    if not tickets:
        raise ValueError("INVALID_SNAPSHOT: missing, empty or unknown search snapshot")
    if demo_fail:
        if not DEMO:
            raise ValueError("DEMO_DISABLED: failure injection is unavailable")
        raise ValueError("DEMO_PROCESS_FAILURE: deliberate processing error; no report issued")
    ids = [t["id"] for t in tickets]
    priorities = dict(sorted(Counter(t["priority"] for t in tickets).items()))
    summary = (
        "# Mock CRM report\n\n"
        f"Tickets: {len(tickets)}\n"
        f"IDs: {', '.join(ids)}\n"
        f"Priorities: {json.dumps(priorities, sort_keys=True)}\n\n"
        + "\n".join(f"- {t['id']}: {t['subject']} ({t['status']})" for t in tickets)
        + "\n"
    )
    digest = hashlib.sha256(summary.encode()).hexdigest()
    reference = uuid.uuid4().hex
    result = ReportResult(report_ref=reference, snapshot_ref=snapshot_ref,
                          count=len(tickets), ticket_ids=ids, summary=summary, sha256=digest)
    reports[reference] = result.model_dump()
    return result


@mcp.tool()
def save_report(report_ref: str) -> SaveResult:
    """Save only an internally generated report reference. Arbitrary summary,
    paths or fabricated IDs are not accepted. Creates a new UTF-8 file exclusively
    within mcp_workspace/day19; never overwrites an existing file."""
    calls["save"] += 1
    report = reports.get(report_ref)
    if not report:
        raise ValueError("INVALID_REPORT: process_tickets must succeed before save")
    tickets = snapshots.get(report["snapshot_ref"])
    if not tickets or [t["id"] for t in tickets] != report["ticket_ids"]:
        raise ValueError("INTEGRITY_ERROR: report is not bound to its source snapshot")
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    path = WORKSPACE / f"report-{uuid.uuid4().hex}.md"
    # Fail closed if a user replaced our output directory with an external symlink.
    if not path.resolve().is_relative_to((ROOT / "mcp_workspace").resolve()):
        raise ValueError("INVALID_OUTPUT: report directory escapes mcp_workspace")
    with path.open("x", encoding="utf-8") as file:
        file.write(report["summary"])
    return SaveResult(path=str(path.relative_to(ROOT)), count=report["count"],
                      sha256=report["sha256"])


@mcp.tool()
def pipeline_stats() -> dict[str, int]:
    """Read actual server-side invocation counts for auditing pipeline gates."""
    return {name: calls[name] for name in ("search", "process", "save")}


def main():
    global DEMO, API_URL
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true")
    DEMO = parser.parse_args().demo
    server = ThreadingHTTPServer(("127.0.0.1", 0), MockCRM)
    API_URL = f"http://127.0.0.1:{server.server_port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        mcp.run(transport="stdio")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


if __name__ == "__main__":
    main()
