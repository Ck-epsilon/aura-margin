from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.llm.gateway import LlmError, LlmGateway
from app.llm.thinking import clamp, payload


@pytest.mark.parametrize(
    ("provider", "thinking", "effort", "expected"),
    [
        ("deepseek", "enabled", "high", {"thinking": {"type": "enabled"}, "reasoning_effort": "high"}),
        ("deepseek", "disabled", "high", {"thinking": {"type": "disabled"}}),
        ("deepseek", "auto", "", {}),
        ("zhipu", "disabled", "", {"thinking": {"type": "disabled"}}),
        ("ark", "auto", "max", {"reasoning_effort": "max"}),
        ("qwen", "disabled", "", {"enable_thinking": False}),
        ("qwen", "enabled", "high", {"enable_thinking": True, "reasoning_effort": "high"}),
        ("siliconflow", "enabled", "medium", {"enable_thinking": True, "reasoning_effort": "medium"}),
        ("kimi", "auto", "high", {"reasoning_effort": "high"}),
        ("openai", "auto", "medium", {"reasoning_effort": "medium"}),
        ("openai", "disabled", "", {}),
        ("gemini", "auto", "high", {"reasoning_effort": "high"}),
        ("openrouter", "disabled", "", {"reasoning": {"enabled": False}}),
        ("openrouter", "auto", "high", {"reasoning": {"effort": "high"}}),
        ("custom", "enabled", "high", {}),
    ],
)
def test_payload_matches_each_provider(provider, thinking, effort, expected) -> None:
    assert payload(provider, thinking, effort) == expected


def test_clamp_drops_unsupported_choices() -> None:
    assert clamp("kimi", "disabled", "max") == ("auto", "max")
    assert clamp("deepseek", "enabled", "medium") == ("enabled", "")
    assert clamp("custom", "enabled", "high") == ("auto", "")


def _gateway(provider: str, *, thinking: str = "auto", effort: str = "", body: dict | None = None) -> LlmGateway:
    def handler(request: httpx.Request) -> httpx.Response:
        if body is not None:
            body.clear()
            body.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]},
        )

    return LlmGateway(
        base_url="https://example.com/v1",
        api_key="k",
        model="m",
        provider=provider,
        thinking=thinking,
        reasoning_effort=effort,
        transport=httpx.MockTransport(handler),
    )


def test_deepseek_request_carries_thinking_type() -> None:
    captured: dict = {}
    _gateway("deepseek", thinking="enabled", effort="max", body=captured).chat(
        [{"role": "user", "content": "hi"}]
    )
    assert captured["thinking"] == {"type": "enabled"}
    assert captured["reasoning_effort"] == "max"


def test_default_sends_nothing() -> None:
    captured: dict = {}
    _gateway("deepseek", body=captured).chat([{"role": "user", "content": "hi"}])
    assert "thinking" not in captured
    assert "reasoning_effort" not in captured


def test_qwen_uses_enable_thinking() -> None:
    captured: dict = {}
    _gateway("qwen", thinking="disabled", body=captured).chat([{"role": "user", "content": "hi"}])
    assert captured["enable_thinking"] is False
    assert "thinking" not in captured


def test_openrouter_uses_reasoning_object() -> None:
    captured: dict = {}
    _gateway("openrouter", effort="high", body=captured).chat([{"role": "user", "content": "hi"}])
    assert captured["reasoning"] == {"effort": "high"}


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
        base_url="https://example.com/v1",
        api_key="k",
        model="m",
        provider="deepseek",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(LlmError, match="思考"):
        gateway.chat([{"role": "user", "content": "hi"}])


def test_providers_expose_thinking_capabilities(client: TestClient) -> None:
    providers = {item["id"]: item for item in client.get("/api/settings").json()["llm_providers"]}
    assert providers["deepseek"]["thinking"]["switch"] is True
    assert providers["deepseek"]["thinking"]["efforts"] == ["low", "high", "max"]
    assert providers["kimi"]["thinking"]["switch"] is False
    assert providers["gemini"]["thinking"]["efforts"] == ["low", "medium", "high"]
    assert providers["custom"]["thinking"] is None


def test_settings_clamps_unsupported_thinking(client: TestClient) -> None:
    response = client.put(
        "/api/settings/llm",
        json={
            "base_url": "https://api.moonshot.cn/v1",
            "model": "kimi-k3.1-pro",
            "provider": "kimi",
            "thinking": "disabled",
            "reasoning_effort": "max",
        },
    ).json()
    assert response["provider"] == "kimi"
    assert response["thinking"] == "auto"
    assert response["reasoning_effort"] == "max"


def test_settings_roundtrip_deepseek(client: TestClient) -> None:
    response = client.put(
        "/api/settings/llm",
        json={
            "base_url": "https://api.deepseek.com/v1",
            "model": "deepseek-flash",
            "provider": "deepseek",
            "thinking": "enabled",
            "reasoning_effort": "high",
        },
    ).json()
    assert response["thinking"] == "enabled"
    assert response["reasoning_effort"] == "high"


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
