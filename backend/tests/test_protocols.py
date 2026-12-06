from __future__ import annotations

import json
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.config import Settings
from app.llm.gateway import LlmGateway
from app.main import create_app
import secrets


def test_anthropic_messages_protocol() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={"content": [{"type": "text", "text": "供应商协议"}]},
        )

    gateway = LlmGateway(
        base_url="https://api.anthropic.com",
        api_key="sk-ant-test",
        model="claude-sonnet-4-5",
        provider="anthropic",
        transport=httpx.MockTransport(handler),
    )
    text = gateway.chat(
        [
            {"role": "system", "content": "你是译者"},
            {"role": "user", "content": "【原文】Supplier Agreement"},
        ],
        temperature=0.2,
        max_tokens=256,
    )
    assert text == "供应商协议"
    assert captured["url"].endswith("/v1/messages")
    assert captured["headers"]["x-api-key"] == "sk-ant-test"
    assert captured["headers"]["anthropic-version"] == "2023-06-01"
    assert captured["body"]["model"] == "claude-sonnet-4-5"
    assert captured["body"]["system"] == "你是译者"
    assert captured["body"]["messages"][0]["role"] == "user"


def test_anthropic_errors_are_explained() -> None:
    gateway = LlmGateway(
        base_url="https://api.anthropic.com",
        api_key="bad",
        model="claude-sonnet-4-5",
        provider="anthropic",
        transport=httpx.MockTransport(lambda request: httpx.Response(401, json={})),
    )
    try:
        gateway.chat([{"role": "user", "content": "hi"}])
    except Exception as exc:  # noqa: BLE001
        assert "API Key" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("401 应该报错")


def test_new_providers_are_listed(client: TestClient) -> None:
    providers = {item["id"]: item for item in client.get("/api/settings").json()["llm_providers"]}
    assert providers["anthropic"]["base_url"] == "https://api.anthropic.com"
    assert providers["xai"]["base_url"] == "https://api.x.ai/v1"
    assert "grok-4" in providers["xai"]["models"]


def test_llm_test_accepts_unsaved_values(client: TestClient, monkeypatch) -> None:
    import app.api.settings as settings_api

    captured: dict = {}

    class FakeGateway:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        def chat(self, messages, *, temperature=0.2, max_tokens=4000):
            return "ok"

    monkeypatch.setattr(settings_api, "LlmGateway", FakeGateway)
    response = client.post(
        "/api/settings/llm/test",
        json={
            "base_url": "https://api.x.ai/v1",
            "model": "grok-4",
            "provider": "xai",
            "api_key": "xai-key",
        },
    )
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert captured["base_url"] == "https://api.x.ai/v1"
    assert captured["model"] == "grok-4"
    assert captured["api_key"] == "xai-key"


def test_mail_test_accepts_unsaved_values(client: TestClient, monkeypatch) -> None:
    import app.api.mail as mail_api

    captured: dict = {}

    class FakeTransport:
        def __init__(self, account, password=""):
            captured["account"] = account
            captured["password"] = password

        def test(self):
            return "连上了"

    monkeypatch.setattr(mail_api, "ImapSmtpTransport", FakeTransport)
    response = client.post(
        "/api/mail/test",
        json={
            "email": "me@qq.com",
            "imap_host": "imap.qq.com",
            "imap_port": 993,
            "smtp_host": "smtp.qq.com",
            "smtp_port": 465,
            "password": "app-password",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["ok"] is True
    assert captured["account"]["imap_host"] == "imap.qq.com"
    assert captured["password"] == "app-password"


def test_edition_can_be_switched_at_runtime(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("AURA_MARGIN_EDITION_SWITCH", "1")
    settings = Settings(
        root=tmp_path / "ws", port=17863, token=secrets.token_urlsafe(8), edition="standard"
    )
    settings.ensure_layout()
    with TestClient(create_app(settings), base_url="http://127.0.0.1:17863") as client:
        client.headers.update({"x-studio-token": settings.token})
        assert client.get("/api/settings").json()["edition"]["name"] == "standard"

        switched = client.put("/api/settings/edition", json={"name": "pro"}).json()
        assert switched["name"] == "pro"
        assert switched["capabilities"]["ai_terms"] is True

        # Pro 覆盖后，AI 接口不再被 403 拦住
        blocked = client.post("/api/assist/prompt", json={"preset": "general", "custom": "x"})
        assert blocked.status_code != 403

        back = client.put("/api/settings/edition", json={"name": "standard"}).json()
        assert back["name"] == "standard"
        assert back["capabilities"]["ai_terms"] is False
