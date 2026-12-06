from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.llm.gateway import LlmError, LlmGateway


def _gateway(base_url: str, *, thinking: bool = False, body: dict | None = None, status: int = 200) -> LlmGateway:
    def handler(request: httpx.Request) -> httpx.Response:
        if body is not None:
            body.clear()
            body.update(json.loads(request.content))
        return httpx.Response(
            status,
            json={"choices": [{"message": {"content": "可用"}, "finish_reason": "stop"}]},
        )

    return LlmGateway(
        base_url=base_url,
        api_key="k",
        model="deepseek-flash",
        thinking=thinking,
        transport=httpx.MockTransport(handler),
    )


def test_deepseek_disables_thinking_by_default() -> None:
    captured: dict = {}
    gateway = _gateway("https://api.deepseek.com/v1", body=captured)
    assert gateway.chat([{"role": "user", "content": "hi"}]) == "可用"
    assert captured["thinking"] == {"type": "disabled"}


def test_thinking_can_be_enabled() -> None:
    captured: dict = {}
    gateway = _gateway("https://api.deepseek.com/v1", thinking=True, body=captured)
    gateway.chat([{"role": "user", "content": "hi"}])
    assert captured["thinking"] == {"type": "enabled"}
    assert captured["reasoning_effort"] == "high"


def test_other_hosts_do_not_get_thinking_param() -> None:
    captured: dict = {}
    gateway = _gateway("https://api.openai.com/v1", body=captured)
    gateway.chat([{"role": "user", "content": "hi"}])
    assert "thinking" not in captured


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


def test_settings_roundtrip_provider_and_thinking(client: TestClient) -> None:
    response = client.put(
        "/api/settings/llm",
        json={
            "base_url": "https://api.deepseek.com/v1",
            "model": "deepseek-flash",
            "provider": "deepseek",
            "thinking": True,
        },
    )
    assert response.status_code == 200, response.text
    view = response.json()
    assert view["provider"] == "deepseek"
    assert view["thinking"] is True

    providers = client.get("/api/settings").json()["llm_providers"]
    assert any(item["id"] == "deepseek" for item in providers)
    assert any(item["id"] == "qwen" for item in providers)


def test_provider_is_inferred_from_base_url(client: TestClient) -> None:
    client.put(
        "/api/settings/llm",
        json={"base_url": "https://api.deepseek.com/v1", "model": "deepseek-flash"},
    )
    assert client.get("/api/settings").json()["llm"]["provider"] == "deepseek"
