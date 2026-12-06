"""老底的基础件：归一化、指纹、检索分词、配对打分。

中文检索用双字切分：FTS5 的 trigram 分词器要求查询词至少 3 个字符，
「发票」「违约」这类两字词查不到，所以自己切 bigram 再交给 unicode61。
"""

from __future__ import annotations

import hashlib
import re
import unicodedata

HAN_RUN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")
HAN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
LATIN_WORD_RE = re.compile(r"[A-Za-z][A-Za-z'’\-]*")
LANG_TOKENS = re.compile(
    r"(^|[_\-. (\[\]])(en|eng|zh|cn|chs|cht|chinese|english|中文|英文|原文|译文|source|target)(?=$|[_\-. )\[\]])",
    re.IGNORECASE,
)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "")
    return re.sub(r"\s+", " ", text).strip()


def content_hash(source: str, target: str) -> str:
    payload = normalize(source) + "\x1f" + normalize(target)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def cjk_ratio(text: str) -> float:
    if not text:
        return 0.0
    return len(HAN_RE.findall(text)) / max(1, len(text))


def han_count(text: str) -> int:
    return len(HAN_RE.findall(text))


def word_count(text: str) -> int:
    return len(LATIN_WORD_RE.findall(text))


def index_tokens(text: str) -> list[str]:
    tokens: list[str] = []
    for run in HAN_RUN_RE.findall(text or ""):
        if len(run) == 1:
            tokens.append(run)
        else:
            tokens.extend(run[index : index + 2] for index in range(len(run) - 1))
    tokens.extend(word.lower() for word in LATIN_WORD_RE.findall(text or ""))
    return tokens


def index_text(text: str) -> str:
    return " ".join(index_tokens(text))


def match_query(query: str) -> str | None:
    """把查询词转成 FTS5 表达式；含单字中文时返回 None，改走 LIKE。"""
    query = (query or "").strip()
    if not query:
        return None
    terms: list[str] = []
    for run in HAN_RUN_RE.findall(query):
        if len(run) == 1:
            return None
        terms.append('"' + " ".join(run[index : index + 2] for index in range(len(run) - 1)) + '"')
    terms.extend(f'"{word.lower()}"' for word in LATIN_WORD_RE.findall(query))
    return " ".join(terms) or None


def query_term(text: str) -> str | None:
    """从一段原文里挑一个最适合拿去检索的片段：最长的中文串，或最长的英文词。"""
    runs = HAN_RUN_RE.findall(text or "")
    best = max(runs, key=len) if runs else ""
    if len(best) >= 2:
        return best[:8]
    words = [word for word in LATIN_WORD_RE.findall(text or "") if len(word) >= 4]
    if words:
        return max(words, key=len)
    return None


def normalized_stem(stem: str) -> str:
    value = stem.lower()
    value = LANG_TOKENS.sub(" ", value)
    value = re.sub(r"[_\-.]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def pair_score(latin_text: str, cjk_text: str) -> float:
    """字符数比例越接近 1.6，越可能是同一份稿子的两语版本。"""
    words = word_count(latin_text)
    han = han_count(cjk_text)
    if words == 0 or han == 0:
        return 0.0
    expected = words * 1.6
    deviation = abs(han - expected) / expected
    return max(0.0, 1.0 - deviation)


def snippet(text: str, query: str, width: int = 60) -> str:
    query = (query or "").strip()
    if not text:
        return ""
    index = text.lower().find(query.lower()) if query else -1
    if index < 0:
        for run in HAN_RUN_RE.findall(query):
            index = text.find(run)
            if index >= 0:
                break
    if index < 0:
        return text[: width * 2]
    start = max(0, index - width // 2)
    end = min(len(text), index + len(query) + width // 2)
    return ("…" if start else "") + text[start:end] + ("…" if end < len(text) else "")
