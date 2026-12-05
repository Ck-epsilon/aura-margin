"""提示词装配：只管译文，上下文只用来定指代和术语。"""

from __future__ import annotations

from app.llm.gateway import LANGUAGE_NAMES

SYSTEM = (
    "你是资深{source}译{target}笔译，长于合同、商务与产品文案。"
    "只输出译文本身：不要解释、不要引号、不要「译文：」之类的前缀。"
    "数字、日期、金额、人名与专有名词必须与原文字面一致，不得换算或改写。"
    "上下文只用于判断指代与术语，不要把上下文翻译出来。"
    "给了术语就必须按术语译；参考译法与文风只用于统一用语和语气，不要照抄句子。"
    "合同条款用正式书面语；营销文案保留原文语气。"
)


def build_messages(
    *,
    source_text: str,
    before: str = "",
    after: str = "",
    source_lang: str = "en",
    target_lang: str = "zh",
    glossary: list[tuple[str, str]] | None = None,
    references: list[tuple[str, str]] | None = None,
    style: str = "",
) -> list[dict]:
    system = SYSTEM.format(
        source=LANGUAGE_NAMES.get(source_lang, source_lang),
        target=LANGUAGE_NAMES.get(target_lang, target_lang),
    )
    parts: list[str] = []
    if glossary:
        parts.append("【术语】" + "；".join(f"{source} → {target}" for source, target in glossary))
    if references:
        lines = "\n".join(f"{source} → {target}" for source, target in references)
        parts.append(f"【参考译法】\n{lines}")
    if style:
        parts.append(f"【文风参考】{style}")
    if before:
        parts.append(f"【上文】{before}")
    parts.append(f"【原文】{source_text}")
    if after:
        parts.append(f"【下文】{after}")
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": "\n".join(parts)},
    ]
