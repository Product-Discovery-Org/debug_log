from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from io import BytesIO
import json
from pathlib import Path
import sqlite3
from threading import Lock
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from xml.sax.saxutils import escape

from community import public_fields
from case_moderation import add_launch_source, public_cases, remove_case
from exploration import SEEDS, reviewed_fields
import external_cases as external
import github_cases
import launch_recaps
import launch_timeline
import production_store
import threads_search


NOW = datetime(2026, 12, 7, 9, tzinfo=external.SEOUL)
URL = "https://techblog.yogiyo.co.kr/a-launch-bbaacc001122"
STORY = {
    **{key: value for key, value in SEEDS[8].items() if key != "timeline"},
    "sourceChecked": True, "title": "원문을 검토한 출시 사례",
    "source": ["요청에서 원문을 덮어쓸 수 없음", "https://example.com/test"],
}


def step(stage, day, url):
    return {"stage": stage, "date": day, "title": f"{stage} 기록", "detail": "실제로 올린 글", "url": url}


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
                          for area in ("ai", "launch")}, {"ai": 8, "launch": 11})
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
            external.FEEDS[3].name: "unavailable", external.FEEDS[4].name: "unavailable",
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

    def test_threads_uses_official_recent_search_and_keeps_token_out_of_url(self):
        response = BytesIO(b'{"data":[{"permalink":"https://www.threads.com/@tiny.maker/post/a"}]}')
        with patch.object(threads_search, "build_opener") as opener:
            opener.return_value.open.return_value = response
            posts = threads_search.fetch_keyword("1인개발", "fixture-token", 1796500000)
        self.assertEqual(len(posts), 1)
        request = opener.return_value.open.call_args.args[0]
        url = urlsplit(request.full_url)
        self.assertEqual((url.netloc, url.path), ("graph.threads.com", "/v1.0/keyword_search"))
        fields = parse_qs(url.query)
        self.assertEqual(fields["search_type"], ["RECENT"])
        self.assertEqual(fields["q"], ["1인개발"])
        self.assertNotIn("access_token", fields)
        self.assertEqual(request.get_header("Authorization"), "Bearer fixture-token")

    def test_threads_no_token_then_permission_failure_and_retry(self):
        with patch.dict("os.environ", {"THREADS_ACCESS_TOKEN": ""}):
            self.assertEqual(threads_search.run_daily(now=NOW)["status"], "not_configured")
        self.assertEqual(self.execute("SELECT day FROM crawl_runs"), [])
        error = HTTPError(threads_search.ENDPOINT, 400, "", {}, BytesIO(b'{"error":{"code":190}}'))
        with patch.dict("os.environ", {"THREADS_ACCESS_TOKEN": "fixture-token"}):
            with patch.object(threads_search, "build_opener") as opener:
                opener.return_value.open.side_effect = error
                self.assertEqual(threads_search.run_daily(now=NOW)["status"], "auth_required")
            self.assertEqual(self.execute("SELECT day FROM crawl_runs"), [])
            completed = threads_search.run_daily(lambda *_: [], now=NOW)
            self.assertEqual(completed, {"status": "ok", "queued": 0, "queriesSucceeded": 4})
            self.assertEqual(threads_search.run_daily(now=NOW)["status"], "already_run")

    def test_threads_small_accounts_review_dedup_and_partial_errors(self):
        original = "https://www.threads.com/@tiny.maker/post/small"
        seed = "https://www.threads.com/@everynoti.app/post/DgkqhcIk3DG"

        def fetch(keyword, _token, _since):
            if keyword == "앱 출시":
                raise threads_search.SearchError("unavailable")
            return [
                {"permalink": original, "follower_count": 12, "text": "수집하면 안 되는 게시물 본문"},
                {"permalink": "https://threads.net/@old.handle/post/small?x=1"},
                {"permalink": seed},
                {"permalink": "https://example.com/@fake/post/small"},
                *({"permalink": f"https://www.threads.com/@busy.maker/post/busy{i}"} for i in range(6)),
            ]

        with patch.dict("os.environ", {"THREADS_ACCESS_TOKEN": "fixture-token"}):
            result = threads_search.run_daily(fetch, now=NOW)
            self.assertEqual(result, {"status": "partial", "queued": 3, "queriesSucceeded": 3})
            candidate = next(item for item in external.pending_cases() if item["source"][1] == original)
            self.assertEqual(candidate["source"][0], "Threads 공식 검색")
            self.assertEqual(candidate["title"], "@tiny.maker · 1인개발")
            self.assertNotIn("본문", str(external.pending_cases()))
            self.assertFalse(any(item["id"] == candidate["id"] for item in public_cases()))
            external.review_candidate(candidate["id"], "reject", {})
            self.assertEqual(threads_search.run_daily(
                lambda *_: [{"permalink": original}], now=NOW + timedelta(days=1),
            )["queued"], 0)

    def test_threads_candidate_disappears_when_attached_to_existing_project(self):
        url = "https://www.threads.com/@tiny.maker/post/attachment"
        with patch.dict("os.environ", {"THREADS_ACCESS_TOKEN": "fixture-token"}):
            self.assertEqual(threads_search.run_daily(lambda *_: [{"permalink": url}], now=NOW)["queued"], 1)
        case = "everynoti-threads"
        add_launch_source(case, {
            "step": step("promotion", "2026-11-20", url), "sourceChecked": True,
        })
        self.assertEqual(external.pending_cases(), [])

    def test_threads_manual_and_scheduled_runs_share_the_daily_lock(self):
        with patch.dict("os.environ", {"THREADS_ACCESS_TOKEN": "fixture-token"}):
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(lambda _: threads_search.run_daily(lambda *_: [], now=NOW), range(2)))
        self.assertCountEqual([result["status"] for result in results], ["ok", "already_run"])

    def test_atom_and_mixed_blog_feed(self):
        atom, blog = external.FEEDS[3:]
        data = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Launch log</title>
            <link rel="self" href="https://unrelated.example/entry/1"/>
            <link rel="alternate" href="https://fadongkwon.com/ko/posts/launch-log/"/>
            </entry></feed>"""
        (_, url, title), = external.feed_items(atom, data)
        self.assertEqual((url, title), ("https://fadongkwon.com/ko/posts/launch-log", "Launch log"))
        self.assertEqual(list(external.feed_items(blog, rss(("일상", f"https://{blog.host}/entry/daily")))), [])
        self.assertEqual(len(list(external.feed_items(blog, rss(("앱 출시", f"https://{blog.host}/entry/launch"))))), 1)

    def test_promotion_submission_requires_safe_distinct_fields_and_preserves_zero(self):
        submission = {
            "area": "launch", "title": "첫 홍보", "project": "산책 앱",
            "action": "서비스를 소개하는 글을 올렸어요.",
            "serviceUrl": "https://walk.example.com/#app",
            "promotionUrl": "https://threads.net/@maker/post/WalkDemo?utm_source=first",
            "result": "첫날 가입 0건",
            "metrics": [{"value": "실제 기록처럼 표시하지 않음"}],
        }
        saved = public_fields(submission)
        self.assertEqual(saved["serviceUrl"], submission["serviceUrl"])
        self.assertEqual(saved["source"], ["Threads 원문", "https://www.threads.com/@maker/post/WalkDemo"])
        self.assertEqual(saved["result"], "첫날 가입 0건")
        self.assertNotIn("metrics", saved)
        self.assertEqual(public_fields({**submission, "result": "   "})["result"], "미공개")
        for change in (
            {"action": ""}, {"serviceUrl": "javascript:alert(1)"}, {"serviceUrl": "https://user@site.example.com"},
            {"promotionUrl": "https://www.threads.com/@maker"}, {"promotionUrl": "http://blog.example.com/launch"},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                public_fields({**submission, **change})

    def test_launch_recaps_publish_legacy_candidates_and_dedupe_threads(self):
        first, existing = launch_recaps.PROJECTS
        external.initialize()
        self.execute("CREATE TABLE external_recap_evidence (id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
        for project in (first, existing):
            case_id, url = external.candidate_identity(project.articles[0][1])
            external.insert_candidates([(case_id, url, project.title)], "개발자 출시 수기", NOW.date().isoformat())
            self.execute("INSERT INTO external_recap_evidence VALUES (?, ?)", case_id, "{}")
        pages = {
            first.articles[0][1]: (
                '<a href="https://threads.net/@hiio420.official/post/DeiprZhD5iH?q=1">첫 <b>소개</b></a>'
                '<a href="https://www.threads.com/@hiio420.official">프로필</a>'
                '<a href="https://www.threads.com/@another/post/Foreign">다른 작성자</a>'
                '<a href="https://blog.threads.com/@hiio420.official/post/WrongHost">다른 호스트</a>'
            ),
            first.articles[1][1]: (
                '<a href="https://www.threads.com/@HIIO420.official/post/DeiprZhD5iH">중복</a>'
                '<blockquote data-text-post-permalink="https://www.threads.com/@hiio420.official/post/DewUd7sj3t9"/>'
            ),
            existing.articles[0][1]: (
                '<a href="https://threads.net/@berich.korea/post/DePIrymkrBn">첫 카드</a>'
                '<a href="https://threads.com/@berich.korea/post/DePNSjDAQyf">후속 영상</a>'
            ),
        }
        result = launch_recaps.run_daily(pages.__getitem__, NOW)
        self.assertEqual(result, {"status": "ok", "published": 1, "linksAdded": 4})
        self.assertEqual(launch_recaps.run_daily(pages.__getitem__, NOW)["status"], "already_run")
        self.assertEqual(external.pending_cases(), [])

        new, = [case for case in public_cases() if case.get("project") == first.title]
        self.assertEqual([step["sources"][0] for step in new["timeline"]], [
            ["첫 소개", "https://www.threads.com/@hiio420.official/post/DeiprZhD5iH"],
            ["Threads 원문", "https://www.threads.com/@hiio420.official/post/DewUd7sj3t9"],
        ])
        self.assertEqual([step["date"] for step in new["timeline"]], ["게시일 미확인"] * 2)
        self.assertEqual(new["references"], [list(first.articles[1])])
        self.assertIn("zero", {metric["state"] for metric in new["metrics"]})
        vivid, = [case for case in public_cases() if case.get("project") == existing.title]
        self.assertEqual(vivid["id"], "vividlife-threads")
        self.assertEqual(vivid["references"], [
            ["후속 영상", "https://www.threads.com/@berich.korea/post/DePNSjDAQyf"],
        ])
        self.assertEqual(launch_recaps.run_daily(pages.__getitem__, NOW + timedelta(days=1)),
                         {"status": "ok", "published": 0, "linksAdded": 0})
        remove_case(new["id"])
        self.assertEqual(launch_recaps.run_daily(pages.__getitem__, NOW + timedelta(days=2))["published"], 0)
        self.assertFalse(any(case["id"] == new["id"] for case in public_cases()))

    def test_unavailable_recap_allows_retry_and_never_revives_rejected_case(self):
        first, existing = launch_recaps.PROJECTS

        def fetch(url):
            if url == existing.articles[0][1]:
                raise OSError
            post = "First" if url == first.articles[0][1] else "Later"
            return f'<a href="https://threads.net/@hiio420.official/post/{post}">기록</a>'

        external.initialize()
        case_id, url = external.candidate_identity(first.articles[0][1])
        external.insert_candidates([(case_id, url, first.title)], "개발자 출시 수기", NOW.date().isoformat())
        external.review_candidate(case_id, "reject", {})
        result = launch_recaps.run_daily(fetch, NOW)
        self.assertEqual(result, {"status": "partial", "published": 0, "linksAdded": 0})
        self.assertEqual(launch_recaps.run_daily(fetch, NOW)["status"], "partial")
        self.assertEqual(launch_timeline.recap_sources_by_case(), {})
        self.assertFalse(any(item["id"] == case_id for item in public_cases()))

    def test_project_publication_and_append_across_sources(self):
        first = step("development", "2026-10-01", "https://blog.example.com/build")
        release = step("launch", "2026-10-05", "https://www.threads.net/@maker/post/A1b?x=1")
        promotion = step("promotion", "2026-10-10", "https://www.instagram.com/maker/reel/XY2/?igsh=token")
        case_id = external.publish_project({**STORY, "timeline": [release, first]})["id"]
        add_launch_source(case_id, {"step": promotion, "sourceChecked": True})
        item = next(item for item in public_cases() if item["id"] == case_id)
        self.assertEqual([entry["stage"] for entry in item["timeline"]], ["development", "launch", "promotion"])
        self.assertEqual([entry["sources"][0][1] for entry in item["timeline"]], [
            first["url"], "https://www.threads.com/@maker/post/A1b", "https://www.instagram.com/reel/XY2/",
        ])
        alias = {**promotion, "url": "https://instagram.com/reel/XY2?igsh=other"}
        with self.assertRaises(ValueError):
            add_launch_source(case_id, {"step": alias, "sourceChecked": True})
        remove_case(case_id)
        with self.assertRaises(ValueError):
            add_launch_source(case_id, {"step": promotion, "sourceChecked": True})

    def test_append_to_older_seed_inserts_in_date_order_and_dedupes_rss(self):
        self.run_feed(("연결할 회고", URL))
        case_id = "everynoti-threads"
        draft = step("development", "2026-10-02", URL)
        self.assertEqual(len(external.pending_cases()), 1)
        with self.assertRaises(ValueError):
            add_launch_source(SEEDS[0]["id"], {"step": draft, "sourceChecked": True})
        add_launch_source(case_id, {"step": draft, "sourceChecked": True})
        self.assertEqual(external.pending_cases(), [])
        updated = next(item for item in public_cases() if item["id"] == case_id)
        self.assertEqual(updated["timeline"][0]["date"], "2026-10-02")
        self.assertEqual(updated["timeline"][1]["date"], "2026년 12월 5일")
        self.assertEqual(self.run_feed(("같은 회고", URL), now=NOW + timedelta(days=1))["queued"], 0)

    def test_link_validation_for_timeline(self):
        for link in ("http://www.threads.com/@maker/post/example", "https://www.threads.com/@maker",
                     "https://www.instagram.com/maker", "https://instagram.com@web.example/a",
                     "https://instagram.com\\@web.example/a"):
            with self.subTest(link=link), self.assertRaises(ValueError):
                launch_timeline.source_url(link)
        with self.assertRaises(ValueError):
            launch_timeline.reviewed_step(step("launch", "2026-02-30", URL))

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
