"""老底：扫描、导入、批次撤回、检索。"""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from app.core import assets as asset_core
from app.core import importer
from app.core.util import new_id, now_iso
from app.store.db import Database

router = APIRouter()

ASSET_UPLOAD_SUFFIXES = {".docx", ".csv", ".xlsx", ".tmx", ".txt", ".md"}
MAX_UPLOAD_BYTES = 20 * 1024 * 1024


class PathRequest(BaseModel):
    path: str = Field(min_length=1, max_length=1000)


class AssetMark(BaseModel):
    reviewed: bool | None = None
    blacklisted: bool | None = None


def _resolve(payload: PathRequest) -> Path:
    try:
        path = Path(payload.path).expanduser().resolve()
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail="这个路径看不懂") from exc
    if not path.is_dir():
        raise HTTPException(status_code=400, detail="路径不存在，或者不是文件夹")
    return path


@router.post("/assets/scan")
def scan_folder(payload: PathRequest, request: Request) -> dict:
    root = _resolve(payload)
    files, truncated_files = importer.scan_folder(root)
    assets, stats = importer.build_assets(files, truncated_files=truncated_files)
    samples = [
        {
            "tier": asset.tier,
            "source": asset.source_text[:70],
            "target": asset.target_text[:70],
            "path": asset.source_path,
        }
        for asset in assets[:5]
    ]
    return {"root": str(root), "stats": stats, "samples": samples}


def _store_assets(db: Database, assets: list, file_count: int, label: str) -> dict:
    batch_id = new_id("bat")
    now = now_iso()
    inserted = 0
    skipped = 0
    with db.session() as conn:
        conn.execute(
            "INSERT INTO asset_batches (id, root, status, file_count, pair_count, created_at)"
            " VALUES (?, ?, 'done', ?, ?, ?)",
            (batch_id, label, file_count, len(assets), now),
        )
        for asset in assets:
            digest = asset_core.content_hash(asset.source_text, asset.target_text)
            if conn.execute("SELECT 1 FROM assets WHERE source_hash = ?", (digest,)).fetchone():
                skipped += 1
                continue
            cursor = conn.execute(
                "INSERT INTO assets (batch_id, tier, source_text, target_text, source_path,"
                " source_hash, score, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    batch_id,
                    asset.tier,
                    asset.source_text,
                    asset.target_text,
                    asset.source_path,
                    digest,
                    asset.score,
                    now,
                ),
            )
            conn.execute(
                "INSERT INTO assets_fts (rowid, tokens) VALUES (?, ?)",
                (
                    cursor.lastrowid,
                    asset_core.index_text(asset.source_text + "\n" + asset.target_text),
                ),
            )
            inserted += 1
    return {"batch_id": batch_id, "inserted": inserted, "skipped": skipped}


@router.post("/assets/upload", status_code=201)
async def upload_assets(request: Request, files: list[UploadFile] = File(...)) -> dict:
    """拖拽导入：文件先落到临时目录，复用扫描与组对逻辑，完成后清掉临时文件。"""
    db: Database = request.app.state.db
    settings = request.app.state.settings
    temp = settings.root / "cache" / "asset-upload"
    shutil.rmtree(temp, ignore_errors=True)
    temp.mkdir(parents=True, exist_ok=True)
    saved = 0
    try:
        for index, upload in enumerate(files):
            name = Path(upload.filename or "file").name
            if Path(name).suffix.lower() not in ASSET_UPLOAD_SUFFIXES:
                continue
            data = await upload.read()
            if not data or len(data) > MAX_UPLOAD_BYTES:
                continue
            (temp / f"{index}-{name}").write_bytes(data)
            saved += 1
        if not saved:
            raise HTTPException(status_code=400, detail="没有可识别的文件（docx/csv/xlsx/tmx/txt/md）")
        found, truncated = importer.scan_folder(temp)
        assets, stats = importer.build_assets(found, truncated_files=truncated)
        if not assets:
            raise HTTPException(status_code=400, detail="扫到了文件，但没组出句对或样本")
        result = _store_assets(db, assets, len(found), "拖拽导入")
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    return {**result, "stats": stats}



@router.post("/assets/import", status_code=201)
def import_folder(payload: PathRequest, request: Request) -> dict:
    db: Database = request.app.state.db
    root = _resolve(payload)
    files, truncated_files = importer.scan_folder(root)
    if not files:
        raise HTTPException(status_code=400, detail="这个文件夹里没有能识别的文件（docx/csv/xlsx/tmx/txt/md）")
    assets, stats = importer.build_assets(files, truncated_files=truncated_files)
    if not assets:
        raise HTTPException(status_code=400, detail="扫到了文件，但没组出句对或样本")

    result = _store_assets(db, assets, len(files), str(root))
    return {**result, "stats": stats}


