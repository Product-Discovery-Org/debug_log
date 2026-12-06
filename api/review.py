"""Read and decide queue entries; all routes require the review token."""

from functools import partial
from urllib.parse import parse_qs, urlsplit

from github_cases import decide, get_review, review_queue
from gateway_drafts import generate
from http_api import JsonHandler
from production_store import StorageError


class handler(JsonHandler):
    def get_case_id(self):
        return parse_qs(urlsplit(self.path).query).get("id", [""])[0]

    def run(self, action):
        try:
            result = action()
        except ValueError as error:
            self.send_json(400, {"error": str(error)})
        except StorageError:
            self.send_json(503, {"error": "검토 대기열에 연결할 수 없어요."})
        else:
            self.send_json(200, result)

    def do_GET(self):
        if not self.authorize("DEBUGLOG_REVIEW_TOKEN"):
            return
        case_id = self.get_case_id()
        self.run(lambda: get_review(case_id) if case_id else review_queue())

    def do_POST(self):
        if self.authorize("DEBUGLOG_REVIEW_TOKEN"):
            make_draft = partial(generate, oidc_token=self.headers.get("x-vercel-oidc-token"))
            self.run(lambda: decide(self.get_case_id(), self.body(), make_draft))
