"""授权：查询、激活、自动续购开关、注销本机。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.core import license as license_core

router = APIRouter()


class ActivateRequest(BaseModel):
    token: str = Field(min_length=10, max_length=20000)


class AutoRenewRequest(BaseModel):
    enabled: bool


@router.get("/license")
def get_license(request: Request) -> dict:
    return license_core.status(request.app.state.settings.root)


@router.post("/license/activate")
def activate_license(payload: ActivateRequest, request: Request) -> dict:
    try:
        return license_core.activate(request.app.state.settings.root, payload.token)
    except license_core.LicenseError as exc:
        raise HTTPException(
            status_code=400, detail={"message": str(exc), "reason": exc.reason}
        ) from exc


@router.post("/license/auto-renew")
def auto_renew(payload: AutoRenewRequest, request: Request) -> dict:
    return license_core.set_auto_renew(request.app.state.settings.root, payload.enabled)


@router.post("/license/deactivate")
def deactivate_license(request: Request) -> dict:
    return license_core.deactivate(request.app.state.settings.root)
