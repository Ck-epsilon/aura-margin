from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.core.util import now_iso
from app.documents import counting
from app.llm.gateway import LlmError
from app.llm.service import SECRET_KEY, key_hint, read_config, write_config
from app.core.edition import LABELS, capabilities, require_pro, resolve
from app.llm.gateway import LlmError, LlmGateway
from app.llm.providers import all_providers, provider_for_base_url
from app.llm.prompts import PRESETS as PROMPT_PRESETS
from app.llm.thinking import clamp
from app.store.db import Database
from app.store.preferences import (
    SIZE_RANGE,
    read_export_font,
    read_mail_auto,
    read_prompt_config,
    read_translate_prefs,
    write_edition_override,
    write_export_font,
    write_mail_auto,
    write_prompt_config,
    write_translate_prefs,
)

router = APIRouter()


class LlmUpdate(BaseModel):
    base_url: str = Field(default="", max_length=300)
    model: str = Field(default="", max_length=120)
    api_key: str | None = Field(default=None, max_length=200)
    temperature: float = Field(default=0.2, ge=0, le=1.5)
    provider: str = Field(default="custom", max_length=40)
    thinking: str = Field(default="auto", max_length=12)
    reasoning_effort: str = Field(default="", max_length=12)


class RuleUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    formula: str = Field(min_length=1, max_length=400)
    description: str = Field(default="", max_length=400)
    is_default: bool = False


class ExportFontUpdate(BaseModel):
    family: str = Field(default="", max_length=60)
    size_pt: float | None = None


class MailAutoUpdate(BaseModel):
    enabled: bool = False
    interval_minutes: int = Field(default=5, ge=1, le=1440)


class TranslateUpdate(BaseModel):
    context: int = Field(default=1, ge=0, le=3)


class PromptUpdate(BaseModel):
    preset: str = Field(default="general", max_length=40)
    custom: str = Field(default="", max_length=2000)


class EditionUpdate(BaseModel):
    name: str = Field(default="standard", pattern="^(standard|pro)$")


def _rules(db: Database) -> list[dict]:
    with db.session() as conn:
        rows = conn.execute(
            "SELECT * FROM counting_rules ORDER BY is_default DESC, id"
        ).fetchall()
    return [dict(row) for row in rows]


@router.get("/settings")
def get_settings(request: Request) -> dict:
    settings = request.app.state.settings
    db: Database = request.app.state.db
    rules = _rules(db)
    default = next((rule["id"] for rule in rules if rule["is_default"]), rules[0]["id"] if rules else None)
    return {
        "workspace": str(settings.root),
        "port": settings.port,
        "variables": list(counting.VARIABLES),
        "rules": rules,
        "default_rule_id": default,
        "export_font": read_export_font(db),
        "llm": _llm_view(request),
        "llm_providers": all_providers(),
        "mail_auto": read_mail_auto(db),
        "translate": read_translate_prefs(db),
        "prompt": read_prompt_config(db),
        "prompt_presets": PROMPT_PRESETS,
        "edition": _edition_view(request),
    }


def _edition_view(request: Request) -> dict:
    db = request.app.state.db
    root = request.app.state.settings.root
    edition = resolve(db, request.app.state.settings.edition, root)
    return {
        "name": edition,
        "label": LABELS.get(edition, ""),
        "capabilities": capabilities(edition),
        "switchable": os.environ.get("AURA_MARGIN_EDITION_SWITCH", "").strip() == "1",
        "default": request.app.state.settings.edition,
    }


@router.put("/settings/edition")
def update_edition(payload: EditionUpdate, request: Request) -> dict:
    if os.environ.get("AURA_MARGIN_EDITION_SWITCH", "").strip() != "1":
        raise HTTPException(status_code=403, detail="正式版锁定版本，升级 Pro 需授权")
    db = request.app.state.db
    write_edition_override(db, payload.name)
    return _edition_view(request)


@router.get("/settings/prompt")
def get_prompt(request: Request) -> dict:
    return read_prompt_config(request.app.state.db)


@router.put("/settings/prompt")
def update_prompt(payload: PromptUpdate, request: Request) -> dict:
    from app.core.edition import edition_of

    caps = capabilities(edition_of(request))
    if payload.custom.strip() and not caps["custom_prompt"]:
        raise HTTPException(
            status_code=403,
            detail="自定义提示词是 Pro 功能：Standard 版可直接用内置的七套预设",
        )
    custom = payload.custom if caps["custom_prompt"] else ""
    return write_prompt_config(request.app.state.db, payload.preset, custom)


@router.get("/settings/translate")
def get_translate_prefs(request: Request) -> dict:
    return read_translate_prefs(request.app.state.db)


@router.put("/settings/translate")
def update_translate_prefs(payload: TranslateUpdate, request: Request) -> dict:
    return write_translate_prefs(request.app.state.db, payload.context)


@router.get("/settings/mail-auto")
def get_mail_auto(request: Request) -> dict:
    return read_mail_auto(request.app.state.db)


