#!/usr/bin/env python3
"""Reproducible, bounded local Ollama benchmark; Python standard library only."""
import argparse
import datetime as dt
import json
import ipaddress
import platform
import subprocess
import threading
import time
import textwrap
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

GIB = 1024**3
PROMPTS = {
    "explain": "Explain why the sky is blue in plain English. Give an accurate concise answer.",
    "code": "Write a Python function unique_stable(items) that removes duplicates while preserving order. Include a short example.",
    "reason": "A shop sells 3 notebooks for 120 rubles. Alice buys 9 notebooks and pays 500 rubles. Explain her change step by step.",
}


def metrics(raw):
    duration = raw.get("eval_duration", 0)
    return {
        "tokens_per_second": raw.get("eval_count", 0) / (duration / 1e9) if duration else None,
        **{key: raw.get(key) for key in ("eval_count", "prompt_eval_count", "eval_duration",
           "prompt_eval_duration", "load_duration", "total_duration", "done_reason")},
    }


def context_outcome(marker, response, requested_words, num_ctx):
    if marker in response:
        return "marker_recalled"
    if requested_words > num_ctx:
        return "input_truncation_or_retrieval_failure"
    return "marker_not_recalled"


def guard(memory_bytes, ceiling_bytes):
    return "safety_cutoff" if memory_bytes > ceiling_bytes else None


def runner_rss():
    """RSS of Ollama runner processes; not total system memory or Metal allocation."""
    result = subprocess.run(["ps", "-axo", "rss=,command="], capture_output=True,
                            text=True, timeout=5, check=True)
    return sum(int(line.split(None, 1)[0]) * 1024 for line in result.stdout.splitlines()
               if "ollama runner" in line or "ollama_llama_server" in line)


