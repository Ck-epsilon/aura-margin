from __future__ import annotations

import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient


def test_health_report_is_green_on_fresh_workspace(client: TestClient) -> None:
    data = client.get("/api/system/health").json()
    assert data["ok"] is True
    names = [item["name"] for item in data["checks"]]
    assert "数据库完整" in names
    assert "工作区可写" in names
    assert "磁盘空间" in names
    assert data["version"]


def test_backup_creates_zip_and_verifies(client: TestClient) -> None:
    client.post("/api/jobs", json={"title": "备份测试", "client_name": "张三"})
    response = client.post("/api/system/backup")
    assert response.status_code == 201, response.text
    payload = response.json()

    path = Path(payload["path"])
    assert path.exists()
    assert payload["bytes"] > 0

    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        assert "db/studio.db" in names
        assert "manifest.json" in names
        manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
        assert manifest["file_count"] >= 1
        assert "secrets/" in manifest["excluded"]

    verified = client.post(f"/api/system/backups/{payload['name']}/verify").json()
    assert verified["ok"] is True, verified["problems"]
    assert verified["manifest"]["app_version"]


def test_secrets_never_enter_backup(client: TestClient) -> None:
    client.put(
        "/api/settings/llm",
        json={"base_url": "https://api.example.com/v1", "model": "m", "api_key": "sk-secret-value"},
    )
    payload = client.post("/api/system/backup").json()

    with zipfile.ZipFile(payload["path"]) as archive:
        blob = b"".join(archive.read(name) for name in archive.namelist())
    assert b"sk-secret-value" not in blob


def test_backup_list_and_missing_verify(client: TestClient) -> None:
    client.post("/api/system/backup")
    rows = client.get("/api/system/backups").json()
    assert len(rows) == 1
    assert rows[0]["name"].startswith("aura-margin-")
    assert client.post("/api/system/backups/nope.zip/verify").status_code == 404
