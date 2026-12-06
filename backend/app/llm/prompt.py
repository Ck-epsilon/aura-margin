"""提示词装配：只管译文，上下文只用来定指代和术语。

上下文放在【原文】之前，并且明确标注「不要翻译」：之前把【原文】夹在
【上文】/【下文】中间，模型会顺着往下把下文也译出来（实测：标题段把
下一整段译进了译文）。现在待译原文永远是最后一块，上下文只作为参考。
"""

from __future__ import annotations

from app.llm.gateway import LANGUAGE_NAMES

SYSTEM = (
    "你是资深{source}译{target}笔译，长于合同、商务与产品文案。"
    "只输出【原文】这一段的译文：不要解释、不要引号、不要「译文：」之类的前缀。"
    "带【参考上下文】标记的内容只用于判断指代与术语，绝对不要翻译、不要复述，"
    "也不要把它的意思写进译文；译文只对应【原文】这一段。"
    "数字、日期、金额、人名与专有名词必须与原文字面一致，不得换算或改写。"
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

    context: list[str] = []
    if before:
        context.append(f"上文：{before}")
    if after:
        context.append(f"下文：{after}")
    if context:
        parts.append("【参考上下文·不要翻译】\n" + "\n".join(context))

    parts.append(f"【原文】{source_text}")
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": "\n".join(parts)},
    ]
