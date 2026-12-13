# День 26 — локальные LLM: имитация эксперимента

По уточнению задания выполнена **лёгкая имитация**, а не реальный
аппаратный бенчмарк. [Видео](results/demo.mp4) ·
[Отчёт](results/simulation/report.md) · [JSON](results/simulation/report.json).

## Быстрый запуск — без зависимостей, сети и GPU

```bash
python3 Lab26/benchmark.py --simulate --output Lab26/results/simulation
python3 -m unittest discover -s Lab26 -v
python3 Lab26/benchmark.py --replay Lab26/results/simulation/report.json --summary
```

24 синтетических сценария показывают сравнение условных Qwen2.5 1.5B и 3B:
три задачи (объяснение, код, арифметика), cold/warm, короткий/длинный ответ,
контекст 1024/8192/32768 и превышение заданного окна. Все размеры, времена,
RSS, token counts, quantization и ответы в этих результатах — **fixtures**.
Они не доказывают качество модели, её скорость или предел памяти компьютера.

## Настоящий режим (опционально)

CLI также умеет обращаться к локальному Ollama:

```bash
ollama serve
ollama pull qwen2.5:1.5b
ollama pull qwen2.5:3b
python3 Lab26/benchmark.py --context --output Lab26/results/real
```

В реальном режиме `/api/show` даёт фактическую квантовку, `/api/tags` —
логический размер модели на диске (не физический расход с учётом общих blobs).
`eval_count / (eval_duration / 1e9)` — скорость генерации без загрузки/prefill.
TTFT — время до первого текстового токена, включая загрузку и prefill.
Cold означает выгрузку модели, но не очистку файлового кеша ОС.
RSS runner-процессов опрашивается каждые 0.5 секунды; это не весь расход
unified memory. `/api/ps` сохраняется отдельно для Metal/VRAM allocation.

Ограничения: 180 секунд на запрос, по умолчанию 32 GiB RSS и консервативная
предварительная оценка допуска. Проверка RSS закрывает поток после превышения;
она не является гарантией жёсткого OS memory cap, особенно во время prefill.
Максимальный тестовый `num_ctx` — 32768. Потеря префикса сама по себе может
означать ошибку retrieval; сопоставляйте её с `prompt_eval_count` и логами.
Safety cutoff не называется OOM. Предел оборудования **не найден и не искался**.

## Что действительно происходило

Ollama 0.40.11 на M4 Max / 64 GiB отвечал на `/api/tags` и `/api/ps`.
До смены объёма задания загрузки Qwen прерывались сетевыми EOF/reset.
Новые модели не установлены; реальных inference-замеров не получено.
Существующие пользовательские модели не изменялись. Затем по уточнению
загрузки прекращены; GPU для демонстрации не используется.

Видео — воспроизведение **сохранённого вывода команды имитации**, не запись
реального inference. Надпись «ИМИТАЦИЯ / SIMULATION» видна на каждой странице.
Сборка видео (macOS, Swift/AppKit, ffmpeg):

```bash
python3 Lab26/benchmark.py --simulate --output Lab26/results/simulation > Lab26/results/demo.log
python3 Lab26/terminal_video.py Lab26/results/demo.log Lab26/results/demo.mp4 --title 'Day 26 - ИМИТАЦИЯ / SIMULATION' --seconds 12
```
