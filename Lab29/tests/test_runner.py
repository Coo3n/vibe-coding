import json
import ipaddress
import threading
import time
import tempfile
import unittest
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from Lab29 import runner as r
from Lab29.benchmark import VARIANTS


class APIHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if body.get("model") == "missing":
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        if body.get("model") == "trickle":
            try:
                for byte in b'{"response":"unfinished':
                    self.wfile.write(bytes([byte]))
                    self.wfile.flush()
                    time.sleep(.015)
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        if body.get("model") == "slow":
            time.sleep(.2)
            return
        events = [{"response": "", "done": False},
                  {"response": '{"answer":', "done": False},
                  {"response": "42}", "done": False}]
        if body.get("model") != "truncated":
            events.append({"response": "", "done": True, "eval_count": 4,
                           "eval_duration": 200000000, "prompt_eval_count": 12,
                           "prompt_eval_duration": 100000000,
                           "load_duration": 50000000})
        try:
            for event in events:
                self.wfile.write((json.dumps(event) + "\n").encode())
                self.wfile.flush()
                time.sleep(.01)
        except (BrokenPipeError, ConnectionResetError):
            pass


class StreamingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("localhost", 0), APIHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f"http://localhost:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def test_stream_measures_first_nonempty_token_and_server_throughput(self):
        output = r.Ollama(self.url, timeout=1).generate({"model": "good"})
        self.assertEqual(output["response"], '{"answer":42}')
        self.assertEqual(output["tokens_per_second"], 20)
        self.assertGreater(output["ttft_seconds"], 0)
        self.assertGreater(output["wall_seconds"], output["ttft_seconds"])
        self.assertEqual(output["server"]["prompt_eval_count"], 12)

    def test_truncated_stream_cannot_be_a_success(self):
        with self.assertRaisesRegex(RuntimeError, "done"):
            r.Ollama(self.url, timeout=1).generate({"model": "truncated"})

    def test_http_error_is_bounded_and_visible(self):
        with self.assertRaisesRegex(RuntimeError, "404"):
            r.Ollama(self.url, timeout=1).generate({"model": "missing"})

    def test_total_deadline(self):
        start = time.monotonic()
        with self.assertRaises((TimeoutError, OSError)):
            r.Ollama(self.url, timeout=.05).generate({"model": "slow"})
        self.assertLess(time.monotonic() - start, .18)

    def test_trickled_unfinished_ndjson_obeys_total_deadline(self):
        start = time.monotonic()
        with self.assertRaises((TimeoutError, OSError)):
            r.Ollama(self.url, timeout=.06).generate({"model": "trickle"})
        self.assertLess(time.monotonic() - start, .18)

    def test_remote_endpoint_rejected_before_local_ram_sampling(self):
        with patch.object(r, "RSSSampler") as sampler:
            with tempfile.TemporaryDirectory() as output:
                with self.assertRaisesRegex(ValueError, "loopback"):
                    r.run(output, "http://example.com:11434")
            sampler.assert_not_called()

    def test_loopback_ip_literals_are_allowed(self):
        for url in (f"http://{ipaddress.IPv4Address(2130706433)}:11434",
                    f"http://[{ipaddress.IPv6Address(1)}]:11434"):
            self.assertIsInstance(r.Ollama(url), r.Ollama)


def sample(correct=True, ttft=1, tps=20, ram=100):
    return {"correct": correct, "ttft_seconds": ttft,
            "tokens_per_second": tps, "ollama_rss_peak_bytes": ram}


def variant(name, samples, status="complete"):
    return {"config": {"name": name, "model": name, "context": 512,
                       "template": "concise"},
            "status": status, "samples": samples,
            "metadata": {"disk_bytes": 1000}}


