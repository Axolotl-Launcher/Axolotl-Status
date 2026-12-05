"""Shared pytest fixtures: a local HTTP target for executor tests."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import pytest


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/ok":
            self._reply(200, json.dumps({"status": "ok", "value": 7}), "application/json")
        elif path == "/fail":
            self._reply(503, "upstream down", "text/plain")
        elif path == "/text":
            self._reply(200, "hello axolotl", "text/plain")
        else:
            self._reply(404, "missing", "text/plain")

    def _reply(self, status, body, content_type):
        encoded = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("X-Test", "yes")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def log_message(self, *args):
        pass


@pytest.fixture(scope="session")
def http_server_url():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    thread.join(timeout=5)
