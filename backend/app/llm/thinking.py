"""各家思考模式的参数映射。

同一件事，各家的字段不一样（2026-12 各家官方文档）：

- DeepSeek / 智谱 GLM / 火山方舟：`thinking: {"type": "enabled"|"disabled"}` + `reasoning_effort`
- 阿里百炼 / 硅基流动：`enable_thinking: bool` + `reasoning_effort`（阿里部分模型用 `thinking_budget`）
- Kimi：只有 `reasoning_effort`（low/high/max），没有关闭开关
- OpenAI：`reasoning_effort`（minimal/low/medium/high），推理模型不能真正关
- Gemini（OpenAI 兼容口）：`reasoning_effort`，映射到它的 thinking 档位
- OpenRouter：归一化成 `reasoning: {"effort": ...}` 或 `reasoning: {"enabled": false}`

这里只做「用户显式选了才发」；选「跟随供应商默认」时什么都不发。
"""

from __future__ import annotations

CAPABILITIES: dict[str, dict] = {
    "deepseek": {
        "switch": True,
        "efforts": ["low", "high", "max"],
        "note": "官方默认开思考（high）；想更快或更省可调低或关闭。",
    },
    "zhipu": {
        "switch": True,
        "efforts": ["low", "high", "max"],
        "note": "GLM-5.3 起不允许关闭思考，选「关闭」会被服务端拒绝。",
    },
    "ark": {
        "switch": True,
        "efforts": ["minimal", "low", "medium", "high", "max"],
        "note": "豆包按模型支持 thinking 的 auto / enabled / disabled。",
    },
    "qwen": {
        "switch": True,
        "efforts": ["low", "medium", "high", "max"],
        "note": "通义用 enable_thinking 开关，qwen4 起支持 reasoning_effort。",
    },
    "siliconflow": {
        "switch": True,
        "efforts": ["low", "medium", "high", "max"],
        "note": "不同模型支持度不同，部分模型会忽略这些参数。",
    },
    "kimi": {
        "switch": False,
        "efforts": ["low", "high", "max"],
        "note": "Kimi 思考模型只能调强度，不能关闭思考。",
    },
    "openai": {
        "switch": False,
        "efforts": ["minimal", "low", "medium", "high"],
        "note": "OpenAI 推理模型不能真正关闭思考，最低只能到 minimal。",
    },
    "gemini": {
        "switch": False,
        "efforts": ["low", "medium", "high"],
        "note": "Gemini 的思考开关不能完全关闭，只能调档位。",
    },
    "openrouter": {
        "switch": True,
        "efforts": ["minimal", "low", "medium", "high", "max"],
        "note": "OpenRouter 会把档位归一化后转发给具体模型。",
    },
}


def capability(provider_id: str) -> dict | None:
    return CAPABILITIES.get(provider_id)


def clamp(provider_id: str, thinking: str, effort: str) -> tuple[str, str]:
    """把用户的选择收拢到这家支持的范围内。"""
    caps = CAPABILITIES.get(provider_id)
    if caps is None:
        return "auto", ""
    if not caps["switch"]:
        thinking = "auto"
    if thinking not in {"auto", "enabled", "disabled"}:
        thinking = "auto"
    if effort not in caps["efforts"]:
        effort = ""
    return thinking, effort


def payload(provider_id: str, thinking: str, effort: str) -> dict:
    """返回要并进请求体的字段；空 dict 表示不干预。"""
    caps = CAPABILITIES.get(provider_id)
    if caps is None:
        return {}
    thinking, effort = clamp(provider_id, thinking, effort)

    if provider_id in {"deepseek", "zhipu", "ark"}:
        body: dict = {}
        if thinking != "auto":
            body["thinking"] = {"type": thinking}
        if effort and thinking != "disabled":
            body["reasoning_effort"] = effort
        return body

    if provider_id in {"qwen", "siliconflow"}:
        body = {}
        if thinking != "auto":
            body["enable_thinking"] = thinking == "enabled"
        if effort and thinking != "disabled":
            body["reasoning_effort"] = effort
        return body

    if provider_id == "openrouter":
        if thinking == "disabled":
            return {"reasoning": {"enabled": False}}
        body = {}
        if thinking == "enabled":
            body["enabled"] = True
        if effort:
            body["effort"] = effort
        return {"reasoning": body} if body else {}

    if provider_id == "kimi":
        return {"reasoning_effort": effort} if effort else {}

    if provider_id == "openai":
        return {"reasoning_effort": effort} if effort else {}

    if provider_id == "gemini":
        return {"reasoning_effort": effort} if effort else {}

    return {}
