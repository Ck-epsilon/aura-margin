"""bug-hunt 探针：这些断言在当前实现下应当失败，修完后必须转绿。"""

from __future__ import annotations

import csv
import io
from pathlib import Path

from docx import Document
from fastapi.testclient import TestClient


def setup_doc(client: TestClient, tmp_path: Path, paragraphs: list[str]) -> tuple[dict, list[dict]]:
    job = client.post("/api/jobs", json={"title": "bug-hunt"}).json()
    source = tmp_path / "probe.docx"
    document = Document()
    for text in paragraphs:
        document.add_paragraph(text)
    document.save(source)
    with source.open("rb") as handle:
        doc = client.post(
            f"/api/jobs/{job['id']}/documents",
            files={
                "file": (
                    "probe.docx",
                    handle,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        ).json()["document"]
    segments = client.get(f"/api/documents/{doc['id']}/segments").json()
    return doc, segments


def test_probe_csv_formula_injection(client: TestClient) -> None:
    client.post("/api/jobs", json={"title": '=HYPERLINK("http://evil.example","点我")'})
    body = client.get("/api/ledger/export.csv").content.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(body)))
    header, *data = rows
    title_index = header.index("任务")
    cell = next(row[title_index] for row in data if "HYPERLINK" in row[title_index])
    assert not cell.startswith("="), f"CSV 公式注入未被中和：{cell[:40]}"


class SequenceGateway:
    model = "fake"

    def __init__(self, *replies: str):
        self.replies = list(replies)
        self.calls = 0

    def chat(self, messages, *, temperature=0.2, max_tokens=4000):
        self.calls += 1
        return self.replies.pop(0) if self.replies else ""


def test_probe_term_lock_repair_is_cached(client: TestClient, tmp_path: Path) -> None:
    job = client.post("/api/jobs", json={"title": "术语缓存"}).json()
    source = tmp_path / "terms.docx"
    document = Document()
    document.add_paragraph("Payment Terms apply.")
    document.save(source)
    with source.open("rb") as handle:
        doc = client.post(
            f"/api/jobs/{job['id']}/documents",
            files={
                "file": (
                    "terms.docx",
                    handle,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        ).json()["document"]
    segment = client.get(f"/api/documents/{doc['id']}/segments").json()[0]
    client.put(
        "/api/glossary",
        json={"source_term": "Payment Terms", "target_term": "付款条件"},
    )

    gateway = SequenceGateway("付款条款适用。", "付款条件适用。")
    client.app.state.llm_factory = lambda: gateway
    first = client.post(f"/api/segments/{segment['id']}/translate").json()
    assert first["term_lock"]["repaired"] is True
    assert "付款条件" in first["text"]

    second = client.post(f"/api/segments/{segment['id']}/translate").json()
    assert second["cached"] is True
    assert gateway.calls == 2, f"修复结果没进缓存，第二次又花钱：calls={gateway.calls}"


def test_probe_xlsx_formula_injection(client: TestClient, tmp_path: Path) -> None:
    from openpyxl import Workbook, load_workbook

    source = tmp_path / "formula.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet["A1"] = "Hello"
    workbook.save(source)

    job = client.post("/api/jobs", json={"title": "xlsx 公式"}).json()
    with source.open("rb") as handle:
        doc = client.post(
            f"/api/jobs/{job['id']}/documents",
            files={
                "file": (
                    "formula.xlsx",
                    handle,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        ).json()["document"]
    segment = client.get(f"/api/documents/{doc['id']}/segments").json()[0]
    client.patch(f"/api/segments/{segment['id']}", json={"target_text": "=1+1"})

    export = client.post(f"/api/documents/{doc['id']}/export?force=true")
    assert export.status_code == 200, export.text
    path = Path(export.json()["path"])
    exported = load_workbook(path)
    cell = exported.active["A1"]
    assert cell.value == "=1+1", f"译文没写进去：{cell.value!r}"
    assert cell.data_type == "s", f"译文被当成公式：data_type={cell.data_type}"
    exported.close()


def test_probe_restore_twice_does_not_collide(client: TestClient) -> None:
    from app.core.maintenance import create_backup, restore_to_folder

    settings = client.app.state.settings
    db = client.app.state.db
    backup = create_backup(db, settings)
    first = restore_to_folder(settings, backup["name"])
    second = restore_to_folder(settings, backup["name"])
    assert first["path"] != second["path"], "同秒恢复两次会撞目录"
    assert "secrets" in second["note"]


def test_probe_legacy_document_dedupe(client: TestClient, tmp_path: Path) -> None:
    """迁移前上传的文档 content_hash 为空，重复上传应当仍能识别。"""
    source = tmp_path / "legacy.docx"
    document = Document()
    document.add_paragraph("Legacy document body.")
    document.save(source)
    job = client.post("/api/jobs", json={"title": "legacy"}).json()
    content = source.read_bytes()

    first = client.post(
        f"/api/jobs/{job['id']}/documents",
        files={
            "file": (
                "legacy.docx",
                content,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    ).json()["document"]
    with client.app.state.db.session() as conn:
        conn.execute("UPDATE documents SET content_hash = '' WHERE id = ?", (first["id"],))

    second = client.post(
        f"/api/jobs/{job['id']}/documents",
        files={
            "file": (
                "legacy.docx",
                content,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    ).json()
    assert second["duplicate"] is True, "旧文档哈希为空，重复上传被当成新文件"
    assert second["document"]["id"] == first["id"]


def test_probe_quote_pdf_special_characters(client: TestClient) -> None:
    job = client.post(
        "/api/jobs", json={"title": "PDF & <测试>", "client_name": "A&B 公司"}
    ).json()
    rule_id = client.get("/api/pricing-rules").json()[0]["id"]
    client.post(
        f"/api/jobs/{job['id']}/quotes",
        json={"rule_id": rule_id, "valid_days": 7, "note": "含 & 与 <标签>"},
    )
    response = client.get(f"/api/jobs/{job['id']}/quote-pdf")
    assert response.status_code == 200, f"特殊字符让报价单生成失败：{response.text[:200]}"
    assert response.content.startswith(b"%PDF")


def test_probe_export_gate_scope(client: TestClient, tmp_path: Path) -> None:
    doc, segments = setup_doc(
        client, tmp_path, ["Payment is due within 30 days.", "Total amount 100 USD."]
    )
    client.patch(
        f"/api/segments/{segments[0]['id']}", json={"target_text": "付款应在 30 天内完成。"}
    )
    client.patch(
        f"/api/segments/{segments[1]['id']}", json={"target_text": "合计一百美元。"}
    )
    client.post(
        f"/api/documents/{doc['id']}/review",
        json={"reviewed": True, "segment_ids": [segments[0]["id"]]},
    )

    response = client.post(f"/api/documents/{doc['id']}/export?reviewed_only=true")
    assert response.status_code == 200, (
        "只导已审的导出被未审段落的保真问题拦截："
        f"{response.status_code} {response.text[:200]}"
    )


def test_probe_review_all_skips_untranslated(client: TestClient, tmp_path: Path) -> None:
    doc, segments = setup_doc(client, tmp_path, ["第一段原文内容。", "第二段原文内容。"])
    client.patch(
        f"/api/segments/{segments[0]['id']}", json={"target_text": "第一段译文。"}
    )

    data = client.post(f"/api/documents/{doc['id']}/review", json={"reviewed": True}).json()
    assert data["reviewed"] == 1, f"未译段落也被标成已审：{data}"
