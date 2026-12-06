"""报价规则与报价单。"""

from __future__ import annotations

import json
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.core import pricing
from app.core.util import new_id, now_iso
from app.deliver.quote_pdf import render_quote_pdf
from app.documents import counting
from app.documents.cache import parse_cached
from app.store.db import Database

router = APIRouter()


class RuleUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    client_id: str | None = None
    currency: str = Field(default="CNY", min_length=3, max_length=3)
    unit_type: str = "per_1k_words"
    unit_price_cents: int = Field(default=0, ge=0, le=100_000_000)
    min_charge_cents: int = Field(default=0, ge=0, le=100_000_000)
    urgent_24h_multiplier: float = Field(default=1.5, ge=1, le=10)
    urgent_48h_multiplier: float = Field(default=1.3, ge=1, le=10)
    format_surcharge_rate: float = Field(default=0.0, ge=0, le=5)
    payment_days: int = Field(default=30, ge=0, le=365)
    counting_rule_id: str | None = None
    is_default: bool = False


class QuoteRequest(BaseModel):
    rule_id: str
    urgency: str = "normal"


class QuoteCreate(QuoteRequest):
    note: str = Field(default="", max_length=500)
    valid_days: int = Field(default=14, ge=0, le=365)


class QuoteStatus(BaseModel):
    status: str = Field(default="draft", pattern="^(draft|sent|accepted|rejected)$")


def rule_row(db: Database, rule_id: str) -> dict:
    with db.session() as conn:
        row = conn.execute("SELECT * FROM pricing_rules WHERE id = ?", (rule_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="找不到这条报价规则")
    return dict(row)


def default_rule(db: Database) -> dict:
    with db.session() as conn:
        row = conn.execute("SELECT * FROM pricing_rules WHERE is_default = 1").fetchone()
        if row is None:
            row = conn.execute("SELECT * FROM pricing_rules ORDER BY id LIMIT 1").fetchone()
    if row is None:
        raise HTTPException(status_code=400, detail="还没有报价规则，先建一条")
    return dict(row)


def counting_rule(db: Database, rule_id: str | None) -> dict:
    with db.session() as conn:
        if rule_id:
            row = conn.execute("SELECT * FROM counting_rules WHERE id = ?", (rule_id,)).fetchone()
        else:
            row = conn.execute("SELECT * FROM counting_rules WHERE is_default = 1").fetchone()
            if row is None:
                row = conn.execute("SELECT * FROM counting_rules ORDER BY id LIMIT 1").fetchone()
    if row is None:
        raise HTTPException(status_code=400, detail="还没有字数口径")
    return dict(row)


def job_row(db: Database, job_id: str) -> dict:
    with db.session() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="找不到这个任务")
    return dict(row)


def job_units(db: Database, root, job_id: str, rule: dict) -> tuple[Decimal, dict]:
    with db.session() as conn:
        rows = conn.execute(
            "SELECT rel_path, counting_rule_id FROM documents WHERE job_id = ?", (job_id,)
        ).fetchall()
        overrides = {
            row["id"]: dict(row)
            for row in conn.execute("SELECT * FROM counting_rules")
        }
    total = Decimal("0")
    counts: dict[str, int] = {}
    for row in rows:
        path = root / row["rel_path"]
        if not path.exists():
            continue
        parsed = parse_cached(path, root / "cache" / "parse")
        text = "\n".join(block.text for block in parsed.blocks)
        unit_counts = counting.count_text(text)
        for key, value in unit_counts.items():
            counts[key] = counts.get(key, 0) + value
        doc_rule = overrides.get(row["counting_rule_id"]) if row["counting_rule_id"] else None
        total += counting.evaluate((doc_rule or rule)["formula"], unit_counts)
    return total, counts


def _public_rule(rule: dict) -> dict:
    return {
        "id": rule["id"],
        "name": rule["name"],
        "currency": rule["currency"],
        "unit_type": rule["unit_type"],
        "unit_label": pricing.UNIT_LABELS.get(rule["unit_type"], ""),
        "unit_price_cents": rule["unit_price_cents"],
        "min_charge_cents": rule["min_charge_cents"],
        "payment_days": rule["payment_days"],
        "client_id": rule.get("client_id"),
        "is_default": rule["is_default"],
    }


