"""运行配置：工作区根目录、端口、本次会话的访问凭证。"""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "aura-margin"
APP_VERSION = "0.3.3"
DEFAULT_PORT = 17860

WORKSPACE_DIRS = ("db", "secrets", "jobs", "legacy_vault", "receipts", "backups", "logs")

EDITION_STANDARD = "standard"
EDITION_PRO = "pro"


def current_edition() -> str:
    value = os.environ.get("AURA_MARGIN_EDITION", EDITION_STANDARD).strip().lower()
    return EDITION_PRO if value == EDITION_PRO else EDITION_STANDARD


def default_root() -> Path:
    env = os.environ.get("AURA_MARGIN_ROOT")
    if env:
        return Path(env).expanduser().resolve()
    return (Path.home() / "AuraMargin").resolve()


@dataclass(frozen=True)
class Settings:
    root: Path
    port: int
    token: str
    edition: str = EDITION_STANDARD

    @property
    def db_path(self) -> Path:
        return self.root / "db" / "studio.db"

    @property
    def jobs_dir(self) -> Path:
        return self.root / "jobs"

    @property
    def web_dir(self) -> Path:
        return Path(__file__).parent / "web"

    def ensure_layout(self) -> None:
        for name in WORKSPACE_DIRS:
            (self.root / name).mkdir(parents=True, exist_ok=True)


def load_settings() -> Settings:
    settings = Settings(
        root=default_root(),
        port=int(os.environ.get("AURA_MARGIN_PORT", DEFAULT_PORT)),
        token=os.environ.get("AURA_MARGIN_TOKEN") or secrets.token_urlsafe(24),
        edition=current_edition(),
    )
    settings.ensure_layout()
    return settings
