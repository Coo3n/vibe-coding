"""Интерактивная Rich-консоль задания 17."""

import argparse
import asyncio
import json
from pathlib import Path

from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from .agent import Agent
from .client import ChatClient, ClientError
from .crm_mcp import connect_crm


ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
USER_COLOR = "#92b7ff"
ANSWER_COLOR = "#76ddbd"
ERROR_COLOR = "#ff8a96"


def panel(console, title, body, color, subtitle=None):
    console.print(Panel(
        Text(body), title=Text(title, style="bold"), title_align="left",
        box=box.ROUNDED, padding=(0, 2), border_style=color,
        subtitle=Text(subtitle, style="dim") if subtitle else None, subtitle_align="right",
    ))


async def chat(console, client, session, tools, demo=False):
    def show_tool(source, name, arguments):
        panel(console, source + " · " + name, str(arguments), "#e7ba76")

    results = []

    def show_result(name, result):
        if demo:
            results.append((name, result))
        data = result.get("structuredContent") or result.get("content") or result
        panel(console, "РЕЗУЛЬТАТ · " + name,
              json.dumps(data, ensure_ascii=False), "#e7ba76")

    agent = Agent(client, session=session, tools=tools, on_tool=show_tool,
                  on_tool_result=show_result)
    panel(
        console = console,
        title = "ЗАДАНИЕ 17 · СОБСТВЕННЫЙ MCP",
        body = (f"Модель · {client.model_name}\nMock CRM HTTP → Python MCP · {len(tools)} инструмента"
                f" · локальных {len(agent.local_tools.tools)}\n"
                "Только фиктивные клиенты · API на loopback\n"
                "Введите сообщение · /tools — список · /exit — выход"),
        color = ANSWER_COLOR,
    )
    try:
        if demo:
            text = ("В учебной mock CRM найди компанию по слову Север через поиск, "
                    "затем получи её карточку по найденному ID. "
                    "Кратко назови компанию, ID, менеджера и баланс в рублях.")
            panel(console, "ВЫ · LIVE DEMO", text, USER_COLOR)
            with console.status("Агент обрабатывает запрос", spinner="dots"):
                answer, _ = await agent.ask_with_tools(text)
            panel(console, "АГЕНТ", answer, ANSWER_COLOR, subtitle=client.usage.compact())
            search = [r for n, r in results if n == "crm_search_customers" and not r.get("isError")]
            cards = [r for n, r in results if n == "crm_get_customer" and not r.get("isError")]
            if not search or not cards:
                raise ClientError("Демо не подтверждено: модель не выполнила оба CRM-инструмента.")
            found = search[-1].get("structuredContent", {}).get("customers", [])
            card = cards[-1].get("structuredContent", {}).get("customer", {})
            normalized = answer.replace(" ", "").replace("\u00a0", "").replace("\u202f", "")
            if (not any(item["id"] == "c-102" for item in found)
                    or card.get("id") != "c-102" or card.get("balance_rub") != 245000
                    or card.get("manager") != "Менеджер-02"
                    or not all(value in answer for value in ("Северный свет", "c-102", "Менеджер-02"))
                    or "245000" not in normalized):
                raise ClientError("Демо не подтверждено: ответ не совпал с карточкой mock API.")
            panel(console, "ПРОВЕРЕНО", "Native tool calls → MCP → HTTP API → ответ модели.\n"
                  "c-102 · Менеджер-02 · 245000 ₽ · совпадает с mock CRM.", ANSWER_COLOR)
            return 0
        while True:
            text = (await asyncio.to_thread(
                console.input, Text("Вы › ", style=f"bold {USER_COLOR}"))).strip()
            if text == "/exit":
                return 0
            if text == "/tools":
                panel(console, "ИНСТРУМЕНТЫ",
                      "\n".join(
                          f"{'Локальный' if name in agent.local_tools.tools else 'MCP'}"
                          f" · {name}: {tool.description or ''}"
                          for name, tool in agent.tools.items()),
                      "#e7ba76")
                continue
            if not text:
                continue
            panel(console, "ВЫ", text, USER_COLOR)
            usage_start = len(client.usage.entries)
            try:
                with console.status("Агент обрабатывает запрос", spinner="dots"):
                    answer, usage = await agent.ask_with_tools(text)
                panel(console, "АГЕНТ", answer, ANSWER_COLOR,
                      subtitle=client.usage.compact(usage_start))
            except ClientError as error:
                panel(console, "ОШИБКА", str(error), ERROR_COLOR,
                      subtitle=client.usage.compact(usage_start))
                continue
    except EOFError:
        return 0
    finally:
        console.print(Text("За сеанс · " + client.usage.compact(), style="dim"))


async def run_chat(console, client, demo=False):
    async with connect_crm() as (session, tools):
        return await chat(console, client, session, tools, demo=demo)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Живой запрос к модели и проверка CRM-результата")
    args = parser.parse_args()
    console = Console()
    console.width = min(console.width, 110)
    try:
        client = ChatClient(ENV_PATH)
    except ClientError as error:
        panel(console, "ОШИБКА", str(error), ERROR_COLOR)
        return 1

    try:
        return asyncio.run(run_chat(console, client, demo=args.demo))
    except ClientError as error:
        panel(console, "ОШИБКА", str(error), ERROR_COLOR)
        return 1
    except KeyboardInterrupt:
        console.print("\nРабота остановлена.", style="dim")
        return 130
    except (RuntimeError, OSError, TimeoutError, ExceptionGroup):
        panel(console, "ОШИБКА MCP", "Соединение с Mock CRM MCP прервано или не установлено.",
              ERROR_COLOR)
        return 1
