"""全链路验收：从一封来信走到款收齐，全部走公开接口。

这条测试就是「总体验收路径」的可执行版本：
收信建单 → 报价 → AI 翻译 → 交稿检查 → 导出 → 原线程回信 → 交稿 → 部分收款 → 收齐 → 应收清零。
"""

from __future__ import annotations

import re

import io
from email import message_from_bytes, policy
from email.message import EmailMessage
from pathlib import Path

from docx import Document
from fastapi.testclient import TestClient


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


class FakeGateway:
    model = "fake-model"

    def __init__(self) -> None:
        self.calls: list[list[dict]] = []

    def chat(self, messages, *, temperature=0.2, max_tokens=2000):
        self.calls.append(messages)
        content = messages[-1]["content"]
        source = content.split("【原文】")[-1].split("【下文】")[0].strip()
        return f"译文：{source}"


def build_request_mail() -> bytes:
    document = Document()
    document.add_paragraph("Payment due within 30 days.")
    buffer = io.BytesIO()
    document.save(buffer)

    message = EmailMessage()
    message["From"] = "Client <client@example.com>"
    message["To"] = "me@example.com"
    message["Subject"] = "Translation request"
    message["Message-ID"] = "<req-1@example.com>"
    message["Date"] = "Mon, 07 Dec 2026 10:00:00 +0800"
    message.set_content("Please translate the attached file.")
    message.add_attachment(
        buffer.getvalue(),
        maintype="application",
        subtype="vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename="request.docx",
    )
    return message.as_bytes()


def test_full_chain_from_mail_to_settled(client: TestClient, tmp_path: Path) -> None:
    # 1. 配好邮箱，收到一封带 docx 附件的询价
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
    transport = FakeTransport([("1", build_request_mail())])
    client.app.state.mail_transport_factory = lambda account: transport

    result = client.post("/api/mail/sync").json()
    assert result["created"] == 1

    job = client.get("/api/jobs").json()[0]
    assert job["title"] == "Translation request"
    assert job["client_name"] == "Client"
    assert client.get("/api/clients").json()[0]["name"] == "Client"

    job_detail = client.get(f"/api/jobs/{job['id']}").json()
    document = job_detail["documents"][0]
    segments = client.get(f"/api/documents/{document['id']}/segments").json()
    assert [item["source_text"] for item in segments] == ["Payment due within 30 days."]

    # 2. 报价
    quote = client.post(f"/api/jobs/{job['id']}/quotes", json={"rule_id": "default"}).json()
    assert quote["total_cents"] == 20000
    assert client.get(f"/api/clients/{job['client_id']}").json()["avg_unit_price_cents"] == 12000

    # 3. AI 翻译
    gateway = FakeGateway()
    client.app.state.llm_factory = lambda: gateway
    batch = client.post(f"/api/documents/{document['id']}/translate", json={"limit": 5}).json()
    assert batch["translated"] == 1
    assert gateway.calls

    # 4. 交稿检查：没有必须先处理的问题
    check = client.get(f"/api/documents/{document['id']}/check").json()
    assert check["blocking"] == 0
    assert check["summary"].get("untranslated", 0) == 0

    # 5. 导出
    exported = client.post(f"/api/documents/{document['id']}/export")
    assert exported.status_code == 200, exported.text
    output = Path(exported.json()["path"])
    assert output.exists()

    # 6. 在原邮件线程里回信，附上译文
    reply = client.post(
        f"/api/jobs/{job['id']}/reply",
        json={"body": "译文见附件，请查收。", "attach_output": True},
    )
    assert reply.status_code == 200, reply.text
    raw_sent = transport.sent[0][0]
    sent = message_from_bytes(raw_sent, policy=policy.default)
    assert sent["In-Reply-To"] == "<req-1@example.com>"
    assert sent["Subject"] == "Re: Translation request"
    names = [part.get_filename() for part in sent.walk() if part.get_filename()]
    assert len(names) == 1 and re.fullmatch(r"request_译文-\d{8}-\d{6}\.docx", names[0])

    # 7. 交稿，记账期
    delivered = client.post(f"/api/jobs/{job['id']}/deliver", json={"due_days": 15}).json()
    assert delivered["job"]["status"] == "DELIVERED_UNPAID"
    assert delivered["total_cny_cents"] == 20000
    assert delivered["outstanding_cny_cents"] == 20000

    receivable = client.get("/api/receivables").json()
    assert len(receivable) == 1
    assert receivable[0]["job_id"] == job["id"]

    # 8. 收一半
    partial = client.post(
        f"/api/jobs/{job['id']}/payments", json={"amount_cents": 8000, "method": "微信"}
    ).json()
    assert partial["payment_status"] == "PARTIAL"
    assert partial["outstanding_cny_cents"] == 12000
    assert partial["job"]["status"] == "DELIVERED_UNPAID"

    # 9. 收齐，状态转已平账
    settled = client.post(
        f"/api/jobs/{job['id']}/payments", json={"amount_cents": 12000, "method": "银行转账"}
    ).json()
    assert settled["payment_status"] == "PAID"
    assert settled["outstanding_cny_cents"] == 0
    assert settled["job"]["status"] == "SETTLED"

    # 10. 应收清零
    assert client.get("/api/receivables").json() == []
