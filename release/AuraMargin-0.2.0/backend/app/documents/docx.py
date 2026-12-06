"""docx 的分段与回写。

排版保留靠的不是重新排版，而是"只改目标文本节点，其余 OPC 部件原样带回"。
解析与回写共用同一套遍历顺序（body 段落 → 表格 → 单元格 → 页眉页脚），
锚点在两次遍历之间才稳定。

已知边界（实测）：
- 段内多个 run 格式不同时，回写会把整段拉平为第一个 run 的格式，解析阶段标
  `mixed_format`，由交稿检查提示人工确认。
- 含超链接、域代码、内容控件的段落不回写，原样保留并列入报告。
- 含修订痕迹的文档先按「接受全部修订」处理再解析与回写（原文件不动），
  删除的内容会被丢弃，插入的内容并回正文。
- 脚注、批注、文本框不在本模块范围内，解析阶段以 flags 提示。
"""

from __future__ import annotations

import hashlib
import re
import zipfile
from copy import deepcopy
from pathlib import Path
from typing import Iterator

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree

from app.documents.common import Block, ExportReport, ParsedDocument

W_P = qn("w:p")
W_TBL = qn("w:tbl")
W_TR = qn("w:tr")
W_TC = qn("w:tc")
W_R = qn("w:r")
W_T = qn("w:t")
W_RPR = qn("w:rPr")
W_PPR = qn("w:pPr")
W_PSTYLE = qn("w:pStyle")
W_B = qn("w:b")
W_I = qn("w:i")
W_COLOR = qn("w:color")
W_U = qn("w:u")
W_SZ = qn("w:sz")
W_SZCS = qn("w:szCs")
W_TAB = qn("w:tab")
W_BR = qn("w:br")
W_CR = qn("w:cr")
W_TXBX = qn("w:txbxContent")
W_INS = qn("w:ins")
W_DEL = qn("w:del")
W_MOVEFROM = qn("w:moveFrom")
W_MOVETO = qn("w:moveTo")
W_DELTEXT = qn("w:delText")
W_INSTR = qn("w:instrText")
W_HYPERLINK = qn("w:hyperlink")
W_FLDSIMPLE = qn("w:fldSimple")
W_SDT = qn("w:sdt")
W_SDTCONTENT = qn("w:sdtContent")

XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
TEXT_NODES = {W_T, W_TAB, W_BR, W_CR, W_DELTEXT}
SKIP_SUBTREES = {W_TXBX, W_DEL, W_INS, W_MOVEFROM, W_MOVETO}
# 承载可见文字的容器。改写时整体替换，清空时整体移除。
TEXT_CONTAINERS = {W_R, W_HYPERLINK, W_FLDSIMPLE, W_SDT, W_INS, W_DEL, W_MOVETO, W_MOVEFROM}
DELETIONS = (W_DEL, W_MOVEFROM)
INSERTIONS = (W_INS, W_MOVETO)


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


def accept_revisions(document) -> int:
    """按「接受全部修订」处理：删掉删除痕迹，把插入的内容并回正文。

    解析与回写都先做这一步，两边的段落锚点才对得上；原文件不动，
    导出件是接受修订后的版本。
    """
    roots = [document.element.body]
    roots.extend(element for _, element in _header_footer_elements(document))
    count = 0
    for root in roots:
        for tag in DELETIONS:
            for node in root.findall(f".//{tag}"):
                parent = node.getparent()
                if parent is not None:
                    parent.remove(node)
                    count += 1
        for tag in INSERTIONS:
            for node in root.findall(f".//{tag}"):
                parent = node.getparent()
                if parent is None:
                    continue
                index = parent.index(node)
                for child in list(node):
                    parent.insert(index, child)
                    index += 1
                parent.remove(node)
                count += 1
    return count


def _blocked_reason(paragraph) -> str | None:
    if paragraph.find(f".//{W_HYPERLINK}") is not None:
        return "含超链接"
    if paragraph.find(f".//{W_FLDSIMPLE}") is not None or paragraph.find(f".//{W_INSTR}") is not None:
        return "含域代码"
    if paragraph.find(f".//{W_SDT}") is not None:
        return "含内容控件"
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
    return flags


def parse(path: Path) -> ParsedDocument:
    document = Document(str(path))
    revisions = accept_revisions(document)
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
    if revisions:
        parsed.flags.append(
            f"含 {revisions} 处修订痕迹，已按「接受全部修订」处理后再翻译"
        )
    return parsed


