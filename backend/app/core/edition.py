"""版本能力：Standard 用程序匹配，Pro 才开 AI 识别与 AI 优化。

原则：Standard 也能完整干活（导入、翻译、检查、导出、术语与老底的程序匹配），
Pro 把「需要模型参与的判断」打开，并且这些结果一律作为建议，人工确认后才生效。
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import HTTPException, Request

STANDARD = "standard"
PRO = "pro"

LABELS = {STANDARD: "Standard", PRO: "Pro"}

PRO_LICENSE_STATES = {"active", "expiring", "perpetual"}


def capabilities(edition: str) -> dict:
    pro = edition == PRO
    return {
        "program_terms": True,
        "program_assets": True,
        "builtin_prompts": True,
        "custom_prompt": pro,
        "ai_translate": pro,
        "ai_terms": pro,
        "ai_assets": pro,
        "ai_prompt": pro,
    }


def _license_grants_pro(root: Path | None) -> bool:
    if root is None:
        return False
    from app.core.license import status

    try:
        return status(root).get("state") in PRO_LICENSE_STATES
    except Exception:
        return False


def resolve(db, default: str, root: Path | None = None) -> str:
    """优先级：测试版覆盖 > 显式 Pro 启动 > 有效授权 > Standard。

    Standard 是默认值；没有有效授权时 AI 功能全部关闭。
    """
    from app.store.preferences import read_edition_override

    override = read_edition_override(db)
    if override:
        return override
    if default == PRO:
        return PRO
    if _license_grants_pro(root):
        return PRO
    return STANDARD


def edition_of(request: Request) -> str:
    root = request.app.state.settings.root
    return resolve(request.app.state.db, request.app.state.settings.edition, root)


def require_pro(request: Request, feature: str) -> None:
    if edition_of(request) != PRO:
        raise HTTPException(
            status_code=403,
            detail=f"「{feature}」是 Pro 功能：当前是 Standard 版，升级 Pro 后可用",
        )
