"""Второй свой MCP-сервер: расчёт и долговременное хранение отчётов."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Literal
import uuid

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, ConfigDict, Field


class Ticket(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=500)
    state: Literal["open", "closed"]
    amount_rub: int = Field(ge=0, le=1_000_000_000, strict=True)


DATABASE = Path(__file__).resolve().parent.parent / "data/reports.sqlite3"
mcp = FastMCP("Отчёты CRM")


@contextmanager
def connection():
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DATABASE, timeout=5)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS reports "
        "(id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL)")
    try:
        with conn:
            yield conn
    finally:
        conn.close()


@mcp.tool()
def status() -> dict:
    """Проверить сервер отчётов. Имя status также есть у CRM, но маршруты различаются."""
    return {"server": "reports", "available": True}


@mcp.tool()
def save_report(tickets: list[Ticket], label: str = "Заявки CRM") -> dict:
    """Рассчитать и сохранить отчёт в SQLite по заявкам из crm__search_tickets.

    Не передавай пустые данные. Сервер сам считает ticket_count и amount_rub,
    возвращает report_id для последующего read_report. Не выдумывай заявки.
    """
    if not tickets:
        raise ValueError("Нет заявок: отчёт не создан.")
    if len(tickets) > 100 or not 1 <= len(label.strip()) <= 200:
        raise ValueError("Превышен размер отчёта или некорректное название.")
    if len({item.id for item in tickets}) != len(tickets):
        raise ValueError("Повторяющиеся ID заявок.")
    report_id = uuid.uuid4().hex[:12]
    payload = {
        "report_id": report_id, "label": label,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mock": True, "ticket_count": len(tickets),
        "amount_rub": sum(item.amount_rub for item in tickets),
        "tickets": [item.model_dump() for item in tickets],
    }
    with connection() as conn:
        conn.execute("INSERT INTO reports VALUES (?, ?, ?)",
                     (report_id, payload["created_at"], json.dumps(payload, ensure_ascii=False)))
    return {"report_id": report_id, "ticket_count": payload["ticket_count"],
            "amount_rub": payload["amount_rub"], "saved": True}


@mcp.tool()
def read_report(report_id: str) -> dict:
    """Прочитать сохранённый отчёт по ID. markdown можно записать через filesystem__write_file."""
    with connection() as conn:
        row = conn.execute("SELECT payload FROM reports WHERE id = ?", (report_id,)).fetchone()
    if row is None:
        raise ValueError("Отчёт не найден.")
    payload = json.loads(row[0])
    lines = [f"# {payload['label']}", "", "Данные учебной CRM (mock).",
             f"Заявок: {payload['ticket_count']}", f"Сумма: {payload['amount_rub']} ₽", ""]
    lines.extend(f"- {item['id']}: {item['title']} — {item['amount_rub']} ₽"
                 for item in payload["tickets"])
    return {**payload, "markdown": "\n".join(lines) + "\n"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", type=Path, default=DATABASE)
    DATABASE = parser.parse_args().database.resolve()
    mcp.run(transport="stdio")
