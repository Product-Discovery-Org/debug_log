"""List publicly visible case records and remove them from public access."""

import json
from pathlib import Path
import re

import github_cases
import external_cases
from exploration import SEEDS as EXPLORATION_SEEDS
import launch_timeline
import production_store


SEEDS = json.loads(Path(__file__).with_name("seed_cases.json").read_text(encoding="utf-8"))
ALL_SEEDS = EXPLORATION_SEEDS + SEEDS
SEED_IDS = {item["id"] for item in ALL_SEEDS}
PUBLIC_ID = re.compile(r"(?:github-[a-f0-9]{20}|community-[a-f0-9-]{36})")


def public_cases():
    removed = {row[0] for row in production_store.execute("SELECT id FROM removed_cases")}
    return launch_timeline.apply_entries(
        external_cases.published_cases() + github_cases.published_cases()
        + [item for item in ALL_SEEDS if item["id"] not in removed]
    )


def add_launch_source(case_id, body):
    if not isinstance(case_id, str) or len(case_id) > 80:
        raise ValueError("프로젝트 사례를 선택해 주세요.")
    case = next((item for item in public_cases() if item["id"] == case_id), None)
    if not case or case.get("area") != "launch" or case.get("archived") or not case.get("metrics"):
        raise ValueError("공개된 출시·홍보 사례를 선택해 주세요.")
    return launch_timeline.append_step(case, body)


def managed_cases():
    personal = [
        {
            **item, "community": True,
            "fix": item.get("change") or "시도한 내용 미기록",
            "limit": item.get("remaining") or "작성자가 남은 범위를 적지 않음",
        }
        for item in production_store.cases()
    ]
    return public_cases() + personal


def remove_case(case_id):
    if not isinstance(case_id, str) or len(case_id) > 80:
        raise ValueError("삭제할 사례 주소를 확인해 주세요.")
    if external_cases.EXTERNAL_ID.fullmatch(case_id):
        if external_cases.table_exists() and production_store.execute(
            """INSERT OR IGNORE INTO removed_cases (id)
               SELECT id FROM external_candidates WHERE id = ? AND state = 'published' RETURNING id""",
            case_id,
        ):
            return {"id": case_id}
        raise ValueError("사례를 찾을 수 없거나 이미 삭제됐어요.")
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
