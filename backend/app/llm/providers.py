"""常用模型供应商预设。

只负责把接口地址和几个常见模型名填进表单；模型名可以随时手改，
因为各家改名的速度比这份清单快。thinking 字段说明这家支持什么思考参数，
具体怎么发由 app/llm/thinking.py 决定。
"""

from __future__ import annotations

from app.llm.thinking import capability

PROVIDERS = [
    {
        "id": "deepseek",
        "label": "DeepSeek 深度求索",
        "base_url": "https://api.deepseek.com/v1",
        "models": ["deepseek-flash", "deepseek-v4-pro"],
        "note": "",
    },
    {
        "id": "qwen",
        "label": "阿里云百炼（通义千问）",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "models": ["qwen4-max", "qwen3.8-max", "qwen-plus"],
        "note": "",
    },
    {
        "id": "kimi",
        "label": "月之暗面 Kimi",
        "base_url": "https://api.moonshot.cn/v1",
        "models": ["kimi-k3.1-pro", "kimi-k3", "moonshot-v1-128k"],
        "note": "",
    },
    {
        "id": "zhipu",
        "label": "智谱 GLM",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "models": ["glm-5.3", "glm-4.7", "glm-4.6"],
        "note": "",
    },
    {
        "id": "ark",
        "label": "火山方舟（豆包）",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "models": ["doubao-seed-1-6", "doubao-pro-32k"],
        "note": "模型名通常要填控制台里的接入点 ID。",
    },
    {
        "id": "siliconflow",
        "label": "硅基流动 SiliconFlow",
        "base_url": "https://api.siliconflow.cn/v1",
        "models": ["deepseek-ai/DeepSeek-V4-Flash", "zai-org/GLM-5.2"],
        "note": "模型名带厂商前缀，照抄即可。",
    },
    {
        "id": "openai",
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "models": ["gpt-5", "gpt-4o-mini"],
        "note": "",
    },
    {
        "id": "anthropic",
        "label": "Anthropic Claude",
        "base_url": "https://api.anthropic.com",
        "models": ["claude-sonnet-4-5", "claude-opus-4-1", "claude-haiku-4-5"],
        "note": "走 Anthropic 原生 Messages 协议，地址不要带 /v1。",
    },
    {
        "id": "xai",
        "label": "xAI Grok",
        "base_url": "https://api.x.ai/v1",
        "models": ["grok-4", "grok-3"],
        "note": "兼容 OpenAI 协议。",
    },
    {
        "id": "gemini",
        "label": "Google Gemini（OpenAI 兼容口）",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "models": ["gemini-3-flash", "gemini-2.5-pro"],
        "note": "",
    },
    {
        "id": "openrouter",
        "label": "OpenRouter",
        "base_url": "https://openrouter.ai/api/v1",
        "models": ["openai/gpt-5", "anthropic/claude-sonnet-4"],
        "note": "",
    },
    {
        "id": "custom",
        "label": "自定义 / 其他 OpenAI 兼容服务",
        "base_url": "",
        "models": [],
        "note": "只要兼容 Chat Completions 就能接。思考参数不会自动发送。",
    },
]


def _with_capability(provider: dict) -> dict:
    return {**provider, "thinking": capability(provider["id"])}


def all_providers() -> list[dict]:
    return [_with_capability(provider) for provider in PROVIDERS]


def provider_by_id(provider_id: str) -> dict | None:
    for provider in PROVIDERS:
        if provider["id"] == provider_id:
            return _with_capability(provider)
    return None


def provider_for_base_url(base_url: str) -> str:
    normalized = (base_url or "").rstrip("/")
    for provider in PROVIDERS:
        if provider["base_url"] and provider["base_url"].rstrip("/") == normalized:
            return provider["id"]
    return "custom"
