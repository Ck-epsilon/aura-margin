from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.llm.prompt import build_messages
from tests.test_translate import FakeGateway, use_gateway


def test_source_is_last_and_context_is_marked() -> None:
    messages = build_messages(
        source_text="SUPPLIER SERVICES AGREEMENT",
        before="Previous paragraph",
        after="This Supplier Services Agreement is made on 12 March 2026.",
        glossary=[("Agreement", "协议")],
    )
    user = messages[1]["content"]

    assert user.endswith("【原文】SUPPLIER SERVICES AGREEMENT")
    assert "【参考上下文·不要翻译】" in user
    assert user.index("【参考上下文·不要翻译】") < user.index("【原文】")
    # 上下文里的句子不能出现在【原文】标记之后
    after_source = user.split("【原文】", 1)[1]
    assert "This Supplier Services Agreement" not in after_source
    assert "【术语】" in user


def test_no_context_block_when_empty() -> None:
    messages = build_messages(source_text="Hello")
    user = messages[1]["content"]
    assert "【参考上下文" not in user
    assert user == "【原文】Hello"


def test_system_forbids_translating_context() -> None:
    system = build_messages(source_text="x")[0]["content"]
    assert "不要翻译" in system
    assert "只输出【原文】" in system


def test_heading_segments_do_not_get_context(
    client: TestClient, upload_doc, sample_docx: Path
) -> None:
    job = client.post("/api/jobs", json={"title": "标题上下文"}).json()
    document = upload_doc(job["id"], sample_docx).json()["document"]
    segments = client.get(f"/api/documents/{document['id']}/segments").json()

    client.put("/api/settings/translate", json={"context": 2})
    gateway = FakeGateway("译文")
    use_gateway(client, gateway)

    heading = next(item for item in segments if item["source_text"] == "服务协议 / Service Agreement")
    client.post(f"/api/segments/{heading['id']}/translate")
    assert "【参考上下文" not in gateway.calls[0][1]["content"]

    paragraph = next(item for item in segments if "付款方式" in item["source_text"])
    client.post(f"/api/segments/{paragraph['id']}/translate")
    assert "【参考上下文" in gateway.calls[1][1]["content"]
