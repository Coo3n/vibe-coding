# Задание 23 · Реранкинг и фильтрация

[Описание и запуск](Lab23/README.md) · [Отчёт Terra](Lab23/results/terra-1/report.md) · [Видео демонстрации](Lab23/results/demo.mp4)

## Запуск из корня репозитория

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r Lab23/requirements.txt
.venv/bin/python Lab23/main.py --demo --codex --model gpt-6.1-terra
```

Для просмотра сохранённого прогона без новых запросов к модели выполните

```bash
.venv/bin/python Lab23/main.py --show-results Lab23/results/terra-1/report.json --replay-steps
```
