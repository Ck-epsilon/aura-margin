"""内置报价规则首次启动时写入；已存在的不覆盖。"""

from __future__ import annotations

from app.core.util import now_iso
from app.documents.counting import PRESETS
from app.store.db import Database

DEFAULT_PRICING_RULE = {
    "id": "default",
    "name": "通用报价（可改）",
    "currency": "CNY",
    "unit_type": "per_1k_words",
    "unit_price_cents": 12000,
    "min_charge_cents": 20000,
    "urgent_24h_multiplier": 1.5,
    "urgent_48h_multiplier": 1.3,
    "format_surcharge_rate": 0.1,
    "payment_days": 30,
    "counting_rule_id": "mixed",
}


def seed_rules(db: Database) -> None:
    now = now_iso()
    with db.session() as conn:
        for preset in PRESETS:
            conn.execute(
                """
                INSERT INTO counting_rules (id, name, side, formula, description, is_default, updated_at)
                VALUES (?, ?, 'source', ?, ?, ?, ?)
                ON CONFLICT(id) DO NOTHING
                """,
                (
                    preset["id"],
                    preset["name"],
                    preset["formula"],
                    preset["description"],
                    preset["is_default"],
                    now,
                ),
            )


def seed_pricing(db: Database) -> None:
    rule = DEFAULT_PRICING_RULE
    now = now_iso()
    with db.session() as conn:
        conn.execute(
            """
            INSERT INTO pricing_rules (
                id, name, client_id, currency, unit_type, unit_price_cents, min_charge_cents,
                urgent_24h_multiplier, urgent_48h_multiplier, format_surcharge_rate,
                payment_days, counting_rule_id, is_default, created_at, updated_at
            ) VALUES (?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
            ON CONFLICT(id) DO NOTHING
            """,
            (
                rule["id"],
                rule["name"],
                rule["currency"],
                rule["unit_type"],
                rule["unit_price_cents"],
                rule["min_charge_cents"],
                rule["urgent_24h_multiplier"],
                rule["urgent_48h_multiplier"],
                rule["format_surcharge_rate"],
                rule["payment_days"],
                rule["counting_rule_id"],
                now,
                now,
            ),
        )
