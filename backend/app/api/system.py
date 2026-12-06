"""系统维护：健康检查与备份。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.core import maintenance
from app.store.db import Database

router = APIRouter()


class RestoreRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)


@router.get("/system/health")
def health(request: Request) -> dict:
    return maintenance.health_report(request.app.state.db, request.app.state.settings)


@router.post("/system/backup", status_code=201)
def backup(request: Request) -> dict:
    db: Database = request.app.state.db
    try:
        return maintenance.create_backup(db, request.app.state.settings)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"备份失败：{exc}") from exc


@router.get("/system/backups")
def backups(request: Request) -> list[dict]:
    return maintenance.list_backups(request.app.state.settings)


@router.post("/system/backups/{name}/verify")
def verify(name: str, request: Request) -> dict:
    try:
        return maintenance.verify_backup(request.app.state.settings, name)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="找不到这个备份") from exc


@router.post("/system/restore", status_code=201)
def restore(payload: RestoreRequest, request: Request) -> dict:
    try:
        return maintenance.restore_to_folder(request.app.state.settings, payload.name)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="找不到这个备份") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
