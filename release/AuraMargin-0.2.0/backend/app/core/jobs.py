"""任务状态与流转。

状态：
  NEW_INQUIRY        来信/待报价
  IN_PROGRESS        翻译中（含返修中）
  READY_TO_DELIVER   待交稿
  DELIVERED_UNPAID   已交稿待收款
  SETTLED            已平账
  CANCELLED          已取消（客户撤单、自己弃单）
  WRITTEN_OFF        坏账核销（收不回来了）

"返修"不是独立状态，而是从 DELIVERED_UNPAID 回到 IN_PROGRESS 的一次事件，
避免状态机多出一个几乎等价的分支。
"""

from __future__ import annotations

from app.core.util import now_iso
from app.store.db import Database

STATUS_LABELS = {
    "NEW_INQUIRY": "待报价",
    "IN_PROGRESS": "翻译中",
    "READY_TO_DELIVER": "待交稿",
    "DELIVERED_UNPAID": "待收款",
    "SETTLED": "已平账",
    "CANCELLED": "已取消",
    "WRITTEN_OFF": "坏账核销",
}

CLOSED_STATUSES = {"CANCELLED", "WRITTEN_OFF", "SETTLED"}

REWORK_ALLOWED = {"DELIVERED_UNPAID"}
CANCEL_ALLOWED = {"NEW_INQUIRY", "IN_PROGRESS", "READY_TO_DELIVER", "DELIVERED_UNPAID"}
WRITE_OFF_ALLOWED = {"DELIVERED_UNPAID"}


class TransitionError(Exception):
    pass


def record_event(db: Database, job_id: str, kind: str, note: str = "") -> None:
    with db.session() as conn:
        conn.execute(
            "INSERT INTO job_events (job_id, kind, note, created_at) VALUES (?, ?, ?, ?)",
            (job_id, kind, note.strip(), now_iso()),
        )


def _set_status(db: Database, job_id: str, status: str) -> None:
    with db.session() as conn:
        conn.execute(
            "UPDATE jobs SET status = ?, updated_at = ? WHERE id = ?",
            (status, now_iso(), job_id),
        )


def _job(db: Database, job_id: str) -> dict:
    with db.session() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        raise TransitionError("找不到这个任务")
    return dict(row)


def rework(db: Database, job_id: str, note: str = "") -> dict:
    job = _job(db, job_id)
    if job["status"] not in REWORK_ALLOWED:
        raise TransitionError(f"当前状态「{STATUS_LABELS.get(job['status'], job['status'])}」不能返修")
    _set_status(db, job_id, "IN_PROGRESS")
    record_event(db, job_id, "rework", note)
    return _job(db, job_id)


def cancel(db: Database, job_id: str, note: str = "") -> dict:
    job = _job(db, job_id)
    if job["status"] not in CANCEL_ALLOWED:
        raise TransitionError(f"当前状态「{STATUS_LABELS.get(job['status'], job['status'])}」不能取消")
    _set_status(db, job_id, "CANCELLED")
    record_event(db, job_id, "cancel", note)
    return _job(db, job_id)


def write_off(db: Database, job_id: str, note: str = "") -> dict:
    job = _job(db, job_id)
    if job["status"] not in WRITE_OFF_ALLOWED:
        raise TransitionError("只有「待收款」的任务才能核销坏账")
    _set_status(db, job_id, "WRITTEN_OFF")
    record_event(db, job_id, "write_off", note)
    return _job(db, job_id)


def events(db: Database, job_id: str) -> list[dict]:
    with db.session() as conn:
        rows = conn.execute(
            "SELECT * FROM job_events WHERE job_id = ? ORDER BY id DESC", (job_id,)
        ).fetchall()
    return [dict(row) for row in rows]
