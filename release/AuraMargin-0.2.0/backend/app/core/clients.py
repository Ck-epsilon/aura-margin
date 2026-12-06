"""客户档案：任务创建时按名字建档，名字相同视为同一个客户。"""

from __future__ import annotations

from app.core.util import new_id, now_iso
from app.store.db import Database


def ensure_client(db: Database, name: str) -> str | None:
    name = (name or "").strip()
    if not name:
        return None
    with db.session() as conn:
        row = conn.execute("SELECT id FROM clients WHERE name = ?", (name,)).fetchone()
        if row is not None:
            return row["id"]
        client_id = new_id("cli")
        now = now_iso()
        conn.execute(
            "INSERT INTO clients (id, name, email, notes, created_at, updated_at)"
            " VALUES (?, ?, '', '', ?, ?)",
            (client_id, name, now, now),
        )
    return client_id
