from __future__ import annotations

import re

import io
from email import message_from_bytes, policy
from email.message import EmailMessage
from pathlib import Path

from docx import Document
from fastapi.testclient import TestClient


class FakeTransport:
    def __init__(self, messages: list[tuple[str, bytes]] | None = None):
        self.messages = messages or []
        self.sent: list[tuple[bytes, str, str]] = []

    def fetch_recent(self, limit: int = 20):
        return self.messages[:limit]

    def send(self, raw: bytes, from_addr: str, to_addr: str) -> None:
        self.sent.append((raw, from_addr, to_addr))

    def test(self) -> str:
        return "连上了，收件箱里有 1 封"


def docx_bytes() -> bytes:
    document = Document()
    document.add_paragraph("Hello from attachment")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def build_mail(
    *,
    sender: str = "client@example.com",
    name: str = "王五",
    subject: str = "Translation request",
    attachment: bool = True,
) -> bytes:
    message = EmailMessage()
    message["From"] = f"{name} <{sender}>"
    message["To"] = "me@example.com"
    message["Subject"] = subject
    message["Message-ID"] = f"<{subject.replace(' ', '-')}@example.com>"
    message["Date"] = "Mon, 07 Dec 2026 10:00:00 +0800"
    message.set_content("Please translate the attached file.")
    if attachment:
        message.add_attachment(
            docx_bytes(),
            maintype="application",
            subtype="vnd.openxmlformats-officedocument.wordprocessingml.document",
            filename="request.docx",
        )
    return message.as_bytes()


def configure(client: TestClient, **overrides):
    payload = {
        "email": "me@example.com",
        "provider": "qq",
        "imap_host": "imap.qq.com",
        "smtp_host": "smtp.qq.com",
        "password": "app-password",
        "allow_senders": "client@example.com",
        "keywords": "",
    }
    payload.update(overrides)
    return client.put("/api/mail/account", json=payload)


def use_transport(client: TestClient, transport) -> None:
    client.app.state.mail_transport_factory = lambda account: transport


def test_account_secret_is_masked(client: TestClient) -> None:
    response = configure(client)
    assert response.status_code == 200, response.text
    view = response.json()
    assert view["has_password"] is True
    assert "app-password" not in str(view)
    assert "app-password" not in str(client.get("/api/settings").json())

    secrets_file = Path(client.app.state.settings.root) / "secrets" / "credentials.json"
    assert "app-password" in secrets_file.read_text(encoding="utf-8")


def test_sync_creates_job_with_attachment(client: TestClient) -> None:
    configure(client)
    use_transport(client, FakeTransport([("1", build_mail())]))

    result = client.post("/api/mail/sync").json()
    assert result == {"fetched": 1, "created": 1, "ignored": 0, "skipped": 0, "mode": "recent"}

    jobs = client.get("/api/jobs").json()
    assert len(jobs) == 1
    assert jobs[0]["title"] == "Translation request"
    assert jobs[0]["client_name"] == "王五"

    detail = client.get(f"/api/jobs/{jobs[0]['id']}").json()
    assert len(detail["documents"]) == 1
    segments = client.get(f"/api/documents/{detail['documents'][0]['id']}/segments").json()
    assert len(segments) == 1
    assert segments[0]["source_text"] == "Hello from attachment"


def test_sync_is_idempotent(client: TestClient) -> None:
    configure(client)
    transport = FakeTransport([("1", build_mail())])
    use_transport(client, transport)

    client.post("/api/mail/sync")
    second = client.post("/api/mail/sync").json()
    assert second["created"] == 0
    assert second["skipped"] == 1


def test_filter_blocks_sender(client: TestClient) -> None:
    configure(client, allow_senders="boss@example.com")
    use_transport(client, FakeTransport([("1", build_mail(sender="spam@example.com"))]))

    result = client.post("/api/mail/sync").json()
    assert result["created"] == 0
    assert result["ignored"] == 1
    assert client.get("/api/jobs").json() == []

    messages = client.get("/api/mail/messages").json()
    assert messages[0]["status"] == "ignored"
    assert messages[0]["reason"] == "发件人不在白名单"


def test_reply_threads_to_original(client: TestClient) -> None:
    configure(client)
    transport = FakeTransport([("1", build_mail())])
    use_transport(client, transport)
    client.post("/api/mail/sync")
    job_id = client.get("/api/jobs").json()[0]["id"]

    response = client.post(
        f"/api/jobs/{job_id}/reply",
        json={"body": "收到，明天给您初稿。", "attach_output": False},
    )
    assert response.status_code == 200, response.text
    assert response.json()["to"] == "client@example.com"

    raw, from_addr, to_addr = transport.sent[0]
    assert from_addr == "me@example.com"
    assert to_addr == "client@example.com"

    sent = message_from_bytes(raw, policy=policy.default)
    assert sent["Subject"] == "Re: Translation request"
    assert sent["In-Reply-To"] == "<Translation-request@example.com>"
    assert sent["References"] == "<Translation-request@example.com>"
    assert "明天" in sent.get_content()


def test_reply_attaches_export(client: TestClient) -> None:
    configure(client)
    use_transport(client, FakeTransport([("1", build_mail())]))
    client.post("/api/mail/sync")
    job = client.get("/api/jobs").json()[0]
    document = client.get(f"/api/jobs/{job['id']}").json()["documents"][0]

    for segment in client.get(f"/api/documents/{document['id']}/segments").json():
        client.patch(f"/api/segments/{segment['id']}", json={"target_text": "附件译文"})
    client.post(f"/api/documents/{document['id']}/export?force=true")

    transport = client.app.state.mail_transport_factory(None)
    response = client.post(
        f"/api/jobs/{job['id']}/reply",
        json={"body": "译文见附件。", "attach_output": True},
    )
    assert response.status_code == 200, response.text
    attachments = response.json()["attachments"]
    assert len(attachments) == 1
    assert re.fullmatch(r"request_译文-\d{8}-\d{6}\.docx", attachments[0])

    raw = transport.sent[0][0]
    sent = message_from_bytes(raw, policy=policy.default)
    names = [part.get_filename() for part in sent.walk() if part.get_filename()]
    assert len(names) == 1
    assert re.fullmatch(r"request_译文-\d{8}-\d{6}\.docx", names[0])


def test_reply_requires_mail_origin(client: TestClient) -> None:
    job = client.post("/api/jobs", json={"title": "手工任务"}).json()
    response = client.post(f"/api/jobs/{job['id']}/reply", json={"body": "你好"})
    assert response.status_code == 400
