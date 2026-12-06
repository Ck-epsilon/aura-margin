from __future__ import annotations

import zipfile
from pathlib import Path

from fastapi.testclient import TestClient


def test_delivery_pack_contains_export_qa_and_manifest(
    client: TestClient, sample_docx: Path, upload_doc
) -> None:
    job = client.post("/api/jobs", json={"title": "交付包任务", "client_name": "张三"}).json()
    document = upload_doc(job["id"], sample_docx).json()["document"]
    segment = client.get(f"/api/documents/{document['id']}/segments").json()[0]
    client.patch(f"/api/segments/{segment['id']}", json={"target_text": "交付译文"})

    response = client.post(
        f"/api/jobs/{job['id']}/delivery-pack",
        json={"mode": "bilingual"},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["name"].endswith(".zip")
    assert "manifest.json" in body["files"]

    zip_path = client.app.state.settings.root / "output" / "delivery" / body["name"]
    assert zip_path.exists()
    with zipfile.ZipFile(zip_path) as archive:
        names = set(archive.namelist())
    assert "manifest.json" in names
    assert "qa-report.json" in names
    assert any(name.endswith(".docx") for name in names)
    assert any(name.endswith(".eml") for name in names)

    download = client.get(f"/api/delivery/{body['name']}")
    assert download.status_code == 200

    activity = client.get("/api/activity?limit=20").json()["items"]
    assert any(item["kind"] == "deliver" for item in activity)


def test_delivery_pack_requires_translation(
    client: TestClient, sample_docx: Path, upload_doc
) -> None:
    job = client.post("/api/jobs", json={"title": "空交付"}).json()
    upload_doc(job["id"], sample_docx)

    response = client.post(f"/api/jobs/{job['id']}/delivery-pack", json={})
    assert response.status_code == 400
    assert "译文" in response.json()["detail"]


def test_delivery_pack_uses_the_document_with_translations(
    client: TestClient, tmp_path: Path
) -> None:
    from docx import Document

    first = tmp_path / "first.docx"
    second = tmp_path / "second.docx"
    document = Document(); document.add_paragraph("First source"); document.save(first)
    document = Document(); document.add_paragraph("Second source"); document.save(second)

    job = client.post("/api/jobs", json={"title": "多文件"}).json()
    for path in (first, second):
        with path.open("rb") as handle:
            uploaded = client.post(
                f"/api/jobs/{job['id']}/documents",
                files={"file": (path.name, handle, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            ).json()["document"]
    segment = client.get(f"/api/documents/{uploaded['id']}/segments").json()[0]
    client.patch(f"/api/segments/{segment['id']}", json={"target_text": "第二份译文"})

    response = client.post(f"/api/jobs/{job['id']}/delivery-pack", json={})
    assert response.status_code == 201, response.text
    zip_path = client.app.state.settings.root / "output" / "delivery" / response.json()["name"]
    with zipfile.ZipFile(zip_path) as archive:
        names = archive.namelist()
    assert any("second" in name for name in names), names


def test_delivery_pack_names_are_unique(client: TestClient, sample_docx: Path, upload_doc) -> None:
    job = client.post("/api/jobs", json={"title": "重复交付"}).json()
    document = upload_doc(job["id"], sample_docx).json()["document"]
    segment = client.get(f"/api/documents/{document['id']}/segments").json()[0]
    client.patch(f"/api/segments/{segment['id']}", json={"target_text": "译文"})

    first = client.post(f"/api/jobs/{job['id']}/delivery-pack", json={})
    second = client.post(f"/api/jobs/{job['id']}/delivery-pack", json={})
    assert first.status_code == second.status_code == 201
    assert first.json()["name"] != second.json()["name"]


def test_delivery_pack_accepts_explicit_document(client: TestClient, tmp_path: Path) -> None:
    from docx import Document

    paths = []
    for name in ("first.docx", "second.docx"):
        path = tmp_path / name
        doc = Document(); doc.add_paragraph(name); doc.save(path)
        paths.append(path)
    job = client.post("/api/jobs", json={"title": "指定文档"}).json()
    uploaded = []
    for path in paths:
        with path.open("rb") as handle:
            uploaded.append(
                client.post(
                    f"/api/jobs/{job['id']}/documents",
                    files={"file": (path.name, handle, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
                ).json()["document"]
            )
    segment = client.get(f"/api/documents/{uploaded[1]['id']}/segments").json()[0]
    client.patch(f"/api/segments/{segment['id']}", json={"target_text": "指定译文"})

    response = client.post(
        f"/api/jobs/{job['id']}/delivery-pack",
        json={"document_id": uploaded[1]["id"]},
    )
    assert response.status_code == 201, response.text
    zip_path = client.app.state.settings.root / "output" / "delivery" / response.json()["name"]
    with zipfile.ZipFile(zip_path) as archive:
        names = archive.namelist()
    assert any("second" in name for name in names)

    invalid = client.post(
        f"/api/jobs/{job['id']}/delivery-pack",
        json={"document_id": "missing"},
    )
    assert invalid.status_code == 400


def test_delivery_retention_and_cleanup(client: TestClient, sample_docx: Path, upload_doc, monkeypatch) -> None:
    monkeypatch.setenv("AURA_DELIVERY_KEEP", "1")
    job = client.post("/api/jobs", json={"title": "保留策略"}).json()
    document = upload_doc(job["id"], sample_docx).json()["document"]
    segment = client.get(f"/api/documents/{document['id']}/segments").json()[0]
    client.patch(f"/api/segments/{segment['id']}", json={"target_text": "译文"})

    for _ in range(3):
        assert client.post(f"/api/jobs/{job['id']}/delivery-pack", json={}).status_code == 201

    output = client.app.state.settings.root / "output" / "delivery"
    assert len(list(output.glob(f"交付包_{job['id']}_*.zip"))) == 1

    cleared = client.delete(f"/api/jobs/{job['id']}/delivery-packs")
    assert cleared.status_code == 200
    assert cleared.json()["deleted"] == 1
    assert len(list(output.glob(f"交付包_{job['id']}_*.zip"))) == 0


def test_clear_delivery_packs_rejects_unknown_job(client: TestClient) -> None:
    response = client.delete("/api/jobs/does-not-exist/delivery-packs")
    assert response.status_code == 404
