from __future__ import annotations

import io
from datetime import date, timedelta
from pathlib import Path

from docx import Document
from fastapi.testclient import TestClient

from tests.test_translate import FakeGateway, use_gateway


def make_job(client: TestClient) -> dict:
    return client.post("/api/jobs", json={"title": "P0 收尾"}).json()


def test_editing_translation_clears_review(
    client: TestClient, upload_doc, sample_docx: Path
) -> None:
    job = make_job(client)
    document = upload_doc(job["id"], sample_docx).json()["document"]
    segments = client.get(f"/api/documents/{document['id']}/segments").json()
    segment = segments[2]

    reviewed = client.patch(
        f"/api/segments/{segment['id']}",
        json={"target_text": "第一版", "reviewed": True},
    ).json()
    assert reviewed["reviewed"] == 1

    edited = client.patch(
        f"/api/segments/{segment['id']}", json={"target_text": "第二版"}
    ).json()
    assert edited["reviewed"] == 0


def test_ai_translation_clears_review(
    client: TestClient, upload_doc, sample_docx: Path
) -> None:
    job = make_job(client)
    document = upload_doc(job["id"], sample_docx).json()["document"]
    segment = client.get(f"/api/documents/{document['id']}/segments").json()[2]
    client.patch(
        f"/api/segments/{segment['id']}", json={"target_text": "旧译文", "reviewed": True}
    )

    use_gateway(client, FakeGateway("AI 新译文"))
    client.post(f"/api/segments/{segment['id']}/translate")

    refreshed = client.get(f"/api/documents/{document['id']}/segments").json()[2]
    assert refreshed["target_text"] == "AI 新译文"
    assert refreshed["reviewed"] == 0


def test_expired_quote_blocks_delivery(client: TestClient) -> None:
    job = make_job(client)
    rule_id = client.get("/api/pricing-rules").json()[0]["id"]
    quote = client.post(
        f"/api/jobs/{job['id']}/quotes",
        json={"rule_id": rule_id, "valid_days": 3},
    ).json()
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    with client.app.state.db.session() as conn:
        conn.execute(
            "UPDATE quotes SET valid_until = ? WHERE id = ?", (yesterday, quote["id"])
        )

    blocked = client.post(f"/api/jobs/{job['id']}/deliver", json={})
    assert blocked.status_code == 409
    assert "过期" in blocked.json()["detail"]["message"]

    forced = client.post(
        f"/api/jobs/{job['id']}/deliver", json={"ignore_quote_expiry": True}
    )
    assert forced.status_code == 200, forced.text


def test_payment_delete_becomes_void(client: TestClient) -> None:
    job = make_job(client)
    client.post(f"/api/jobs/{job['id']}/deliver", json={"final_total_cents": 10000})
    payment = client.post(
        f"/api/jobs/{job['id']}/payments", json={"amount_cents": 5000}
    ).json()["payments"][0]

    ledger = client.delete(f"/api/payments/{payment['id']}").json()
    assert ledger["payments"][0]["voided"] is True
    assert ledger["received_cny_cents"] == 0

    with client.app.state.db.session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM payments").fetchone()[0] == 1


def test_upload_same_file_is_deduplicated(
    client: TestClient, upload_doc, sample_docx: Path
) -> None:
    job = make_job(client)
    first = upload_doc(job["id"], sample_docx).json()
    second = upload_doc(job["id"], sample_docx).json()
    assert first["duplicate"] is False
    assert second["duplicate"] is True
    assert second["document"]["id"] == first["document"]["id"]

    detail = client.get(f"/api/jobs/{job['id']}").json()
    assert len(detail["documents"]) == 1


def test_document_can_be_deleted(client: TestClient, upload_doc, sample_docx: Path) -> None:
    job = make_job(client)
    document = upload_doc(job["id"], sample_docx).json()["document"]
    path = client.app.state.settings.root / document["rel_path"]
    assert path.exists()

    response = client.delete(f"/api/documents/{document['id']}")
    assert response.status_code == 204
    assert not path.exists()
    with client.app.state.db.session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM segments").fetchone()[0] == 0
    assert client.get(f"/api/jobs/{job['id']}").json()["documents"] == []
