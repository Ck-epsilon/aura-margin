"""模型配置、调用缓存与翻译编排。"""

from __future__ import annotations

import hashlib
import json

from app.core.util import now_iso
from app.llm.gateway import LlmError, LlmGateway
from app.llm.prompt import build_messages
from app.store.db import Database
from app.store.secrets import Secrets

CONFIG_KEY = "llm.config"
SECRET_KEY = "llm_api_key"


def read_config(db: Database) -> dict:
    with db.session() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (CONFIG_KEY,)).fetchone()
    config = {"base_url": "", "model": "", "temperature": 0.2}
    if row is not None:
        try:
            data = json.loads(row["value"])
        except json.JSONDecodeError:
            data = {}
        config["base_url"] = str(data.get("base_url") or "")
        config["model"] = str(data.get("model") or "")
        try:
            config["temperature"] = float(data.get("temperature", 0.2))
        except (TypeError, ValueError):
            config["temperature"] = 0.2
    return config


def write_config(db: Database, *, base_url: str, model: str, temperature: float) -> dict:
    value = json.dumps(
        {"base_url": base_url, "model": model, "temperature": temperature}, ensure_ascii=False
    )
    with db.session() as conn:
        conn.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (CONFIG_KEY, value, now_iso()),
        )
    return read_config(db)


def key_hint(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "已保存"
    return f"{key[:3]}…{key[-4:]}"


def build_gateway(db: Database, secrets: Secrets) -> LlmGateway:
    config = read_config(db)
    if not config["base_url"] or not config["model"]:
        raise LlmError("还没配置模型，先在左侧「模型」里填接口地址和模型名")
    return LlmGateway(
        base_url=config["base_url"],
        api_key=secrets.get(SECRET_KEY),
        model=config["model"],
    )


def _cache_key(model: str, messages: list[dict]) -> str:
    payload = json.dumps({"model": model, "messages": messages}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def translate_text(
    db: Database,
    gateway: LlmGateway,
    *,
    source_text: str,
    before: str = "",
    after: str = "",
    source_lang: str = "en",
    target_lang: str = "zh",
    temperature: float = 0.2,
) -> tuple[str, bool]:
    """返回（译文，是否命中缓存）。同样的提示词不重复花钱。"""
    messages = build_messages(
        source_text=source_text,
        before=before,
        after=after,
        source_lang=source_lang,
        target_lang=target_lang,
    )
    cache_key = _cache_key(gateway.model, messages)
    with db.session() as conn:
        row = conn.execute(
            "SELECT response FROM llm_cache WHERE key = ?", (cache_key,)
        ).fetchone()
    if row is not None:
        return row["response"], True

    text = gateway.chat(messages, temperature=temperature)
    with db.session() as conn:
        conn.execute(
            "INSERT INTO llm_cache (key, response, created_at) VALUES (?, ?, ?)"
            " ON CONFLICT(key) DO UPDATE SET response = excluded.response",
            (cache_key, text, now_iso()),
        )
    return text, False
