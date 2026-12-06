from __future__ import annotations

from pathlib import Path

from docx import Document
from fastapi.testclient import TestClient


def make_job(client: TestClient) -> dict:
    return client.post("/api/jobs", json={"title": "商务交付", "client_name": "张三"}).json()


def test_quote_pdf_downloads(client: TestClient) -> None:
    job = make_job(client)
    rule_id = client.get("/api/pricing-rules").json()[0]["id"]
    quote = client.post(
        f"/api/jobs/{job['id']}/quotes",
        json={"rule_id": rule_id, "valid_days": 7, "note": "含一次修订"},
    )
    assert quote.status_code == 201, quote.text

    response = client.get(f"/api/jobs/{job['id']}/quote-pdf")
    assert response.status_code == 200, response.text
    assert response.content.startswith(b"%PDF")
    assert "attachment" in response.headers["content-disposition"]


def test_quote_pdf_requires_quote(client: TestClient) -> None:
    job = make_job(client)
    response = client.get(f"/api/jobs/{job['id']}/quote-pdf")
    assert response.status_code == 400
    assert "还没有报价" in response.json()["detail"]


def test_ledger_csv_export(client: TestClient) -> None:
    job = make_job(client)
    client.post(f"/api/jobs/{job['id']}/deliver", json={"final_total_cents": 120000})
    client.post(f"/api/jobs/{job['id']}/payments", json={"amount_cents": 50000})

    response = client.get("/api/ledger/export.csv")
    assert response.status_code == 200
    text = response.content.decode("utf-8-sig")
    lines = text.splitlines()
    assert lines[0].startswith("任务,客户")
    row = next(line for line in lines if "商务交付" in line)
    assert "1200.00" in row
    assert "500.00" in row
    assert "700.00" in row
