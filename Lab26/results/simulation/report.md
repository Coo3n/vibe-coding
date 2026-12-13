# Day 26 · ИМИТАЦИЯ задания

**ИМИТАЦИЯ: все числовые результаты и ответы ниже — синтетические fixtures, не измерения M4 Max и не ответы запущенной модели.**
Режим без Ollama/GPU/сети. Предел оборудования не проверялся.
RSS is sampled process memory; `size_vram` is Ollama's reported allocation, not an independent RAM sensor.

## Environment

```json
{
  "mode": "ИМИТАЦИЯ / SIMULATION",
  "hardware": "No GPU used; hardware benchmark not performed",
  "note": "All metric values, model metadata and outputs are synthetic fixtures."
}
```

## Синтетические метаданные моделей (не ответ /api/show)

- `fixture-qwen2.5:1.5b`: 1.000 GiB on disk; quantization `Q4_K_M (fixture)`; parameters `1.5b (fixture)`.
- `fixture-qwen2.5:3b`: 2.000 GiB on disk; quantization `Q4_K_M (fixture)`; parameters `3b (fixture)`.

## Runs

| Run | Model | Status | Wall s | TTFT s | Output tokens | tok/s | RSS GiB |
|---|---|---|---:|---:|---:|---:|---:|
| explain-cold | fixture-qwen2.5:1.5b | ok | 2.28 | 1.10 | 128 | 100.00 | 1.25 |
| explain-warm | fixture-qwen2.5:1.5b | ok | 1.30 | 0.12 | 128 | 100.00 | 1.25 |
| code-cold | fixture-qwen2.5:1.5b | ok | 2.28 | 1.10 | 128 | 100.00 | 1.25 |
| code-warm | fixture-qwen2.5:1.5b | ok | 1.30 | 0.12 | 128 | 100.00 | 1.25 |
| reason-cold | fixture-qwen2.5:1.5b | ok | 2.28 | 1.10 | 128 | 100.00 | 1.25 |
| reason-warm | fixture-qwen2.5:1.5b | ok | 1.30 | 0.12 | 128 | 100.00 | 1.25 |
| output-short | fixture-qwen2.5:1.5b | ok | 0.34 | 0.12 | 32 | 100.00 | 1.25 |
| output-long | fixture-qwen2.5:1.5b | ok | 2.58 | 0.12 | 256 | 100.00 | 1.25 |
| context-1024-words-128 | fixture-qwen2.5:1.5b | ok | 0.34 | 0.12 | 32 | 100.00 | 1.25 |
| context-1024-words-4096 | fixture-qwen2.5:1.5b | ok | 0.34 | 0.12 | 32 | 100.00 | 1.25 |
| context-8192-words-4096 | fixture-qwen2.5:1.5b | ok | 0.34 | 0.12 | 32 | 100.00 | 1.25 |
| context-32768-words-12000 | fixture-qwen2.5:1.5b | ok | 0.34 | 0.12 | 32 | 100.00 | 1.25 |
| explain-cold | fixture-qwen2.5:3b | ok | 3.13 | 1.10 | 128 | 60.00 | 2.50 |
| explain-warm | fixture-qwen2.5:3b | ok | 2.15 | 0.12 | 128 | 60.00 | 2.50 |
| code-cold | fixture-qwen2.5:3b | ok | 3.13 | 1.10 | 128 | 60.00 | 2.50 |
| code-warm | fixture-qwen2.5:3b | ok | 2.15 | 0.12 | 128 | 60.00 | 2.50 |
| reason-cold | fixture-qwen2.5:3b | ok | 3.13 | 1.10 | 128 | 60.00 | 2.50 |
| reason-warm | fixture-qwen2.5:3b | ok | 2.15 | 0.12 | 128 | 60.00 | 2.50 |
| output-short | fixture-qwen2.5:3b | ok | 0.55 | 0.12 | 32 | 60.00 | 2.50 |
| output-long | fixture-qwen2.5:3b | ok | 4.29 | 0.12 | 256 | 60.00 | 2.50 |
| context-1024-words-128 | fixture-qwen2.5:3b | ok | 0.55 | 0.12 | 32 | 60.00 | 2.50 |
| context-1024-words-4096 | fixture-qwen2.5:3b | ok | 0.55 | 0.12 | 32 | 60.00 | 2.50 |
| context-8192-words-4096 | fixture-qwen2.5:3b | ok | 0.55 | 0.12 | 32 | 60.00 | 2.50 |
| context-32768-words-12000 | fixture-qwen2.5:3b | ok | 0.55 | 0.12 | 32 | 60.00 | 2.50 |

