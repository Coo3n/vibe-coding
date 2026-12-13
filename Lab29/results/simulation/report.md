# Day29 — local model optimization

**ИМИТАЦИЯ / SIMULATION: all timings, memory, disk sizes and metadata below are synthetic fixtures, NOT hardware measurements. Selected config is a demo choice only.**

Selection rule (declared before run): highest correct/10 among complete, error-free variants, then lowest median warm TTFT, then lowest observed RSS.

| Variant | Correct | TTFT median s | Decode tok/s | Peak RSS GiB | Disk GiB | Status |
|---|---:|---:|---:|---:|---:|---|
| baseline-q4 | 10/10 | 0.325 | 35.000 | 2.400 | 1.800 | complete |
| same-size-q8 | 10/10 | 0.465 | 26.000 | 3.800 | 3.100 | complete |
| smaller-q4 | 9/10 | 0.174 | 58.000 | 1.500 | 1.000 | complete |
| context-512 | 9/10 | 0.255 | 37.000 | 2.100 | 1.800 | complete |
| context-8192 | 10/10 | 0.434 | 33.000 | 3.200 | 1.800 | complete |
| prompt-deliberate | 10/10 | 0.374 | 34.000 | 2.400 | 1.800 | complete |
| prompt-fewshot | 10/10 | 0.294 | 36.000 | 2.400 | 1.800 | complete |

## Chosen configuration

```json
{
  "name": "prompt-fewshot",
  "model": "qwen2.5:3b",
  "context": 2048,
  "template": "fewshot",
  "quantization": "Q4_K_M",
  "parameters": "3.1B"
}
```

## Per-question correctness

| Question | baseline-q4 | same-size-q8 | smaller-q4 | context-512 | context-8192 | prompt-deliberate | prompt-fewshot |
|---|---|---|---|---|---|---|---|
| arithmetic | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| inventory | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| percentage | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| equation | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| perimeter | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| sequence | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| median | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| logic | ✓ | ✓ | ✗ | ✗ | ✓ | ✓ | ✓ |
| time | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| remainder | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |

## Simulation limitations

- ИМИТАЦИЯ: answers and TTFT/tps/RSS/disk values are synthetic fixtures.
- No Ollama request, model download, hardware timing, RAM sampling or quantization verification occurred.
- Correctness is evaluated by the real exact-JSON grader against fixed gold answers.
- prompt-fewshot is a demonstration choice from fixtures, not a measured model recommendation.
- Full real-run methodology is documented in Lab29/README.md; this report is not evidence of it.
