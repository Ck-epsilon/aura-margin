"""术语表：原文词 → 规定译法。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.core.util import now_iso
from app.store.db import Database

router = APIRouter()


class TermUpdate(BaseModel):
    source_term: str = Field(min_length=1, max_length=100)
    target_term: str = Field(min_length=1, max_length=100)
    note: str = Field(default="", max_length=300)


def load_terms(db: Database) -> list[dict]:
    with db.session() as conn:
        rows = conn.execute("SELECT * FROM glossary ORDER BY source_term").fetchall()
    return [dict(row) for row in rows]


@router.get("/glossary")
def list_terms(request: Request) -> list[dict]:
    return load_terms(request.app.state.db)


@router.put("/glossary")
def upsert_term(payload: TermUpdate, request: Request) -> dict:
    db: Database = request.app.state.db
    source = payload.source_term.strip()
    target = payload.target_term.strip()
    if not source or not target:
        raise HTTPException(status_code=400, detail="原文和译法都要填")
    with db.session() as conn:
        conn.execute(
            "INSERT INTO glossary (source_term, target_term, note, created_at) VALUES (?, ?, ?, ?)"
            " ON CONFLICT(source_term) DO UPDATE SET target_term = excluded.target_term,"
            " note = excluded.note",
            (source, target, payload.note.strip(), now_iso()),
        )
        row = conn.execute("SELECT * FROM glossary WHERE source_term = ?", (source,)).fetchone()
    return dict(row)


@router.delete("/glossary/{term_id}")
def delete_term(term_id: int, request: Request) -> dict:
    db: Database = request.app.state.db
    with db.session() as conn:
        row = conn.execute("SELECT * FROM glossary WHERE id = ?", (term_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="找不到这条术语")
        conn.execute("DELETE FROM glossary WHERE id = ?", (term_id,))
    return {"deleted": term_id}
