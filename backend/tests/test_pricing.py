from __future__ import annotations

from decimal import Decimal

import pytest

from app.core import pricing


def test_per_1k_words_rounds_to_cents() -> None:
    quote = pricing.compute(units=Decimal("305"), unit_type="per_1k_words", unit_price_cents=12000)
    assert quote["base_cents"] == 3660
    assert quote["total_cents"] == 3660


def test_min_charge_applies() -> None:
    quote = pricing.compute(
        units=Decimal("100"),
        unit_type="per_1k_words",
        unit_price_cents=12000,
        min_charge_cents=20000,
    )
    assert quote["total_cents"] == 20000
    assert quote["min_charge_applied"] is True


def test_urgency_and_format_surcharge() -> None:
    quote = pricing.compute(
        units=Decimal("1000"),
        unit_type="per_1k_words",
        unit_price_cents=10000,
        urgency="24h",
        urgent_24h_multiplier=1.5,
        format_surcharge_rate=0.1,
    )
    assert quote["base_cents"] == 10000
    assert quote["total_cents"] == 16500


def test_per_page_and_flat_fee() -> None:
    per_page = pricing.compute(units=Decimal("12"), unit_type="per_page", unit_price_cents=8500)
    assert per_page["total_cents"] == 102000

    flat = pricing.compute(units=Decimal("0"), unit_type="flat", unit_price_cents=500000)
    assert flat["total_cents"] == 500000


def test_unknown_unit_type_is_rejected() -> None:
    with pytest.raises(ValueError, match="计费单位"):
        pricing.compute(units=Decimal("1"), unit_type="per_hour", unit_price_cents=100)


def test_money_formatting() -> None:
    assert pricing.money(3660, "CNY") == "¥36.60"
    assert pricing.money(480000, "USD") == "$4,800.00"
    assert pricing.money(100, "EUR") == "€1.00"


def test_quote_text_carries_the_facts() -> None:
    quote = pricing.compute(units=Decimal("305"), unit_type="per_1k_words", unit_price_cents=12000)
    text = pricing.quote_text(
        title="供应商协议",
        client_name="张三",
        currency="CNY",
        quote=quote,
        payment_days=30,
        deadline="2026-04-30",
    )
    assert "张三" in text
    assert "供应商协议" in text
    assert "¥36.60" in text
    assert "30 天" in text
    assert "2026-04-30" in text
