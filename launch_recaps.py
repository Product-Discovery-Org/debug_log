"""Publish explicitly registered first-party launch recaps and their Threads links."""

from dataclasses import dataclass
from datetime import datetime
from html.parser import HTMLParser
from http.client import HTTPException
from time import monotonic
from urllib.parse import urlsplit
from urllib.request import Request, build_opener

from exploration import reviewed_fields
import external_cases
import launch_timeline
import production_store


@dataclass(frozen=True)
class Project:
    title: str
    account: str
    articles: tuple
    existing_case: str = ""
    story: dict | None = None
    steps: tuple = ()


PROJECTS = (
    Project(
        "나가는돈", "hiio420.official",
        (("출시 3주 회고", "https://aiweekly.app/blog/ai-app-3weeks-numbers/"),
         ("첫 결제 회고", "https://aiweekly.app/blog/outgo-first-sale/")),
        story={
            "title": "앱 이름을 두 번째 글에 넣었다가 첫 글로 옮긴 1인 개발자",
            "situation": "1인 앱 스튜디오 하이아이오는 고정지출을 기록하는 iOS 앱 나가는돈을 출시하고, 앱을 만드는 과정을 Threads에 연재했다.",
            "action": "첫 편을 두 게시물로 나눠 두 번째 글에서 앱 이름을 공개했다. 다음 글부터는 첫 글에 앱 이름을 넣고, 앱스토어 부제와 검색어도 수정했다.",
            "result": "연재 첫 편은 1.45만 회 조회와 댓글 32개를 기록했다. 운영자가 공개한 초기 앱스토어 집계는 노출 89회, 다운로드 3건, 결제 0건이었다. 별도 판매 보고서에서는 10월 13~25일 첫 다운로드 20건, 10월 25일(UTC) 첫 결제 1건이 확인됐다.",
            "period": "초기 앱스토어 노출 9월 21일~10월 20일. 별도 판매 보고서 10월 13~25일.",
            "denominator": "Threads 연재 첫 편 1개와 나가는돈의 앱스토어 집계. 두 보고서의 집계 기간은 일부 겹친다.",
            "scope": "운영팀의 공개 회고와 판매 보고서 설명을 바탕으로 정리했다. Threads에서 설치·결제로 얼마나 이어졌는지, 글의 수정이 결과에 어떤 영향을 줬는지는 미확인이다.",
            "metrics": [
                {"kind": "views", "label": "Threads 연재 첫 편", "state": "reported", "value": "1.45만 회"},
                {"kind": "download", "label": "초기 앱스토어 다운로드", "state": "reported", "value": "3건"},
                {"kind": "sales", "label": "초기 앱스토어 결제", "state": "zero"},
                {"kind": "sales", "label": "10월 25일 첫 결제", "state": "reported", "value": "1건"},
                {"kind": "download", "label": "Threads에서 유입된 설치", "state": "unverified"},
            ],
        },
        steps=(
            ("DeiprZhD5iH", "첫 편을 두 게시물로 나누고 두 번째 글에서 앱 이름을 공개했다",
             "앱을 만드는 이야기를 연재로 시작했다. 운영팀 회고에 따르면 두 번째 글까지 본 사람은 첫 글의 약 5분의 1이었다."),
            ("DewUd7sj3t9", "후속 편에서 조회·다운로드 숫자를 공개하고 첫 글에 앱 이름을 넣기 시작했다",
             "조회와 앱스토어 숫자를 공개했다. 운영팀은 연재 첫 글에 앱 이름을 넣고 스토어 부제와 검색어도 고쳤다고 밝혔다."),
        ),
    ),
    Project(
        "VividLife", "berich.korea",
        (("Threads 홍보 2주 기록", "https://tjverse.tistory.com/16"),),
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


def recap_record(project, case_id, posts):
    fields = reviewed_fields({"area": "launch", "category": "solo", "project": project.title, **project.story})
    by_id = {launch_timeline.source_key(url).rsplit("/", 1)[-1]: [label, url] for label, url in posts}
    steps = [
        {"stage": "promotion", "date": "게시일 미확인", "title": title, "detail": detail,
         "sources": [by_id[post_id]]}
        for post_id, title, detail in project.steps if post_id in by_id
    ]
    record = {"id": case_id, **fields, "source": project.articles[0], "references": project.articles[1:]}
    if steps:
        record["timeline"] = steps
    return record


def run_daily(fetch=fetch_article, now=None):
    zone = external_cases.SEOUL
    day = (now or datetime.now(zone)).astimezone(zone).date().isoformat()
    run_id = f"launch-recaps-public:{day}"
    outcome = {"status": "already_run", "published": 0, "linksAdded": 0}
    if not production_store.execute(
        "INSERT OR IGNORE INTO crawl_runs (day) VALUES (?) RETURNING day", run_id,
    ):
        return outcome

    unavailable = 0
    try:
        external_cases.initialize()
        production_store.execute(launch_timeline.RECAP_SOURCES_SCHEMA)
        for project in PROJECTS:
            try:
                posts = read_project(project, fetch)
            except (OSError, ValueError, HTTPException):
                unavailable += 1
                continue
            if not posts:
                continue
            if project.existing_case:
                case_id = project.existing_case
            else:
                case_id, url = external_cases.candidate_identity(project.articles[0][1])
                record = recap_record(project, case_id, posts)
                published = external_cases.publish_recap(case_id, url, day, record)
                outcome["published"] += published
                if not published and not external_cases.is_published(case_id):
                    continue
            outcome["linksAdded"] += launch_timeline.save_recap_sources(case_id, posts)
    except production_store.StorageError:
        production_store.execute("DELETE FROM crawl_runs WHERE day = ?", run_id)
        raise

    if unavailable:
        production_store.execute("DELETE FROM crawl_runs WHERE day = ?", run_id)
    outcome["status"] = "unavailable" if unavailable == len(PROJECTS) else "partial" if unavailable else "ok"
    return outcome
