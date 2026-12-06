"""客户档案：订单数、累计报价、常用单价。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.core.util import now_iso
from app.store.db import Database

router = APIRouter()


class ClientUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    email: str = Field(default="", max_length=200)
    notes: str = Field(default="", max_length=2000)
    industry: str = Field(default="", max_length=60)


class ClientMerge(BaseModel):
    source_id: str = Field(min_length=1, max_length=40)
    target_id: str = Field(min_length=1, max_length=40)


def _quote_summary(conn, job_ids: list[str]) -> dict:
    if not job_ids:
        return {
            "quoted_total_cents": 0,
            "avg_unit_price_cents": 0,
            "avg_unit_type": "",
            "quote_count": 0,
        }
    placeholders = ",".join("?" for _ in job_ids)
    rows = conn.execute(
        f"SELECT * FROM quotes WHERE job_id IN ({placeholders})", job_ids
    ).fetchall()
    latest: dict[str, dict] = {}
    for row in rows:
        current = latest.get(row["job_id"])
        if current is None or row["version"] > current["version"]:
            latest[row["job_id"]] = dict(row)
    quotes = list(latest.values())
    prices = [q["unit_price_cents"] for q in quotes if q["unit_type"] != "flat"]
    newest = max(quotes, key=lambda q: q["created_at"]) if quotes else None
    return {
        "quoted_total_cents": sum(q["total_cents"] for q in quotes),
        "avg_unit_price_cents": round(sum(prices) / len(prices)) if prices else 0,
        "avg_unit_type": newest["unit_type"] if newest else "",
        "quote_count": len(quotes),
    }


def _summary(conn, row) -> dict:
    jobs = conn.execute(
        "SELECT id, title, status, created_at FROM jobs WHERE client_id = ? ORDER BY created_at DESC",
        (row["id"],),
    ).fetchall()
    quotes = _quote_summary(conn, [job["id"] for job in jobs])
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "notes": row["notes"],
        "industry": row["industry"],
        "order_count": len(jobs),
        "last_job_at": jobs[0]["created_at"] if jobs else None,
        "quoted_total_cents": quotes["quoted_total_cents"],
        "avg_unit_price_cents": quotes["avg_unit_price_cents"],
        "avg_unit_type": quotes["avg_unit_type"],
        "jobs": [dict(job) for job in jobs[:5]],
    }


@router.get("/clients")
def list_clients(request: Request) -> list[dict]:
    db: Database = request.app.state.db
    with db.session() as conn:
        rows = conn.execute("SELECT * FROM clients ORDER BY updated_at DESC").fetchall()
        return [_summary(conn, row) for row in rows]


@router.get("/clients/{client_id}")
def get_client(client_id: str, request: Request) -> dict:
    db: Database = request.app.state.db
    with db.session() as conn:
        row = conn.execute("SELECT * FROM clients WHERE id = ?", (client_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="找不到这个客户")
        return _summary(conn, row)


@router.put("/clients/{client_id}")
def update_client(client_id: str, payload: ClientUpdate, request: Request) -> dict:
    db: Database = request.app.state.db
    with db.session() as conn:
        row = conn.execute("SELECT * FROM clients WHERE id = ?", (client_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="找不到这个客户")
        if payload.name is not None:
            name = payload.name.strip()
            clash = conn.execute(
                "SELECT id FROM clients WHERE name = ? AND id <> ?", (name, client_id)
            ).fetchone()
            if clash is not None:
                raise HTTPException(
                    status_code=409,
                    detail="已有同名客户，改用「合并」把两个档案并成一个",
                )
            conn.execute(
                "UPDATE clients SET name = ?, updated_at = ? WHERE id = ?",
                (name, now_iso(), client_id),
            )
            conn.execute(
                "UPDATE jobs SET client_name = ?, updated_at = ? WHERE client_id = ?",
                (name, now_iso(), client_id),
            )
        conn.execute(
            "UPDATE clients SET email = ?, notes = ?, industry = ?, updated_at = ? WHERE id = ?",
            (
                payload.email.strip(),
                payload.notes.strip(),
                payload.industry.strip(),
                now_iso(),
                client_id,
            ),
        )
        row = conn.execute("SELECT * FROM clients WHERE id = ?", (client_id,)).fetchone()
        return _summary(conn, row)


@router.post("/clients/merge")
def merge_clients(payload: ClientMerge, request: Request) -> dict:
    if payload.source_id == payload.target_id:
        raise HTTPException(status_code=400, detail="不能把客户并到他自己身上")
    db: Database = request.app.state.db
    with db.session() as conn:
        source = conn.execute(
            "SELECT * FROM clients WHERE id = ?", (payload.source_id,)
        ).fetchone()
        target = conn.execute(
            "SELECT * FROM clients WHERE id = ?", (payload.target_id,)
        ).fetchone()
        if source is None or target is None:
            raise HTTPException(status_code=404, detail="找不到要合并的客户")
        now = now_iso()
        conn.execute(
            "UPDATE jobs SET client_id = ?, client_name = ?, updated_at = ? WHERE client_id = ?",
            (target["id"], target["name"], now, source["id"]),
        )
        conn.execute(
            "UPDATE pricing_rules SET client_id = ?, updated_at = ? WHERE client_id = ?",
            (target["id"], now, source["id"]),
        )
        if not target["industry"] and source["industry"]:
            conn.execute(
                "UPDATE clients SET industry = ? WHERE id = ?", (source["industry"], target["id"])
            )
        conn.execute("DELETE FROM clients WHERE id = ?", (source["id"],))
        row = conn.execute("SELECT * FROM clients WHERE id = ?", (target["id"],)).fetchone()
        return _summary(conn, row)
