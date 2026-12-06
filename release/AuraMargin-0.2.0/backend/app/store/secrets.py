"""本地敏感凭证：单独落盘在 secrets/，不进数据库、不进导出包。"""

from __future__ import annotations

import json
import os
from pathlib import Path


class Secrets:
    def __init__(self, path: Path):
        self.path = path

    def _load(self) -> dict:
        if not self.path.exists():
            return {}
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _save(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def get(self, key: str) -> str:
        return str(self._load().get(key) or "")

    def set(self, key: str, value: str) -> None:
        data = self._load()
        if value:
            data[key] = value
        else:
            data.pop(key, None)
        self._save(data)
