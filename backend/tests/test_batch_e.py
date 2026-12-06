from __future__ import annotations

from pathlib import Path

import openpyxl
from docx import Document
from fastapi.testclient import TestClient
from pptx import Presentation

from app.documents import export_document, parse_document


def build_pptx_with_notes(path: Path) -> Path:
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    box = slide.shapes.add_textbox(0, 0, 100, 100)
    box.text_frame.text = "Agenda"
    slide.notes_slide.notes_text_frame.text = "记得放慢语速。"
    prs.save(path)
    return path


def test_pptx_notes_are_segmented_and_rewritten(tmp_path: Path) -> None:
    source = build_pptx_with_notes(tmp_path / "notes.pptx")
    parsed = parse_document(source)
    texts = {block.anchor: block.text for block in parsed.blocks}
    assert texts.get("slide[0]/notes/p[0]") == "记得放慢语速。"

    destination = tmp_path / "out" / "notes_译文.pptx"
    report = export_document(source, destination, {"slide[0]/notes/p[0]": "Remember to slow down."})
    assert report.rewritten == 1

    reparsed = parse_document(destination)
    notes = {block.anchor: block.text for block in reparsed.blocks}
    assert notes.get("slide[0]/notes/p[0]") == "Remember to slow down."


def test_xlsx_truncation_is_flagged(tmp_path: Path) -> None:
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet["A1"] = "Header"
    sheet["A6000"] = "Far away"
    path = tmp_path / "wide.xlsx"
    workbook.save(path)

    parsed = parse_document(path)
    assert any("只处理前" in flag for flag in parsed.flags)


def test_asset_can_be_blacklisted_and_reviewed(client: TestClient) -> None:
    with client.app.state.db.session() as conn:
        conn.execute(
            "INSERT INTO asset_batches (id, root, status, file_count, pair_count, created_at)"
            " VALUES ('bat-1', 'x', 'done', 1, 1, '2026-01-01')"
        )
        cursor = conn.execute(
            "INSERT INTO assets (batch_id, tier, source_text, target_text, source_path,"
            " source_hash, score, created_at)"
            " VALUES ('bat-1', 'TIER1', 'payment terms', '付款条款', 'p', 'hash-1', 1.0, '2026-01-01')"
        )
        asset_id = cursor.lastrowid
        conn.execute(
            "INSERT INTO assets_fts (rowid, tokens) VALUES (?, ?)",
            (asset_id, "payment terms 付款条款"),
        )

    hits = client.get("/api/assets/search", params={"q": "payment"}).json()
    assert any(hit["id"] == asset_id for hit in hits)

    marked = client.post(f"/api/assets/{asset_id}/mark", json={"blacklisted": True}).json()
    assert marked["blacklisted"] is True

    hits = client.get("/api/assets/search", params={"q": "payment"}).json()
    assert all(hit["id"] != asset_id for hit in hits)

    reviewed = client.post(f"/api/assets/{asset_id}/mark", json={"reviewed": True}).json()
    assert reviewed["reviewed"] is True


def test_segment_update_detects_stale_write(
    client: TestClient, upload_doc, sample_docx: Path
) -> None:
    job = client.post("/api/jobs", json={"title": "并发"}).json()
    document = upload_doc(job["id"], sample_docx).json()["document"]
    segment = client.get(f"/api/documents/{document['id']}/segments").json()[2]

    first = client.patch(
        f"/api/segments/{segment['id']}",
        json={"target_text": "第一版", "expected_updated_at": segment["updated_at"]},
    )
    assert first.status_code == 200

    second = client.patch(
        f"/api/segments/{segment['id']}",
        json={"target_text": "第二版", "expected_updated_at": segment["updated_at"]},
    )
    assert second.status_code == 409
    detail = second.json()["detail"]
    assert detail["current"]["target_text"] == "第一版"

    without_check = client.patch(
        f"/api/segments/{segment['id']}", json={"target_text": "第三版"}
    )
    assert without_check.status_code == 200
