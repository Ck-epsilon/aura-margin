from __future__ import annotations

from pathlib import Path

from docx import Document
from openpyxl import Workbook, load_workbook
from pptx import Presentation
from pptx.util import Inches

from app.documents import docx as word
from app.documents import pptx as slides
from app.documents import xlsx as sheets


def test_docx_bilingual_keeps_source_and_inserts_translation(
    sample_docx: Path, tmp_path: Path
) -> None:
    destination = tmp_path / "out" / "bilingual.docx"
    report = word.apply(
        sample_docx,
        destination,
        {"body/p[2]": "第二条：三十日内付款。"},
        mode="bilingual",
    )

    assert report.rewritten == 1
    paragraphs = [paragraph.text for paragraph in Document(str(destination)).paragraphs]
    source = "第二条 付款方式：合同签署后三十日内付清。"
    index = paragraphs.index(source)
    assert paragraphs[index + 1] == "第二条：三十日内付款。"
    assert "服务协议 / Service Agreement" in paragraphs


def test_xlsx_bilingual_adds_comparison_sheet(tmp_path: Path) -> None:
    source = tmp_path / "pairs.xlsx"
    workbook = Workbook()
    workbook.active["A1"] = "Hello"
    workbook.active["B1"] = "World"
    workbook.save(source)

    destination = tmp_path / "out" / "pairs-bilingual.xlsx"
    report = sheets.apply(
        source,
        destination,
        {"sheet[0]/r[1]/c[1]": "你好"},
        mode="bilingual",
    )

    assert report.rewritten == 1
    exported = load_workbook(destination)
    assert exported["Sheet"]["A1"].value == "Hello", "原表不能动"
    comparison = exported["Sheet 对照"]
    assert comparison["A1"].value == "Hello"
    assert comparison["B1"].value == "你好"
    assert comparison["C1"].value == "World"
    assert comparison["D1"].value is None
    exported.close()


def test_pptx_bilingual_duplicates_paragraph(tmp_path: Path) -> None:
    source = tmp_path / "deck.pptx"
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    frame = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
    frame.text_frame.text = "Hello"
    presentation.save(source)

    parsed = slides.parse(source)
    anchor = parsed.blocks[0].anchor
    destination = tmp_path / "out" / "deck-bilingual.pptx"
    report = slides.apply(source, destination, {anchor: "你好"}, mode="bilingual")

    assert report.rewritten == 1
    exported = Presentation(str(destination))
    texts = [
        paragraph.text
        for shape in exported.slides[0].shapes
        if shape.has_text_frame
        for paragraph in shape.text_frame.paragraphs
    ]
    assert "Hello" in texts
    assert "你好" in texts
    frames = [
        shape.text_frame for shape in exported.slides[0].shapes if shape.has_text_frame
    ]
    assert any(frame.auto_size is not None for frame in frames), "双段后应设置自动缩放"


def test_export_rejects_unknown_mode(client, sample_docx: Path, upload_doc) -> None:
    job = client.post("/api/jobs", json={"title": "模式"}).json()
    document = upload_doc(job["id"], sample_docx).json()["document"]

    response = client.post(f"/api/documents/{document['id']}/export?mode=sideways")
    assert response.status_code == 400
    assert "translation" in response.json()["detail"]


def test_export_api_bilingual_writes_both_languages(
    client, sample_docx: Path, upload_doc
) -> None:
    job = client.post("/api/jobs", json={"title": "对照"}).json()
    document = upload_doc(job["id"], sample_docx).json()["document"]
    segments = client.get(f"/api/documents/{document['id']}/segments").json()
    for segment in segments:
        client.patch(
            f"/api/segments/{segment['id']}",
            json={"target_text": f"对照译文 {segment['seq_index']}"},
        )

    response = client.post(
        f"/api/documents/{document['id']}/export?force=true&mode=bilingual"
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "bilingual"
    assert "_对照-" in body["rel_path"]

    paragraph_texts = [p.text for p in Document(body["path"]).paragraphs]
    assert any(text.startswith("对照译文") for text in paragraph_texts)
    assert "第二条 付款方式：合同签署后三十日内付清。" in paragraph_texts


def test_export_api_xlsx_bilingual(client, tmp_path: Path) -> None:
    source = tmp_path / "api-pairs.xlsx"
    workbook = Workbook()
    workbook.active["A1"] = "Hello"
    workbook.save(source)
    job = client.post("/api/jobs", json={"title": "xlsx 对照"}).json()
    with source.open("rb") as handle:
        document = client.post(
            f"/api/jobs/{job['id']}/documents",
            files={"file": ("api-pairs.xlsx", handle, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        ).json()["document"]
    segment = client.get(f"/api/documents/{document['id']}/segments").json()[0]
    client.patch(f"/api/segments/{segment['id']}", json={"target_text": "你好"})

    response = client.post(
        f"/api/documents/{document['id']}/export?force=true&mode=bilingual"
    )
    assert response.status_code == 200, response.text
    exported = load_workbook(response.json()["path"])
    assert exported["Sheet"]["A1"].value == "Hello"
    assert exported["Sheet 对照"]["B1"].value == "你好"
    exported.close()


def test_export_api_pptx_bilingual(client, tmp_path: Path) -> None:
    source = tmp_path / "api-deck.pptx"
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    frame = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
    frame.text_frame.text = "Hello"
    deck.save(source)
    job = client.post("/api/jobs", json={"title": "pptx 对照"}).json()
    with source.open("rb") as handle:
        document = client.post(
            f"/api/jobs/{job['id']}/documents",
            files={"file": ("api-deck.pptx", handle, "application/vnd.openxmlformats-officedocument.presentationml.presentation")},
        ).json()["document"]
    segment = client.get(f"/api/documents/{document['id']}/segments").json()[0]
    client.patch(f"/api/segments/{segment['id']}", json={"target_text": "你好"})

    response = client.post(
        f"/api/documents/{document['id']}/export?force=true&mode=bilingual"
    )
    assert response.status_code == 200, response.text
    exported = Presentation(response.json()["path"])
    texts = [
        paragraph.text
        for shape in exported.slides[0].shapes
        if shape.has_text_frame
        for paragraph in shape.text_frame.paragraphs
    ]
    assert "Hello" in texts
    assert "你好" in texts

