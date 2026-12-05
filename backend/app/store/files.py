"""工作区文件落盘。

上传文件名只保留 basename 并清掉 Windows 非法字符，同名文件加序号，
保证连续两次拖同一个文件不会互相覆盖。
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from app.config import Settings

_ILLEGAL = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def safe_filename(name: str) -> str:
    cleaned = _ILLEGAL.sub("_", Path(name).name).strip(" .")
    return cleaned or "upload"


def save_upload(settings: Settings, job_id: str, filename: str, data: bytes) -> Path:
    month = datetime.now().strftime("%Y-%m")
    folder = settings.jobs_dir / month / job_id / "raw"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / safe_filename(filename)
    stem, suffix, counter = target.stem, target.suffix, 1
    while target.exists():
        counter += 1
        target = folder / f"{stem}__{counter}{suffix}"
    target.write_bytes(data)
    return target


def relative_to_root(settings: Settings, path: Path) -> str:
    return path.resolve().relative_to(settings.root.resolve()).as_posix()
