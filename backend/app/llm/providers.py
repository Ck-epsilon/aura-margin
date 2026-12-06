"""常用模型供应商预设。

只负责把接口地址和几个常见模型名填进表单；模型名可以随时手改，
因为各家改名的速度比这份清单快。
"""

from __future__ import annotations

PROVIDERS = [
    {
        "id": "deepseek",
        "label": "DeepSeek 深度求索",
        "base_url": "https://api.deepseek.com/v1",
        "models": ["deepseek-flash", "deepseek-v4-pro"],
        "thinking": True,
        "note": "官方默认开思考模式（强度 high）。想更快或更省，可在这里调低或关闭。",
    },
    {
        "id": "qwen",
        "label": "阿里云百炼（通义千问）",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "models": ["qwen-max", "qwen-plus", "qwen-turbo"],
        "thinking": False,
        "note": "",
    },
    {
        "id": "kimi",
        "label": "月之暗面 Kimi",
        "base_url": "https://api.moonshot.cn/v1",
        "models": ["moonshot-v1-8k", "moonshot-v1-32k", "moonshot-v1-128k"],
        "thinking": False,
        "note": "",
    },
    {
        "id": "zhipu",
        "label": "智谱 GLM",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "models": ["glm-4-plus", "glm-4-air", "glm-4-flash"],
        "thinking": False,
        "note": "",
    },
    {
        "id": "siliconflow",
        "label": "硅基流动 SiliconFlow",
        "base_url": "https://api.siliconflow.cn/v1",
        "models": ["deepseek-ai/DeepSeek-V3", "Qwen/Qwen2.5-72B-Instruct"],
        "thinking": False,
        "note": "模型名带厂商前缀，照抄即可。",
    },
    {
        "id": "ark",
        "label": "火山方舟（豆包）",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "models": ["doubao-pro-32k", "doubao-lite-32k"],
        "thinking": False,
        "note": "模型名通常要填控制台里的接入点 ID。",
    },
    {
        "id": "openai",
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "models": ["gpt-4o-mini", "gpt-4o"],
        "thinking": False,
        "note": "",
    },
    {
        "id": "gemini",
        "label": "Google Gemini（OpenAI 兼容口）",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "models": ["gemini-2.0-flash", "gemini-1.5-pro"],
        "thinking": False,
        "note": "",
    },
    {
        "id": "openrouter",
        "label": "OpenRouter",
        "base_url": "https://openrouter.ai/api/v1",
        "models": ["openai/gpt-4o-mini", "anthropic/claude-3.5-sonnet"],
        "thinking": False,
        "note": "",
    },
    {
        "id": "custom",
        "label": "自定义 / 其他 OpenAI 兼容服务",
        "base_url": "",
        "models": [],
        "thinking": False,
        "note": "只要兼容 Chat Completions 就能接。",
    },
]


def provider_by_id(provider_id: str) -> dict | None:
    for provider in PROVIDERS:
        if provider["id"] == provider_id:
            return provider
    return None


def provider_for_base_url(base_url: str) -> str:
    normalized = (base_url or "").rstrip("/")
    for provider in PROVIDERS:
        if provider["base_url"] and provider["base_url"].rstrip("/") == normalized:
            return provider["id"]
    return "custom"
