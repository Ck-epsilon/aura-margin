from __future__ import annotations

import secrets
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.llm.tasks import extract_json
from app.main import create_app


def make_client(tmp_path: Path, edition: str) -> TestClient:
    settings = Settings(
        root=tmp_path / f"ws-{edition}",
        port=17861,
        token=secrets.token_urlsafe(8),
        edition=edition,
    )
    settings.ensure_layout()
    return TestClient(create_app(settings), base_url="http://127.0.0.1:17861"), settings


class JsonGateway:
    model = "fake-model"

    def __init__(self, reply: str):
        self.reply = reply
        self.calls: list[list[dict]] = []

    def chat(self, messages, *, temperature=0.2, max_tokens=2000):
        self.calls.append(messages)
        return self.reply


def test_standard_exposes_capabilities(tmp_path: Path) -> None:
    app_client, settings = make_client(tmp_path, "standard")
    with app_client as client:
        client.headers.update({"x-studio-token": settings.token})
        data = client.get("/api/settings").json()
        assert data["edition"]["name"] == "standard"
        caps = data["edition"]["capabilities"]
        assert caps["program_terms"] is True
        assert caps["custom_prompt"] is False
        assert caps["ai_translate"] is False
        assert caps["ai_terms"] is False
        assert caps["ai_assets"] is False
        assert caps["ai_prompt"] is False
        assert caps["builtin_prompts"] is True


def test_standard_rejects_all_ai_translate(tmp_path: Path) -> None:
    app_client, settings = make_client(tmp_path, "standard")
    with app_client as client:
        client.headers.update({"x-studio-token": settings.token})
        assert client.post("/api/segments/1/translate").status_code == 403
        assert client.post("/api/documents/doc_missing/translate", json={"limit": 2}).status_code == 403


def test_standard_rejects_custom_prompt_and_ai(tmp_path: Path) -> None:
    app_client, settings = make_client(tmp_path, "standard")
    with app_client as client:
        client.headers.update({"x-studio-token": settings.token})
        response = client.put(
            "/api/settings/prompt", json={"preset": "legal", "custom": "称呼用「您」"}
        )
        assert response.status_code == 403
        assert "Pro" in response.json()["detail"]

        payloads = {
            "/api/assist/terms": {"document_id": "doc_missing"},
            "/api/assist/match": {"segment_id": 1},
            "/api/assist/prompt": {"preset": "general", "custom": "统一术语"},
        }
        for path, body in payloads.items():
            blocked = client.post(path, json=body)
            assert blocked.status_code == 403, (path, blocked.text)

        assert client.put(
            "/api/settings/llm",
            json={
                "base_url": "https://api.deepseek.com/v1",
                "model": "deepseek-flash",
                "provider": "deepseek",
                "temperature": 0.2,
                "api_key": "sk-test",
            },
        ).status_code == 403
        assert client.post("/api/settings/llm/test", json={}).status_code == 403


def test_active_license_upgrades_to_pro(monkeypatch, tmp_path: Path) -> None:
    import app.core.license as license_core

    app_client, settings = make_client(tmp_path, "standard")
    monkeypatch.setattr(license_core, "status", lambda root: {"state": "active"})
    with app_client as client:
        client.headers.update({"x-studio-token": settings.token})
        data = client.get("/api/settings").json()["edition"]
        assert data["name"] == "pro"
        assert data["capabilities"]["ai_translate"] is True


def test_pro_ai_term_extraction(tmp_path: Path) -> None:
    app_client, settings = make_client(tmp_path, "pro")
    with app_client as client:
        client.headers.update({"x-studio-token": settings.token})
        caps = client.get("/api/settings").json()["edition"]["capabilities"]
        assert caps["ai_translate"] is True
        assert caps["ai_terms"] is True
        job = client.post("/api/jobs", json={"title": "术语"}).json()
        from docx import Document

        path = tmp_path / "term.docx"
        document = Document()
        document.add_paragraph("Payment Terms shall be agreed by both parties.")
        document.add_paragraph("The Supplier shall invoice monthly.")
        document.save(path)
        with path.open("rb") as handle:
            document_row = client.post(
                f"/api/jobs/{job['id']}/documents",
                files={"file": ("term.docx", handle, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            ).json()["document"]

        gateway = JsonGateway(
            '{"terms":[{"source":"Payment Terms","target":"付款条件","reason":"反复出现"}]}'
        )
        client.app.state.llm_factory = lambda: gateway
        result = client.post(
            "/api/assist/terms", json={"document_id": document_row["id"], "limit": 5}
        ).json()
        assert result["terms"] == [
            {"source": "Payment Terms", "target": "付款条件", "reason": "反复出现"}
        ]

        # 只给建议，不自动入库
        terms = client.get("/api/glossary").json()
        assert terms == []


def test_pro_prompt_optimization(tmp_path: Path) -> None:
    app_client, settings = make_client(tmp_path, "pro")
    with app_client as client:
        client.headers.update({"x-studio-token": settings.token})
        gateway = JsonGateway("1. 术语统一\n2. 数字保持原样")
        client.app.state.llm_factory = lambda: gateway
        response = client.post(
            "/api/assist/prompt", json={"preset": "legal", "custom": "统一术语"}
        )
        assert response.status_code == 200, response.text
        assert response.json()["text"].startswith("1. 术语统一")
        assert "法律" in gateway.calls[0][1]["content"]

        saved = client.put(
            "/api/settings/prompt", json={"preset": "legal", "custom": "统一术语，称呼用「您」"}
        )
        assert saved.status_code == 200
        assert saved.json()["custom"] == "统一术语，称呼用「您」"


def test_pro_asset_matching(tmp_path: Path) -> None:
    app_client, settings = make_client(tmp_path, "pro")
    with app_client as client:
        client.headers.update({"x-studio-token": settings.token})
        job = client.post("/api/jobs", json={"title": "匹配"}).json()
        from docx import Document

        path = tmp_path / "match.docx"
        document = Document()
        document.add_paragraph("Payment is due within 30 days of invoice.")
        document.save(path)
        with path.open("rb") as handle:
            document_row = client.post(
                f"/api/jobs/{job['id']}/documents",
                files={"file": ("match.docx", handle, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            ).json()["document"]
        segment = client.get(f"/api/documents/{document_row['id']}/segments").json()[0]

        with client.app.state.db.session() as conn:
            conn.execute(
                "INSERT INTO asset_batches (id, root, status, file_count, pair_count, created_at)"
                " VALUES ('b1','x','done',1,1,'2026-01-01')"
            )
            cursor = conn.execute(
                "INSERT INTO assets (batch_id, tier, source_text, target_text, source_path,"
                " source_hash, score, created_at) VALUES"
                " ('b1','TIER1','Payment is due within 30 days of invoice.',"
                " '付款应在收到发票后 30 天内完成。','p','h1',1.0,'2026-01-01')"
            )
            asset_id = cursor.lastrowid

        gateway = JsonGateway('{"matches":[{"id":1,"reason":"同类付款条款"}]}')
        client.app.state.llm_factory = lambda: gateway
        result = client.post(
            "/api/assist/match", json={"segment_id": segment["id"], "limit": 3}
        ).json()
        assert result["matches"][0]["id"] == asset_id
        assert result["matches"][0]["reason"] == "同类付款条款"


def test_extract_json_tolerates_fences() -> None:
    assert extract_json('```json\n{"terms": []}\n```') == {"terms": []}
    assert extract_json("好的：{\"terms\": [1]} 以上") == {"terms": [1]}
    assert extract_json("没有 JSON") == {}
