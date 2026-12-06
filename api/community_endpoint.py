"""Public community API. The GitHub draft generator runs only locally."""

from http.server import BaseHTTPRequestHandler
import json
from urllib.parse import parse_qs, urlsplit

import production_store
from github_cases import published_cases


class handler(BaseHTTPRequestHandler):
    def action(self):
        url = urlsplit(self.path)
        if url.path.startswith("/api/community/"):
            return url.path.rsplit("/", 1)[-1]
        return parse_qs(url.query).get("action", [""])[0]

    def send_json(self, status, body):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def respond(self, action, *args):
        try:
            result = action(*args)
        except ValueError as error:
            self.send_json(400, {"error": str(error)})
        except production_store.StorageError as error:
            self.log_error("Community storage error: %s", type(error).__name__)
            self.send_json(503, {"error": "사례 저장소에 연결할 수 없어요. 잠시 뒤 다시 시도해 주세요."})
        else:
            self.send_json(200, result)

    def do_GET(self):
        if self.action() == "cases":
            self.respond(production_store.cases)
        elif self.action() == "public-cases":
            self.respond(published_cases)
        else:
            self.send_json(404, {"error": "요청 주소를 찾을 수 없어요."})

    def do_POST(self):
        action = {"complete": production_store.complete, "publish": production_store.publish}.get(self.action())
        if action is None:
            self.send_json(404, {"error": "요청 주소를 찾을 수 없어요."})
            return
        origin = self.headers.get("Origin")
        if self.headers.get("Sec-Fetch-Site") == "cross-site" or (
            origin is not None and origin != f"https://{self.headers.get('Host')}"
        ):
            self.send_json(403, {"error": "디버그로그에서 다시 시도해 주세요."})
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 24000 or self.headers.get_content_type() != "application/json":
                raise ValueError
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError
        except (UnicodeError, ValueError):
            self.send_json(400, {"error": "입력한 내용을 확인해 주세요."})
            return
        self.respond(action, body)
