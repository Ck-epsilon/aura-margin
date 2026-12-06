from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.llm.gateway import LlmError, LlmGateway


class FakeGateway:
    model = "fake-model"

    def __init__(self, reply: str = "AI 译文", fail_at: int | None = None):
        self.calls: list[list[dict]] = []
        self.reply = reply
        self.fail_at = fail_at

    def chat(self, messages, *, temperature=0.2, max_tokens=2000):
        self.calls.append(messages)
        if self.fail_at is not None and len(self.calls) == self.fail_at:
            raise LlmError("模型服务限流了，等一会儿再试")
        return self.reply


def use_gateway(client: TestClient, gateway) -> None:
    client.app.state.llm_factory = lambda: gateway


def prepare(client: TestClient, upload_doc, sample_docx: Path):
    job = client.post("/api/jobs", json={"title": "合同", "client_name": "张三"}).json()
    document = upload_doc(job["id"], sample_docx).json()["document"]
    segments = client.get(f"/api/documents/{document['id']}/segments").json()
    return document, segments


def test_translate_requires_model_config(client: TestClient) -> None:
    response = client.post("/api/segments/1/translate")
    assert response.status_code == 400
    assert "还没配置模型" in response.json()["detail"]


def test_translate_segment_writes_draft(client: TestClient, upload_doc, sample_docx: Path) -> None:
    document, segments = prepare(client, upload_doc, sample_docx)
    gateway = FakeGateway("这是译文")
    use_gateway(client, gateway)

    response = client.post(f"/api/segments/{segments[2]['id']}/translate")
    assert response.status_code == 200, response.text
    assert response.json()["text"] == "这是译文"
    assert gateway.calls

    refreshed = client.get(f"/api/documents/{document['id']}/segments").json()
    assert refreshed[2]["ai_draft_text"] == "这是译文"


def test_translate_preview_does_not_write_draft(
    client: TestClient, upload_doc, sample_docx: Path
) -> None:
    document, segments = prepare(client, upload_doc, sample_docx)
    use_gateway(client, FakeGateway("建议译文"))

    response = client.post(f"/api/segments/{segments[2]['id']}/translate?preview=1")
    assert response.status_code == 200, response.text
    assert response.json()["text"] == "建议译文"
    assert response.json()["preview"] is True

    refreshed = client.get(f"/api/documents/{document['id']}/segments").json()
    assert refreshed[2]["target_text"] == ""
    assert refreshed[2]["ai_draft_text"] == ""


def test_translate_is_cached(client: TestClient, upload_doc, sample_docx: Path) -> None:
    _document, segments = prepare(client, upload_doc, sample_docx)
    gateway = FakeGateway("缓存过的译文")
    use_gateway(client, gateway)

    first = client.post(f"/api/segments/{segments[2]['id']}/translate").json()
    second = client.post(f"/api/segments/{segments[2]['id']}/translate").json()
    assert first["cached"] is False
    assert second["cached"] is True
    assert second["text"] == "缓存过的译文"
    assert len(gateway.calls) == 1


def test_batch_translate_respects_limit(client: TestClient, upload_doc, sample_docx: Path) -> None:
    document, _segments = prepare(client, upload_doc, sample_docx)
    use_gateway(client, FakeGateway("批量译文"))

    first = client.post(f"/api/documents/{document['id']}/translate", json={"limit": 2}).json()
    assert first["translated"] == 2
    assert first["total_missing"] == 8
    assert first["remaining"] == 6
    assert first["errors"] == []

    second = client.post(f"/api/documents/{document['id']}/translate", json={"limit": 2}).json()
    assert second["translated"] == 2
    assert second["remaining"] == 4


def test_batch_continues_after_error(client: TestClient, upload_doc, sample_docx: Path) -> None:
    document, _segments = prepare(client, upload_doc, sample_docx)
    use_gateway(client, FakeGateway("好的", fail_at=2))

    data = client.post(f"/api/documents/{document['id']}/translate", json={"limit": 3}).json()
    assert data["translated"] == 2
    assert len(data["errors"]) == 1
    assert "限流" in data["errors"][0]["message"]


def test_llm_settings_mask_key(client: TestClient) -> None:
    response = client.put(
        "/api/settings/llm",
        json={
            "base_url": "https://api.example.com/v1/",
            "model": "chat-model",
            "api_key": "sk-secret-123456789",
        },
    )
    assert response.status_code == 200, response.text
    view = response.json()
    assert view["has_key"] is True
    assert view["base_url"] == "https://api.example.com/v1"
    assert "sk-secret-123456789" not in str(view)
    assert view["key_hint"].endswith("6789")

    stored = client.get("/api/settings").json()["llm"]
    assert "sk-secret-123456789" not in str(stored)

    secrets_file = Path(client.app.state.settings.root) / "secrets" / "credentials.json"
    assert secrets_file.exists()
    assert "sk-secret-123456789" in secrets_file.read_text(encoding="utf-8")

    with client.app.state.db.session() as conn:
        dump = "".join(str(tuple(row)) for row in conn.execute("SELECT key, value FROM settings"))
    assert "sk-secret-123456789" not in dump


def test_gateway_parses_chat_completions() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["model"] == "m"
        assert request.headers["authorization"] == "Bearer k"
        return httpx.Response(200, json={"choices": [{"message": {"content": " 你好 "}}]})

    gateway = LlmGateway(
        base_url="https://api.test/v1",
        api_key="k",
        model="m",
        transport=httpx.MockTransport(handler),
    )
    assert gateway.chat([{"role": "user", "content": "hi"}]) == "你好"


def test_gateway_reports_auth_failure() -> None:
    gateway = LlmGateway(
        base_url="https://api.test/v1",
        api_key="bad",
        model="m",
        transport=httpx.MockTransport(lambda request: httpx.Response(401, json={"error": "x"})),
    )
    with pytest.raises(LlmError, match="API Key"):
        gateway.chat([{"role": "user", "content": "hi"}])
