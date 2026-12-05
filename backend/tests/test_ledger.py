from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient


def make_job(client: TestClient, title: str = "合同") -> dict:
    return client.post("/api/jobs", json={"title": title, "client_name": "张三"}).json()


def test_deliver_uses_latest_quote(client: TestClient, upload_doc, sample_docx: Path) -> None:
    job = make_job(client)
    upload_doc(job["id"], sample_docx)
    client.post(f"/api/jobs/{job['id']}/quotes", json={"rule_id": "default"})

    data = client.post(f"/api/jobs/{job['id']}/deliver", json={"due_days": 15}).json()
    assert data["job"]["status"] == "DELIVERED_UNPAID"
    assert data["total_cny_cents"] == 20000
    assert data["outstanding_cny_cents"] == 20000
    assert data["payment_status"] == "UNPAID"
    assert date.fromisoformat(data["job"]["due_date"]) == date.today() + timedelta(days=15)


def test_deliver_without_quote_is_rejected(client: TestClient) -> None:
    job = make_job(client, "无报价")
    response = client.post(f"/api/jobs/{job['id']}/deliver", json={})
    assert response.status_code == 400


def test_partial_then_full_payment(client: TestClient) -> None:
    job = make_job(client, "分期")
    client.post(f"/api/jobs/{job['id']}/deliver", json={"final_total_cents": 100000})

    first = client.post(f"/api/jobs/{job['id']}/payments", json={"amount_cents": 40000}).json()
    assert first["payment_status"] == "PARTIAL"
    assert first["outstanding_cny_cents"] == 60000
    assert first["job"]["status"] == "DELIVERED_UNPAID"

    second = client.post(f"/api/jobs/{job['id']}/payments", json={"amount_cents": 60000}).json()
    assert second["payment_status"] == "PAID"
    assert second["outstanding_cny_cents"] == 0
    assert second["job"]["status"] == "SETTLED"


def test_multi_currency_uses_both_fx_points(client: TestClient) -> None:
    job = make_job(client, "外币")
    delivered = client.post(
        f"/api/jobs/{job['id']}/deliver",
        json={"final_total_cents": 10000, "currency": "USD", "fx_rate_to_cny": 7.2},
    ).json()
    assert delivered["total_cny_cents"] == 72000

    paid = client.post(
        f"/api/jobs/{job['id']}/payments",
        json={"amount_cents": 5000, "currency": "USD", "fx_rate_to_cny": 7.1},
    ).json()
    assert paid["received_cny_cents"] == 35500
    assert paid["outstanding_cny_cents"] == 36500
    assert paid["payment_status"] == "PARTIAL"


def test_delete_payment_reverts_settled(client: TestClient) -> None:
    job = make_job(client, "删单")
    client.post(f"/api/jobs/{job['id']}/deliver", json={"final_total_cents": 20000})
    paid = client.post(f"/api/jobs/{job['id']}/payments", json={"amount_cents": 20000}).json()
    payment_id = paid["payments"][0]["id"]

    after = client.delete(f"/api/payments/{payment_id}").json()
    assert after["job"]["status"] == "DELIVERED_UNPAID"
    assert after["payment_status"] == "UNPAID"


def test_receivables_marks_overdue(client: TestClient) -> None:
    job = make_job(client, "逾期单")
    client.post(f"/api/jobs/{job['id']}/deliver", json={"final_total_cents": 20000})
    past = (date.today() - timedelta(days=3)).isoformat()
    with client.app.state.db.session() as conn:
        conn.execute("UPDATE jobs SET due_date = ? WHERE id = ?", (past, job["id"]))

    rows = client.get("/api/receivables").json()
    target = next(row for row in rows if row["job_id"] == job["id"])
    assert target["overdue_days"] == 3
    assert target["outstanding_cny_cents"] == 20000


def test_receipt_upload(client: TestClient) -> None:
    job = make_job(client, "凭证")
    client.post(f"/api/jobs/{job['id']}/deliver", json={"final_total_cents": 20000})
    paid = client.post(f"/api/jobs/{job['id']}/payments", json={"amount_cents": 5000}).json()
    payment_id = paid["payments"][0]["id"]

    png = b"\x89PNG\r\n\x1a\n" + b"0" * 32
    response = client.post(
        f"/api/payments/{payment_id}/receipt",
        files={"file": ("receipt.png", png, "image/png")},
    )
    assert response.status_code == 200, response.text
    assert response.json()["receipt_path"].startswith("receipts/")
