import json
import unittest
from unittest.mock import patch
import threading
import urllib.request
import urllib.error
from http.server import ThreadingHTTPServer

from Lab30.hybrid import Hybrid, ModelError, validate, cost, ProxyHandler, cloud_call, post, CloudBackend


class RoutingTests(unittest.TestCase):
    def run_case(self, private=False, offline=False, complex=False, bad=False):
        calls = []
        def local(prompt):
            return ('bad' if bad else '{"answer":"A sufficiently useful answer."}'), {"input": 10, "output": 8}
        def cloud(prompt):
            calls.append(prompt)
            return '{"answer":"A valid cloud answer."}', {"input": 12, "output": 9}
        result = Hybrid(local, cloud).run("synthetic request", private=private,
                                          offline=offline, complex=complex)
        return result, calls

    def test_simple_local(self):
        result, calls = self.run_case()
        self.assertEqual(result["route"], "local")
        self.assertEqual(calls, [])

    def test_complex_falls_back_after_local(self):
        result, calls = self.run_case(complex=True)
        self.assertEqual(result["route"], "cloud")
        self.assertEqual(len(calls), 1)
        self.assertEqual(result["local_usage"]["input"], 10)

    def test_private_never_cloud_even_bad_complex(self):
        result, calls = self.run_case(private=True, complex=True, bad=True)
        self.assertEqual(calls, [])
        self.assertEqual(result["route"], "error")

    def test_offline_never_cloud(self):
        result, calls = self.run_case(offline=True, complex=True)
        self.assertEqual(calls, [])
        self.assertEqual(result["route"], "local")

    def test_local_failure_private(self):
        def fail(prompt):
            raise ModelError("local timeout")
        result = Hybrid(fail, lambda p: self.fail("privacy leak")).run("private", private=True)
        self.assertEqual(result["route"], "error")
        self.assertIn("local timeout", result["error"])

    def test_invalid_cloud_is_error(self):
        result = Hybrid(lambda p: ("bad", {}), lambda p: ("bad", {})).run("hello")
        self.assertEqual(result["route"], "error")

    def test_schema_quality(self):
        for value in ('{}', '{"answer":3}', '{"answer":"I do not know"}', '{"answer":"x"}'):
            with self.assertRaises(ModelError):
                validate(value)
        self.assertEqual(validate('{"answer":"The result is forty two."}'), "The result is forty two.")

    def test_tariffs(self):
        self.assertEqual(cost({"input": 1000000, "output": 1000000}, 2, 8), 10)

    def test_deny_cloud_before_io(self):
        with patch("urllib.request.urlopen", side_effect=AssertionError("network")):
            with self.assertRaisesRegex(ModelError, "denied"):
                cloud_call("hello", "http://localhost:8030", "token", deny=True)

    def test_proxy_auth_origin_and_body_policy(self):
        self.assertFalse(ProxyHandler.authorized({"Authorization": "Bearer x"}, "y"))
        self.assertFalse(ProxyHandler.authorized({"Authorization": "Bearer x", "Origin": "https://evil"}, "x"))
        self.assertTrue(ProxyHandler.authorized({"Authorization": "Bearer x"}, "x"))

    def test_quality_fallback_preserves_local_usage(self):
        result, calls = self.run_case(bad=True)
        self.assertEqual(result["route"], "cloud")
        self.assertEqual(result["local_usage"]["input"], 10)

    def test_private_long_prompt_stays_local(self):
        result = Hybrid(lambda p: ('{"answer":"Valid local response."}', {}),
                        lambda p: self.fail("leak")).run("s" * 1000, private=True)
        self.assertEqual(result["route"], "local")

    def test_transport_timeout_is_clear_error(self):
        with patch("urllib.request.urlopen", side_effect=TimeoutError):
            with self.assertRaisesRegex(ModelError, "timeout budget 0.1s"):
                post("http://localhost", {}, timeout=.1)

    def test_http_error_response_is_closed(self):
        error = urllib.error.HTTPError("http://localhost", 403, "Forbidden", {}, None)
        with patch.object(error, "close") as close:
            with patch("urllib.request.urlopen", side_effect=error):
                with self.assertRaises(ModelError):
                    post("http://localhost", {})
            close.assert_called_once()

    def test_loopback_ignores_adversarial_proxy_environment(self):
        import os
        with patch.dict(os.environ, {"http_proxy": "http://remote.invalid:8888",
                                    "HTTP_PROXY": "http://remote.invalid:8888",
                                    "no_proxy": "", "NO_PROXY": ""}):
            with patch("urllib.request.getproxies", side_effect=AssertionError("system proxy consulted")):
                # Fails at loopback connection, never consulting a proxy.
                with self.assertRaises(ModelError):
                    post("http://localhost:1", {}, timeout=.1, loopback=True)

    def test_truncated_cloud_keeps_billed_usage(self):
        backend = CloudBackend()
        backend.key, backend.model, backend.url = "secret", "model", "https://example.invalid"
        data = {"choices": [{"finish_reason": "length", "message": {"content": "partial"}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 8}}
        with patch("Lab30.hybrid.post", return_value=data):
            with self.assertRaises(ModelError) as caught:
                backend.complete("public")
        self.assertEqual(caught.exception.usage, {"input": 12, "output": 8})
        self.assertEqual(caught.exception.exposure, "confirmed")

    def test_failed_attempt_does_not_claim_confirmed_exposure(self):
        def fail(prompt):
            raise ModelError("connection failed")
        result = Hybrid(lambda p: ("bad", {}), fail).run("public")
        self.assertTrue(result["cloud_attempted"])
        self.assertEqual(result["cloud_exposure"], "unknown")
        self.assertEqual(result["cloud_attempted_prompt_bytes"], 6)


class ProxyIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("localhost", 0), ProxyHandler)
        self.server.token = "integration-token-long-enough"
        self.calls = []
        test = self
        class Backend:
            def complete(self, prompt):
                test.calls.append(prompt)
                return '{"answer":"Real HTTP fake model response."}', {"input": 3, "output": 4}
        self.server.backend = Backend()
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://localhost:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def test_authenticated_loopback_roundtrip(self):
        text, usage = cloud_call("public", self.url, self.server.token)
        self.assertEqual(usage["input"], 3)
        self.assertEqual(self.calls, ["public"])

    def test_http_private_and_origin_rejected_without_backend(self):
        for payload, origin in (({"prompt": "secret", "private": True}, None),
                                ({"prompt": "public", "private": False}, "https://evil")):
            headers = {"Authorization": "Bearer " + self.server.token}
            if origin:
                headers["Origin"] = origin
            with self.assertRaises(ModelError):
                post(self.url + "/complete", payload, headers)
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
