"""Durable community storage over Turso's libSQL HTTP API."""

import json
import os
from pathlib import Path
from urllib.request import Request, urlopen

from community import event_ids, public_fields


class StorageError(Exception):
    pass


def execute(sql, *values):
    args = [{"type": "null"} if value is None else {"type": "text", "value": value} for value in values]
    commands = [{"type": "execute", "stmt": {"sql": sql, "args": args}}, {"type": "close"}]
    try:
        database_url = os.environ["TURSO_DATABASE_URL"].replace("libsql://", "https://", 1)
        request = Request(
            f"{database_url.rstrip('/')}/v2/pipeline",
            data=json.dumps({"requests": commands}).encode(),
            headers={
                "Authorization": f"Bearer {os.environ['TURSO_AUTH_TOKEN']}",
                "Content-Type": "application/json",
            },
        )
        with urlopen(request, timeout=8) as response:
            result = json.load(response)["results"][0]
        if result["type"] != "ok":
            raise StorageError("Turso rejected the SQL statement")
        return [[cell.get("value") for cell in row] for row in result["response"]["result"]["rows"]]
    except (OSError, ValueError, KeyError, IndexError) as error:
        raise StorageError("Could not read the Turso response") from error


def save(body, fields=None):
    case_id, writer = event_ids(body)
    saved = execute(
        """
        INSERT INTO community_cases (id, writer, body, published_at)
        VALUES (?, ?, ?, CASE WHEN ? IS NOT NULL THEN strftime('%Y-%m-%dT%H:%M:%fZ', 'now') END)
        ON CONFLICT (id) DO UPDATE SET
            body = COALESCE(community_cases.body, excluded.body),
            published_at = COALESCE(community_cases.published_at, excluded.published_at)
        WHERE community_cases.writer = excluded.writer
        RETURNING id
        """,
        case_id, writer, None if fields is None else json.dumps(fields, ensure_ascii=False),
        None if fields is None else "publish",
    )
    if not saved:
        raise ValueError("이미 다른 브라우저에서 사용한 기록이에요.")
    return case_id


def complete(body):
    save(body)
    return {"completed": True}


def publish(body):
    case_id = save(body, public_fields(body))
    return {"id": f"community-{case_id}"}


def cases():
    rows = execute(
        """
        SELECT id, body FROM community_cases
        WHERE published_at IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM removed_cases WHERE id = 'community-' || community_cases.id)
        ORDER BY published_at DESC, id DESC
        """
    )
    return [{"id": f"community-{case_id}", **json.loads(body)} for case_id, body in rows]


if __name__ == "__main__":
    for statement in Path(__file__).with_name("schema.sql").read_text().split(";"):
        if statement.strip():
            execute(statement)
