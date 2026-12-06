from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from app.core import jobs as job_core
from app.core import qa
from app.core.ingest import IngestError, ingest_document
from app.core.util import now_iso
from app.documents import INGEST_SUFFIXES, counting
from app.documents import export_document as render_document
from app.documents.cache import parse_cached
from app.documents.common import ParsedDocument
from app.store.db import Database
from app.store.files import relative_to_root
from app.store.preferences import read_export_font

router = APIRouter()

MAX_UPLOAD_BYTES = 80 * 1024 * 1024


class SegmentUpdate(BaseModel):
    target_text: str = Field(default="", max_length=200_000)
    origin: str = Field(default="human", max_length=32)
    reviewed: bool | None = None
    expected_updated_at: str | None = Field(default=None, max_length=40)


class ReviewRequest(BaseModel):
    segment_ids: list[int] | None = None
    reviewed: bool = True


class DocumentUpdate(BaseModel):
    counting_rule_id: str = Field(default="", max_length=40)


class CountPreview(BaseModel):
    text: str = Field(default="", max_length=2_000_000)
    formula: str | None = None
    rule_id: str | None = None


def load_rule(db: Database, rule_id: str | None) -> dict:
    with db.session() as conn:
        if rule_id:
            row = conn.execute("SELECT * FROM counting_rules WHERE id = ?", (rule_id,)).fetchone()
        else:
            row = conn.execute("SELECT * FROM counting_rules WHERE is_default = 1").fetchone()
            if row is None:
                row = conn.execute("SELECT * FROM counting_rules ORDER BY id LIMIT 1").fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="找不到这个计数口径")
    return dict(row)


def document_row(db: Database, document_id: str) -> dict:
    with db.session() as conn:
        row = conn.execute("SELECT * FROM documents WHERE id = ?", (document_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="找不到这个文档")
    return dict(row)


def _target_texts(db: Database, document_id: str) -> list[str]:
    with db.session() as conn:
        rows = conn.execute(
            "SELECT target_text FROM segments WHERE document_id = ? ORDER BY seq_index",
            (document_id,),
        ).fetchall()
    return [row["target_text"] for row in rows]


def _count_payload(rule: dict, source_text: str, target_text: str) -> dict:
    source_counts = counting.count_text(source_text)
    target_counts = counting.count_text(target_text)
    return {
        "rule": {"id": rule["id"], "name": rule["name"], "formula": rule["formula"], "side": rule["side"]},
        "source": {
            "counts": source_counts,
            "value": str(counting.evaluate(rule["formula"], source_counts)),
        },
        "target": {
            "counts": target_counts,
            "value": str(counting.evaluate(rule["formula"], target_counts)),
        },
    }


@router.post("/jobs/{job_id}/documents", status_code=201)
async def upload_document(job_id: str, request: Request, file: UploadFile = File(...)) -> dict:
    settings = request.app.state.settings
    db: Database = request.app.state.db
    with db.session() as conn:
        exists = conn.execute("SELECT 1 FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if exists is None:
        raise HTTPException(status_code=404, detail="找不到这个任务")

    filename = file.filename or "upload.docx"
    if Path(filename).suffix.lower() not in INGEST_SUFFIXES:
        raise HTTPException(status_code=400, detail="目前只支持 .docx / .xlsx / .pptx / .pdf 文件")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="这个文件是空的")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="文件超过 80MB，暂时不支持")

    try:
        result = ingest_document(db, settings, job_id, filename, data)
    except IngestError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if not result.get("duplicate", False):
        job_core.record_event(db, job_id, "import", f"导入 {filename}")
    return {
        "document": document_row(db, result["document_id"]),
        "segment_count": result["segment_count"],
        "flags": result["flags"],
        "duplicate": result.get("duplicate", False),
    }


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(document_id: str, request: Request) -> None:
    settings = request.app.state.settings
    db: Database = request.app.state.db
    document = document_row(db, document_id)
    path = settings.root / document["rel_path"]
    with db.session() as conn:
        conn.execute("DELETE FROM documents WHERE id = ?", (document_id,))
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


