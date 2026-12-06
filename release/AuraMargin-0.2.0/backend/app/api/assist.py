"""Pro 版 AI 辅助接口：术语抽取、老底匹配、提示词优化。

Standard 版请求这些接口会得到 403，并说明「程序匹配可用、AI 识别不可用」。
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.core.assets import query_term
from app.core.edition import require_pro
from app.llm.assist import match_assets, optimize_prompt, suggest_terms
from app.llm.gateway import LlmError
from app.llm.prompts import preset_by_id
from app.store.db import Database

router = APIRouter()


class TermRequest(BaseModel):
    document_id: str = Field(min_length=1, max_length=40)
    limit: int = Field(default=12, ge=1, le=30)


class MatchRequest(BaseModel):
    segment_id: int
    limit: int = Field(default=5, ge=1, le=10)


class PromptRequest(BaseModel):
    preset: str = Field(default="general", max_length=40)
    custom: str = Field(default="", max_length=2000)


def _gateway(request: Request):
    try:
        return request.app.state.llm_factory()
    except LlmError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/assist/terms")
def assist_terms(payload: TermRequest, request: Request) -> dict:
    require_pro(request, "AI 术语抽取")
    db: Database = request.app.state.db
    with db.session() as conn:
        rows = conn.execute(
            "SELECT source_text FROM segments WHERE document_id = ? ORDER BY seq_index",
            (payload.document_id,),
        ).fetchall()
        existing = {
            row["source_term"]
            for row in conn.execute("SELECT source_term FROM glossary").fetchall()
        }
    text = "\n".join(row["source_text"] for row in rows if row["source_text"].strip())
    if len(text) < 10:
        raise HTTPException(status_code=400, detail="这个文档没有足够的原文可供抽取")
    gateway = _gateway(request)
    try:
        terms = suggest_terms(gateway, text[:8000], limit=payload.limit, existing=existing)
    except LlmError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"terms": terms, "model": gateway.model, "scanned": len(text)}


def _candidates(db: Database, source_text: str, limit: int = 8) -> list[dict]:
    term = query_term(source_text) or source_text.strip()[:10]
    with db.session() as conn:
        rows = []
        if term:
            rows = conn.execute(
                "SELECT id, source_text, target_text FROM assets WHERE blacklisted = 0"
                " AND (source_text LIKE ? OR target_text LIKE ?) ORDER BY id DESC LIMIT ?",
                (f"%{term}%", f"%{term}%", limit),
            ).fetchall()
        if not rows:
            rows = conn.execute(
                "SELECT id, source_text, target_text FROM assets WHERE blacklisted = 0"
                " ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
    return [dict(row) for row in rows]


@router.post("/assist/match")
def assist_match(payload: MatchRequest, request: Request) -> dict:
    require_pro(request, "AI 老底匹配")
    db: Database = request.app.state.db
    with db.session() as conn:
        row = conn.execute(
            "SELECT source_text FROM segments WHERE id = ?", (payload.segment_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="找不到这个段落")
    source_text = row["source_text"].strip()
    if not source_text:
        raise HTTPException(status_code=400, detail="这一段没有原文")

    candidates = _candidates(db, source_text)
    if not candidates:
        return {"matches": [], "candidates": 0, "message": "老底里还没有可参考的句对"}
    gateway = _gateway(request)
    try:
        matches = match_assets(gateway, source_text, candidates, limit=payload.limit)
    except LlmError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"matches": matches, "candidates": len(candidates), "model": gateway.model}


@router.post("/assist/prompt")
def assist_prompt(payload: PromptRequest, request: Request) -> dict:
    require_pro(request, "AI 提示词优化")
    draft = payload.custom.strip()
    if not draft:
        raise HTTPException(status_code=400, detail="先写一版草稿，再让 AI 优化")
    gateway = _gateway(request)
    preset = preset_by_id(payload.preset)
    try:
        text = optimize_prompt(gateway, preset["name"], draft)
    except LlmError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    if not text:
        raise HTTPException(status_code=502, detail="模型没有返回可用的提示词")
    return {"text": text, "model": gateway.model}
