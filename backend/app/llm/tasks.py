"""给模型的结构化任务模板：术语抽取、老底匹配、提示词优化。

每个模板只做一件事，要求严格 JSON 输出；解析失败就当没结果，
不猜、不把半截文本塞进词表或提示词。
"""

from __future__ import annotations

import json
import re

TERM_PROMPT = """你是术语抽取助手。阅读下面的原文，找出翻译时应当统一译法的术语或固定表达。

规则：
- 只挑真正需要统一的：产品名、法律定义、专有名词、反复出现的技术词；普通词汇不要；
- target 给出建议译法，reason 用一句话说明为什么需要统一；
- 最多 {limit} 条，按重要程度排序；
- 只输出 JSON，不要解释、不要代码块标记，格式：
{{"terms": [{{"source": "原文术语", "target": "建议译法", "reason": "理由"}}]}}

【原文】
{text}"""

MATCH_PROMPT = """你在帮译者找参考译法。给定一句待译原文，以及若干条历史句对，挑出最值得参考的。

规则：
- 只挑语义或结构确实相近的，宁缺毋滥；
- 每条给出候选编号 id 和一句理由；
- 最多 {limit} 条；
- 只输出 JSON，不要解释、不要代码块标记，格式：
{{"matches": [{{"id": 1, "reason": "理由"}}]}}

【待译原文】
{source}

【候选句对】
{candidates}"""

OPTIMIZE_PROMPT = """你是翻译项目的提示词顾问。把下面的提示词草稿改写成更清晰、更可执行的版本。

规则：
- 保留原意，不新增与翻译无关的规则；
- 用简洁的中文分条表述，最多 8 条；
- 如果草稿里包含「只译原文」「数字不改写」这类硬规则，必须保留；
- 只输出改写后的提示词正文，不要解释、不要代码块标记。

【当前预设】
{preset}

【草稿】
{draft}"""


def term_messages(text: str, limit: int) -> list[dict]:
    return [
        {
            "role": "system",
            "content": "你是术语抽取助手，只输出严格 JSON。宁可少给，也不要把普通词当术语。",
        },
        {"role": "user", "content": TERM_PROMPT.format(limit=limit, text=text)},
    ]


def match_messages(source: str, candidates: list[tuple[int, str, str]], limit: int) -> list[dict]:
    lines = [f"{index}. 原文：{src}\n   译文：{tgt}" for index, src, tgt in candidates]
    return [
        {
            "role": "system",
            "content": "你在为译者挑参考译法，只输出严格 JSON；没有相近的宁可返回空数组。",
        },
        {
            "role": "user",
            "content": MATCH_PROMPT.format(
                limit=limit, source=source, candidates="\n".join(lines)
            ),
        },
    ]


def optimize_messages(preset: str, draft: str) -> list[dict]:
    return [
        {
            "role": "system",
            "content": "你是提示词顾问，只输出改写后的提示词正文，不输出解释。",
        },
        {
            "role": "user",
            "content": OPTIMIZE_PROMPT.format(preset=preset or "通用精翻", draft=draft),
        },
    ]


def extract_json(text: str) -> dict:
    """从模型输出里抠出 JSON 对象；抠不出来返回空 dict。"""
    value = (text or "").strip()
    if value.startswith("```"):
        value = re.sub(r"^```[a-zA-Z]*\s*", "", value)
        value = re.sub(r"```\s*$", "", value)
    start = value.find("{")
    end = value.rfind("}")
    if start < 0 or end <= start:
        return {}
    try:
        data = json.loads(value[start : end + 1])
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}
