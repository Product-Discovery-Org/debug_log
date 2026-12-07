"""Validate editorial source links and store additions to a project's timeline."""

from datetime import date
import hashlib
import json
import re
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit

from exploration import bounded
import production_store


STAGES = ("development", "launch", "promotion")
MAX_STEPS = 8
MAX_URL = 2048
SCHEMA = """
CREATE TABLE IF NOT EXISTS launch_timeline_steps (
    case_id TEXT NOT NULL,
    step_key TEXT NOT NULL,
    entry TEXT NOT NULL,
    PRIMARY KEY (case_id, step_key)
)
"""

RECAP_SOURCES_SCHEMA = """
CREATE TABLE IF NOT EXISTS launch_recap_sources (
    case_id TEXT NOT NULL,
    source_key TEXT NOT NULL,
    label TEXT NOT NULL,
    url TEXT NOT NULL,
    PRIMARY KEY (case_id, source_key)
)
"""


def source_url(raw):
    url = bounded(raw, "원문 링크", MAX_URL)
    try:
        link = urlsplit(url)
    except ValueError as error:
        raise ValueError("올바른 HTTPS 원문 주소를 입력해 주세요.") from error
    if (link.scheme != "https" or not link.hostname or link.netloc.lower() != link.hostname
            or not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", link.hostname)
            or (link.path in ("", "/") and not link.query) or re.search(r"[\s\\]", url)):
        raise ValueError("프로필 주소 대신 HTTPS 게시물이나 글 주소를 입력해 주세요.")

    host = link.hostname.removeprefix("www.")
    if host in ("threads.com", "threads.net") or host.endswith((".threads.com", ".threads.net")):
        post = re.fullmatch(r"/(@[a-zA-Z0-9_.]+)/post/([a-zA-Z0-9_-]+)/?", unquote(link.path))
        if not post:
            raise ValueError("Threads 게시물의 원문 링크를 입력해 주세요.")
        return ["Threads 원문", f"https://www.threads.com/{post[1]}/post/{post[2]}"]
    if host == "instagram.com" or host.endswith(".instagram.com"):
        post = re.fullmatch(r"/(?:[a-zA-Z0-9_.]+/)?(p|reels?|tv)/([a-zA-Z0-9_-]+)/?", link.path)
        if not post:
            raise ValueError("Instagram 게시물이나 릴스의 원문 링크를 입력해 주세요.")
        kind = "reel" if post[1] == "reels" else post[1]
        label = "Instagram 릴스" if kind == "reel" else "Instagram 원문"
        return [label, f"https://www.instagram.com/{kind}/{post[2]}/"]

    query = urlencode([(key, value) for key, value in parse_qsl(link.query, keep_blank_values=True)
                       if not key.lower().startswith("utm_") and key.lower() not in ("fbclid", "gclid")])
    return [f"웹 원문 · {link.hostname}", urlunsplit(("https", link.hostname, link.path, query, ""))]


def reviewed_step(raw):
    if not isinstance(raw, dict) or raw.get("stage") not in STAGES:
        raise ValueError("개발, 출시, 홍보 중 어떤 단계인지 선택해 주세요.")
    day = bounded(raw.get("date"), "날짜", 10)
    try:
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError
    except ValueError as error:
        raise ValueError("원문에 나온 날짜를 입력해 주세요.") from error
    return {
        "stage": raw["stage"],
        "date": day,
        "title": bounded(raw.get("title"), "단계 제목", 100),
        "detail": bounded(raw.get("detail"), "실제 행동", 600),
        "sources": [source_url(raw.get("url"))],
    }


def source_key(url):
    link = urlsplit(url)
    host = (link.hostname or "").removeprefix("www.")
    if host in ("threads.com", "threads.net", "instagram.com"):
        host = "threads.com" if host == "threads.net" else host
        return f"{host}/{link.path.rstrip('/').rsplit('/', 1)[-1]}"
    return url


