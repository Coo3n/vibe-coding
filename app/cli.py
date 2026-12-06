"""Rich-консоль: несколько MCP-серверов, деградация и короткая демонстрация."""

import argparse
import asyncio
import json
from pathlib import Path
import uuid

from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from .client import ChatClient, ClientError
from .filesystem_mcp import ROOT, WORKSPACE
from .mcp_router import MCPRouter
from .orchestration import build_agent, checked_demo, configurations


ENV_PATH = ROOT / ".env"
USER_COLOR, ANSWER_COLOR, ERROR_COLOR = "#92b7ff", "#76ddbd", "#ff8a96"


def panel(console, title, body, color=ANSWER_COLOR, subtitle=None):
    console.print(Panel(
        Text(body), title=Text(title, style="bold"), title_align="left",
        box=box.ROUNDED, padding=(0, 2), border_style=color,
        subtitle=Text(subtitle, style="dim") if subtitle else None, subtitle_align="right",
    ))


async def run_chat(console, client, args):
    def show_status(name, available, detail):
        state = f"готов · {detail} инструментов" if available else "недоступен"
        console.print(Text(f"  MCP · {name} · {state}",
                           style=ANSWER_COLOR if available else ERROR_COLOR))

    def show_tool(source, name, arguments):
        visible = dict(arguments)
        if isinstance(visible.get("content"), str):
            visible["content"] = f"<текст, {len(visible['content'])} символов>"
        panel(console, f"{source} · {name}", json.dumps(visible, ensure_ascii=False),
              "#e7ba76")

    async with MCPRouter(configurations(args.offline, args.database), show_status) as router:
        if not router.tools:
            panel(console, "MCP", "Нет доступных серверов. Проверьте конфигурацию.", ERROR_COLOR)
            return 1
        agent = build_agent(client, router, show_tool)
        panel(console, "ДЕНЬ 20 · ORCHESTRATION MCP",
              f"Модель · {client.model_name} · инструментов {len(router.tools)}\n"
              f"Папка · {WORKSPACE}\n"
              "/tools — общий каталог · /servers — соединения · /exit — выход")
        try:
            if args.demo:
                filename = f"crm-report-{uuid.uuid4().hex[:8]}.md"
                panel(console, "ЗАДАЧА",
                      "CRM → SQLite-отчёт → файл → проверка чтением"
                      if not args.offline else
                      "reports не работает: проверить CRM и прочитать файл через Filesystem",
                      USER_COLOR)
                try:
                    with console.status("Агент выбирает инструменты", spinner="dots"):
                        _, answer, _ = await checked_demo(agent, router, filename, args.offline)
                    panel(console, "АГЕНТ", answer, subtitle=client.usage.compact())
                    panel(console, "ПРОВЕРКА",
                          "Все 3 сервера: данные переданы в правильном порядке."
                          if not args.offline else
                          "Сервер reports недоступен. CRM и Filesystem продолжили работу.")
                    return 0
                except (ClientError, RuntimeError) as error:
                    panel(console, "ДЕМОНСТРАЦИЯ НЕ ПОДТВЕРЖДЕНА", str(error), ERROR_COLOR)
                    return 1
            while True:
                text = (await asyncio.to_thread(
                    console.input, Text("Вы › ", style=f"bold {USER_COLOR}"))).strip()
                if text == "/exit":
                    return 0
                if text == "/servers":
                    panel(console, "СЕРВЕРЫ", json.dumps(router.status_summary(), ensure_ascii=False))
                    continue
                if text == "/tools":
                    panel(console, "ОБЩИЙ КАТАЛОГ",
                          "\n".join(f"{tool.name}: {tool.description or ''}" for tool in router.tools))
                    continue
                if not text:
                    continue
                panel(console, "ВЫ", text, USER_COLOR)
                start = len(client.usage.entries)
                try:
                    with console.status("Агент обрабатывает запрос", spinner="dots"):
                        answer, _ = await agent.ask_with_tools(text)
                    panel(console, "АГЕНТ", answer, subtitle=client.usage.compact(start))
                except ClientError as error:
                    panel(console, "ОШИБКА", str(error), ERROR_COLOR,
                          subtitle=client.usage.compact(start))
        except EOFError:
            return 0
        finally:
            console.print(Text("За сеанс · " + client.usage.compact(), style="dim"))


def main():
    parser = argparse.ArgumentParser(description="День 20: несколько MCP-серверов")
    parser.add_argument("--demo", action="store_true", help="Проверяемый сквозной сценарий")
    parser.add_argument("--offline", choices=("crm", "reports", "filesystem"),
                        help="Настоящий отказ указанного серверного процесса при запуске")
    parser.add_argument("--database", type=Path, help="Отдельный путь базы отчётов SQLite")
    parser.add_argument("--show-request", action="store_true",
                        help="Печатать JSON-тело HTTP-запроса к модели, без заголовков и ключа")
    args = parser.parse_args()
    if args.demo and args.offline not in (None, "reports"):
        parser.error("Демонстрация отказа проверяет --offline reports; другие серверы — в чате.")
    console = Console()
    console.width = min(console.width, 110)
    on_request = (
        lambda payload: panel(console, "JSON ЗАПРОСА", json.dumps(payload, ensure_ascii=False, indent=2),
                              USER_COLOR)
    ) if args.show_request else None
    try:
        client = ChatClient(ENV_PATH, on_request=on_request)
        return asyncio.run(run_chat(console, client, args))
    except KeyboardInterrupt:
        console.print("\nОстановлено, MCP-процессы закрыты.", style="dim")
        return 130
    except (ClientError, OSError, RuntimeError, TimeoutError, ExceptionGroup) as error:
        panel(console, "ОШИБКА", f"Сеанс не выполнен: {type(error).__name__}", ERROR_COLOR)
        return 1
