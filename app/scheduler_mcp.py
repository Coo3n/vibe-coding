"""Our typed stdio MCP server: HTTP fetch, transactional storage, period reads."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from urllib.request import urlopen
from uuid import UUID

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, ConfigDict, Field

from app.mock_crm import serve_mock_crm


def utc(value: str) -> str:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Timestamp must include a UTC offset")
    return parsed.astimezone(timezone.utc).isoformat(timespec="microseconds")


class Lead(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(min_length=1)
    stage: str = Field(min_length=1)
    amount: int = Field(ge=0)


class Sample(BaseModel):
    model_config = ConfigDict(extra="forbid")
    captured_at: str
    source: str = Field(min_length=1)
    leads: list[Lead] = Field(min_length=1)


def database(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=5)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS runs (
            run_id TEXT PRIMARY KEY, captured_at TEXT NOT NULL,
            payload TEXT NOT NULL, digest TEXT NOT NULL
        )
    """)
    connection.execute("CREATE INDEX IF NOT EXISTS runs_time ON runs(captured_at)")
    return connection


def make_server(path: Path, endpoint: str) -> FastMCP:
    server = FastMCP("Day18 scheduled mock CRM", log_level="ERROR")

    @server.tool()
    def get_data() -> Sample:
        """Fetch a nonempty snapshot from the LOCAL MOCK CRM HTTP API."""
        with urlopen(endpoint, timeout=5) as response:
            data = json.load(response)
        return Sample(
            captured_at=datetime.now(timezone.utc).isoformat(),
            source=data["source"], leads=data["leads"],
        )

    @server.tool()
    def save_run(run_id: str, sample: Sample) -> dict:
        """Transactionally persist one snapshot; identical UUID retries deduplicate."""
        run_id = str(UUID(run_id))
        sample.captured_at = utc(sample.captured_at)
        if len({lead.id for lead in sample.leads}) != len(sample.leads):
            raise ValueError("Duplicate lead IDs within one sample")
        payload = json.dumps(sample.model_dump(), sort_keys=True, ensure_ascii=False)
        digest = hashlib.sha256(payload.encode()).hexdigest()
        connection = database(path)
        try:
            with connection:
                # Lock before checking identity: concurrent retries cannot race.
                connection.execute("BEGIN IMMEDIATE")
                existing = connection.execute(
                    "SELECT digest FROM runs WHERE run_id = ?", (run_id,)
                ).fetchone()
                if existing and existing[0] != digest:
                    raise ValueError("Run ID already exists with different content")
                if not existing:
                    connection.execute(
                        "INSERT INTO runs VALUES (?, ?, ?, ?)",
                        (run_id, sample.captured_at, payload, digest),
                    )
            return {"run_id": run_id, "inserted": not bool(existing),
                    "records": len(sample.leads)}
        finally:
            connection.close()

    @server.tool()
    def read_runs(start: str, end: str) -> dict:
        """Aggregate ALL snapshots in UTC half-open period [start, end), not latest."""
        start, end = utc(start), utc(end)
        if start >= end:
            raise ValueError("Period must satisfy start < end")
        connection = database(path)
        try:
            rows = connection.execute(
                "SELECT run_id, payload FROM runs WHERE captured_at >= ? "
                "AND captured_at < ? ORDER BY captured_at, run_id", (start, end),
            ).fetchall()
        finally:
            connection.close()
        samples = [json.loads(payload) for _, payload in rows]
        leads = [lead for sample in samples for lead in sample["leads"]]
        return {
            "start": start, "end": end, "run_count": len(rows),
            "run_ids": [run_id for run_id, _ in rows],
            "record_count": len(leads),
            "unique_lead_ids": sorted({lead["id"] for lead in leads}),
            "snapshot_amount_total": sum(lead["amount"] for lead in leads),
            "sources": sorted({sample["source"] for sample in samples}),
        }

    return server


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, required=True)
    args = parser.parse_args()
    with serve_mock_crm() as endpoint:
        make_server(args.db, endpoint).run(transport="stdio")


if __name__ == "__main__":
    main()
