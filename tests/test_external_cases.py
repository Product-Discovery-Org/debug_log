from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import json
from pathlib import Path
import sqlite3
from threading import Lock
import unittest
from unittest.mock import patch
from xml.sax.saxutils import escape

from case_moderation import public_cases, remove_case
from exploration import SEEDS, reviewed_fields
import external_cases as external
import github_cases
import production_store


NOW = datetime(2026, 12, 7, 9, tzinfo=external.SEOUL)
URL = "https://techblog.yogiyo.co.kr/a-launch-bbaacc001122"
STORY = {
    **SEEDS[8], "sourceChecked": True, "title": "원문을 검토한 출시 사례",
    "source": ["요청에서 원문을 덮어쓸 수 없음", "https://example.com/test"],
}


def rss(*items):
    elements = "".join(f"<item><title>{escape(title)}</title><link>{escape(url)}</link></item>"
                       for title, url in items)
    return f"<rss><channel>{elements}</channel></rss>".encode()


class ExternalCasesTests(unittest.TestCase):
    def setUp(self):
        db = sqlite3.connect(":memory:", check_same_thread=False)
        db.executescript(Path("schema.sql").read_text())
        self.db = db
        self.lock = Lock()
        self.addCleanup(db.close)
        for module in (production_store, github_cases):
            patcher = patch.object(module, "execute", self.execute)
            patcher.start()
            self.addCleanup(patcher.stop)

    def execute(self, query, *params):
        with self.lock, self.db:
            return self.db.execute(query, params).fetchall()

    def run_feed(self, *items, now=NOW):
        return external.run_daily(lambda url: rss(*items) if url == external.FEEDS[0].url else rss(), now=now)

    def test_seeds_are_valid_and_listed_before_new_schema_exists(self):
        self.assertEqual(len(SEEDS), len({item["id"] for item in SEEDS}))
        self.assertEqual({area: sum(item["area"] == area and not item.get("archived") for item in SEEDS)
                          for area in ("ai", "launch")}, {"ai": 8, "launch": 5})
        for item in SEEDS:
            reviewed_fields(item)
            self.assertTrue(item["source"][1].startswith("https://"))
        self.assertTrue(all(item in public_cases() for item in SEEDS))
        self.assertFalse(external.table_exists())
        self.assertEqual(external.pending_cases(), [])
        self.assertEqual(remove_case(SEEDS[0]["id"]), {"id": SEEDS[0]["id"]})
        self.assertNotIn(SEEDS[0], public_cases())

    def test_review_is_required_and_keeps_real_source_and_metric_states(self):
        self.run_feed(("제목", URL))
        candidate, = external.pending_cases()
        case_id = candidate["id"]
        self.assertFalse(any(item["id"] == case_id for item in public_cases()))
        with self.assertRaises(ValueError):
            external.review_candidate(case_id, "publish", {**STORY, "sourceChecked": False})
        with self.assertRaises(ValueError):
            external.review_candidate(case_id, "publish", {**STORY, "metrics": []})
        external.review_candidate(case_id, "publish", STORY)
        published, = external.published_cases()
        self.assertEqual(published["source"], [external.FEEDS[0].name, URL])
        self.assertEqual(published["metrics"], STORY["metrics"])
        self.assertEqual(external.pending_cases(), [])
        self.assertIn(published, public_cases())
        with self.assertRaises(ValueError):
            external.review_candidate(case_id, "reject", {})
        remove_case(case_id)
        self.assertNotIn(published, public_cases())
        self.run_feed(("다시 발견됨", URL), now=NOW + timedelta(days=1))
        self.assertEqual(external.pending_cases(), [])
        self.assertNotIn(published, public_cases())

    def test_rejection_survives_rerun_and_key_tracks_medium_article(self):
        renamed = URL.replace("a-launch", "renamed")
        result = self.run_feed(("원문", URL + "?source=rss#example"), ("중복", renamed))
        self.assertEqual(result["queued"], 1)
        candidate, = external.pending_cases()
        self.assertEqual(candidate["source"][1], URL)
        external.review_candidate(candidate["id"], "reject", {})
        self.assertTrue(self.run_feed(("새 제목", renamed))["alreadyRun"])
        self.assertEqual(self.run_feed(("새 제목", renamed), now=NOW + timedelta(days=1))["queued"], 0)
        self.assertEqual(external.pending_cases(), [])
        self.assertEqual(external.published_cases(), [])

    def test_partial_failure_preserves_records_and_queues_other_sources(self):
        self.run_feed(("기존 공개", URL), ("기존 검토 대기", URL.replace("1122", "3344")))
        candidate = next(item for item in external.pending_cases() if item["title"] == "기존 공개")
        external.review_candidate(candidate["id"], "publish", STORY)
        def fetch(url):
            if url == external.FEEDS[0].url:
                raise TimeoutError
            if url == external.FEEDS[1].url:
                return rss(("두 번째 피드", "https://depromeet.medium.com/team-launch-123456abcdef"))
            return b"<rss>"
        result = external.run_daily(fetch, now=NOW + timedelta(days=1))
        self.assertEqual(result["sources"], {
            external.FEEDS[0].name: "unavailable", external.FEEDS[1].name: "ok", external.FEEDS[2].name: "unavailable",
        })
        self.assertEqual(result["queued"], 1)
        self.assertEqual({item["title"] for item in external.pending_cases()}, {"두 번째 피드", "기존 검토 대기"})
        self.assertEqual([item["id"] for item in external.published_cases()], [candidate["id"]])

    def test_rss_inputs_and_limits(self):
        feed = external.FEEDS[0]
        rejected = [
            URL.replace("https:", "http:"), "//" + URL.split("//")[1], URL.replace(feed.host, feed.host + ".example.org"),
            URL.replace(feed.host, feed.host + "@example.org"), URL.replace(feed.host, feed.host + ":443"),
            "https://www.instagram.com/post", URL.replace("a-launch", "%2fprivate"), URL + "?" + "x" * 2048,
        ]
        self.assertEqual(list(external.feed_items(feed, rss(*(("<b>제목</b>", url) for url in rejected)))), [])
        for blob in (b'<!DOCTYPE rss><rss/>', b"x" * (external.MAX_BYTES + 1), b"<\x00rss/>"):
            with self.assertRaises(ValueError):
                list(external.feed_items(feed, blob))
        data = rss(*(("a" * 200, f"https://{feed.host}/article-{index:012x}") for index in range(30)))
        items = list(external.feed_items(feed, data))
        self.assertEqual(len(items), external.ITEMS_PER_FEED)
        self.assertTrue(all(len(title) == 160 for _, _, title in items))
        with self.assertRaises(ValueError):
            external.fetch_feed(URL)
        self.assertEqual(list(external.feed_items(feed, rss(("이미 있는 원문", SEEDS[-1]["source"][1])))), [])
        blog_feed = next(feed for feed in external.FEEDS if feed.host == "yjcoding.tistory.com")
        self.assertEqual(list(external.feed_items(blog_feed, rss(
            ("단계에 있는 원문", "https://yjcoding.tistory.com/79"),
        ))), [])

    def test_daily_claim_is_atomic_and_separate_from_github(self):
        self.execute("INSERT INTO crawl_runs VALUES (?)", NOW.date().isoformat())
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(lambda _: self.run_feed(("동시 수집", URL)), range(3)))
        self.assertEqual(sum(record["alreadyRun"] for record in results), 2)
        self.assertEqual(sum(record["queued"] for record in results), 1)

    def test_review_checks_input_and_separates_zero_from_undisclosed(self):
        for broken in (
            {"area": []}, {"category": "development"}, {"scope": ""}, {"action": "x" * 901},
            {"metrics": [{"kind": "signup", "label": "가입", "state": "reported", "value": "0건"}]},
            {"metrics": [{"kind": "usage", "label": "실사용", "state": "undisclosed", "value": "0"}]},
        ):
            with self.subTest(broken=broken), self.assertRaises(ValueError):
                reviewed_fields({**STORY, **broken})
        metrics = reviewed_fields({**STORY, "metrics": [
            {"kind": "signup", "label": "가입", "state": "zero"},
            {"kind": "usage", "label": "실사용", "state": "undisclosed"},
        ]})["metrics"]
        self.assertNotIn("value", metrics[0])
        self.assertNotIn("value", metrics[1])
        self.assertNotEqual(metrics[0]["state"], metrics[1]["state"])
