"""xlsx 的切段与回写。

openpyxl 能保留单元格值、样式、列宽、合并单元格与公式，但保存时会丢图表、图片、
透视表这类它不认识的部件——解析阶段检测到就写进 flags，交稿检查会提示。
公式单元格不参与翻译，改它会把公式变成死值。
"""

from __future__ import annotations

from copy import copy
from pathlib import Path

import openpyxl

from app.documents.common import Block, ExportReport, ParsedDocument

MAX_ROWS = 5000
MAX_COLS = 100


def _anchor(sheet_index: int, row: int, col: int) -> str:
    return f"sheet[{sheet_index}]/r[{row}]/c[{col}]"


def _is_formula(cell) -> bool:
    if getattr(cell, "data_type", "") == "f":
        return True
    return isinstance(cell.value, str) and cell.value.startswith("=")


def parse(path: Path) -> ParsedDocument:
    workbook = openpyxl.load_workbook(path, data_only=False, read_only=True)
    parsed = ParsedDocument()
    try:
        for sheet_index, sheet in enumerate(workbook.worksheets):
            for row_index, row in enumerate(
                sheet.iter_rows(max_row=MAX_ROWS, max_col=MAX_COLS), start=1
            ):
                for col_index, cell in enumerate(row, start=1):
                    value = cell.value
                    if not isinstance(value, str):
                        continue
                    text = value.strip()
                    if not text:
                        continue
                    parsed.blocks.append(
                        Block(
                            anchor=_anchor(sheet_index, row_index, col_index),
                            kind="cell",
                            text=text,
                            mixed_format=False,
                            blocked_reason="公式单元格" if _is_formula(cell) else None,
                        )
                    )
    finally:
        workbook.close()
    return parsed


def workbook_flags(path: Path) -> list[str]:
    """用非只读模式打开一次，检查会被 openpyxl 丢掉的对象。"""
    flags: list[str] = []
    try:
        workbook = openpyxl.load_workbook(path, data_only=False, read_only=False)
    except Exception:
        return flags
    try:
        for sheet in workbook.worksheets:
            if getattr(sheet, "_charts", None):
                flags.append(f"工作表「{sheet.title}」含图表，保存后图表会丢失")
            if getattr(sheet, "_images", None):
                flags.append(f"工作表「{sheet.title}」含图片，保存后图片会丢失")
            rows = sheet.max_row or 0
            cols = sheet.max_column or 0
            if rows > MAX_ROWS or cols > MAX_COLS:
                flags.append(
                    f"工作表「{sheet.title}」有 {rows} 行 / {cols} 列，"
                    f"只处理前 {MAX_ROWS} 行 / {MAX_COLS} 列"
                )
    finally:
        workbook.close()
    return flags


def _apply_font(cell, font: dict) -> None:
    family = font.get("family") or ""
    size = font.get("size_pt")
    if not family and not size:
        return
    current = copy(cell.font)
    if family:
        current.name = family
    if size:
        current.sz = float(size)
    cell.font = current


def apply(
    source: Path,
    destination: Path,
    texts: dict[str, str],
    *,
    font: dict | None = None,
    mode: str = "translation",
) -> ExportReport:
    if mode not in ("translation", "bilingual"):
        raise ValueError("导出模式只能是 translation 或 bilingual")
    workbook = openpyxl.load_workbook(source, data_only=False)
    report = ExportReport()
    seen: set[str] = set()
    try:
        for sheet_index, sheet in enumerate(workbook.worksheets):
            max_row = min(sheet.max_row or 1, MAX_ROWS)
            max_col = min(sheet.max_column or 1, MAX_COLS)
            for row_index, row in enumerate(
                sheet.iter_rows(max_row=max_row, max_col=max_col), start=1
            ):
                for col_index, cell in enumerate(row, start=1):
                    anchor = _anchor(sheet_index, row_index, col_index)
                    text = texts.get(anchor)
                    if mode == "bilingual":
                        if text is None:
                            report.untouched += 1
                            continue
                        seen.add(anchor)
                        if _is_formula(cell):
                            report.untouched += 1
                            continue
                        original = cell.value
                        source_text = "" if original is None else str(original)
                        merged = f"{source_text}\n{text}" if source_text.strip() else text
                        cell.value = merged
                        if isinstance(merged, str) and merged.startswith("="):
                            cell.data_type = "s"
                        alignment = copy(cell.alignment)
                        alignment.wrap_text = True
                        cell.alignment = alignment
                        if font:
                            _apply_font(cell, font)
                        report.rewritten += 1
                        continue
                    if text is None:
                        if _is_formula(cell):
                            report.untouched += 1  # 公式保留原样
                        elif isinstance(cell.value, str) and cell.value.strip():
                            cell.value = None
                            report.cleared += 1
                        continue
                    seen.add(anchor)
                    if _is_formula(cell):
                        report.untouched += 1
                        continue
                    cell.value = text
                    if isinstance(text, str) and text.startswith("="):
                        # 译文以 = 开头时不能被 Excel 当公式执行
                        cell.data_type = "s"
                    if font:
                        _apply_font(cell, font)
                    report.rewritten += 1
    finally:
        destination.parent.mkdir(parents=True, exist_ok=True)
        temp = destination.with_name(destination.name + ".tmp")
        workbook.save(temp)
        temp.replace(destination)
        workbook.close()

    report.unknown_anchors = sorted(set(texts) - seen)
    return report
