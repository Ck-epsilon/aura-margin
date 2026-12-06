from __future__ import annotations

import io
from email.message import EmailMessage

from docx import Document
from fastapi.testclient import TestClient

from app.mail.poller import poll_once
from app.store.preferences import read_mail_error


def docx_bytes() -> bytes:
    document = Document()
    document.add_paragraph("Attached body")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def raw_mail(subject: str, sender: str, body: str, *, with_attachment: bool = True) -> bytes:
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = sender
    message["To"] = "me@example.com"
    message["Message-ID"] = f"<{subject}@example.com>"
    message.set_content(body)
    if with_attachment:
        message.add_attachment(
            docx_bytes(),
            maintype="application",
            subtype="vnd.openxmlformats-officedocument.wordprocessingml.document",
            filename="job.docx",
        )
    return message.as_bytes()


class UnseenTransport:
    def __init__(self, messages):
        self.messages = messages
        self.marked: list[str] = []

    def fetch_unseen(self, limit: int = 50):
        return self.messages

    def mark_seen(self, uids):
        self.marked.extend(uids)


class FailingTransport:
    def fetch_unseen(self, limit: int = 50):
        raise RuntimeError("imap 登录失败：认证被拒")


def configure_account(
    client: TestClient, allow: str = "a@b.com,c@d.com", keywords: str = ""
) -> None:
    response = client.put(
        "/api/mail/account",
        json={
            "email": "me@example.com",
            "provider": "custom",
            "imap_host": "imap.example.com",
            "imap_port": 993,
            "smtp_host": "smtp.example.com",
            "smtp_port": 465,
            "password": "secret",
            "allow_senders": allow,
            "keywords": keywords,
        },
    )
    assert response.status_code == 200, response.text


def test_match_rules_need_whitelist_or_keywords(client: TestClient) -> None:
    empty = client.put(
        "/api/mail/account",
        json={"email": "me@example.com", "imap_host": "imap.example.com"},
    )
    assert empty.status_code == 400
    assert "至少配一个" in empty.json()["detail"]

    bad = client.put(
        "/api/mail/account",
        json={
            "email": "me@example.com",
            "imap_host": "imap.example.com",
            "allow_senders": "京东, alias@example.com",
        },
    )
    assert bad.status_code == 400
    assert "邮箱地址" in bad.json()["detail"]


def test_keyword_alone_can_create_job(client: TestClient) -> None:
    configure_account(client, allow="", keywords="翻译")
    transport = UnseenTransport(
        [("11", raw_mail("Inquiry", "stranger@example.com", "请翻译附件"))]
    )
    client.app.state.mail_transport_factory = lambda account: transport

    result = client.post("/api/mail/sync").json()
    assert result["created"] == 1


def test_keyword_hit_without_attachment_is_ignored(client: TestClient) -> None:
    configure_account(client, allow="", keywords="翻译")
    transport = UnseenTransport(
        [
            (
                "12",
                raw_mail("Inquiry", "stranger@example.com", "请翻译附件", with_attachment=False),
            )
        ]
    )
    client.app.state.mail_transport_factory = lambda account: transport

    result = client.post("/api/mail/sync").json()
    assert result["created"] == 0
    assert client.get("/api/mail/messages").json()[0]["reason"] == "没有可读取的附件"


def test_sync_uses_unseen_and_marks_seen(client: TestClient) -> None:
    configure_account(client, allow="a@b.com")
    transport = UnseenTransport([("7", raw_mail("Inquiry A", "a@b.com", "请看附件"))])
    client.app.state.mail_transport_factory = lambda account: transport

    result = client.post("/api/mail/sync").json()
    assert result["mode"] == "unseen"
    assert result["created"] == 1
    assert transport.marked == ["7"]


def test_mail_without_attachment_is_ignored(client: TestClient) -> None:
    configure_account(client, allow="a@b.com")
    transport = UnseenTransport(
        [("9", raw_mail("No file", "a@b.com", "报价如下，但没有附件", with_attachment=False))]
    )
    client.app.state.mail_transport_factory = lambda account: transport

    result = client.post("/api/mail/sync").json()
    assert result["created"] == 0
    assert result["ignored"] == 1
    message = client.get("/api/mail/messages").json()[0]
    assert message["reason"] == "没有可读取的附件"


def test_sender_outside_whitelist_is_ignored(client: TestClient) -> None:
    configure_account(client, allow="a@b.com")
    transport = UnseenTransport([("10", raw_mail("From stranger", "x@y.com", "附件见上"))])
    client.app.state.mail_transport_factory = lambda account: transport

    result = client.post("/api/mail/sync").json()
    assert result["ignored"] == 1
    assert client.get("/api/mail/messages").json()[0]["reason"] == "发件人不在白名单"


def test_messages_expose_read_state_and_can_be_marked(client: TestClient) -> None:
    configure_account(client, allow="c@d.com")
    transport = UnseenTransport([("8", raw_mail("Quote B", "c@d.com", "报价如下"))])
    client.app.state.mail_transport_factory = lambda account: transport
    client.post("/api/mail/sync")

    messages = client.get("/api/mail/messages").json()
    assert messages[0]["read"] is False

    marked = client.post(f"/api/mail/messages/{messages[0]['id']}/read")
    assert marked.status_code == 200
    assert client.get("/api/mail/messages").json()[0]["read"] is True


def test_clear_read_messages_keeps_unread(client: TestClient) -> None:
    configure_account(client, allow="a@b.com")
    transport = UnseenTransport(
        [
            ("20", raw_mail("First job", "a@b.com", "第一封")),
            ("21", raw_mail("Second job", "a@b.com", "第二封")),
        ]
    )
    client.app.state.mail_transport_factory = lambda account: transport
    client.post("/api/mail/sync")

    messages = client.get("/api/mail/messages").json()
    client.post(f"/api/mail/messages/{messages[0]['id']}/read")
    cleared = client.delete("/api/mail/messages/read").json()
    assert cleared["deleted"] == 1

    remaining = client.get("/api/mail/messages").json()
    assert len(remaining) == 1
    assert remaining[0]["read"] is False


def test_poll_failure_is_recorded_and_exposed(client: TestClient) -> None:
    configure_account(client, allow="a@b.com")
    client.put("/api/settings/mail-auto", json={"enabled": True, "interval_minutes": 5})
    client.app.state.mail_transport_factory = lambda account: FailingTransport()

    try:
        poll_once(client.app)
    except RuntimeError:
        pass
    error = read_mail_error(client.app.state.db)
    assert "认证被拒" in error["message"]
    assert client.get("/api/mail/account").json()["last_error"]["message"]
