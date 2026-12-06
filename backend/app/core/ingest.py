"""把一份文档收进任务：落盘、切段、写库。上传接口和邮件建单共用这份逻辑。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from app.core.util import new_id, now_iso
from app.documents import INGEST_SUFFIXES, parse_document
from app.documents.common import Block
from app.store.db import Database
from app.store.files import relative_to_root, save_upload


class IngestError(Exception):
    pass


def block_note(block: Block) -> str | None:
    if block.blocked_reason:
        return f"{block.blocked_reason}，交稿时保留原文"
    if block.mixed_format:
        return "段内有多种格式，回写会合并为第一种"
    return None


def ingest_document(db: Database, settings, job_id: str, filename: str, data: bytes) -> dict:
    suffix = Path(filename).suffix.lower()
    if suffix not in INGEST_SUFFIXES:
        raise IngestError("目前只支持 .docx / .xlsx / .pptx / .pdf 文件")

    digest = hashlib.sha256(data).hexdigest()
    with db.session() as conn:
        existing = conn.execute(
            "SELECT id FROM documents WHERE job_id = ? AND content_hash = ?",
            (job_id, digest),
        ).fetchone()
        if existing is None:
            # 迁移前上传的文档 content_hash 为空：按文件内容补算一次，识别出重复。
            legacy = conn.execute(
                "SELECT id, rel_path FROM documents WHERE job_id = ? AND content_hash = ''",
                (job_id,),
            ).fetchall()
            for row in legacy:
                legacy_path = settings.root / row["rel_path"]
                try:
                    if hashlib.sha256(legacy_path.read_bytes()).hexdigest() != digest:
                        continue
                except OSError:
                    continue
                conn.execute(
                    "UPDATE documents SET content_hash = ? WHERE id = ?",
                    (digest, row["id"]),
                )
                existing = row
                break
    if existing is not None:
        return {
            "document_id": existing["id"],
            "segment_count": 0,
            "flags": [],
            "filename": filename,
            "duplicate": True,
        }

    path = save_upload(settings, job_id, filename, data)
    try:
        parsed = parse_document(path)
    except Exception as exc:
        path.unlink(missing_ok=True)
        raise IngestError("这个文档打不开，可能已损坏或被加密") from exc

    document_id = new_id("doc")
    now = now_iso()
    with db.session() as conn:
        conn.execute(
            "INSERT INTO documents (id, job_id, role, filename, rel_path, format, flags,"
            " content_hash, created_at) VALUES (?, ?, 'source', ?, ?, ?, ?, ?, ?)",
            (
                document_id,
                job_id,
                path.name,
                relative_to_root(settings, path),
                suffix.lstrip("."),
                json.dumps(parsed.flags, ensure_ascii=False),
                digest,
                now,
            ),
        )
        conn.executemany(
            "INSERT INTO segments (document_id, anchor, seq_index, kind, source_text, target_text,"
            " ai_draft_text, note, updated_at) VALUES (?, ?, ?, ?, ?, '', '', ?, ?)",
            [
                (document_id, block.anchor, index, block.kind, block.text, block_note(block), now)
                for index, block in enumerate(parsed.blocks)
            ],
        )
        conn.execute("UPDATE jobs SET updated_at = ? WHERE id = ?", (now, job_id))

    return {
        "document_id": document_id,
        "segment_count": len(parsed.blocks),
        "flags": parsed.flags,
        "filename": path.name,
    }
