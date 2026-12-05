"""交稿前检查：只查能查准的四件事，查不准的不报。

1. 没翻的段落、译文与原文一模一样（疑漏译）
2. 数字/金额/日期：原文里的数值在译文里找不到
3. 同一句原文译出了不同版本（重复出现的条款、页眉、免责声明）
4. 格式风险：段内多格式会被合并，超链接会被改成纯文本，文档级脚注批注等

同一类问题合并成一条，避免几十条「还没翻译」把面板刷满。
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
WHITESPACE_RE = re.compile(r"\s+")

KIND_LABELS = {
    "untranslated": "未译",
    "same_as_source": "疑漏译",
    "number": "数字",
    "inconsistent": "一致性",
    "glossary": "术语",
    "format": "格式",
    "document": "文档",
}


def _numbers(text: str) -> list[Decimal]:
    values: list[Decimal] = []
    for match in NUMBER_RE.findall(text):
        cleaned = match.replace(",", "").rstrip(".")
        try:
            values.append(Decimal(cleaned))
        except InvalidOperation:
            continue
    return values


def _format_number(value: Decimal) -> str:
    if value == value.to_integral_value():
        return f"{value:,.0f}"
    return f"{value:,f}"


def _issue(kind: str, severity: str, segment: dict | None, message: str, **extra) -> dict:
    return {
        "kind": kind,
        "label": KIND_LABELS.get(kind, kind),
        "severity": severity,
        "segment_id": segment["id"] if segment else None,
        "anchor": segment["anchor"] if segment else "",
        "message": message,
        **extra,
    }


def check(blocks, segments: list[dict], flags: list[str], glossary: list[dict] | None = None) -> dict:
    block_map = {block.anchor: block for block in blocks}
    issues: list[dict] = []

    untranslated = [s for s in segments if s["source_text"].strip() and not s["target_text"].strip()]
    duplicated = [
        s
        for s in segments
        if s["source_text"].strip()
        and s["target_text"].strip()
        and s["target_text"].strip() == s["source_text"].strip()
    ]

    if untranslated:
        first = untranslated[0]
        issues.append(
            _issue(
                "untranslated",
                "error",
                first,
                f"还有 {len(untranslated)} 段没翻译",
                count=len(untranslated),
            )
        )
    if len(duplicated) == 1:
        issues.append(
            _issue("same_as_source", "warning", duplicated[0], "译文和原文一模一样，确认是否漏译")
        )
    elif duplicated:
        issues.append(
            _issue(
                "same_as_source",
                "warning",
                duplicated[0],
                f"{len(duplicated)} 段译文与原文一模一样",
                count=len(duplicated),
            )
        )

    number_count = 0
    for segment in segments:
        source = segment["source_text"].strip()
        target = segment["target_text"].strip()
        if not source or not target:
            continue
        source_numbers = _numbers(source)
        if not source_numbers:
            continue
        target_numbers = _numbers(target)
        if not target_numbers:
            expected = "、".join(_format_number(value) for value in source_numbers[:5])
            issues.append(
                _issue("number", "warning", segment, f"原文有数字（{expected}），译文里一个数字都没有")
            )
            number_count += 1
            continue
        missing = [value for value in source_numbers if value not in target_numbers]
        if missing:
            expected = "、".join(_format_number(value) for value in dict.fromkeys(missing))
            issues.append(_issue("number", "warning", segment, f"原文里的 {expected} 在译文中找不到"))
            number_count += 1

    groups: dict[str, list[dict]] = {}
    for segment in segments:
        source = WHITESPACE_RE.sub(" ", segment["source_text"]).strip().lower()
        if source and segment["target_text"].strip():
            groups.setdefault(source, []).append(segment)
    inconsistent_count = 0
    for group in groups.values():
        if len(group) < 2:
            continue
        versions = {item["target_text"].strip() for item in group}
        if len(versions) > 1:
            for segment in group:
                issues.append(
                    _issue(
                        "inconsistent",
                        "warning",
                        segment,
                        f"同一句原文出现 {len(group)} 次，译法有 {len(versions)} 种",
                    )
                )
                inconsistent_count += 1

    glossary_count = 0
    terms = [term for term in (glossary or []) if term.get("source_term") and term.get("target_term")]
    if terms:
        for segment in segments:
            source = segment["source_text"].lower()
            target = segment["target_text"]
            if not target.strip():
                continue
            for term in terms:
                key = term["source_term"].strip().lower()
                if not key or key not in source:
                    continue
                if term["target_term"] not in target:
                    issues.append(
                        _issue(
                            "glossary",
                            "warning",
                            segment,
                            f"术语「{term['source_term']}」应译为「{term['target_term']}」",
                        )
                    )
                    glossary_count += 1
                    break

    format_count = 0
    for segment in segments:
        block = block_map.get(segment["anchor"])
        if block is None:
            continue
        if block.blocked_reason:
            issues.append(
                _issue("format", "warning", segment, f"{block.blocked_reason}，导出后会变成纯文本")
            )
            format_count += 1
        elif block.mixed_format and segment["target_text"].strip():
            issues.append(
                _issue("format", "warning", segment, "段内有多种格式，导出后只保留第一种")
            )
            format_count += 1

    for flag in flags:
        issues.append(_issue("document", "warning", None, flag))

    summary = {
        "untranslated": len(untranslated),
        "same_as_source": len(duplicated),
        "number": number_count,
        "inconsistent": inconsistent_count,
        "glossary": glossary_count,
        "format": format_count,
        "document": len(flags),
    }
    summary = {key: value for key, value in summary.items() if value}
    return {
        "summary": summary,
        "blocking": len(untranslated),
        "issues": issues,
    }
