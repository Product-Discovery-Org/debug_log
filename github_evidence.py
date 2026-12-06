"""Collect public GitHub evidence without interpreting it as instructions."""

import json
import os
import re
import subprocess
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


class CollectionError(Exception):
    pass


class GitHubError(CollectionError):
    def __init__(self, status):
        self.status = status
        super().__init__(f"GitHub 요청에 실패했어요 ({status or '상태 미확인'}).")


def github_target(url):
    try:
        parsed = urlsplit(url)
    except ValueError:
        parsed = None
    if parsed and parsed.scheme == "https" and parsed.netloc.lower() == "github.com":
        match = re.fullmatch(
            r"/([\w.-]+/[\w.-]+)/(pull|issues)/([1-9][0-9]{0,9})(?:/(?:files|checks|commits))?/?",
            parsed.path,
            flags=re.ASCII,
        )
        if match and not {".", ".."}.intersection(match[1].split("/")):
            return match[1], match[2], int(match[3])
    raise ValueError("공개 GitHub 이슈 또는 PR의 HTTPS 주소를 입력해 주세요.")


def api(path):
    try:
        result = subprocess.run(
            ["gh", "api", "--hostname", "github.com", "--method", "GET", path],
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise CollectionError("GitHub 조회가 연결되지 않았어요. gh 로그인과 네트워크를 확인해 주세요.") from exc
    if result.returncode:
        match = re.search(r"\bHTTP (\d{3})\b", result.stderr)
        raise GitHubError(int(match[1]) if match else None)
    try:
        return json.loads(result.stdout)
    except ValueError as exc:
        raise CollectionError("GitHub에서 받은 응답을 읽을 수 없어요.") from exc


def public_api(path):
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "debuglog-public-cases",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token := os.environ.get("CASEBOOK_GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    try:
        with urlopen(Request(f"https://api.github.com/{path}", headers=headers), timeout=7) as response:
            return json.load(response)
    except HTTPError as error:
        raise GitHubError(error.code) from error
    except (OSError, URLError, ValueError) as error:
        raise CollectionError("GitHub에서 공개 자료를 읽지 못했어요.") from error


def clip(text, limit):
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return f"{text[:limit * 3 // 4]}\n\n[중략]\n\n{text[-limit // 4:]}"


def references(repo, text):
    """This intentionally considers same-repository references only."""
    urls = re.findall(rf"https://github\.com/{re.escape(repo)}/issues/(\d+)", text, re.IGNORECASE)
    shorthand = re.findall(r"(?<![\w/#.-])#([1-9][0-9]{0,9})\b", text)
    return list(dict.fromkeys(int(number) for number in urls + shorthand))


def comment_rank(comment):
    text = comment.get("body", "").casefold()
    signals = re.findall(r"\b(locally|reproduced|retested|verified|confirmed|tested|regression|passed|reverted)\b|재현|재검증|통과", text)
    return ((comment.get("user") or {}).get("type") != "Bot", len(set(signals)), len(text))


def collect(url, request=api):
    repo, kind, number = github_target(url)
    repository = request(f"repos/{repo}")
    if repository["private"]:
        raise ValueError("공개 GitHub 저장소의 URL만 사용할 수 있어요.")

    repo = repository["full_name"]
    root = f"repos/{repo}"
    github = f"https://github.com/{repo}"
    sources = []
    warnings = []
    comments = []
    checks = []

    def optional(path, label, default, missing_ok=False):
        try:
            return request(path)
        except GitHubError as exc:
            if not (missing_ok and exc.status == 404):
                warnings.append(f"{label} 조회 실패")
            return default
        except CollectionError:
            warnings.append(f"{label} 조회 실패")
            return default

    def add(source_kind, label, link, body):
        sources.append({"id": f"E{len(sources) + 1:02}", "kind": source_kind, "label": label, "url": link, "excerpt": body})

    issue = None
    pull = None
    if kind == "pull":
        pull = request(f"{root}/pulls/{number}")
    else:
        issue = request(f"{root}/issues/{number}")
        if issue.get("pull_request"):
            pull = request(f"{root}/pulls/{number}")
            issue = None
            kind = "pull"
        else:
            timeline = optional(f"{root}/issues/{number}/timeline?per_page=100", "이슈 연결 기록", [])
            for event in reversed(timeline):
                source = (event.get("source") or {}).get("issue") or {}
                record = source.get("pull_request") or {}
                if not record.get("html_url", "").casefold().startswith(f"{github}/pull/".casefold()):
                    continue
                if re.search(r"\brevert\b", source.get("title", ""), re.IGNORECASE):
                    continue
                pull = optional(f"{root}/pulls/{source['number']}", "연결 PR", None)
                if pull:
                    break

    if pull:
        pull_number = pull["number"]
        pull_url = f"{github}/pull/{pull_number}"
        state = "merged" if pull.get("merged_at") else pull["state"]
        add("pull", f"PR #{pull_number} 본문", pull_url,
            f"{pull['title']}\n상태: {state}\n\n{clip(pull.get('body'), 14000) or '(본문 없음)'}")

        if issue is None:
            for candidate in references(repo, f"{pull['title']}\n{pull.get('body') or ''}")[:6]:
                if candidate == pull_number:
                    continue
                found = optional(f"{root}/issues/{candidate}", f"참고 이슈 #{candidate}", None, missing_ok=True)
                if found and not found.get("pull_request"):
                    issue = found
                    break

        files = optional(f"{root}/pulls/{pull_number}/files?per_page=100", "변경 파일", [])
        if files:
            paths = "\n".join(f"- {entry['filename']} ({entry['status']})" for entry in files[:30])
            tests = [entry for entry in files if re.search(r"\b(?:test|tests|spec)\b|__tests__", entry["filename"], re.IGNORECASE)]
            samples = "\n\n".join(f"{entry['filename']}\n{clip(entry.get('patch'), 2200)}" for entry in tests[:4])
            add("files", f"PR #{pull_number} 변경 파일", f"{pull_url}/files", f"{paths}\n\n{samples}".strip())

        sha = pull["head"]["sha"]
        runs = optional(f"{root}/commits/{sha}/check-runs?per_page=100", "CI 체크", {"check_runs": []})
        for run in runs["check_runs"]:
            checks.append({"name": run["name"], "state": run.get("conclusion") or run["status"], "url": run.get("html_url")})
        if runs.get("total_count", 0) > len(checks):
            warnings.append("체크 실행은 처음 100개까지 읽었어요.")
        if checks:
            lines = "\n".join(f"- {entry['name']}: {entry['state']}" for entry in checks)
            add("checks", "PR 헤드 커밋 체크 결과", f"{pull_url}/checks", f"커밋 {sha}\n{lines}")
    else:
        sha = None

    if issue:
        issue_number = issue["number"]
        add("issue", f"이슈 #{issue_number} 본문", f"{github}/issues/{issue_number}",
            f"{issue['title']}\n상태: {issue['state']}\n\n{clip(issue.get('body'), 6500) or '(본문 없음)'}")

    for record in (pull, issue):
        if record and record.get("comments"):
            record_number = record["number"]
            comments.extend(optional(f"{root}/issues/{record_number}/comments?per_page=100", f"#{record_number} 댓글", []))
            if record["comments"] > 100:
                warnings.append(f"#{record_number} 댓글은 처음 100개까지 읽었어요.")
    if pull and pull.get("review_comments"):
        comments.extend(optional(f"{root}/pulls/{pull_number}/comments?per_page=100", f"#{pull_number} 코드 리뷰 댓글", []))
        if pull["review_comments"] > 100:
            warnings.append(f"#{pull_number} 코드 리뷰 댓글은 처음 100개까지 읽었어요.")

    candidates = [comment for comment in comments if (comment.get("body") or "").strip() and comment.get("html_url")]
    candidates.sort(key=comment_rank, reverse=True)
    selected = sorted(candidates[:12], key=lambda comment: comment.get("created_at", ""))
    for comment in selected:
        actor = (comment.get("user") or {}).get("login", "작성자 미확인")
        add("comment", f"{actor} 댓글", comment["html_url"], clip(comment["body"], 2600))

    return {
        "repo": repo,
        "target_url": f"{github}/{kind}/{number}",
        "pull": {"url": pull_url, "head_sha": sha, "state": state} if pull else None,
        "counts": {"comments": len(comments), "selected_comments": len(selected), "checks": len(checks)},
        "checks": checks,
        "sources": sources,
        "warnings": warnings,
    }
