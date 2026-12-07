"""Collect Threads permalinks from explicitly registered first-party launch recaps."""

from dataclasses import dataclass
from datetime import datetime
from html.parser import HTMLParser
from http.client import HTTPException
from time import monotonic
from urllib.parse import urlsplit
from urllib.request import Request, build_opener

import external_cases
import launch_timeline
import production_store


@dataclass(frozen=True)
class Project:
    title: str
    account: str
    articles: tuple
    review_note: str
    existing_case: str = ""


PROJECTS = (
    Project(
        "나가는돈", "hiio420.official",
        (("출시 3주 회고", "https://aiweekly.app/blog/ai-app-3weeks-numbers/"),
         ("첫 결제 회고", "https://aiweekly.app/blog/outgo-first-sale/")),
        "처음에는 두 번째 글에서 앱 이름을 공개했고, 이후에는 첫 글로 앱 이름을 옮겼어요. "
        "3주 회고에는 연재 첫 편 조회 1.45만 회, 댓글 32개, 앱스토어 다운로드 3건, 결제 0건이 나와요. "
        "첫 결제 회고의 별도 집계(10월 13~25일)에서는 다운로드 20건과 결제 1건이 기록됐어요. "
        "Threads에서 설치·결제로 얼마나 이어졌는지는 미확인이에요.",
    ),
    Project(
        "VividLife", "berich.korea",
        (("Threads 홍보 2주 기록", "https://tjverse.tistory.com/16"),),
        "앱을 만든 이유와 카드 7장으로 처음 소개하고, 이어지는 글에 15초 영상을 달았어요. "
        "10월 12일에는 앱 화면 영상과 링크를 함께 올렸어요. "
        "수기의 10월 19일 집계에서 팔로워는 98명이었어요. "
        "첫 소개 글 조회 125회, 10월 12일 영상 조회 65회가 공개됐어요. 앱 방문·설치 결과는 미공개예요.",
        existing_case="vividlife-threads",
    ),
)
ARTICLE_URLS = {url for project in PROJECTS for _, url in project.articles}
MAX_BYTES = 768 * 1024
TIMEOUT = 5
MAX_POSTS = 8


def fetch_article(url):
    if url not in ARTICLE_URLS:
        raise ValueError("Article is not registered")
    request = Request(url, headers={
        "User-Agent": "DebugLog recap reader (+https://github.com/Product-Discovery-Org/debug_log)",
        "Accept": "text/html",
        "Accept-Encoding": "identity",
    })
    deadline = monotonic() + TIMEOUT
    with build_opener(external_cases.NoRedirect).open(request, timeout=TIMEOUT) as response:
        if (response.headers.get_content_type() != "text/html"
                or response.headers.get("Content-Encoding", "identity").lower() != "identity"):
            raise ValueError("Expected uncompressed HTML")
        data = bytearray()
        while block := response.read1(16 * 1024):
            data.extend(block)
            if len(data) > MAX_BYTES or monotonic() > deadline:
                raise ValueError("Article exceeded collection limits")
        return data.decode("utf-8", errors="replace")


class PostLinks(HTMLParser):
    def __init__(self, account):
        super().__init__()
        self.account = account.casefold()
        self.posts = {}
        self.anchor = None

    def permalink(self, raw):
        try:
            if urlsplit(raw or "").hostname not in ("www.threads.com", "threads.com", "www.threads.net", "threads.net"):
                return None
            _, url = launch_timeline.source_url(raw)
        except ValueError:
            return None
        if urlsplit(url).path.split("/")[1].casefold() == f"@{self.account}":
            return url
        return None
        return None

    def add(self, url, label):
        if len(self.posts) < MAX_POSTS:
            self.posts.setdefault(launch_timeline.source_key(url), [label, url])

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "a":
            url = self.permalink(fields.get("href"))
            self.anchor = (url, []) if url else None
        elif tag == "blockquote":
            url = self.permalink(fields.get("data-text-post-permalink") or fields.get("cite"))
            if url:
                self.add(url, "Threads 원문")

    def handle_data(self, data):
        if self.anchor:
            self.anchor[1].append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.anchor:
            url, parts = self.anchor
            self.add(url, " ".join("".join(parts).split())[:80] or "Threads 원문")
            self.anchor = None


def read_project(project, fetch):
    links = PostLinks(project.account)
    for _, url in project.articles:
        links.feed(fetch(url))
        links.close()
        links.reset()
        links.anchor = None
    return list(links.posts.values())


def run_daily(fetch=fetch_article, now=None):
    zone = external_cases.SEOUL
    day = (now or datetime.now(zone)).astimezone(zone).date().isoformat()
    run_id = f"launch-recaps:{day}"
    outcome = {"status": "already_run", "queued": 0, "posts": 0}
    if not production_store.execute(
        "INSERT OR IGNORE INTO crawl_runs (day) VALUES (?) RETURNING day", run_id,
    ):
        return outcome

    unavailable = 0
    try:
        external_cases.initialize()
        external_cases.initialize_recaps()
        for project in PROJECTS:
            try:
                posts = read_project(project, fetch)
            except (OSError, ValueError, HTTPException):
                unavailable += 1
                continue
            if len(posts) < 2:
                continue
            case_id, url = external_cases.candidate_identity(project.articles[0][1])
            outcome["queued"] += external_cases.queue_recap(case_id, url, project.title, day, {
                "articles": project.articles, "posts": posts, "note": project.review_note,
                "existingCase": project.existing_case,
            })
            outcome["posts"] += len(posts)
    except production_store.StorageError:
        production_store.execute("DELETE FROM crawl_runs WHERE day = ?", run_id)
        raise

    if unavailable:
        production_store.execute("DELETE FROM crawl_runs WHERE day = ?", run_id)
    outcome["status"] = "unavailable" if unavailable == len(PROJECTS) else "partial" if unavailable else "ok"
    return outcome
