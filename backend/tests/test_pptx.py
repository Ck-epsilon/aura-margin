from __future__ import annotations

import re

from pathlib import Path

from fastapi.testclient import TestClient
from pptx import Presentation
from pptx.util import Inches, Pt

from app.documents import export_document, parse_document


def build_presentation(path: Path) -> Path:
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Supplier Agreement"
    body = slide.placeholders[1].text_frame
    body.text = "Payment within 30 days."
    paragraph = body.add_paragraph()
    paragraph.text = "Confidential information."

    table_shape = slide.shapes.add_table(
        rows=2, cols=2, left=Inches(1), top=Inches(4), width=Inches(4), height=Inches(1)
    )
    table = table_shape.table
    table.cell(0, 0).text = "Item"
    table.cell(0, 1).text = "Amount"
    table.cell(1, 0).text = "Translation"
    table.cell(1, 1).text = "1000"
    prs.save(path)
    return path


def test_parse_pptx_builds_paragraph_blocks(tmp_path: Path) -> None:
    path = build_presentation(tmp_path / "deck.pptx")
    parsed = parse_document(path)

    texts = [block.text for block in parsed.blocks]
    assert "Supplier Agreement" in texts
    assert "Payment within 30 days." in texts
    assert "Item" in texts
    assert "1000" in texts
    assert all(block.anchor.startswith("slide[0]") for block in parsed.blocks)


def test_export_pptx_rewrites_and_clears(tmp_path: Path) -> None:
    source = build_presentation(tmp_path / "deck.pptx")
    anchors = {block.text: block.anchor for block in parse_document(source).blocks}
    destination = tmp_path / "out" / "deck_译文.pptx"

    report = export_document(
        source,
        destination,
        {
            anchors["Supplier Agreement"]: "供应商协议",
            anchors["Item"]: "项目",
        },
    )

    assert report.rewritten == 2
    assert report.cleared >= 3

    reparsed = parse_document(destination)
    texts = [block.text for block in reparsed.blocks]
    assert "供应商协议" in texts
    assert "项目" in texts
    assert "Payment within 30 days." not in texts
    assert "1000" not in texts


def test_export_pptx_keeps_run_format(tmp_path: Path) -> None:
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    shape = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
    run = shape.text_frame.paragraphs[0].add_run()
    run.text = "Bold heading"
    run.font.bold = True
    run.font.size = Pt(24)
    run.font.name = "Arial"
    source = tmp_path / "format.pptx"
    prs.save(source)

    anchor = parse_document(source).blocks[0].anchor
    destination = tmp_path / "out" / "format.pptx"
    export_document(
        source,
        destination,
        {anchor: "加粗标题"},
        font={"family": "微软雅黑", "size_pt": 18},
    )

    reparsed = Presentation(str(destination))
    paragraph = next(
        paragraph
        for slide in reparsed.slides
        for shape in slide.shapes
        if shape.has_text_frame
        for paragraph in shape.text_frame.paragraphs
        if paragraph.text
    )
    assert paragraph.text == "加粗标题"
    run = paragraph.runs[0]
    assert run.font.bold is True
    assert run.font.name == "微软雅黑"
    assert run.font.size == Pt(18)


def test_upload_pptx_and_export(client: TestClient, tmp_path: Path) -> None:
    path = build_presentation(tmp_path / "deck.pptx")
    job = client.post("/api/jobs", json={"title": "幻灯片", "client_name": "张三"}).json()

    with path.open("rb") as handle:
        response = client.post(
            f"/api/jobs/{job['id']}/documents",
            files={
                "file": (
                    "deck.pptx",
                    handle,
                    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                )
            },
        )
    assert response.status_code == 201, response.text
    document = response.json()["document"]
    assert document["format"] == "pptx"

    segments = client.get(f"/api/documents/{document['id']}/segments").json()
    target = next(item for item in segments if item["source_text"] == "Supplier Agreement")
    client.patch(f"/api/segments/{target['id']}", json={"target_text": "供应商协议"})

    exported = client.post(f"/api/documents/{document['id']}/export?force=true")
    assert exported.status_code == 200, exported.text
    assert re.search(r"_译文-\d{8}-\d{6}\.pptx$", exported.json()["rel_path"])

    reparsed = Presentation(exported.json()["path"])
    texts = [
        paragraph.text
        for slide in reparsed.slides
        for shape in slide.shapes
        if shape.has_text_frame
        for paragraph in shape.text_frame.paragraphs
    ]
    assert "供应商协议" in texts
