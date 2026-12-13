"""Sequential Ollama measurements and reports. No automatic model downloads."""
import datetime
import http.client
import ipaddress
import json
import platform
import statistics
import socket
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from Lab29.benchmark import QUESTIONS, TEMPLATES, VARIANTS, grade, make_prompt, validate_metadata


class Ollama:
    def __init__(self, base_url="http://localhost:11434", timeout=60):
        parsed = urlsplit(base_url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError("Ollama URL must use http or https")
        try:
            local = ipaddress.ip_address(parsed.hostname).is_loopback
        except ValueError:
            local = parsed.hostname.lower() == "localhost"
        if not local:
            raise ValueError("Measurements require a loopback Ollama endpoint; remote RSS is unavailable")
        if timeout <= 0:
            raise ValueError("Timeout must be positive")
        self.parsed = parsed
        self.timeout = timeout

    def _request(self, method, path, body=None, stream=False):
        start = time.monotonic()
        connection_type = (http.client.HTTPSConnection if self.parsed.scheme == "https"
                           else http.client.HTTPConnection)
        conn = connection_type(self.parsed.hostname, self.parsed.port, timeout=self.timeout)
        deadline_timer = None
        try:
            conn.connect()
            sock = conn.sock
            def expire():
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            deadline_timer = threading.Timer(
                max(.001, self.timeout - (time.monotonic() - start)), expire)
            deadline_timer.daemon = True
            deadline_timer.start()
            conn.request(method, self.parsed.path.rstrip("/") + path,
                         body=json.dumps(body) if body is not None else None,
                         headers={"Content-Type": "application/json"})
            sock.settimeout(max(.001, self.timeout - (time.monotonic() - start)))
            response = conn.getresponse()
            if response.status != 200:
                raise RuntimeError(f"Ollama HTTP {response.status}: {response.reason}")
            if not stream:
                chunks = list(self._chunks(response, sock, start))
                return json.loads(b"".join(chunks))
            text, first, final = [], None, None
            buffer = b""
            def lines():
                nonlocal buffer
                for chunk in self._chunks(response, sock, start):
                    buffer += chunk
                    while b"\n" in buffer:
                        line, buffer = buffer.split(b"\n", 1)
                        if line.strip():
                            yield line
                if buffer.strip():
                    yield buffer
            for line in lines():
                event = json.loads(line)
                if "error" in event:
                    raise RuntimeError(str(event["error"]))
                token = event.get("response", "")
                if token:
                    first = first if first is not None else time.monotonic() - start
                    text.append(token)
                if event.get("done"):
                    final = event
                    break
            if final is None:
                raise RuntimeError("Stream ended without done event")
            duration = final.get("eval_duration", 0)
            return {"response": "".join(text), "ttft_seconds": first,
                    "wall_seconds": time.monotonic() - start,
                    "tokens_per_second": (final.get("eval_count", 0) * 1e9 / duration
                                          if duration else None),
                    "server": final}
        finally:
            if deadline_timer is not None:
                deadline_timer.cancel()
            conn.close()

    def _chunks(self, response, sock, start):
        while True:
            remaining = self.timeout - (time.monotonic() - start)
            if remaining <= 0:
                raise TimeoutError("Ollama total request deadline exceeded")
            sock.settimeout(remaining)
            chunk = response.read1(65536)
            if time.monotonic() - start >= self.timeout:
                raise TimeoutError("Ollama total request deadline exceeded")
            if not chunk:
                return
            yield chunk

    def json(self, path, body=None):
        return self._request("GET" if body is None else "POST", path, body)

    def generate(self, payload):
        return self._request("POST", "/api/generate", dict(payload, stream=True), stream=True)


def ollama_rss():
    """Sum RSS of Ollama server/runner processes, not the Python client."""
    try:
        output = subprocess.run(["ps", "-axo", "rss=,comm="], capture_output=True,
                                text=True, timeout=2, check=True).stdout
        values = []
        for line in output.splitlines():
            fields = line.strip().split(None, 1)
            if len(fields) == 2 and "ollama" in Path(fields[1]).name.lower():
                values.append(int(fields[0]) * 1024)
        return sum(values) if values else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


class RSSSampler:
    def __enter__(self):
        self.values = []
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._sample, daemon=True)
        self.thread.start()
        return self

    def _sample(self):
        while not self.stop.is_set():
            value = ollama_rss()
            if value is not None:
                self.values.append(value)
            self.stop.wait(.1)

    def __exit__(self, *args):
        self.stop.set()
        self.thread.join(timeout=3)

    @property
    def peak(self):
        return max(self.values, default=None)