@router.patch("/documents/{document_id}")
def update_document(document_id: str, payload: DocumentUpdate, request: Request) -> dict:
    db: Database = request.app.state.db
    document_row(db, document_id)
    rule_id = payload.counting_rule_id.strip() or None
    if rule_id is not None:
        load_rule(db, rule_id)
    with db.session() as conn:
        conn.execute(
            "UPDATE documents SET counting_rule_id = ? WHERE id = ?", (rule_id, document_id)
        )
    return document_row(db, document_id)


@router.get("/documents/{document_id}/segments")
def list_segments(document_id: str, request: Request) -> list[dict]:
    db: Database = request.app.state.db
    document_row(db, document_id)
    with db.session() as conn:
        rows = conn.execute(
            "SELECT * FROM segments WHERE document_id = ? ORDER BY seq_index",
            (document_id,),
        ).fetchall()
    return [dict(row) for row in rows]


@router.patch("/segments/{segment_id}")
def update_segment(segment_id: int, payload: SegmentUpdate, request: Request) -> dict:
    db: Database = request.app.state.db
    now = now_iso()
    with db.session() as conn:
        row = conn.execute("SELECT * FROM segments WHERE id = ?", (segment_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="找不到这个段落")
        if payload.expected_updated_at and row["updated_at"] != payload.expected_updated_at:
            raise HTTPException(
                status_code=409,
                detail={"message": "这一段已在别处改过", "current": dict(row)},
            )
        reviewed = int(payload.reviewed) if payload.reviewed is not None else row["reviewed"]
        text_changed = row["target_text"] != payload.target_text
        if text_changed and payload.reviewed is None:
            reviewed = 0  # 改过译文就不再算已审
        if row["target_text"] == payload.target_text and reviewed == row["reviewed"]:
            return dict(row)
        if text_changed:
            revision_no = conn.execute(
                "SELECT COALESCE(MAX(revision_no), 0) AS value FROM segment_revisions WHERE segment_id = ?",
                (segment_id,),
            ).fetchone()["value"]
            conn.execute(
                "INSERT INTO segment_revisions (segment_id, revision_no, text, origin, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (segment_id, revision_no + 1, payload.target_text, payload.origin, now),
            )
        conn.execute(
            "UPDATE segments SET target_text = ?, reviewed = ?, updated_at = ? WHERE id = ?",
            (payload.target_text, reviewed, now, segment_id),
        )
        updated = conn.execute("SELECT * FROM segments WHERE id = ?", (segment_id,)).fetchone()
    return dict(updated)


@router.post("/documents/{document_id}/review")
def review_segments(document_id: str, payload: ReviewRequest, request: Request) -> dict:
    db: Database = request.app.state.db
    document_row(db, document_id)
    reviewed = 1 if payload.reviewed else 0
    now = now_iso()
    with db.session() as conn:
        if payload.segment_ids:
            placeholders = ",".join("?" for _ in payload.segment_ids)
            conn.execute(
                f"UPDATE segments SET reviewed = ?, updated_at = ? WHERE document_id = ?"
                f" AND id IN ({placeholders})"
                + (" AND TRIM(target_text) <> ''" if reviewed else ""),
                [reviewed, now, document_id, *payload.segment_ids],
            )
        else:
            conn.execute(
                "UPDATE segments SET reviewed = ?, updated_at = ? WHERE document_id = ?"
                + (" AND TRIM(target_text) <> ''" if reviewed else ""),
                (reviewed, now, document_id),
            )
        row = conn.execute(
            "SELECT COUNT(*) AS total, COALESCE(SUM(reviewed), 0) AS reviewed"
            " FROM segments WHERE document_id = ?",
            (document_id,),
        ).fetchone()
    return {"total": row["total"], "reviewed": row["reviewed"]}


@router.post("/documents/{document_id}/export")
def export_document(
    document_id: str,
    request: Request,
    force: bool = False,
    reviewed_only: bool = False,
    mode: str = "translation",
) -> dict:
    if mode not in ("translation", "bilingual"):
        raise HTTPException(status_code=400, detail="导出模式只能是 translation 或 bilingual")
    settings = request.app.state.settings
    db: Database = request.app.state.db
    document = document_row(db, document_id)
    source_path = settings.root / document["rel_path"]
    if not source_path.exists():
        raise HTTPException(status_code=410, detail="原始文件不见了，可能被移动或删除")

    try:
        parsed = parse_cached(source_path, settings.root / "cache" / "parse")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"读不了原始文件：{exc}") from exc

    facts = _document_facts(db, document_id, parsed)
    with db.session() as conn:
        segment_rows = [
            dict(row)
            for row in conn.execute(
                "SELECT * FROM segments WHERE document_id = ? ORDER BY seq_index",
                (document_id,),
            ).fetchall()
        ]
    rows = [
        row
        for row in segment_rows
        if row["target_text"].strip() and (not reviewed_only or row["reviewed"])
    ]
    with db.session() as conn:
        terms = [dict(row) for row in conn.execute("SELECT * FROM glossary ORDER BY source_term")]
    report = qa.check(
        parsed.blocks, rows, json.loads(document["flags"] or "[]"), terms
    )
    blocking = [
        item
        for item in report["issues"]
        if item["kind"] in {"number", "placeholder", "link"}
    ]
    if blocking and not force:
        raise HTTPException(
            status_code=409,
            detail={
                "message": f"有 {len(blocking)} 处数字/占位符/链接与原文不一致，检查后再导出",
                "issues": blocking[:20],
                **facts,
            },
        )
    if facts["untranslated"] and not force and not reviewed_only and mode == "translation":
        raise HTTPException(status_code=409, detail=facts)

    texts = {row["anchor"]: row["target_text"] for row in rows}
    if reviewed_only and not texts:
        raise HTTPException(status_code=400, detail="没有标记为已审的译文，先把段落标成已审再导出")
    if not texts:
        raise HTTPException(status_code=400, detail="还没有任何译文，先翻一段再导出")

    output_dir = source_path.parent.parent / "output"
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    label = "对照" if mode == "bilingual" else "译文"
    base = f"{source_path.stem}_{label}-{stamp}"
    destination = output_dir / f"{base}{source_path.suffix}"
    index = 2
    while destination.exists():
        destination = output_dir / f"{base}-{index}{source_path.suffix}"
        index += 1
    try:
        report = render_document(
            source_path, destination, texts, font=read_export_font(db), mode=mode
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"导出失败：{exc}") from exc

    job_core.record_event(
        db, document["job_id"], "export", f"导出 {mode} · {destination.name}"
    )
    return {
        "path": str(destination),
        "rel_path": relative_to_root(settings, destination),
        "report": report.to_dict(),
        "mode": mode,
    }


