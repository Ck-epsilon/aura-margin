"""模型配置、调用缓存与翻译编排。"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Callable

from app.core.assets import match_query, query_term
from app.core.util import now_iso
from app.llm.gateway import LlmError, LlmGateway
from app.llm.prompt import build_messages
from app.llm.providers import provider_for_base_url
from app.store.db import Database
from app.store.secrets import Secrets

CONFIG_KEY = "llm.config"
SECRET_KEY = "llm_api_key"


def read_config(db: Database) -> dict:
    with db.session() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (CONFIG_KEY,)).fetchone()
    config = {
        "base_url": "",
        "model": "",
        "temperature": 0.2,
        "provider": "custom",
        "thinking": "auto",
        "reasoning_effort": "",
    }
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
        provider = str(data.get("provider") or "")
        config["provider"] = provider or provider_for_base_url(config["base_url"])
        thinking = data.get("thinking", "auto")
        if isinstance(thinking, bool):
            thinking = "enabled" if thinking else "auto"
        config["thinking"] = thinking if thinking in {"auto", "enabled", "disabled"} else "auto"
        effort = str(data.get("reasoning_effort") or "")
        config["reasoning_effort"] = (
            effort if effort in {"minimal", "low", "medium", "high", "max"} else ""
        )
    return config


def write_config(
    db: Database,
    *,
    base_url: str,
    model: str,
    temperature: float,
    provider: str = "custom",
    thinking: str = "auto",
    reasoning_effort: str = "",
) -> dict:
    value = json.dumps(
        {
            "base_url": base_url,
            "model": model,
            "temperature": temperature,
            "provider": provider,
            "thinking": thinking,
            "reasoning_effort": reasoning_effort,
        },
        ensure_ascii=False,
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
        provider=config["provider"],
        thinking=config["thinking"],
        reasoning_effort=config["reasoning_effort"],
    )


def _cache_key(model: str, messages: list[dict]) -> str:
    payload = json.dumps({"model": model, "messages": messages}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def reference_context(db: Database, source_text: str) -> tuple[list[tuple[str, str]], str]:
    """从老底里取两条参考译法和一段文风样本；没有就返回空。"""
    references: list[tuple[str, str]] = []
    term = query_term(source_text)
    if term:
        match = match_query(term)
        if match:
            try:
                with db.session() as conn:
                    rows = conn.execute(
                        "SELECT a.source_text, a.target_text, bm25(assets_fts) AS rank"
                        " FROM assets_fts JOIN assets a ON a.id = assets_fts.rowid"
                        " WHERE assets_fts MATCH ? AND a.target_text <> ''"
                        " ORDER BY rank LIMIT 2",
                        (match,),
                    ).fetchall()
                references = [
                    (row["source_text"][:160], row["target_text"][:160]) for row in rows
                ]
            except sqlite3.OperationalError:
                references = []
    with db.session() as conn:
        row = conn.execute(
            "SELECT source_text FROM assets WHERE tier = 'TIER3' ORDER BY id DESC LIMIT 1"
        ).fetchone()
    return references, (row["source_text"][:400] if row else "")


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
    glossary: list[tuple[str, str]] | None = None,
    prompt_system: str | None = None,
    finalize: Callable[[str], str] | None = None,
) -> tuple[str, bool]:
    """返回（译文，是否命中缓存）。同样的提示词不重复花钱。

    finalize 在写入缓存前执行（用于术语锁），命中缓存时也会过一遍；
    如果 finalize 改了缓存内容，会把修正结果写回，避免下次重复修复。
    """
    references, style = reference_context(db, source_text)
    messages = build_messages(
        source_text=source_text,
        before=before,
        after=after,
        source_lang=source_lang,
        target_lang=target_lang,
        glossary=glossary,
        references=references,
        style=style,
        system_override=prompt_system,
    )
    cache_key = _cache_key(gateway.model, messages)
    with db.session() as conn:
        row = conn.execute(
            "SELECT response FROM llm_cache WHERE key = ?", (cache_key,)
        ).fetchone()
    if row is not None:
        text = row["response"]
        if finalize is not None:
            text = finalize(text)
            if text != row["response"]:
                with db.session() as conn:
                    conn.execute(
                        "UPDATE llm_cache SET response = ? WHERE key = ?", (text, cache_key)
                    )
        return text, True

    # 思考模式会先花掉一部分输出额度，翻译时留足余量
    max_tokens = 8000 if getattr(gateway, "may_think", False) else 4000
    text = gateway.chat(messages, temperature=temperature, max_tokens=max_tokens)
    if finalize is not None:
        text = finalize(text)
    with db.session() as conn:
        conn.execute(
            "INSERT INTO llm_cache (key, response, created_at) VALUES (?, ?, ?)"
            " ON CONFLICT(key) DO UPDATE SET response = excluded.response",
            (cache_key, text, now_iso()),
        )
    return text, False
