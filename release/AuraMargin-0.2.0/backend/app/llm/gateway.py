"""兼容 Chat Completions 协议的模型网关。"""

from __future__ import annotations

import httpx

from app.llm.thinking import capability, payload as payload_for


class LlmError(Exception):
    """给用户看的大白话错误。"""


class LlmGateway:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        provider: str = "",
        thinking: str = "auto",
        reasoning_effort: str = "",
        timeout: float = 120.0,
        transport: httpx.BaseTransport | None = None,
    ):
        self.base_url = (base_url or "").rstrip("/")
        self.api_key = api_key or ""
        self.model = model or ""
        self.provider = provider or ""
        self.thinking = thinking if thinking in {"auto", "enabled", "disabled"} else "auto"
        self.reasoning_effort = reasoning_effort or ""
        self.timeout = timeout
        self._transport = transport

    @property
    def endpoint(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return self.base_url + "/chat/completions"

    @property
    def may_think(self) -> bool:
        """这家支持思考参数，而且没被明确关掉——翻译时据此放宽输出上限。"""
        return capability(self.provider) is not None and self.thinking != "disabled"

    @property
    def anthropic(self) -> bool:
        return self.provider == "anthropic" or "anthropic.com" in self.base_url

    def chat(self, messages: list[dict], *, temperature: float = 0.2, max_tokens: int = 4000) -> str:
        if not self.base_url:
            raise LlmError("还没填模型接口地址")
        if not self.model:
            raise LlmError("还没填模型名称")
        if self.anthropic:
            return self._chat_anthropic(messages, temperature, max_tokens)
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if capability(self.provider) is not None:
            payload.update(payload_for(self.provider, self.thinking, self.reasoning_effort))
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

    def _chat_anthropic(
        self, messages: list[dict], temperature: float, max_tokens: int
    ) -> str:
        """Anthropic 原生 Messages 协议：/v1/messages，x-api-key 认证。"""
        system = "\n".join(
            str(item.get("content") or "") for item in messages if item.get("role") == "system"
        )
        conversation = [
            {"role": item.get("role", "user"), "content": item.get("content") or ""}
            for item in messages
            if item.get("role") != "system"
        ]
        payload: dict = {
            "model": self.model,
            "max_tokens": max_tokens,
            "messages": conversation,
        }
        if system:
            payload["system"] = system
        if temperature:
            payload["temperature"] = temperature
        headers = {
            "content-type": "application/json",
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
        }
        url = self.base_url.rstrip("/") + "/v1/messages"
        try:
            with httpx.Client(timeout=self.timeout, transport=self._transport) as client:
                response = client.post(url, json=payload, headers=headers)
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
            blocks = data.get("content") or []
            text = "".join(
                str(block.get("text") or "")
                for block in blocks
                if isinstance(block, dict) and block.get("type") == "text"
            ).strip()
        except (ValueError, TypeError) as exc:
            raise LlmError("模型返回的内容看不懂，检查接口地址是否是 Anthropic") from exc
        if not text:
            raise LlmError("模型返回了空内容")
        return text


LANGUAGE_NAMES = {"en": "英文", "zh": "中文", "ja": "日文", "ko": "韩文", "fr": "法文", "de": "德文"}
