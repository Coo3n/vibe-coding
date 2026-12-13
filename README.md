# Задание 29 · Оптимизация локальной LLM — ИМИТАЦИЯ

[Описание и запуск](Lab29/README.md) · [Демо-отчёт](Lab29/results/simulation/report.md) · [Видео replay](Lab29/results/demo.mp4)

Лёгкая офлайн-имитация: 7 конфигураций × 10 вопросов, проверка ответов, таблица и демонстрационный выбор. **Метрики синтетические: это не реальные измерения модели, RAM или квантизации.**

```bash
python3 Lab29/main.py --simulate --output Lab29/results/simulation
python3 -m unittest discover -s Lab29/tests -v
```

Реальный последовательный Ollama runner сохранён для будущего запуска; в этом задании GPU и загрузки моделей не использовались.

Предыдущее задание: [Lab25 — RAG с памятью диалога](Lab25/README.md).