class SummaryTests(unittest.TestCase):
    def test_simulation_labels_synthetic_data_and_never_uses_ollama(self):
        from Lab29 import simulation
        with patch.object(r, "Ollama", side_effect=AssertionError("No API in simulation")):
            with tempfile.TemporaryDirectory() as output:
                doc = simulation.run_simulation(output)
                self.assertTrue(doc["simulation"])
                self.assertEqual(sum(len(v["samples"]) for v in doc["variants"]), 70)
                self.assertIn("ИМИТАЦИЯ", r.markdown_report(doc))
                self.assertIn("NOT hardware measurements", r.markdown_report(doc))

    def test_failed_questions_remain_in_accuracy_denominator(self):
        summary = r.summarize(variant("v", [sample()] * 9 + [{"error": "timeout"}]))
        self.assertEqual(summary["correct"], 9)
        self.assertEqual(summary["accuracy"], .9)
        self.assertEqual(summary["successful"], 9)
        self.assertFalse(summary["eligible"])

    def test_selects_accuracy_first_then_ttft_then_memory(self):
        slow = variant("slow-accurate", [sample(ttft=2)] * 10)
        fast = variant("fast-wrong", [sample(False, ttft=.1)] * 10)
        best = variant("fast-accurate", [sample(ttft=.4)] * 10)
        self.assertEqual(r.choose([slow, fast, best])["config"]["name"], "fast-accurate")
        self.assertIsNone(r.choose([variant("skipped", [], "skipped")]))

    def test_partial_run_does_not_win_with_easy_question(self):
        incomplete = variant("partial", [sample(ttft=.01)])
        self.assertFalse(r.summarize(incomplete)["eligible"])
        self.assertIsNone(r.choose([incomplete]))

    def test_unknown_ram_stays_unknown(self):
        self.assertIsNone(r.summarize(variant("v", [sample(ram=None)] * 10))["rss_peak_bytes"])

    def test_report_contains_skip_reason_and_actual_selection(self):
        doc = {"variants": [variant("valid", [sample()] * 10),
                            dict(variant("absent", [], "skipped"), reason="not installed")]}
        text = r.markdown_report(doc)
        self.assertIn("valid", text)
        self.assertIn("not installed", text)
        self.assertIn("10/10", text)


class FixtureAPI(APIHandler):
    requests = []

    def reply(self, body):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def do_GET(self):
        if self.path == "/api/tags":
            self.reply({"models": [{"name": "qwen2.5:3b", "size": 1900000000,
                                    "digest": "fixture"}]})
        elif self.path == "/api/version":
            self.reply({"version": "fixture"})
        else:
            self.reply({"models": []})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.requests.append((self.path, body))
        if self.path == "/api/show":
            self.reply({"details": {"family": "qwen2", "parameter_size": "3.1B",
                                    "quantization_level": "Q4_K_M"}})
        elif body.get("keep_alive") == 0:
            self.reply({"done": True})
        else:
            self.send_response(200)
            self.end_headers()
            self.wfile.write((json.dumps({"response": '{"answer":42}', "done": False}) + "\n").encode())
            self.wfile.write((json.dumps({"response": "", "done": True, "eval_count": 5,
                                         "eval_duration": 100000000}) + "\n").encode())


class RunIntegrationTests(unittest.TestCase):
    def test_run_saves_real_grading_skips_missing_and_unloads_after_serial_calls(self):
        FixtureAPI.requests = []
        server = ThreadingHTTPServer(("localhost", 0), FixtureAPI)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with tempfile.TemporaryDirectory() as directory:
                result = r.run(directory, f"http://localhost:{server.server_port}", 1,
                               [VARIANTS[1], VARIANTS[0]])
                saved = json.loads((Path(directory) / "results.json").read_text())
                self.assertEqual(saved, result)
                self.assertEqual(result["variants"][0]["status"], "skipped")
                samples = result["variants"][1]["samples"]
                self.assertEqual(len(samples), 10)
                self.assertEqual(sum(s["correct"] for s in samples), 1)
                self.assertEqual(samples[1]["expected"], 17)
                self.assertIn("baseline-q4", (Path(directory) / "report.md").read_text())
            calls = FixtureAPI.requests
            generates = [body for path, body in calls if path == "/api/generate"]
            self.assertEqual(len(generates), 12)  # warmup, ten questions, unload
            self.assertTrue(all(b["model"] == "qwen2.5:3b" for b in generates))
            self.assertEqual(generates[-1]["keep_alive"], 0)
            self.assertEqual(generates[1]["options"]["num_ctx"], 2048)
            self.assertEqual(generates[1]["options"]["temperature"], 0)
        finally:
            server.shutdown()
            server.server_close()
            worker.join()


if __name__ == "__main__":
    unittest.main()
