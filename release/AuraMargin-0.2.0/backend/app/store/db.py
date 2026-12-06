"""SQLite 连接与迁移。

每个操作开一条连接：本地单用户场景下开销可忽略，换来线程安全。
迁移按文件名前缀排序执行，版本号存在 schema_version 表里。
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def _connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


class Database:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def session(self) -> Iterator[sqlite3.Connection]:
        conn = _connect(self.path)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _version(self) -> int:
        with self.session() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
            row = conn.execute("SELECT version FROM schema_version").fetchone()
        return int(row["version"]) if row else 0

    def migrate(self) -> int:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        version = self._version()
        for script in sorted(MIGRATIONS_DIR.glob("*.sql")):
            number = int(script.name.split("_", 1)[0])
            if number <= version:
                continue
            sql = script.read_text(encoding="utf-8")
            with self.session() as conn:
                conn.executescript(sql)
                conn.execute("DELETE FROM schema_version")
                conn.execute("INSERT INTO schema_version (version) VALUES (?)", (number,))
            version = number
        return version

    def health(self) -> dict:
        try:
            with self.session() as conn:
                result = conn.execute("PRAGMA quick_check").fetchone()[0]
        except sqlite3.DatabaseError as exc:
            return {"ok": False, "detail": str(exc)}
        return {"ok": result == "ok", "detail": result}
