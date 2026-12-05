from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core import qa


class Block:
    def __init__(self, anchor: str, mixed: bool = False, blocked: str | None = None):
        self.anchor = anchor
        self.mixed_format = mixed
        self.blocked_reason = blocked
        self.kind = "paragraph"
        self.text = ""


def segment(anchor: str, index: int, source: str, target: str) -> dict:
    return {
        "id": index + 1,
        "anchor": anchor,
        "seq_index": index,
        "source_text": source,
        "target_text": target,
        "note": None,
    }


def test_untranslated_is_blocking() -> None:
    result = qa.check([Block("body/p[0]")], [segment("body/p[0]", 0, "Hello", "")], [])
    assert result["summary"]["untranslated"] == 1
    assert result["blocking"] == 1
    assert result["issues"][0]["segment_id"] == 1
    assert "1 段" in result["issues"][0]["message"]


def test_untranslated_is_grouped_into_one_issue() -> None:
    segments = [segment(f"body/p[{i}]", i, "Hello", "") for i in range(5)]
    blocks = [Block(f"body/p[{i}]") for i in range(5)]
    result = qa.check(blocks, segments, [])
    assert result["summary"]["untranslated"] == 5
    assert len([issue for issue in result["issues"] if issue["kind"] == "untranslated"]) == 1
    assert "5 段" in result["issues"][0]["message"]


def test_same_as_source_is_warning() -> None:
    result = qa.check([Block("body/p[0]")], [segment("body/p[0]", 0, "Hello", "Hello")], [])
    assert result["summary"]["same_as_source"] == 1
    assert result["blocking"] == 0


def test_missing_number_is_reported() -> None:
    result = qa.check(
        [Block("body/p[0]")],
        [segment("body/p[0]", 0, "Pay EUR 4,800.00 within 30 days.", "三十天内付四千八百欧元")],
        [],
    )
    assert result["summary"]["number"] == 1
    assert "4,800" in result["issues"][0]["message"]


def test_matching_numbers_pass() -> None:
    result = qa.check(
        [Block("body/p[0]")],
        [segment("body/p[0]", 0, "Pay EUR 4,800.00 within 30 days.", "30 天内支付 EUR 4,800.00")],
        [],
    )
    assert result["summary"].get("number", 0) == 0


def test_duplicate_source_with_different_targets() -> None:
    segments = [
        segment("body/p[0]", 0, "Confidential", "保密"),
        segment("body/p[1]", 1, "Confidential", "机密"),
    ]
    result = qa.check([Block("body/p[0]"), Block("body/p[1]")], segments, [])
    assert result["summary"]["inconsistent"] == 2


def test_format_risk_and_document_flags() -> None:
    segments = [
        segment("body/p[0]", 0, "Hi", "你好"),
        segment("body/p[1]", 1, "Link", "链接"),
    ]
    blocks = [Block("body/p[0]", mixed=True), Block("body/p[1]", blocked="含超链接")]
    result = qa.check(blocks, segments, ["含脚注，暂不支持回写，脚注内容需人工处理"])
    assert result["summary"]["format"] == 2
    assert result["summary"]["document"] == 1


def test_api_check_endpoint(client: TestClient, upload_doc, sample_docx: Path) -> None:
    job = client.post("/api/jobs", json={"title": "检查", "client_name": "张三"}).json()
    document = upload_doc(job["id"], sample_docx).json()["document"]

    data = client.get(f"/api/documents/{document['id']}/check").json()
    assert data["summary"]["untranslated"] == 8
    assert data["blocking"] == 8
    assert "8 段" in data["issues"][0]["message"]

    for item in client.get(f"/api/documents/{document['id']}/segments").json():
        client.patch(f"/api/segments/{item['id']}", json={"target_text": "译文"})

    data = client.get(f"/api/documents/{document['id']}/check").json()
    assert data["summary"].get("untranslated", 0) == 0
    assert data["blocking"] == 0