def _document_facts(db: Database, document_id: str, parsed: ParsedDocument) -> dict:
    """导出前的体检数字：有多少段没翻、多少段格式会合并、多少段会被跳过。"""
    with db.session() as conn:
        rows = conn.execute(
            "SELECT target_text FROM segments WHERE document_id = ?", (document_id,)
        ).fetchall()
    total = len(rows)
    translated = sum(1 for row in rows if row["target_text"].strip())
    return {
        "total": total,
        "translated": translated,
        "untranslated": total - translated,
        "risky": sum(1 for block in parsed.blocks if block.mixed_format),
        "blocked": sum(1 for block in parsed.blocks if block.blocked_reason),
    }


@router.get("/documents/{document_id}/check")
def check_document(document_id: str, request: Request) -> dict:
    settings = request.app.state.settings
    db: Database = request.app.state.db
    document = document_row(db, document_id)
    path = settings.root / document["rel_path"]
    if not path.exists():
        raise HTTPException(status_code=410, detail="原始文件不见了，可能被移动或删除")
    try:
        parsed = parse_cached(path, settings.root / "cache" / "parse")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"读不了原始文件：{exc}") from exc

    with db.session() as conn:
        rows = conn.execute(
            "SELECT * FROM segments WHERE document_id = ? ORDER BY seq_index",
            (document_id,),
        ).fetchall()
    flags = json.loads(document["flags"] or "[]")
    with db.session() as conn:
        terms = [dict(row) for row in conn.execute("SELECT * FROM glossary ORDER BY source_term")]
    return qa.check(parsed.blocks, [dict(row) for row in rows], flags, terms)