@router.put("/settings/mail-auto")
def update_mail_auto(payload: MailAutoUpdate, request: Request) -> dict:
    return write_mail_auto(
        request.app.state.db, payload.enabled, payload.interval_minutes
    )


def _llm_view(request: Request) -> dict:
    db: Database = request.app.state.db
    secrets = request.app.state.secrets
    config = read_config(db)
    key = secrets.get(SECRET_KEY)
    return {
        "base_url": config["base_url"],
        "model": config["model"],
        "temperature": config["temperature"],
        "provider": config["provider"],
        "thinking": config["thinking"],
        "reasoning_effort": config["reasoning_effort"],
        "has_key": bool(key),
        "key_hint": key_hint(key),
    }


@router.put("/settings/llm")
def update_llm(payload: LlmUpdate, request: Request) -> dict:
    require_pro(request, "AI 模型配置")
    db: Database = request.app.state.db
    secrets = request.app.state.secrets
    base_url = payload.base_url.strip().rstrip("/")
    provider = payload.provider.strip()
    if provider in {"", "custom"}:
        provider = provider_for_base_url(base_url)
    thinking, reasoning_effort = clamp(provider, payload.thinking, payload.reasoning_effort)
    write_config(
        db,
        base_url=base_url,
        model=payload.model.strip(),
        temperature=payload.temperature,
        provider=provider,
        thinking=thinking,
        reasoning_effort=reasoning_effort,
    )
    if payload.api_key is not None:
        secrets.set(SECRET_KEY, payload.api_key.strip())
    return _llm_view(request)


class LlmTest(BaseModel):
    base_url: str | None = Field(default=None, max_length=300)
    model: str | None = Field(default=None, max_length=120)
    api_key: str | None = Field(default=None, max_length=200)
    provider: str | None = Field(default=None, max_length=40)
    thinking: str | None = Field(default=None, max_length=12)
    reasoning_effort: str | None = Field(default=None, max_length=12)


@router.post("/settings/llm/test")
def test_llm(request: Request, payload: LlmTest | None = None) -> dict:
    """测试连接：可以带未保存的表单值，不必先保存。"""
    require_pro(request, "AI 模型测试")
    db: Database = request.app.state.db
    secrets = request.app.state.secrets
    config = read_config(db)

    base_url = (payload.base_url if payload and payload.base_url else config["base_url"]).strip()
    model = (payload.model if payload and payload.model else config["model"]).strip()
    provider = (payload.provider if payload and payload.provider else config["provider"]) or provider_for_base_url(base_url)
    thinking = payload.thinking if payload and payload.thinking else config["thinking"]
    effort = (
        payload.reasoning_effort
        if payload and payload.reasoning_effort is not None
        else config["reasoning_effort"]
    )
    api_key = (payload.api_key or "").strip() if payload else ""
    if not api_key:
        api_key = secrets.get(SECRET_KEY)

    try:
        gateway = LlmGateway(
            base_url=base_url,
            api_key=api_key,
            model=model,
            provider=provider,
            thinking=thinking,
            reasoning_effort=effort,
        )
        reply = gateway.chat(
            [{"role": "user", "content": "只回复两个字母：ok，不要任何其他内容。"}],
            temperature=0.0,
            max_tokens=256,
        )
    except LlmError as exc:
        return {"ok": False, "message": str(exc)}
    cleaned = reply.strip().strip("。.!！,，").lower()
    if cleaned != "ok":
        return {
            "ok": False,
            "message": f"模型没有按要求只返回 ok，而是：{reply[:80]}",
        }
    return {"ok": True, "message": "连上了，模型只返回了 ok"}


@router.put("/settings/export-font")
def update_export_font(payload: ExportFontUpdate, request: Request) -> dict:
    size = payload.size_pt
    if size is not None and not (SIZE_RANGE[0] <= size <= SIZE_RANGE[1]):
        raise HTTPException(
            status_code=400,
            detail=f"字号要在 {SIZE_RANGE[0]:g} 到 {SIZE_RANGE[1]:g} 之间",
        )
    family = payload.family.strip()
    return write_export_font(request.app.state.db, family, size)


@router.put("/counting-rules/{rule_id}")
def upsert_rule(rule_id: str, payload: RuleUpdate, request: Request) -> dict:
    try:
        counting.validate_formula(payload.formula)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    db: Database = request.app.state.db
    now = now_iso()
    with db.session() as conn:
        if payload.is_default:
            conn.execute("UPDATE counting_rules SET is_default = 0")
        conn.execute(
            """
            INSERT INTO counting_rules (id, name, side, formula, description, is_default, updated_at)
            VALUES (?, ?, 'source', ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                formula = excluded.formula,
                description = excluded.description,
                is_default = excluded.is_default,
                updated_at = excluded.updated_at
            """,
            (
                rule_id,
                payload.name,
                payload.formula,
                payload.description,
                int(payload.is_default),
                now,
            ),
        )
        row = conn.execute("SELECT * FROM counting_rules WHERE id = ?", (rule_id,)).fetchone()
    return dict(row)
