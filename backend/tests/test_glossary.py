from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core import qa


class Block:
    def __init__(self, anchor: str):
        self.anchor = anchor
        self.mixed_format = False
        self.blocked_reason = None
        self.kind = "paragraph"
        self.text = ""


class FakeGateway:
    model = "fake-model"

    def __init__(self):
        self.calls: list[list[dict]] = []

    def chat(self, messages, *, temperature=0.2, max_tokens=2000):
        self.calls.append(messages)
        return "译文"


def segment(anchor: str, index: int, source: str, target: str) -> dict:
    return {
        "id": index + 1,
        "anchor": anchor,
        "seq_index": index,
        "source_text": source,
        "target_text": target,
        "note": None,
    }


def test_glossary_crud(client: TestClient) -> None:
    created = client.put(
        "/api/glossary", json={"source_term": "Supplier", "target_term": "供应商"}
    ).json()
    assert created["target_term"] == "供应商"

    client.put("/api/glossary", json={"source_term": "Supplier", "target_term": "供货方"})
    terms = client.get("/api/glossary").json()
    assert len(terms) == 1
    assert terms[0]["target_term"] == "供货方"

    deleted = client.delete(f"/api/glossary/{terms[0]['id']}").json()
    assert deleted["deleted"] == terms[0]["id"]
    assert client.get("/api/glossary").json() == []


def test_glossary_check_flags_missing_term() -> None:
    segments = [segment("body/p[0]", 0, "Confidential information", "机密信息")]
    result = qa.check(
        [Block("body/p[0]")], segments, [], [{"source_term": "Confidential", "target_term": "保密"}]
    )
    assert result["summary"]["glossary"] == 1
    assert "应译为「保密」" in result["issues"][0]["message"]


def test_glossary_check_passes_when_term_present() -> None:
    segments = [segment("body/p[0]", 0, "Confidential information", "保密信息")]
    result = qa.check(
        [Block("body/p[0]")], segments, [], [{"source_term": "Confidential", "target_term": "保密"}]
    )
    assert result["summary"].get("glossary", 0) == 0


def test_replace_dry_run_then_apply(client: TestClient, upload_doc, sample_docx: Path) -> None:
    job = client.post("/api/jobs", json={"title": "替换", "client_name": "张三"}).json()
    document = upload_doc(job["id"], sample_docx).json()["document"]
    segments = client.get(f"/api/documents/{document['id']}/segments").json()
    for item in segments[:2]:
        client.patch(f"/api/segments/{item['id']}", json={"target_text": "甲方应付款"})

    preview = client.post(
        f"/api/documents/{document['id']}/replace",
        json={"find": "甲方", "replace": "乙方", "dry_run": True},
    ).json()
    assert preview["count"] == 2
    assert preview["segments"] == 2
    assert preview["matches"][0]["after"] == "乙方应付款"

    applied = client.post(
        f"/api/documents/{document['id']}/replace",
        json={"find": "甲方", "replace": "乙方", "dry_run": False},
    ).json()
    assert applied["segments"] == 2

    refreshed = client.get(f"/api/documents/{document['id']}/segments").json()
    assert all("乙方" in item["target_text"] for item in refreshed[:2])

    with client.app.state.db.session() as conn:
        origins = [
            row["origin"]
            for row in conn.execute("SELECT origin FROM segment_revisions ORDER BY id")
        ]
    assert origins.count("replace-all") == 2


def test_replace_is_case_insensitive_by_default(client: TestClient, upload_doc, sample_docx: Path) -> None:
    job = client.post("/api/jobs", json={"title": "大小写", "client_name": "张三"}).json()
    document = upload_doc(job["id"], sample_docx).json()["document"]
    segments = client.get(f"/api/documents/{document['id']}/segments").json()
    client.patch(f"/api/segments/{segments[0]['id']}", json={"target_text": "Payment due"})

    preview = client.post(
        f"/api/documents/{document['id']}/replace",
        json={"find": "payment", "replace": "付款", "dry_run": True},
    ).json()
    assert preview["count"] == 1
    assert preview["matches"][0]["after"] == "付款 due"


def test_translate_prompt_carries_glossary_and_reference(
    client: TestClient, upload_doc, sample_docx: Path
) -> None:
    client.put("/api/glossary", json={"source_term": "Agreement", "target_term": "协议"})

    with client.app.state.db.session() as conn:
        conn.execute(
            "INSERT INTO asset_batches (id, root, status, file_count, pair_count, created_at)"
            " VALUES ('bat-ref', 'x', 'done', 1, 1, '2026-01-01')"
        )
        cursor = conn.execute(
            "INSERT INTO assets (batch_id, tier, source_text, target_text, source_path,"
            " source_hash, score, created_at) VALUES ('bat-ref', 'TIER1', ?, ?, 'ref.docx', 'h1', 1, '2026-01-01')",
            ("服务协议范本", "Service Agreement template"),
        )
        conn.execute(
            "INSERT INTO assets_fts (rowid, tokens) VALUES (?, ?)",
            (cursor.lastrowid, "服务 务协 协议 service agreement template"),
        )

    job = client.post("/api/jobs", json={"title": "提示词", "client_name": "张三"}).json()
    document = upload_doc(job["id"], sample_docx).json()["document"]
    segments = client.get(f"/api/documents/{document['id']}/segments").json()
    target = next(item for item in segments if "Agreement" in item["source_text"])

    gateway = FakeGateway()
    client.app.state.llm_factory = lambda: gateway
    response = client.post(f"/api/segments/{target['id']}/translate")
    assert response.status_code == 200, response.text

    prompt = gateway.calls[0][-1]["content"]
    assert "【术语】Agreement → 协议" in prompt
    assert "【参考译法】" in prompt
    assert "服务协议范本" in prompt
