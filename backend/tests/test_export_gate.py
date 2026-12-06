from __future__ import annotations

from pathlib import Path

from docx import Document
from fastapi.testclient import TestClient


def make_docx(path: Path, text: str) -> Path:
    document = Document()
    document.add_paragraph(text)
    document.save(path)
    return path


def setup(client: TestClient, tmp_path: Path, text: str) -> dict:
    job = client.post("/api/jobs", json={"title": "导出闸门"}).json()
    source = make_docx(tmp_path / "gate.docx", text)
    with source.open("rb") as handle:
        document = client.post(
            f"/api/jobs/{job['id']}/documents",
            files={
                "file": (
                    "gate.docx",
                    handle,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        ).json()["document"]
    segment = client.get(f"/api/documents/{document['id']}/segments").json()[0]
    return {"document": document, "segment": segment}


def test_number_mismatch_blocks_export(client: TestClient, tmp_path: Path) -> None:
    context = setup(client, tmp_path, "Payment is due within 30 days.")
    client.patch(
        f"/api/segments/{context['segment']['id']}",
        json={"target_text": "付款期限为三十天。"},
    )
    response = client.post(f"/api/documents/{context['document']['id']}/export")
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert "不一致" in detail["message"]
    assert detail["issues"][0]["kind"] == "number"

    forced = client.post(
        f"/api/documents/{context['document']['id']}/export?force=true"
    )
    assert forced.status_code == 200, forced.text


def test_matching_numbers_allow_export(client: TestClient, tmp_path: Path) -> None:
    context = setup(client, tmp_path, "Payment is due within 30 days.")
    client.patch(
        f"/api/segments/{context['segment']['id']}",
        json={"target_text": "付款应在 30 天内完成。"},
    )
    response = client.post(f"/api/documents/{context['document']['id']}/export")
    assert response.status_code == 200, response.text


def test_placeholder_mismatch_blocks_export(client: TestClient, tmp_path: Path) -> None:
    context = setup(client, tmp_path, "Hello {{name}}, your order is ready.")
    client.patch(
        f"/api/segments/{context['segment']['id']}",
        json={"target_text": "你好，你的订单好了。"},
    )
    response = client.post(f"/api/documents/{context['document']['id']}/export")
    assert response.status_code == 409
    kinds = [item["kind"] for item in response.json()["detail"]["issues"]]
    assert "placeholder" in kinds
