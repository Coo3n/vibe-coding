# Задание 21 · Индексация документов

[Описание и запуск](Lab21/README.md) · [Отчёт Terra](Lab21/results/terra-1/report.md) · [Видео демонстрации](Lab21/results/demo.mp4)

## Запуск из корня репозитория

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r Lab21/requirements.txt
.venv/bin/python Lab21/main.py --demo --codex --model gpt-6.1-terra
```

Для просмотра сохранённого прогона без новых запросов к модели выполните

```bash
.venv/bin/python Lab21/main.py --show-results Lab21/results/terra-1/report.json --replay-steps
```
