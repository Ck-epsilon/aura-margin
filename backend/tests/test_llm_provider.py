from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.llm.gateway import LlmError, LlmGateway


def _gateway(
    base_url: str,
    *,
    thinking: str = "auto",
    effort: str = "",
    body: dict | None = None,
) -> LlmGateway:
    def handler(request: httpx.Request) -> httpx.Response:
        if body is not None:
            body.clear()
            body.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]},
        )

    return LlmGateway(
        base_url=base_url,
        api_key="k",
        model="deepseek-flash",
        thinking=thinking,
        reasoning_effort=effort,
        transport=httpx.MockTransport(handler),
    )


def test_default_follows_provider_without_forcing_thinking() -> None:
    captured: dict = {}
    gateway = _gateway("https://api.deepseek.com/v1", body=captured)
    gateway.chat([{"role": "user", "content": "hi"}])
    assert "thinking" not in captured
    assert "reasoning_effort" not in captured


def test_thinking_switch_and_effort() -> None:
    captured: dict = {}
    gateway = _gateway("https://api.deepseek.com/v1", thinking="enabled", effort="max", body=captured)
    gateway.chat([{"role": "user", "content": "hi"}])
    assert captured["thinking"] == {"type": "enabled"}
    assert captured["reasoning_effort"] == "max"


def test_effort_is_ignored_when_thinking_disabled() -> None:
    captured: dict = {}
    gateway = _gateway("https://api.deepseek.com/v1", thinking="disabled", effort="high", body=captured)
    gateway.chat([{"role": "user", "content": "hi"}])
    assert captured["thinking"] == {"type": "disabled"}
    assert "reasoning_effort" not in captured


def test_other_hosts_do_not_get_thinking_params() -> None:
    captured: dict = {}
    gateway = _gateway("https://api.openai.com/v1", thinking="enabled", effort="high", body=captured)
    gateway.chat([{"role": "user", "content": "hi"}])
    assert "thinking" not in captured
    assert "reasoning_effort" not in captured


def test_empty_content_with_reasoning_explains_itself() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {"content": "", "reasoning_content": "想了很久"},
                        "finish_reason": "length",
                    }
                ]
            },
        )

    gateway = LlmGateway(
        base_url="https://api.deepseek.com/v1",
        api_key="k",
        model="deepseek-flash",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(LlmError, match="思考"):
        gateway.chat([{"role": "user", "content": "hi"}])


def test_settings_roundtrip_provider_thinking_and_effort(client: TestClient) -> None:
    response = client.put(
        "/api/settings/llm",
        json={
            "base_url": "https://api.deepseek.com/v1",
            "model": "deepseek-flash",
            "provider": "deepseek",
            "thinking": "enabled",
            "reasoning_effort": "high",
        },
    )
    assert response.status_code == 200, response.text
    view = response.json()
    assert view["provider"] == "deepseek"
    assert view["thinking"] == "enabled"
    assert view["reasoning_effort"] == "high"

    providers = client.get("/api/settings").json()["llm_providers"]
    assert any(item["id"] == "deepseek" for item in providers)
    assert any(item["id"] == "qwen" for item in providers)


def test_provider_is_inferred_from_base_url(client: TestClient) -> None:
    client.put(
        "/api/settings/llm",
        json={"base_url": "https://api.deepseek.com/v1", "model": "deepseek-flash"},
    )
    config = client.get("/api/settings").json()["llm"]
    assert config["provider"] == "deepseek"
    assert config["thinking"] == "auto"


class _FakeGateway:
    def __init__(self, reply: str):
        self.reply = reply

    def chat(self, messages, *, temperature=0.2, max_tokens=4000) -> str:
        return self.reply


def test_connection_requires_exactly_ok(client: TestClient, monkeypatch) -> None:
    import app.api.settings as settings_api

    monkeypatch.setattr(settings_api, "build_gateway", lambda db, secrets: _FakeGateway("ok"))
    assert client.post("/api/settings/llm/test").json()["ok"] is True

    monkeypatch.setattr(settings_api, "build_gateway", lambda db, secrets: _FakeGateway("OK."))
    assert client.post("/api/settings/llm/test").json()["ok"] is True

    monkeypatch.setattr(settings_api, "build_gateway", lambda db, secrets: _FakeGateway("可用"))
    result = client.post("/api/settings/llm/test").json()
    assert result["ok"] is False
    assert "ok" in result["message"]
