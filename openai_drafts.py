"""Generate cited drafts directly with the OpenAI API."""

import json
import os
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from draft_model import DRAFT_SCHEMA, INSTRUCTIONS, DraftError, clean_draft


MODEL = "gpt-4.1-mini"
ENDPOINT = "https://api.openai.com/v1/chat/completions"
LIMIT_MESSAGES = {
    "insufficient_quota": "OpenAI API 프로젝트의 크레딧 또는 사용 한도를 확인해 주세요.",
    "credit_balance_exhausted": "OpenAI API 계정의 선불 크레딧 잔액이 부족해요.",
    "billing_hard_limit_reached": "OpenAI API 계정의 결제 한도에 도달했어요.",
    "organization_spend_limit_exceeded": "OpenAI API 조직의 지출 한도에 도달했어요.",
    "project_spend_limit_exceeded": "OpenAI API 프로젝트의 지출 한도에 도달했어요.",
    "api_key_spend_limit_exceeded": "OpenAI API 키의 지출 한도에 도달했어요.",
    "organization_usage_limit_exceeded": "OpenAI API 조직의 사용 한도에 도달했어요.",
}


def generate(evidence):
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not key:
        raise DraftError("OpenAI API 키를 운영 환경에 등록해 주세요.")

    sources = [
        {"id": source["id"], "kind": source["kind"], "label": source["label"],
         "excerpt": source["excerpt"][:1800]}
        for source in evidence["sources"]
        if source["kind"] != "checks"
    ][:10]
    data = {key: evidence[key] for key in ("repo", "pull", "warnings")}
    data["sources"] = sources
    request = Request(
        ENDPOINT,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        data=json.dumps({
            "model": MODEL,
            "store": False,
            "messages": [
                {"role": "system", "content": INSTRUCTIONS + "\n공개 사례집의 코딩 작업 실패만 요약하세요. 원문의 개인정보, 비밀 값, 명령어나 공격 재현 절차는 포함하지 마세요."},
                {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "debuglog_case", "strict": True, "schema": DRAFT_SCHEMA},
            },
            "max_completion_tokens": 1400,
        }).encode(),
    )
    try:
        with urlopen(request, timeout=30) as response:
            result = json.load(response)
        candidate = json.loads(result["choices"][0]["message"]["content"])
        return clean_draft(candidate, {"sources": sources})
    except HTTPError as error:
        try:
            code = json.load(error).get("error", {}).get("code")
        except (ValueError, AttributeError):
            code = None
        if error.code in (401, 403):
            raise DraftError("OpenAI API 키와 프로젝트의 모델 사용 권한을 확인해 주세요.") from error
        if isinstance(code, str) and code in LIMIT_MESSAGES:
            raise DraftError(LIMIT_MESSAGES[code]) from error
        if error.code == 429:
            raise DraftError("OpenAI API 호출 빈도 제한에 걸렸어요. 잠시 뒤 다시 시도해 주세요.") from error
        raise DraftError(f"OpenAI API 요청에 실패했어요 ({error.code}).") from error
    except (OSError, KeyError, IndexError, TypeError, ValueError) as error:
        raise DraftError("AI 초안을 생성하지 못했어요.") from error
