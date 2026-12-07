"""Manage published cases and review external candidates using the operator token."""

from urllib.parse import parse_qs, urlsplit

from external_cases import pending_cases, review_candidate
from case_moderation import managed_cases, remove_case
from http_api import JsonHandler
from production_store import StorageError


class handler(JsonHandler):
    def run(self, action):
        try:
            result = action()
        except ValueError as error:
            self.send_json(400, {"error": str(error)})
        except StorageError:
            self.send_json(503, {"error": "사례 목록에 연결할 수 없어요."})
        else:
            self.send_json(200, result)

    def do_GET(self):
        if self.authorize("DEBUGLOG_REVIEW_TOKEN"):
            action = parse_qs(urlsplit(self.path).query).get("action", [""])[0]
            self.run(pending_cases if action == "pending" else managed_cases)

    def do_POST(self):
        if self.authorize("DEBUGLOG_REVIEW_TOKEN"):
            self.run(self.mutate)

    def mutate(self):
        body = self.body()
        case_id = body.get("id")
        if body.get("action") in ("publish", "reject"):
            story = body.get("story", {})
            if not isinstance(story, dict):
                raise ValueError("사례 내용을 확인해 주세요.")
            return review_candidate(case_id, body["action"], story)
        if body.get("action") not in (None, "remove"):
            raise ValueError("지원하지 않는 관리 작업이에요.")
        return remove_case(case_id)
