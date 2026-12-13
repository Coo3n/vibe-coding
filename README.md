# Задание 28 · локальный RAG — ИМИТАЦИЯ

[Описание и запуск](Lab28/README.md) · [Результаты симуляции](Lab28/results/simulation.json) · [Видео replay](Lab28/results/demo.mp4)

```bash
python3 -m pip install -r Lab28/requirements.txt
python3 Lab28/main.py --simulate --output Lab28/results/simulation.json
python3 -m unittest discover -v
```

Это демонстрация с gold-aware fixture, **не реальные ответы Ollama и не
измерение качества/скорости модели**. GPU не использовался, расходы не заявлены.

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
