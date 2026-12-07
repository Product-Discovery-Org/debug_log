"""Editorial case format shared by built-in and operator-reviewed sources."""

import json
from pathlib import Path
import re
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit


SEEDS = json.loads(Path(__file__).with_name("exploration_seeds.json").read_text(encoding="utf-8"))
CATEGORIES = {
    "ai": ("development", "marketing", "research", "sales-ops", "operations"),
    "launch": ("team", "solo", "creator", "service"),
}
FIELDS = {
    "title": 100, "project": 80, "situation": 500, "action": 900,
    "result": 900, "period": 180, "denominator": 300, "scope": 600,
}
METRIC_KINDS = ("views", "acquisition", "download", "signup", "usage", "sales", "operations", "benchmark")
METRIC_STATES = ("reported", "zero", "undisclosed", "unverified", "not-run")


def bounded(value, label, limit):
    if (not isinstance(value, str) or not 0 < len(value.strip()) <= limit
            or any((ord(character) < 32 and character not in "\t\n\r") or 0xD800 <= ord(character) <= 0xDFFF
                   for character in value)):
        raise ValueError(f"{label} 항목을 입력해 주세요 (최대 {limit}자).")
    return value.strip()


def https_link(raw, label):
    url = bounded(raw, label, 2048)
    try:
        link = urlsplit(url)
    except ValueError as error:
        raise ValueError(f"{label}에 올바른 HTTPS 주소를 입력해 주세요.") from error
    if (link.scheme != "https" or not link.hostname or link.netloc.lower() != link.hostname
            or not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", link.hostname)
            or re.search(r"[\s\\\x7f]", url)):
        raise ValueError(f"{label}에 올바른 HTTPS 주소를 입력해 주세요.")
    return link


def source_url(raw):
    link = https_link(raw, "원문 링크")
    if link.path in ("", "/") and not link.query:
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


def reviewed_fields(body):
    area, category = body.get("area"), body.get("category")
    if not isinstance(area, str) or category not in CATEGORIES.get(area, ()):
        raise ValueError("탐색 영역과 분류를 선택해 주세요.")
    fields = {name: bounded(body.get(name), name, limit) for name, limit in FIELDS.items()}
    supplied = body.get("metrics")
    if not isinstance(supplied, list) or not 1 <= len(supplied) <= 5:
        raise ValueError("지표를 1~5개 입력해 주세요.")
    metrics = []
    for metric in supplied:
        if not isinstance(metric, dict):
            raise ValueError("지표 형식을 확인해 주세요.")
        kind, state = metric.get("kind"), metric.get("state")
        if kind not in METRIC_KINDS or state not in METRIC_STATES:
            raise ValueError("지표 종류와 공개 상태를 선택해 주세요.")
        entry = {"kind": kind, "state": state, "label": bounded(metric.get("label"), "지표명", 60)}
        if state == "reported":
            value = bounded(metric.get("value"), "공개 결과", 160)
            if re.fullmatch(r"0+(?:[.,]0+)?\s*(?:건|명|회|개|%|원|일|시간)?", value):
                raise ValueError("관측값이 0이면 ‘0건·0명 등’ 상태를 선택해 주세요.")
            entry["value"] = value
        elif metric.get("value") not in (None, ""):
            raise ValueError("공개 결과 상태에서만 수치나 결과를 입력해 주세요.")
        metrics.append(entry)
    return {"area": area, "category": category, **fields, "metrics": metrics}
