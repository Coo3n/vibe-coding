# Задание 26 · Локальные LLM — имитация

[Описание и запуск](Lab26/README.md) · [Отчёт](Lab26/results/simulation/report.md) · [Видео](Lab26/results/demo.mp4)

```bash
python3 Lab26/benchmark.py --simulate --output Lab26/results/simulation
python3 -m unittest discover -s Lab26 -v
```

**ИМИТАЦИЯ:** демонстрационные результаты синтетические, не реальные замеры
оборудования. Реальный Ollama-режим сохранён как опциональный.

## Предыдущее задание 25 · RAG с памятью диалога

[Описание и запуск](Lab25/README.md) · [Отчёт Terra](Lab25/results/terra-1/report.md) · [Видео демонстрации](Lab25/results/demo.mp4)

## Запуск из корня репозитория

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r Lab25/requirements.txt
.venv/bin/python Lab25/main.py --demo --codex --model gpt-6.1-terra
```

Для просмотра сохранённого прогона без новых запросов к модели выполните

```bash
.venv/bin/python Lab25/main.py --show-results Lab25/results/terra-1/report.json --replay-steps
```
