from __future__ import annotations

import zipfile
from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app.core import maintenance


def make_job(client: TestClient) -> dict:
    return client.post("/api/jobs", json={"title": "D 批任务", "client_name": "张三"}).json()


def default_rule_id(client: TestClient) -> str:
    return client.get("/api/pricing-rules").json()[0]["id"]


def test_quote_gets_validity_and_status(client: TestClient) -> None:
    job = make_job(client)
    rule_id = default_rule_id(client)

    created = client.post(
        f"/api/jobs/{job['id']}/quotes",
        json={"rule_id": rule_id, "valid_days": 7},
    )
    assert created.status_code == 201, created.text
    quote = created.json()
    assert quote["status"] == "draft"
    expected = (date.today() + timedelta(days=7)).isoformat()
    assert quote["valid_until"] == expected

    updated = client.patch(f"/api/quotes/{quote['id']}", json={"status": "accepted"}).json()
    assert updated["status"] == "accepted"

    rows = client.get(f"/api/jobs/{job['id']}/quotes").json()
    assert rows[0]["status"] == "accepted"
    assert rows[0]["expired"] is False


def test_quote_expiry_is_computed(client: TestClient) -> None:
    job = make_job(client)
    quote = client.post(
        f"/api/jobs/{job['id']}/quotes",
        json={"rule_id": default_rule_id(client), "valid_days": 3},
    ).json()
    with client.app.state.db.session() as conn:
        conn.execute(
            "UPDATE quotes SET valid_until = ? WHERE id = ?",
            ("2020-01-01", quote["id"]),
        )
    rows = client.get(f"/api/jobs/{job['id']}/quotes").json()
    assert rows[0]["expired"] is True


def test_refund_reduces_received_amount(client: TestClient) -> None:
    job = make_job(client)
    client.post(f"/api/jobs/{job['id']}/deliver", json={"final_total_cents": 10000})

    client.post(f"/api/jobs/{job['id']}/payments", json={"amount_cents": 12000})
    ledger = client.post(
        f"/api/jobs/{job['id']}/payments", json={"amount_cents": -2000, "note": "退款"}
    ).json()
    assert ledger["received_cny_cents"] == 10000
    assert ledger["payment_status"] == "PAID"
    kinds = [payment["kind"] for payment in ledger["payments"]]
    assert "refund" in kinds


def test_voided_payment_stops_counting(client: TestClient) -> None:
    job = make_job(client)
    client.post(f"/api/jobs/{job['id']}/deliver", json={"final_total_cents": 10000})
    payment = client.post(
        f"/api/jobs/{job['id']}/payments", json={"amount_cents": 5000}
    ).json()["payments"][0]

    ledger = client.post(f"/api/payments/{payment['id']}/void", json={"reason": "记错了"}).json()
    assert ledger["received_cny_cents"] == 0
    assert ledger["payment_status"] == "UNPAID"
    assert ledger["payments"][0]["voided"] is True

    job_row = client.get(f"/api/jobs/{job['id']}").json()
    assert job_row["status"] == "DELIVERED_UNPAID"


def test_zero_payment_is_rejected(client: TestClient) -> None:
    job = make_job(client)
    response = client.post(f"/api/jobs/{job['id']}/payments", json={"amount_cents": 0})
    assert response.status_code == 400


def test_backup_rotation_keeps_latest(tmp_path: Path, monkeypatch) -> None:
    folder = tmp_path / "backups"
    folder.mkdir()
    for index in range(5):
        (folder / f"{maintenance.BACKUP_PREFIX}2026010{index}-000000.zip").write_bytes(b"x")

    monkeypatch.setattr(maintenance, "MAX_BACKUPS", 2)
    removed = maintenance._rotate_backups(folder)
    assert len(removed) == 3
    remaining = sorted(path.name for path in folder.glob("*.zip"))
    assert remaining == [
        f"{maintenance.BACKUP_PREFIX}20260103-000000.zip",
        f"{maintenance.BACKUP_PREFIX}20260104-000000.zip",
    ]


def test_restore_extracts_to_new_folder(client: TestClient) -> None:
    client.post("/api/jobs", json={"title": "备份里的任务"})
    backup = client.post("/api/system/backup").json()

    restored = client.post("/api/system/restore", json={"name": backup["name"]})
    assert restored.status_code == 201, restored.text
    data = restored.json()
    target = Path(data["path"])
    assert target.exists()
    assert (target / "db" / "studio.db").exists()
    assert data["files"] >= 1

    with zipfile.ZipFile(backup["path"]) as archive:
        assert "manifest.json" in archive.namelist()


def test_document_can_override_counting_rule(
    client: TestClient, upload_doc, sample_docx: Path
) -> None:
    job = make_job(client)
    document = upload_doc(job["id"], sample_docx).json()["document"]

    updated = client.patch(
        f"/api/documents/{document['id']}", json={"counting_rule_id": "zh_chars"}
    ).json()
    assert updated["counting_rule_id"] == "zh_chars"

    counted = client.get(f"/api/documents/{document['id']}/count").json()
    assert counted["rule"]["id"] == "zh_chars"

    explicit = client.get(
        f"/api/documents/{document['id']}/count", params={"rule_id": "en_words"}
    ).json()
    assert explicit["rule"]["id"] == "en_words"

    cleared = client.patch(
        f"/api/documents/{document['id']}", json={"counting_rule_id": ""}
    ).json()
    assert cleared["counting_rule_id"] is None
