"""Клиент собственного stdio MCP и диагностический каталог."""

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


ROOT = Path(__file__).resolve().parent.parent


def server_parameters():
    return StdioServerParameters(
        command=sys.executable, args=["-m", "app.crm_server"], cwd=str(ROOT),
    )


@asynccontextmanager
async def connect_crm():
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
            yield session, tools


async def inspect():
    async with connect_crm() as (_, tools):
        print(f"Mock CRM MCP · соединение установлено · {len(tools)} инструмента")
        for tool in tools:
            print(f"{tool.name}: {tool.description}")
            print(f"inputSchema: {tool.inputSchema}")
            print(f"outputSchema: {tool.outputSchema}")


if __name__ == "__main__":
    asyncio.run(inspect())
