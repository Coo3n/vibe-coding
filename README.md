# Задание 22 · Первый RAG-запрос

[Описание и запуск](Lab22/README.md) · [Отчёт Terra](Lab22/results/terra-1/report.md) · [Видео демонстрации](Lab22/results/demo.mp4)

## Запуск из корня репозитория

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r Lab22/requirements.txt
.venv/bin/python Lab22/main.py --demo --codex --model gpt-6.1-terra
```

Для просмотра сохранённого прогона без новых запросов к модели выполните

```bash
.venv/bin/python Lab22/main.py --show-results Lab22/results/terra-1/report.json --replay-steps
```
