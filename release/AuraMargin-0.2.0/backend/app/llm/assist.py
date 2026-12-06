"""Pro 的三项 AI 辅助：术语抽取、老底匹配、提示词优化。

全部只返回建议，不直接改数据：术语要用户点「加入词表」才入库，
老底匹配只给参考，提示词改写要用户点保存才生效。
"""

from __future__ import annotations

from app.llm.tasks import (
    extract_json,
    match_messages,
    optimize_messages,
    term_messages,
)


def suggest_terms(gateway, text: str, *, limit: int = 12, existing: set[str] | None = None) -> list[dict]:
    existing_lower = {item.lower() for item in (existing or set())}
    reply = gateway.chat(term_messages(text, limit), temperature=0.1, max_tokens=1500)
    data = extract_json(reply)
    terms = data.get("terms") or []
    result: list[dict] = []
    for item in terms:
        if not isinstance(item, dict):
            continue
        source = str(item.get("source") or "").strip()
        target = str(item.get("target") or "").strip()
        if not source or not target or len(source) > 100 or len(target) > 100:
            continue
        if source.lower() in existing_lower:
            continue
        result.append(
            {
                "source": source,
                "target": target,
                "reason": str(item.get("reason") or "").strip()[:200],
            }
        )
        if len(result) >= limit:
            break
    return result


def match_assets(
    gateway,
    source_text: str,
    candidates: list[dict],
    *,
    limit: int = 5,
) -> list[dict]:
    if not candidates:
        return []
    numbered = [
        (index + 1, item["source_text"][:400], item["target_text"][:400])
        for index, item in enumerate(candidates)
    ]
    reply = gateway.chat(
        match_messages(source_text, numbered, limit), temperature=0.1, max_tokens=800
    )
    data = extract_json(reply)
    matches = data.get("matches") or []
    result: list[dict] = []
    for item in matches:
        if not isinstance(item, dict):
            continue
        try:
            index = int(item.get("id"))
        except (TypeError, ValueError):
            continue
        if index < 1 or index > len(candidates):
            continue
        candidate = candidates[index - 1]
        result.append(
            {
                "id": candidate["id"],
                "source_text": candidate["source_text"],
                "target_text": candidate["target_text"],
                "reason": str(item.get("reason") or "").strip()[:200],
            }
        )
        if len(result) >= limit:
            break
    return result


def optimize_prompt(gateway, preset_name: str, draft: str) -> str:
    reply = gateway.chat(
        optimize_messages(preset_name, draft), temperature=0.2, max_tokens=900
    )
    text = (reply or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        if "\n" in text:
            text = text.split("\n", 1)[1]
    return text.strip()[:2000]
