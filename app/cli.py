"""Интерактивная Rich-консоль задания 16."""

import argparse
import asyncio
import json
from pathlib import Path

from mcp import ClientSession
from mcp.client.stdio import stdio_client

from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from .agent import Agent
from .client import ChatClient, ClientError
from .filesystem_mcp import WORKSPACE, server_parameters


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


async def chat(console, client, session, tools):
    def show_tool(source, name, arguments):
        panel(console, source + " · " + name, str(arguments), "#e7ba76")

    agent = Agent(client, session=session, tools=tools, on_tool=show_tool)
    panel(
        console = console,
        title = "ЗАДАНИЕ 16 · КОНСОЛЬНЫЙ АГЕНТ",
        body = (f"Модель · {client.model_name}\nFilesystem MCP · {len(tools)} инструментов"
                f" · локальных {len(agent.local_tools.tools)}\n"
                f"Папка · {WORKSPACE}\nВведите сообщение · /tools — список · /exit — выход"),
        color = ANSWER_COLOR,
    )
    try:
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


async def run_chat(console, client):
    async with stdio_client(server_parameters()) as (read, write):
        async with ClientSession(read, write) as session:
            await asyncio.wait_for(session.initialize(), timeout=20)
            tools = []
            cursor = None
            while True:
                page = await asyncio.wait_for(session.list_tools(cursor=cursor), timeout=20)
                tools.extend(page.tools)
                cursor = page.nextCursor
                if cursor is None:
                    break
            return await chat(console, client, session, tools)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--show-request", action="store_true",
        help="печатать JSON-тело каждого запроса к модели (может содержать личные данные)",
    )
    args = parser.parse_args()
    console = Console()
    console.width = min(console.width, 110)

    def show_request(payload):
        panel(console, "ЗАПРОС К МОДЕЛИ · BODY",
              json.dumps(payload, ensure_ascii=False, indent=2), "#e7ba76")

    try:
        client = ChatClient(ENV_PATH, on_request=show_request if args.show_request else None)
    except ClientError as error:
        panel(console, "ОШИБКА", str(error), ERROR_COLOR)
        return 1

    if args.show_request:
        console.print(Text(
            "Внимание: BODY содержит переписку и данные инструментов. "
            "Удалите секреты перед публикацией записи; HTTP-заголовки не выводятся.",
            style="yellow",
        ))
    try:
        return asyncio.run(run_chat(console, client))
    except KeyboardInterrupt:
        console.print("\nРабота остановлена.", style="dim")
        return 130
    except (RuntimeError, OSError, TimeoutError, ExceptionGroup):
        panel(console, "ОШИБКА MCP", "Соединение с Filesystem MCP прервано или не установлено.",
              ERROR_COLOR)
        return 1
