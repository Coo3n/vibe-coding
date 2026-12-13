# День 30 — локально-облачное приложение

**Демонстрация — явная имитация по уточнённому запросу пользователя.**
20 fixture-сценариев online/offline, без GPU и новых cloud вызовов.
[Отчёт](results/report.md) · [Видео replay](results/demo.mp4) · [JSON](results/simulation.json)

```bash
python3 -m Lab30.simulate
python3 -m unittest discover -s Lab30 -v
```

Python CLI без внешних зависимостей: Ollama → детерминированные проверки →
при необходимости защищённый cloud-прокси. Каждое обращение сначала локальное.
`--private` запрещает cloud **всегда**, включая ошибки и длинный контекст.
`--offline` сохраняет локальную работу и запрещает cloud транспорт приложения.

## Запуск

```bash
ollama pull qwen2.5:3b
# Один и тот же случайный токен в обоих терминалах; это НЕ cloud API key.
export LAB30_PROXY_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
python3 -m Lab30.hybrid serve --env-file /absolute/path/to/.env
```

`.env` читает **только сервер**: `LLM_API_KEY`, `LLM_API_URL`, `LLM_MODEL`
(также поддержаны `API_TOKEN`, `API_URL`, `MODEL` из ранних лабораторных).
API должен быть OpenAI-compatible HTTPS. `.env` не копируется и не коммитится.
В другом терминале задайте тот же `LAB30_PROXY_TOKEN`:

```bash
python3 -m Lab30.hybrid ask 'What is a Python list?'
python3 -m Lab30.hybrid ask 'Compare database isolation levels.' --complex
python3 -m Lab30.hybrid ask 'Synthetic private appointment Monday 10.' --private --complex
python3 -m Lab30.hybrid ask 'Explain backups.' --offline
python3 -m unittest discover -s Lab30 -v
python3 -m Lab30.benchmark --output Lab30/results/online.json --input-rate 1 --output-rate 2
python3 -m Lab30.benchmark --offline --output Lab30/results/offline.json
```

Тарифы — явно конфигурируемый **сценарий USD/1 млн токенов**, не счёт
провайдера. Сохранены реальные `prompt_tokens`/`completion_tokens` cloud и
`prompt_eval_count`/`eval_count` Ollama. Для theoretical all-cloud используются
токены реально выбранного ответа (локальный токенизатор для local-only):
это приближение, не реальный прогон private через cloud. Повторный локальный
расход перед fallback учитывается отдельно и не объявляется бесплатным железом.

## Маршрутизация и безопасность

- Код, не LLM, выбирает маршрут: сначала Ollama; cloud после невалидного JSON,
  короткого/отказного ответа, `--complex` или >400 символов.
- JSON `{"answer":"..."}`, минимум 8 символов и простой refusal gate.
  Проверка не гарантирует фактологию; нет обещания «облако всегда умнее».
- Private/offline не допускают fallback. При локальной ошибке возвращается
  явная ошибка, а не незаметная утечка в облако.
- Прокси слушает только `localhost`, требует Bearer token ≥24 символов,
  отклоняет любой Origin, не включает CORS и повторно отвергает private.
  Это персональный локальный прототип, не production multi-user gateway.
- HTTP socket timeouts: Ollama/cloud 60s, клиент прокси 65s; без retry.
  Это таймаут сетевых операций, не строгий общий wall-clock дедлайн.
- Loopback HTTP использует явный пустой proxy map: системные/env proxy не
  получают private traffic. Cloud transport отдельно может использовать proxy.
- Прокси не пишет запросы/ответы/заголовки в логи. Метаданные отчёта сохраняются
  на диск; prompts/answers benchmark не сохраняются. Синтетический набор открыт.
  Облачная политика retention неизвестна, данные запроса всё же покидают устройство.
- Байты — UTF-8 prompt content, не HTTP/TLS/system overhead или RAM модели.
  Attempted и confirmed/unknown provider exposure разделены; неизвестный расход
  делает итоговую сумму incomplete, не «$0». Retention провайдера неизвестен.
- Offline демонстрация — запрет cloud транспорта приложения.
  **Физическое отключение сети не тестировалось.** Ollama остаётся loopback HTTP.

## Артефакты

- [Реальный cloud smoke через прокси](results/cloud-smoke.json).
- [Имитация 20 сценариев](results/report.md) и [видео replay](results/demo.mp4).
  Fixture backends в simulate/test явно маркированы и не выдаются за cloud.