def _median(samples, key):
    values = [s[key] for s in samples if s.get(key) is not None]
    return statistics.median(values) if values else None


def summarize(variant):
    samples = variant["samples"]
    successful = [s for s in samples if "error" not in s]
    correct = sum(bool(s.get("correct")) for s in samples)
    memories = [s["ollama_rss_peak_bytes"] for s in samples
                if s.get("ollama_rss_peak_bytes") is not None]
    return {"correct": correct, "accuracy": correct / len(QUESTIONS),
            "successful": len(successful),
            "eligible": (variant["status"] == "complete"
                         and len(samples) == len(QUESTIONS)
                         and len(successful) == len(QUESTIONS)
                         and all(s.get("ttft_seconds") is not None for s in samples)),
            "ttft_median_seconds": _median(successful, "ttft_seconds"),
            "tps_median": _median(successful, "tokens_per_second"),
            "rss_peak_bytes": max(memories, default=None)}


def choose(variants):
    eligible = [v for v in variants if summarize(v)["eligible"]]
    def rank(v):
        s = summarize(v)
        return (-s["correct"], s["ttft_median_seconds"],
                s["rss_peak_bytes"] if s["rss_peak_bytes"] is not None else float("inf"),
                v["config"]["name"])
    return min(eligible, key=rank) if eligible else None


def markdown_report(doc):
    selected = choose(doc["variants"])
    lines = ["# Day29 — local model optimization", ""]
    if doc.get("simulation"):
        lines += ["**ИМИТАЦИЯ / SIMULATION: all timings, memory, disk sizes and metadata below "
                  "are synthetic fixtures, NOT hardware measurements. Selected config is a demo choice only.**", ""]
    lines += [
             "Selection rule (declared before run): highest correct/10 among complete, "
             "error-free variants, then lowest median warm TTFT, then lowest observed RSS.", "",
             "| Variant | Correct | TTFT median s | Decode tok/s | Peak RSS GiB | Disk GiB | Status |",
             "|---|---:|---:|---:|---:|---:|---|"]
    def fmt(value, scale=1):
        return "n/a" if value is None else f"{value / scale:.3f}"
    for v in doc["variants"]:
        s = summarize(v)
        disk = v.get("metadata", {}).get("disk_bytes")
        status = v["status"] + (": " + v["reason"] if v.get("reason") else "")
        lines.append(f"| {v['config']['name']} | {s['correct']}/10 | "
                     f"{fmt(s['ttft_median_seconds'])} | {fmt(s['tps_median'])} | "
                     f"{fmt(s['rss_peak_bytes'], 2**30)} | {fmt(disk, 2**30)} | {status} |")
    lines += ["", "## Chosen configuration", "",
              "```json", json.dumps(selected["config"] if selected else None, indent=2), "```", "",
              "## Per-question correctness", "",
              "| Question | " + " | ".join(v["config"]["name"] for v in doc["variants"]) + " |",
              "|---|" + "---|" * len(doc["variants"])]
    for question in QUESTIONS:
        values = []
        for v in doc["variants"]:
            sample = next((s for s in v["samples"] if s.get("question_id") == question["id"]), None)
            values.append("—" if sample is None else "ERROR" if "error" in sample
                          else "✓" if sample["correct"] else "✗")
        lines.append(f"| {question['id']} | " + " | ".join(values) + " |")
    if doc.get("simulation"):
        lines += ["", "## Simulation limitations", "",
                  "- ИМИТАЦИЯ: answers and TTFT/tps/RSS/disk values are synthetic fixtures.",
                  "- No Ollama request, model download, hardware timing, RAM sampling or quantization verification occurred.",
                  "- Correctness is evaluated by the real exact-JSON grader against fixed gold answers.",
                  "- prompt-fewshot is a demonstration choice from fixtures, not a measured model recommendation.",
                  "- Full real-run methodology is documented in Lab29/README.md; this report is not evidence of it.", ""]
        return "\n".join(lines)
    lines += ["", "## Interpretation and limitations", "",
              "- One pass of ten public, deterministic reasoning tasks, not a general intelligence or RAG benchmark.",
              "- TTFT is client wall time to first nonempty streamed response chunk, excluding the separate warmup.",
              "- Decode tok/s = Ollama eval_count / eval_duration; short JSON responses make this noisy.",
              "- RSS is sampled every 100 ms across Ollama processes (server + runner). It is not system RAM, "
              "not dedicated GPU VRAM, and on Apple unified memory must not be added to size_vram.",
              "- Model disk size, digest and declared quantization come from /api/tags and /api/show; "
              "/api/ps snapshots preserve allocated runtime memory/context.",
              "- Fixed order, temperature 0, seed 29, no repeated trials or confidence intervals. "
              "Context capacity is varied, not document length; a larger context cannot be assumed better.",
              "- Strict JSON exact-integer grading also measures output-format compliance. "
              "No winner is declared if all variants are incomplete.",
              "- Prompt comparisons are paired on the same questions; inspect raw responses for each disagreement.",
              ""]
    return "\n".join(lines)