def _build_quote(db: Database, root, job: dict, rule: dict, urgency: str) -> dict:
    unit_rule = counting_rule(db, rule["counting_rule_id"])
    units, counts = job_units(db, root, job["id"], unit_rule)
    quote = pricing.compute(
        units=units,
        unit_type=rule["unit_type"],
        unit_price_cents=rule["unit_price_cents"],
        min_charge_cents=rule["min_charge_cents"],
        urgency=urgency,
        urgent_24h_multiplier=rule["urgent_24h_multiplier"],
        urgent_48h_multiplier=rule["urgent_48h_multiplier"],
        format_surcharge_rate=rule["format_surcharge_rate"],
    )
    text = pricing.quote_text(
        title=job["title"],
        client_name=job["client_name"],
        currency=rule["currency"],
        quote=quote,
        payment_days=rule["payment_days"],
        valid_days=14,
    )
    return {
        "rule": _public_rule(rule),
        "counting_rule": {
            "id": unit_rule["id"],
            "name": unit_rule["name"],
            "formula": unit_rule["formula"],
        },
        "quote": quote,
        "counts": counts,
        "currency": rule["currency"],
        "amount_text": pricing.money(quote["total_cents"], rule["currency"]),
        "text": text,
    }


@router.get("/pricing-rules")
def list_rules(request: Request) -> list[dict]:
    db: Database = request.app.state.db
    with db.session() as conn:
        rows = conn.execute(
            """
            SELECT r.*, c.name AS client_name
            FROM pricing_rules r LEFT JOIN clients c ON c.id = r.client_id
            ORDER BY r.is_default DESC, r.name
            """
        ).fetchall()
    return [dict(row) for row in rows]


