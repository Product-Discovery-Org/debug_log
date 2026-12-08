"""Read-only smoke on a deployed URL, or full browser workflow with temporary SQLite."""

from argparse import ArgumentParser
from contextlib import contextmanager, ExitStack
from datetime import datetime
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
from threading import Lock, Thread
from urllib.parse import urlsplit
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api import community_endpoint, crawl, review
import analytics_report
import external_cases
import github_cases
import launch_recaps
import production_store
import threads_search
from test_external_cases import rss, URL


TOKEN = "browser-fixture-only"


class Fixture(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def route(self, method):
        path = urlsplit(self.path).path
        api = review.handler if path == "/api/review" else (
            crawl.handler if path == "/api/crawl" else (
                community_endpoint.handler if path.startswith("/api/community/") else None
            )
        )
        if api:
            target = object.__new__(api)
            target.__dict__.update(self.__dict__)
            # Vercel terminates HTTPS. Only this loopback fixture translates its HTTP origin.
            local_origins = self.headers.get_all("Origin") or []
            if local_origins == [f"http://{self.headers.get('Host')}"]:
                self.headers.replace_header("Origin", f"https://{self.headers.get('Host')}")
            getattr(target, method)()
        elif method == "do_GET":
            super().do_GET()
        else:
            self.send_error(405)

    def do_GET(self):
        self.route("do_GET")

    def do_POST(self):
        self.route("do_POST")


@contextmanager
def local_fixture():
    with ExitStack() as cleanup:
        db = sqlite3.connect(":memory:", check_same_thread=False)
        cleanup.callback(db.close)
        db.executescript((ROOT / "schema.sql").read_text())
        lock = Lock()

        def execute(query, *params):
            with lock, db:
                return db.execute(query, params).fetchall()

        for module in (production_store, github_cases):
            cleanup.enter_context(patch.object(module, "execute", execute))
        cleanup.enter_context(patch.dict(os.environ, {
            "DEBUGLOG_REVIEW_TOKEN": TOKEN, "CRON_SECRET": TOKEN, "THREADS_ACCESS_TOKEN": "",
        }))
        cleanup.enter_context(patch.object(github_cases, "candidates", return_value=[]))
        fake_feed = lambda url: rss(("검토 대기 출시 기록", URL)) if url == external_cases.FEEDS[0].url else rss()
        cleanup.enter_context(patch.object(crawl, "run_external", lambda: external_cases.run_daily(
            fake_feed, now=datetime(2026, 12, 7, 9, tzinfo=external_cases.SEOUL),
        )))
        def collect_threads():
            return threads_search.run_daily(
                lambda *_: [{"permalink": "https://www.threads.com/@tiny.maker/post/test"}],
                now=datetime(2026, 12, 7, 9, tzinfo=external_cases.SEOUL),
            )
        def collect_recaps():
            def fixture_recap(url):
                if "aiweekly.app" in url:
                    return (
                        '<a href="https://threads.net/@hiio420.official/post/DeiprZhD5iH">첫 소개</a>'
                        '<a href="https://threads.net/@hiio420.official/post/DewUd7sj3t9">후속 글</a>'
                    )
                return (
                    '<a href="https://threads.net/@berich.korea/post/DePIrymkrBn">첫 카드</a>'
                    '<a href="https://threads.net/@berich.korea/post/DePNSjDAQyf">후속 영상</a>'
                )

            return launch_recaps.run_daily(
                fixture_recap, now=datetime(2026, 12, 7, 9, tzinfo=external_cases.SEOUL),
            )

        for module in (crawl, review):
            cleanup.enter_context(patch.object(module, "run_threads", collect_threads))
            cleanup.enter_context(patch.object(module, "run_recaps", collect_recaps))
        server = cleanup.enter_context(ThreadingHTTPServer(("127.0.0.1", 0), partial(Fixture, directory=ROOT)))
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        cleanup.callback(thread.join)
        cleanup.callback(server.shutdown)
        yield f"http://127.0.0.1:{server.server_port}"


def explore(page, base):
    page.goto(base + "/")
    nav = page.get_by_role("navigation", name="탐색 영역")
    expect(nav.get_by_role("link", name="홍보", exact=True)).to_have_attribute("aria-current", "page")
    expect(page.get_by_role("heading", name=re.compile("혼자 만든 서비스"))).to_be_visible()
    expect(page.locator("#area-image")).to_have_attribute("src", "images/promotion-hero.jpg")
    expect(page.locator("#area-image")).to_have_js_property("complete", True)
    expect(page.locator("#area-image")).to_have_js_property("naturalWidth", 1672)
    expect(page.get_by_role("button", name="홍보 사례 보기")).to_have_count(0)
    filters = page.locator("#source-filters").get_by_role("button")
    expect(filters).to_have_text(["전체", "수집 사례", "직접 등록한 사례"])
    nav.get_by_role("link", name="AI 에이전트").click()
    expect(page).to_have_url(base + "/#ai")
    expect(nav.get_by_role("link", name="AI 에이전트")).to_have_attribute("aria-current", "page")
    expect(page.locator("#hero-search #search-form")).to_be_visible()
    expect(filters).to_have_text(["전체 사례", "개인 사례", "공개 사례"])
    expect(page.locator("#area-image")).to_have_attribute("src", "images/agent-hero.jpg")
    expect(page.get_by_role("heading", name="운영자 테스트 결제가 고객 판매로 집계됐다")).to_be_visible()
    page.locator("#category").select_option("marketing")
    expect(page.locator("#result-count")).to_have_text("2건")
    page.get_by_role("link", name=re.compile("운영자 테스트 결제가")).click()
    expect(page.locator("#case-title")).to_be_focused()
    expect(page.locator("#detail").get_by_text("0건", exact=True)).to_be_visible()
    expect(page.locator("#detail").get_by_text("미실행", exact=True)).to_be_visible()
    expect(page.locator("#detail").get_by_text("집계 대상·모수", exact=True)).to_be_visible()
    expect(page.get_by_role("link", name=re.compile("Automaton 운영 실험 회고"))).to_have_attribute(
        "href", "https://automatonagency.com/insights/autonomous-agent-revenue-experiment-teardown",
    )
    page.get_by_role("link", name="사례 목록으로").click()
    expect(page.locator("#category")).to_have_value("marketing")

    nav.get_by_role("link", name="홍보", exact=True).click()
    expect(page).to_have_url(base + "/#launch")
    expect(page.locator("#result-count")).to_have_text(re.compile(r"^(?:[5-9]|\d{2,})건$"))
    expect(page.locator("#case-list").get_by_text("숏폼 5개", exact=False)).to_have_count(0)
    expect(page.locator("#explore-hero #search-form")).to_be_visible()
    prompts = page.locator("#explore-hero #quick-search")
    comment_prompt = prompts.get_by_role("button", name="댓글이 안 달려요", exact=True)
    comment_prompt.click()
    expect(page.locator("#query")).to_have_value("댓글이 안 달려요")
    expect(page.get_by_role("heading", name="추천 사례", exact=True)).to_be_visible()
    expect(page.locator("#results-title")).to_be_focused()
    expect(comment_prompt).to_have_attribute("aria-pressed", "true")
    first_result = page.locator("#case-list .launch-card").first
    expect(first_result.locator(".case-source")).to_have_text("영업손자병법")
    expect(first_result.locator(".launch-match-reason")).to_contain_text("답글 0개가 확인된 글")
    prompts.get_by_role("button", name="팔로워가 적어요", exact=True).click()
    expect(page.locator("#case-list .case-card").filter(has_text="VividLife")
           .locator(".launch-match-reason")).to_contain_text("팔로워 98명")
    for query, project, reason in (
        ("쓰레드에서 기능 영상을 두 번 올렸는데 반응이 거의 없어요", "Cuelight 큐라이트", "영상·시연을 올린 사례"),
        ("팔로워도 적고 댓글이 안 달려요", "영업손자병법", "팔로워 0명"),
        ("댓글 0개", "영업손자병법", "답글 0개가 확인된 글"),
    ):
        page.locator("#query").fill(query)
        page.get_by_role("button", name="검색", exact=True).click()
        expect(page.locator("#results-title")).to_be_focused()
        expect(first_result.locator(".case-source")).to_have_text(project)
        expect(first_result.locator(".launch-match-reason")).to_contain_text(reason)
    expect(page.locator("#case-list .launch-card")).to_have_count(1)
    page.get_by_role("button", name="검색어 지우기").click()
    expect(page.locator("#query")).to_be_focused()
    expect(page.locator("#query")).to_have_value("")
    expect(comment_prompt).to_have_attribute("aria-pressed", "false")
    expect(page.locator(".launch-match-reason")).to_have_count(0)
    memory = page.locator("#case-list .case-card").filter(has_text="me:mory")
    expect(memory.get_by_text("실제로 한 일", exact=True)).to_be_visible()
    expect(memory.get_by_text("관측 결과", exact=True)).to_be_visible()
    expect(memory.get_by_text("10건 / 전체 45건")).to_be_visible()
    expect(filters).to_have_text(["전체", "수집 사례", "직접 등록한 사례"])
    page.locator("#query").fill("유입·전환 기록")
    page.get_by_role("button", name="검색", exact=True).click()
    expect(page.locator("#case-list .case-card").filter(has_text="VividLife")).to_have_count(0)
    expect(page.locator("#category")).to_be_hidden()
    expect(page.locator("#results select:visible")).to_have_count(0)
    for query, expected in (
        ("첫 사용자 10명", "에브리노티"),
        ("조회는 나오는데 설치가 안 돼요", "me:mory"),
        ("첫 설치를 만들고 싶어요", "me:mory"),
        ("스레드 첫 댓글", "me:mory"),
        ("가입 0건", "me:mory"),
    ):
        page.locator("#query").fill(query)
        page.get_by_role("button", name="검색", exact=True).click()
        expect(page.locator("#case-list .case-source").get_by_text(expected, exact=True)).to_be_visible()
    expect(memory.locator(".launch-card-results dl > div").first).to_contain_text("첫 30분 신규 가입")
    page.locator("#query").fill("조회는 나오는데 설치가 늘지 않아요")
    page.get_by_role("button", name="검색", exact=True).click()
    expect(memory).to_be_visible()
    projects = page.locator("#case-list .case-source").all_text_contents()
    assert projects.index("다이어트 공구언니") < projects.index("me:mory")
    for query, count in (("설치 0건", "1건"), ("방문 0건", "0건")):
        page.locator("#query").fill(query)
        page.get_by_role("button", name="검색", exact=True).click()
        expect(page.locator("#result-count")).to_have_text(count)
    page.get_by_role("button", name="전체 사례 보기").click()
    expect(page.locator("#query")).to_have_value("")
    page.locator("#query").fill("아몬드 우유")
    page.get_by_role("button", name="검색", exact=True).click()
    expect(page.locator("#result-count")).to_have_text("1건")
    page.get_by_role("link", name=re.compile("앱을 한 번도 언급하지 않은")).click()
    expect(page.get_by_role("heading", name="어떤 글을 어떤 순서로 올렸나")).to_be_visible()
    expect(page.locator(".promotion-timeline > li h3")).to_have_text([
        "첫 글에는 아몬드 우유 일화만 적었다",
        "두 번째 글에는 메모를 해도 잊었던 일을 썼다",
        "세 번째 글에서 만든 앱을 밝히고 첫 댓글로 연결했다",
        "첫 반응과 게시를 쉰 기간을 비교했다",
    ])
    expect(page.locator(".promotion-timeline a").first).to_have_attribute("href", "https://yjcoding.tistory.com/79")
    expect(page.get_by_role("heading", name="내 홍보에 적용한다면")).to_be_visible()
    expect(page.locator("#detail").get_by_text("0건", exact=True)).to_have_count(2)
    jumps = page.get_by_role("navigation", name="홍보 사례 바로가기")
    for label, heading in (
        ("결과", "관측한 결과"),
        ("원문", "원문"),
        ("홍보 과정", "어떤 글을 어떤 순서로 올렸나"),
    ):
        jumps.get_by_role("button", name=label, exact=True).click()
        expect(page.get_by_role("heading", name=heading, exact=True)).to_be_focused()
    expect(page).to_have_url(re.compile(r"#case/memory-threads"))
    page.reload()
    expect(page.get_by_role("heading", name=re.compile("앱을 한 번도 언급하지 않은"))).to_be_visible()
    page.get_by_role("link", name="검색 결과로").click()
    expect(page.locator("#query")).to_have_value("아몬드 우유")
    expect(page.locator("#case-list a").first).to_be_focused()
    page.goto(base + "/#case/swimie-threads")
    expect(nav.get_by_role("link", name="홍보", exact=True)).to_have_attribute("aria-current", "page")
    expect(page.get_by_role("link", name=re.compile("Swimie Instagram"))).to_have_attribute("href", re.compile("^https://www.instagram.com/"))

    page.goto(base + "/#case/verification-gate")
    expect(page.get_by_role("heading", name="검증 근거 없이 완료로 넘어감")).to_be_visible()
    expect(page.get_by_role("link", name=re.compile("수정 PR #351"))).to_be_visible()
    nav.get_by_role("link", name="AI 에이전트").click()
    page.get_by_role("button", name="검증 없는 완료").click()
    expect(page.get_by_role("heading", name="검증 근거 없이 완료로 넘어감")).to_be_visible()
    page.locator("#status").select_option("verified")
    expect(page.get_by_role("heading", name="검증 근거 없이 완료로 넘어감")).to_be_visible()
    page.get_by_role("button", name="개인 사례", exact=True).click()
    expect(page.get_by_role("heading", name="조건에 맞는 사례가 없어요")).to_be_visible()


def manage_and_write(page, base):
    assert page.request.get(base + "/api/review?action=pending").status == 401
    assert page.request.get(base + "/api/crawl").status == 401
    response = page.request.get(base + "/api/crawl", headers={"Authorization": f"Bearer {TOKEN}"})
    assert response.ok, response.text()
    assert response.json()["external"]["queued"] == 1
    assert response.json()["collected"] == 0
    assert response.json()["threads"]["status"] == "not_configured"
    assert response.json()["recaps"] == {"status": "ok", "published": 1, "linksAdded": 4}
    retry = page.request.get(base + "/api/crawl", headers={"Authorization": f"Bearer {TOKEN}"}).json()
    assert retry["external"]["alreadyRun"] and retry["alreadyRun"]
    assert not any(item["title"] == "검토 대기 출시 기록" for item in page.request.get(base + "/api/community/public-cases").json())
    page.goto(base + "/review.html")
    page.get_by_label("운영자 접근 키").fill(TOKEN)
    page.get_by_role("button", name="관리 목록 열기").click()
    page.get_by_role("button", name="검토 대기 출시 기록").click()
    page.get_by_label("탐색 영역").select_option("launch")
    page.get_by_label("사례 분류").select_option("solo")
    for name, value in {
        "project": "브라우저 테스트 프로젝트", "situation": "테스트 상황", "action": "원문에 적힌 게시",
        "result": "가입 증가가 관측되지 않음", "period": "하루", "denominator": "게시물 1개", "scope": "실사용은 미공개",
    }.items():
        page.locator(f"#external-form [name={name}]").fill(value)
    page.get_by_role("button", name="과정 추가").click()
    fill_step(page.locator("#candidate-steps fieldset"), "development", "2026-10-01", "공개한 개발 기록", URL)
    page.locator("[data-metric=kind]").select_option("signup")
    page.locator("[data-metric=label]").fill("신규 가입")
    page.locator("[data-metric=state]").select_option("zero")
    page.get_by_role("button", name="지표 추가").click()
    views = page.locator(".review-metric").last
    views.get_by_label("지표 종류").select_option("views")
    views.get_by_label("지표명").fill("첫 게시물 조회")
    views.get_by_label("결과 상태").select_option("zero")
    page.get_by_role("checkbox").check()
    page.get_by_role("button", name="검토 완료 및 공개").click()
    expect(page.get_by_text("검토한 사례를 공개했어요.")).to_be_visible()
    record = next(item for item in page.request.get(base + "/api/community/public-cases").json() if item["title"] == "검토 대기 출시 기록")
    assert record["action"] == "원문에 적힌 게시"
    assert record["timeline"][0]["sources"][0][1] == URL
    page.goto(base + "/#launch")
    page.locator("#query").fill("반응이 거의 없어요")
    page.get_by_role("button", name="검색", exact=True).click()
    card = page.locator("#case-list .case-card").filter(has_text=record["title"])
    expect(card.locator(".launch-match-reason")).to_contain_text("첫 게시물 조회 0회")
    page.locator("#query").fill("댓글 0개")
    page.get_by_role("button", name="검색", exact=True).click()
    expect(card).to_have_count(0)
    page.goto(base + f"/#case/{record['id']}")
    expect(page.locator("#detail").get_by_text("0건", exact=True)).to_be_visible()
    page.locator(".participate a").click()
    expect(page.locator("#write-origin")).to_have_text(record["title"])
    page.locator("#case-symptom").fill("직접 쓴 출시 사례")
    page.locator("[name=situation]").fill("첫 사용자를 모집하며 직접 확인한 상황입니다.")
    page.locator("#case-form button[type=submit]").click()
    page.locator("#publish-case").click()
    expect(page).to_have_url(re.compile(r"/index.html#case/community-"))
    expect(page.get_by_role("heading", name="직접 쓴 출시 사례")).to_be_visible()
    expect(page.get_by_role("navigation", name="탐색 영역").get_by_role("link", name="홍보", exact=True)).to_have_attribute("aria-current", "page")
    page.goto(base + "/review.html")
    page.get_by_label("운영자 접근 키").fill(TOKEN)
    page.get_by_role("button", name="관리 목록 열기").click()
    page.get_by_role("button", name=record["title"]).click()
    expect(page.get_by_role("heading", name=record["title"])).to_be_visible()
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="글 삭제").click()
    expect(page.get_by_text("사이트에서 글을 삭제했어요.")).to_be_visible()
    assert not any(item["id"] == record["id"] for item in page.request.get(base + "/api/community/public-cases").json())


