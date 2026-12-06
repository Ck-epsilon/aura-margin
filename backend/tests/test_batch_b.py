from __future__ import annotations

from pathlib import Path

import openpyxl

from app.core import importer, qa
from app.core.terms import contains_term
from app.documents.common import Block


def _check(source: str, target: str, glossary=None) -> list[dict]:
    blocks = [Block(anchor="body/p[0]", kind="paragraph", text=source, mixed_format=False, blocked_reason=None)]
    segments = [
        {"id": 1, "anchor": "body/p[0]", "source_text": source, "target_text": target}
    ]
    return qa.check(blocks, segments, [], glossary or [])["issues"]


def _kinds(issues: list[dict]) -> set[str]:
    return {issue["kind"] for issue in issues}


def test_unit_conversion_is_not_flagged() -> None:
    issues = _check("The fee is USD 1.5 million.", "费用为 150 万美元。")
    assert "number" not in _kinds(issues)


def test_wrong_scaled_number_is_flagged() -> None:
    issues = _check("The fee is USD 1.5 million.", "费用为 15 万美元。")
    assert "number" in _kinds(issues)


def test_missing_placeholder_is_flagged() -> None:
    issues = _check("Hello {name}, pay %s by ${due}.", "你好，请按时付款。")
    messages = [issue["message"] for issue in issues if issue["kind"] == "placeholder"]
    assert messages and "{name}" in messages[0]


def test_missing_link_and_email_are_flagged() -> None:
    issues = _check(
        "See https://example.com/a or mail ops@example.com",
        "见附件或发邮件联系。",
    )
    assert "link" in _kinds(issues)


def test_unbalanced_quotes_are_flagged() -> None:
    issues = _check("He said “yes”.", "他说“好。")
    assert "quote" in _kinds(issues)


def test_suspicious_length_ratio_is_flagged() -> None:
    source = "This clause explains the entire payment schedule in great detail for both parties."
    issues = _check(source, "好")
    assert "ratio" in _kinds(issues)


def test_glossary_respects_word_boundaries() -> None:
    glossary = [{"source_term": "payment", "target_term": "付款"}]
    assert _check("Prepayment is required.", "需要预付款。", glossary) == []
    issues = _check("The payment is due.", "款项到期。", glossary)
    assert "glossary" in _kinds(issues)


def test_chinese_glossary_matches_substring() -> None:
    assert contains_term("付款方式与期限", "付款")
    assert not contains_term("payment plan", "pay")


def test_xlsx_import_reads_every_sheet(tmp_path: Path) -> None:
    workbook = openpyxl.Workbook()
    first = workbook.active
    first["A1"] = "Hello"
    first["B1"] = "你好"
    second = workbook.create_sheet("第二页")
    second["A1"] = "World"
    second["B1"] = "世界"
    path = tmp_path / "bilingual.xlsx"
    workbook.save(path)

    files, truncated = importer.scan_folder(tmp_path)
    assert truncated is False
    assets, stats = importer.build_assets(files, truncated_files=truncated)
    pairs = {(asset.source_text, asset.target_text) for asset in assets if asset.tier == "TIER1"}
    assert ("Hello", "你好") in pairs
    assert ("World", "世界") in pairs
    assert stats["truncated"] == {"files": False, "pairs": 0, "text": 0}
