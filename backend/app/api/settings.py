from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.core.util import now_iso
from app.documents import counting
from app.store.db import Database

router = APIRouter()


class RuleUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    formula: str = Field(min_length=1, max_length=400)
    description: str = Field(default="", max_length=400)
    is_default: bool = False


def _rules(db: Database) -> list[dict]:
    with db.session() as conn:
        rows = conn.execute(
            "SELECT * FROM counting_rules ORDER BY is_default DESC, id"
        ).fetchall()
    return [dict(row) for row in rows]


@router.get("/settings")
def get_settings(request: Request) -> dict:
    settings = request.app.state.settings
    rules = _rules(request.app.state.db)
    default = next((rule["id"] for rule in rules if rule["is_default"]), rules[0]["id"] if rules else None)
    return {
        "workspace": str(settings.root),
        "port": settings.port,
        "variables": list(counting.VARIABLES),
        "rules": rules,
        "default_rule_id": default,
    }


@router.put("/counting-rules/{rule_id}")
def upsert_rule(rule_id: str, payload: RuleUpdate, request: Request) -> dict:
    try:
        counting.validate_formula(payload.formula)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    db: Database = request.app.state.db
    now = now_iso()
    with db.session() as conn:
        if payload.is_default:
            conn.execute("UPDATE counting_rules SET is_default = 0")
        conn.execute(
            """
            INSERT INTO counting_rules (id, name, side, formula, description, is_default, updated_at)
            VALUES (?, ?, 'source', ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                formula = excluded.formula,
                description = excluded.description,
                is_default = excluded.is_default,
                updated_at = excluded.updated_at
            """,
            (
                rule_id,
                payload.name,
                payload.formula,
                payload.description,
                int(payload.is_default),
                now,
            ),
        )
        row = conn.execute("SELECT * FROM counting_rules WHERE id = ?", (rule_id,)).fetchone()
    return dict(row)
