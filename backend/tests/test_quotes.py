from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient


def test_job_creates_client_profile(client: TestClient) -> None:
    job = client.post("/api/jobs", json={"title": "合同翻译", "client_name": "张三"}).json()
    assert job["client_id"]

    clients = client.get("/api/clients").json()
    assert len(clients) == 1
    assert clients[0]["name"] == "张三"
    assert clients[0]["order_count"] == 1


def test_same_client_name_reuses_profile(client: TestClient) -> None:
    first = client.post("/api/jobs", json={"title": "A", "client_name": "张三"}).json()
    second = client.post("/api/jobs", json={"title": "B", "client_name": "张三"}).json()
    assert first["client_id"] == second["client_id"]

    profile = client.get(f"/api/clients/{first['client_id']}").json()
    assert profile["order_count"] == 2


def test_quote_preview_uses_document_units(client: TestClient, upload_doc, sample_docx: Path) -> None:
    job = client.post("/api/jobs", json={"title": "合同翻译", "client_name": "张三"}).json()
    upload_doc(job["id"], sample_docx)

    rules = client.get("/api/pricing-rules").json()
    rule = next(item for item in rules if item["id"] == "default")
    preview = client.post(
        f"/api/jobs/{job['id']}/quote/preview", json={"rule_id": rule["id"]}
    ).json()

    assert Decimal(preview["quote"]["units"]) > 0
    assert preview["quote"]["total_cents"] >= rule["min_charge_cents"]
    assert preview["counting_rule"]["formula"]
    assert "合计" in preview["text"]


def test_quote_versions_and_client_average(client: TestClient, upload_doc, sample_docx: Path) -> None:
    job = client.post("/api/jobs", json={"title": "合同翻译", "client_name": "张三"}).json()
    upload_doc(job["id"], sample_docx)

    first = client.post(f"/api/jobs/{job['id']}/quotes", json={"rule_id": "default"}).json()
    second = client.post(f"/api/jobs/{job['id']}/quotes", json={"rule_id": "default"}).json()
    assert first["version"] == 1
    assert second["version"] == 2

    listing = client.get(f"/api/jobs/{job['id']}/quotes").json()
    assert [item["version"] for item in listing] == [2, 1]

    profile = client.get(f"/api/clients/{job['client_id']}").json()
    assert profile["avg_unit_price_cents"] == 12000
    assert profile["quoted_total_cents"] == listing[0]["total_cents"]


def test_pricing_rule_update(client: TestClient) -> None:
    response = client.put(
        "/api/pricing-rules/client_a",
        json={
            "name": "老客户价",
            "unit_price_cents": 15000,
            "min_charge_cents": 0,
            "currency": "CNY",
            "unit_type": "per_1k_words",
            "payment_days": 15,
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["unit_price_cents"] == 15000

    bad = client.put("/api/pricing-rules/bad", json={"name": "坏", "unit_type": "per_hour"})
    assert bad.status_code == 400


def test_client_notes_can_be_edited(client: TestClient) -> None:
    job = client.post("/api/jobs", json={"title": "合同", "client_name": "李四"}).json()
    response = client.put(
        f"/api/clients/{job['client_id']}",
        json={"email": "lisi@example.com", "notes": "只接合同，账期 45 天"},
    )
    assert response.status_code == 200
    assert response.json()["notes"] == "只接合同，账期 45 天"