def submit_promotion(page, base):
    page.goto(base + "/#launch")
    gathered = page.locator("#case-list .case-card").filter(has_text="me:mory")
    expect(gathered.locator(".launch-origin")).to_have_text("수집 사례")
    page.get_by_role("link", name="내 홍보 사례 올리기").click()
    expect(page.get_by_role("heading", name="내 홍보 사례 올리기")).to_be_visible()
    form = page.locator("#promotion-form")
    values = {
        "project": "산책기록 테스트",
        "title": "짧은 산책 데모를 공개했다",
        "serviceUrl": "https://walk.example.com/",
        "promotionUrl": "https://threads.net/@walker/post/WalkDemo?utm_source=fixture",
        "action": "산책을 기록하는 장면을 올리고 첫 댓글에 앱 설치 링크를 달았어요.",
    }
    for name, value in values.items():
        form.locator(f"[name={name}]").fill(value)
    page.reload()
    expect(form.locator("[name=serviceUrl]")).to_have_value(values["serviceUrl"])
    form.get_by_role("button", name="미리보기").click()
    expect(page.get_by_text("미공개", exact=True)).to_be_visible()
    page.get_by_role("button", name="사례 공개하기").click()
    expect(page).to_have_url(re.compile(r"/index.html#case/community-"))
    detail = page.locator("#detail")
    expect(detail.locator(".launch-origin")).to_have_text("직접 등록")
    service = detail.get_by_role("link", name="서비스 방문")
    expect(service).to_have_attribute("href", values["serviceUrl"])
    expect(service).to_have_attribute("rel", re.compile(r"ugc.*noopener"))
    expect(detail.get_by_role("link", name="Threads 원문")).to_have_attribute(
        "href", "https://www.threads.com/@walker/post/WalkDemo",
    )
    public_path = page.url
    records = page.request.get(base + "/api/community/cases").json()
    saved, = [item for item in records if item["title"] == values["title"]]
    assert saved["area"] == "launch" and saved["result"] == "미공개"
    assert not any(item["id"] == saved["id"] for item in page.request.get(base + "/api/community/public-cases").json())

    detail.get_by_role("link", name="사례 목록으로").click()
    page.get_by_role("button", name="직접 등록한 사례", exact=True).click()
    own = page.locator("#case-list .case-card").filter(has_text=values["project"])
    expect(own.locator(".launch-origin")).to_have_text("직접 등록")
    expect(gathered).to_have_count(0)
    page.get_by_role("button", name="수집 사례").click()
    expect(own).to_have_count(0)
    expect(gathered).to_be_visible()

    page.goto(base + "/review.html")
    page.get_by_label("운영자 접근 키").fill(TOKEN)
    page.get_by_role("button", name="관리 목록 열기").click()
    page.get_by_role("button", name=values["title"]).click()
    expect(page.locator("#review-preview .launch-origin")).to_have_text("직접 등록")
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="글 삭제").click()
    expect(page.get_by_text("사이트에서 글을 삭제했어요.")).to_be_visible()
    page.goto(public_path)
    expect(page.get_by_text("이 사례를 찾을 수 없어요.")).to_be_visible()


