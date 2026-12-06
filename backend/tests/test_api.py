from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.documents import docx as word
from app.main import create_app


def upload(client: TestClient, job_id: str, path: Path):
    with path.open("rb") as handle:
        return client.post(
            f"/api/jobs/{job_id}/documents",
            files={
                "file": (
                    path.name,
                    handle,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )


def test_api_requires_token(settings: Settings) -> None:
    app = create_app(settings)
    with TestClient(app, base_url=f"http://127.0.0.1:{settings.port}") as client:
        assert client.get("/api/health").status_code == 401
        assert client.get("/api/health", headers={"x-studio-token": "wrong"}).status_code == 401


def test_api_rejects_foreign_origin(client: TestClient) -> None:
    response = client.get("/api/health", headers={"origin": "https://evil.example"})
    assert response.status_code == 403


def test_api_rejects_foreign_host(settings: Settings) -> None:
    app = create_app(settings)
    with TestClient(app, base_url="http://evil.example") as client:
        response = client.get("/api/health", headers={"x-studio-token": settings.token})
        assert response.status_code == 403


def test_health_reports_database(client: TestClient) -> None:
    body = client.get("/api/health").json()
    assert body["app"] == "aura-margin"
    assert body["database"]["ok"] is True


def test_full_flow(client: TestClient, sample_docx: Path) -> None:
    job = client.post("/api/jobs", json={"title": "合同翻译", "client_name": "张三"}).json()
    assert job["status"] == "NEW_INQUIRY"

    response = upload(client, job["id"], sample_docx)
    assert response.status_code == 201, response.text
    payload = response.json()
    document = payload["document"]
    assert payload["segment_count"] >= 8

    segments = client.get(f"/api/documents/{document['id']}/segments").json()
    target = next(item for item in segments if item["anchor"] == "body/p[2]")

    patched = client.patch(
        f"/api/segments/{target['id']}",
        json={"target_text": "Clause 2: pay within 30 days."},
    )
    assert patched.status_code == 200
    assert patched.json()["target_text"] == "Clause 2: pay within 30 days."

    counts = client.get(f"/api/documents/{document['id']}/count").json()
    assert float(counts["source"]["value"]) > 0
    assert float(counts["target"]["value"]) > 0

    blocked = client.post(f"/api/documents/{document['id']}/export")
    assert blocked.status_code == 409
    facts = blocked.json()["detail"]
    assert facts["translated"] == 1
    assert facts["untranslated"] == facts["total"] - 1
    assert facts["risky"] >= 1

    exported = client.post(f"/api/documents/{document['id']}/export?force=true")
    assert exported.status_code == 200, exported.text
    body = exported.json()
    assert Path(body["path"]).exists()
    assert body["report"]["rewritten"] == 1
    assert body["report"]["cleared"] == 6

    reparsed = {block.anchor: block.text for block in word.parse(Path(body["path"])).blocks}
    assert reparsed["body/p[2]"] == "Clause 2: pay within 30 days."
    assert reparsed["body/p[0]"] == ""


def test_export_passes_when_every_segment_is_translated(client: TestClient, sample_docx: Path) -> None:
    job = client.post("/api/jobs", json={"title": "全译"}).json()
    document = upload(client, job["id"], sample_docx).json()["document"]
    segments = client.get(f"/api/documents/{document['id']}/segments").json()
    for segment in segments:
        client.patch(f"/api/segments/{segment['id']}", json={"target_text": f"译文 {segment['seq_index']}"})

    # 这份样例里的数字没带进译文，会触发数字保真闸门；本用例只验证全译后的导出统计，
    # 保真拦截由 test_export_gate.py 覆盖，所以这里显式放行。
    response = client.post(f"/api/documents/{document['id']}/export?force=true")
    assert response.status_code == 200, response.text
    report = response.json()["report"]
    assert report["rewritten"] == len(segments)
    assert report["cleared"] == 0


def test_export_font_setting(client: TestClient) -> None:
    response = client.put("/api/settings/export-font", json={"family": "宋体", "size_pt": 12})
    assert response.status_code == 200, response.text
    assert client.get("/api/settings").json()["export_font"] == {"family": "宋体", "size_pt": 12}

    assert client.put("/api/settings/export-font", json={"family": "宋体", "size_pt": 100}).status_code == 400
    assert client.put("/api/settings/export-font", json={"family": "", "size_pt": None}).status_code == 200


def test_custom_counting_rule(client: TestClient) -> None:
    response = client.put(
        "/api/counting-rules/custom_test",
        json={"name": "双倍字符", "formula": "chars_no_space * 2", "is_default": True},
    )
    assert response.status_code == 200, response.text

    settings = client.get("/api/settings").json()
    assert settings["default_rule_id"] == "custom_test"

    preview = client.post("/api/count/preview", json={"text": "甲方乙方"}).json()
    assert preview["value"] == "8.00"


def test_invalid_formula_is_rejected(client: TestClient) -> None:
    response = client.put(
        "/api/counting-rules/bad_rule",
        json={"name": "坏公式", "formula": "han + nope"},
    )
    assert response.status_code == 400
    assert "未知变量" in response.json()["detail"]
