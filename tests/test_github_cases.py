from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import sqlite3
from threading import Lock
import unittest
from unittest.mock import patch
from uuid import uuid4

import case_moderation
from draft_model import DraftError, SECTIONS
import github_cases as cases
import production_store


REPO = "owner/repo"
SOURCE = f"https://github.com/{REPO}/issues/1"


def evidence(url, merged=False):
    return {
        "pull": {"state": "merged"} if merged else None,
        "sources": [{"id": "E01", "kind": "issue", "label": "이슈 본문", "url": url,
                     "excerpt": "수집 원문"}],
    }


def draft(title="확인한 제목"):
    return {"title": title, **{section: {"text": f"사례 문장 {section}", "refs": ["E01"]} for section in SECTIONS}}


class GitHubCasesTests(unittest.TestCase):
    def setUp(self):
        self.database = sqlite3.connect(":memory:", check_same_thread=False)
        self.database.executescript(Path("schema.sql").read_text())
        self.lock = Lock()
        self.addCleanup(self.database.close)
        for module in (cases, production_store):
            patcher = patch.object(module, "execute", self.execute)
            patcher.start()
            self.addCleanup(patcher.stop)

    def execute(self, query, *params):
        with self.lock, self.database:
            return self.database.execute(query, params).fetchall()

    def reserve(self, evidence_data=None):
        case_id = "github-00000000000000000001"
        saved = json.dumps(evidence_data, ensure_ascii=False) if evidence_data else None
        self.execute("INSERT INTO github_drafts (id, source_url, repo, day, state, evidence) VALUES (?, ?, ?, ?, 'collecting', ?)",
                     case_id, SOURCE, REPO, "2026-12-06", saved)
        return case_id

    def test_parallel_runs_share_five_record_daily_limit_and_publish(self):
        found = [(f"{REPO}#{number}", REPO, f"https://github.com/{REPO}/issues/{number}")
                 for number in range(1, 12)]
        with patch.object(cases, "candidates", return_value=found), \
                patch.object(cases, "collect", side_effect=lambda url, **kwargs: evidence(url)) as collect, \
                patch.object(cases, "generate", return_value=draft()) as generate:
            with ThreadPoolExecutor(max_workers=3) as pool:
                results = list(pool.map(lambda _: cases.run_daily(), range(3)))
        self.assertEqual(sum(result["collected"] for result in results), 5)
        self.assertEqual(collect.call_count, 5)
        self.assertEqual(generate.call_count, 5)
        self.assertEqual(len(cases.published_cases()), 5)

    def test_valid_draft_keeps_citations_and_does_not_claim_verified(self):
        case_id = self.reserve()
        with patch.object(cases, "generate", return_value=draft()):
            self.assertTrue(cases.generate_saved(case_id, evidence(SOURCE, merged=True), REPO, SOURCE))
        item, = cases.published_cases()
        self.assertEqual(item["sourcesBySection"]["situation"], [["이슈 본문", SOURCE]])
        self.assertEqual(item["status"], "unverified")
        self.assertNotIn("excerpt", str(item))

    def test_unverifiable_or_excluded_draft_is_not_published(self):
        for replacement in ({"situation": {"text": "불명", "refs": ["invalid"]}}, {"title": "npm audit 취약점"}):
            with self.subTest(replacement=replacement):
                item = evidence(SOURCE)
                case_id = self.reserve(item)
                result = cases.publish_draft(case_id, REPO, SOURCE, json.dumps(item, ensure_ascii=False),
                                             {**draft(), **replacement}, "collecting")
                self.assertEqual(result, "rejected")
                self.assertEqual(cases.published_cases(), [])
                self.execute("DELETE FROM github_drafts WHERE id = ?", case_id)

    def test_failed_model_keeps_evidence_for_later_backfill(self):
        case_id = self.reserve()
        with patch.object(cases, "generate", side_effect=DraftError("모델 연결 실패")):
            self.assertFalse(cases.generate_saved(case_id, evidence(SOURCE), REPO, SOURCE))
        state, original = self.execute("SELECT state, evidence FROM github_drafts WHERE id = ?", case_id)[0]
        self.assertEqual(state, "failed")
        self.assertEqual(json.loads(original), evidence(SOURCE))
        self.assertEqual(cases.published_cases(), [])

    def test_removal_hides_seed_automated_and_personal_cases(self):
        seed = case_moderation.SEEDS[0]
        automated = self.reserve()
        with patch.object(cases, "generate", return_value=draft()):
            self.assertTrue(cases.generate_saved(automated, evidence(SOURCE), REPO, SOURCE))
        personal_fields = {"id": str(uuid4()), "writer": str(uuid4()), "title": "개인 사례", "situation": "직접 겪은 상황", "status": "open"}
        personal = production_store.publish(personal_fields)["id"]
        removed = {seed["id"], automated, personal}
        self.assertTrue(removed <= {item["id"] for item in case_moderation.managed_cases()})
        for case_id in removed:
            self.assertEqual(case_moderation.remove_case(case_id), {"id":case_id})
        production_store.publish(personal_fields)
        self.assertFalse(removed & {item["id"] for item in case_moderation.managed_cases()})
        with self.assertRaises(ValueError):
            case_moderation.remove_case(automated)
