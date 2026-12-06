"""术语表：原文词 → 规定译法。"""

from __future__ import annotations

import csv
import io
from pathlib import Path

import openpyxl
from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from app.core.util import now_iso
from app.store.db import Database

router = APIRouter()

HEADER_WORDS = {"原文", "译文", "备注", "source", "target", "note"}
MAX_IMPORT_ROWS = 5000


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


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise HTTPException(status_code=400, detail="这个文件读不出文字，另存为 UTF-8 或 GBK 再试")


def _rows_from_csv(data: bytes) -> list[list[str]]:
    text = _decode(data)
    return [row for row in csv.reader(io.StringIO(text))]


def _rows_from_xlsx(data: bytes) -> list[list[str]]:
    workbook = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        rows: list[list[str]] = []
        for sheet in workbook.worksheets:
            for values in sheet.iter_rows(values_only=True):
                rows.append(["" if cell is None else str(cell) for cell in values])
                if len(rows) >= MAX_IMPORT_ROWS:
                    return rows
        return rows
    finally:
        workbook.close()


@router.post("/glossary/import")
async def import_terms(request: Request, file: UploadFile = File(...)) -> dict:
    db: Database = request.app.state.db
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="文件是空的")
    suffix = Path(file.filename or "").suffix.lower()
    if suffix in {".xlsx", ".xlsm"}:
        rows = _rows_from_xlsx(data)
    elif suffix in {".csv", ".txt"}:
        rows = _rows_from_csv(data)
    else:
        raise HTTPException(status_code=400, detail="只支持 .csv / .xlsx")

    imported = 0
    skipped = 0
    with db.session() as conn:
        for raw in rows:
            cells = [cell.strip() for cell in raw if cell is not None and cell.strip()]
            if len(cells) < 2:
                skipped += 1
                continue
            source, target = cells[0], cells[1]
            note = cells[2] if len(cells) > 2 else ""
            if source in HEADER_WORDS or target in HEADER_WORDS:
                skipped += 1
                continue
            if len(source) > 100 or len(target) > 100:
                skipped += 1
                continue
            conn.execute(
                "INSERT INTO glossary (source_term, target_term, note, created_at)"
                " VALUES (?, ?, ?, ?) ON CONFLICT(source_term) DO UPDATE SET"
                " target_term = excluded.target_term, note = excluded.note",
                (source, target, note[:300], now_iso()),
            )
            imported += 1
    return {"imported": imported, "skipped": skipped}
