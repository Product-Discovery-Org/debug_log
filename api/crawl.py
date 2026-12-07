"""Run the independent scheduled collections."""

from concurrent.futures import ThreadPoolExecutor
from external_cases import run_daily as run_external
from github_cases import run_daily
from github_evidence import CollectionError
from http_api import JsonHandler
from launch_recaps import run_daily as run_recaps
from production_store import StorageError
from threads_search import run_daily as run_threads


class handler(JsonHandler):
    def do_GET(self):
        if not self.authorize("CRON_SECRET"):
            return
        with ThreadPoolExecutor(max_workers=4) as pool:
            github = pool.submit(run_daily)
            external = pool.submit(run_external)
            threads = pool.submit(run_threads)
            recaps = pool.submit(run_recaps)
            try:
                outcome = github.result()
            except (CollectionError, StorageError) as error:
                self.log_error("GitHub collection failed: %s", type(error).__name__)
                outcome = {"error": "GitHub 또는 저장소에 연결하지 못했어요."}
            try:
                outcome["external"] = external.result()
            except StorageError as error:
                self.log_error("External collection failed: %s", type(error).__name__)
                outcome["external"] = {"error": "외부 사례 저장소에 연결하지 못했어요."}
            try:
                outcome["threads"] = threads.result()
            except StorageError as error:
                self.log_error("Threads collection failed: %s", type(error).__name__)
                outcome["threads"] = {"status": "unavailable"}
            try:
                outcome["recaps"] = recaps.result()
            except StorageError as error:
                self.log_error("Launch recap collection failed: %s", type(error).__name__)
                outcome["recaps"] = {"status": "unavailable"}
        self.send_json(503 if "error" in outcome else 200, outcome)
