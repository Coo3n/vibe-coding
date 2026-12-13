"""Offline tests: python3 -m unittest discover -s Lab26 -v."""
import json
import threading
import tempfile
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

import benchmark as b


class MetricsTests(unittest.TestCase):
    def test_tokens_per_second_uses_generation_duration_not_total(self):
        self.assertEqual(b.metrics({"eval_count": 20, "eval_duration": 2_000_000_000,
                                    "total_duration": 10_000_000_000})["tokens_per_second"], 10)

    def test_missing_or_zero_duration_is_not_invented_speed(self):
        self.assertIsNone(b.metrics({})["tokens_per_second"])
        self.assertIsNone(b.metrics({"eval_count": 1, "eval_duration": 0})["tokens_per_second"])

    def test_context_probe_detects_discarded_prefix_without_claiming_oom(self):
        outcome = b.context_outcome("secret", "unknown", 101, 64)
        self.assertEqual(outcome, "input_truncation_or_retrieval_failure")
        self.assertEqual(b.context_outcome("secret", "secret", 20, 64), "marker_recalled")

    def test_safety_cutoff_is_separate_from_runtime_failure(self):
        self.assertEqual(b.guard(41 * 1024**3, 40 * 1024**3), "safety_cutoff")
        self.assertIsNone(b.guard(2, 3))

    def test_report_contains_real_count_and_no_speed_for_missing_data(self):
        text = b.markdown({"environment": {}, "models": [], "runs": [
            {"id": "test", "model": "q", "status": "ok", "wall_seconds": 1,
             "metrics": b.metrics({}), "response": "hello"}]})
        self.assertIn("test", text)
        self.assertIn("n/a", text)
        self.assertIn("not reached", text)

    def test_prompt_suite_has_three_distinct_tasks(self):
        self.assertEqual(len(b.PROMPTS), 3)
        self.assertEqual(len(set(b.PROMPTS.values())), 3)

    def test_summary_is_derived_from_saved_run_not_a_new_model_call(self):
        report = {"environment": {"hardware": "test"}, "models": [], "runs": [
            {"id": "explain-warm", "model": "q", "status": "ok",
             "wall_seconds": 2, "response": "actual response",
             "metrics": {"eval_count": 10, "tokens_per_second": 5}}]}
        text = b.summary(report)
        self.assertIn("5.00", text)
        self.assertIn("actual response", text)
        self.assertIn("REPLAY", text)

    def test_simulation_is_explicit_and_never_calls_ollama(self):
        with patch.object(b.Ollama, "request", side_effect=AssertionError("network forbidden")):
            report = b.simulation()
        self.assertTrue(report["simulated"])
        self.assertEqual(len(report["runs"]), 24)
        self.assertIn("ИМИТАЦИЯ", b.markdown(report))
        self.assertIn("ИМИТАЦИЯ", b.summary(report))
        self.assertNotIn("Actual saved measurements", b.markdown(report))


class HTTPTests(unittest.TestCase):
    def test_stream_accumulates_tokens_and_preserves_final_metrics(self):
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(200)
                self.end_headers()
                for item in ({"response": "Hello "}, {"response": "world"},
                             {"done": True, "eval_count": 2, "eval_duration": 1_000_000_000}):
                    self.wfile.write(json.dumps(item).encode() + b"\n")
            def log_message(self, *_):
                pass
        server = HTTPServer(("localhost", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            result = b.Ollama(f"http://localhost:{server.server_port}").generate({"prompt": "Hi"}, b.GIB)
            self.assertEqual(result["response"], "Hello world")
            self.assertEqual(result["metrics"]["tokens_per_second"], 2)
            self.assertEqual(result["raw_final"]["eval_count"], 2)
            self.assertGreaterEqual(result["wall_seconds"], result["first_token_seconds"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_run_preserves_memory_cutoff_and_unloads_model(self):
        # The HTTP integration above covers transport. Inject only the hardware failure.
        with tempfile.TemporaryDirectory() as directory:
            args = SimpleNamespace(url="http://localhost:11434", timeout=1,
                models=["q"], memory_gib=1, output=Path(directory), context=False)
            with patch.object(b.Ollama, "request") as request, \
                 patch.object(b.Ollama, "generate", side_effect=MemoryError("ceiling")) as generate:
                request.side_effect = lambda path, payload=None: {
                    "/api/tags": {"models": [{"name": "q", "size": 1}]},
                    "/api/show": {}, "/api/version": {"version": "test"},
                    "/api/generate": {}, "/api/ps": {"models": []}}[path]
                report = b.run(args)
                self.assertFalse(generate.call_args.args[0]["think"])
            self.assertEqual(len(report["runs"]), 8)
            self.assertTrue(all(r["status"] == "safety_cutoff" for r in report["runs"]))
            self.assertEqual(json.loads((Path(directory) / "report.json").read_text()), report)

    def test_real_local_http_roundtrip_and_error(self):
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"response": payload["prompt"]}).encode())

            def log_message(self, *_):
                pass

        server = HTTPServer(("localhost", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            client = b.Ollama(f"http://localhost:{server.server_port}", timeout=2)
            self.assertEqual(client.request("/api/generate", {"prompt": "hello"}),
                             {"response": "hello"})
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_remote_url_rejected_to_keep_measurements_local(self):
        with self.assertRaises(ValueError):
            b.Ollama("https://example.com")


if __name__ == "__main__":
    unittest.main()
