"""术语锁：译文生成后做确定性校验，缺术语就重写一次，再校验。

这是「约束层」而不是提示词愿望：词表里规定了的译法，最终文本必须出现；
模型没照做时由程序再要一遍，仍缺则明确报告，而不是假装通过。

术语支持两种形状：`{"source_term": ..., "target_term": ...}` 或 `(source, target)`。
"""

from __future__ import annotations

from dataclasses import dataclass, field

REPAIR_SYSTEM = (
    "你是术语校对员。只做一件事：把译文里没有按词表翻译的术语改过来，"
    "其余文字尽量保持原样。只输出修改后的译文，不要解释。"
)

REPAIR_TEMPLATE = """【原文】
{source}

【当前译文】
{target}

【必须使用的译法】
{terms}

请只输出修改后的译文。
"""


@dataclass
class LockResult:
    text: str
    locked: int = 0
    missing: list[str] = field(default_factory=list)
    repaired: bool = False


def _pairs(terms: list) -> list[tuple[str, str]]:
    result: list[tuple[str, str]] = []
    for term in terms:
        if isinstance(term, dict):
            result.append((term["source_term"], term["target_term"]))
        else:
            result.append((term[0], term[1]))
    return result


def _missing(target_text: str, pairs: list[tuple[str, str]]) -> list[tuple[str, str]]:
    return [pair for pair in pairs if pair[1] not in target_text]


def enforce(gateway, source_text: str, target_text: str, terms: list) -> LockResult:
    """terms 支持 dict 或二元组。没有术语时原样返回。"""
    pairs = _pairs(terms)
    if not pairs:
        return LockResult(target_text, 0, [], False)

    missing = _missing(target_text, pairs)
    if not missing:
        return LockResult(target_text, len(pairs), [], False)

    lines = "\n".join(f"- {source} → {target}" for source, target in pairs)
    messages = [
        {"role": "system", "content": REPAIR_SYSTEM},
        {
            "role": "user",
            "content": REPAIR_TEMPLATE.format(
                source=source_text, target=target_text, terms=lines
            ),
        },
    ]
    repair = (gateway.chat(messages, temperature=0.1, max_tokens=2000) or "").strip()
    if not repair:
        return LockResult(
            target_text, len(pairs) - len(missing), [target for _src, target in missing], True
        )

    still_missing = _missing(repair, pairs)
    if len(still_missing) >= len(missing):
        return LockResult(
            target_text,
            len(pairs) - len(missing),
            [target for _src, target in missing],
            True,
        )
    return LockResult(
        repair,
        len(pairs) - len(still_missing),
        [target for _src, target in still_missing],
        True,
    )