def fill_step(row, stage, date, title, url):
    row.get_by_role("combobox", name="단계", exact=True).select_option(stage)
    row.get_by_label("게시일").fill(date)
    row.get_by_label("단계 제목").fill(title)
    row.get_by_label("실제로 한 행동").fill("원문에서 확인한 작업과 게시 방식입니다.")
    row.get_by_label("원문 링크").fill(url)


def projects_from_links(page, base):
    assert page.request.post(base + "/api/review", data={"action": "add-source"}).status == 401
    page.goto(base + "/review.html")
    page.get_by_label("운영자 접근 키").fill(TOKEN)
    page.get_by_role("button", name="관리 목록 열기").click()
    page.get_by_role("button", name="원문 링크로 새 프로젝트 작성").click()
    form = page.locator("#external-form")
    form.get_by_label("사례 분류").select_option("solo")
    form.locator("[name=title]").fill("세 출처에서 확인한 테스트 프로젝트")
    form.get_by_label("팀·프로젝트 이름").fill("테스트 프로젝트")
    form.get_by_label("상황", exact=True).fill("베타와 출시를 이어서 기록했습니다.")
    form.get_by_label("실제로 한 일", exact=True).fill("개발기를 먼저 올리고 출시했습니다.")
    steps = form.locator("#candidate-steps fieldset")
    fill_step(steps.nth(0), "launch", "2026-10-08", "Threads에 첫 출시 소식",
              "https://threads.net/@maker/post/test_code?utm_source=test")
    form.get_by_role("button", name="과정 추가").click()
    fill_step(steps.nth(1), "development", "2026-10-01", "개발 블로그에 베타 기록",
              "https://developer.example.com/beta")
    form.get_by_role("checkbox").check()
    form.get_by_role("button", name="검토 완료 및 공개").click()
    page.get_by_role("button", name="세 출처에서 확인한 테스트 프로젝트").click()
    append = page.locator("#append-source")
    fill_step(append, "promotion", "2026-10-10", "인스타 릴스로 사용 화면 공유",
              "https://instagram.com/maker/reel/test_reel/?igsh=sample")
    append.get_by_role("checkbox").check()
    append.get_by_role("button", name="과정에 원문 추가").click()
    expect(page.get_by_text("프로젝트 과정에 원문을 추가했어요.")).to_be_visible()
    record = next(item for item in page.request.get(base + "/api/community/public-cases").json()
                  if item["title"] == "세 출처에서 확인한 테스트 프로젝트")
    page.goto(base + f"/#case/{record['id']}")
    expect(page.get_by_role("heading", name="개발·출시·홍보 과정")).to_be_visible()
    expect(page.locator(".promotion-timeline h3")).to_have_text([
        "개발 블로그에 베타 기록", "Threads에 첫 출시 소식", "인스타 릴스로 사용 화면 공유",
    ])
    expect(page.locator(".promotion-timeline .category-tag")).to_have_text(["개발", "출시", "홍보"])
    expect(page.get_by_role("link", name=re.compile("Instagram 릴스"))).to_have_attribute(
        "href", "https://www.instagram.com/reel/test_reel/",
    )


