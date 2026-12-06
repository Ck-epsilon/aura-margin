"""交稿、收款、应收。"""

from __future__ import annotations

import csv
import io
from datetime import date, timedelta
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.core import ledger
from app.core.util import now_iso
from app.store.db import Database
from app.store.files import relative_to_root

router = APIRouter()

RECEIPT_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".pdf"}
MAX_RECEIPT_BYTES = 10 * 1024 * 1024


class DeliverRequest(BaseModel):
    due_days: int = Field(default=30, ge=0, le=365)
    final_total_cents: int | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    fx_rate_to_cny: float = Field(default=1.0, gt=0, le=1000)
    ignore_quote_expiry: bool = False


class PaymentRequest(BaseModel):
    amount_cents: int = Field(ge=-1_000_000_000, le=1_000_000_000)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    fx_rate_to_cny: float = Field(default=1.0, gt=0, le=1000)
    method: str = Field(default="", max_length=40)
    received_at: str | None = None
    note: str = Field(default="", max_length=300)


class VoidRequest(BaseModel):
    reason: str = Field(default="", max_length=300)


def _job(db: Database, job_id: str) -> dict:
    with db.session() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="找不到这个任务")
    return dict(row)


def _payments(db: Database, job_id: str) -> list[dict]:
    with db.session() as conn:
        rows = conn.execute(
            "SELECT * FROM payments WHERE job_id = ? ORDER BY received_at, id", (job_id,)
        ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["kind"] = "refund" if item["amount_cents"] < 0 else "payment"
        item["voided"] = bool(item["voided_at"])
        result.append(item)
    return result


def _ledger(db: Database, job_id: str) -> dict:
    job = _job(db, job_id)
    payments = _payments(db, job_id)
    summary = ledger.summarize(job, payments)
    job["status_label"] = ledger_status_label(job["status"])
    return {
        "job": job,
        "payments": payments,
        **summary,
        "methods": list(ledger.PAYMENT_METHODS),
    }


def ledger_status_label(status: str) -> str:
    from app.core.jobs import STATUS_LABELS

    return STATUS_LABELS.get(status, status)


def _recompute(db: Database, job_id: str) -> dict:
    job = _job(db, job_id)
    payments = _payments(db, job_id)
    summary = ledger.summarize(job, payments)
    status = job["status"]
    if status in {"CANCELLED", "WRITTEN_OFF"}:
        return summary
    if summary["total_cny_cents"] > 0:
        if summary["payment_status"] == "PAID":
            status = "SETTLED"
        elif status == "SETTLED":
            status = "DELIVERED_UNPAID"
    if status != job["status"]:
        with db.session() as conn:
            conn.execute(
                "UPDATE jobs SET status = ?, updated_at = ? WHERE id = ?",
                (status, now_iso(), job_id),
            )
    return summary


@router.post("/jobs/{job_id}/deliver")
def deliver(job_id: str, payload: DeliverRequest, request: Request) -> dict:
    db: Database = request.app.state.db
    job = _job(db, job_id)

    total = payload.final_total_cents
    currency = (payload.currency or job["currency"] or "CNY").upper()
    if total is None:
        with db.session() as conn:
            quote = conn.execute(
                "SELECT total_cents, currency, valid_until FROM quotes WHERE job_id = ?"
                " ORDER BY version DESC LIMIT 1",
                (job_id,),
            ).fetchone()
        if quote is None:
            raise HTTPException(status_code=400, detail="这单还没有报价，先报价或手动填应收金额")
        if (
            quote["valid_until"]
            and quote["valid_until"] < date.today().isoformat()
            and not payload.ignore_quote_expiry
        ):
            raise HTTPException(
                status_code=409,
                detail={
                    "message": f"最新报价已于 {quote['valid_until']} 过期，重新报价，或明确忽略有效期",
                    "valid_until": quote["valid_until"],
                },
            )
        total = quote["total_cents"]
        if not payload.currency:
            currency = quote["currency"]

    now = now_iso()
    due = (date.today() + timedelta(days=payload.due_days)).isoformat()
    with db.session() as conn:
        conn.execute(
            "UPDATE jobs SET status = 'DELIVERED_UNPAID', final_total_cents = ?, currency = ?,"
            " fx_rate_to_cny = ?, delivered_at = ?, due_date = ?, updated_at = ? WHERE id = ?",
            (total, currency, payload.fx_rate_to_cny, now, due, now, job_id),
        )
    _recompute(db, job_id)
    return _ledger(db, job_id)


@router.post("/jobs/{job_id}/payments", status_code=201)
def add_payment(job_id: str, payload: PaymentRequest, request: Request) -> dict:
    db: Database = request.app.state.db
    if payload.amount_cents == 0:
        raise HTTPException(status_code=400, detail="金额不能为 0")
    job = _job(db, job_id)
    currency = (payload.currency or job["currency"] or "CNY").upper()
    received_at = payload.received_at or date.today().isoformat()
    with db.session() as conn:
        conn.execute(
            "INSERT INTO payments (job_id, amount_cents, currency, fx_rate_to_cny, method,"
            " received_at, note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                job_id,
                payload.amount_cents,
                currency,
                payload.fx_rate_to_cny,
                payload.method,
                received_at,
                payload.note,
                now_iso(),
            ),
        )
    _recompute(db, job_id)
    return _ledger(db, job_id)


