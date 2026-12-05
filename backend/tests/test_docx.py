from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.oxml.ns import qn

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
    report = word.apply(sample_docx, destination, {}, clear_untranslated=False)

    assert report.rewritten == 0
    assert word.part_hashes(sample_docx) == word.part_hashes(destination)


def test_edit_one_paragraph_changes_only_that_part(sample_docx: Path, tmp_path: Path) -> None:
    destination = tmp_path / "out" / "edited.docx"
    report = word.apply(
        sample_docx,
        destination,
        {"body/p[2]": "Clause 2: payment within 30 days."},
        clear_untranslated=False,
    )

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
        clear_untranslated=False,
    )

    assert report.rewritten == 3
    after = texts_of(destination)
    assert after["body/tbl[0]/tr[1]/tc[0]/p[0]"] == "Translation service"
    assert after["body/tbl[0]/tr[1]/tc[1]/p[0]"] == "1,000 CNY"
    assert after["hdr[0]/p[0]"] == "Confidential"
    assert after["body/tbl[0]/tr[0]/tc[0]/p[0]"] == "项目"


def test_unknown_anchor_is_reported(sample_docx: Path, tmp_path: Path) -> None:
    destination = tmp_path / "out" / "unknown.docx"
    report = word.apply(sample_docx, destination, {"body/p[99]": "nowhere"}, clear_untranslated=False)
    assert report.unknown_anchors == ["body/p[99]"]
    assert report.rewritten == 0


def test_translation_only_export_clears_untranslated(sample_docx: Path, tmp_path: Path) -> None:
    destination = tmp_path / "out" / "only.docx"
    report = word.apply(sample_docx, destination, {"body/p[2]": "第二条：三十日内付款。"})

    after = texts_of(destination)
    assert after["body/p[2]"] == "第二条：三十日内付款。"
    assert after["body/p[0]"] == ""
    assert after["body/p[1]"] == ""
    assert after["body/tbl[0]/tr[0]/tc[0]/p[0]"] == ""
    assert after["hdr[0]/p[0]"] == "页眉：保密"
    assert report.cleared == 6
    assert report.untouched == 1


def test_export_applies_font(sample_docx: Path, tmp_path: Path) -> None:
    destination = tmp_path / "out" / "font.docx"
    word.apply(
        sample_docx,
        destination,
        {"body/p[2]": "第二条。"},
        font={"family": "微软雅黑", "size_pt": 12},
    )

    run = Document(str(destination)).paragraphs[2].runs[0]
    fonts = run._element.find(qn("w:rPr")).find(qn("w:rFonts"))
    assert fonts.get(qn("w:eastAsia")) == "微软雅黑"
    assert fonts.get(qn("w:ascii")) == "微软雅黑"
    assert run.font.size.pt == 12


def test_font_size_skips_styled_paragraphs(sample_docx: Path, tmp_path: Path) -> None:
    destination = tmp_path / "out" / "font-heading.docx"
    word.apply(
        sample_docx,
        destination,
        {"body/p[0]": "服务协议", "body/p[2]": "第二条。"},
        font={"family": "宋体", "size_pt": 12},
    )

    document = Document(str(destination))
    heading = document.paragraphs[0].runs[0]
    body = document.paragraphs[2].runs[0]
    assert heading.font.size is None
    assert body.font.size.pt == 12
    assert heading._element.find(qn("w:rPr")).find(qn("w:rFonts")).get(qn("w:eastAsia")) == "宋体"


def test_hyperlink_paragraph_is_replaced_and_reported(hyperlink_docx: Path, tmp_path: Path) -> None:
    destination = tmp_path / "out" / "link.docx"
    report = word.apply(hyperlink_docx, destination, {"body/p[0]": "参见我们的条款。"})

    assert report.links_removed == 1
    assert texts_of(destination)["body/p[0]"] == "参见我们的条款。"


def test_untranslated_hyperlink_paragraph_is_cleared(hyperlink_docx: Path, tmp_path: Path) -> None:
    destination = tmp_path / "out" / "link-cleared.docx"
    report = word.apply(hyperlink_docx, destination, {})

    assert report.cleared == 1
    assert report.links_removed == 1
    assert texts_of(destination)["body/p[0]"] == ""
