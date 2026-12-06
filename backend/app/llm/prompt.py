"""提示词装配：只管译文，上下文只用来定指代和术语。

上下文放在【原文】之前，并且明确标注「不要翻译」：之前把【原文】夹在
【上文】/【下文】中间，模型会顺着往下把下文也译出来（实测：标题段把
下一整段译进了译文）。现在待译原文永远是最后一块，上下文只作为参考。

系统提示词由 app/llm/prompts.py 组装，调用方可以传 system_override。
"""

from __future__ import annotations

from app.llm import prompts
from app.llm.gateway import LANGUAGE_NAMES


def default_system(source_lang: str, target_lang: str) -> str:
    return prompts.compose(
        source=LANGUAGE_NAMES.get(source_lang, source_lang),
        target=LANGUAGE_NAMES.get(target_lang, target_lang),
        preset_id="general",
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
    system_override: str | None = None,
) -> list[dict]:
    system = system_override or default_system(source_lang, target_lang)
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
