"""Collect only allowlisted public RSS metadata. Editorial review produces the public case."""

from argparse import ArgumentParser
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
from http.client import HTTPException
from itertools import islice
import json
import re
from time import monotonic
from urllib.parse import urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree import ElementTree

from exploration import SEEDS, reviewed_fields
import launch_timeline
import production_store


SEOUL = timezone(timedelta(hours=9))
MAX_BYTES = 256 * 1024
MAX_URL = 2048
ITEMS_PER_FEED = 10
REQUEST_SECONDS = 5
EXTERNAL_ID = re.compile(r"external-[a-f0-9]{20}")
ATOM = "{http://www.w3.org/2005/Atom}"


@dataclass(frozen=True)
class Feed:
    name: str
    url: str
    host: str
    path_pattern: str
    max_bytes: int = MAX_BYTES
    topic_pattern: str = ""


FEEDS = (
    Feed("요기요 기술블로그", "https://techblog.yogiyo.co.kr/feed", "techblog.yogiyo.co.kr",
         r"/[^/]+-([0-9a-f]{12})"),
    Feed("디프만 블로그", "https://depromeet.medium.com/feed", "depromeet.medium.com",
         r"/[^/]+-([0-9a-f]{12})"),
    Feed("판단의 기록", "https://yjcoding.tistory.com/rss", "yjcoding.tistory.com", r"/([0-9]+)"),
    Feed("Fadongkwon Soft", "https://fadongkwon.com/feed.xml", "fadongkwon.com",
         r"/ko/posts/([a-z0-9-]+)"),
    Feed("오뚝이 개발자", "https://rriver2.tistory.com/rss", "rriver2.tistory.com",
         r"/entry/([^/]+)", max_bytes=2 * 1024 * 1024,
         topic_pattern=r"앱\s*출시|앱스토어|1인\s*앱|Ourday|출시\s*심사|앱\s*홍보"),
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
    feed = next((feed for feed in FEEDS if feed.url == url), None)
    if feed is None:
        raise ValueError("Feed is not on the allowlist")
    request = Request(url, headers={
        "User-Agent": "DebugLog feed reader (+https://github.com/Product-Discovery-Org/debug_log)",
        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml",
        "Accept-Encoding": "identity",
    })
    deadline = monotonic() + REQUEST_SECONDS
    with build_opener(NoRedirect).open(request, timeout=REQUEST_SECONDS) as response:
        content_type = response.headers.get_content_type()
        if content_type not in ("application/rss+xml", "application/atom+xml", "application/xml", "text/xml"):
            raise ValueError("Feed did not return RSS or Atom")
        if response.headers.get("Content-Encoding", "identity").lower() != "identity":
            raise ValueError("Unsupported feed encoding")
        data = bytearray()
        while True:
            if monotonic() >= deadline:
                raise TimeoutError("Feed deadline exceeded")
            chunk = response.read1(min(8192, feed.max_bytes + 1 - len(data)))
            data.extend(chunk)
            if len(data) > feed.max_bytes:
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


def feed_source_keys(urls):
    return {source[0] for url in urls for feed in FEEDS if (source := original(feed, url))}


def candidate_identity(url):
    match = next((source for feed in FEEDS if (source := original(feed, url))), None)
    if match:
        return match
    key = launch_timeline.source_key(url)
    return "external-" + hashlib.sha256(key.encode()).hexdigest()[:20], url


def timeline_urls(steps):
    return {url for step in steps for _, url in step["sources"]}


def seed_urls():
    urls = {item["source"][1] for item in SEEDS}
    urls.update(timeline_urls(step for item in SEEDS for step in item.get("timeline", ())))
    return urls


def seed_keys():
    return feed_source_keys(seed_urls())


def feed_items(feed, data):
    if len(data) > feed.max_bytes:
        raise ValueError("Feed too large")
    xml = data.decode("utf-8-sig")
    if "\x00" in xml or re.search(r"<!\s*(?:DOCTYPE|ENTITY)", xml, re.I):
        raise ValueError("Unsupported XML declaration")
    root = ElementTree.fromstring(xml)
    channel = root.find("channel")
    if root.tag == "rss" and channel is not None:
        items = ((item.findtext("title"), item.findtext("link"),
                  (node.text or "" for node in item.iterfind("category"))) for item in channel.iterfind("item"))
    elif root.tag == ATOM + "feed":
        items = ((entry.findtext(ATOM + "title"),
                  next((link.get("href") for link in entry.iterfind(ATOM + "link")
                        if link.get("rel", "alternate") == "alternate"), None), ())
                 for entry in root.iterfind(ATOM + "entry"))
    else:
        raise ValueError("Not an RSS or Atom feed")
    seen = seed_keys()
    added = 0
    for raw_title, raw_url, topics in islice(items, 30 if feed.topic_pattern else ITEMS_PER_FEED):
        title = " ".join((raw_title or "").split())
        if feed.topic_pattern and not re.search(feed.topic_pattern, " ".join((title, *topics)), re.I):
            continue
        link = original(feed, (raw_url or "").strip())
        if link is None or not title or link[0] in seen:
            continue
        case_id, url = link
        seen.add(case_id)
        yield case_id, url, title[:160]
        added += 1
        if added == ITEMS_PER_FEED:
            break


def initialize():
    production_store.execute(SCHEMA)


def table_exists():
    return bool(production_store.execute(
        "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'external_candidates'"
    ))


def recap_table_exists():
    return bool(production_store.execute(
        "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'external_recap_evidence'"
    ))


def publish_recap(case_id, url, day, record):
    changed = production_store.execute(
        """INSERT INTO external_candidates (id, source_url, source_name, title, found_on,
                                             state, published_case, published_at)
           SELECT ?, ?, ?, ?, ?, 'published', ?, strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
           WHERE NOT EXISTS (SELECT 1 FROM removed_cases WHERE id = ?)
           ON CONFLICT DO UPDATE SET state = 'published', title = excluded.title,
                source_name = excluded.source_name, published_case = excluded.published_case, published_at = excluded.published_at
           WHERE external_candidates.id = excluded.id AND external_candidates.state = 'pending'
           RETURNING id""",
        case_id, url, record["source"][0], record["title"], day,
        json.dumps(record, ensure_ascii=False), case_id,
    )
    return len(changed)


def is_published(case_id):
    return bool(production_store.execute(
        "SELECT 1 FROM external_candidates WHERE id = ? AND state = 'published'", case_id,
    ))


def scan(fetch=fetch_feed):
    """Read each feed at most once; no article requests, retries or inferred claims."""
    for feed in FEEDS:
        try:
            items = list(feed_items(feed, fetch(feed.url)))
        except (OSError, ValueError, HTTPException, ElementTree.ParseError):
            items = None
        yield feed, items


def insert_candidates(candidates, source, day):
    if not candidates:
        return 0
    placeholders = ", ".join("(?, ?, ?, ?, ?)" for _ in candidates)
    inserted = production_store.execute(
        f"""INSERT INTO external_candidates (id, source_url, source_name, title, found_on)
            VALUES {placeholders} ON CONFLICT DO NOTHING RETURNING id""",
        *(field for case_id, url, title in candidates for field in (case_id, url, source, title, day)),
    )
    return len(inserted)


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
    linked = feed_source_keys(linked_timeline_urls())
    for feed, items in scan(fetch):
        if items is None:
            outcome["sources"][feed.name] = "unavailable"
            continue
        outcome["sources"][feed.name] = "ok"
        candidates = [item for item in items if item[0] not in linked]
        outcome["queued"] += insert_candidates(candidates, feed.name, day)
    return outcome


def linked_timeline_urls():
    grouped = launch_timeline.entries_by_case()
    urls = timeline_urls(step for steps in grouped.values() for step in steps)
    stored_sources = launch_timeline.recap_sources_by_case()
    urls.update(url for sources in stored_sources.values() for _, url in sources)
    for record in published_cases(include_removed=True):
        urls.update(timeline_urls(record.get("timeline", ())))
    return urls


def known_candidate_ids():
    return {candidate_identity(url)[0] for url in seed_urls() | linked_timeline_urls()}


def pending_cases():
    if not table_exists():
        return []
    linked = known_candidate_ids()
    # Exclude entries left by the former launch-recap review workflow.
    old_recaps = (
        "AND NOT EXISTS (SELECT 1 FROM external_recap_evidence AS recap WHERE recap.id = candidate.id)"
        if recap_table_exists() else ""
    )
    rows = production_store.execute(
        f"""SELECT id, source_url, source_name, title, found_on
            FROM external_candidates AS candidate
            WHERE state = 'pending' AND id NOT IN (SELECT value FROM json_each(?)) {old_recaps}
            ORDER BY found_on DESC, id LIMIT 100""", json.dumps(sorted(linked)),
    )
    return [
        {"id": case_id, "source": [source, url], "title": title, "foundOn": found_on}
        for case_id, url, source, title, found_on in rows
    ]


def published_cases(include_removed=False):
    if not table_exists():
        return []
    rows = production_store.execute(
        """SELECT published_case FROM external_candidates
           WHERE state = 'published'
           AND (? = 'yes' OR NOT EXISTS (SELECT 1 FROM removed_cases WHERE id = external_candidates.id))
           ORDER BY published_at DESC, id""", "yes" if include_removed else "no",
    )
    return [json.loads(body) for body, in rows]


def checked_story(body):
    if body.get("sourceChecked") is not True:
        raise ValueError("원문을 열어 행동, 결과와 집계 범위를 대조해 주세요.")
    fields = reviewed_fields(body)
    timeline = body.get("timeline")
    if fields["area"] == "launch" and timeline not in (None, []):
        fields["timeline"] = launch_timeline.reviewed_steps(timeline)
    return fields


def publish_project(body):
    fields = checked_story(body)
    if fields["area"] != "launch" or not fields.get("timeline"):
        raise ValueError("출시·홍보 사례의 첫 과정과 원문 링크를 입력해 주세요.")
    label, url = fields["timeline"][0]["sources"][0]
    case_id, stored_url = candidate_identity(url)
    if not table_exists():
        initialize()
    if case_id in known_candidate_ids():
        raise ValueError("이미 사례에 등록된 원문이에요. 기존 사례에 과정을 추가해 주세요.")
    record = {"id": case_id, **fields, "source": [label, url]}
    changed = production_store.execute(
        """INSERT INTO external_candidates (id, source_url, source_name, title, found_on, state, published_case, published_at)
           VALUES (?, ?, ?, ?, ?, 'published', ?, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
           ON CONFLICT DO NOTHING RETURNING id""",
        case_id, stored_url, label, fields["title"], datetime.now(SEOUL).date().isoformat(),
        json.dumps(record, ensure_ascii=False),
    )
    if not changed:
        raise ValueError("대기 목록이나 게시된 사례에 이미 같은 원문이 있어요.")
    return {"id": case_id}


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
        if recap_table_exists() and production_store.execute(
            "SELECT 1 FROM external_recap_evidence WHERE id = ?", case_id,
        ):
            raise ValueError("출시 수기는 수집할 때 공개 목록에 반영돼요.")
        fields = checked_story(body)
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
