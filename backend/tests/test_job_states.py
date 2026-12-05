from __future__ import annotations

from fastapi.testclient import TestClient


def make_job(client: TestClient, title: str = "状态流转") -> dict:
    return client.post("/api/jobs", json={"title": title, "client_name": "张三"}).json()


def test_rework_returns_to_translation(client: TestClient) -> None:
    job = make_job(client)
    client.post(f"/api/jobs/{job['id']}/deliver", json={"final_total_cents": 20000})

    reworked = client.post(
        f"/api/jobs/{job['id']}/rework", json={"note": "客户改了两句"}
    ).json()
    assert reworked["status"] == "IN_PROGRESS"
    assert reworked["status_label"] == "翻译中"
    assert reworked["events"][0]["kind"] == "rework"
    assert reworked["events"][0]["note"] == "客户改了两句"

    again = client.post(
        f"/api/jobs/{job['id']}/deliver", json={"final_total_cents": 20000}
    ).json()
    assert again["job"]["status"] == "DELIVERED_UNPAID"


def test_rework_rejected_before_delivery(client: TestClient) -> None:
    job = make_job(client)
    response = client.post(f"/api/jobs/{job['id']}/rework", json={})
    assert response.status_code == 409
    assert "不能返修" in response.json()["detail"]


def test_cancel_removes_from_receivables(client: TestClient) -> None:
    job = make_job(client)
    client.post(f"/api/jobs/{job['id']}/deliver", json={"final_total_cents": 20000})
    assert len(client.get("/api/receivables").json()) == 1

    cancelled = client.post(f"/api/jobs/{job['id']}/cancel", json={"note": "客户撤单"}).json()
    assert cancelled["status"] == "CANCELLED"
    assert client.get("/api/receivables").json() == []


def test_write_off_keeps_status_when_money_arrives(client: TestClient) -> None:
    job = make_job(client)
    client.post(f"/api/jobs/{job['id']}/deliver", json={"final_total_cents": 20000})
    written = client.post(
        f"/api/jobs/{job['id']}/write-off", json={"note": "客户失联"}
    ).json()
    assert written["status"] == "WRITTEN_OFF"
    assert client.get("/api/receivables").json() == []

    paid = client.post(
        f"/api/jobs/{job['id']}/payments", json={"amount_cents": 20000}
    ).json()
    assert paid["job"]["status"] == "WRITTEN_OFF"
    assert paid["payment_status"] == "PAID"


def test_settled_job_cannot_be_cancelled(client: TestClient) -> None:
    job = make_job(client)
    client.post(f"/api/jobs/{job['id']}/deliver", json={"final_total_cents": 20000})
    client.post(f"/api/jobs/{job['id']}/payments", json={"amount_cents": 20000})

    response = client.post(f"/api/jobs/{job['id']}/cancel", json={})
    assert response.status_code == 409
