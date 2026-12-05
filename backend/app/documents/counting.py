"""字数口径：先计数，再按用户公式折算。

计数永远从真实文本现算（源文件解析结果，或分段里人工写下的译文），
不保存用户手填的数字。公式只允许 + - * / 与括号，变量限定在 counters() 给出的名字里，
避免把任意表达式当代码执行。
"""

from __future__ import annotations

import ast
import re
import unicodedata
from decimal import Decimal, ROUND_HALF_UP

# 只覆盖基本区与常用扩展区；生僻扩展 B 区在翻译稿件中几乎不出现，另计会在 UI 上造成困惑。
HAN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
LATIN_WORD_RE = re.compile(r"[A-Za-z][A-Za-z'’\-]*")
CJK_PUNCT = set("、。，．；：！？「」『』（）【】〔〕《》〈〉—…·～﹏")

VARIABLES = (
    "chars",
    "chars_no_space",
    "han",
    "han_punct",
    "latin_words",
    "digits",
    "punct",
    "lines",
)

PRESETS = (
    {
        "id": "mixed",
        "name": "中英混排（中文按字、英文按词）",
        "formula": "han + latin_words",
        "description": "中文一个汉字算一字，英文一个单词算一词。",
        "is_default": 1,
    },
    {
        "id": "zh_chars",
        "name": "中文按字（含中文标点）",
        "formula": "han + han_punct",
        "description": "合同类稿件常用：汉字与中文标点都计入。",
        "is_default": 0,
    },
    {
        "id": "en_words",
        "name": "英文按词",
        "formula": "latin_words",
        "description": "纯英文稿件，按空格分隔的单词计。",
        "is_default": 0,
    },
    {
        "id": "no_space_chars",
        "name": "按字符（不含空格）",
        "formula": "chars_no_space",
        "description": "日文、韩文或混合语种没有更好口径时的兜底。",
        "is_default": 0,
    },
)


def count_text(text: str) -> dict[str, int]:
    return {
        "chars": len(text),
        "chars_no_space": sum(1 for ch in text if not ch.isspace()),
        "han": len(HAN_RE.findall(text)),
        "han_punct": sum(1 for ch in text if ch in CJK_PUNCT),
        "latin_words": len(LATIN_WORD_RE.findall(text)),
        "digits": sum(1 for ch in text if ch.isdigit()),
        "punct": sum(1 for ch in text if unicodedata.category(ch).startswith("P")),
        "lines": sum(1 for line in text.splitlines() if line.strip()),
    }


_ALLOWED_NODES = (
    ast.Expression,
    ast.BinOp,
    ast.UnaryOp,
    ast.Name,
    ast.Constant,
    ast.Load,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.USub,
    ast.UAdd,
)


def _evaluate_node(node, counts: dict[str, int]) -> Decimal:
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise ValueError("公式里只能出现数字")
        return Decimal(str(node.value))
    if isinstance(node, ast.Name):
        if node.id not in counts:
            raise ValueError(f"未知变量：{node.id}。可用：{'、'.join(VARIABLES)}")
        return Decimal(counts[node.id])
    if isinstance(node, ast.UnaryOp):
        value = _evaluate_node(node.operand, counts)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp):
        left = _evaluate_node(node.left, counts)
        right = _evaluate_node(node.right, counts)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            if right == 0:
                raise ValueError("公式里出现除以 0")
            return left / right
    raise ValueError("公式只支持 + - * / 与括号")


def evaluate(formula: str, counts: dict[str, int]) -> Decimal:
    tree = ast.parse(formula, mode="eval")
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED_NODES):
            raise ValueError("公式只支持 + - * / 与括号")
    value = _evaluate_node(tree.body, counts)
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def validate_formula(formula: str) -> None:
    """保存前校验：用一份非零样本跑一遍，把未知变量和非法写法挡在写库之前。"""
    sample = count_text("甲方 Payment 30 days")
    evaluate(formula, sample)