def threads_candidates(page, base):
    page.goto(base + "/review.html")
    page.get_by_label("운영자 접근 키").fill(TOKEN)
    page.get_by_role("button", name="관리 목록 열기").click()
    collect = page.get_by_role("button", name="Threads 후보 가져오기")
    collect.click()
    expect(page.get_by_text("Threads 운영 토큰이 아직 설정되지 않았어요.")).to_be_visible()
    with patch.dict(os.environ, {"THREADS_ACCESS_TOKEN": "fixture-only"}):
        collect.click()
        expect(page.get_by_text("새 Threads 후보 1건을 가져왔어요.")).to_be_visible()
        collect.click()
        expect(page.get_by_text("오늘은 이미 Threads 후보를 가져왔어요.")).to_be_visible()
    page.get_by_role("button", name="@tiny.maker · 1인개발").click()
    expect(page.get_by_label("탐색 영역")).to_have_value("launch")
    expect(page.locator("#external-source a")).to_have_attribute("href", "https://www.threads.com/@tiny.maker/post/test")
    assert not any(
        record.get("source", [None, None])[1] == "https://www.threads.com/@tiny.maker/post/test"
        for record in page.request.get(base + "/api/community/public-cases").json()
    )


def published_recaps(page, base):
    page.goto(base + "/review.html")
    page.get_by_label("운영자 접근 키").fill(TOKEN)
    page.get_by_role("button", name="관리 목록 열기").click()
    page.get_by_role("button", name="출시 수기 수집 및 공개").click()
    expect(page.get_by_text("오늘은 이미 출시 수기를 확인했어요.")).to_be_visible()
    expect(page.locator("#external-list")).not_to_contain_text("나가는돈")
    expect(page.locator("#external-list")).not_to_contain_text("VividLife")

    page.goto(base + "/#launch")
    page.get_by_role("link", name=re.compile("앱 이름을 두 번째 글")).click()
    expect(page.get_by_role("heading", name="개발·출시·홍보 과정")).to_be_visible()
    expect(page.get_by_role("link", name="첫 소개")).to_have_attribute(
        "href", "https://www.threads.com/@hiio420.official/post/DeiprZhD5iH",
    )
    expect(page.get_by_role("link", name="후속 글")).to_have_attribute(
        "href", "https://www.threads.com/@hiio420.official/post/DewUd7sj3t9",
    )
    page.goto(base + "/#launch")
    page.get_by_role("link", name=re.compile("만든 이유를 카드로 소개")).click()
    expect(page.get_by_text("팔로워는 98명이었다.", exact=False)).to_be_visible()
    expect(page.get_by_role("link", name="후속 영상")).to_have_attribute(
        "href", "https://www.threads.com/@berich.korea/post/DePNSjDAQyf",
    )


