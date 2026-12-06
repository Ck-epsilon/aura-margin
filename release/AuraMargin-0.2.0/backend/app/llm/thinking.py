"""各家思考模式的参数映射。

统一成五档标准强度（minimal / low / medium / high / max），再映射到各家原生的字段和取值：

- DeepSeek / 智谱 / Kimi：只有 low / high / max，medium 归到 high，minimal 归到 low
- 火山方舟 / 通义 / 硅基流动 / OpenRouter：原生支持 minimal 起的多档，按原值发
- OpenAI：minimal / low / medium / high，max 归到 high
- Gemini：low / medium / high，minimal 归到 low，max 归到 high

开关字段也统一：能用 `thinking.type` 的用 type，能用 `enable_thinking` 的用布尔，
OpenRouter 用 `reasoning.enabled`；Kimi / OpenAI / Gemini 没有真正的关闭开关，
「关闭」会降到它们的最低档。

这里只做「用户显式选了才发」；选「跟随供应商默认」时什么都不发。
"""

from __future__ import annotations

LEVELS = ["minimal", "low", "medium", "high", "max"]

# 每家原生档位；没列出的一律按 low 处理（也就是最低档）
EFFORT_MAP: dict[str, dict[str, str]] = {
    "deepseek": {"minimal": "low", "low": "low", "medium": "high", "high": "high", "max": "max"},
    "zhipu": {"minimal": "low", "low": "low", "medium": "high", "high": "high", "max": "max"},
    "kimi": {"minimal": "low", "low": "low", "medium": "high", "high": "high", "max": "max"},
    "ark": {"minimal": "minimal", "low": "low", "medium": "medium", "high": "high", "max": "max"},
    "qwen": {"minimal": "minimal", "low": "low", "medium": "medium", "high": "high", "max": "max"},
    "siliconflow": {"minimal": "low", "low": "low", "medium": "high", "high": "high", "max": "max"},
    "openai": {"minimal": "minimal", "low": "low", "medium": "medium", "high": "high", "max": "high"},
    "gemini": {"minimal": "low", "low": "low", "medium": "medium", "high": "high", "max": "high"},
    "openrouter": {"minimal": "minimal", "low": "low", "medium": "medium", "high": "high", "max": "max"},
}

CAPABILITIES: dict[str, dict] = {
    "deepseek": {
        "switch": True,
        "note": "官方默认开思考（high）；五档统一映射，medium 按 high 发送。",
    },
    "zhipu": {
        "switch": True,
        "note": "GLM-5.3 起不允许关闭思考，选「关闭」会被服务端拒绝。",
    },
    "ark": {"switch": True, "note": "档位按原值发送，模型支持范围以控制台为准。"},
    "qwen": {"switch": True, "note": "用 enable_thinking 开关，强度走 reasoning_effort。"},
    "siliconflow": {
        "switch": True,
        "note": "中低档会合并到 high，max 按 max 发送；部分模型会忽略这些参数。",
    },
    "kimi": {
        "switch": False,
        "note": "Kimi 思考模型不能关闭，「关闭」会降到 low。",
    },
    "openai": {
        "switch": False,
        "note": "OpenAI 推理模型不能真正关闭，「关闭」按 minimal 发送。",
    },
    "gemini": {
        "switch": False,
        "note": "Gemini 不能完全关闭，「关闭」按 low 发送，max 按 high 发送。",
    },
    "openrouter": {
        "switch": True,
        "note": "OpenRouter 会把档位归一化后转发给具体模型。",
    },
}


def capability(provider_id: str) -> dict | None:
    caps = CAPABILITIES.get(provider_id)
    if caps is None:
        return None
    return {**caps, "levels": LEVELS}


def clamp(provider_id: str, thinking: str, effort: str) -> tuple[str, str]:
    """把用户的选择收拢到标准档位。"""
    if provider_id not in CAPABILITIES:
        return "auto", ""
    if thinking not in {"auto", "enabled", "disabled"}:
        thinking = "auto"
    if effort not in LEVELS:
        effort = ""
    return thinking, effort


def native_effort(provider_id: str, effort: str) -> str:
    """标准档位 → 这家认的值。"""
    mapping = EFFORT_MAP.get(provider_id, {})
    return mapping.get(effort, effort)


def payload(provider_id: str, thinking: str, effort: str) -> dict:
    """返回要并进请求体的字段；空 dict 表示不干预。"""
    if provider_id not in CAPABILITIES:
        return {}
    thinking, effort = clamp(provider_id, thinking, effort)
    caps = CAPABILITIES[provider_id]
    native = native_effort(provider_id, effort) if effort else ""

    if not caps["switch"]:
        # 没有真正的关闭开关：关闭 = 最低档
        if thinking == "disabled":
            return {"reasoning_effort": native_effort(provider_id, "minimal")}
        if thinking == "enabled" and not native:
            return {}  # 开启但不指定强度，交给供应商默认
        return {"reasoning_effort": native} if native else {}

    if provider_id == "openrouter":
        if thinking == "disabled":
            return {"reasoning": {"enabled": False}}
        body: dict = {}
        if thinking == "enabled":
            body["enabled"] = True
        if native:
            body["effort"] = native
        return {"reasoning": body} if body else {}

    if thinking == "disabled":
        return {"thinking": {"type": "disabled"}}

    body = {}
    if thinking == "enabled":
        body["thinking"] = {"type": "enabled"}
    if native:
        body["reasoning_effort"] = native
    return body
