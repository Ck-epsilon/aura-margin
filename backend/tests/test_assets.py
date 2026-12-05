from __future__ import annotations

from pathlib import Path

from docx import Document
from fastapi.testclient import TestClient

from app.core import assets as core


def build_corpus(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "pairs.csv").write_text(
        "原文,译文\nHello world,你好世界\nPayment due within 30 days,三十天内付款\n",
        encoding="utf-8",
    )
    (root / "terms.tmx").write_text(
        '<?xml version="1.0" encoding="UTF-8"?><tmx version="1.4"><body>'
        '<tu><tuv xml:lang="en"><seg>Force majeure</seg></tuv>'
        '<tuv xml:lang="zh"><seg>不可抗力</seg></tuv></tu></body></tmx>',
        encoding="utf-8",
    )

    glossary = Document()
    table = glossary.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "原文"
    table.cell(0, 1).text = "译文"
    table.cell(1, 0).text = "Confidential information"
    table.cell(1, 1).text = "保密信息"
    glossary.save(root / "glossary.docx")

    english = Document()
    english.add_paragraph(
        "This memorandum sets out the payment terms, delivery schedule and confidentiality "
        "obligations agreed by both parties."
    )
    english.save(root / "memo_en.docx")

    chinese = Document()
    chinese.add_paragraph("本备忘录列明双方约定的付款条件、交付安排与保密义务，供双方签署确认后执行。")
    chinese.save(root / "memo_zh.docx")

    (root / "solo.txt").write_text("这是一份没有配对的旧译稿，用来做文风参考。", encoding="utf-8")
    return root


def test_bigram_index_and_query() -> None:
    assert "违约" in core.index_text("违约责任由违约方承担")
    assert core.match_query("违约") == '"违约"'
    assert core.match_query("违约责任") == '"违约 约责 责任"'
    assert core.match_query("款") is None


def test_scan_reports_three_tiers(client: TestClient, tmp_path: Path) -> None:
    root = build_corpus(tmp_path / "legacy")
    data = client.post("/api/assets/scan", json={"path": str(root)}).json()
    stats = data["stats"]
    assert stats["files"] == 6
    assert stats["tier1"] == 4
    assert stats["tier2"] == 1
    assert stats["tier3"] == 1
    assert data["samples"]


def test_import_search_and_undo(client: TestClient, tmp_path: Path) -> None:
    root = build_corpus(tmp_path / "legacy")
    result = client.post("/api/assets/import", json={"path": str(root)}).json()
    assert result["inserted"] == 6
    assert result["skipped"] == 0

    hits = client.get("/api/assets/search", params={"q": "payment"}).json()
    assert hits
    assert any("payment" in (hit["source_text"] + hit["target_text"]).lower() for hit in hits)

    chinese_hits = client.get("/api/assets/search", params={"q": "保密"}).json()
    assert chinese_hits

    batches = client.get("/api/assets/batches").json()
    assert len(batches) == 1
    assert batches[0]["asset_count"] == 6

    undone = client.delete(f"/api/assets/batches/{batches[0]['id']}").json()
    assert undone["removed"] == 6
    assert client.get("/api/assets/search", params={"q": "payment"}).json() == []


def test_second_import_skips_duplicates(client: TestClient, tmp_path: Path) -> None:
    root = build_corpus(tmp_path / "legacy")
    first = client.post("/api/assets/import", json={"path": str(root)}).json()
    second = client.post("/api/assets/import", json={"path": str(root)}).json()
    assert second["inserted"] == 0
    assert second["skipped"] == first["inserted"]


def test_bad_path_is_rejected(client: TestClient, tmp_path: Path) -> None:
    response = client.post("/api/assets/scan", json={"path": str(tmp_path / "missing")})
    assert response.status_code == 400
