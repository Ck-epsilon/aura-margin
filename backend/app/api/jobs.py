from __future__ import annotations

import shutil

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.core import jobs as job_core
from app.core.clients import ensure_client
from app.core.util import new_id, now_iso
from app.store.db import Database

router = APIRouter()


class EventNote(BaseModel):
    note: str = Field(default="", max_length=500)


class JobCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    client_name: str = Field(default="", max_length=120)
    source_lang: str = Field(default="en", max_length=16)
    target_lang: str = Field(default="zh", max_length=16)


class JobUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    client_name: str | None = Field(default=None, max_length=120)
    source_lang: str | None = Field(default=None, max_length=16)
    target_lang: str | None = Field(default=None, max_length=16)
    prompt_preset: str | None = Field(default=None, max_length=40)
    prompt_text: str | None = Field(default=None, max_length=2000)


def job_detail(db: Database, job_id: str) -> dict:
    with db.session() as conn:
        job = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if job is None:
            raise HTTPException(status_code=404, detail="找不到这个任务")
        documents = conn.execute(
            "SELECT id, filename, format, role, flags, counting_rule_id, created_at"
            " FROM documents WHERE job_id = ? ORDER BY created_at",
            (job_id,),
        ).fetchall()
    data = dict(job)
    data["documents"] = [dict(row) for row in documents]
    data["status_label"] = job_core.STATUS_LABELS.get(data["status"], data["status"])
    data["events"] = job_core.events(db, job_id)
    return data


@router.post("/jobs", status_code=201)
def create_job(payload: JobCreate, request: Request) -> dict:
    db: Database = request.app.state.db
    job_id = new_id("job")
    now = now_iso()
    client_id = ensure_client(db, payload.client_name)
    with db.session() as conn:
        conn.execute(
            "INSERT INTO jobs (id, title, client_name, client_id, status, source_lang, target_lang,"
            " created_at, updated_at) VALUES (?, ?, ?, ?, 'NEW_INQUIRY', ?, ?, ?, ?)",
            (
                job_id,
                payload.title.strip(),
                payload.client_name.strip(),
                client_id,
                payload.source_lang,
                payload.target_lang,
                now,
                now,
            ),
        )
    return job_detail(db, job_id)


@router.get("/jobs")
def list_jobs(
    request: Request,
    q: str = "",
    status: str = "",
    limit: int = 100,
    offset: int = 0,
) -> list[dict]:
    db: Database = request.app.state.db
    clauses = []
    params: list[object] = []
    keyword = q.strip()
    if keyword:
        clauses.append("(j.title LIKE ? OR j.client_name LIKE ?)")
        params.extend([f"%{keyword}%", f"%{keyword}%"])
    if status.strip():
        clauses.append("j.status = ?")
        params.append(status.strip())
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.extend([max(1, min(500, limit)), max(0, offset)])
    with db.session() as conn:
        rows = conn.execute(
            f"""
            SELECT j.*, (SELECT COUNT(*) FROM documents d WHERE d.job_id = j.id) AS document_count
            FROM jobs j
            {where}
            ORDER BY j.created_at DESC
            LIMIT ? OFFSET ?
            """,
            params,
        ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["status_label"] = job_core.STATUS_LABELS.get(item["status"], item["status"])
        result.append(item)
    return result


@router.patch("/jobs/{job_id}")
def update_job(job_id: str, payload: JobUpdate, request: Request) -> dict:
    db: Database = request.app.state.db
    with db.session() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="找不到这个任务")

    fields: dict[str, object] = {}
    if payload.title is not None:
        fields["title"] = payload.title.strip()
    if payload.source_lang:
        fields["source_lang"] = payload.source_lang
    if payload.target_lang:
        fields["target_lang"] = payload.target_lang
    if payload.client_name is not None:
        name = payload.client_name.strip()
        fields["client_name"] = name
        fields["client_id"] = ensure_client(db, name)
    if payload.prompt_preset is not None:
        from app.llm.prompts import normalize_preset

        value = payload.prompt_preset.strip()
        fields["prompt_preset"] = normalize_preset(value) if value else ""
    if payload.prompt_text is not None:
        fields["prompt_text"] = payload.prompt_text.strip()
    if not fields:
        return job_detail(db, job_id)
    fields["updated_at"] = now_iso()
    assignments = ", ".join(f"{key} = ?" for key in fields)
    with db.session() as conn:
        conn.execute(
            f"UPDATE jobs SET {assignments} WHERE id = ?",
            [*fields.values(), job_id],
        )
    return job_detail(db, job_id)


@router.delete("/jobs/{job_id}", status_code=204)
def delete_job(job_id: str, request: Request) -> None:
    settings = request.app.state.settings
    db: Database = request.app.state.db
    with db.session() as conn:
        row = conn.execute("SELECT id FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="找不到这个任务")
    for folder in settings.jobs_dir.glob(f"*/{job_id}"):
        shutil.rmtree(folder, ignore_errors=True)
    with db.session() as conn:
        conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))


@router.get("/jobs/{job_id}")
def get_job(job_id: str, request: Request) -> dict:
    return job_detail(request.app.state.db, job_id)


def _transition(action, job_id: str, payload: EventNote, request: Request) -> dict:
    db: Database = request.app.state.db
    try:
        job = action(db, job_id, payload.note)
    except job_core.TransitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return job_detail(db, job["id"])


@router.post("/jobs/{job_id}/rework")
def rework_job(job_id: str, payload: EventNote, request: Request) -> dict:
    return _transition(job_core.rework, job_id, payload, request)


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str, payload: EventNote, request: Request) -> dict:
    return _transition(job_core.cancel, job_id, payload, request)


@router.post("/jobs/{job_id}/write-off")
def write_off_job(job_id: str, payload: EventNote, request: Request) -> dict:
    return _transition(job_core.write_off, job_id, payload, request)


@router.get("/jobs/{job_id}/events")
def job_events(job_id: str, request: Request) -> list[dict]:
    return job_core.events(request.app.state.db, job_id)
