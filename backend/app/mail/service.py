"""收信建单。过滤规则与建单逻辑在这里，transport 只负责取字节。"""

from __future__ import annotations

from pathlib import Path

from app.core.clients import ensure_client
from app.core.ingest import IngestError, ingest_document
from app.core.util import new_id, now_iso
from app.documents import INGEST_SUFFIXES
from app.mail.parse import ParsedMessage, parse_message
from app.store.db import Database


def passes_filter(account: dict, parsed: ParsedMessage) -> tuple[bool, str]:
    """白名单与关键词是「或」关系：命中任一即可；两者都没配则不建单。"""
    allow = [
        item.strip().lower()
        for item in (account.get("allow_senders") or "").split(",")
        if item.strip()
    ]
    keywords = [
        item.strip().lower()
        for item in (account.get("keywords") or "").split(",")
        if item.strip()
    ]
    if not allow and not keywords:
        return False, "没配置白名单或关键词"

    sender_hit = bool(allow) and parsed.sender_email in allow
    keyword_hit = False
    if keywords:
        haystack = f"{parsed.subject}\n{parsed.body}".lower()
        keyword_hit = any(keyword in haystack for keyword in keywords)

    if sender_hit or keyword_hit:
        return True, ""
    if allow and keywords:
        return False, "发件人不在白名单，也没命中关键词"
    if allow:
        return False, "发件人不在白名单"
    return False, "没命中关键词"


def has_supported_attachment(parsed: ParsedMessage) -> bool:
    return any(
        Path(attachment.filename).suffix.lower() in INGEST_SUFFIXES
        for attachment in parsed.attachments
    )


def create_job_from_message(db: Database, settings, parsed: ParsedMessage, account: dict) -> str:
    job_id = new_id("job")
    title = (parsed.clean_subject or "(无主题)")[:200]
    client_name = parsed.sender_name or parsed.sender_email
    client_id = ensure_client(db, client_name)
    source_lang = account.get("default_source_lang") or "en"
    target_lang = account.get("default_target_lang") or "zh"
    now = now_iso()
    with db.session() as conn:
        conn.execute(
            "INSERT INTO jobs (id, title, client_name, client_id, status, source_lang, target_lang,"
            " created_at, updated_at) VALUES (?, ?, ?, ?, 'NEW_INQUIRY', ?, ?, ?, ?)",
            (job_id, title, client_name, client_id, source_lang, target_lang, now, now),
        )
    for attachment in parsed.attachments:
        suffix = Path(attachment.filename).suffix.lower()
        if suffix not in INGEST_SUFFIXES:
            continue
        try:
            ingest_document(db, settings, job_id, attachment.filename, attachment.data)
        except IngestError:
            continue
    return job_id


def sync_inbox(db: Database, settings, transport, account: dict, limit: int = 20) -> dict:
    """优先只处理未读邮件；旧 transport 没有 fetch_unseen 时退回最近 N 封。"""
    unseen = hasattr(transport, "fetch_unseen")
    messages = transport.fetch_unseen(limit=limit) if unseen else transport.fetch_recent(limit=limit)
    created = 0
    ignored = 0
    skipped = 0
    processed_uids: list[str] = []

    for uid, raw in messages:
        parsed = parse_message(raw)
        if not parsed.message_id:
            parsed.message_id = f"uid:{uid}"

        with db.session() as conn:
            exists = conn.execute(
                "SELECT 1 FROM mail_messages WHERE account_id = ? AND message_id = ?",
                (account["id"], parsed.message_id),
            ).fetchone()
        if exists:
            skipped += 1
            processed_uids.append(uid)  # 已处理过的也标已读，避免每轮重复下载
            continue

        accepted, reason = passes_filter(account, parsed)
        if accepted and not has_supported_attachment(parsed):
            accepted, reason = False, "没有可读取的附件"
        job_id = None
        if accepted:
            job_id = create_job_from_message(db, settings, parsed, account)
            created += 1
        else:
            ignored += 1

        with db.session() as conn:
            conn.execute(
                "INSERT INTO mail_messages (id, account_id, message_id, uid, sender, subject,"
                " received_at, status, job_id, reason, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    new_id("msg"),
                    account["id"],
                    parsed.message_id,
                    uid,
                    parsed.sender_email,
                    parsed.subject[:300],
                    parsed.received_at,
                    "job_created" if accepted else "ignored",
                    job_id,
                    reason,
                    now_iso(),
                ),
            )
        processed_uids.append(uid)

    if unseen and processed_uids and hasattr(transport, "mark_seen"):
        transport.mark_seen(processed_uids)

    return {
        "fetched": len(messages),
        "created": created,
        "ignored": ignored,
        "skipped": skipped,
        "mode": "unseen" if unseen else "recent",
    }
