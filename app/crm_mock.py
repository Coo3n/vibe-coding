"""Учебный HTTP API CRM; данные вымышлены, внешних запросов нет."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
from urllib.parse import parse_qs, urlsplit


TICKETS = [
    {"id": "CRM-101", "title": "Ошибка оплаты заказа", "state": "open", "amount_rub": 3200},
    {"id": "CRM-102", "title": "Повторное списание оплаты", "state": "open", "amount_rub": 1800},
    {"id": "CRM-103", "title": "Вопрос доставки", "state": "open", "amount_rub": 0},
    {"id": "CRM-104", "title": "Оплата завершена", "state": "closed", "amount_rub": 500},
]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path != "/tickets":
            self.send_error(404)
            return
        query = parse_qs(url.query)
        text = query.get("query", [""])[0].casefold()
        state = query.get("state", ["open"])[0]
        tickets = [item for item in TICKETS
                   if (state == "all" or item["state"] == state)
                   and text in item["title"].casefold()]
        body = json.dumps({"mock": True, "tickets": tickets}, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@contextmanager
def serve_crm():
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join(timeout=3)
