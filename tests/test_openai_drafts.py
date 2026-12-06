from io import BytesIO
import json
from urllib.error import HTTPError
import unittest
from unittest.mock import patch

from draft_model import DraftError, SECTIONS
import openai_drafts


EVIDENCE = {
    "repo": "owner/repo",
    "pull": None,
    "warnings": [],
    "sources": [
        {"id": "E01", "kind": "issue", "label": "GitHub 이슈", "excerpt": "발생 상황의 공개 기록"},
        {"id": "E02", "kind": "checks", "label": "자동 빌드", "excerpt": "정기 빌드 통과"},
    ],
}


class OpenAIDraftsTests(unittest.TestCase):
    def test_calls_openai_and_accepts_only_refs_sent_to_the_model(self):
        payload = {
            "title": "초안 제목",
            **{section: {"text": "출처를 확인한 내용", "refs": ["E01", "E02", "invented"]}
               for section in SECTIONS},
        }
        reply = {"choices": [{"message": {"content": json.dumps(payload)}}]}
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-openai-key"}, clear=True), \
                patch.object(openai_drafts, "urlopen", return_value=BytesIO(json.dumps(reply).encode())) as send:
            result = openai_drafts.generate(EVIDENCE)

        request = send.call_args.args[0]
        sent = json.loads(request.data)
        self.assertEqual(request.full_url, "https://api.openai.com/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer test-openai-key")
        self.assertEqual(sent["model"], "gpt-4.1-mini")
        self.assertIs(sent["store"], False)
        self.assertTrue(sent["response_format"]["json_schema"]["strict"])
        self.assertEqual(result["situation"]["refs"], ["E01"])

    def test_without_openai_key_does_not_use_vercel_identity(self):
        with patch.dict("os.environ", {"VERCEL_OIDC_TOKEN": "test-vercel-token"}, clear=True), \
                patch.object(openai_drafts, "urlopen") as send:
            with self.assertRaisesRegex(DraftError, "OpenAI API 키를 운영 환경에 등록"):
                openai_drafts.generate(EVIDENCE)
        send.assert_not_called()

    def test_openai_quota_error_is_reported_without_provider_details(self):
        error = HTTPError(
            openai_drafts.ENDPOINT, 429, "Too Many Requests", {},
            BytesIO(b'{"error":{"code":"insufficient_quota"}}'),
        )
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-openai-key"}, clear=True), \
                patch.object(openai_drafts, "urlopen", side_effect=error):
            with self.assertRaisesRegex(DraftError, "크레딧 또는 사용 한도"):
                openai_drafts.generate(EVIDENCE)

    def test_exhausted_credits_are_distinguished_from_temporary_rate_limits(self):
        for code, message in (
            ("credit_balance_exhausted", "선불 크레딧 잔액"),
            ("rate_limit_exceeded", "호출 빈도 제한"),
        ):
            with self.subTest(code=code):
                response = BytesIO(json.dumps({"error": {"code": code}}).encode())
                error = HTTPError(openai_drafts.ENDPOINT, 429, "Too Many Requests", {}, response)
                with patch.dict("os.environ", {"OPENAI_API_KEY": "test-openai-key"}, clear=True), \
                        patch.object(openai_drafts, "urlopen", side_effect=error):
                    with self.assertRaisesRegex(DraftError, message):
                        openai_drafts.generate(EVIDENCE)