def review_analytics(page, base):
    url = base + "/api/review?action=analytics&days="
    headers = {"Authorization": f"Bearer {TOKEN}"}
    assert page.request.get(url + "7").status == 401
    assert page.request.get(url + "365", headers=headers).status == 400
    response = page.request.get(url + "7", headers=headers)
    assert response.status == 503 and response.headers["cache-control"] == "no-store"

    cases = page.request.get(base + "/api/review", headers=headers).json()
    case = cases[0]

    def row(name, count):
        return {"dimensionValues": [{"value": name}], "metricValues": [{"value": str(count)}]}

    reports = [
        {"rows": [{"metricValues": [{"value": "6"}, {"value": "8"}, {"value": "12"}]}]},
        {"rows": [row("case_open", 5), row("source_click", 1)]},
        {"rows": [row("threads / social", 3), row("(direct) / (none)", 5)]},
        {"rows": [row("threads / social", 2), row("(direct) / (none)", 3)]},
    ]
    card_report = {"rows": [row(case["id"], 4), row("(not set)", 1)]}
    page.goto(base + "/review.html")
    expect(page.get_by_role("button", name="유입 결산")).to_be_hidden()
    page.locator("#review-token").fill(TOKEN)
    page.get_by_role("button", name="관리 목록 열기").click()
    with (
        patch.dict(os.environ, {analytics_report.CREDENTIALS_ENV: "test"}),
        patch.object(analytics_report, "access_token", return_value="test"),
        patch.object(analytics_report, "query_reports", side_effect=[reports, [card_report], [{}, {}, {}, {}]]) as query,
    ):
        page.get_by_role("button", name="유입 결산").click()
        expect(page.locator("#analytics-totals")).to_contain_text("5회")
        expect(page.locator("#analytics-sources").get_by_role("row", name="threads / social 3건 2회")).to_be_visible()
        expect(page.locator("#analytics-cards").get_by_role("link", name=case["title"])).to_be_visible()
        page.set_viewport_size({"width": 360, "height": 800})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Mobile analytics overflows"
        page.locator("#analytics-days").select_option("30")
        page.get_by_role("button", name="조회", exact=True).click()
        expect(page.get_by_text("표시할 카드 클릭이 없어요.")).to_be_visible()
        start = datetime.fromisoformat(query.call_args.args[1][0]["dateRanges"][0]["startDate"])
        end = datetime.fromisoformat(query.call_args.args[1][0]["dateRanges"][0]["endDate"])
        assert (end - start).days == 29
    page.get_by_role("button", name="사례 관리", exact=True).click()
    expect(page.get_by_role("heading", name="게시된 사례")).to_be_visible()


