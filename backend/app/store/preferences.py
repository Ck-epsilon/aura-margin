"""键值偏好设置。目前只有导出字体。"""

from __future__ import annotations

import json

from app.core.util import now_iso
from app.store.db import Database

EXPORT_FONT_KEY = "export.font"
DEFAULT_EXPORT_FONT = {"family": "", "size_pt": None}

MAIL_AUTO_KEY = "mail.auto"
DEFAULT_MAIL_AUTO = {"enabled": False, "interval_minutes": 5}

TRANSLATE_KEY = "translate.prefs"
DEFAULT_TRANSLATE = {"context": 1}

PROMPT_KEY = "translate.prompt"
DEFAULT_PROMPT = {"preset": "general", "custom": ""}

EDITION_KEY = "app.edition"
MAIL_ERROR_KEY = "mail.last_error"

SIZE_RANGE = (6.0, 48.0)


def read_export_font(db: Database) -> dict:
    with db.session() as conn:
        row = conn.execute(
            "SELECT value FROM settings WHERE key = ?", (EXPORT_FONT_KEY,)
        ).fetchone()
    if row is None:
        return dict(DEFAULT_EXPORT_FONT)
    try:
        data = json.loads(row["value"])
    except json.JSONDecodeError:
        return dict(DEFAULT_EXPORT_FONT)
    return {"family": str(data.get("family") or ""), "size_pt": data.get("size_pt")}


def write_export_font(db: Database, family: str, size_pt: float | None) -> dict:
    value = json.dumps({"family": family, "size_pt": size_pt}, ensure_ascii=False)
    with db.session() as conn:
        conn.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (EXPORT_FONT_KEY, value, now_iso()),
        )
    return {"family": family, "size_pt": size_pt}


def read_mail_auto(db: Database) -> dict:
    with db.session() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (MAIL_AUTO_KEY,)).fetchone()
    config = dict(DEFAULT_MAIL_AUTO)
    if row is not None:
        try:
            data = json.loads(row["value"])
        except json.JSONDecodeError:
            data = {}
        config["enabled"] = bool(data.get("enabled", False))
        try:
            config["interval_minutes"] = int(data.get("interval_minutes", 5))
        except (TypeError, ValueError):
            config["interval_minutes"] = 5
    config["interval_minutes"] = max(1, min(1440, config["interval_minutes"]))
    return config


def write_mail_auto(db: Database, enabled: bool, interval_minutes: int) -> dict:
    interval = max(1, min(1440, int(interval_minutes)))
    value = json.dumps({"enabled": enabled, "interval_minutes": interval}, ensure_ascii=False)
    with db.session() as conn:
        conn.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (MAIL_AUTO_KEY, value, now_iso()),
        )
    return {"enabled": enabled, "interval_minutes": interval}


def read_translate_prefs(db: Database) -> dict:
    with db.session() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (TRANSLATE_KEY,)).fetchone()
    config = dict(DEFAULT_TRANSLATE)
    if row is not None:
        try:
            data = json.loads(row["value"])
        except json.JSONDecodeError:
            data = {}
        try:
            config["context"] = int(data.get("context", 1))
        except (TypeError, ValueError):
            config["context"] = 1
    config["context"] = max(0, min(3, config["context"]))
    return config


def write_translate_prefs(db: Database, context: int) -> dict:
    value = max(0, min(3, int(context)))
    with db.session() as conn:
        conn.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (TRANSLATE_KEY, json.dumps({"context": value}), now_iso()),
        )
    return {"context": value}


def read_prompt_config(db: Database) -> dict:
    from app.llm.prompts import normalize_preset

    with db.session() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (PROMPT_KEY,)).fetchone()
    config = dict(DEFAULT_PROMPT)
    if row is not None:
        try:
            data = json.loads(row["value"])
        except json.JSONDecodeError:
            data = {}
        config["preset"] = normalize_preset(str(data.get("preset") or "general"))
        config["custom"] = str(data.get("custom") or "")[:2000]
    return config


def write_prompt_config(db: Database, preset: str, custom: str) -> dict:
    from app.llm.prompts import normalize_preset

    config = {"preset": normalize_preset(preset), "custom": (custom or "").strip()[:2000]}
    with db.session() as conn:
        conn.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (PROMPT_KEY, json.dumps(config, ensure_ascii=False), now_iso()),
        )
    return config


def read_edition_override(db: Database) -> str:
    with db.session() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (EDITION_KEY,)).fetchone()
    value = (row["value"].strip().lower() if row and row["value"] else "")
    return value if value in {"standard", "pro"} else ""


def write_edition_override(db: Database, name: str) -> str:
    value = name.strip().lower()
    if value not in {"standard", "pro"}:
        raise ValueError("版本只能是 standard 或 pro")
    with db.session() as conn:
        conn.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (EDITION_KEY, value, now_iso()),
        )
    return value


def read_mail_error(db: Database) -> dict:
    with db.session() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (MAIL_ERROR_KEY,)).fetchone()
    if not row or not row["value"]:
        return {"at": "", "message": ""}
    try:
        data = json.loads(row["value"])
    except ValueError:
        return {"at": "", "message": ""}
    return {"at": data.get("at", ""), "message": data.get("message", "")}


def write_mail_error(db: Database, message: str) -> None:
    payload = {"at": now_iso(), "message": (message or "")[:500]}
    with db.session() as conn:
        conn.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (MAIL_ERROR_KEY, "" if not message else json.dumps(payload, ensure_ascii=False), now_iso()),
        )
