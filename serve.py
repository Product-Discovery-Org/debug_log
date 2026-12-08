"""Loopback preview for the GitHub importer and community casebook."""

import argparse
import json
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from case_moderation import ALL_SEEDS
from community import CommunityStore
from draft_model import DraftError
from github_evidence import CollectionError, GitHubError, collect
from openai_drafts import generate


STATIC = {
    "/", "/favicon.ico", "/index.html", "/draft.html", "/write.html", "/styles.css",
    "/analytics.js", "/cases.js", "/case-view.js", "/promotion-search.js", "/app.js", "/draft.js", "/write.js",
    "/images/promotion-hero.jpg", "/images/agent-hero.jpg",
}
COMMUNITY_DB = Path(__file__).resolve().parent / "state" / "casebook" / "community.sqlite3"


class PreviewHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=Path(__file__).resolve().parent, **kwargs)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/api/community/public-cases":
            self.send_json(200, ALL_SEEDS)
        elif path in {"/api/community/cases", "/api/community/counts"}:
            if not self.local_request():
                self.send_json(403, {"error": "로컬 시안에서 다시 시도해 주세요."})
                return
            action = self.server.community.cases if path.endswith("/cases") else self.server.community.counts
            self.send_json(200, action())
        elif path in STATIC:
            super().do_GET()
        else:
            self.send_error(404)

    def do_HEAD(self):
        if urlsplit(self.path).path in STATIC:
            super().do_HEAD()
        else:
            self.send_error(404)

    def send_json(self, status, body):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def local_request(self):
        hosts = {f"{host}:{self.server.server_port}" for host in ("localhost", "127.0.0.1")}
        host = self.headers.get("Host")
        origin = self.headers.get("Origin")
        return host in hosts and origin in {None, f"http://{host}"}

    def do_POST(self):
        actions = {
            "/api/draft": self.github_draft,
            "/api/community/complete": self.server.community.complete,
            "/api/community/publish": self.server.community.publish,
        }
        if self.path not in actions:
            self.send_json(404, {"error": "요청 주소를 찾을 수 없어요."})
            return
        if not self.local_request():
            self.send_json(403, {"error": "로컬 시안에서 다시 시도해 주세요."})
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 24000 or self.headers.get_content_type() != "application/json":
                raise ValueError
            request = json.loads(self.rfile.read(length))
            if not isinstance(request, dict):
                raise ValueError
        except (UnicodeError, ValueError):
            self.send_json(400, {"error": "입력한 내용을 확인해 주세요."})
            return

        if self.path == "/api/draft":
            self.github_draft(request)
            return
        try:
            self.send_json(200, actions[self.path](request))
        except ValueError as exc:
            self.send_json(400, {"error": str(exc)})

    def github_draft(self, request):
        url = request.get("url")
        if not isinstance(url, str) or len(url) > 2048:
            self.send_json(400, {"error": "GitHub 이슈 또는 PR 주소를 입력해 주세요."})
            return

        try:
            evidence = collect(url.strip())
        except ValueError as exc:
            self.send_json(400, {"error": str(exc)})
            return
        except CollectionError as exc:
            status = 404 if isinstance(exc, GitHubError) and exc.status == 404 else 502
            message = "공개 저장소에서 해당 이슈 또는 PR을 찾을 수 없어요." if status == 404 else str(exc)
            self.send_json(status, {"error": message})
            return

        try:
            evidence["draft"] = generate(evidence)
        except DraftError as exc:
            evidence["draft"] = None
            evidence["warnings"].append(str(exc))
        self.send_json(200, evidence)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18796)
    parser.add_argument("--community-db", type=Path, default=COMMUNITY_DB)
    arguments = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", arguments.port), PreviewHandler) as server:
        server.community = CommunityStore(arguments.community_db)
        print(f"http://127.0.0.1:{server.server_port}/draft.html", flush=True)
        server.serve_forever()
