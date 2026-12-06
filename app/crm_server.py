"""Собственный MCP-сервер: typed tools → реальный HTTP → mock CRM."""

from contextlib import asynccontextmanager
from typing import Annotated, Literal

from mcp.server.fastmcp import Context, FastMCP
from pydantic import BaseModel, Field
import requests

from .mock_crm import running_api


class CustomerSummary(BaseModel):
    id: str
    company: str
    email: str


class Customer(CustomerSummary):
    status: Literal["active", "paused"]
    manager: str
    balance_rub: int


class SearchResult(BaseModel):
    source: Literal["mock-crm-http"]
    customers: list[CustomerSummary]


class CustomerResult(BaseModel):
    source: Literal["mock-crm-http"]
    customer: Customer


@asynccontextmanager
async def lifespan(server):
    # API живёт внутри процесса MCP и закрывается вместе с его lifespan.
    # Даже аварийный выход процесса не оставляет отдельный HTTP-процесс.
    with running_api() as url:
        yield {"api_url": url}


mcp = FastMCP("Mock CRM · Day 17", lifespan=lifespan, log_level="ERROR")


def fetch(ctx, path, params=None):
    url = ctx.request_context.lifespan_context["api_url"] + path
    try:
        response = requests.get(url, params=params, timeout=(2, 5))
        if response.status_code == 404:
            raise ValueError("Клиент не найден в mock CRM (HTTP 404).")
        response.raise_for_status()
        return response.json()
    except requests.RequestException as error:
        raise ValueError("Mock CRM HTTP API недоступен или вернул некорректный ответ.") from error


@mcp.tool()
def crm_search_customers(
    query: Annotated[str, Field(min_length=1, max_length=100,
                                description="Часть названия компании или email, не пустая.")],
    ctx: Context,
) -> SearchResult:
    """Найти клиентов в учебной MOCK CRM по компании/email через HTTP API.

    Возвращает source и customers с id, company, email. Пустой список — нет
    совпадений; это не ошибка. Для баланса и менеджера вызови crm_get_customer.
    """
    query = query.strip()
    if not query:
        raise ValueError("Поисковый запрос не должен состоять из пробелов.")
    return SearchResult.model_validate(fetch(ctx, "/customers", {"query": query}))


@mcp.tool()
def crm_get_customer(
    customer_id: Annotated[str, Field(pattern=r"^c-[0-9]{3}$",
                                      description="ID клиента из поиска, например c-102.")],
    ctx: Context,
) -> CustomerResult:
    """Получить карточку клиента из учебной MOCK CRM через HTTP API.

    Возвращает source и customer: id, company, email, status, manager, balance_rub.
    Неизвестный ID возвращает ошибку, а не выдуманную карточку.
    """
    return CustomerResult.model_validate(fetch(ctx, "/customers/" + customer_id))


if __name__ == "__main__":
    mcp.run(transport="stdio")