def step_key(step):
    key = json.dumps([step["stage"], step["date"], source_key(step["sources"][0][1])])
    return hashlib.sha256(key.encode()).hexdigest()


def chronological(steps):
    def recorded_date(step):
        label = step["date"]
        old = re.match(r"(\d{4})년 (\d{1,2})월 (\d{1,2})", label)
        if old:
            day = f"{int(old[1]):04d}-{int(old[2]):02d}-{int(old[3]):02d}"
            return day, "이전" not in label
        return label, True

    return sorted(steps, key=recorded_date)


def reviewed_steps(raw):
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_STEPS:
        raise ValueError(f"과정을 1~{MAX_STEPS}개 입력해 주세요.")
    steps = [reviewed_step(entry) for entry in raw]
    if len({step_key(step) for step in steps}) != len(steps):
        raise ValueError("같은 날짜와 단계에 원문 링크가 중복돼요.")
    return chronological(steps)


def entries_by_case():
    if not production_store.execute(
        "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'launch_timeline_steps'"
    ):
        return {}
    grouped = {}
    for case_id, entry in production_store.execute(
        "SELECT case_id, entry FROM launch_timeline_steps ORDER BY rowid"
    ):
        grouped.setdefault(case_id, []).append(json.loads(entry))
    return grouped


def save_recap_sources(case_id, sources):
    values = ", ".join("(?, ?, ?, ?)" for _ in sources)
    rows = production_store.execute(
        f"""WITH incoming(case_id, source_key, label, url) AS (VALUES {values})
            INSERT INTO launch_recap_sources (case_id, source_key, label, url)
            SELECT case_id, source_key, label, url FROM incoming
            WHERE NOT EXISTS (SELECT 1 FROM removed_cases WHERE id = incoming.case_id)
            ON CONFLICT DO NOTHING RETURNING source_key""",
        *(part for label, url in sources for part in (case_id, source_key(url), label, url)),
    )
    return len(rows)


def recap_sources_by_case():
    if not production_store.execute(
        "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'launch_recap_sources'"
    ):
        return {}
    grouped = {}
    for case_id, label, url in production_store.execute(
        "SELECT case_id, label, url FROM launch_recap_sources ORDER BY rowid"
    ):
        grouped.setdefault(case_id, []).append([label, url])
    return grouped


def apply_entries(cases):
    additions = entries_by_case()
    recap_sources = recap_sources_by_case()
    records = []
    for item in cases:
        case_id = item["id"]
        if case_id in additions:
            item = {**item, "timeline": chronological([*item.get("timeline", ()), *additions[case_id]])}
        if case_id in recap_sources:
            references = item.get("references", [])
            attached = {
                source_key(url) for _, url in (
                    item["source"], *references,
                    *(source for step in item.get("timeline", ()) for source in step["sources"]),
                )
            }
            new = [[label, url] for label, url in recap_sources[case_id] if source_key(url) not in attached]
            if new:
                item = {**item, "references": [*references, *new]}
        records.append(item)
    return records


def append_step(case, body):
    if body.get("sourceChecked") is not True:
        raise ValueError("이 프로젝트의 원문을 확인해 주세요.")
    step = reviewed_step(body.get("step"))
    key = step_key(step)
    if any(entry.get("stage") and step_key(entry) == key for entry in case.get("timeline", ())):
        raise ValueError("같은 날짜와 단계에 이미 등록한 원문이에요.")
    production_store.execute(SCHEMA)
    inserted = production_store.execute(
        """INSERT INTO launch_timeline_steps (case_id, step_key, entry)
           SELECT ?, ?, ? WHERE NOT EXISTS (SELECT 1 FROM removed_cases WHERE id = ?)
           ON CONFLICT DO NOTHING RETURNING case_id""",
        case["id"], key, json.dumps(step, ensure_ascii=False), case["id"],
    )
    if not inserted:
        raise ValueError("이미 추가된 원문이거나 삭제된 사례예요.")
    return {"id": case["id"]}
