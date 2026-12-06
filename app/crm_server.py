"""Первый свой MCP-сервер: обёртка над HTTP mock CRM."""

from contextlib import asynccontextmanager
from typing import Literal
import urllib.error
from urllib.parse import urlencode
from urllib.request import build_opener, ProxyHandler

import json
from mcp.server.fastmcp import FastMCP, Context

from .crm_mock import serve_crm


@asynccontextmanager
async def lifespan(_):
    with serve_crm() as url:
        yield {"url": url}


mcp = FastMCP("Учебная CRM", lifespan=lifespan)


@mcp.tool()
def status() -> dict:
    """Проверить доступность MCP-сервера CRM. Данные этого сервера вымышлены."""
    return {"server": "crm", "available": True, "mock": True}


@mcp.tool()
def search_tickets(query: str, ctx: Context,
                   state: Literal["open", "closed", "all"] = "open") -> dict:
    """Найти учебные заявки через HTTP API CRM. query — часть заголовка; state — статус.

    Вернёт mock=true и tickets с id, title, state, amount_rub. Не придумывай заявки
    при пустом списке. Данные передавай reports__save_report без изменения.
    """
    if len(query) > 200:
        raise ValueError("Поисковый запрос слишком длинный.")
    url = ctx.request_context.lifespan_context["url"] + "/tickets?" + urlencode(
        {"query": query, "state": state})
    try:
        with build_opener(ProxyHandler({})).open(url, timeout=5) as response:
            return json.load(response)
    except (OSError, urllib.error.URLError, ValueError):
        raise ValueError("Mock API CRM недоступен или вернул некорректный ответ.") from None


if __name__ == "__main__":
    mcp.run(transport="stdio")
