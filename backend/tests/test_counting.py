from __future__ import annotations

import pytest

from app.documents import counting


def test_counts_mixed_text() -> None:
    counts = counting.count_text("甲方 Payment 30 days.")
    assert counts["han"] == 2
    assert counts["latin_words"] == 2
    assert counts["digits"] == 2
    assert counts["punct"] == 1
    assert counts["chars"] == 19


def test_cjk_punctuation_is_counted_separately() -> None:
    counts = counting.count_text("合同签署后三十日内付清。")
    assert counts["han"] == 11
    assert counts["han_punct"] == 1
    assert counts["punct"] == 1


def test_formula_combines_counters() -> None:
    counts = counting.count_text("甲方 Payment")
    value = counting.evaluate("han + latin_words", counts)
    assert str(value) == "3.00"
    assert str(counting.evaluate("han * 2 + latin_words / 2", counts)) == "4.50"


def test_unknown_variable_is_rejected() -> None:
    counts = counting.count_text("甲方")
    with pytest.raises(ValueError, match="未知变量"):
        counting.evaluate("han + words", counts)


def test_code_execution_is_rejected() -> None:
    counts = counting.count_text("甲方")
    with pytest.raises(ValueError, match="公式只支持"):
        counting.evaluate("__import__('os').system('dir')", counts)


def test_division_by_zero_is_rejected() -> None:
    counts = counting.count_text("甲方")
    with pytest.raises(ValueError, match="除以 0"):
        counting.evaluate("han / 0", counts)


def test_every_preset_is_valid() -> None:
    counts = counting.count_text("甲方 Payment 30 days")
    for preset in counting.PRESETS:
        value = counting.evaluate(preset["formula"], counts)
        assert value >= 0
