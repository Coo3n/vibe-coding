# Задание 24 · Цитаты, источники и антигаллюцинации

[Описание и запуск](Lab24/README.md) · [Отчёт Terra](Lab24/results/terra-1/report.md) · [Видео демонстрации](Lab24/results/demo.mp4)

## Запуск из корня репозитория

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r Lab24/requirements.txt
.venv/bin/python Lab24/main.py --demo --codex --model gpt-6.1-terra
```

Для просмотра сохранённого прогона без новых запросов к модели выполните

```bash
.venv/bin/python Lab24/main.py --show-results Lab24/results/terra-1/report.json --replay-steps
```
