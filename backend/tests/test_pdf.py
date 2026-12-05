from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.documents import export_document, parse_document


def build_pdf(path: Path, *, blank_page: bool = False) -> Path:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "Payment within 30 days.")
    if blank_page:
        document.new_page()
    document.save(str(path))
    document.close()
    return path


def test_parse_pdf_extracts_blocks(tmp_path: Path) -> None:
    parsed = parse_document(build_pdf(tmp_path / "a.pdf"))
    assert len(parsed.blocks) == 1
    assert "Payment within 30 days." in parsed.blocks[0].text
    assert parsed.blocks[0].anchor.startswith("page[0]")


def test_scanned_page_is_flagged(tmp_path: Path) -> None:
    parsed = parse_document(build_pdf(tmp_path / "b.pdf", blank_page=True))
    assert any("扫描件" in flag for flag in parsed.flags)


def test_pdf_export_is_rejected(tmp_path: Path) -> None:
    source = build_pdf(tmp_path / "c.pdf")
    with pytest.raises(ValueError, match="PDF 只能提取"):
        export_document(source, tmp_path / "out.pdf", {})


def test_upload_pdf_counts_and_refuses_export(client: TestClient, tmp_path: Path) -> None:
    path = build_pdf(tmp_path / "d.pdf")
    job = client.post("/api/jobs", json={"title": "PDF 稿", "client_name": "张三"}).json()

    with path.open("rb") as handle:
        response = client.post(
            f"/api/jobs/{job['id']}/documents",
            files={"file": ("d.pdf", handle, "application/pdf")},
        )
    assert response.status_code == 201, response.text
    document = response.json()["document"]
    assert document["format"] == "pdf"

    segments = client.get(f"/api/documents/{document['id']}/segments").json()
    assert len(segments) == 1
    assert "Payment" in segments[0]["source_text"]

    counts = client.get(f"/api/documents/{document['id']}/count").json()
    assert float(counts["source"]["value"]) > 0

    client.patch(f"/api/segments/{segments[0]['id']}", json={"target_text": "三十天内付款。"})
    exported = client.post(f"/api/documents/{document['id']}/export?force=true")
    assert exported.status_code == 400
    assert "PDF" in exported.json()["detail"]
