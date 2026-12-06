from __future__ import annotations

from email.message import EmailMessage

from fastapi.testclient import TestClient

from app.mail.poller import poll_once
from app.store.preferences import read_mail_error


def raw_mail(subject: str, sender: str, body: str) -> bytes:
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = sender
    message["To"] = "me@example.com"
    message["Message-ID"] = f"<{subject}@example.com>"
    message.set_content(body)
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


def configure_account(client: TestClient, allow: str = "", keywords: str = "") -> None:
    client.put(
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


def test_sync_uses_unseen_and_marks_seen(client: TestClient) -> None:
    configure_account(client)
    transport = UnseenTransport([("7", raw_mail("Inquiry A", "a@b.com", "请看附件"))])
    client.app.state.mail_transport_factory = lambda account: transport

    result = client.post("/api/mail/sync").json()
    assert result["mode"] == "unseen"
    assert result["created"] == 1
    assert transport.marked == ["7"]


def test_whitelist_requires_email_addresses(client: TestClient) -> None:
    response = client.put(
        "/api/mail/account",
        json={
            "email": "me@example.com",
            "imap_host": "imap.example.com",
            "allow_senders": "京东, alias@example.com",
        },
    )
    assert response.status_code == 400
    detail = response.json()["detail"]
    assert "邮箱地址" in detail and "京东" in detail


def test_empty_filters_create_job_for_any_mail(client: TestClient) -> None:
    """当前实现没有「这是不是翻译任务」的判断：过滤器全空时广告邮件也会建单。"""
    configure_account(client)
    transport = UnseenTransport(
        [("9", raw_mail("Weekly Newsletter", "news@example.com", "本周促销，点此退订"))]
    )
    client.app.state.mail_transport_factory = lambda account: transport

    result = client.post("/api/mail/sync").json()
    assert result["created"] == 1
    jobs = client.get("/api/jobs").json()
    assert any(job["title"] == "Weekly Newsletter" for job in jobs)


def test_messages_expose_read_state_and_can_be_marked(client: TestClient) -> None:
    configure_account(client)
    transport = UnseenTransport([("8", raw_mail("Quote B", "c@d.com", "报价如下"))])
    client.app.state.mail_transport_factory = lambda account: transport
    client.post("/api/mail/sync")

    messages = client.get("/api/mail/messages").json()
    assert messages[0]["read"] is False

    marked = client.post(f"/api/mail/messages/{messages[0]['id']}/read")
    assert marked.status_code == 200
    assert client.get("/api/mail/messages").json()[0]["read"] is True


def test_poll_failure_is_recorded_and_exposed(client: TestClient) -> None:
    configure_account(client)
    client.put("/api/settings/mail-auto", json={"enabled": True, "interval_minutes": 5})
    client.app.state.mail_transport_factory = lambda account: FailingTransport()

    try:
        poll_once(client.app)
    except RuntimeError:
        pass
    error = read_mail_error(client.app.state.db)
    assert "认证被拒" in error["message"]
    assert client.get("/api/mail/account").json()["last_error"]["message"]
