"""术语匹配：拉丁术语按词边界，中文术语按子串。"""

from __future__ import annotations

import re


def contains_term(text: str, term: str) -> bool:
    term = (term or "").strip()
    if not term or not text:
        return False
    if re.search(r"[A-Za-z]", term):
        pattern = r"(?<![A-Za-z])" + re.escape(term) + r"(?![A-Za-z])"
        return re.search(pattern, text, re.IGNORECASE) is not None
    return term in text
