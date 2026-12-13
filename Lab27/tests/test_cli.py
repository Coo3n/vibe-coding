"""Loopback HTTP integration tests. No Ollama daemon or GPU is used."""
import asyncio
import contextlib
import json
import signal
import sys
import unittest

from Lab27 import ollama_cli as app


class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.handlers = []
        self.disconnected = asyncio.Event()
        self.request = None
        self.parts = [b'{"response":"Hello ","done":false}\n',
                      b'{"response":"world","done":false}\n',
                      b'{"done":true}\n']
        self.status = 200
        self.hold = False
        self.chunked = False
        self.server = await asyncio.start_server(self.handle, "localhost", 0, family=2)
        self.url = f"http://localhost:{self.server.sockets[0].getsockname()[1]}"

    async def asyncTearDown(self):
        self.server.close()
        await self.server.wait_closed()
        for task in self.handlers:
            task.cancel()
        await asyncio.gather(*self.handlers, return_exceptions=True)

    async def handle(self, reader, writer):
        self.handlers.append(asyncio.current_task())
        try:
            headers = await reader.readuntil(b"\r\n\r\n")
            length = int(next(line.split(b":", 1)[1] for line in
                              headers.split(b"\r\n") if line.lower().startswith(b"content-length:")))
            self.request = json.loads(await reader.readexactly(length))
            framing = b"Transfer-Encoding: chunked\r\n" if self.chunked else b""
            writer.write(f"HTTP/1.1 {self.status} Result\r\n".encode() + framing +
                         b"Content-Type: application/x-ndjson\r\nConnection: close\r\n\r\n")
            for part in self.parts:
                if self.chunked:
                    # Deliberately split every JSON record into tiny HTTP chunks.
                    for i in range(0, len(part), 3):
                        chunk = part[i:i + 3]
                        writer.write(f"{len(chunk):x}\r\n".encode() + chunk + b"\r\n")
                else:
                    writer.write(part)
                await writer.drain()
                await asyncio.sleep(.01)
            if self.hold:
                await reader.read()
                self.disconnected.set()
            elif self.chunked:
                writer.write(b"0\r\n\r\n")
                await writer.drain()
        except (ConnectionError, asyncio.IncompleteReadError):
            self.disconnected.set()
        finally:
            writer.close()
            with contextlib.suppress(ConnectionError):
                await writer.wait_closed()

    async def generate(self, emit=None, **kwargs):
        return await app.generate(self.url, "qwen2.5:1.5b", "Say hello",
                                  emit or (lambda text: None), **kwargs)

    async def test_incremental_output_before_completion(self):
        self.hold = True
        self.parts = self.parts[:1]
        seen = []
        first = asyncio.Event()
        task = asyncio.create_task(self.generate(lambda text: (seen.append(text), first.set())))
        await asyncio.wait_for(first.wait(), 1)
        self.assertEqual(seen, ["Hello "])
        self.assertFalse(task.done())
        self.assertEqual(self.request["prompt"], "Say hello")
        self.assertIs(self.request["stream"], True)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        await asyncio.wait_for(self.disconnected.wait(), 1)

    async def test_chunked_split_records(self):
        self.chunked = True
        seen = []
        await self.generate(seen.append)
        self.assertEqual("".join(seen), "Hello world")

    async def test_failure_after_partial_output(self):
        self.parts = [self.parts[0], b'{"error":"runner out of memory"}\n']
        seen = []
        with self.assertRaisesRegex(app.AppError, "memory"):
            await self.generate(seen.append)
        self.assertEqual(seen, ["Hello "])

    async def test_missing_model_http_error(self):
        self.status = 404
        self.parts = [b'{"error":"model not found"}\n']
        with self.assertRaisesRegex(app.AppError, "model.*not found"):
            await self.generate()

    async def test_truncated_and_invalid_streams(self):
        for payload in [b'{"response":"partial"}', b'not-json\n',
                        b'{"response":"partial"}\n', b'[]\n',
                        b'{"response":42,"done":false}\n']:
            with self.subTest(payload=payload):
                self.parts = [payload]
                with self.assertRaises(app.AppError):
                    await self.generate()

    async def test_idle_timeout_closes_connection(self):
        self.parts = []
        self.hold = True
        with self.assertRaisesRegex(app.AppError, "[Tt]imeout"):
            await self.generate(timeout=.05)
        await asyncio.wait_for(self.disconnected.wait(), 1)

    async def test_total_deadline_closes_connection(self):
        self.parts = [b'{"response":"a"}\n'] * 100
        with self.assertRaisesRegex(app.AppError, "[Tt]imeout"):
            await self.generate(timeout=1, total_timeout=.04)

    async def test_no_server(self):
        self.server.close()
        await self.server.wait_closed()
        with self.assertRaisesRegex(app.AppError, "[Cc]onnect|[Ss]erver"):
            await self.generate()

    async def test_invalid_url_rejected(self):
        with self.assertRaises(app.AppError):
            await app.generate("https://example.com", "model", "hi", print)

    async def launch(self, *args):
        return await asyncio.create_subprocess_exec(
            sys.executable, "-m", "Lab27.ollama_cli", "--url", self.url,
            "--prompt", "Say hello", *args,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)

    async def test_cli_success_lifecycle(self):
        process = await self.launch()
        out, err = await asyncio.wait_for(process.communicate(), 3)
        self.assertEqual(process.returncode, 0)
        self.assertEqual(out.decode().strip(), "Hello world")
        for state in ("loading", "streaming", "done"):
            self.assertIn(state, err.decode())

    async def test_cli_error_nonzero(self):
        self.parts = [b'{"error":"out of memory"}\n']
        process = await self.launch()
        out, err = await asyncio.wait_for(process.communicate(), 3)
        self.assertEqual(process.returncode, 1)
        self.assertIn(b"memory", err)
        self.assertNotIn(b"[done]", err)

    async def test_cli_busy_sigint_and_recovery(self):
        self.parts = self.parts[:1]
        self.hold = True
        first = await self.launch()
        try:
            await asyncio.wait_for(first.stdout.readexactly(6), 3)
            second = await self.launch()
            _, err = await asyncio.wait_for(second.communicate(), 3)
            self.assertEqual(second.returncode, 2)
            self.assertIn(b"busy", err)
            first.send_signal(signal.SIGINT)
            _, err = await asyncio.wait_for(first.communicate(), 3)
            self.assertEqual(first.returncode, 130)
            self.assertIn(b"cancelled", err)
            await asyncio.wait_for(self.disconnected.wait(), 1)
            self.hold = False
            self.parts = [b'{"response":"recovered","done":true}\n']
            third = await self.launch()
            out, _ = await asyncio.wait_for(third.communicate(), 3)
            self.assertEqual(third.returncode, 0)
            self.assertIn(b"recovered", out)
        finally:
            if first.returncode is None:
                first.kill()
                await first.wait()

    async def test_cli_broken_pipe_closes_upstream(self):
        self.parts = [b'{"response":"hello"}\n'] * 80
        self.hold = True
        process = await self.launch()
        try:
            await asyncio.wait_for(process.stdout.readexactly(5), 3)
            process.stdout._transport.close()  # Simulate the shell's downstream pipe closing.
            await asyncio.wait_for(process.wait(), 3)
            self.assertEqual(process.returncode, 1)
            await asyncio.wait_for(self.disconnected.wait(), 2)
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()

    async def test_cli_loading_progress_and_cancel(self):
        self.parts = []
        self.hold = True
        process = await self.launch()
        try:
            err = await asyncio.wait_for(process.stderr.readuntil(b"[loading 0.5s]"), 3)
            self.assertIn(b"Ctrl-C", err)
            process.send_signal(signal.SIGINT)
            _, tail = await asyncio.wait_for(process.communicate(), 3)
            self.assertEqual(process.returncode, 130)
            self.assertIn(b"cancelled", tail)
            await asyncio.wait_for(self.disconnected.wait(), 1)
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()

    async def test_cli_rejects_invalid_timeouts_and_empty_prompt(self):
        for args in [("--timeout", "nan"), ("--total-timeout", "0"),
                     ("--timeout", "-1"), ("--prompt", " ")]:
            with self.subTest(args=args):
                process = await self.launch(*args)
                _, err = await asyncio.wait_for(process.communicate(), 3)
                self.assertEqual(process.returncode, 2)
                self.assertIn(b"error:", err)


if __name__ == "__main__":
    unittest.main()