def save(doc, output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    doc["chosen_config"] = (choose(doc["variants"]) or {}).get("config")
    temp = output / "results.json.tmp"
    temp.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
    temp.replace(output / "results.json")
    (output / "report.md").write_text(markdown_report(doc))


def run(output, base_url="http://localhost:11434", timeout=60, variants=None):
    client = Ollama(base_url, timeout)
    doc = {"schema_version": 1, "started_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
           "platform": platform.platform(), "machine": platform.machine(),
           "base_url": base_url, "timeout_seconds": timeout,
           "questions": QUESTIONS, "prompt_templates": TEMPLATES,
           "options": {"temperature": 0, "seed": 29, "num_predict": 96},
           "variants": []}
    tags = client.json("/api/tags")
    doc["ollama_version"] = client.json("/api/version")
    doc["installed_models"] = tags
    # Do not silently evict another task's loaded model.
    initial = client.json("/api/ps")
    doc["initial_loaded_models"] = initial
    if initial.get("models"):
        raise RuntimeError("Ollama has loaded models; ask the slot owner to unload them first")
    for config in variants if variants is not None else VARIANTS:
        entry = {"config": config, "status": "running", "samples": []}
        doc["variants"].append(entry)
        model = config["model"]
        loaded = False
        try:
            tag = next((m for m in tags.get("models", []) if m.get("name") == model), None)
            if tag is None:
                raise ValueError(f"Model {model} is not installed; no automatic download")
            show = client.json("/api/show", {"model": model})
            entry["metadata"] = {"disk_bytes": tag["size"], "digest": tag.get("digest"),
                                 "tag": tag, "show": show}
            mismatch = validate_metadata(config, show)
            if mismatch:
                raise ValueError("Metadata mismatch: " + mismatch)
            options = dict(doc["options"], num_ctx=config["context"])
            print(f"\n[{config['name']}] {model} ctx={config['context']} template={config['template']}", flush=True)
            loaded = True
            entry["warmup"] = client.generate({"model": model, "prompt": "Reply OK.",
                                                "options": dict(options, num_predict=8),
                                                "keep_alive": "5m"})
            entry["loaded_snapshot"] = client.json("/api/ps")
            for question in QUESTIONS:
                prompt = make_prompt(question["question"], config["template"])
                sample = {"question_id": question["id"], "prompt": prompt,
                          "expected": question["answer"], "correct": False}
                sampler = RSSSampler()
                try:
                    with sampler:
                        measured = client.generate({"model": model, "prompt": prompt,
                                                    "options": options, "keep_alive": "5m"})
                    sample.update(measured)
                    sample["correct"] = grade(measured["response"], question["answer"])
                except (OSError, RuntimeError, ValueError, http.client.HTTPException) as exc:
                    sample["error"] = f"{type(exc).__name__}: {exc}"
                sample["ollama_rss_peak_bytes"] = sampler.peak
                entry["samples"].append(sample)
                print(f"  {question['id']}: {'PASS' if sample['correct'] else 'FAIL'} "
                      f"answer={sample.get('response', sample.get('error'))!r} "
                      f"TTFT={sample.get('ttft_seconds')} tok/s={sample.get('tokens_per_second')}", flush=True)
                save(doc, output)
            entry["status"] = "complete"
            entry["final_loaded_snapshot"] = client.json("/api/ps")
        except ValueError as exc:
            entry["status"], entry["reason"] = "skipped", str(exc)
            print(f"SKIPPED {config['name']}: {exc}", flush=True)
        except (OSError, RuntimeError, http.client.HTTPException) as exc:
            entry["status"], entry["reason"] = "error", f"{type(exc).__name__}: {exc}"
            print(f"ERROR {config['name']}: {exc}", flush=True)
        finally:
            if loaded:
                try:
                    client.json("/api/generate", {"model": model, "keep_alive": 0})
                except Exception as exc:
                    entry["unload_error"] = str(exc)
                    save(doc, output)
                    raise RuntimeError("Could not unload model; stopping to avoid overlap") from exc
            save(doc, output)
    doc["finished_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    save(doc, output)
    print("\n" + markdown_report(doc), flush=True)
    return doc
