# Задание 27 · Жизненный цикл потокового Ollama CLI

**ИМИТАЦИЯ:** реальный CLI с симулированным Ollama, без запуска модели.

[Описание и запуск](Lab27/README.md) · [Код](Lab27/ollama_cli.py) · [Видео: симуляция Ollama](Lab27/results/demo.mp4) · [Транскрипт](Lab27/results/demo.log)

```bash
python3 -m Lab27.ollama_cli --model qwen2.5:1.5b --prompt "Объясни потоковую генерацию"
python3 -m unittest discover -s Lab27/tests -v
```

Python 3.11+, macOS/Linux, локальный Ollama с подготовленной моделью.
Без Python-зависимостей. Поток, прогресс, Ctrl-C, таймауты, ошибки и отказ
второму запросу. Сохранённое видео — **replay реального CLI с fake HTTP-сервером**,
не доказательство реального inference. GPU-прогон ещё не выполнялся.

## Задание 25 · RAG с памятью диалога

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
