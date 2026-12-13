"""Small POSIX Ollama streaming CLI. Python 3.11+, no third-party packages."""
import asyncio
import argparse
import contextlib
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import time
from urllib.parse import urlsplit


class AppError(Exception):
    """A user-actionable transport or generation failure."""


MAX_RECORD = 1024 * 1024


async def generate(base_url, model, prompt, emit, timeout=30, total_timeout=300):
    """Emit each response fragment; only a final done:true counts as success."""
    url = urlsplit(base_url)
    if (url.scheme != "http" or not url.hostname or url.username or
            url.password or url.path not in ("", "/") or url.query or url.fragment):
        raise AppError("Use an http://host:port Ollama root URL (no credentials/path).")
    writer = None
    try:
        async with asyncio.timeout(total_timeout):
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(url.hostname, url.port or 80,
                                        limit=MAX_RECORD + 1), timeout)

            async def read(method, *args):
                return await asyncio.wait_for(method(*args), timeout)

            body = json.dumps({"model": model, "prompt": prompt, "stream": True}).encode()
            host = url.netloc
            writer.write(
                f"POST /api/generate HTTP/1.1\r\nHost: {host}\r\n"
                f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n"
                "Connection: close\r\n\r\n".encode() + body)
            await asyncio.wait_for(writer.drain(), timeout)
            headers = await read(reader.readuntil, b"\r\n\r\n")
            lines = headers.decode("iso-8859-1").split("\r\n")
            status = int(lines[0].split()[1])
            fields = dict(line.lower().split(":", 1) for line in lines[1:] if ":" in line)
            chunked = fields.get("transfer-encoding", "").strip() == "chunked"
            remaining = int(fields["content-length"]) if "content-length" in fields else None
            buffer = b""

            async def chunks():
                nonlocal remaining
                while True:
                    if chunked:
                        size = int((await read(reader.readline)).split(b";", 1)[0].strip(), 16)
                        if size == 0:
                            return
                        # Bound reads even if upstream uses a huge HTTP chunk.
                        while size:
                            data = await read(reader.readexactly, min(size, 65536))
                            size -= len(data)
                            yield data
                        if await read(reader.readexactly, 2) != b"\r\n":
                            raise AppError("Invalid HTTP chunk delimiter.")
                    else:
                        if remaining == 0:
                            return
                        data = await read(reader.read, min(65536, remaining) if remaining is not None else 65536)
                        if not data:
                            return
                        if remaining is not None:
                            remaining -= len(data)
                        yield data

            async for data in chunks():
                buffer += data
                if len(buffer) > MAX_RECORD:
                    raise AppError("Stream record exceeds 1 MiB.")
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    if not line.strip():
                        continue
                    record = json.loads(line)
                    if not isinstance(record, dict):
                        raise AppError("Invalid NDJSON record: expected object.")
                    if "error" in record:
                        raise AppError(f"Ollama: {record['error']}")
                    if status != 200:
                        raise AppError(f"Ollama HTTP {status}: {record}")
                    text = record.get("response", "")
                    if not isinstance(text, str):
                        raise AppError("Invalid NDJSON response: expected text.")
                    if text:
                        emit(text)
                    if record.get("done") is True:
                        return
            if status != 200:
                # Ollama errors need not end with a newline.
                detail = buffer.decode("utf-8", errors="replace")[:2000]
                raise AppError(f"Ollama HTTP {status}: {detail}")
            raise AppError("Truncated stream: missing final done:true (partial output is incomplete).")
    except TimeoutError as exc:
        raise AppError("Timeout waiting for Ollama; partial output is incomplete.") from exc
    except (OSError, asyncio.IncompleteReadError) as exc:
        raise AppError(f"Connection to Ollama failed or disconnected: {exc}") from exc
    except (ValueError, IndexError, asyncio.LimitOverrunError) as exc:
        raise AppError(f"Invalid HTTP/NDJSON stream: {exc}") from exc
    finally:
        if writer is not None:
            writer.close()
            # close() immediately tears down the transport, including on cancellation.
            try:
                await asyncio.wait_for(writer.wait_closed(), 1)
            except (OSError, TimeoutError):
                pass


class BusyError(AppError):
    pass


class DownstreamClosed(AppError):
    pass


@contextlib.contextmanager
def admission(base_url):
    """Cross-process, crash-safe rejection; never unlink a live lock inode."""
    url = urlsplit(base_url)
    identity = f"{url.hostname}:{url.port or 80}"
    directory = Path(tempfile.gettempdir()) / f"lab27-{os.getuid()}"
    directory.mkdir(mode=0o700, exist_ok=True)
    info = directory.lstat()
    if not directory.is_dir() or directory.is_symlink() or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise AppError("Unsafe lock directory; expected a private user-owned directory.")
    path = directory / (hashlib.sha256(identity.encode()).hexdigest() + ".lock")
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise BusyError("busy: another Lab27 request owns this endpoint; retry after it finishes.") from exc
        yield
    finally:
        os.close(fd)


async def run(args):
    started = time.monotonic()
    streaming = False

    def emit(text):
        nonlocal streaming
        if not streaming:
            print("[streaming]", file=sys.stderr, flush=True)
            streaming = True
        try:
            print(text, end="", flush=True)
        except BrokenPipeError as exc:
            raise DownstreamClosed("downstream disconnected; upstream closed.") from exc

    async def progress():
        while True:
            await asyncio.sleep(.5)
            state = "streaming" if streaming else "loading"
            print(f"[{state} {time.monotonic() - started:.1f}s]", file=sys.stderr, flush=True)

    print(f"[loading] model={args.model}; Ctrl-C cancels", file=sys.stderr, flush=True)
    pulse = asyncio.create_task(progress())
    try:
        await generate(args.url, args.model, args.prompt, emit,
                       timeout=args.timeout, total_timeout=args.total_timeout)
        try:
            print(flush=True)
        except BrokenPipeError as exc:
            raise DownstreamClosed("downstream disconnected.") from exc
        print(f"[done] {time.monotonic() - started:.2f}s", file=sys.stderr, flush=True)
    finally:
        pulse.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await pulse


def positive_seconds(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("must be finite and greater than zero")
    return number


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:11434")
    parser.add_argument("--model", default="qwen2.5:1.5b")
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--timeout", type=positive_seconds, default=30,
                        help="Idle/connect timeout in seconds (default: 30)")
    parser.add_argument("--total-timeout", type=positive_seconds, default=300,
                        help="Whole-request deadline in seconds (default: 300)")
    args = parser.parse_args(argv)
    if not args.prompt.strip() or not args.model.strip():
        parser.error("prompt and model must not be empty")
    try:
        with admission(args.url):
            asyncio.run(run(args))
        return 0
    except KeyboardInterrupt:
        print("\n[cancelled] upstream closed; partial output is incomplete.", file=sys.stderr)
        return 130
    except BusyError as exc:
        print(f"[rejected] {exc}", file=sys.stderr)
        return 2
    except (AppError, OSError, ValueError) as exc:
        print(f"\n[failed] {exc}", file=sys.stderr)
        # Avoid a second BrokenPipeError during Python's final stdout flush.
        if isinstance(exc, DownstreamClosed):
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 1


if __name__ == "__main__":
    sys.exit(main())
