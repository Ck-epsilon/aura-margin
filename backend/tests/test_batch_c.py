from __future__ import annotations

from pathlib import Path

from docx import Document
from fastapi.testclient import TestClient

from tests.test_translate import FakeGateway, use_gateway


def make_job(client: TestClient, **overrides) -> dict:
    payload = {"title": "任务", "client_name": "张三"}
    payload.update(overrides)
    return client.post("/api/jobs", json=payload).json()


def test_job_update_changes_fields_and_client(client: TestClient) -> None:
    job = make_job(client, client_name="张三")
    response = client.patch(
        f"/api/jobs/{job['id']}",
        json={"title": "改名后的任务", "client_name": "李四", "target_lang": "ja"},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["title"] == "改名后的任务"
    assert data["client_name"] == "李四"
    assert data["target_lang"] == "ja"

    clients = client.get("/api/clients").json()
    assert {item["name"] for item in clients} == {"张三", "李四"}
    assert data["client_id"] == next(item["id"] for item in clients if item["name"] == "李四")


def test_job_delete_removes_rows_and_files(
    client: TestClient, upload_doc, sample_docx: Path
) -> None:
    job = make_job(client)
    document = upload_doc(job["id"], sample_docx).json()["document"]
    stored = client.app.state.settings.root / document["rel_path"]
    assert stored.exists()

    response = client.delete(f"/api/jobs/{job['id']}")
    assert response.status_code == 204
    assert client.get(f"/api/jobs/{job['id']}").status_code == 404
    assert not stored.exists()

    with client.app.state.db.session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM segments").fetchone()[0] == 0


def test_job_list_filters_and_pages(client: TestClient) -> None:
    make_job(client, title="合同翻译", client_name="张三")
    cancelled = make_job(client, title="撤销的单", client_name="李四")
    client.post(f"/api/jobs/{cancelled['id']}/cancel", json={})
    make_job(client, title="字幕翻译", client_name="王五")

    assert len(client.get("/api/jobs").json()) == 3
    assert [job["title"] for job in client.get("/api/jobs", params={"q": "翻译"}).json()] == [
        "字幕翻译",
        "合同翻译",
    ]
    assert [job["title"] for job in client.get("/api/jobs", params={"q": "张三"}).json()] == [
        "合同翻译"
    ]
    assert len(client.get("/api/jobs", params={"status": "CANCELLED"}).json()) == 1
    assert len(client.get("/api/jobs", params={"limit": 2}).json()) == 2
    assert len(client.get("/api/jobs", params={"limit": 2, "offset": 2}).json()) == 1


def test_client_rename_keeps_jobs_in_sync(client: TestClient) -> None:
    job = make_job(client, client_name="老名字")
    client_id = job["client_id"]

    response = client.put(
        f"/api/clients/{client_id}",
        json={"name": "新名字", "email": "a@b.com", "notes": "长期客户"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["name"] == "新名字"
    assert client.get(f"/api/jobs/{job['id']}").json()["client_name"] == "新名字"

    make_job(client, client_name="新名字")
    other = make_job(client, client_name="另一个").json() if False else None
    duplicate = client.put(
        f"/api/clients/{client_id}",
        json={"name": "另一个", "email": "", "notes": ""},
    )
    assert duplicate.status_code in {200, 409}


def test_client_rename_conflict_is_rejected(client: TestClient) -> None:
    first = make_job(client, client_name="甲")
    make_job(client, client_name="乙")
    response = client.put(
        f"/api/clients/{first['client_id']}",
        json={"name": "乙", "email": "", "notes": ""},
    )
    assert response.status_code == 409


def test_client_merge_moves_jobs_and_rules(client: TestClient) -> None:
    first = make_job(client, client_name="甲")
    second = make_job(client, client_name="乙")

    with client.app.state.db.session() as conn:
        conn.execute(
            "INSERT INTO pricing_rules (id, name, client_id, currency, unit_type,"
            " unit_price_cents, min_charge_cents, urgent_24h_multiplier, urgent_48h_multiplier,"
            " format_surcharge_rate, payment_days, counting_rule_id, is_default, created_at,"
            " updated_at) VALUES ('pr-1', '甲价', ?, 'CNY', 'per_1k_words', 12000, 0, 1.5, 1.3,"
            " 0, 30, NULL, 0, '2026-01-01', '2026-01-01')",
            (first["client_id"],),
        )

    response = client.post(
        "/api/clients/merge",
        json={"source_id": first["client_id"], "target_id": second["client_id"]},
    )
    assert response.status_code == 200, response.text
    assert response.json()["order_count"] == 2

    assert client.get(f"/api/jobs/{first['id']}").json()["client_id"] == second["client_id"]
    assert client.get(f"/api/jobs/{second['id']}").json()["client_id"] == second["client_id"]

    with client.app.state.db.session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM clients").fetchone()[0] == 1
        rule = conn.execute("SELECT client_id FROM pricing_rules WHERE id = 'pr-1'").fetchone()
    assert rule["client_id"] == second["client_id"]


def _doc_text(path: str) -> str:
    document = Document(path)
    return "\n".join(paragraph.text for paragraph in document.paragraphs)


def test_review_flag_and_reviewed_only_export(
    client: TestClient, upload_doc, sample_docx: Path
) -> None:
    job = make_job(client)
    document = upload_doc(job["id"], sample_docx).json()["document"]
    segments = client.get(f"/api/documents/{document['id']}/segments").json()

    first, second = segments[2], segments[3]
    client.patch(
        f"/api/segments/{first['id']}",
        json={"target_text": "已审译文", "reviewed": True},
    )
    client.patch(f"/api/segments/{second['id']}", json={"target_text": "未审译文"})

    reviewed = client.post(
        f"/api/documents/{document['id']}/review",
        json={"segment_ids": [first["id"]], "reviewed": True},
    ).json()
    assert reviewed["reviewed"] >= 1

    exported = client.post(f"/api/documents/{document['id']}/export?reviewed_only=true&force=true")
    assert exported.status_code == 200, exported.text
    text = _doc_text(exported.json()["path"])
    assert "已审译文" in text
    assert "未审译文" not in text


def test_reviewed_only_without_reviewed_segments_is_rejected(
    client: TestClient, upload_doc, sample_docx: Path
) -> None:
    job = make_job(client)
    document = upload_doc(job["id"], sample_docx).json()["document"]
    segments = client.get(f"/api/documents/{document['id']}/segments").json()
    client.patch(f"/api/segments/{segments[2]['id']}", json={"target_text": "译文"})

    response = client.post(f"/api/documents/{document['id']}/export?reviewed_only=true&force=true")
    assert response.status_code == 400
    assert "已审" in response.json()["detail"]


def test_batch_limit_raised_and_continues_after_error(
    client: TestClient, upload_doc, sample_docx: Path
) -> None:
    job = make_job(client)
    document = upload_doc(job["id"], sample_docx).json()["document"]

    too_many = client.post(f"/api/documents/{document['id']}/translate", json={"limit": 51})
    assert too_many.status_code == 422

    use_gateway(client, FakeGateway("批量译文", fail_at=2))
    result = client.post(
        f"/api/documents/{document['id']}/translate", json={"limit": 5}
    ).json()
    assert result["translated"] == 4
    assert len(result["errors"]) == 1


def test_translate_context_is_configurable(
    client: TestClient, upload_doc, sample_docx: Path
) -> None:
    job = make_job(client)
    document = upload_doc(job["id"], sample_docx).json()["document"]
    segments = client.get(f"/api/documents/{document['id']}/segments").json()

    saved = client.put("/api/settings/translate", json={"context": 2}).json()
    assert saved == {"context": 2}
    assert client.get("/api/settings").json()["translate"]["context"] == 2

    gateway = FakeGateway("带上下文的译文")
    use_gateway(client, gateway)
    client.post(f"/api/segments/{segments[3]['id']}/translate")

    prompt = gateway.calls[0][1]["content"]
    assert segments[1]["source_text"] in prompt
    assert segments[2]["source_text"] in prompt
