# День 31 · Маяк

Небольшой сервис бронирования переговорных: веб, Node API и SwiftUI-клиент.
Один проект для дней 31–35; ветки выделяют сценарий каждого задания.

**Локальный демостенд.** По умолчанию ответы даёт scripted demo-провайдер:
операции выбирает код, а не LLM. Видео показывает настоящий интерфейс и HTTP-запросы,
но не является доказательством работы облачной модели или VPS.

## Запуск

Node.js 22+, без установки npm-зависимостей:

```bash
npm start
# http://localhost:8131
npm test
```

Для проверки интерфейса в существующей среде с Playwright и Chrome:

```bash
node scripts/check-web.mjs
```

## Структура

```text
apps/api/           HTTP API, провайдер, операции, кэш и метрики
apps/web/           Веб-клиент: комнаты, помощник, мониторинг
apps/mobile/        Нативный SwiftUI-клиент и проверка URLSession
packages/contracts/ Общий OpenAPI-контракт и типы
packages/client/    Общий клиент HTTP для веба и JS-интеграций
infra/             Docker Compose, TLS, systemd timer
scripts/           Сборка mobile, observer и запись видео
```

## Что можно показать

- Поиск комнаты и проверка доступности — два инструмента подряд.
- Уточнение количества участников и времени; источники из локальных правил.
- Создание брони только после подтверждения; повторный токен отклоняется.
- Метрики реальных запросов текущего процесса, ошибки и сводка наблюдателя.
- Ограниченный demo-прогон: 12 вызовов провайдера без кэша против 2 с кэшем.
- Подбор комнат по размеру команды без изменения бронирований.

Нулевые токены и стоимость в demo — не выдуманные замеры LLM. Искусственная задержка
200 мс нужна только для воспроизводимого сценария интерфейса.

## Мобильное приложение

```bash
bash scripts/build-mobile.sh
```

[Исходники и запуск](apps/mobile/README.md) ·
[Собранный arm64 Simulator ZIP](results/mobile-simulator.zip).
Это настоящий simulator `.app`, **не IPA для телефона**. SDK доступен, но
simulator runtime в этой среде не установлен, поэтому запуск UI не заявляется.

## Развёртывание

```bash
docker compose --env-file /etc/mayak.env -f infra/compose.yml up -d --build --wait
```

[Рецепт и secrets CI](infra/README.md). Push в `main` может включать автодеплой
после настройки VPS/secrets и `ENABLE_AUTO_DEPLOY=true`. Здесь Docker, VPS,
доставка webhook и перезапуск удалённого сервера **не проверялись**.
Брони хранятся в памяти; публичная production-эксплуатация требует auth и БД.

Опциональный OpenAI-compatible провайдер включается **на сервере**
через `PROVIDER=openai`, `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENAI_MODEL`.
Ключи не нужны демостенду и не попадают в клиенты.

## Видео и отчёт

[Видео дня 31](results/day31/demo.mp4) · [Отчёт](results/day31/report.md).
Видео — непрерывная запись браузера с локальным demo API, без подмены ответов
в браузере. Звук не записывался.

| День | Сценарий | Ветка |
|---|---|---|
| 31 | Монорепозиторий, API и клиенты | [task-31](https://github.com/Coo3n/vibe-coding/tree/task-31) |
| 32 | Помощник, инструменты и подтверждение | [task-32](https://github.com/Coo3n/vibe-coding/tree/task-32) |
| 33 | Метрики и наблюдатель | [task-33](https://github.com/Coo3n/vibe-coding/tree/task-33) |
| 34 | Кэш, ограничения и ошибки | [task-34](https://github.com/Coo3n/vibe-coding/tree/task-34) |
| 35 | Подбор комнаты под размер команды | [task-35](https://github.com/Coo3n/vibe-coding/tree/task-35) |
