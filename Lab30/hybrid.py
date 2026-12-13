"""Local-first hybrid routing. No credentials in the client."""
import argparse
import hmac
import json
import os
from pathlib import Path
import time
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class ModelError(RuntimeError):
    def __init__(self, message, usage=None, exposure="unknown"):
        super().__init__(message)
        self.usage = usage or {}
        self.exposure = exposure


SYSTEM = 'Return ONLY a JSON object {"answer":"..."}. Answer the request accurately and concisely in 1-3 sentences.'


def post(url, payload, headers=None, timeout=60, loopback=False):
    raw = json.dumps(payload, ensure_ascii=False).encode()
    request = urllib.request.Request(url, raw, {"Content-Type": "application/json", **(headers or {})})
    try:
        # Explicit empty proxy map prevents environment/macOS proxy leakage.
        open_url = (urllib.request.build_opener(urllib.request.ProxyHandler({})).open
                    if loopback else urllib.request.urlopen)
        with open_url(request, timeout=timeout) as response:
            return json.loads(response.read(2_000_000))
    except urllib.error.HTTPError as error:
        status = error.code
        error.close()
        raise ModelError(f"HTTP {status}; cloud/local service rejected request") from None
    except (OSError, ValueError, urllib.error.URLError):
        raise ModelError(f"HTTP transport/JSON failure (timeout budget {timeout}s)") from None


def validate(raw):
    try:
        data = json.loads(raw)
        answer = data["answer"]
    except (ValueError, KeyError, TypeError):
        raise ModelError("invalid answer JSON schema") from None
    if not isinstance(answer, str) or len(answer.strip()) < 8:
        raise ModelError("answer too short")
    if any(term in answer.lower() for term in ("i do not know", "cannot answer", "as an ai")):
        raise ModelError("answer failed basic quality gate")
    return answer.strip()


def usage_pair(incoming, outgoing):
    if any(type(n) is not int or n < 0 for n in (incoming, outgoing)):
        raise ModelError("missing real token usage")
    return {"input": incoming, "output": outgoing}


def ollama_call(prompt, model="qwen2.5:3b", timeout=60):
    data = post("http://localhost:11434/api/chat", {
        "model": model, "messages": [{"role": "system", "content": SYSTEM},
                                    {"role": "user", "content": prompt}],
        "stream": False, "format": "json", "keep_alive": "5m",
        "options": {"temperature": 0, "num_predict": 180, "num_ctx": 2048}},
        timeout=timeout, loopback=True)
    try:
        return data["message"]["content"], usage_pair(data.get("prompt_eval_count"), data.get("eval_count"))
    except (KeyError, TypeError):
        raise ModelError("invalid Ollama response") from None


def cloud_call(prompt, url, token, deny=False, timeout=65):
    if deny:
        raise ModelError("cloud transport denied by offline policy")
    data = post(url.rstrip("/") + "/complete", {"prompt": prompt, "private": False},
                {"Authorization": "Bearer " + token}, timeout, loopback=True)
    if "error" in data:
        raise ModelError(data["error"], data.get("usage"), data.get("exposure", "unknown"))
    try:
        return data["text"], usage_pair(data["usage"]["input"], data["usage"]["output"])
    except (KeyError, TypeError):
        raise ModelError("invalid proxy response") from None


def cost(usage, input_rate, output_rate):
    return (usage.get("input", 0) * input_rate + usage.get("output", 0) * output_rate) / 1_000_000


class Hybrid:
    def __init__(self, local, cloud):
        self.local, self.cloud = local, cloud

    def run(self, prompt, private=False, offline=False, complex=False):
        started = time.monotonic()
        result = {"route": "error", "private": private, "offline": offline,
                  "prompt_bytes": len(prompt.encode()), "cloud_attempted_prompt_bytes": 0,
                  "cloud_attempted": False, "cloud_exposure": "not_attempted",
                  "local_usage": {}, "cloud_usage": {}, "reason": "local-first"}
        try:
            text, result["local_usage"] = self.local(prompt)
            answer = validate(text)
            if not (complex or len(prompt) > 400) or private or offline:
                result.update(route="local", answer=answer)
            else:
                result["reason"] = "deterministic complexity gate"
        except ModelError as error:
            result["reason"] = str(error)
        if result["route"] == "error" and not private and not offline:
            result["cloud_attempted"] = True
            result["cloud_attempted_prompt_bytes"] = len(prompt.encode())
            result["cloud_exposure"] = "unknown"
            try:
                text, result["cloud_usage"] = self.cloud(prompt)
                result["cloud_exposure"] = "confirmed"
                result.update(route="cloud", answer=validate(text))
            except ModelError as error:
                result["error"] = str(error)
                if error.usage:
                    result["cloud_usage"] = error.usage
                if result["cloud_exposure"] != "confirmed":
                    result["cloud_exposure"] = error.exposure
        elif result["route"] == "error":
            result["error"] = result["reason"] + "; cloud forbidden by privacy/offline policy"
        result["elapsed_s"] = round(time.monotonic() - started, 3)
        return result


