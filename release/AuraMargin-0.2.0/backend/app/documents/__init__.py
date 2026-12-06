"""文档层入口：按后缀分发到具体格式的解析器与回写器。

目前支持 .docx 与 .xlsx。pdf 只做提取与计数，不参与回写。
"""

from __future__ import annotations

from pathlib import Path

from app.documents import docx as docx_io
from app.documents import pdf as pdf_io
from app.documents import pptx as pptx_io
from app.documents import xlsx as xlsx_io
from app.documents.common import Block, ExportReport, ParsedDocument

__all__ = [
    "Block",
    "ExportReport",
    "ParsedDocument",
    "SUPPORTED_SUFFIXES",
    "READONLY_SUFFIXES",
    "INGEST_SUFFIXES",
    "parse_document",
    "export_document",
    "format_flags",
]

SUPPORTED_SUFFIXES = {".docx", ".xlsx", ".pptx"}
READONLY_SUFFIXES = {".pdf"}
INGEST_SUFFIXES = SUPPORTED_SUFFIXES | READONLY_SUFFIXES
EXPORT_SUFFIXES = {".docx", ".xlsx", ".pptx"}


def parse_document(path: Path) -> ParsedDocument:
    suffix = path.suffix.lower()
    if suffix == ".docx":
        return docx_io.parse(path)
    if suffix == ".xlsx":
        parsed = xlsx_io.parse(path)
        parsed.flags = xlsx_io.workbook_flags(path)
        return parsed
    if suffix == ".pptx":
        return pptx_io.parse(path)
    if suffix == ".pdf":
        return pdf_io.parse(path)
    raise ValueError("暂不支持这种文件格式")


def format_flags(path: Path) -> list[str]:
    if path.suffix.lower() == ".xlsx":
        return xlsx_io.workbook_flags(path)
    return []


def export_document(
    source: Path,
    destination: Path,
    texts: dict[str, str],
    *,
    font: dict | None = None,
    mode: str = "translation",
) -> ExportReport:
    suffix = source.suffix.lower()
    if suffix == ".docx":
        return docx_io.apply(source, destination, texts, font=font, mode=mode)
    if suffix == ".xlsx":
        return xlsx_io.apply(source, destination, texts, font=font, mode=mode)
    if suffix == ".pptx":
        return pptx_io.apply(source, destination, texts, font=font, mode=mode)
    if suffix == ".pdf":
        raise ValueError("PDF 只能提取文字与计字数，不能保留排版导出；请导出为 docx")
    raise ValueError("这种格式暂不支持导出")