## Context probes

Prefix-marker loss alone does not prove truncation; compare effective input counts, server warnings and retained tail marker. No hardware maximum is inferred.

- `context-1024-words-128`: {"requested_words": 128, "num_ctx": 1024, "outcome": "marker_recalled"}; prompt_eval_count=160.
- `context-1024-words-4096`: {"requested_words": 4096, "num_ctx": 1024, "outcome": "input_truncation_or_retrieval_failure"}; prompt_eval_count=992.
- `context-8192-words-4096`: {"requested_words": 4096, "num_ctx": 8192, "outcome": "marker_recalled"}; prompt_eval_count=4128.
- `context-32768-words-12000`: {"requested_words": 12000, "num_ctx": 32768, "outcome": "marker_recalled"}; prompt_eval_count=12032.
- `context-1024-words-128`: {"requested_words": 128, "num_ctx": 1024, "outcome": "marker_recalled"}; prompt_eval_count=160.
- `context-1024-words-4096`: {"requested_words": 4096, "num_ctx": 1024, "outcome": "input_truncation_or_retrieval_failure"}; prompt_eval_count=992.
- `context-8192-words-4096`: {"requested_words": 4096, "num_ctx": 8192, "outcome": "marker_recalled"}; prompt_eval_count=4128.
- `context-32768-words-12000`: {"requested_words": 12000, "num_ctx": 32768, "outcome": "marker_recalled"}; prompt_eval_count=12032.

## Outputs (quality evidence)

### explain-cold · fixture-qwen2.5:1.5b

[SIMULATED ANSWER] Air molecules scatter short blue wavelengths more than red.

### explain-warm · fixture-qwen2.5:1.5b

[SIMULATED ANSWER] Air molecules scatter short blue wavelengths more than red.

### code-cold · fixture-qwen2.5:1.5b

[SIMULATED ANSWER]
def unique_stable(items):
    return list(dict.fromkeys(items))

### code-warm · fixture-qwen2.5:1.5b

[SIMULATED ANSWER]
def unique_stable(items):
    return list(dict.fromkeys(items))

### reason-cold · fixture-qwen2.5:1.5b

[SIMULATED ANSWER] 120 / 3 = 40; 9 * 40 = 360; 500 - 360 = 140 rubles.

### reason-warm · fixture-qwen2.5:1.5b

[SIMULATED ANSWER] 120 / 3 = 40; 9 * 40 = 360; 500 - 360 = 140 rubles.

### output-short · fixture-qwen2.5:1.5b

[SIMULATED] 1 2 3 ...

### output-long · fixture-qwen2.5:1.5b

[SIMULATED] 1 2 3 ...

### context-1024-words-128 · fixture-qwen2.5:1.5b

PREFIX_59327 TAIL_82614

### context-1024-words-4096 · fixture-qwen2.5:1.5b

TAIL_82614

### context-8192-words-4096 · fixture-qwen2.5:1.5b

PREFIX_59327 TAIL_82614

### context-32768-words-12000 · fixture-qwen2.5:1.5b

PREFIX_59327 TAIL_82614

### explain-cold · fixture-qwen2.5:3b

[SIMULATED ANSWER] Air molecules scatter short blue wavelengths more than red.

### explain-warm · fixture-qwen2.5:3b

[SIMULATED ANSWER] Air molecules scatter short blue wavelengths more than red.

### code-cold · fixture-qwen2.5:3b

[SIMULATED ANSWER]
def unique_stable(items):
    return list(dict.fromkeys(items))

### code-warm · fixture-qwen2.5:3b

[SIMULATED ANSWER]
def unique_stable(items):
    return list(dict.fromkeys(items))

### reason-cold · fixture-qwen2.5:3b

[SIMULATED ANSWER] 120 / 3 = 40; 9 * 40 = 360; 500 - 360 = 140 rubles.

### reason-warm · fixture-qwen2.5:3b

[SIMULATED ANSWER] 120 / 3 = 40; 9 * 40 = 360; 500 - 360 = 140 rubles.

### output-short · fixture-qwen2.5:3b

[SIMULATED] 1 2 3 ...

### output-long · fixture-qwen2.5:3b

[SIMULATED] 1 2 3 ...

### context-1024-words-128 · fixture-qwen2.5:3b

PREFIX_59327 TAIL_82614

### context-1024-words-4096 · fixture-qwen2.5:3b

TAIL_82614

### context-8192-words-4096 · fixture-qwen2.5:3b

PREFIX_59327 TAIL_82614

### context-32768-words-12000 · fixture-qwen2.5:3b

PREFIX_59327 TAIL_82614
