"""逐段与批量翻译。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.core import jobs as job_core
from app.core.edition import edition_of, require_pro
from app.core.termlock import LockResult, enforce
from app.core.terms import contains_term
from app.core.util import now_iso
from app.llm.gateway import LANGUAGE_NAMES, LlmError
from app.llm.prompts import compose, normalize_preset
from app.llm.service import translate_text
from app.store.db import Database
from app.store.preferences import read_prompt_config, read_translate_prefs

router = APIRouter()


class BatchRequest(BaseModel):
    limit: int = Field(default=10, ge=1, le=50)


def _prompt_system(
    db: Database,
    *,
    job_preset: str,
    job_text: str,
    source_lang: str,
    target_lang: str,
    custom_allowed: bool,
) -> str:
    """任务级覆盖优先；没覆盖就用全局设置。Standard 版没有自定义。"""
    config = read_prompt_config(db)
    if job_preset:
        preset, custom = normalize_preset(job_preset), job_text or ""
    else:
        preset, custom = config["preset"], config["custom"]
    if not custom_allowed:
        custom = ""
    return compose(
        source=LANGUAGE_NAMES.get(source_lang, source_lang),
        target=LANGUAGE_NAMES.get(target_lang, target_lang),
        preset_id=preset,
        custom_text=custom,
    )


def _glossary_for(db: Database, source_text: str) -> list[tuple[str, str]]:
    with db.session() as conn:
        rows = conn.execute("SELECT source_term, target_term FROM glossary").fetchall()
    terms = [
        (row["source_term"], row["target_term"])
        for row in rows
        if contains_term(source_text, row["source_term"])
    ]
    terms.sort(key=lambda pair: len(pair[0]), reverse=True)
    return terms


def _context_window(source_text: str, window: int) -> int:
    """标题类短句不送上下文：它们本来就靠自身就能译，送上下文反而容易被带跑。"""
    text = source_text.strip()
    if len(text) < 30 and not text.endswith((".", "。", "!", "！", "?", "？", ":", "：")):
        return 0
    return window


def _context(conn, document_id: str, seq_index: int, window: int = 1) -> tuple[str, str]:
    if window <= 0:
        return "", ""
    before = conn.execute(
        "SELECT source_text FROM segments WHERE document_id = ? AND seq_index < ?"
        " ORDER BY seq_index DESC LIMIT ?",
        (document_id, seq_index, window),
    ).fetchall()
    after = conn.execute(
        "SELECT source_text FROM segments WHERE document_id = ? AND seq_index > ?"
        " ORDER BY seq_index LIMIT ?",
        (document_id, seq_index, window),
    ).fetchall()
    return (
        "\n".join(row["source_text"] for row in reversed(before)),
        "\n".join(row["source_text"] for row in after),
    )


@router.post("/segments/{segment_id}/translate")
def translate_segment(segment_id: int, request: Request, preview: bool = False) -> dict:
    require_pro(request, "AI 翻译")
    db: Database = request.app.state.db
    try:
        gateway = request.app.state.llm_factory()
    except LlmError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    with db.session() as conn:
        row = conn.execute(
            """
            SELECT s.*, j.id AS job_id, j.source_lang, j.target_lang, j.prompt_preset, j.prompt_text
            FROM segments s
            JOIN documents d ON d.id = s.document_id
            JOIN jobs j ON j.id = d.job_id
            WHERE s.id = ?
            """,
            (segment_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="找不到这个段落")
        if not row["source_text"].strip():
            raise HTTPException(status_code=400, detail="这一段没有原文，不用翻译")
        window = read_translate_prefs(db)["context"]
        window = _context_window(row["source_text"], window)
        before, after = _context(conn, row["document_id"], row["seq_index"], window)

    glossary = _glossary_for(db, row["source_text"])
    lock_result: dict = {}

    def _finalize(text: str) -> str:
        lock = enforce(gateway, row["source_text"], text, glossary)
        lock_result["lock"] = lock
        return lock.text

    try:
        text, cached = translate_text(
            db,
            gateway,
            source_text=row["source_text"],
            before=before,
            after=after,
            source_lang=row["source_lang"],
            target_lang=row["target_lang"],
            glossary=glossary,
            prompt_system=_prompt_system(
                db,
                job_preset=row["prompt_preset"] or "",
                job_text=row["prompt_text"] or "",
                source_lang=row["source_lang"],
                target_lang=row["target_lang"],
                custom_allowed=edition_of(request) == "pro",
            ),
            finalize=_finalize,
        )
    except LlmError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    lock = lock_result.get("lock") or LockResult(text=text)

    if not preview:
        with db.session() as conn:
            conn.execute(
                "UPDATE segments SET target_text = ?, ai_draft_text = ?, reviewed = 0, updated_at = ?"
                " WHERE id = ?",
                (text, text, now_iso(), segment_id),
            )
            _record_ai_revision(conn, segment_id, text)
        job_core.record_event(db, row["job_id"], "translate", f"译了第 {row['seq_index'] + 1} 段")
    return {
        "text": text,
        "cached": cached,
        "preview": preview,
        "model": gateway.model,
        "term_lock": {
            "locked": lock.locked,
            "missing": lock.missing,
            "repaired": lock.repaired,
        },
    }


def _record_ai_revision(conn, segment_id: int, text: str) -> None:
    revision_no = conn.execute(
        "SELECT COALESCE(MAX(revision_no), 0) + 1 AS value FROM segment_revisions"
        " WHERE segment_id = ?",
        (segment_id,),
    ).fetchone()["value"]
    conn.execute(
        "INSERT INTO segment_revisions (segment_id, revision_no, text, origin, created_at)"
        " VALUES (?, ?, ?, 'ai', ?)",
        (segment_id, revision_no, text, now_iso()),
    )


@router.post("/documents/{document_id}/translate")
def translate_document(document_id: str, payload: BatchRequest, request: Request) -> dict:
    require_pro(request, "AI 翻译")
    db: Database = request.app.state.db
    try:
        gateway = request.app.state.llm_factory()
    except LlmError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    with db.session() as conn:
        document = conn.execute(
            "SELECT d.*, j.source_lang, j.target_lang, j.prompt_preset, j.prompt_text"
            " FROM documents d JOIN jobs j ON j.id = d.job_id WHERE d.id = ?",
            (document_id,),
        ).fetchone()
        if document is None:
            raise HTTPException(status_code=404, detail="找不到这个文档")
        rows = conn.execute(
            "SELECT * FROM segments WHERE document_id = ? AND TRIM(target_text) = ''"
            " AND TRIM(source_text) <> '' ORDER BY seq_index",
            (document_id,),
        ).fetchall()
        window = read_translate_prefs(db)["context"]
        pending = [
            (
                row,
                *_context(
                    conn,
                    document_id,
                    row["seq_index"],
                    _context_window(row["source_text"], window),
                ),
            )
            for row in rows[: payload.limit]
        ]

    translated = 0
    errors: list[dict] = []
    prompt_system = _prompt_system(
        db,
        job_preset=document["prompt_preset"] or "",
        job_text=document["prompt_text"] or "",
        source_lang=document["source_lang"],
        target_lang=document["target_lang"],
        custom_allowed=edition_of(request) == "pro",
    )
    repaired = 0
    unresolved: list[dict] = []
    for row, before, after in pending:
        glossary = _glossary_for(db, row["source_text"])
        lock_result: dict = {}

        def _finalize(text: str, source: str = row["source_text"], terms: list = glossary) -> str:
            lock = enforce(gateway, source, text, terms)
            lock_result["lock"] = lock
            return lock.text

        try:
            text, _cached = translate_text(
                db,
                gateway,
                source_text=row["source_text"],
                before=before,
                after=after,
                source_lang=document["source_lang"],
                target_lang=document["target_lang"],
                glossary=glossary,
                prompt_system=prompt_system,
                finalize=_finalize,
            )
        except LlmError as exc:
            errors.append({"anchor": row["anchor"], "message": str(exc)})
            if len(errors) >= 5:
                break
            continue
        lock = lock_result.get("lock") or LockResult(text=text)
        if lock.repaired:
            repaired += 1
        if lock.missing:
            unresolved.append({"anchor": row["anchor"], "missing": lock.missing})
        text = lock.text
        with db.session() as conn:
            conn.execute(
                "UPDATE segments SET target_text = ?, ai_draft_text = ?, reviewed = 0,"
                " updated_at = ? WHERE id = ?",
                (text, text, now_iso(), row["id"]),
            )
            _record_ai_revision(conn, row["id"], text)
        translated += 1

    return {
        "translated": translated,
        "remaining": max(0, len(rows) - translated),
        "total_missing": len(rows),
        "errors": errors,
        "term_lock": {"repaired": repaired, "unresolved": unresolved},
    }
