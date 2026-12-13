# Задание 30 · Local-first hybrid routing

[Описание и запуск Lab30](Lab30/README.md) · [Отчёт имитации](Lab30/results/report.md)
· [Видео replay](Lab30/results/demo.mp4). Runnable Ollama + cloud CLI;
демонстрация по запросу пользователя — fixtures, не реальный benchmark.

## Предыдущая лабораторная

### Задание 25 · RAG с памятью диалога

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
