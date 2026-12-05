"""Подключение к локальному Filesystem MCP и просмотр каталога."""

import asyncio
from pathlib import Path
import shutil

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from rich.console import Console


ROOT = Path(__file__).resolve().parent.parent
WORKSPACE = ROOT / "mcp_workspace"
SERVER = ROOT / "node_modules" / "@modelcontextprotocol" / "server-filesystem" / "dist" / "index.js"

def server_parameters():
    node = shutil.which("node")
    if node is None or not SERVER.is_file():
        raise RuntimeError("Установите Node.js и выполните npm install в корне проекта.")
    return StdioServerParameters(
        command=node,
        args=[str(SERVER), str(WORKSPACE)],
        cwd=str(ROOT),
    )


async def list_tools():
    async with stdio_client(server_parameters()) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = []
            cursor = None
            while True:
                page = await session.list_tools(cursor=cursor)
                tools.extend(page.tools)
                cursor = page.nextCursor
                if cursor is None:
                    return tools


def main():
    console = Console()
    try:
        tools = asyncio.run(asyncio.wait_for(list_tools(), timeout=20))
    except (RuntimeError, OSError, TimeoutError, ExceptionGroup):
        console.print("Не удалось подключиться к Filesystem MCP. Проверьте Node.js и npm install.",
                      style="red")
        return 1
    console.print(f"Filesystem MCP · соединение установлено · {len(tools)} инструментов",
                  style="green")
    console.print(f"Разрешённая папка: {WORKSPACE}")
    for tool in tools:
        console.print(tool.name, markup=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