@router.put("/pricing-rules/{rule_id}")
def upsert_rule(rule_id: str, payload: RuleUpdate, request: Request) -> dict:
    if payload.unit_type not in pricing.UNIT_LABELS:
        raise HTTPException(status_code=400, detail="计费单位不认识")
    db: Database = request.app.state.db
    now = now_iso()
    currency = payload.currency.upper()
    with db.session() as conn:
        if payload.is_default:
            conn.execute("UPDATE pricing_rules SET is_default = 0")
        conn.execute(
            """
            INSERT INTO pricing_rules (
                id, name, client_id, currency, unit_type, unit_price_cents, min_charge_cents,
                urgent_24h_multiplier, urgent_48h_multiplier, format_surcharge_rate,
                payment_days, counting_rule_id, is_default, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                client_id = excluded.client_id,
                currency = excluded.currency,
                unit_type = excluded.unit_type,
                unit_price_cents = excluded.unit_price_cents,
                min_charge_cents = excluded.min_charge_cents,
                urgent_24h_multiplier = excluded.urgent_24h_multiplier,
                urgent_48h_multiplier = excluded.urgent_48h_multiplier,
                format_surcharge_rate = excluded.format_surcharge_rate,
                payment_days = excluded.payment_days,
                counting_rule_id = excluded.counting_rule_id,
                is_default = excluded.is_default,
                updated_at = excluded.updated_at
            """,
            (
                rule_id,
                payload.name,
                payload.client_id,
                currency,
                payload.unit_type,
                payload.unit_price_cents,
                payload.min_charge_cents,
                payload.urgent_24h_multiplier,
                payload.urgent_48h_multiplier,
                payload.format_surcharge_rate,
                payload.payment_days,
                payload.counting_rule_id,
                int(payload.is_default),
                now,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM pricing_rules WHERE id = ?", (rule_id,)).fetchone()
    return dict(row)


@router.post("/jobs/{job_id}/quote/preview")
def preview_quote(job_id: str, payload: QuoteRequest, request: Request) -> dict:
    db: Database = request.app.state.db
    settings = request.app.state.settings
    job = job_row(db, job_id)
    rule = rule_row(db, payload.rule_id)
    return _build_quote(db, settings.root, job, rule, payload.urgency)


@router.post("/jobs/{job_id}/quotes", status_code=201)
def create_quote(job_id: str, payload: QuoteCreate, request: Request) -> dict:
    db: Database = request.app.state.db
    settings = request.app.state.settings
    job = job_row(db, job_id)
    rule = rule_row(db, payload.rule_id)
    built = _build_quote(db, settings.root, job, rule, payload.urgency)
    if payload.valid_days:
        built["text"] = pricing.quote_text(
            title=job["title"],
            client_name=job["client_name"],
            currency=rule["currency"],
            quote=built["quote"],
            payment_days=rule["payment_days"],
            valid_days=payload.valid_days,
        )
    quote = built["quote"]
    now = now_iso()
    from datetime import date, timedelta

    valid_until = (date.today() + timedelta(days=payload.valid_days)).isoformat()
    with db.session() as conn:
        version = conn.execute(
            "SELECT COALESCE(MAX(version), 0) + 1 AS value FROM quotes WHERE job_id = ?",
            (job_id,),
        ).fetchone()["value"]
        quote_id = new_id("quo")
        conn.execute(
            """
            INSERT INTO quotes (
                id, job_id, version, rule_id, rule_name, currency, unit_type,
                unit_price_cents, units, counting_rule_id, counting_rule_formula,
                counts, base_cents, total_cents, urgency, payment_days, note,
                status, valid_until, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?)
            """,
            (
                quote_id,
                job_id,
                version,
                rule["id"],
                rule["name"],
                built["currency"],
                rule["unit_type"],
                rule["unit_price_cents"],
                quote["units"],
                built["counting_rule"]["id"],
                built["counting_rule"]["formula"],
                json.dumps(built["counts"], ensure_ascii=False),
                quote["base_cents"],
                quote["total_cents"],
                payload.urgency,
                rule["payment_days"],
                payload.note,
                valid_until,
                now,
            ),
        )
    return {
        "id": quote_id,
        "version": version,
        "amount_text": built["amount_text"],
        "total_cents": quote["total_cents"],
        "quote": quote,
        "text": built["text"],
        "status": "draft",
        "valid_until": valid_until,
    }


@router.get("/jobs/{job_id}/quotes")
def list_quotes(job_id: str, request: Request) -> list[dict]:
    db: Database = request.app.state.db
    from datetime import date

    today = date.today().isoformat()
    with db.session() as conn:
        rows = conn.execute(
            "SELECT * FROM quotes WHERE job_id = ? ORDER BY version DESC", (job_id,)
        ).fetchall()
    return [
        {
            **dict(row),
            "amount_text": pricing.money(row["total_cents"], row["currency"]),
            "expired": bool(row["valid_until"] and row["valid_until"] < today),
        }
        for row in rows
    ]


@router.patch("/quotes/{quote_id}")
def update_quote_status(quote_id: str, payload: QuoteStatus, request: Request) -> dict:
    db: Database = request.app.state.db
    from datetime import date

    with db.session() as conn:
        row = conn.execute("SELECT * FROM quotes WHERE id = ?", (quote_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="找不到这张报价单")
        conn.execute("UPDATE quotes SET status = ? WHERE id = ?", (payload.status, quote_id))
        row = conn.execute("SELECT * FROM quotes WHERE id = ?", (quote_id,)).fetchone()
    today = date.today().isoformat()
    return {
        **dict(row),
        "amount_text": pricing.money(row["total_cents"], row["currency"]),
        "expired": bool(row["valid_until"] and row["valid_until"] < today),
    }


@router.get("/jobs/{job_id}/quote-pdf")
def quote_pdf(job_id: str, request: Request):
    """把最新一版报价渲染成 PDF，直接下载。"""
    settings = request.app.state.settings
    db: Database = request.app.state.db
    with db.session() as conn:
        job = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if job is None:
            raise HTTPException(status_code=404, detail="找不到这个任务")
        quote = conn.execute(
            "SELECT * FROM quotes WHERE job_id = ? ORDER BY version DESC LIMIT 1",
            (job_id,),
        ).fetchone()
    if quote is None:
        raise HTTPException(status_code=400, detail="这单还没有报价，先报价再导出")

    output_dir = settings.root / "jobs" / job_id / "output"
    output_dir.mkdir(parents=True, exist_ok=True)
    destination = output_dir / f"quote-v{quote['version']}.pdf"
    try:
        render_quote_pdf(
            destination,
            job=dict(job),
            quote=dict(quote),
            client_name=job["client_name"] or "",
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"生成报价单失败：{exc}") from exc
    return FileResponse(
        destination,
        media_type="application/pdf",
        filename=f"报价单-{job['title']}-v{quote['version']}.pdf",
    )
