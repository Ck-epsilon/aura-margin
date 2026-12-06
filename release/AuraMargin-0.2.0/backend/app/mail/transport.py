"""IMAP 取信与 SMTP 发信的薄封装。

真实网络不可在测试里复现，所以这里只做「拿连接、取字节、发字节」，
过滤与建单逻辑全部放在 service.py，用假 transport 就能完整验证。
密码类账号用 LOGIN；Outlook 这类用 OAuth2，走 XOAUTH2 认证。
"""

from __future__ import annotations

import imaplib
import smtplib


class MailError(Exception):
    """给用户看的大白话错误。"""


def xoauth2_string(email: str, token: str) -> str:
    return f"user={email}\x01auth=Bearer {token}\x01\x01"


class ImapSmtpTransport:
    def __init__(self, account: dict, password: str = "", token_provider=None):
        self.account = account
        self.password = password or ""
        self.token_provider = token_provider

    @property
    def is_oauth(self) -> bool:
        return self.account.get("auth_kind") == "oauth2"

    @property
    def login_name(self) -> str:
        return self.account.get("username") or self.account["email"]

    def _imap_login(self, imap) -> None:
        if self.is_oauth:
            if self.token_provider is None:
                raise MailError("OAuth2 还没配置令牌来源")
            token = self.token_provider()
            auth = xoauth2_string(self.account["email"], token).encode()
            imap.authenticate("XOAUTH2", lambda _challenge: auth)
        else:
            imap.login(self.login_name, self.password)

    def _smtp_login(self, smtp) -> None:
        if self.is_oauth:
            if self.token_provider is None:
                raise MailError("OAuth2 还没配置令牌来源")
            token = self.token_provider()
            auth = xoauth2_string(self.account["email"], token)
            smtp.auth("XOAUTH2", lambda challenge=None: auth)
        else:
            smtp.login(self.login_name, self.password)

    def fetch_recent(self, limit: int = 20) -> list[tuple[str, bytes]]:
        if not self.account.get("imap_host"):
            raise MailError("还没填 IMAP 服务器")
        if not self.is_oauth and not self.password:
            raise MailError("还没填邮箱授权码")
        try:
            with imaplib.IMAP4_SSL(self.account["imap_host"], int(self.account["imap_port"])) as imap:
                self._imap_login(imap)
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

    def fetch_unseen(self, limit: int = 50) -> list[tuple[str, bytes]]:
        """只取未读邮件，按 UID 升序最多 N 封（旧的先处理）。"""
        if not self.account.get("imap_host"):
            raise MailError("还没填 IMAP 服务器")
        if not self.is_oauth and not self.password:
            raise MailError("还没填邮箱授权码")
        try:
            with imaplib.IMAP4_SSL(self.account["imap_host"], int(self.account["imap_port"])) as imap:
                self._imap_login(imap)
                imap.select(self.account.get("folder") or "INBOX")
                status, data = imap.search(None, "UNSEEN")
                if status != "OK":
                    raise MailError("邮箱拒绝了这次查询")
                indexes = (data[0] or b"").split()[:limit]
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

    def mark_seen(self, uids: list[str]) -> None:
        if not uids:
            return
        if not self.account.get("imap_host"):
            raise MailError("还没填 IMAP 服务器")
        try:
            with imaplib.IMAP4_SSL(self.account["imap_host"], int(self.account["imap_port"])) as imap:
                self._imap_login(imap)
                imap.select(self.account.get("folder") or "INBOX")
                for uid in uids:
                    imap.store(uid, "+FLAGS", r"(\Seen)")
        except imaplib.IMAP4.error as exc:
            raise MailError(f"标记已读失败：{exc}") from exc
        except OSError as exc:
            raise MailError(f"连不上 IMAP 服务器：{exc}") from exc

    def send(self, raw: bytes, from_addr: str, to_addr: str) -> None:
        if not self.account.get("smtp_host"):
            raise MailError("还没填 SMTP 服务器")
        try:
            with smtplib.SMTP_SSL(self.account["smtp_host"], int(self.account["smtp_port"])) as smtp:
                self._smtp_login(smtp)
                smtp.sendmail(from_addr, [to_addr], raw)
        except smtplib.SMTPException as exc:
            raise MailError(f"发信失败：{exc}") from exc
        except OSError as exc:
            raise MailError(f"连不上 SMTP 服务器：{exc}") from exc

    def test(self) -> str:
        if self.is_oauth and self.token_provider is None:
            raise MailError("OAuth2 还没完成授权")
        if not self.is_oauth and not self.password:
            raise MailError("还没填邮箱授权码")
        try:
            with imaplib.IMAP4_SSL(self.account["imap_host"], int(self.account["imap_port"])) as imap:
                self._imap_login(imap)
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
    from email.utils import formatdate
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
