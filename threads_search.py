"""Discover public Threads post links using Meta's official keyword search."""

from collections import Counter
from datetime import datetime, timedelta
from http.client import HTTPException
import json
import os
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener

import external_cases
from launch_timeline import source_url
import production_store


ENDPOINT = "https://graph.threads.com/v1.0/keyword_search"
SOURCE = "Threads 공식 검색"
KEYWORDS = ("1인개발", "1인 개발", "앱 출시", "베타 모집")
SEARCH_LIMIT = 15
MAX_PER_KEYWORD = 5
MAX_PER_AUTHOR = 2
MAX_RESPONSE = 128 * 1024


class SearchError(Exception):
    pass


def response_json(response):
    raw = response.read(MAX_RESPONSE + 1)
    if len(raw) > MAX_RESPONSE:
        raise ValueError("Threads response is too large")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("Unexpected Threads response")
    return data


def error_status(http_status, payload):
    error = payload.get("error")
    code = error.get("code") if isinstance(error, dict) else None
    if http_status == 429 or code in (4, 17, 32, 613):
        return "rate_limited"
    if http_status in (401, 403) or code in (10, 102, 190, 200):
        return "auth_required"
    return "unavailable"


def fetch_keyword(keyword, token, since):
    query = urlencode({
        "q": keyword, "search_type": "RECENT", "fields": "permalink", "limit": SEARCH_LIMIT,
        "since": since,
    })
    request = Request(f"{ENDPOINT}?{query}", headers={
        "Authorization": f"Bearer {token}", "Accept": "application/json", "Accept-Encoding": "identity",
    })
    try:
        with build_opener(external_cases.NoRedirect).open(request, timeout=5) as response:
            data = response_json(response)
    except HTTPError as error:
        with error:
            try:
                payload = response_json(error)
            except (OSError, HTTPException, ValueError):
                payload = {}
            raise SearchError(error_status(error.code, payload)) from None
    except (OSError, HTTPException, ValueError):
        raise SearchError("unavailable") from None
    if "error" in data:
        raise SearchError(error_status(200, data))
    if not isinstance(data.get("data"), list):
        raise SearchError("unavailable")
    return data["data"][:SEARCH_LIMIT]


def candidate_links(posts, keyword):
    for post in posts:
        if not isinstance(post, dict):
            continue
        try:
            label, url = source_url(post.get("permalink"))
        except ValueError:
            continue
        if label != "Threads 원문":
            continue
        author = urlsplit(url).path.split("/", 2)[1]
        case_id, _ = external_cases.candidate_identity(url)
        yield case_id, url, author, f"{author} · {keyword}"


def fresh_candidates(results):
    ids = external_cases.known_candidate_ids()
    found_ids = {case_id for group in results for case_id, *_ in group}
    if not found_ids:
        return []
    rows = production_store.execute(
        "SELECT id FROM external_candidates WHERE id IN (SELECT value FROM json_each(?))",
        json.dumps(sorted(found_ids)),
    )
    ids.update(row[0] for row in rows)
    # Keep a busy account or one search term from taking up the whole queue.
    authors = Counter()
    candidates = []
    for group in results:
        added = 0
        for case_id, url, author, title in group:
            if case_id in ids or authors[author.lower()] >= MAX_PER_AUTHOR:
                continue
            candidates.append((case_id, url, title))
            ids.add(case_id)
            authors[author.lower()] += 1
            added += 1
            if added == MAX_PER_KEYWORD:
                break
    return candidates


def run_daily(fetch=fetch_keyword, now=None):
    outcome = {"status": "not_configured", "queued": 0, "queriesSucceeded": 0}
    token = os.environ.get("THREADS_ACCESS_TOKEN", "").strip()
    if not token:
        return outcome
    now = (now or datetime.now(external_cases.SEOUL)).astimezone(external_cases.SEOUL)
    day = now.date().isoformat()
    run_key = f"threads:{day}"
    if not production_store.execute(
        "INSERT OR IGNORE INTO crawl_runs (day) VALUES (?) RETURNING day", run_key,
    ):
        return {**outcome, "status": "already_run"}
    try:
        results = []
        failure = None
        since = int((now - timedelta(days=3)).timestamp())
        for keyword in KEYWORDS:
            try:
                results.append(list(candidate_links(fetch(keyword, token, since), keyword)))
            except SearchError as error:
                failure = error.args[0]
                if failure in ("auth_required", "rate_limited"):
                    break
        if not results:
            production_store.execute("DELETE FROM crawl_runs WHERE day = ?", run_key)
            return {**outcome, "status": failure}
        if not external_cases.table_exists():
            external_cases.initialize()
        queued = external_cases.insert_candidates(fresh_candidates(results), SOURCE, day)
    except production_store.StorageError:
        production_store.execute("DELETE FROM crawl_runs WHERE day = ?", run_key)
        raise
    return {
        "status": "partial" if failure else "ok",
        "queued": queued, "queriesSucceeded": len(results),
    }
