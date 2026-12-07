"""List and remove cases using the operator token."""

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
            self.run(managed_cases)

    def do_POST(self):
        if self.authorize("DEBUGLOG_REVIEW_TOKEN"):
            self.run(self.remove)

    def remove(self):
        case_id = self.body().get("id")
        if not isinstance(case_id, str):
            raise ValueError("삭제할 사례 주소를 확인해 주세요.")
        return remove_case(case_id)
