from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient


def test_activity_feed_aggregates_jobs_imports_and_exports(
    client: TestClient, sample_docx: Path, upload_doc
) -> None:
    job = client.post("/api/jobs", json={"title": "活动流任务", "client_name": "张三"}).json()
    document = upload_doc(job["id"], sample_docx).json()["document"]
    segment = client.get(f"/api/documents/{document['id']}/segments").json()[0]
    client.patch(f"/api/segments/{segment['id']}", json={"target_text": "活动流译文"})
    exported = client.post(f"/api/documents/{document['id']}/export?force=true")
    assert exported.status_code == 200, exported.text

    response = client.get("/api/activity", params={"limit": 20})
    assert response.status_code == 200, response.text
    data = response.json()
    kinds = [item["kind"] for item in data["items"]]
    assert "job_created" in kinds
    assert "import" in kinds
    assert "export" in kinds
    assert all(item["job_id"] == job["id"] for item in data["items"])

    imported = next(item for item in data["items"] if item["kind"] == "import")
    assert "sample.docx" in imported["detail"]
    exported_item = next(item for item in data["items"] if item["kind"] == "export")
    assert "导出" in exported_item["detail"]


def test_activity_feed_paginates_by_created_at(
    client: TestClient, sample_docx: Path, upload_doc
) -> None:
    for index in range(3):
        job = client.post("/api/jobs", json={"title": f"分页任务 {index}"}).json()
        upload_doc(job["id"], sample_docx)

    first = client.get("/api/activity", params={"limit": 2}).json()
    assert len(first["items"]) == 2
    assert first["next_before"]

    second = client.get(
        "/api/activity", params={"limit": 2, "before": first["next_before"]}
    ).json()
    assert second["items"]
    assert {item["id"] for item in first["items"]}.isdisjoint(
        {item["id"] for item in second["items"]}
    )