@router.get("/assets/batches")
def list_batches(request: Request) -> list[dict]:
    db: Database = request.app.state.db
    with db.session() as conn:
        rows = conn.execute(
            """
            SELECT b.*, (SELECT COUNT(*) FROM assets a WHERE a.batch_id = b.id) AS asset_count
            FROM asset_batches b ORDER BY b.created_at DESC LIMIT 50
            """
        ).fetchall()
    return [dict(row) for row in rows]


@router.delete("/assets/batches/{batch_id}")
def undo_batch(batch_id: str, request: Request) -> dict:
    db: Database = request.app.state.db
    with db.session() as conn:
        row = conn.execute("SELECT * FROM asset_batches WHERE id = ?", (batch_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="找不到这一批")
        ids = [item["id"] for item in conn.execute(
            "SELECT id FROM assets WHERE batch_id = ?", (batch_id,)
        ).fetchall()]
        for asset_id in ids:
            conn.execute("DELETE FROM assets_fts WHERE rowid = ?", (asset_id,))
        conn.execute("DELETE FROM assets WHERE batch_id = ?", (batch_id,))
        conn.execute("UPDATE asset_batches SET status = 'undone' WHERE id = ?", (batch_id,))
    return {"batch_id": batch_id, "removed": len(ids)}


@router.get("/assets/search")
def search_assets(request: Request, q: str, limit: int = 20) -> list[dict]:
    query = (q or "").strip()
    if not query:
        raise HTTPException(status_code=400, detail="查询词不能为空")
    limit = max(1, min(limit, 50))
    db: Database = request.app.state.db
    match = asset_core.match_query(query)

    with db.session() as conn:
        rows = []
        if match:
            try:
                rows = conn.execute(
                    """
                    SELECT a.id, a.tier, a.source_text, a.target_text, a.source_path, a.score,
                           bm25(assets_fts) AS rank
                    FROM assets_fts JOIN assets a ON a.id = assets_fts.rowid
                    WHERE assets_fts MATCH ? AND a.blacklisted = 0
                    ORDER BY rank LIMIT ?
                    """,
                    (match, limit),
                ).fetchall()
            except sqlite3.OperationalError:
                rows = []
        if not rows:
            rows = conn.execute(
                """
                SELECT a.id, a.tier, a.source_text, a.target_text, a.source_path, a.score, 0 AS rank
                FROM assets a
                WHERE (a.source_text LIKE ? OR a.target_text LIKE ?) AND a.blacklisted = 0
                ORDER BY a.id DESC LIMIT ?
                """,
                (f"%{query}%", f"%{query}%", limit),
            ).fetchall()

    results = []
    for row in rows:
        source = row["source_text"]
        target = row["target_text"]
        snippet = asset_core.snippet(source, query)
        if query.lower() not in source.lower() and not any(
            run in source for run in asset_core.HAN_RUN_RE.findall(query)
        ):
            snippet = asset_core.snippet(target, query)
        results.append(
            {
                "id": row["id"],
                "tier": row["tier"],
                "snippet": snippet,
                "source_text": source[:400],
                "target_text": target[:400],
                "path": row["source_path"],
                "score": row["score"],
            }
        )
    return results


@router.post("/assets/{asset_id}/mark")
def mark_asset(asset_id: int, payload: AssetMark, request: Request) -> dict:
    db: Database = request.app.state.db
    fields: dict[str, object] = {}
    if payload.reviewed is not None:
        fields["reviewed"] = int(payload.reviewed)
    if payload.blacklisted is not None:
        fields["blacklisted"] = int(payload.blacklisted)
    with db.session() as conn:
        row = conn.execute("SELECT * FROM assets WHERE id = ?", (asset_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="找不到这条老底")
        if fields:
            assignments = ", ".join(f"{key} = ?" for key in fields)
            conn.execute(
                f"UPDATE assets SET {assignments} WHERE id = ?",
                [*fields.values(), asset_id],
            )
        row = conn.execute("SELECT * FROM assets WHERE id = ?", (asset_id,)).fetchone()
    return {
        "id": row["id"],
        "reviewed": bool(row["reviewed"]),
        "blacklisted": bool(row["blacklisted"]),
    }
