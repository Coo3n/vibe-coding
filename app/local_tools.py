"""Локальные инструменты агента; файловые операции выполняет только MCP."""

import asyncio
import json

from mcp.types import Tool

from .client import ClientError


STORY_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "text": {"type": "string"},
    },
    "required": ["title", "text"],
    "additionalProperties": False,
}


class LocalTools:
    def __init__(self, client):
        self.client = client
        self.tools = {
            "generate_fairy_tale": Tool(
                name="generate_fairy_tale",
                description=(
                    "Локальный Python-инструмент. Придумывает оригинальную короткую сказку "
                    "на русском языке по теме отдельным запросом к модели. Возвращает заголовок "
                    "и готовый текст. Не читает и не создаёт файлы. Используй только когда "
                    "пользователь просит придумать сказку; записать результат можно через write_file MCP."
                ),
                inputSchema={
                    "type": "object",
                    "properties": {
                        "topic": {"type": "string", "minLength": 1, "maxLength": 2000,
                                  "description": "Тема и пожелания пользователя к сказке"},
                    },
                    "required": ["topic"],
                    "additionalProperties": False,
                },
            ),
        }

    async def execute(self, name, arguments):
        if name != "generate_fairy_tale":
            return {"isError": True, "message": f"Неизвестный локальный инструмент: {name}"}
        if not arguments["topic"].strip():
            return {"isError": True, "message": "Тема сказки не должна быть пустой."}
        try:
            story, _ = await asyncio.to_thread(
                self.client.complete,
                [
                    {"role": "system", "content": json.dumps({"instruction":
                        "Придумай оригинальную завершённую добрую сказку на русском "
                        "языке по теме пользователя, примерно 150–250 слов. Верни "
                        "заголовок и текст по схеме. Не утверждай, что работал с файлами."},
                        ensure_ascii=False)},
                    {"role": "user", "content": json.dumps(arguments, ensure_ascii=False)},
                ],
                schema_name="fairy_tale", schema=STORY_SCHEMA, phase="Генерация сказки",
            )
        except ClientError as error:
            return {"isError": True, "message": str(error)}
        if not story["title"].strip() or not story["text"].strip():
            return {"isError": True, "message": "Модель вернула пустой заголовок или текст сказки."}
        return {
            "isError": False,
            "content": f"# {story['title'].strip()}\n\n{story['text'].strip()}\n",
        }
