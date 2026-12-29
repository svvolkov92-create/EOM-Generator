"""Разработка интерфейса в обычном браузере. В установленную программу не входит в работу: порт не открывается."""

from __future__ import annotations

import json
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .__main__ import MAX_REQUEST
from .core import Engine

UI = Path(__file__).resolve().parents[1] / "desktop" / "ui"
HOST = "127.0.0.1"
CSP = json.loads((UI.parent / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8"))["app"]["security"]["csp"]


class Handler(SimpleHTTPRequestHandler):
    engine: Engine
    origin = ""
    lock = threading.Lock()

    def do_POST(self) -> None:
        # Чужая страница в том же браузере не должна командовать модулем: проверяются источник и тип запроса.
        length = int(self.headers.get("Content-Length") or 0)
        if self.path != "/rpc" or self.headers.get("Origin") != self.origin or self.headers.get("Content-Type") != "application/json":
            self.send_error(403)
            return
        if not 0 < length <= MAX_REQUEST:
            self.send_error(413)
            return
        body = self.rfile.read(length)
        with self.lock:
            response = self.engine.handle(json.loads(body))
        data = json.dumps(response, ensure_ascii=True, allow_nan=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", CSP)
        super().end_headers()

    def log_message(self, *args: object) -> None:
        """Журнал запросов в разработке не нужен."""


def serve(port: int) -> None:
    Handler.engine = Engine()
    Handler.origin = f"http://{HOST}:{port}"
    server = ThreadingHTTPServer((HOST, port), partial(Handler, directory=str(UI)))
    print(f"http://{HOST}:{port}/")
    server.serve_forever()
