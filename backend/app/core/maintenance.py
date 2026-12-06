"""启动健康检查与一键备份。

备份用 SQLite 的 VACUUM INTO 做一致快照，不直接复制 .db 文件（WAL 下会拿到半个事务）。
凭证目录 secrets/ 永远不进备份包。
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path

from app.config import APP_VERSION
from app.store.db import Database

BACKUP_PREFIX = "aura-margin-"
BACKUP_FOLDERS = ("jobs", "receipts")
MIN_FREE_BYTES = 512 * 1024 * 1024
MAX_BACKUPS = 20


def _check(name: str, ok: bool, detail: str) -> dict:
    return {"name": name, "ok": ok, "detail": detail}


def health_report(db: Database, settings) -> dict:
    checks: list[dict] = []

    try:
        probe = settings.root / ".health-probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        checks.append(_check("工作区可写", True, str(settings.root)))
    except OSError as exc:
        checks.append(_check("工作区可写", False, f"写不了工作区：{exc}"))

    integrity = db.health()
    checks.append(_check("数据库完整", bool(integrity["ok"]), str(integrity["detail"])))

    try:
        with db.session() as conn:
            version = conn.execute("SELECT version FROM schema_version").fetchone()["version"]
            fts = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE name = 'assets_fts'"
            ).fetchone()
        checks.append(_check("结构版本", version >= 1, f"schema v{version}"))
        checks.append(_check("检索索引", bool(fts), "存在" if fts else "缺失，老底检索不可用"))
    except sqlite3.DatabaseError as exc:
        checks.append(_check("结构版本", False, str(exc)))
        checks.append(_check("检索索引", False, "数据库读不出来"))

    try:
        usage = shutil.disk_usage(settings.root)
        free_gb = usage.free / (1024**3)
        checks.append(
            _check(
                "磁盘空间",
                usage.free >= MIN_FREE_BYTES,
                f"剩余 {free_gb:.1f} GB",
            )
        )
    except OSError as exc:
        checks.append(_check("磁盘空间", False, str(exc)))

    return {
        "ok": all(item["ok"] for item in checks),
        "version": APP_VERSION,
        "workspace": str(settings.root),
        "checks": checks,
    }


def _sqlite_snapshot(db: Database, target: Path) -> None:
    source = sqlite3.connect(str(db.path))
    try:
        source.execute("VACUUM INTO ?", (str(target),))
    finally:
        source.close()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def create_backup(db: Database, settings) -> dict:
    backups = settings.root / "backups"
    backups.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = backups / f"{BACKUP_PREFIX}{stamp}.zip"
    snapshot = backups / f".snapshot-{stamp}.db"
    try:
        _sqlite_snapshot(db, snapshot)
        file_count = 1
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(snapshot, "db/studio.db")
            for folder in BACKUP_FOLDERS:
                base = settings.root / folder
                if not base.exists():
                    continue
                for path in base.rglob("*"):
                    if not path.is_file():
                        continue
                    archive.write(path, path.relative_to(settings.root).as_posix())
                    file_count += 1
            manifest = {
                "created_at": datetime.now().isoformat(timespec="seconds"),
                "app_version": APP_VERSION,
                "workspace": str(settings.root),
                "db_sha256": _sha256(snapshot),
                "db_bytes": snapshot.stat().st_size,
                "file_count": file_count,
                "excluded": ["secrets/", "backups/", "logs/"],
            }
            archive.writestr(
                "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2)
            )
    finally:
        snapshot.unlink(missing_ok=True)

    removed = _rotate_backups(backups)
    return {
        "name": target.name,
        "path": str(target),
        "bytes": target.stat().st_size,
        "manifest": manifest,
        "rotated_out": removed,
    }


def _rotate_backups(folder: Path) -> list[str]:
    """只保留最近 MAX_BACKUPS 份，避免备份目录无限长大。"""
    backups = sorted(folder.glob(f"{BACKUP_PREFIX}*.zip"), key=lambda item: item.name, reverse=True)
    removed = []
    for path in backups[MAX_BACKUPS:]:
        try:
            path.unlink()
            removed.append(path.name)
        except OSError:
            continue
    return removed


def _backup_path(settings, name: str) -> Path:
    safe = Path(name).name
    path = settings.root / "backups" / safe
    if not path.exists() or path.suffix != ".zip":
        raise FileNotFoundError(safe)
    return path


def list_backups(settings) -> list[dict]:
    folder = settings.root / "backups"
    if not folder.exists():
        return []
    rows = []
    for path in sorted(folder.glob(f"{BACKUP_PREFIX}*.zip"), reverse=True):
        rows.append(
            {
                "name": path.name,
                "bytes": path.stat().st_size,
                "created_at": datetime.fromtimestamp(path.stat().st_mtime).isoformat(
                    timespec="seconds"
                ),
            }
        )
    return rows


def verify_backup(settings, name: str) -> dict:
    path = _backup_path(settings, name)
    problems: list[str] = []
    manifest: dict = {}
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if "manifest.json" not in names:
            problems.append("缺 manifest.json")
        else:
            manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
        if "db/studio.db" not in names:
            problems.append("缺数据库快照")
        else:
            import tempfile

            with tempfile.TemporaryDirectory() as folder:
                temp = Path(folder) / "check.db"
                temp.write_bytes(archive.read("db/studio.db"))
                connection = sqlite3.connect(str(temp))
                try:
                    result = connection.execute("PRAGMA integrity_check").fetchone()[0]
                finally:
                    connection.close()
                if result != "ok":
                    problems.append(f"数据库检查未通过：{result}")
    return {"ok": not problems, "problems": problems, "manifest": manifest}


def restore_to_folder(settings, name: str) -> dict:
    """把备份解到一个新目录，不覆盖当前工作区。

    正在运行的服务持有当前库，就地覆盖有风险；恢复先落在
    `restore-<时间戳>/`，确认无误后用 AURA_MARGIN_ROOT 指过去再启动。
    """
    path = _backup_path(settings, name)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = settings.root / f"restore-{stamp}"
    index = 2
    while target.exists():
        target = settings.root / f"restore-{stamp}-{index}"
        index += 1
    target.mkdir(parents=True, exist_ok=False)
    base = target.resolve()
    count = 0
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            destination = (base / info.filename).resolve()
            if not str(destination).startswith(str(base)):
                raise ValueError("备份里有越界路径，已中止")
            destination.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source, destination.open("wb") as sink:
                sink.write(source.read())
            count += 1

    restored_db = target / "db" / "studio.db"
    if not restored_db.exists():
        raise ValueError("备份里没有数据库快照")
    connection = sqlite3.connect(str(restored_db))
    try:
        result = connection.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        connection.close()
    if result != "ok":
        raise ValueError(f"恢复出来的数据库没通过完整性检查：{result}")
    return {
        "path": str(target),
        "db": str(restored_db),
        "files": count,
        "hint": f"确认无误后，用 AURA_MARGIN_ROOT={target} 启动服务即可切到这份数据",
        "note": "备份不含 secrets：切换后模型 API Key 与邮箱授权码需要在设置里重新填一次",
    }
