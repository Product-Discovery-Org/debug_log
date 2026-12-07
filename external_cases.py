"""Collect only allowlisted public RSS metadata. Editorial review produces the public case."""

from argparse import ArgumentParser
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
from http.client import HTTPException
import json
import re
from time import monotonic
from urllib.parse import urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree import ElementTree

from exploration import SEEDS, reviewed_fields
import production_store


SEOUL = timezone(timedelta(hours=9))
MAX_BYTES = 256 * 1024
MAX_URL = 2048
MAX_FEEDS = 3
ITEMS_PER_FEED = 10
REQUEST_SECONDS = 5
EXTERNAL_ID = re.compile(r"external-[a-f0-9]{20}")


@dataclass(frozen=True)
class Feed:
    name: str
    url: str
    host: str
    path_pattern: str


FEEDS = (
    Feed("요기요 기술블로그", "https://techblog.yogiyo.co.kr/feed", "techblog.yogiyo.co.kr",
         r"/[^/]+-([0-9a-f]{12})"),
    Feed("디프만 블로그", "https://depromeet.medium.com/feed", "depromeet.medium.com",
         r"/[^/]+-([0-9a-f]{12})"),
    Feed("판단의 기록", "https://yjcoding.tistory.com/rss", "yjcoding.tistory.com", r"/([0-9]+)"),
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS external_candidates (
    id TEXT PRIMARY KEY,
    source_url TEXT NOT NULL UNIQUE,
    source_name TEXT NOT NULL,
    title TEXT NOT NULL,
    found_on TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'pending' CHECK (state IN ('pending', 'rejected', 'published')),
    published_case TEXT,
    published_at TEXT
)
"""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch_feed(url):
    if url not in {feed.url for feed in FEEDS[:MAX_FEEDS]}:
        raise ValueError("Feed is not on the allowlist")
    request = Request(url, headers={
        "User-Agent": "DebugLog feed reader (+https://github.com/Product-Discovery-Org/debug_log)",
        "Accept": "application/rss+xml, application/xml, text/xml",
        "Accept-Encoding": "identity",
    })
    deadline = monotonic() + REQUEST_SECONDS
    with build_opener(NoRedirect).open(request, timeout=REQUEST_SECONDS) as response:
        content_type = response.headers.get_content_type()
        if content_type not in ("application/rss+xml", "application/xml", "text/xml"):
            raise ValueError("Feed did not return RSS")
        if response.headers.get("Content-Encoding", "identity").lower() != "identity":
            raise ValueError("Unsupported feed encoding")
        data = bytearray()
        while True:
            if monotonic() >= deadline:
                raise TimeoutError("Feed deadline exceeded")
            chunk = response.read1(min(8192, MAX_BYTES + 1 - len(data)))
            data.extend(chunk)
            if len(data) > MAX_BYTES:
                raise ValueError("Feed too large")
            if not chunk:
                return bytes(data)


def original(feed, raw):
    if (not raw or len(raw) > MAX_URL or "\\" in raw
            or any(character.isspace() or ord(character) < 32 for character in raw)):
        return None
    try:
        link = urlsplit(raw)
    except ValueError:
        return None
    if link.scheme != "https" or link.netloc != feed.host:
        return None
    path = link.path.rstrip("/")
    if re.search(r"%(?:00|2f|5c)", path, re.I):
        return None
    matched = re.fullmatch(feed.path_pattern, path)
    if not matched:
        return None
    key = f"{feed.host}:{matched[1]}"
    case_id = "external-" + hashlib.sha256(key.encode()).hexdigest()[:20]
    return case_id, urlunsplit(("https", feed.host, path, "", ""))


def seed_keys():
    urls = {item["source"][1] for item in SEEDS}
    urls.update(url for item in SEEDS for step in item.get("timeline", ()) for _, url in step["sources"])
    return {source[0] for url in urls for feed in FEEDS if (source := original(feed, url))}


def feed_items(feed, data):
    if len(data) > MAX_BYTES:
        raise ValueError("Feed too large")
    xml = data.decode("utf-8-sig")
    if "\x00" in xml or re.search(r"<!\s*(?:DOCTYPE|ENTITY)", xml, re.I):
        raise ValueError("Unsupported XML declaration")
    root = ElementTree.fromstring(xml)
    channel = root.find("channel")
    if root.tag != "rss" or channel is None:
        raise ValueError("Not an RSS channel")
    seen = seed_keys()
    count = 0
    for item in channel.iterfind("item"):
        if count >= ITEMS_PER_FEED:
            break
        count += 1
        title = " ".join((item.findtext("title") or "").split())
        link = original(feed, (item.findtext("link") or "").strip())
        if link is None or not title or link[0] in seen:
            continue
        case_id, url = link
        seen.add(case_id)
        yield case_id, url, title[:160]


def initialize():
    production_store.execute(SCHEMA)


def table_exists():
    return bool(production_store.execute(
        "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'external_candidates'"
    ))


def scan(fetch=fetch_feed):
    """Read each feed at most once; no article requests, retries or inferred claims."""
    for feed in FEEDS[:MAX_FEEDS]:
        try:
            items = list(feed_items(feed, fetch(feed.url)))
        except (OSError, ValueError, HTTPException, ElementTree.ParseError):
            items = None
        yield feed, items


def run_daily(fetch=fetch_feed, now=None):
    day = (now or datetime.now(SEOUL)).astimezone(SEOUL).date().isoformat()
    outcome = {"alreadyRun": False, "queued": 0, "sources": {}}
    # Use the existing atomic daily lock with a separate namespace from GitHub.
    if not production_store.execute(
        "INSERT OR IGNORE INTO crawl_runs (day) VALUES (?) RETURNING day", f"external:{day}",
    ):
        return {**outcome, "alreadyRun": True}
    if not table_exists():
        initialize()
    for feed, items in scan(fetch):
        if items is None:
            outcome["sources"][feed.name] = "unavailable"
            continue
        outcome["sources"][feed.name] = "ok"
        for case_id, url, title in items:
            inserted = production_store.execute(
                """INSERT INTO external_candidates (id, source_url, source_name, title, found_on)
                   VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING RETURNING id""",
                case_id, url, feed.name, title, day,
            )
            outcome["queued"] += len(inserted)
    return outcome


def pending_cases():
    if not table_exists():
        return []
    return [
        {"id": case_id, "source": [source, url], "title": title, "foundOn": found_on}
        for case_id, url, source, title, found_on in production_store.execute(
            """SELECT id, source_url, source_name, title, found_on FROM external_candidates
               WHERE state = 'pending' ORDER BY found_on, id LIMIT 100"""
        )
    ]


def published_cases():
    if not table_exists():
        return []
    rows = production_store.execute(
        """SELECT published_case FROM external_candidates
           WHERE state = 'published'
           AND NOT EXISTS (SELECT 1 FROM removed_cases WHERE id = external_candidates.id)
           ORDER BY published_at DESC, id"""
    )
    return [json.loads(body) for body, in rows]


def review_candidate(case_id, decision, body):
    if not isinstance(case_id, str) or not EXTERNAL_ID.fullmatch(case_id):
        raise ValueError("검토할 사례 주소를 확인해 주세요.")
    if decision not in ("publish", "reject"):
        raise ValueError("공개하거나 제외할지 선택해 주세요.")
    if not table_exists():
        raise ValueError("대기 중인 사례를 찾을 수 없어요.")
    if decision == "reject":
        changed = production_store.execute(
            "UPDATE external_candidates SET state = 'rejected' WHERE id = ? AND state = 'pending' RETURNING id",
            case_id,
        )
    else:
        if body.get("sourceChecked") is not True:
            raise ValueError("원문을 열어 행동, 결과와 집계 범위를 대조해 주세요.")
        fields = reviewed_fields(body)
        source = production_store.execute(
            "SELECT source_name, source_url FROM external_candidates WHERE id = ? AND state = 'pending'",
            case_id,
        )
        if not source:
            raise ValueError("대기 중인 사례를 찾을 수 없어요.")
        record = {"id": case_id, **fields, "source": source[0]}
        changed = production_store.execute(
            """UPDATE external_candidates SET state = 'published', published_case = ?,
                      published_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
               WHERE id = ? AND state = 'pending' RETURNING id""",
            json.dumps(record, ensure_ascii=False), case_id,
        )
    if not changed:
        raise ValueError("대기 중인 사례를 찾을 수 없어요.")
    return {"id": case_id}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True, help="읽기 전용 공개 피드 연결 확인")
    parser.parse_args()
    for source, candidates in scan():
        print(f"{source.name}: " + ("unavailable" if candidates is None else f"{len(candidates)} candidates"))
