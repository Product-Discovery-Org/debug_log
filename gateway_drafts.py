"""Generate cited drafts through OpenAI or Vercel AI Gateway."""

import json
import os
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from draft_model import DRAFT_SCHEMA, INSTRUCTIONS, DraftError, clean_draft


MODEL = "openai/gpt-4.1-mini"
ENDPOINT = "https://ai-gateway.vercel.sh/v1/chat/completions"


def generate(evidence, oidc_token=None):
    openai_key = os.environ.get("OPENAI_API_KEY")
    token = openai_key or os.environ.get("AI_GATEWAY_API_KEY") or oidc_token or os.environ.get("VERCEL_OIDC_TOKEN")
    endpoint = "https://api.openai.com/v1/chat/completions" if openai_key else ENDPOINT
    model = MODEL.split("/", 1)[1] if openai_key else MODEL
    if not token:
        raise DraftError("AI Gateway 인증을 사용할 수 없어요.")

    sources = [
        {"id": source["id"], "kind": source["kind"], "label": source["label"],
         "excerpt": source["excerpt"][:1800]}
        for source in evidence["sources"]
        if source["kind"] != "checks"
    ][:10]
    data = {key: evidence[key] for key in ("repo", "pull", "warnings")}
    data["sources"] = sources
    request = Request(
        endpoint,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        data=json.dumps({
            "model": model,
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
            code = json.load(error).get("error", {}).get("type")
        except (ValueError, AttributeError):
            code = None
        if code == "customer_verification_required":
            raise DraftError("Vercel AI Gateway 결제 수단 확인이 필요해요.") from error
        provider = "OpenAI" if openai_key else "AI Gateway"
        raise DraftError(f"{provider} 응답 실패 ({error.code})") from error
    except (OSError, KeyError, IndexError, TypeError, ValueError) as error:
        raise DraftError("AI 초안을 생성하지 못했어요.") from error
