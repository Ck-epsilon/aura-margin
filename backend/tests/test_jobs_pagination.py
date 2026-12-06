from __future__ import annotations

from fastapi.testclient import TestClient


def test_jobs_pagination(client: TestClient) -> None:
    for index in range(5):
        client.post("/api/jobs", json={"title": f"分页任务 {index}"})

    first = client.get("/api/jobs?limit=2").json()
    assert len(first) == 2

    second = client.get("/api/jobs?limit=2&offset=2").json()
    assert len(second) == 2
    assert {row["id"] for row in first}.isdisjoint({row["id"] for row in second})

    third = client.get("/api/jobs?limit=2&offset=4").json()
    assert len(third) == 1
