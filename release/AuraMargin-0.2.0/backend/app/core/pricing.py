"""报价计算与话术。

金额一律整数分，单位数用 Decimal，避免浮点误差。
公式与文档一致：合计 = 基础 × 加急系数 × (1 + 排版附加)，再与起步价取大。
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

UNIT_LABELS = {
    "per_1k_words": "千字",
    "per_word": "词",
    "per_page": "页",
    "flat": "整单",
}
UNIT_TYPES = tuple(UNIT_LABELS)

COUNT_LABELS = {
    "per_1k_words": "计费字数",
    "per_word": "计费词数",
    "per_page": "页数",
    "flat": "",
}

CURRENCY_SYMBOLS = {
    "CNY": "¥",
    "USD": "$",
    "EUR": "€",
    "GBP": "£",
    "JPY": "JP¥",
    "HKD": "HK$",
}

URGENCY_LABELS = {"normal": "不加急", "48h": "48 小时", "24h": "24 小时"}


def money(cents: int, currency: str) -> str:
    symbol = CURRENCY_SYMBOLS.get(currency, currency + " ")
    return f"{symbol}{Decimal(cents) / 100:,.2f}"


def _round_cents(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def compute(
    *,
    units: Decimal,
    unit_type: str,
    unit_price_cents: int,
    min_charge_cents: int = 0,
    urgency: str = "normal",
    urgent_24h_multiplier: float = 1.5,
    urgent_48h_multiplier: float = 1.3,
    format_surcharge_rate: float = 0.0,
) -> dict:
    if unit_type not in UNIT_LABELS:
        raise ValueError("未知的计费单位")
    if urgency not in URGENCY_LABELS:
        raise ValueError("未知的加急档位")
    if unit_type == "flat":
        base_cents = int(unit_price_cents)
    elif unit_type == "per_1k_words":
        base_cents = _round_cents(units / Decimal(1000) * unit_price_cents)
    else:
        base_cents = _round_cents(units * unit_price_cents)

    multiplier = {
        "normal": Decimal("1"),
        "48h": Decimal(str(urgent_48h_multiplier)),
        "24h": Decimal(str(urgent_24h_multiplier)),
    }[urgency]
    rate = Decimal(str(format_surcharge_rate))
    raw = Decimal(base_cents) * multiplier * (Decimal("1") + rate)
    total_cents = _round_cents(raw)
    final_cents = max(total_cents, int(min_charge_cents))

    return {
        "units": str(units),
        "unit_type": unit_type,
        "unit_label": UNIT_LABELS[unit_type],
        "count_label": COUNT_LABELS[unit_type],
        "unit_price_cents": int(unit_price_cents),
        "base_cents": base_cents,
        "urgency": urgency,
        "urgency_label": URGENCY_LABELS[urgency],
        "multiplier": str(multiplier),
        "format_surcharge_rate": str(rate),
        "min_charge_cents": int(min_charge_cents),
        "total_cents": final_cents,
        "min_charge_applied": final_cents > total_cents,
    }


def quote_text(
    *,
    title: str,
    client_name: str,
    currency: str,
    quote: dict,
    payment_days: int,
    deadline: str = "",
    note: str = "",
    valid_days: int = 0,
) -> str:
    lines = [f"{client_name}，您好：" if client_name else "您好："]
    lines.append(f"《{title}》的报价如下——")
    if quote["unit_type"] == "flat":
        lines.append(f"费用：整单 {money(quote['total_cents'], currency)}")
    else:
        lines.append(
            f"{quote['count_label']}：{Decimal(quote['units']):,.0f}；"
            f"单价：{money(quote['unit_price_cents'], currency)}/{quote['unit_label']}"
        )
    if quote["urgency"] != "normal":
        lines.append(f"加急：{quote['urgency_label']}")
    lines.append(f"合计：{money(quote['total_cents'], currency)}")
    if deadline:
        lines.append(f"交期：{deadline}")
    if valid_days > 0:
        lines.append(f"报价 {valid_days} 天内有效。")
    lines.append(f"收款：确认后 {payment_days} 天内到账，支持微信、支付宝、银行转账")
    if note:
        lines.append(note)
    lines.append("以上按当前稿件计，确认后我安排开工；需要调整范围或交期随时说。")
    return "\n".join(lines)