def smoke(base, local=False):
    with sync_playwright() as p:
        chromium = shutil.which("chromium")
        browser = p.chromium.launch(executable_path=chromium)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        explore(page, base)
        if local:
            review_analytics(page, base)
            page.set_viewport_size({"width": 1280, "height": 900})
            manage_and_write(page, base)
            submit_promotion(page, base)
            projects_from_links(page, base)
            threads_candidates(page, base)
            published_recaps(page, base)
        else:
            assert page.request.get(base + "/api/review?action=pending").status == 401
            assert page.request.get(base + "/api/crawl").status == 401
        page.set_viewport_size({"width": 360, "height": 800})
        page.goto(base + "/#launch")
        expect(page.get_by_role("heading", name=re.compile("혼자 만든 서비스"))).to_be_visible()
        mobile_search = page.locator("#explore-hero #query")
        expect(mobile_search).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Mobile hero overflows"
        mobile_search.fill("기능 영상 두 편")
        mobile_search.press("Enter")
        expect(page.locator("#results-title")).to_be_focused()
        page.get_by_role("link", name=re.compile("기능 영상 두 편")).click()
        expect(page.get_by_role("link", name=re.compile("디데이 기능 영상"))).to_have_attribute(
            "href", "https://www.threads.com/@everynoti.app/post/DgkE32FEgQ-",
        )
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Mobile page overflows"
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--base-url")
    options = parser.parse_args()
    if options.base_url:
        smoke(options.base_url.rstrip("/"))
    else:
        with local_fixture() as local_url:
            smoke(local_url, local=True)
    print("Browser smoke passed (desktop, mobile, and " + ("local writes/review" if not options.base_url else "production read-only") + ")")
