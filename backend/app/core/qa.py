"""交稿前检查：只查能查准的几件事，查不准的不报。

1. 没翻的段落、译文与原文一模一样（疑漏译）
2. 数字/金额/日期：原文里的数值在译文里找不到（支持 million / 万 / 亿 这类单位换算）
3. 占位符与链接：{0}、%s、${name}、URL、邮箱必须原样保留
4. 引号成对：原文成对的引号，译文里不能只剩一半
5. 长度异常：译文长度是原文的十几分之一或几倍，多半漏译或重复
6. 同一句原文译出了不同版本
7. 术语没有按词表译（拉丁术语按词边界匹配，中文术语按子串）
8. 格式风险：段内多格式会被合并，超链接会被改成纯文本，文档级脚注批注等

同一类问题合并成一条，避免几十条「还没翻译」把面板刷满。
"""

from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, InvalidOperation

NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
UNIT_RE = re.compile(
    r"(\d[\d,]*(?:\.\d+)?)\s*(million|billion|thousand|万|亿|[kKmMbB])(?![A-Za-z])",
    re.IGNORECASE,
)
WHITESPACE_RE = re.compile(r"\s+")
PLACEHOLDER_RE = re.compile(
    r"\{\{[^{}]+\}\}|\{[^{}]*\}|%[sdrif]|%\d+\$[sd]|\$\{[^}]+\}|\[[A-Z][A-Z0-9_]{2,}\]"
)
URL_RE = re.compile(r"https?://[^\s<>\"']+|www\.[^\s<>\"']+", re.IGNORECASE)
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PAIRS = (("“", "”"), ("「", "」"), ("『", "』"), ("《", "》"), ("（", "）"), ("(", ")"))
UNIT_SCALE = {
    "thousand": Decimal("1000"),
    "k": Decimal("1000"),
    "million": Decimal("1000000"),
    "m": Decimal("1000000"),
    "billion": Decimal("1000000000"),
    "b": Decimal("1000000000"),
    "万": Decimal("10000"),
    "亿": Decimal("100000000"),
}

KIND_LABELS = {
    "untranslated": "未译",
    "same_as_source": "疑漏译",
    "number": "数字",
    "inconsistent": "一致性",
    "glossary": "术语",
    "format": "格式",
    "document": "文档",
    "placeholder": "占位符",
    "link": "链接",
    "quote": "引号",
    "ratio": "长度",
}


def _normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "")


def _numbers(text: str) -> list[Decimal]:
    values: list[Decimal] = []
    for match in NUMBER_RE.findall(text):
        cleaned = match.replace(",", "").rstrip(".")
        try:
            values.append(Decimal(cleaned))
        except InvalidOperation:
            continue
    return values


def _mentions(text: str) -> list[tuple[Decimal, Decimal | None]]:
    """返回（字面值，按单位换算后的值）。"""
    mentions: list[tuple[Decimal, Decimal | None]] = []
    for raw, unit in UNIT_RE.findall(text):
        try:
            value = Decimal(raw.replace(",", ""))
        except InvalidOperation:
            continue
        mentions.append((value, value * UNIT_SCALE[unit.lower()]))
    covered = {raw for raw, _unit in UNIT_RE.findall(text)}
    for match in NUMBER_RE.findall(text):
        if match in covered:
            continue
        try:
            mentions.append((Decimal(match.replace(",", "").rstrip(".")), None))
        except InvalidOperation:
            continue
    return mentions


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


def _number_missing(source: str, target: str) -> list[str]:
    target_mentions = _mentions(target)
    target_values = {value for value, _scaled in target_mentions}
    target_scaled = {scaled for _value, scaled in target_mentions if scaled is not None}
    missing: list[str] = []
    for value, scaled in _mentions(source):
        if value in target_values:
            continue
        if scaled is not None and (scaled in target_scaled or scaled in target_values):
            continue
        missing.append(_format_number(value))
    return missing


def _quote_imbalance(text: str) -> list[str]:
    problems: list[str] = []
    for left, right in PAIRS:
        if text.count(left) != text.count(right):
            problems.append(f"{left}{right}")
    return problems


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

    counters = {
        "number": 0,
        "placeholder": 0,
        "link": 0,
        "quote": 0,
        "ratio": 0,
        "inconsistent": 0,
        "glossary": 0,
        "format": 0,
    }

    for segment in segments:
        source = _normalize(segment["source_text"]).strip()
        target = _normalize(segment["target_text"]).strip()
        if not source or not target:
            continue

        missing = _number_missing(source, target)
        if missing:
            expected = "、".join(dict.fromkeys(missing))
            issues.append(
                _issue("number", "warning", segment, f"原文里的 {expected} 在译文中找不到")
            )
            counters["number"] += 1

        source_slots = set(PLACEHOLDER_RE.findall(source))
        missing_slots = [slot for slot in source_slots if slot not in target]
        if missing_slots:
            issues.append(
                _issue(
                    "placeholder",
                    "warning",
                    segment,
                    "占位符没保留：" + "、".join(sorted(missing_slots)[:5]),
                )
            )
            counters["placeholder"] += 1

        links = [link.rstrip(".,;:)）】") for link in URL_RE.findall(source)]
        emails = EMAIL_RE.findall(source)
        missing_links = [item for item in links + emails if item not in target]
        if missing_links:
            issues.append(
                _issue(
                    "link",
                    "warning",
                    segment,
                    "链接或邮箱没保留：" + "、".join(sorted(set(missing_links))[:3]),
                )
            )
            counters["link"] += 1

        if not _quote_imbalance(source):
            problems = _quote_imbalance(target)
            if problems:
                issues.append(
                    _issue(
                        "quote",
                        "warning",
                        segment,
                        "引号不成对：" + "、".join(problems),
                    )
                )
                counters["quote"] += 1

        if len(source) >= 20:
            ratio = len(target) / len(source)
            if ratio < 0.15 or ratio > 5:
                issues.append(
                    _issue(
                        "ratio",
                        "warning",
                        segment,
                        f"译文长度是原文的 {ratio:.2f} 倍，确认有没有漏译或重复",
                    )
                )
                counters["ratio"] += 1

    groups: dict[str, list[dict]] = {}
    for segment in segments:
        source = WHITESPACE_RE.sub(" ", segment["source_text"]).strip().lower()
        if source and segment["target_text"].strip():
            groups.setdefault(source, []).append(segment)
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
                counters["inconsistent"] += 1

    terms = [term for term in (glossary or []) if term.get("source_term") and term.get("target_term")]
    if terms:
        from app.core.terms import contains_term

        for segment in segments:
            source = _normalize(segment["source_text"])
            target = segment["target_text"]
            if not target.strip():
                continue
            for term in terms:
                if not contains_term(source, term["source_term"]):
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
                    counters["glossary"] += 1
                    break

    for segment in segments:
        block = block_map.get(segment["anchor"])
        if block is None:
            continue
        if block.blocked_reason:
            issues.append(
                _issue("format", "warning", segment, f"{block.blocked_reason}，导出后会变成纯文本")
            )
            counters["format"] += 1
        elif block.mixed_format and segment["target_text"].strip():
            issues.append(
                _issue("format", "warning", segment, "段内有多种格式，导出后只保留第一种")
            )
            counters["format"] += 1

    for flag in flags:
        issues.append(_issue("document", "warning", None, flag))

    summary = {
        "untranslated": len(untranslated),
        "same_as_source": len(duplicated),
        **counters,
        "document": len(flags),
    }
    summary = {key: value for key, value in summary.items() if value}
    return {
        "summary": summary,
        "blocking": len(untranslated),
        "issues": issues,
    }
