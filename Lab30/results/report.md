# Day30 — SIMULATION, не реальный benchmark моделей

По уточнённому запросу выполнена лёгкая имитация: один набор из 20 синтетических
запросов в online и offline режимах. Ответы и token usage — **fixtures**.
Новых сетевых вызовов в имитации нет.

| Сценарий | Local / cloud | Fixture tariff scenario | Fixture all-cloud |
|---|---:|---:|---:|
| Online | 14 / 6 | $0.000450 | $0.001500 |
| Offline | 20 / 0 | $0 | $0.001500 |

Тарифный пример $1 input / $2 output за 1 млн fixture-токенов. Это арифметика
симуляции, **не реальные расходы и не измеренная экономия**.
Online: 464 UTF-8 prompt bytes в simulated cloud attempts и 806 local-only;
offline: 0 и 1270. Это сценарные счётчики, не измерение wire traffic/retention.
Все 6 private запросов остаются локальными, включая сложные.

Отдельно ранее реально проверен HTTPS cloud через authenticated localhost proxy:
модель `coder`, 46 input + 94 output tokens; [cloud-smoke.json](cloud-smoke.json).
Этот smoke не подменяет полный benchmark и не включён в таблицу имитации.

## Проверки и ограничения

- 23 unit/integration теста: routing, private/offline, loopback auth/Origin,
  proxy bypass при враждебных proxy env, timeout, сохранение usage при truncation,
  incomplete-cost accounting и exposure-метки.
- `python3 -m unittest discover -s Lab30 -v`: 23 passed. Корневой
  `python3 -m unittest discover -v`: Lab30 проходит, но существующий
  `rag_common` не импортируется без `rich` в системном Python; вне scope Lab30.
- Реальный Ollama/qwen2.5:3b inference не выполнялся; GPU не использован.
- Физическое отключение сети не тестировалось. Offline — политика приложения.
- Реальный CLI и сервер готовы к отдельному запуску, но качество модели не оценено.
- Для реальных ошибок неизвестный cloud usage делает итоговую стоимость `null`,
  не нулём. Attempted bytes не считаются подтверждённой утечкой/retention.
- Cloud provider retention неизвестен; локальный proxy не пишет payload в лог.
- [Видео](demo.mp4) — **replay сохранённого вывода симуляции**, не живая сессия модели.
  Надпись renderer “REPLAY OF SAVED REAL OUTPUT” означает реальный stdout команды
  `python3 -m Lab30.simulate`, а не реальные вызовы local/cloud моделей.

[JSON](simulation.json) · [Исходный stdout](demo.log)
