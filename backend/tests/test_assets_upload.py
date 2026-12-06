from __future__ import annotations

import io

from fastapi.testclient import TestClient


def test_assets_upload_csv_creates_pairs(client: TestClient) -> None:
    payload = "原文,译文\nHello,你好\nWorld,世界\n".encode("utf-8")
    response = client.post(
        "/api/assets/upload",
        files={"files": ("pairs.csv", payload, "text/csv")},
    )
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["inserted"] == 2
    assert data["stats"]["tier1"] + data["stats"]["tier2"] == 2

    results = client.get("/api/assets/search", params={"q": "Hello"}).json()
    assert any(item["source_text"] == "Hello" for item in results)


def test_assets_upload_rejects_unsupported_files(client: TestClient) -> None:
    response = client.post(
        "/api/assets/upload",
        files={"files": ("notes.pdf", b"%PDF-1.4", "application/pdf")},
    )
    assert response.status_code == 400
    assert "没有可识别的文件" in response.json()["detail"]
