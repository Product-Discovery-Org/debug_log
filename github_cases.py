"""Discover GitHub records, protect the daily quota, and publish cases with usable citations."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
from urllib.parse import urlencode, urlsplit

from draft_model import DraftError, SECTIONS
from openai_drafts import generate
from github_evidence import CollectionError, collect, github_target, public_api
from production_store import execute


SEOUL = timezone(timedelta(hours=9))
DAILY_LIMIT = 5
REPOSITORIES = (
    "Yeachan-Heo/oh-my-codex", "code-yeongyu/oh-my-openagent", "first-fluke/oh-my-agent",
    "anomalyco/opencode", "obra/superpowers",
)
SEED_IDS = {
    "yeachan-heo/oh-my-codex#298", "yeachan-heo/oh-my-codex#351",
    "code-yeongyu/oh-my-openagent#5297", "code-yeongyu/oh-my-openagent#5316",
    "code-yeongyu/oh-my-openagent#5359", "code-yeongyu/oh-my-openagent#5361",
    "code-yeongyu/oh-my-openagent#5578", "first-fluke/oh-my-agent#1104",
}
EXCLUDE = re.compile(r"\b(?:security|vulnerabilit(?:y|ies)|exploit|cve|cwe|injection|xss|ssrf|rce|bypass|npm audit)\b|취약점|공격 재현", re.I)
BUG = re.compile(r"\b(?:fix|bug|regression|wrong|fails?|broken|incorrect|hang|crash)\b|실패|오류|수정", re.I)


def candidates(day):
    since = (day - timedelta(days=14)).isoformat()
    scope = " ".join(f"repo:{repo}" for repo in REPOSITORIES)
    streams = [
        public_api(f"search/issues?{urlencode({'q': f'is:public {kind} updated:>={since} {scope}', 'sort': 'updated', 'per_page': 30})}")["items"]
        for kind in ("is:pr is:merged", "is:issue is:open")
    ]
    allow = {repo.casefold() for repo in REPOSITORIES}
    # Alternate between fixes and open issues when there are eligible results in both groups.
    for index in range(max(map(len, streams), default=0)):
        for stream in streams:
            if index >= len(stream):
                continue
            item = stream[index]
            title = item.get("title", "")
            labels = " ".join(label["name"] for label in item.get("labels", []))
            if (
                not item.get("body") or EXCLUDE.search(f"{title} {labels}")
                or not (BUG.search(f"{title} {labels}") or "type: bug" in labels.lower())
            ):
                continue
            repo, kind, number = github_target(item["html_url"])
            key = f"{repo.casefold()}#{number}"
            if repo.casefold() in allow and key not in SEED_IDS:
                yield key, repo, f"https://github.com/{repo}/{kind}/{number}"


def safe_source(link, repo):
    parsed = urlsplit(link)
    return (
        parsed.scheme == "https" and parsed.netloc == "github.com"
        and parsed.path.casefold().startswith(f"/{repo}/".casefold())
        and not any(character.isspace() for character in link)
    )


def draft_candidate(case_id, repo, url):
    evidence = None
    try:
        evidence = collect(url, request=public_api)
        evidence["sources"] = [
            source for source in evidence["sources"] if safe_source(source["url"], repo)
        ]
        if not any(source["kind"] in ("issue", "pull") for source in evidence["sources"]):
            raise DraftError("출처로 사용할 이슈나 PR 본문을 찾지 못했어요.")
    except (CollectionError, DraftError, ValueError) as error:
        fail(case_id, error)
        return False
    return generate_saved(case_id, evidence, repo, url)


def fail(case_id, error, evidence=None):
    execute("UPDATE github_drafts SET state = 'failed', error = ?, evidence = ? WHERE id = ?",
            str(error), json.dumps(evidence, ensure_ascii=False) if evidence else None, case_id)


def generate_saved(case_id, evidence, repo, url):
    saved = json.dumps(evidence, ensure_ascii=False)
    execute("UPDATE github_drafts SET evidence = ? WHERE id = ?", saved, case_id)
    try:
        draft = generate(evidence)
    except DraftError as error:
        fail(case_id, error, evidence)
        return False
    return publish_draft(case_id, repo, url, saved, draft, "collecting") == "published"


def run_daily():
    day = datetime.now(SEOUL).date()
    stamp = day.isoformat()
    if execute("SELECT day FROM crawl_runs WHERE day = ?", stamp):
        return {"alreadyRun": True, "collected": 0, "published": 0, "failed": 0}
    shortlist = list(candidates(day))
    # Only the request that inserts today's key can reserve records and call the LLM.
    if not execute("INSERT OR IGNORE INTO crawl_runs (day) VALUES (?) RETURNING day", stamp):
        return {"alreadyRun": True, "collected": 0, "published": 0, "failed": 0}

    work = []
    for key, repo, url in shortlist:
        case_id = "github-" + hashlib.sha256(key.encode()).hexdigest()[:20]
        inserted = execute(
            """INSERT OR IGNORE INTO github_drafts (id, source_url, repo, day, state)
               VALUES (?, ?, ?, ?, 'collecting') RETURNING id""",
            case_id, url, repo, stamp,
        )
        if inserted:
            work.append((case_id, repo, url))
        if len(work) == DAILY_LIMIT:
            break

    if not work:
        return {"collected": 0, "published": 0, "failed": 0}
    with ThreadPoolExecutor(max_workers=min(3, len(work))) as pool:
        published = sum(pool.map(lambda item: draft_candidate(*item), work))
    return {"collected": len(work), "published": published, "failed": len(work) - published}


def case_from_draft(record, body):
    status = body.get("status")
    title = body.get("title")
    sections = body.get("sections")
    if (status not in ("verified", "unverified", "open") or not isinstance(title, str)
            or not 0 < len(title.strip()) <= 100 or not isinstance(sections, dict)):
        raise ValueError("제목과 해결 상태를 확인해 주세요.")
    evidence = record["evidence"]
    source_by_id = {source["id"]: source for source in evidence["sources"]}
    content, links = {}, {}
    for section in SECTIONS:
        entry = sections.get(section)
        if not isinstance(entry, dict):
            raise ValueError("초안의 모든 항목을 확인해 주세요.")
        value, refs = entry.get("text"), entry.get("refs")
        limit = 100 if section == "card_summary" else 1200
        if (
            not isinstance(value, str) or not 0 < len(value.strip()) <= limit
            or not isinstance(refs, list) or not all(isinstance(ref, str) and ref in source_by_id for ref in refs)
        ):
            raise ValueError("본문 길이와 선택한 출처를 확인해 주세요.")
        content[section] = value.strip()
        links[section] = [
            [source_by_id[ref]["label"], source_by_id[ref]["url"]]
            for ref in dict.fromkeys(refs)
        ]

    if not links["situation"]:
        raise ValueError("발생한 상황에는 원문 근거를 하나 이상 골라 주세요.")
    if status in ("verified", "unverified") and not links["change"]:
        raise ValueError("수정 내용의 출처를 하나 이상 골라 주세요.")
    if status == "verified" and not any(
        source_by_id[ref]["kind"] != "checks" for ref in sections["verified"]["refs"]
    ):
        raise ValueError("해결 완료로 공개하려면 실제 확인 범위를 뒷받침하는 출처를 골라 주세요.")

    return {
        "id": record["id"], "project": record["repo"], "status": status,
        "title": title.strip(), "cardSummary": content["card_summary"],
        "situation": content["situation"], "fix": content["change"], "verification": content["verified"],
        "limit": content["remaining"], "evidence": content["verified"],
        "keywords": " ".join(content.values()), "sourcesBySection": links,
        "contextSources": [["원본 GitHub 기록", record["url"]]],
    }


def publish_draft(case_id, repo, url, saved_evidence, draft, expected_state):
    evidence = json.loads(saved_evidence)
    record = {"id": case_id, "repo": repo, "url": url, "evidence": evidence}
    saved_draft = json.dumps(draft, ensure_ascii=False)
    status = "unverified" if (evidence.get("pull") or {}).get("state") == "merged" and draft.get("change", {}).get("refs") else "open"
    try:
        if EXCLUDE.search(draft.get("title", "")):
            raise ValueError("자동 게시 범위에서 제외된 주제예요.")
        if not safe_source(url, repo):
            raise ValueError("공개 GitHub 원본 주소를 확인하지 못했어요.")
        original_ids = {source["id"] for source in evidence["sources"] if source["kind"] in ("issue", "pull")}
        if not original_ids.intersection(draft.get("situation", {}).get("refs", [])):
            raise ValueError("발생한 상황을 뒷받침할 이슈 또는 PR 본문 출처가 없어요.")
        item = case_from_draft(record, {"title": draft.get("title"), "status": status, "sections": draft})
        if not all(safe_source(link, repo) for links in item["sourcesBySection"].values() for _, link in links):
            raise ValueError("자동 게시에서 쓸 수 없는 출처가 포함돼 있어요.")
    except (TypeError, ValueError) as error:
        changed = execute(
            """UPDATE github_drafts SET state = 'rejected', draft = ?, error = ?
               WHERE id = ? AND state = ? AND evidence = ? RETURNING id""",
            saved_draft, str(error), case_id, expected_state, saved_evidence,
        )
        return "rejected" if changed else "unchanged"

    changed = execute(
        """UPDATE github_drafts SET state = 'published', draft = ?, published_case = ?,
           error = NULL, published_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
           WHERE id = ? AND state = ? AND evidence = ? RETURNING id""",
        saved_draft, json.dumps(item, ensure_ascii=False), case_id, expected_state, saved_evidence,
    )
    return "published" if changed else "unchanged"


def published_cases():
    return [json.loads(row[0]) for row in execute("""
        SELECT published_case FROM github_drafts
        WHERE state = 'published'
          AND NOT EXISTS (SELECT 1 FROM removed_cases WHERE id = github_drafts.id)
        ORDER BY published_at DESC, id DESC
    """)]