def _paragraph_style(paragraph) -> str:
    ppr = paragraph.find(W_PPR)
    node = ppr.find(W_PSTYLE) if ppr is not None else None
    return node.get(qn("w:val"), "") if node is not None else ""


def _clear_paragraph(paragraph) -> bool:
    removed = False
    for child in list(paragraph):
        if child.tag in TEXT_CONTAINERS:
            paragraph.remove(child)
            removed = True
    return removed


def _build_rpr(source_run, family: str, size_pt: float | None):
    """按 OOXML 规定顺序拼一个干净的 rPr：字体、粗斜体、颜色、字号、下划线。"""
    rpr = OxmlElement("w:rPr")
    if family:
        fonts = OxmlElement("w:rFonts")
        for attribute in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
            fonts.set(qn(attribute), family)
        rpr.append(fonts)
    source = source_run.find(W_RPR) if source_run is not None else None
    if source is not None:
        for tag in (W_B, W_I, W_COLOR):
            node = source.find(tag)
            if node is not None:
                rpr.append(deepcopy(node))
    if size_pt:
        half_points = str(int(round(size_pt * 2)))
        for tag in ("w:sz", "w:szCs"):
            node = OxmlElement(tag)
            node.set(qn("w:val"), half_points)
            rpr.append(node)
    if source is not None:
        node = source.find(W_U)
        if node is not None:
            rpr.append(deepcopy(node))
    return rpr


def _replace_paragraph(paragraph, text: str, font: dict | None) -> bool:
    """整段换成一行译文，返回是否顺带丢掉了超链接。"""
    had_link = paragraph.find(f".//{W_HYPERLINK}") is not None
    font = font or {}
    size_pt = font.get("size_pt")
    if size_pt and _paragraph_style(paragraph) not in ("", "Normal"):
        size_pt = None  # 标题等样式段落保留原字号，只换字体
    source_run = next((run for run in paragraph.iterchildren() if run.tag == W_R), None)
    rpr = _build_rpr(source_run, font.get("family") or "", size_pt)
    _clear_paragraph(paragraph)
    run = OxmlElement("w:r")
    if len(rpr):
        run.append(rpr)
    node = OxmlElement("w:t")
    node.text = text
    node.set(XML_SPACE, "preserve")
    run.append(node)
    paragraph.append(run)
    return had_link


def apply(
    source: Path,
    destination: Path,
    texts: dict[str, str],
    *,
    font: dict | None = None,
    clear_untranslated: bool = True,
    mode: str = "translation",
) -> ExportReport:
    """回写译文。

    mode="translation"：只输出译文，没有译文的正文段落清空。
    mode="bilingual"：原文段落保留，紧跟一段译文；未译段落保持原样。

    页眉页脚通常不翻译，保留原样。段落样式、编号、表格结构都不动。
    """
    if mode not in ("translation", "bilingual"):
        raise ValueError("导出模式只能是 translation 或 bilingual")
    document = Document(str(source))
    accept_revisions(document)
    report = ExportReport()
    seen: set[str] = set()

    if mode == "bilingual":
        for anchor, kind, element in _walk_blocks(document):
            text = texts.get(anchor)
            if text is None:
                report.untouched += 1
                continue
            seen.add(anchor)
            duplicate = deepcopy(element)
            element.addnext(duplicate)
            if _replace_paragraph(duplicate, text, font):
                report.links_removed += 1
            report.rewritten += 1
        report.unknown_anchors = sorted(set(texts) - seen)
        destination.parent.mkdir(parents=True, exist_ok=True)
        temp = destination.with_name(destination.name + ".tmp")
        document.save(str(temp))
        temp.replace(destination)
        return report

    for anchor, kind, element in _walk_blocks(document):
        text = texts.get(anchor)
        if text is None:
            if not clear_untranslated or kind in ("header", "footer"):
                report.untouched += 1
                continue
            if not paragraph_text(element).strip():
                report.untouched += 1
                continue
            if element.find(f".//{W_HYPERLINK}") is not None:
                report.links_removed += 1
            if _clear_paragraph(element):
                report.cleared += 1
            else:
                report.untouched += 1
            continue
        seen.add(anchor)
        if _replace_paragraph(element, text, font):
            report.links_removed += 1
        report.rewritten += 1

    report.unknown_anchors = sorted(set(texts) - seen)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.with_name(destination.name + ".tmp")
    document.save(str(temp))
    temp.replace(destination)
    return report
