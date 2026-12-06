"""兼容 Chat Completions 协议的模型网关。"""

from __future__ import annotations

import httpx


class LlmError(Exception):
    """给用户看的大白话错误。"""


class LlmGateway:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        thinking: str = "auto",
        reasoning_effort: str = "",
        timeout: float = 120.0,
        transport: httpx.BaseTransport | None = None,
    ):
        self.base_url = (base_url or "").rstrip("/")
        self.api_key = api_key or ""
        self.model = model or ""
        self.thinking = thinking if thinking in {"auto", "enabled", "disabled"} else "auto"
        self.reasoning_effort = (
            reasoning_effort if reasoning_effort in {"low", "high", "max"} else ""
        )
        self.timeout = timeout
        self._transport = transport

    @property
    def endpoint(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return self.base_url + "/chat/completions"

    @property
    def supports_thinking(self) -> bool:
        """目前只有 DeepSeek 官方接口需要显式关掉思考模式。"""
        from urllib.parse import urlparse

        host = urlparse(self.base_url).hostname or ""
        return host == "deepseek.com" or host.endswith(".deepseek.com")

    def chat(self, messages: list[dict], *, temperature: float = 0.2, max_tokens: int = 4000) -> str:
        if not self.base_url:
            raise LlmError("还没填模型接口地址")
        if not self.model:
            raise LlmError("还没填模型名称")
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if self.supports_thinking:
            if self.thinking != "auto":
                payload["thinking"] = {"type": self.thinking}
            if self.reasoning_effort and self.thinking != "disabled":
                payload["reasoning_effort"] = self.reasoning_effort
        try:
            with httpx.Client(timeout=self.timeout, transport=self._transport) as client:
                response = client.post(self.endpoint, json=payload, headers=headers)
        except httpx.HTTPError as exc:
            raise LlmError(f"连不上模型服务：{exc}") from exc

        if response.status_code == 401:
            raise LlmError("API Key 不对或已失效")
        if response.status_code == 429:
            raise LlmError("模型服务限流了，等一会儿再试")
        if response.status_code >= 400:
            detail = response.text.strip().replace("\n", " ")[:200]
            raise LlmError(f"模型服务返回 {response.status_code}：{detail}")

        try:
            data = response.json()
            choice = data["choices"][0]
            content = choice["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LlmError("模型返回的内容看不懂，检查接口地址是否指向兼容 OpenAI 的服务") from exc
        text = (content or "").strip()
        if not text:
            reasoning = (choice.get("message") or {}).get("reasoning_content") or ""
            finish = choice.get("finish_reason") or ""
            if reasoning or finish == "length":
                raise LlmError(
                    "模型把输出额度都用在思考上了，没给出答案："
                    "取消「思考模式」，或把输出上限调大"
                )
            raise LlmError("模型返回了空内容")
        return text


LANGUAGE_NAMES = {"en": "英文", "zh": "中文", "ja": "日文", "ko": "韩文", "fr": "法文", "de": "德文"}
