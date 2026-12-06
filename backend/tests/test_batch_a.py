from __future__ import annotations

import io
import re
import zipfile
from email.message import EmailMessage
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from fastapi.testclient import TestClient

from app.documents import docx as docx_io
from tests.test_translate import FakeGateway, use_gateway


def make_revision_docx(path: Path) -> Path:
    document = Document()
    paragraph = document.add_paragraph()
    paragraph.add_run("KEEP ")

    inserted = OxmlElement("w:ins")
    inserted.set(qn("w:id"), "1")
    inserted.set(qn("w:author"), "tester")
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "ADDED "
    run.append(text)
    inserted.append(run)
    paragraph._p.append(inserted)

    deleted = OxmlElement("w:del")
    deleted.set(qn("w:id"), "2")
    deleted.set(qn("w:author"), "tester")
    del_run = OxmlElement("w:r")
    del_text = OxmlElement("w:delText")
    del_text.text = "GONE"
    del_run.append(del_text)
    deleted.append(del_run)
    paragraph._p.append(deleted)

    document.save(path)
    return path


def test_revisions_are_accepted_on_parse(tmp_path: Path) -> None:
    parsed = docx_io.parse(make_revision_docx(tmp_path / "rev.docx"))
    assert parsed.blocks[0].text.strip() == "KEEP ADDED"
    assert any("接受全部修订" in flag for flag in parsed.flags)


def test_revisions_are_accepted_on_export(tmp_path: Path) -> None:
    source = make_revision_docx(tmp_path / "rev.docx")
    destination = tmp_path / "out" / "rev_译文.docx"
    report = docx_io.apply(source, destination, {"body/p[0]": "保留 追加"})
    assert report.rewritten == 1

    with zipfile.ZipFile(destination) as archive:
        xml = archive.read("word/document.xml").decode("utf-8")
    assert "<w:ins" not in xml
    assert "<w:del" not in xml
    assert "保留 追加" in xml


def test_replace_with_backslash_is_literal(
    client: TestClient, upload_doc, sample_docx: Path
) -> None:
    job = client.post("/api/jobs", json={"title": "替换"}).json()
    document = upload_doc(job["id"], sample_docx).json()["document"]
    segments = client.get(f"/api/documents/{document['id']}/segments").json()
    target = segments[2]
    client.patch(f"/api/segments/{target['id']}", json={"target_text": "本协议测试"})

    response = client.post(
        f"/api/documents/{document['id']}/replace",
        json={"find": "本", "replace": "\\1", "dry_run": False},
    )
    assert response.status_code == 200, response.text
    assert response.json()["count"] == 1

    refreshed = client.get(f"/api/documents/{document['id']}/segments").json()
    assert refreshed[2]["target_text"] == "\\1协议测试"


def test_export_never_overwrites_previous_file(
    client: TestClient, upload_doc, sample_docx: Path
) -> None:
    job = client.post("/api/jobs", json={"title": "导出"}).json()
    document = upload_doc(job["id"], sample_docx).json()["document"]
    segments = client.get(f"/api/documents/{document['id']}/segments").json()
    client.patch(f"/api/segments/{segments[2]['id']}", json={"target_text": "译文"})

    first = client.post(f"/api/documents/{document['id']}/export?force=true").json()
    second = client.post(f"/api/documents/{document['id']}/export?force=true").json()
    assert first["rel_path"] != second["rel_path"]
    assert re.search(r"_译文-\d{8}-\d{6}", first["rel_path"])
    assert re.search(r"_译文-\d{8}-\d{6}(-\d+)?\.docx$", second["rel_path"])


def test_job_languages_roundtrip(client: TestClient) -> None:
    job = client.post(
        "/api/jobs",
        json={"title": "中译英", "source_lang": "zh", "target_lang": "en"},
    ).json()
    detail = client.get(f"/api/jobs/{job['id']}").json()
    assert detail["source_lang"] == "zh"
    assert detail["target_lang"] == "en"


class _FakeTransport:
    def __init__(self, messages):
        self.messages = messages
        self.sent = []

    def fetch_recent(self, limit: int = 20):
        return self.messages[:limit]

    def send(self, raw: bytes, from_addr: str, to_addr: str) -> None:
        self.sent.append((raw, from_addr, to_addr))

    def test(self) -> str:
        return "连上了"


def _mail_bytes() -> bytes:
    document = Document()
    document.add_paragraph("Payment due within 30 days.")
    buffer = io.BytesIO()
    document.save(buffer)

    message = EmailMessage()
    message["From"] = "Client <client@example.com>"
    message["To"] = "me@example.com"
    message["Subject"] = "中译英请求"
    message["Message-ID"] = "<lang-1@example.com>"
    message["Date"] = "Mon, 07 Dec 2026 10:00:00 +0800"
    message.set_content("请把附件译成英文。")
    message.add_attachment(
        buffer.getvalue(),
        maintype="application",
        subtype="vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename="request.docx",
    )
    return message.as_bytes()


def test_mail_job_uses_account_language_pair(client: TestClient) -> None:
    client.put(
        "/api/mail/account",
        json={
            "email": "me@example.com",
            "imap_host": "imap.qq.com",
            "smtp_host": "smtp.qq.com",
            "password": "app-password",
            "allow_senders": "client@example.com",
            "default_source_lang": "zh",
            "default_target_lang": "en",
        },
    )
    client.app.state.mail_transport_factory = lambda account: _FakeTransport(
        [("1", _mail_bytes())]
    )
    result = client.post("/api/mail/sync").json()
    assert result["created"] == 1

    job = client.get("/api/jobs").json()[0]
    assert job["source_lang"] == "zh"
    assert job["target_lang"] == "en"


def test_ai_translation_applies_and_records_revision(
    client: TestClient, upload_doc, sample_docx: Path
) -> None:
    job = client.post("/api/jobs", json={"title": "AI"}).json()
    document = upload_doc(job["id"], sample_docx).json()["document"]
    segments = client.get(f"/api/documents/{document['id']}/segments").json()
    use_gateway(client, FakeGateway("AI 译文"))

    response = client.post(f"/api/segments/{segments[2]['id']}/translate")
    assert response.status_code == 200, response.text

    refreshed = client.get(f"/api/documents/{document['id']}/segments").json()
    assert refreshed[2]["target_text"] == "AI 译文"
    assert refreshed[2]["ai_draft_text"] == "AI 译文"

    with client.app.state.db.session() as conn:
        rows = conn.execute(
            "SELECT origin, text FROM segment_revisions WHERE segment_id = ?",
            (segments[2]["id"],),
        ).fetchall()
    assert any(row["origin"] == "ai" and row["text"] == "AI 译文" for row in rows)
