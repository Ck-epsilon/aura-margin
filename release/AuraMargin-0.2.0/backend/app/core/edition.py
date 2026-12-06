"""版本能力：Standard 用程序匹配，Pro 才开 AI 识别与 AI 优化。

原则：Standard 也能完整干活（导入、翻译、检查、导出、术语与老底的程序匹配），
Pro 把「需要模型参与的判断」打开，并且这些结果一律作为建议，人工确认后才生效。
"""

from __future__ import annotations

from fastapi import HTTPException, Request

STANDARD = "standard"
PRO = "pro"

LABELS = {STANDARD: "Standard", PRO: "Pro"}


def capabilities(edition: str) -> dict:
    pro = edition == PRO
    return {
        "program_terms": True,
        "program_assets": True,
        "builtin_prompts": True,
        "custom_prompt": pro,
        "ai_terms": pro,
        "ai_assets": pro,
        "ai_prompt": pro,
    }


def resolve(db, default: str) -> str:
    """测试版允许在界面上切换：settings 表里的覆盖优先，其次才是启动参数。"""
    from app.store.preferences import read_edition_override

    return read_edition_override(db) or default


def edition_of(request: Request) -> str:
    return resolve(request.app.state.db, request.app.state.settings.edition)


def require_pro(request: Request, feature: str) -> None:
    if edition_of(request) != PRO:
        raise HTTPException(
            status_code=403,
            detail=f"「{feature}」是 Pro 功能：当前是 Standard 版，程序匹配照常可用，AI 识别不可用",
        )
