"""pptx 的切段与回写。

一段一个锚点：`slide[0]/shape[2]/p[1]`，表格单元格是
`slide[0]/shape[2]/table/r[0]/c[1]/p[0]`，组合形状会多一层 `/group`。
回写只换段落里的文字，保留原 run 的字符格式（rPr 整体复制）。
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.util import Pt
from lxml import etree

from app.documents.common import Block, ExportReport, ParsedDocument

A_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _run_key(run) -> str:
    rpr = run._r.find(f"{A_NS}rPr")
    if rpr is None:
        return ""
    return etree.tostring(rpr, encoding="unicode")


def _paragraph_runs(paragraph) -> list:
    return [run for run in paragraph.runs if run.text]


def _walk_shapes(shapes, prefix: str):
    for shape_index, shape in enumerate(shapes):
        path = f"{prefix}/shape[{shape_index}]"
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _walk_shapes(shape.shapes, f"{path}/group")
            continue
        if getattr(shape, "has_text_frame", False) and shape.has_text_frame:
            for index, paragraph in enumerate(shape.text_frame.paragraphs):
                yield f"{path}/p[{index}]", paragraph
        if getattr(shape, "has_table", False) and shape.has_table:
            for row_index, row in enumerate(shape.table.rows):
                for cell_index, cell in enumerate(row.cells):
                    for index, paragraph in enumerate(cell.text_frame.paragraphs):
                        yield (
                            f"{path}/table/r[{row_index}]/c[{cell_index}]/p[{index}]",
                            paragraph,
                        )


def _iter_paragraphs(presentation):
    for slide_index, slide in enumerate(presentation.slides):
        yield from _walk_shapes(slide.shapes, f"slide[{slide_index}]")
        if getattr(slide, "has_notes_slide", False):
            frame = slide.notes_slide.notes_text_frame
            if frame is None:
                continue
            for index, paragraph in enumerate(frame.paragraphs):
                yield f"slide[{slide_index}]/notes/p[{index}]", paragraph


def parse(path: Path) -> ParsedDocument:
    presentation = Presentation(str(path))
    parsed = ParsedDocument()
    for anchor, paragraph in _iter_paragraphs(presentation):
        text = paragraph.text.strip()
        if not text:
            continue
        runs = _paragraph_runs(paragraph)
        keys = {_run_key(run) for run in runs}
        parsed.blocks.append(
            Block(
                anchor=anchor,
                kind="slide",
                text=text,
                mixed_format=len(keys) > 1,
                blocked_reason=None,
            )
        )
    return parsed


def _set_paragraph(paragraph, text: str, font: dict | None) -> bool:
    runs = list(paragraph.runs)
    had_link = any(getattr(run.hyperlink, "address", None) for run in runs)
    base = runs[0] if runs else None
    base_rpr = base._r.find(f"{A_NS}rPr") if base is not None else None

    for run in runs:
        run._r.getparent().remove(run._r)

    new_run = paragraph.add_run()
    new_run.text = text.replace("\n", " ")
    if base_rpr is not None:
        new_run._r.insert(0, deepcopy(base_rpr))

    if font:
        family = font.get("family") or ""
        size = font.get("size_pt")
        if family:
            new_run.font.name = family
        if size:
            new_run.font.size = Pt(float(size))
    return had_link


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
    presentation = Presentation(str(source))
    report = ExportReport()
    seen: set[str] = set()

    if mode == "bilingual":
        from pptx.text.text import _Paragraph

        for anchor, paragraph in _iter_paragraphs(presentation):
            text = texts.get(anchor)
            if text is None:
                report.untouched += 1
                continue
            seen.add(anchor)
            duplicate = deepcopy(paragraph._p)
            paragraph._p.addnext(duplicate)
            clone = _Paragraph(duplicate, paragraph._parent)
            if _set_paragraph(clone, text, font):
                report.links_removed += 1
            report.rewritten += 1
        report.unknown_anchors = sorted(set(texts) - seen)
        destination.parent.mkdir(parents=True, exist_ok=True)
        temp = destination.with_name(destination.name + ".tmp")
        presentation.save(str(temp))
        temp.replace(destination)
        return report

    for anchor, paragraph in _iter_paragraphs(presentation):
        text = texts.get(anchor)
        if text is None:
            if paragraph.text.strip():
                for run in list(paragraph.runs):
                    run._r.getparent().remove(run._r)
                report.cleared += 1
            else:
                report.untouched += 1
            continue
        seen.add(anchor)
        if _set_paragraph(paragraph, text, font):
            report.links_removed += 1
        report.rewritten += 1

    report.unknown_anchors = sorted(set(texts) - seen)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.with_name(destination.name + ".tmp")
    presentation.save(str(temp))
    temp.replace(destination)
    return report
