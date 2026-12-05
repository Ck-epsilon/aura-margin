"""内置口径首次启动时写入计数规则表；已存在的不覆盖，用户改过的保留。"""

from __future__ import annotations

from app.core.util import now_iso
from app.documents.counting import PRESETS
from app.store.db import Database


def seed_rules(db: Database) -> None:
    now = now_iso()
    with db.session() as conn:
        for preset in PRESETS:
            conn.execute(
                """
                INSERT INTO counting_rules (id, name, side, formula, description, is_default, updated_at)
                VALUES (?, ?, 'source', ?, ?, ?, ?)
                ON CONFLICT(id) DO NOTHING
                """,
                (
                    preset["id"],
                    preset["name"],
                    preset["formula"],
                    preset["description"],
                    preset["is_default"],
                    now,
                ),
            )
