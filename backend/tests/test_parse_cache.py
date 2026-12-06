from __future__ import annotations

import os
import time
from pathlib import Path

from docx import Document

import app.documents.cache as cache


def make_docx(path: Path, text: str = "Supplier Agreement") -> Path:
    document = Document()
    document.add_paragraph(text)
    document.save(path)
    return path


def test_second_parse_hits_cache(tmp_path: Path, monkeypatch) -> None:
    source = make_docx(tmp_path / "a.docx")
    calls = {"count": 0}
    real = cache.parse_document

    def counting(path):
        calls["count"] += 1
        return real(path)

    monkeypatch.setattr(cache, "parse_document", counting)
    first = cache.parse_cached(source, tmp_path / "cache")
    second = cache.parse_cached(source, tmp_path / "cache")
    assert calls["count"] == 1
    assert [block.text for block in first.blocks] == [block.text for block in second.blocks]


def test_changed_file_invalidates_cache(tmp_path: Path, monkeypatch) -> None:
    source = make_docx(tmp_path / "b.docx", "第一版")
    cache.parse_cached(source, tmp_path / "cache")

    time.sleep(0.01)
    make_docx(source, "第二版内容更长一些")
    os.utime(source, None)

    parsed = cache.parse_cached(source, tmp_path / "cache")
    assert parsed.blocks[0].text == "第二版内容更长一些"


def test_cache_survives_reload(tmp_path: Path) -> None:
    source = make_docx(tmp_path / "c.docx")
    cache.parse_cached(source, tmp_path / "cache")
    files = list((tmp_path / "cache").glob("*.json"))
    assert len(files) == 1
    assert files[0].read_text(encoding="utf-8").startswith("{")
