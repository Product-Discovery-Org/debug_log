"""List publicly visible case records and remove them from public access."""

import json
from pathlib import Path
import re

import github_cases
import production_store


SEEDS = json.loads(Path(__file__).with_name("seed_cases.json").read_text(encoding="utf-8"))
SEED_IDS = {item["id"] for item in SEEDS}
PUBLIC_ID = re.compile(r"(?:github-[a-f0-9]{20}|community-[a-f0-9-]{36})")


def public_cases():
    removed = {row[0] for row in production_store.execute("SELECT id FROM removed_cases")}
    return github_cases.published_cases() + [item for item in SEEDS if item["id"] not in removed]


def managed_cases():
    personal = [
        {
            **item, "community": True,
            "fix": item["change"] or "시도한 내용 미기록",
            "limit": item["remaining"] or "작성자가 남은 범위를 적지 않음",
        }
        for item in production_store.cases()
    ]
    return public_cases() + personal


def remove_case(case_id):
    is_seed = case_id in SEED_IDS
    if not is_seed and not PUBLIC_ID.fullmatch(case_id):
        raise ValueError("삭제할 사례 주소를 확인해 주세요.")
    removed = production_store.execute(
        """
        INSERT OR IGNORE INTO removed_cases (id)
        SELECT ? WHERE ? = 'yes'
           OR EXISTS (SELECT 1 FROM github_drafts WHERE id = ? AND state = 'published')
           OR EXISTS (SELECT 1 FROM community_cases WHERE 'community-' || id = ? AND published_at IS NOT NULL)
        RETURNING id
        """, case_id, "yes" if is_seed else "no", case_id, case_id,
    )
    if not removed:
        raise ValueError("사례를 찾을 수 없거나 이미 삭제됐어요.")
    return {"id": case_id}