class ReplaceRequest(BaseModel):
    find: str = Field(min_length=1, max_length=200)
    replace: str = Field(default="", max_length=200)
    case_sensitive: bool = False
    dry_run: bool = True


@router.post("/documents/{document_id}/replace")
def replace_in_document(document_id: str, payload: ReplaceRequest, request: Request) -> dict:
    db: Database = request.app.state.db
    document_row(db, document_id)

    with db.session() as conn:
        rows = conn.execute(
            "SELECT id, anchor, seq_index, target_text FROM segments"
            " WHERE document_id = ? ORDER BY seq_index",
            (document_id,),
        ).fetchall()

    matches = []
    total = 0
    pattern = re.compile(
        re.escape(payload.find), 0 if payload.case_sensitive else re.IGNORECASE
    )
    for row in rows:
        text = row["target_text"] or ""
        if not text:
            continue
        count = len(pattern.findall(text))
        if not count:
            continue
        updated = pattern.sub(lambda _match: payload.replace, text)
        total += count
        matches.append(
            {
                "segment_id": row["id"],
                "anchor": row["anchor"],
                "before": text,
                "after": updated,
                "count": count,
            }
        )

    if payload.dry_run:
        return {
            "dry_run": True,
            "count": total,
            "segments": len(matches),
            "matches": matches[:20],
        }

    now = now_iso()
    with db.session() as conn:
        for match in matches:
            revision_no = conn.execute(
                "SELECT COALESCE(MAX(revision_no), 0) + 1 AS value FROM segment_revisions"
                " WHERE segment_id = ?",
                (match["segment_id"],),
            ).fetchone()["value"]
            conn.execute(
                "UPDATE segments SET target_text = ?, updated_at = ? WHERE id = ?",
                (match["after"], now, match["segment_id"]),
            )
            conn.execute(
                "INSERT INTO segment_revisions (segment_id, revision_no, text, origin, created_at)"
                " VALUES (?, ?, ?, 'replace-all', ?)",
                (match["segment_id"], revision_no, match["after"], now),
            )
    return {"dry_run": False, "count": total, "segments": len(matches)}


@router.get("/documents/{document_id}/count")
def count_document(document_id: str, request: Request, rule_id: str | None = None) -> dict:
    settings = request.app.state.settings
    db: Database = request.app.state.db
    document = document_row(db, document_id)
    if rule_id:
        rule = load_rule(db, rule_id)
    elif document.get("counting_rule_id"):
        rule = load_rule(db, document["counting_rule_id"])
    else:
        rule = load_rule(db, None)
    path = settings.root / document["rel_path"]
    if not path.exists():
        raise HTTPException(status_code=410, detail="原始文件不见了，可能被移动或删除")

    parsed = parse_cached(path, settings.root / "cache" / "parse")
    source_text = "\n".join(block.text for block in parsed.blocks)
    target_text = "\n".join(_target_texts(db, document_id))
    return _count_payload(rule, source_text, target_text)


@router.post("/count/preview")
def preview_count(payload: CountPreview, request: Request) -> dict:
    db: Database = request.app.state.db
    if payload.formula:
        try:
            counting.validate_formula(payload.formula)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        rule = {"id": "custom", "name": "自定义口径", "formula": payload.formula, "side": "source"}
    else:
        rule = load_rule(db, payload.rule_id)
    counts = counting.count_text(payload.text)
    return {
        "rule": {"id": rule["id"], "name": rule["name"], "formula": rule["formula"]},
        "counts": counts,
        "value": str(counting.evaluate(rule["formula"], counts)),
    }
