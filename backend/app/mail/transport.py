"""IMAP 取信与 SMTP 发信的薄封装。

真实网络不可在测试里复现，所以这里只做「拿连接、取字节、发字节」，
过滤与建单逻辑全部放在 service.py，用假 transport 就能完整验证。
"""

from __future__ import annotations

import imaplib
import smtplib
from email.utils import formatdate


class MailError(Exception):
    """给用户看的大白话错误。"""


class ImapSmtpTransport:
    def __init__(self, account: dict, password: str):
        self.account = account
        self.password = password

    @property
    def login_name(self) -> str:
        return self.account.get("username") or self.account["email"]

    def fetch_recent(self, limit: int = 20) -> list[tuple[str, bytes]]:
        if not self.account.get("imap_host"):
            raise MailError("还没填 IMAP 服务器")
        if not self.password:
            raise MailError("还没填邮箱授权码")
        try:
            with imaplib.IMAP4_SSL(self.account["imap_host"], int(self.account["imap_port"])) as imap:
                imap.login(self.login_name, self.password)
                imap.select(self.account.get("folder") or "INBOX")
                status, data = imap.search(None, "ALL")
                if status != "OK":
                    raise MailError("邮箱拒绝了这次查询")
                indexes = (data[0] or b"").split()[-limit:]
                messages: list[tuple[str, bytes]] = []
                for index in indexes:
                    status, payload = imap.fetch(index, "(RFC822)")
                    if status != "OK" or not payload or not payload[0]:
                        continue
                    messages.append((index.decode(), payload[0][1]))
                return messages
        except imaplib.IMAP4.error as exc:
            raise MailError(f"登录或收信失败：{exc}") from exc
        except OSError as exc:
            raise MailError(f"连不上 IMAP 服务器：{exc}") from exc

    def send(self, raw: bytes, from_addr: str, to_addr: str) -> None:
        if not self.account.get("smtp_host"):
            raise MailError("还没填 SMTP 服务器")
        try:
            with smtplib.SMTP_SSL(self.account["smtp_host"], int(self.account["smtp_port"])) as smtp:
                smtp.login(self.login_name, self.password)
                smtp.sendmail(from_addr, [to_addr], raw)
        except smtplib.SMTPException as exc:
            raise MailError(f"发信失败：{exc}") from exc
        except OSError as exc:
            raise MailError(f"连不上 SMTP 服务器：{exc}") from exc

    def test(self) -> str:
        if self.account.get("auth_kind") == "oauth2":
            raise MailError("OAuth2 需要应用注册，当前版本暂未接入")
        if not self.password:
            raise MailError("还没填邮箱授权码")
        try:
            with imaplib.IMAP4_SSL(self.account["imap_host"], int(self.account["imap_port"])) as imap:
                imap.login(self.login_name, self.password)
                status, data = imap.select(self.account.get("folder") or "INBOX")
                if status != "OK":
                    raise MailError("登录成功，但打不开收件箱")
                total = data[0].decode() if data and data[0] else "?"
                return f"连上了，收件箱里有 {total} 封"
        except imaplib.IMAP4.error as exc:
            raise MailError(f"登录失败：{exc}（QQ/163 需要在邮箱设置里开启 IMAP 并用授权码）") from exc
        except OSError as exc:
            raise MailError(f"连不上 IMAP 服务器：{exc}") from exc


def build_reply(
    *,
    original,
    from_addr: str,
    body: str,
    attachments: list[tuple[str, bytes]] | None = None,
    subject: str | None = None,
) -> bytes:
    from email.message import EmailMessage
    import mimetypes

    message = EmailMessage()
    message["From"] = from_addr
    message["To"] = original.sender_email
    message["Date"] = formatdate(localtime=True)
    base_subject = subject if subject is not None else original.subject
    if base_subject.lower().startswith("re:"):
        message["Subject"] = base_subject
    else:
        message["Subject"] = f"Re: {base_subject}"
    if original.message_id:
        message["In-Reply-To"] = original.message_id
        message["References"] = original.message_id
    message.set_content(body)

    for filename, data in attachments or []:
        guessed, _ = mimetypes.guess_type(filename)
        if guessed:
            maintype, subtype = guessed.split("/", 1)
        else:
            maintype, subtype = "application", "octet-stream"
        message.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename)
    return message.as_bytes()
