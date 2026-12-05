"""键值偏好设置。目前只有导出字体。"""

from __future__ import annotations

import json

from app.core.util import now_iso
from app.store.db import Database

EXPORT_FONT_KEY = "export.font"
DEFAULT_EXPORT_FONT = {"family": "", "size_pt": None}

SIZE_RANGE = (6.0, 48.0)


def read_export_font(db: Database) -> dict:
    with db.session() as conn:
        row = conn.execute(
            "SELECT value FROM settings WHERE key = ?", (EXPORT_FONT_KEY,)
        ).fetchone()
    if row is None:
        return dict(DEFAULT_EXPORT_FONT)
    try:
        data = json.loads(row["value"])
    except json.JSONDecodeError:
        return dict(DEFAULT_EXPORT_FONT)
    return {"family": str(data.get("family") or ""), "size_pt": data.get("size_pt")}


def write_export_font(db: Database, family: str, size_pt: float | None) -> dict:
    value = json.dumps({"family": family, "size_pt": size_pt}, ensure_ascii=False)
    with db.session() as conn:
        conn.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (EXPORT_FONT_KEY, value, now_iso()),
        )
    return {"family": family, "size_pt": size_pt}
