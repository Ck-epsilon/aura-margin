"""docx 的分段与回写。

排版保留靠的不是重新排版，而是"只改目标文本节点，其余 OPC 部件原样带回"。
解析与回写共用同一套遍历顺序（body 段落 → 表格 → 单元格 → 页眉页脚），
锚点在两次遍历之间才稳定。

已知边界（实测）：
- 段内多个 run 格式不同时，回写会把整段拉平为第一个 run 的格式，解析阶段标
  `mixed_format`，由交稿检查提示人工确认。
- 含超链接、域代码、内容控件、修订痕迹的段落不回写，原样保留并列入报告。
- 脚注、批注、文本框不在本模块范围内，解析阶段以 flags 提示。
"""

from __future__ import annotations

import hashlib
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree

W_P = qn("w:p")
W_TBL = qn("w:tbl")
W_TR = qn("w:tr")
W_TC = qn("w:tc")
W_R = qn("w:r")
W_T = qn("w:t")
W_RPR = qn("w:rPr")
W_TAB = qn("w:tab")
W_BR = qn("w:br")
W_CR = qn("w:cr")
W_TXBX = qn("w:txbxContent")
W_INS = qn("w:ins")
W_DEL = qn("w:del")
W_DELTEXT = qn("w:delText")
W_INSTR = qn("w:instrText")
W_HYPERLINK = qn("w:hyperlink")
W_FLDSIMPLE = qn("w:fldSimple")
W_SDT = qn("w:sdt")
W_SDTCONTENT = qn("w:sdtContent")

XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
TEXT_NODES = {W_T, W_TAB, W_BR, W_CR, W_DELTEXT}
SKIP_SUBTREES = {W_TXBX, W_DEL, W_INS}


@dataclass
class Block:
    anchor: str
    kind: str
    text: str
    mixed_format: bool
    blocked_reason: str | None


@dataclass
class ParsedDocument:
    blocks: list[Block] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    part_hashes: dict[str, str] = field(default_factory=dict)


@dataclass
class ExportReport:
    rewritten: int = 0
    untouched: int = 0
    skipped: list[dict] = field(default_factory=list)
    unknown_anchors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "rewritten": self.rewritten,
            "untouched": self.untouched,
            "skipped": self.skipped,
            "unknown_anchors": self.unknown_anchors,
        }


def paragraph_text(element) -> str:
    """提取段落可见文本，跳过文本框、修订删除与域代码。"""
    buf: list[str] = []

    def walk(node) -> None:
        for child in node.iterchildren():
            tag = child.tag
            if tag in SKIP_SUBTREES:
                continue
            if tag == W_T:
                buf.append(child.text or "")
            elif tag == W_TAB:
                buf.append("\t")
            elif tag in (W_BR, W_CR):
                buf.append("\n")
            else:
                walk(child)

    walk(element)
    return "".join(buf)


def _run_key(run) -> str:
    rpr = run.find(W_RPR)
    if rpr is None:
        return ""
    return etree.tostring(rpr, encoding="unicode")


def _run_texts(paragraph) -> list[tuple[str, str]]:
    pairs = []
    for run in paragraph.iterchildren(W_R):
        text = paragraph_text(run)
        if text:
            pairs.append((text, _run_key(run)))
    return pairs


def _blocked_reason(paragraph) -> str | None:
    if paragraph.find(f".//{W_HYPERLINK}") is not None:
        return "含超链接"
    if paragraph.find(f".//{W_FLDSIMPLE}") is not None or paragraph.find(f".//{W_INSTR}") is not None:
        return "含域代码"
    if paragraph.find(f".//{W_SDT}") is not None:
        return "含内容控件"
    if paragraph.find(f".//{W_INS}") is not None or paragraph.find(f".//{W_DEL}") is not None:
        return "含修订痕迹"
    return None


def _iter_paragraphs(container, prefix: str, kind: str) -> Iterator[tuple[str, str, object]]:
    counters: dict[str, int] = {}

    def bump(name: str) -> int:
        index = counters.get(name, 0)
        counters[name] = index + 1
        return index

    for child in container.iterchildren():
        tag = child.tag
        if tag == W_P:
            yield f"{prefix}/p[{bump('p')}]", kind, child
        elif tag == W_TBL:
            table_anchor = f"{prefix}/tbl[{bump('tbl')}]"
            for row_index, row in enumerate([c for c in child.iterchildren() if c.tag == W_TR]):
                for cell_index, cell in enumerate([c for c in row.iterchildren() if c.tag == W_TC]):
                    yield from _iter_paragraphs(
                        cell, f"{table_anchor}/tr[{row_index}]/tc[{cell_index}]", "table-cell"
                    )
        elif tag == W_SDT:
            content = child.find(W_SDTCONTENT)
            if content is not None:
                yield from _iter_paragraphs(content, f"{prefix}/sdt[{bump('sdt')}]", kind)