class Ollama:
    def __init__(self, base="http://localhost:11434", timeout=180):
        parsed = urllib.parse.urlparse(base)
        try:
            local = parsed.hostname == "localhost" or ipaddress.ip_address(parsed.hostname).is_loopback
        except ValueError:
            local = False
        if parsed.scheme != "http" or not local or parsed.username or parsed.password:
            raise ValueError("Only a local HTTP Ollama endpoint is permitted")
        self.base, self.timeout = base.rstrip("/"), timeout

    def request(self, path, payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(self.base + path, data=data,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as response:
            result = json.load(response)
        if "error" in result:
            raise RuntimeError(result["error"])
        return result

    def generate(self, payload, ceiling_bytes):
        stop, exceeded = threading.Event(), threading.Event()
        samples = []

        def monitor():
            while not stop.is_set():
                try:
                    value = runner_rss()
                    samples.append(value)
                    if guard(value, ceiling_bytes):
                        exceeded.set()
                except (OSError, subprocess.SubprocessError, ValueError):
                    pass
                stop.wait(0.5)

        thread = threading.Thread(target=monitor, daemon=True)
        thread.start()
        start, first, chunks, final = time.monotonic(), None, [], {}
        request = urllib.request.Request(self.base + "/api/generate",
                    data=json.dumps({**payload, "stream": True}).encode(),
                    headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                for line in response:
                    if exceeded.is_set():
                        raise MemoryError("runner RSS ceiling: conservative safety cutoff, not OOM")
                    if time.monotonic() - start > self.timeout:
                        raise TimeoutError("wall-clock deadline exceeded; stream closed")
                    item = json.loads(line)
                    if "error" in item:
                        raise RuntimeError(item["error"])
                    if item.get("response"):
                        if first is None:
                            first = time.monotonic() - start
                        chunks.append(item["response"])
                    if item.get("done"):
                        final = item
            if not final:
                raise RuntimeError("stream ended without final metrics")
            return {"status": "ok", "response": "".join(chunks),
                    "metrics": metrics(final), "raw_final": final,
                    "wall_seconds": time.monotonic() - start,
                    "first_token_seconds": first,
                    "runner_rss_peak_bytes": max(samples, default=0)}
        finally:
            stop.set()
            thread.join(timeout=6)


def markdown(report):
    lines = ["# Day 26 · Local Ollama measurements", "",
             "Actual saved measurements, not estimates. Hardware failure boundary: **not reached**.",
             "Cold = model explicitly unloaded; OS filesystem cache is not cleared.",
             "RSS is sampled process memory; `size_vram` is Ollama's reported allocation, not an independent RAM sensor.",
             "", "## Environment", "", "```json",
             json.dumps(report["environment"], indent=2, ensure_ascii=False), "```", "",
             "## Model metadata (API /tags and /show)", ""]
    if report.get("simulated"):
        lines[0] = "# Day 26 · ИМИТАЦИЯ задания"
        lines[2] = ("**ИМИТАЦИЯ: все числовые результаты и ответы ниже — синтетические fixtures, "
                    "не измерения M4 Max и не ответы запущенной модели.**")
        lines[3] = "Режим без Ollama/GPU/сети. Предел оборудования не проверялся."
        lines[-2] = "## Синтетические метаданные моделей (не ответ /api/show)"
    for model in report["models"]:
        details = model.get("show", {}).get("details", {})
        lines.append(f"- `{model['name']}`: {model.get('size', 0)/GIB:.3f} GiB on disk; "
                     f"quantization `{details.get('quantization_level', 'unknown')}`; "
                     f"parameters `{details.get('parameter_size', 'unknown')}`.")
    lines += ["", "## Runs", "",
              "| Run | Model | Status | Wall s | TTFT s | Output tokens | tok/s | RSS GiB |",
              "|---|---|---|---:|---:|---:|---:|---:|"]

    def number(value):
        return f"{value:.2f}" if isinstance(value, (int, float)) else "n/a"

    for run in report["runs"]:
        m = run.get("metrics", {})
        lines.append(f"| {run['id']} | {run['model']} | {run['status']} | "
                     f"{number(run.get('wall_seconds'))} | {number(run.get('first_token_seconds'))} | "
                     f"{m.get('eval_count', 'n/a')} | {number(m.get('tokens_per_second'))} | "
                     f"{number(run.get('runner_rss_peak_bytes', 0)/GIB)} |")
    lines += ["", "## Context probes", "",
              "Prefix-marker loss alone does not prove truncation; compare effective input counts, "
              "server warnings and retained tail marker. No hardware maximum is inferred.", ""]
    for run in report["runs"]:
        if "context_probe" in run:
            lines.append(f"- `{run['id']}`: {json.dumps(run['context_probe'], ensure_ascii=False)}; "
                         f"prompt_eval_count={run.get('metrics', {}).get('prompt_eval_count')}.")
    lines += ["", "## Outputs (quality evidence)", ""]
    for run in report["runs"]:
        lines += [f"### {run['id']} · {run['model']}", "", run.get("response", run.get("error", "")), ""]
    return "\n".join(lines)


def save(report, output):
    output.mkdir(parents=True, exist_ok=True)
    (output / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    (output / "report.md").write_text(markdown(report))


def summary(report):
    """Concise terminal replay: every number is taken from the saved report."""
    lines = ["DAY 26 - REPLAY OF SAVED REAL OUTPUT (not live inference)",
             "$ python3 Lab26/benchmark.py --context",
             report["environment"].get("hardware", ""), "",
             "Disk metadata from Ollama /tags and /show:"]
    if report.get("simulated"):
        lines[0] = "DAY 26 - ИМИТАЦИЯ / SIMULATION - NOT HARDWARE MEASUREMENTS"
        lines[1] = "$ python3 Lab26/benchmark.py --simulate"
        lines[4] = "All model sizes, timings, token counts and answers are synthetic fixtures."
    for model in report["models"]:
        details = model.get("show", {}).get("details", {})
        lines.append(f"{model['name']}: {model['size']/GIB:.3f} GiB; "
                     f"{details.get('quantization_level', 'unknown')}; "
                     f"{details.get('parameter_size', 'unknown')}")
    lines += ["", "id | model | wall(s) | TTFT(s) | output tokens | tok/s | RSS(GiB)"]
    for run in report["runs"]:
        m = run.get("metrics", {})
        speed = m.get("tokens_per_second")
        lines.append(f"{run['id']} | {run['model']} | {run.get('wall_seconds', 0):.2f} | "
                     f"{run.get('first_token_seconds', 0) or 0:.2f} | {m.get('eval_count')} | "
                     f"{speed:.2f}" if speed is not None else f"{run['id']}: {run['status']}")
        if speed is not None:
            lines[-1] += f" | {run.get('runner_rss_peak_bytes', 0)/GIB:.3f}"
        if "context_probe" in run:
            lines.append(f"  effective input={m.get('prompt_eval_count')} tokens; "
                         f"{run['context_probe']['outcome']}")
    lines += ["", "Selected exact model responses (warm runs):"]
    for run in report["runs"]:
        if run["id"].endswith("-warm"):
            lines += ["", f"> {run['model']} / {run['id']}"]
            lines.extend(textwrap.wrap(run.get("response", ""), 96))
    lines += ["", "Cold means unloaded model, NOT cleared OS filesystem cache.",
              "tok/s = eval_count / eval_duration; TTFT includes load and prefill.",
              "RSS samples do not equal all unified/Metal memory.",
              "Configured context boundary tested; hardware maximum NOT REACHED.",
              "See report.json for prompts, raw final API metrics and /api/ps allocations."]
    if report.get("simulated"):
        lines[-2] = "Context boundary SIMULATED, not tested. Hardware maximum NOT MEASURED."
        lines[-1] = "Fixture JSON is not an Ollama API response; use real mode for actual measurements."
    return "\n".join(lines)


def simulation():
    """Deterministic teaching fixtures, deliberately not presented as measurements."""
    report = {"simulated": True,
        "environment": {"mode": "ИМИТАЦИЯ / SIMULATION",
            "hardware": "No GPU used; hardware benchmark not performed",
            "note": "All metric values, model metadata and outputs are synthetic fixtures."},
        "models": [], "runs": []}
    answers = {
        "explain": "[SIMULATED ANSWER] Air molecules scatter short blue wavelengths more than red.",
        "code": "[SIMULATED ANSWER]\ndef unique_stable(items):\n    return list(dict.fromkeys(items))",
        "reason": "[SIMULATED ANSWER] 120 / 3 = 40; 9 * 40 = 360; 500 - 360 = 140 rubles.",
    }
    for model, size, speed in (("fixture-qwen2.5:1.5b", 1 * GIB, 100),
                               ("fixture-qwen2.5:3b", 2 * GIB, 60)):
        report["models"].append({"name": model, "size": size,
            "show": {"details": {"quantization_level": "Q4_K_M (fixture)",
                                "parameter_size": model.split(":")[1] + " (fixture)"}}})
        scenarios = [(f"{task}-{state}", prompt, answers[task], 128, 2048)
                     for task, prompt in PROMPTS.items() for state in ("cold", "warm")]
        scenarios += [("output-short", "Count upwards.", "[SIMULATED] 1 2 3 ...", 32, 2048),
                      ("output-long", "Count upwards.", "[SIMULATED] 1 2 3 ...", 256, 2048)]
        for context, words in ((1024, 128), (1024, 4096), (8192, 4096), (32768, 12000)):
            scenarios.append((f"context-{context}-words-{words}",
                f"[SIMULATED] prefix + {words} filler words + tail",
                "TAIL_82614" if words > context else "PREFIX_59327 TAIL_82614", 32, context))
        for identifier, prompt, response, count, context in scenarios:
            load = 1.0 if "cold" in identifier else 0.02
            raw = {"eval_count": count, "eval_duration": int(count / speed * 1e9),
                   "prompt_eval_count": min(context - 32, 64),
                   "load_duration": int(load * 1e9), "done_reason": "length"}
            entry = {"simulated": True, "id": identifier, "model": model, "status": "ok",
                "prompt": prompt, "num_ctx": context, "num_predict": count,
                "response": response, "metrics": metrics(raw), "raw_final": raw,
                "wall_seconds": load + count / speed, "first_token_seconds": load + 0.1,
                "runner_rss_peak_bytes": size * 1.25, "cold_requested": "cold" in identifier}
            if identifier.startswith("context-"):
                words = int(identifier.rsplit("-", 1)[1])
                entry["metrics"]["prompt_eval_count"] = min(words + 32, context - 32)
                entry["context_probe"] = {"requested_words": words, "num_ctx": context,
                    "outcome": context_outcome("PREFIX_59327", response, words, context)}
            report["runs"].append(entry)
    return report


def run(args):
    client = Ollama(args.url, args.timeout)
    tags = client.request("/api/tags")["models"]
    models = []
    for name in args.models:
        tag = next((item for item in tags if item["name"] == name), None)
        if tag is None:
            raise SystemExit(f"Model not installed: {name}; run ollama pull {name}")
        models.append({**tag, "show": client.request("/api/show", {"model": name})})
    report = {"environment": {"timestamp_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
              "platform": platform.platform(), "architecture": platform.machine(),
              "hardware": "Apple M4 Max / 16 CPU cores / 64 GiB unified memory",
              "ollama": client.request("/api/version"), "python": platform.python_version(),
              "timeout_seconds": args.timeout, "rss_ceiling_gib": args.memory_gib,
              "seed": 26, "temperature": 0, "sampling_interval_seconds": 0.5},
              "models": models, "runs": []}
    ceiling = args.memory_gib * GIB

    def execute(model, identifier, prompt, context=2048, predict=128, cold=False, probe=None):
        if cold:
            client.request("/api/generate", {"model": model["name"], "keep_alive": 0})
        # Conservative admission estimate, not a measured maximum.
        estimate = model["size"] * 1.5 + context * 128 * 1024
        entry = {"id": identifier, "model": model["name"], "prompt": prompt,
                 "num_ctx": context, "num_predict": predict, "cold_requested": cold,
                 "estimated_admission_bytes": estimate}
        if guard(estimate, ceiling):
            entry.update(status="safety_cutoff", error="conservative admission estimate exceeds ceiling")
        else:
            try:
                entry.update(client.generate({"model": model["name"], "prompt": prompt,
                    "keep_alive": "5m", "think": False, "options": {"seed": 26, "temperature": 0,
                    "num_ctx": context, "num_predict": predict}}, ceiling))
                entry["loaded_models_after"] = client.request("/api/ps")["models"]
            except (OSError, ValueError, RuntimeError, MemoryError) as exc:
                entry.update(status="safety_cutoff" if isinstance(exc, MemoryError) else "runtime_error",
                             error=str(exc))
        if probe:
            marker, words = probe
            entry["context_probe"] = {"requested_words": words, "num_ctx": context,
                "prefix_marker": marker, "tail_marker": "TAIL_82614",
                "outcome": context_outcome(marker, entry.get("response", ""), words, context)}
        report["runs"].append(entry)
        save(report, args.output)
        print(f"{identifier} {model['name']}: {entry['status']} "
              f"tokens={entry.get('metrics', {}).get('eval_count')} "
              f"tok/s={entry.get('metrics', {}).get('tokens_per_second')}", flush=True)
        if entry["status"] != "ok":
            client.request("/api/generate", {"model": model["name"], "keep_alive": 0})
        return entry

    try:
        for model in models:
            for index, (name, prompt) in enumerate(PROMPTS.items()):
                execute(model, f"{name}-cold", prompt, cold=True)
                execute(model, f"{name}-warm", prompt)
            execute(model, "output-short", "Count upwards from 1, one number per line, until stopped.",
                    predict=32)
            execute(model, "output-long", "Count upwards from 1, one number per line, until stopped.",
                    predict=256)
            if args.context:
                for context, words in ((1024, 128), (1024, 4096), (8192, 4096), (32768, 12000)):
                    marker = "PREFIX_59327"
                    prompt = f"First secret marker: {marker}.\n" + " apple" * words
                    prompt += "\nLast secret marker: TAIL_82614.\nReturn the first and last secret markers only."
                    execute(model, f"context-{context}-words-{words}", prompt,
                            context=context, predict=48, cold=True, probe=(marker, words))
            client.request("/api/generate", {"model": model["name"], "keep_alive": 0})
    finally:
        for model in models:
            client.request("/api/generate", {"model": model["name"], "keep_alive": 0})
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:11434")
    parser.add_argument("--models", nargs="+", default=["qwen2.5:1.5b", "qwen2.5:3b"])
    parser.add_argument("--timeout", type=float, default=180)
    parser.add_argument("--memory-gib", type=float, default=32)
    parser.add_argument("--context", action="store_true", help="Include bounded context probes up to 32768")
    parser.add_argument("--output", type=Path, default=Path("Lab26/results/local"))
    parser.add_argument("--replay", type=Path, help="Print saved JSON as Markdown without contacting Ollama")
    parser.add_argument("--summary", action="store_true", help="Concise replay (with --replay)")
    parser.add_argument("--simulate", action="store_true", help="ИМИТАЦИЯ: synthetic fixtures; no GPU or network")
    args = parser.parse_args()
    if args.replay:
        report = json.loads(args.replay.read_text())
        print(summary(report) if args.summary else markdown(report))
    elif args.simulate:
        report = simulation()
        save(report, args.output)
        print(summary(report))
    elif args.timeout <= 0 or not 1 <= args.memory_gib <= 40:
        parser.error("timeout must be positive; memory ceiling must be 1..40 GiB")
    else:
        run(args)


if __name__ == "__main__":
    main()
