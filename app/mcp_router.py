"""Изолированные MCP-соединения и маршрутизация имён server__tool."""

import asyncio
from dataclasses import dataclass
import tempfile
from typing import Callable

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import CallToolResult, TextContent


def failure(message):
    return CallToolResult(isError=True, content=[TextContent(type="text", text=message)])


@dataclass
class ServerConfig:
    name: str
    parameters: StdioServerParameters | Callable[[], StdioServerParameters]


def _contains_timeout(error):
    if isinstance(error, TimeoutError):
        return True
    return isinstance(error, BaseExceptionGroup) and any(
        _contains_timeout(child) for child in error.exceptions)


class _Connection:
    def __init__(self, config, notify):
        self.config = config
        self.notify = notify
        self.ready = asyncio.Event()
        self.queue = asyncio.Queue()
        self.available = False
        self.reason = "не запущен"
        self.tools = []
        self.task = None

    async def run(self):
        pending = None
        try:
            parameters = self.config.parameters() if callable(
                self.config.parameters) else self.config.parameters
            # У каждой сессии своя задача и свои cancel scopes SDK: отказ не
            # отменяет соседние сессии. stderr процесса не смешивается с UI.
            with tempfile.TemporaryFile(mode="w+") as log:
                async with stdio_client(parameters, errlog=log) as (read, write):
                    async with ClientSession(read, write) as session:
                        await asyncio.wait_for(session.initialize(), timeout=10)
                        cursor = None
                        while True:
                            page = await asyncio.wait_for(session.list_tools(cursor=cursor), timeout=10)
                            self.tools.extend(page.tools)
                            cursor = page.nextCursor
                            if cursor is None:
                                break
                        self.available, self.reason = True, ""
                        self.ready.set()
                        self.notify(self.config.name, True, len(self.tools))
                        while True:
                            request = await self.queue.get()
                            if request is None:
                                return
                            name, arguments, pending = request
                            if pending.cancelled():
                                pending = None
                                continue
                            result = await asyncio.wait_for(session.call_tool(name, arguments), timeout=30)
                            if not pending.done():
                                pending.set_result(result)
                            pending = None
        except asyncio.CancelledError:
            self.reason = "соединение закрыто"
            raise
        except Exception as error:
            if pending is not None and _contains_timeout(error):
                self.reason = ("таймаут вызова; состояние операции неизвестно. "
                               "Не повторяй запись автоматически, сначала проверь результат")
            else:
                self.reason = f"соединение недоступно ({type(error).__name__})"
            self.notify(self.config.name, False, self.reason)
        finally:
            self.available = False
            self.ready.set()
            if pending is not None and not pending.done():
                pending.set_result(failure(self.reason))
            while not self.queue.empty():
                item = self.queue.get_nowait()
                if item is not None and not item[2].done():
                    item[2].set_result(failure(self.reason))


class MCPRouter:
    def __init__(self, configs, on_status=None):
        if len({config.name for config in configs}) != len(configs):
            raise ValueError("Имена серверов должны быть уникальными.")
        if any(not config.name.isidentifier() or "__" in config.name for config in configs):
            raise ValueError("Некорректное имя сервера.")
        notify = on_status or (lambda *args: None)
        self.connections = {config.name: _Connection(config, notify) for config in configs}
        self.routes = {}
        self.tools = []
        self.history = []

    async def __aenter__(self):
        try:
            for connection in self.connections.values():
                connection.task = asyncio.create_task(connection.run())

            async def ready_or_unavailable(connection):
                try:
                    await asyncio.wait_for(connection.ready.wait(), timeout=15)
                except TimeoutError:
                    connection.reason = "таймаут подключения"
                    connection.available = False
                    connection.notify(connection.config.name, False, connection.reason)
                    connection.task.cancel()

            await asyncio.gather(*(ready_or_unavailable(connection)
                                   for connection in self.connections.values()))
            for name, connection in self.connections.items():
                if connection.available:
                    for tool in connection.tools:
                        qualified = f"{name}__{tool.name}"
                        if qualified in self.routes:
                            raise ValueError("Сервер вернул повторяющиеся имена инструментов.")
                        self.routes[qualified] = (name, tool.name)
                        self.tools.append(tool.model_copy(update={
                            "name": qualified,
                            "description": f"Сервер {name}. {tool.description or ''}",
                        }))
            return self
        except BaseException:
            await self.__aexit__(None, None, None)
            raise

    async def __aexit__(self, *_):
        tasks = [connection.task for connection in self.connections.values() if connection.task]
        for connection in self.connections.values():
            if connection.task and not connection.task.done():
                connection.queue.put_nowait(None)
        if tasks:
            try:
                await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), timeout=8)
            except TimeoutError:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)

    def status_summary(self):
        return {name: "доступен" if connection.available else connection.reason
                for name, connection in self.connections.items()}

    async def call_tool(self, name, arguments):
        route = self.routes.get(name)
        if route is None:
            return failure(f"Инструмент {name} не найден среди подключённых серверов.")
        server, original = route
        connection = self.connections[server]
        if not connection.available:
            return failure(f"Сервер {server} недоступен. Результат не получен.")
        future = asyncio.get_running_loop().create_future()
        connection.queue.put_nowait((original, arguments, future))
        try:
            result = await asyncio.wait_for(future, timeout=33)
            self.history.append({"tool": name, "arguments": arguments,
                                 "is_error": bool(result.isError)})
            return result
        except TimeoutError:
            # Не повторяем изменяющую операцию: после таймаута её результат неизвестен.
            connection.reason = "таймаут; состояние последней операции неизвестно"
            connection.available = False
            connection.task.cancel()
            return failure(f"Сервер {server}: {connection.reason}. Не повторяй запись автоматически.")
