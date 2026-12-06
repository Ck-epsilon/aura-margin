"""跨任务活动流：把建单、导入、翻译、导出、收款、状态变更合成一条时间线。"""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.store.db import Database

router = APIRouter()

EVENT_LABELS = {
    "import": "导入文件",
    "export": "导出文件",
    "translate": "翻译",
    "deliver": "交稿",
    "rework": "返修",
    "cancel": "取消",
    "write_off": "坏账",
    "reply": "回信",
}

EVENT_CATEGORIES = {
    "translate": "翻译",
    "import": "交付",
    "export": "交付",
    "deliver": "交付",
    "payment": "收款",
}


@router.get("/activity")
def list_activity(request: Request, limit: int = 50, before: str = "") -> dict:
    db: Database = request.app.state.db
    limit = max(1, min(200, limit))
    before = before.strip()
    job_condition = " AND j.created_at < ?" if before else ""
    event_condition = " AND e.created_at < ?" if before else ""
    payment_condition = " AND p.created_at < ?" if before else ""
    params: list[object] = [before] * 3 if before else []
    params.append(limit)

    with db.session() as conn:
        rows = conn.execute(
            f"""
            SELECT * FROM (
            SELECT 'job' AS source, j.id AS ref_id, j.id AS job_id, j.title AS job_title,
                   j.client_name AS detail, j.created_at AS created_at,
                   0 AS amount_cents, '' AS event_kind
            FROM jobs j WHERE 1 = 1{job_condition}
            UNION ALL
            SELECT 'event', CAST(e.id AS TEXT), e.job_id, j.title, e.note, e.created_at,
                   0, e.kind
            FROM job_events e JOIN jobs j ON j.id = e.job_id
            WHERE 1 = 1{event_condition}
            UNION ALL
            SELECT 'payment', CAST(p.id AS TEXT), p.job_id, j.title, p.method, p.created_at,
                   p.amount_cents, ''
            FROM payments p JOIN jobs j ON j.id = p.job_id
            WHERE 1 = 1{payment_condition}
            )
            ORDER BY created_at DESC
            LIMIT ?
            """,
            params,
        ).fetchall()

    items = []
    for row in rows:
        source = row["source"]
        if source == "job":
            items.append(
                {
                    "id": f"job:{row['ref_id']}",
                    "job_id": row["job_id"],
                    "job_title": row["job_title"],
                    "kind": "job_created",
                    "category": "任务",
                    "text": "新建任务",
                    "detail": row["detail"] or "",
                    "amount_cents": 0,
                    "created_at": row["created_at"],
                }
            )
        elif source == "payment":
            amount = row["amount_cents"] / 100
            items.append(
                {
                    "id": f"payment:{row['ref_id']}",
                    "job_id": row["job_id"],
                    "job_title": row["job_title"],
                    "kind": "payment",
                    "category": "收款",
                    "text": f"收款 ¥{amount:,.2f}",
                    "detail": row["detail"] or "",
                    "amount_cents": row["amount_cents"],
                    "created_at": row["created_at"],
                }
            )
        else:
            kind = row["event_kind"] or "event"
            items.append(
                {
                    "id": f"event:{row['ref_id']}",
                    "job_id": row["job_id"],
                    "job_title": row["job_title"],
                    "kind": kind,
                    "category": EVENT_CATEGORIES.get(kind, "任务"),
                    "text": EVENT_LABELS.get(kind, kind),
                    "detail": row["detail"] or "",
                    "amount_cents": 0,
                    "created_at": row["created_at"],
                }
            )

    next_before = items[-1]["created_at"] if len(items) == limit else None
    return {"items": items, "next_before": next_before}