class CloudBackend:
    """Constructed only inside proxy process; never serializes credentials."""
    def __init__(self, env_file=None, timeout=60):
        values = {}
        if env_file:
            for line in Path(env_file).read_text().splitlines():
                if "=" in line and not line.lstrip().startswith("#"):
                    key, value = line.split("=", 1)
                    values[key.strip()] = value.strip().strip("\"'")
        values.update(os.environ)
        self.key = values.get("LLM_API_KEY") or values.get("API_TOKEN")
        self.url = values.get("LLM_API_URL") or values.get("API_URL") or ""
        self.model = values.get("LLM_MODEL") or values.get("MODEL")
        self.timeout = timeout

    def complete(self, prompt):
        if not self.key or not self.model or not self.url.startswith("https://"):
            raise ModelError("server requires cloud HTTPS URL, key and model")
        url = self.url.rstrip("/")
        if not url.endswith("/chat/completions"):
            url += "/chat/completions" if url.endswith("/v1") else "/v1/chat/completions"
        data = post(url, {"model": self.model, "messages": [
            {"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
            "temperature": 0, "max_tokens": 220},
            {"Authorization": "Bearer " + self.key}, self.timeout)
        try:
            usage = usage_pair(data["usage"]["prompt_tokens"], data["usage"]["completion_tokens"])
            if data["choices"][0].get("finish_reason") in ("length", "content_filter"):
                raise ModelError("cloud response truncated or filtered", usage, "confirmed")
            return data["choices"][0]["message"]["content"], usage
        except (KeyError, IndexError, TypeError):
            raise ModelError("invalid cloud response/usage") from None


class ProxyHandler(BaseHTTPRequestHandler):
    @staticmethod
    def authorized(headers, token):
        return not headers.get("Origin") and hmac.compare_digest(
            headers.get("Authorization", ""), "Bearer " + token)

    def log_message(self, *args):
        pass  # Never persist prompts, keys, or HTTP headers.

    def do_POST(self):
        self.connection.settimeout(5)
        if not self.authorized(self.headers, self.server.token):
            self.reply(403, {"error": "authorization/origin rejected"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if self.path != "/complete" or not 0 < length <= 32_000:
                raise ValueError("invalid path/body size")
            data = json.loads(self.rfile.read(length))
            if data.get("private") is not False or not isinstance(data.get("prompt"), str):
                raise ValueError("only explicitly nonprivate text accepted")
            text, usage = self.server.backend.complete(data["prompt"])
            self.reply(200, {"text": text, "usage": usage})
        except ModelError as error:
            self.reply(200, {"error": str(error), "usage": error.usage, "exposure": error.exposure})
        except (ValueError, OSError, AttributeError):
            self.reply(502, {"error": "cloud request failed; check server configuration/network"})

    def reply(self, status, data):
        payload = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    server = sub.add_parser("serve")
    server.add_argument("--env-file")
    server.add_argument("--port", type=int, default=8030)
    ask = sub.add_parser("ask")
    ask.add_argument("prompt")
    ask.add_argument("--private", action="store_true")
    ask.add_argument("--offline", action="store_true")
    ask.add_argument("--complex", action="store_true")
    ask.add_argument("--model", default="qwen2.5:3b")
    args = parser.parse_args()
    token = os.environ.get("LAB30_PROXY_TOKEN", "")
    if args.command == "serve":
        if len(token) < 24:
            parser.error("LAB30_PROXY_TOKEN must contain at least 24 characters")
        httpd = ThreadingHTTPServer(("localhost", args.port), ProxyHandler)
        httpd.token, httpd.backend = token, CloudBackend(args.env_file)
        print(f"Authenticated proxy on localhost:{args.port}", flush=True)
        httpd.serve_forever()
    else:
        app = Hybrid(lambda p: ollama_call(p, args.model),
                     lambda p: cloud_call(p, "http://localhost:8030", token, deny=args.offline))
        print(json.dumps(app.run(args.prompt, args.private, args.offline, args.complex),
                         ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
