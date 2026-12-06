"""Local, explicitly synthetic CRM HTTP service; owned by the MCP process."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Thread


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/leads":
            self.send_error(404)
            return
        body = json.dumps({
            "source": "LOCAL MOCK CRM (synthetic data)",
            "leads": [
                {"id": "mock-101", "stage": "new", "amount": 1200},
                {"id": "mock-102", "stage": "won", "amount": 2400},
                {"id": "mock-103", "stage": "qualified", "amount": 600},
            ],
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass  # stdout belongs exclusively to MCP JSON-RPC.


@contextmanager
def serve_mock_crm():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/leads"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
