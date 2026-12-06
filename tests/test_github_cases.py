import copy
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
from threading import Lock
import unittest
from unittest.mock import patch

from draft_model import DraftError, SECTIONS
import github_cases as cases


REPO = "owner/repo"
SOURCE = f"https://github.com/{REPO}/issues/1"


def evidence(url):
    return {"sources": [{"id": "E01", "kind": "issue", "label": "이슈 본문", "url": url,
                          "excerpt": "검토 화면에만 보이는 원문"}]}


def reviewed():
    return {"decision": "publish", "status": "open", "title": "확인한 제목",
            "sections": {section: {"text": f"검토한 문장 {section}", "refs": ["E01"]} for section in SECTIONS}}


class GitHubCasesTests(unittest.TestCase):
    def setUp(self):
        self.database = sqlite3.connect(":memory:", check_same_thread=False)
        self.database.executescript(Path("schema.sql").read_text())
        self.lock = Lock()
        self.patch = patch.object(cases, "execute", self.execute)
        self.patch.start()
        self.addCleanup(self.database.close)
        self.addCleanup(self.patch.stop)

    def execute(self, query, *params):
        with self.lock, self.database:
            return self.database.execute(query, params).fetchall()

    def test_parallel_runs_share_five_record_daily_limit(self):
        found = [(f"{REPO}#{number}", REPO, f"https://github.com/{REPO}/issues/{number}")
                 for number in range(1, 12)]
        with patch.object(cases, "candidates", return_value=found), \
                patch.object(cases, "collect", side_effect=lambda url, **kwargs: evidence(url)) as collect, \
                patch.object(cases, "generate", return_value={"title": "초안"}) as generate:
            with ThreadPoolExecutor(max_workers=3) as pool:
                results = list(pool.map(lambda _: cases.run_daily(), range(3)))
        self.assertEqual(sum(result["collected"] for result in results), 5)
        self.assertEqual(collect.call_count, 5)
        self.assertEqual(generate.call_count, 5)
        self.assertEqual(len(cases.review_queue()), 5)
        self.assertEqual(cases.published_cases(), [])

    def reserve(self):
        case_id = "github-00000000000000000001"
        self.execute("INSERT INTO github_drafts (id, source_url, repo, day, state) VALUES (?, ?, ?, ?, 'collecting')",
                     case_id, SOURCE, REPO, "2026-12-06")
        return case_id

    def test_only_reviewed_case_is_public_with_validated_sources(self):
        case_id = self.reserve()
        with patch.object(cases, "generate", return_value={"title": "초안"}):
            self.assertTrue(cases.generate_saved(case_id, evidence(SOURCE)))
        self.assertEqual(cases.published_cases(), [])
        invalid = copy.deepcopy(reviewed())
        invalid["sections"]["situation"]["refs"] = ["https://example.com/unknown"]
        with self.assertRaises(ValueError):
            cases.decide(case_id, invalid)
        cases.decide(case_id, reviewed())
        item, = cases.published_cases()
        self.assertEqual(item["title"], "확인한 제목")
        self.assertEqual(item["sourcesBySection"]["situation"], [["이슈 본문", SOURCE]])
        self.assertNotIn("excerpt", str(item))
        with self.assertRaises(ValueError):
            cases.decide(case_id, reviewed())

    def test_failed_model_keeps_evidence_for_retry_and_rejection_stays_private(self):
        case_id = self.reserve()
        with patch.object(cases, "generate", side_effect=DraftError("모델 연결 실패")):
            self.assertFalse(cases.generate_saved(case_id, evidence(SOURCE)))
        self.assertEqual(cases.get_review(case_id)["evidence"], evidence(SOURCE))
        self.assertEqual(cases.published_cases(), [])
        with patch.object(cases, "generate", return_value={"title": "다시 만든 초안"}):
            self.assertEqual(cases.decide(case_id, {"decision": "retry"})["state"], "pending")
        cases.decide(case_id, {"decision": "reject"})
        self.assertEqual(cases.review_queue(), [])
        self.assertEqual(cases.published_cases(), [])
