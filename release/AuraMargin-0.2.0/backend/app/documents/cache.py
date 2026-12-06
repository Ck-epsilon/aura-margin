"""解析缓存：同一份文件（路径 + mtime + 大小）只解析一次。

docx/xlsx 解析是纯读操作，结果与文件字节一一对应；缓存键带上 mtime 和大小，
文件一改就自然失效，不会拿到旧结构。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from app.documents import parse_document
from app.documents.common import Block, ParsedDocument

CACHE_VERSION = 1
MAX_ENTRIES = 300


def _key(path: Path) -> str:
    stat = path.stat()
    raw = f"{path.resolve()}|{stat.st_mtime_ns}|{stat.st_size}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:32]


def _load(file: Path) -> ParsedDocument | None:
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if data.get("version") != CACHE_VERSION:
        return None
    try:
        blocks = [Block(**item) for item in data["blocks"]]
    except (KeyError, TypeError):
        return None
    return ParsedDocument(blocks=blocks, flags=list(data.get("flags") or []))


def _prune(cache_dir: Path) -> None:
    files = sorted(cache_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    for stale in files[MAX_ENTRIES:]:
        try:
            stale.unlink()
        except OSError:
            pass


def parse_cached(path: Path, cache_dir: Path) -> ParsedDocument:
    cache_dir.mkdir(parents=True, exist_ok=True)
    file = cache_dir / f"{_key(path)}.json"
    cached = _load(file)
    if cached is not None:
        return cached

    parsed = parse_document(path)
    payload = {
        "version": CACHE_VERSION,
        "blocks": [
            {
                "anchor": block.anchor,
                "kind": block.kind,
                "text": block.text,
                "mixed_format": block.mixed_format,
                "blocked_reason": block.blocked_reason,
            }
            for block in parsed.blocks
        ],
        "flags": parsed.flags,
    }
    try:
        file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        _prune(cache_dir)
    except OSError:
        pass
    return parsed
