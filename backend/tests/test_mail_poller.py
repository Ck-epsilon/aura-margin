from __future__ import annotations

import io
from email.message import EmailMessage

from docx import Document
from fastapi.testclient import TestClient

from app.mail.poller import poll_once


class FakeTransport:
    def __init__(self, messages: list[tuple[str, bytes]]):
        self.messages = messages
        self.sent: list[tuple[bytes, str, str]] = []

    def fetch_recent(self, limit: int = 20):
        return self.messages[:limit]

    def send(self, raw: bytes, from_addr: str, to_addr: str) -> None:
        self.sent.append((raw, from_addr, to_addr))

    def test(self) -> str:
        return "连上了"


def build_mail() -> bytes:
    document = Document()
    document.add_paragraph("Payment due within 30 days.")
    buffer = io.BytesIO()
    document.save(buffer)

    message = EmailMessage()
    message["From"] = "Client <client@example.com>"
    message["To"] = "me@example.com"
    message["Subject"] = "Polling request"
    message["Message-ID"] = "<poll-1@example.com>"
    message["Date"] = "Mon, 07 Dec 2026 10:00:00 +0800"
    message.set_content("Please translate the attached file.")
    message.add_attachment(
        buffer.getvalue(),
        maintype="application",
        subtype="vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename="request.docx",
    )
    return message.as_bytes()


def configure_account(client: TestClient) -> None:
    client.put(
        "/api/mail/account",
        json={
            "email": "me@example.com",
            "provider": "qq",
            "imap_host": "imap.qq.com",
            "smtp_host": "smtp.qq.com",
            "password": "app-password",
            "allow_senders": "client@example.com",
        },
    )


def test_mail_auto_config_roundtrip(client: TestClient) -> None:
    assert client.get("/api/settings/mail-auto").json() == {
        "enabled": False,
        "interval_minutes": 5,
    }

    updated = client.put(
        "/api/settings/mail-auto", json={"enabled": True, "interval_minutes": 15}
    ).json()
    assert updated == {"enabled": True, "interval_minutes": 15}
    assert client.get("/api/settings").json()["mail_auto"]["interval_minutes"] == 15


def test_poll_once_does_nothing_when_disabled(client: TestClient) -> None:
    configure_account(client)
    client.app.state.mail_transport_factory = lambda account: FakeTransport([("1", build_mail())])
    assert poll_once(client.app) is None
    assert client.get("/api/jobs").json() == []


def test_poll_once_creates_job_when_enabled(client: TestClient) -> None:
    configure_account(client)
    client.app.state.mail_transport_factory = lambda account: FakeTransport([("1", build_mail())])
    client.put("/api/settings/mail-auto", json={"enabled": True, "interval_minutes": 5})

    result = poll_once(client.app)
    assert result["created"] == 1
    jobs = client.get("/api/jobs").json()
    assert jobs[0]["title"] == "Polling request"

    second = poll_once(client.app)
    assert second["created"] == 0
    assert second["skipped"] == 1
