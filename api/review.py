"""Manage published cases and review external candidates using the operator token."""

from urllib.parse import parse_qs, urlsplit

from external_cases import pending_cases, publish_project, review_candidate
from case_moderation import add_launch_source, managed_cases, remove_case
from http_api import JsonHandler
from launch_recaps import run_daily as run_recaps
from production_store import StorageError
from threads_search import run_daily as run_threads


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
        action = body.get("action")
        if action == "collect-launch-recaps":
            return run_recaps()
        if action == "collect-threads":
            return run_threads()
        if action == "add-source":
            return add_launch_source(case_id, body)
        if action in ("publish", "reject", "create-project"):
            story = body.get("story", {})
            if not isinstance(story, dict):
                raise ValueError("사례 내용을 확인해 주세요.")
            if action == "create-project":
                return publish_project(story)
            return review_candidate(case_id, action, story)
        if action not in (None, "remove"):
            raise ValueError("지원하지 않는 관리 작업이에요.")
        return remove_case(case_id)
