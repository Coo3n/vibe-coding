"""Record real CLI processes against simulated Ollama; NEVER uses a real model."""
import asyncio
from pathlib import Path
import signal

from Lab27.tests.test_cli import TransportTests


async def record():
    fixture = TransportTests("test_no_server")
    await fixture.asyncSetUp()
    lines = ["DAY 27 | REAL CLI / SIMULATED OLLAMA",
             "This is deterministic failure injection, NOT real model inference.",
             "Video is a replay of this saved execution transcript.", ""]

    async def collect(title, *args):
        lines.append(f"$ {title}")
        process = await fixture.launch(*args)
        out, err = await asyncio.wait_for(process.communicate(), 5)
        lines.extend("[stderr] " + line for line in err.decode().splitlines())
        if out:
            lines.append("[stdout] " + out.decode().strip())
        lines.append(f"exit={process.returncode}\n")

    try:
        await collect("successful NDJSON streaming")
        fixture.parts = [b'{"response":"Partial output. ","done":false}\n',
                         b'{"error":"runner out of memory (SIMULATED)"}\n']
        await collect("mid-stream OOM (SIMULATED)")
        fixture.parts = [b'{"response":"Incomplete. ","done":false}\n']
        await collect("truncated stream (SIMULATED)")
        fixture.status = 404
        fixture.parts = [b'{"error":"model not found (SIMULATED)"}\n']
        await collect("missing model (SIMULATED)")
        fixture.status = 200
        fixture.parts = []
        fixture.hold = True
        await collect("stalled server + timeout (SIMULATED)", "--timeout", "0.6")
        await asyncio.wait_for(fixture.disconnected.wait(), 1)
        lines.append("verified: server observed upstream connection close\n")
        fixture.disconnected.clear()
        fixture.parts = [b'{"response":"Hello ","done":false}\n']
        first = await fixture.launch()
        await asyncio.wait_for(first.stdout.readexactly(6), 3)
        lines.extend(["$ first request remains streaming", "[stdout] Hello "])
        await collect("second concurrent process: reject, do not queue")
        lines.append("$ send SIGINT (equivalent to Ctrl-C) to first process")
        first.send_signal(signal.SIGINT)
        _, err = await asyncio.wait_for(first.communicate(), 3)
        lines.extend("[stderr] " + line for line in err.decode().splitlines())
        lines.append(f"exit={first.returncode}")
        await asyncio.wait_for(fixture.disconnected.wait(), 1)
        lines.append("verified: server observed upstream connection close")
        fixture.hold = False
        fixture.parts = [b'{"response":"Admission recovered.","done":true}\n']
        await collect("request after cancellation: admission recovered")
    finally:
        await fixture.asyncTearDown()
    path = Path("Lab27/results/demo.log")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(line.rstrip() for line in lines).rstrip() + "\n")
    print(path.read_text())


if __name__ == "__main__":
    asyncio.run(record())
