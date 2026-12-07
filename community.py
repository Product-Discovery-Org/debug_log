"""Store published cases and anonymous completion events for the local preview."""

from contextlib import closing
import json
import re
import sqlite3

from exploration import bounded, https_link, source_url


FIELD_LIMITS = {"title": 100, "tool": 80, "situation": 1200, "change": 1200, "evidence": 1200, "remaining": 1200, "cardSummary": 100}
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")


def event_ids(body):
    case_id, writer = body.get("id"), body.get("writer")
    if not all(isinstance(value, str) and UUID.fullmatch(value) for value in (case_id, writer)):
        raise ValueError("기록을 확인하지 못했어요. 작성 화면을 새로 열어 주세요.")
    return case_id, writer


def promotion_fields(body):
    result = body.get("result", "")
    if not isinstance(result, str):
        raise ValueError("홍보 결과를 글로 입력해 주세요.")
    return {
        "area": "launch",
        "title": bounded(body.get("title"), "사례 제목", 100),
        "project": bounded(body.get("project"), "서비스명", 80),
        "action": bounded(body.get("action"), "홍보 행동", 900),
        "result": bounded(result, "홍보 결과", 700) if result.strip() else "미공개",
        "serviceUrl": https_link(body.get("serviceUrl"), "서비스 링크").geturl(),
        "source": source_url(body.get("promotionUrl")),
    }


def public_fields(body):
    if body.get("area") == "launch":
        return promotion_fields(body)
    fields = {}
    for key, limit in FIELD_LIMITS.items():
        value = body.get(key, "")
        if not isinstance(value, str) or len(value) > limit:
            raise ValueError("작성 칸의 글자 수를 확인해 주세요.")
        fields[key] = value.strip()

    status = body.get("status")
    if status not in ("verified", "unverified", "open") or not fields["title"] or not fields["situation"]:
        raise ValueError("증상, 발생한 상황, 현재 상태를 입력해 주세요.")
    if status != "open" and not fields["change"]:
        raise ValueError("어떤 부분을 바꿨는지 적어 주세요.")
    if status == "verified" and not fields["evidence"]:
        raise ValueError("무엇을 직접 확인했는지 적어 주세요.")

    related = body.get("related", "")
    if not isinstance(related, str) or (related and not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", related)):
        raise ValueError("연결할 원본 사례를 확인해 주세요.")
    return {**fields, "status": status, "related": related}


class CommunityStore:
    def __init__(self, path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS completed (
                    id TEXT PRIMARY KEY,
                    writer TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS published (
                    id TEXT PRIMARY KEY REFERENCES completed(id),
                    body TEXT NOT NULL
                );
            """)

    def connect(self):
        connection = sqlite3.connect(self.path, timeout=5)
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def record_completion(self, connection, case_id, writer):
        connection.execute("INSERT OR IGNORE INTO completed (id, writer) VALUES (?, ?)", (case_id, writer))
        saved_writer, = connection.execute("SELECT writer FROM completed WHERE id = ?", (case_id,)).fetchone()
        if saved_writer != writer:
            raise ValueError("이미 다른 브라우저에서 사용한 기록이에요.")

    def complete(self, body):
        case_id, writer = event_ids(body)
        with closing(self.connect()) as connection, connection:
            self.record_completion(connection, case_id, writer)
        return {"completed": True}

    def publish(self, body):
        case_id, writer = event_ids(body)
        fields = public_fields(body)
        with closing(self.connect()) as connection, connection:
            self.record_completion(connection, case_id, writer)
            connection.execute("INSERT OR IGNORE INTO published (id, body) VALUES (?, ?)", (case_id, json.dumps(fields, ensure_ascii=False)))
        return {"id": f"community-{case_id}"}

    def cases(self):
        with closing(self.connect()) as connection:
            entries = connection.execute("SELECT id, body FROM published ORDER BY rowid DESC").fetchall()
        return [{"id": f"community-{case_id}", **json.loads(body)} for case_id, body in entries]

    def counts(self):
        with closing(self.connect()) as connection:
            return dict(zip(
                ("completed_cases", "completed_browsers", "published_cases", "published_browsers"),
                connection.execute("""
                    SELECT COUNT(*), COUNT(DISTINCT writer), COUNT(published.id),
                        COUNT(DISTINCT CASE WHEN published.id IS NOT NULL THEN writer END)
                    FROM completed LEFT JOIN published USING (id)
                """).fetchone(),
            ))
