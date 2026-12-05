"""邮件解析：只取建单需要的字段与附件。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from email import message_from_bytes, policy
from email.utils import parseaddr, parsedate_to_datetime

TAG_RE = re.compile(r"<[^>]+>")
REPLY_PREFIX_RE = re.compile(r"^\s*((re|fw|fwd|答复|转发)\s*[:：]\s*)+", re.IGNORECASE)


@dataclass
class Attachment:
    filename: str
    data: bytes
    content_type: str


@dataclass
class ParsedMessage:
    message_id: str
    sender_name: str
    sender_email: str
    subject: str
    received_at: str
    body: str
    attachments: list[Attachment] = field(default_factory=list)

    @property
    def clean_subject(self) -> str:
        return REPLY_PREFIX_RE.sub("", self.subject or "").strip()


def _part_text(part) -> str:
    try:
        content = part.get_content()
        return content if isinstance(content, str) else ""
    except (LookupError, UnicodeDecodeError, ValueError):
        payload = part.get_payload(decode=True) or b""
        charset = part.get_content_charset() or "utf-8"
        try:
            return payload.decode(charset, errors="replace")
        except LookupError:
            return payload.decode("utf-8", errors="replace")


def _body(message) -> str:
    if message.is_multipart():
        for part in message.walk():
            if part.get_content_type() == "text/plain" and not part.get_filename():
                text = _part_text(part).strip()
                if text:
                    return text
        for part in message.walk():
            if part.get_content_type() == "text/html" and not part.get_filename():
                return TAG_RE.sub(" ", _part_text(part)).strip()
        return ""
    return _part_text(message).strip()


def parse_message(raw: bytes) -> ParsedMessage:
    message = message_from_bytes(raw, policy=policy.default)
    name, address = parseaddr(str(message.get("From", "")))
    received = str(message.get("Date", ""))
    try:
        received = parsedate_to_datetime(received).isoformat(timespec="seconds")
    except (TypeError, ValueError):
        pass

    attachments: list[Attachment] = []
    for part in message.walk():
        filename = part.get_filename()
        if not filename:
            continue
        payload = part.get_payload(decode=True) or b""
        if payload:
            attachments.append(Attachment(filename, payload, part.get_content_type()))

    return ParsedMessage(
        message_id=str(message.get("Message-ID", "") or "").strip(),
        sender_name=name or address,
        sender_email=address.strip().lower(),
        subject=str(message.get("Subject", "") or "").strip(),
        received_at=received,
        body=_body(message),
        attachments=attachments,
    )
