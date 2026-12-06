"""Учебный HTTP CRM: только фиктивные данные, без внешних сервисов и секретов."""

import argparse
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
from urllib.parse import parse_qs, urlparse


CUSTOMERS = (
    {"id": "c-101", "company": "Атлас", "email": "sales" + "@" + "atlas.example",
     "status": "active", "manager": "Менеджер-01", "balance_rub": 78000},
    {"id": "c-102", "company": "Северный свет", "email": "sales" + "@" + "sever.example",
     "status": "active", "manager": "Менеджер-02", "balance_rub": 245000},
    {"id": "c-103", "company": "Маяк", "email": "sales" + "@" + "mayak.example",
     "status": "paused", "manager": "Менеджер-03", "balance_rub": 0},
)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # stdout принадлежит протоколу MCP; mock API не печатает запросы.
        pass

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/customers":
            query = parse_qs(parsed.query).get("query", [""])[0].strip().casefold()
            if not query or len(query) > 100:
                self.reply(400, {"error": "query must contain 1–100 characters"})
                return
            matches = [
                {"id": item["id"], "company": item["company"], "email": item["email"]}
                for item in CUSTOMERS
                if query in item["company"].casefold() or query in item["email"].casefold()
            ]
            self.reply(200, {"source": "mock-crm-http", "customers": matches})
            return
        if parsed.path.startswith("/customers/"):
            customer_id = parsed.path.removeprefix("/customers/")
            customer = next((item for item in CUSTOMERS if item["id"] == customer_id), None)
            if customer is not None:
                self.reply(200, {"source": "mock-crm-http", "customer": customer})
            else:
                self.reply(404, {"error": "Customer not found"})
            return
        self.reply(404, {"error": "Route not found"})

    def reply(self, status, value):
        body = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@contextmanager
def running_api(port=0):
    """Привязка только к loopback, свободный порт и гарантированное закрытие."""
    server = ThreadingHTTPServer(("localhost", port), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True, name="mock-crm-http")
    thread.start()
    try:
        yield f"http://localhost:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with running_api(args.port) as url:
        print(f"MOCK CRM HTTP API · {url}", flush=True)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
