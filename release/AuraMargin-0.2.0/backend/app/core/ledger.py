"""收款与应收。

两个汇率时点分开算：报价时的汇率决定「这单值多少人民币」，
收款时的汇率决定「这笔钱实际换回多少人民币」。混成一个数，毛利必错。
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP

PAYMENT_METHODS = ("微信", "支付宝", "银行转账", "PayPal", "其他")


def to_cents(amount: Decimal, fx_rate: float) -> int:
    return int((amount * Decimal(str(fx_rate))).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def cny_total(job: dict) -> int:
    return int(
        (Decimal(job["final_total_cents"]) * Decimal(str(job["fx_rate_to_cny"] or 1)))
        .quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    )


def cny_received(payments: list[dict]) -> int:
    total = Decimal("0")
    for payment in payments:
        if payment.get("voided_at"):
            continue
        total += Decimal(payment["amount_cents"]) * Decimal(str(payment["fx_rate_to_cny"] or 1))
    return int(total.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def payment_status(total: int, received: int) -> str:
    if received >= total and total > 0:
        return "PAID"
    if received > 0:
        return "PARTIAL"
    return "UNPAID"


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.strptime(value[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def overdue_days(due_date: str | None, today: date | None = None) -> int:
    due = parse_date(due_date)
    if due is None:
        return 0
    today = today or date.today()
    return max(0, (today - due).days)


def summarize(job: dict, payments: list[dict]) -> dict:
    total = cny_total(job)
    received = cny_received(payments)
    outstanding = max(0, total - received)
    return {
        "total_cny_cents": total,
        "received_cny_cents": received,
        "outstanding_cny_cents": outstanding,
        "overpaid_cny_cents": max(0, received - total) if total > 0 else 0,
        "payment_status": payment_status(total, received),
        "overdue_days": overdue_days(job["due_date"]) if outstanding else 0,
    }