@router.post("/payments/{payment_id}/void")
def void_payment(payment_id: int, payload: VoidRequest, request: Request) -> dict:
    db: Database = request.app.state.db
    with db.session() as conn:
        row = conn.execute("SELECT * FROM payments WHERE id = ?", (payment_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="找不到这笔收款")
        conn.execute(
            "UPDATE payments SET voided_at = ?, void_reason = ? WHERE id = ?",
            (now_iso(), payload.reason.strip(), payment_id),
        )
    _recompute(db, row["job_id"])
    return _ledger(db, row["job_id"])


@router.delete("/payments/{payment_id}")
def delete_payment(payment_id: int, request: Request) -> dict:
    """删除改为作废：账目不再物理消失，留痕可查。"""
    db: Database = request.app.state.db
    with db.session() as conn:
        row = conn.execute("SELECT * FROM payments WHERE id = ?", (payment_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="找不到这笔收款")
        conn.execute(
            "UPDATE payments SET voided_at = ?, void_reason = ? WHERE id = ?",
            (now_iso(), "删除即作废", payment_id),
        )
    _recompute(db, row["job_id"])
    return _ledger(db, row["job_id"])


@router.post("/payments/{payment_id}/receipt")
async def upload_receipt(payment_id: int, request: Request, file: UploadFile = File(...)) -> dict:
    db: Database = request.app.state.db
    settings = request.app.state.settings
    with db.session() as conn:
        row = conn.execute("SELECT * FROM payments WHERE id = ?", (payment_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="找不到这笔收款")

    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in RECEIPT_SUFFIXES:
        raise HTTPException(status_code=400, detail="凭证只支持图片或 PDF")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="文件是空的")
    if len(data) > MAX_RECEIPT_BYTES:
        raise HTTPException(status_code=413, detail="凭证超过 10MB")

    folder = settings.root / "receipts" / row["job_id"]
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"payment-{payment_id}{suffix}"
    target.write_bytes(data)
    relative = relative_to_root(settings, target)
    with db.session() as conn:
        conn.execute("UPDATE payments SET receipt_path = ? WHERE id = ?", (relative, payment_id))
    return {"receipt_path": relative}


@router.get("/jobs/{job_id}/ledger")
def job_ledger(job_id: str, request: Request) -> dict:
    return _ledger(request.app.state.db, job_id)


@router.get("/receivables")
def receivables(request: Request) -> list[dict]:
    db: Database = request.app.state.db
    with db.session() as conn:
        jobs = [dict(row) for row in conn.execute("SELECT * FROM jobs ORDER BY created_at DESC")]
        payments = [dict(row) for row in conn.execute("SELECT * FROM payments")]
    grouped: dict[str, list[dict]] = {}
    for payment in payments:
        grouped.setdefault(payment["job_id"], []).append(payment)

    rows = []
    for job in jobs:
        if job["status"] in {"CANCELLED", "WRITTEN_OFF"}:
            continue
        summary = ledger.summarize(job, grouped.get(job["id"], []))
        if summary["outstanding_cny_cents"] <= 0:
            continue
        rows.append(
            {
                "job_id": job["id"],
                "title": job["title"],
                "client_name": job["client_name"],
                "status": job["status"],
                "due_date": job["due_date"],
                "currency": job["currency"],
                "total_cny_cents": summary["total_cny_cents"],
                "received_cny_cents": summary["received_cny_cents"],
                "outstanding_cny_cents": summary["outstanding_cny_cents"],
                "payment_status": summary["payment_status"],
                "overdue_days": summary["overdue_days"],
            }
        )
    rows.sort(key=lambda row: (row["overdue_days"] == 0, -row["overdue_days"], -row["outstanding_cny_cents"]))
    return rows


def _csv_safe(value) -> str:
    """中和 Excel 公式注入：以 = + - @ 开头的单元格前缀单引号。"""
    text = "" if value is None else str(value)
    if text.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + text
    return text


@router.get("/ledger/export.csv")
def export_ledger_csv(request: Request):
    """全部任务的应收/已收/待收，导出成 Excel 能直接打开的 CSV。"""
    db: Database = request.app.state.db
    with db.session() as conn:
        jobs = [dict(row) for row in conn.execute("SELECT * FROM jobs ORDER BY created_at DESC")]
        payments = [dict(row) for row in conn.execute("SELECT * FROM payments")]
    grouped: dict[str, list[dict]] = {}
    for payment in payments:
        grouped.setdefault(payment["job_id"], []).append(payment)

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["任务", "客户", "状态", "币种", "应收(元)", "已收(元)", "待收(元)", "交稿日", "到期日", "逾期天数", "收款状态"]
    )
    for job in jobs:
        summary = ledger.summarize(job, grouped.get(job["id"], []))
        writer.writerow(
            [
                _csv_safe(job["title"]),
                _csv_safe(job["client_name"] or ""),
                job["status"],
                job["currency"],
                f"{summary['total_cny_cents'] / 100:.2f}",
                f"{summary['received_cny_cents'] / 100:.2f}",
                f"{summary['outstanding_cny_cents'] / 100:.2f}",
                job["delivered_at"][:10] if job["delivered_at"] else "",
                job["due_date"] or "",
                summary["overdue_days"],
                summary["payment_status"],
            ]
        )
    body = "\ufeff" + buffer.getvalue()
    return Response(
        body.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="ledger.csv"'},
    )
