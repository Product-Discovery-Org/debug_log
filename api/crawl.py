"""Authenticated daily GitHub collection triggered by Vercel Cron."""


from github_cases import run_daily
from github_evidence import CollectionError
from http_api import JsonHandler
from production_store import StorageError


class handler(JsonHandler):
    def do_GET(self):
        if not self.authorize("CRON_SECRET"):
            return
        try:
            outcome = run_daily()
        except (CollectionError, StorageError) as error:
            self.log_error("Collection failed: %s", str(error))
            self.send_json(503, {"error": "GitHub 또는 저장소에 연결하지 못했어요."})
            return
        self.send_json(200, outcome)
