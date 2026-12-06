"""JSON responses and bounded request bodies for deployed functions."""

import hmac
from http.server import BaseHTTPRequestHandler
import json
import os


class JsonHandler(BaseHTTPRequestHandler):
    def send_json(self, status, body):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 32000 or self.headers.get_content_type() != "application/json":
                raise ValueError
            value = json.loads(self.rfile.read(length))
            if not isinstance(value, dict):
                raise ValueError
            return value
        except (UnicodeError, ValueError) as error:
            raise ValueError("입력한 내용을 확인해 주세요.") from error

    def authorize(self, variable):
        token = os.environ.get(variable)
        received = self.headers.get("Authorization", "").encode()
        if token and hmac.compare_digest(received, f"Bearer {token}".encode()):
            return True
        self.send_json(401, {"error": "접근 키를 확인해 주세요."})
        return False
