from __future__ import annotations

from pathlib import Path

from docx import Document

from app.documents import docx as word


def texts_of(path: Path) -> dict[str, str]:
    return {block.anchor: block.text for block in word.parse(path).blocks}


def test_parse_covers_body_table_and_header(sample_docx: Path) -> None:
    parsed = word.parse(sample_docx)
    anchors = {block.anchor for block in parsed.blocks}

    assert "body/p[0]" in anchors
    assert "body/p[1]" in anchors
    assert "body/tbl[0]/tr[0]/tc[0]/p[0]" in anchors
    assert "body/tbl[0]/tr[1]/tc[1]/p[0]" in anchors
    assert "hdr[0]/p[0]" in anchors

    cell = next(block for block in parsed.blocks if block.anchor == "body/tbl[0]/tr[0]/tc[0]/p[0]")
    assert cell.kind == "table-cell"
    assert cell.text == "项目"

    header = next(block for block in parsed.blocks if block.anchor == "hdr[0]/p[0]")
    assert header.kind == "header"
    assert header.text == "页眉：保密"


def test_export_without_edits_keeps_every_part(sample_docx: Path, tmp_path: Path) -> None:
    destination = tmp_path / "out" / "untouched.docx"
    report = word.apply(sample_docx, destination, {})

    assert report.rewritten == 0
    assert word.part_hashes(sample_docx) == word.part_hashes(destination)


def test_edit_one_paragraph_changes_only_that_part(sample_docx: Path, tmp_path: Path) -> None:
    destination = tmp_path / "out" / "edited.docx"
    report = word.apply(sample_docx, destination, {"body/p[2]": "Clause 2: payment within 30 days."})

    assert report.rewritten == 1
    after = texts_of(destination)
    assert after["body/p[2]"] == "Clause 2: payment within 30 days."
    assert after["body/p[0]"] == "服务协议 / Service Agreement"
    assert after["body/p[1]"] == "本协议由甲方与乙方于二〇二五年签署。"

    before_parts = word.part_hashes(sample_docx)
    after_parts = word.part_hashes(destination)
    changed = {name for name in before_parts if before_parts[name] != after_parts.get(name)}
    assert changed == {"word/document.xml"}


def test_mixed_format_paragraph_is_flagged(sample_docx: Path) -> None:
    blocks = {block.anchor: block for block in word.parse(sample_docx).blocks}
    assert blocks["body/p[1]"].mixed_format is True
    assert blocks["body/p[2]"].mixed_format is False


def test_mixed_format_rewrite_keeps_text_and_flags_are_gone(sample_docx: Path, tmp_path: Path) -> None:
    destination = tmp_path / "out" / "mixed.docx"
    word.apply(sample_docx, destination, {"body/p[1]": "This Agreement is signed in 2025."})

    block = next(item for item in word.parse(destination).blocks if item.anchor == "body/p[1]")
    assert block.text == "This Agreement is signed in 2025."
    assert block.mixed_format is False


def test_rewrite_removes_leftover_empty_runs(sample_docx: Path, tmp_path: Path) -> None:
    destination = tmp_path / "out" / "runs.docx"
    word.apply(sample_docx, destination, {"body/p[1]": "Translated paragraph."})

    paragraph = Document(str(destination)).paragraphs[1]
    assert [run.text for run in paragraph.runs] == ["Translated paragraph."]


def test_table_cell_and_header_rewrite(sample_docx: Path, tmp_path: Path) -> None:
    destination = tmp_path / "out" / "table.docx"
    report = word.apply(
        sample_docx,
        destination,
        {
            "body/tbl[0]/tr[1]/tc[0]/p[0]": "Translation service",
            "body/tbl[0]/tr[1]/tc[1]/p[0]": "1,000 CNY",
            "hdr[0]/p[0]": "Confidential",
        },
    )

    assert report.rewritten == 3
    assert report.skipped == []
    after = texts_of(destination)
    assert after["body/tbl[0]/tr[1]/tc[0]/p[0]"] == "Translation service"
    assert after["body/tbl[0]/tr[1]/tc[1]/p[0]"] == "1,000 CNY"
    assert after["hdr[0]/p[0]"] == "Confidential"
    assert after["body/tbl[0]/tr[0]/tc[0]/p[0]"] == "项目"


def test_unknown_anchor_is_reported(sample_docx: Path, tmp_path: Path) -> None:
    destination = tmp_path / "out" / "unknown.docx"
    report = word.apply(sample_docx, destination, {"body/p[99]": "nowhere"})
    assert report.unknown_anchors == ["body/p[99]"]
    assert report.rewritten == 0