def _header_footer_elements(document) -> list[tuple[str, object]]:
    items: list[tuple[str, object]] = []
    for part in document.part.package.iter_parts():
        match = re.fullmatch(r"/word/(header|footer)(\d+)\.xml", str(part.partname))
        if not match:
            continue
        element = getattr(part, "element", None)
        if element is None:
            continue
        prefix = "hdr" if match.group(1) == "header" else "ftr"
        items.append((f"{prefix}[{int(match.group(2)) - 1}]", element))
    items.sort(key=lambda item: item[0])
    return items


def _walk_blocks(document) -> Iterator[tuple[str, str, object]]:
    yield from _iter_paragraphs(document.element.body, "body", "paragraph")
    for prefix, element in _header_footer_elements(document):
        kind = "header" if prefix.startswith("hdr") else "footer"
        yield from _iter_paragraphs(element, prefix, kind)


def part_hashes(path: Path) -> dict[str, str]:
    with zipfile.ZipFile(path) as archive:
        return {
            name: hashlib.sha256(archive.read(name)).hexdigest()
            for name in archive.namelist()
            if not name.endswith("/")
        }


def _document_flags(path: Path, document) -> list[str]:
    flags: list[str] = []
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
    if "word/footnotes.xml" in names:
        flags.append("含脚注，暂不支持回写，脚注内容需人工处理")
    if "word/comments.xml" in names:
        flags.append("含批注，暂不支持回写")
    body = document.element.body
    if body.find(f".//{W_TXBX}") is not None:
        flags.append("含文本框，暂不支持回写")
    if body.find(f".//{W_INS}") is not None or body.find(f".//{W_DEL}") is not None:
        flags.append("含修订痕迹，建议先在 Word 中接受修订再导入")
    return flags


def parse(path: Path) -> ParsedDocument:
    document = Document(str(path))
    parsed = ParsedDocument(part_hashes=part_hashes(path))
    for anchor, kind, element in _walk_blocks(document):
        runs = _run_texts(element)
        parsed.blocks.append(
            Block(
                anchor=anchor,
                kind=kind,
                text=paragraph_text(element),
                mixed_format=len({key for _, key in runs}) > 1,
                blocked_reason=_blocked_reason(element),
            )
        )
    parsed.flags = _document_flags(path, document)
    return parsed


def _set_paragraph_text(paragraph, text: str) -> None:
    runs = [run for run in paragraph.iterchildren() if run.tag == W_R]
    if not runs:
        runs = [OxmlElement("w:r")]
        paragraph.append(runs[0])
    for run in runs:
        for child in list(run):
            if child.tag in TEXT_NODES:
                run.remove(child)
    # 清空后只剩 rPr 的 run 不再承载任何内容，删掉，避免导出件里留一堆空格式壳。
    for run in runs[1:]:
        if all(child.tag == W_RPR for child in run):
            paragraph.remove(run)
    node = OxmlElement("w:t")
    node.text = text
    node.set(XML_SPACE, "preserve")
    position = 1 if runs[0].find(W_RPR) is not None else 0
    runs[0].insert(position, node)


def apply(source: Path, destination: Path, texts: dict[str, str]) -> ExportReport:
    document = Document(str(source))
    report = ExportReport()
    seen: set[str] = set()

    for anchor, kind, element in _walk_blocks(document):
        if anchor not in texts:
            report.untouched += 1
            continue
        seen.add(anchor)
        reason = _blocked_reason(element)
        if reason:
            report.skipped.append({"anchor": anchor, "reason": reason})
            continue
        text = texts[anchor]
        if not text.strip():
            report.untouched += 1
            continue
        _set_paragraph_text(element, text)
        report.rewritten += 1

    report.unknown_anchors = sorted(set(texts) - seen)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.with_name(destination.name + ".tmp")
    document.save(str(temp))
    temp.replace(destination)
    return report
