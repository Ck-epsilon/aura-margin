"""邮箱账户、收信、回信。"""

from __future__ import annotations

from types import SimpleNamespace

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.core.util import new_id, now_iso
from app.mail.oauth import OAuthError, Pending, poll_device_code, request_device_code
from app.mail.service import sync_inbox
from app.mail.tokens import store_tokens
from app.mail.transport import ImapSmtpTransport, MailError, build_reply
from app.store.db import Database
from app.store.preferences import read_mail_error, write_mail_error
from app.store.secrets import Secrets

router = APIRouter()


class AccountUpdate(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    provider: str = Field(default="custom", max_length=20)
    auth_kind: str = Field(default="password", max_length=20)
    imap_host: str = Field(default="", max_length=200)
    imap_port: int = Field(default=993, ge=1, le=65535)
    smtp_host: str = Field(default="", max_length=200)
    smtp_port: int = Field(default=465, ge=1, le=65535)
    username: str = Field(default="", max_length=200)
    folder: str = Field(default="INBOX", max_length=100)
    allow_senders: str = Field(default="", max_length=1000)
    keywords: str = Field(default="", max_length=1000)
    client_id: str = Field(default="", max_length=200)
    default_source_lang: str = Field(default="en", max_length=16)
    default_target_lang: str = Field(default="zh", max_length=16)
    password: str | None = Field(default=None, max_length=200)


class OAuthStart(BaseModel):
    client_id: str = Field(min_length=1, max_length=200)


class OAuthPoll(BaseModel):
    client_id: str = Field(min_length=1, max_length=200)
    device_code: str = Field(min_length=1, max_length=4000)


class ReplyRequest(BaseModel):
    body: str = Field(min_length=1, max_length=20000)
    subject: str | None = Field(default=None, max_length=300)
    attach_output: bool = True


def _secret_key(account_id: str) -> str:
    return f"mail_password:{account_id}"


def _account(db: Database) -> dict | None:
    with db.session() as conn:
        row = conn.execute("SELECT * FROM mail_accounts ORDER BY created_at LIMIT 1").fetchone()
    return dict(row) if row else None


def _view(account: dict | None, secrets: Secrets, db: Database) -> dict:
    if account is None:
        return {"configured": False, "last_error": read_mail_error(db)}
    return {
        "configured": True,
        "id": account["id"],
        "email": account["email"],
        "provider": account["provider"],
        "auth_kind": account["auth_kind"],
        "imap_host": account["imap_host"],
        "imap_port": account["imap_port"],
        "smtp_host": account["smtp_host"],
        "smtp_port": account["smtp_port"],
        "username": account["username"],
        "folder": account["folder"],
        "allow_senders": account["allow_senders"],
        "keywords": account["keywords"],
        "client_id": account["client_id"],
        "default_source_lang": account["default_source_lang"],
        "default_target_lang": account["default_target_lang"],
        "has_password": bool(secrets.get(_secret_key(account["id"]))),
        "has_token": bool(secrets.get(f"mail_refresh:{account['id']}")),
        "last_error": read_mail_error(db),
    }


@router.get("/mail/account")
def get_account(request: Request) -> dict:
    db: Database = request.app.state.db
    return _view(_account(db), request.app.state.secrets, db)


@router.put("/mail/account")
def save_account(payload: AccountUpdate, request: Request) -> dict:
    db: Database = request.app.state.db
    secrets: Secrets = request.app.state.secrets
    bad_senders = [
        item.strip()
        for item in payload.allow_senders.split(",")
        if item.strip() and "@" not in item
    ]
    if not payload.allow_senders.strip() and not payload.keywords.strip():
        raise HTTPException(
            status_code=400,
            detail="发件邮箱白名单与关键词至少配一个：命中任一、且带附件的邮件才建单",
        )
    if bad_senders:
        raise HTTPException(
            status_code=400,
            detail=(
                "发件人白名单要填完整邮箱地址，这几项不是邮箱："
                + "、".join(bad_senders[:5])
                + "。想按公司名或主题筛选，请填到「关键词」。"
            ),
        )
    existing = _account(db)
    account_id = existing["id"] if existing else new_id("mail")
    now = now_iso()
    with db.session() as conn:
        if existing:
            conn.execute(
                "UPDATE mail_accounts SET email = ?, provider = ?, auth_kind = ?, imap_host = ?,"
                " imap_port = ?, smtp_host = ?, smtp_port = ?, username = ?, folder = ?,"
                " allow_senders = ?, keywords = ?, client_id = ?, default_source_lang = ?,"
                " default_target_lang = ?, updated_at = ? WHERE id = ?",
                (
                    payload.email.strip(),
                    payload.provider,
                    payload.auth_kind,
                    payload.imap_host.strip(),
                    payload.imap_port,
                    payload.smtp_host.strip(),
                    payload.smtp_port,
                    payload.username.strip(),
                    payload.folder.strip() or "INBOX",
                    payload.allow_senders.strip(),
                    payload.keywords.strip(),
                    payload.client_id.strip(),
                    payload.default_source_lang,
                    payload.default_target_lang,
                    now,
                    account_id,
                ),
            )
        else:
            conn.execute(
                "INSERT INTO mail_accounts (id, email, provider, auth_kind, imap_host, imap_port,"
                " smtp_host, smtp_port, username, folder, allow_senders, keywords, client_id,"
                " default_source_lang, default_target_lang, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    account_id,
                    payload.email.strip(),
                    payload.provider,
                    payload.auth_kind,
                    payload.imap_host.strip(),
                    payload.imap_port,
                    payload.smtp_host.strip(),
                    payload.smtp_port,
                    payload.username.strip(),
                    payload.folder.strip() or "INBOX",
                    payload.allow_senders.strip(),
                    payload.keywords.strip(),
                    payload.client_id.strip(),
                    payload.default_source_lang,
                    payload.default_target_lang,
                    now,
                    now,
                ),
            )
    if payload.password is not None:
        secrets.set(_secret_key(account_id), payload.password.strip())
    return _view(_account(db), secrets, db)


def _transport(request: Request):
    account = _account(request.app.state.db)
    if account is None:
        raise HTTPException(status_code=400, detail="还没配置邮箱")
    return account, request.app.state.mail_transport_factory(account)


@router.post("/mail/oauth/start")
def oauth_start(payload: OAuthStart, request: Request) -> dict:
    db: Database = request.app.state.db
    account = _account(db)
    if account is None:
        raise HTTPException(status_code=400, detail="先把邮箱地址保存一下，再点登录")
    with db.session() as conn:
        conn.execute(
            "UPDATE mail_accounts SET auth_kind = 'oauth2', client_id = ?, updated_at = ? WHERE id = ?",
            (payload.client_id.strip(), now_iso(), account["id"]),
        )
    try:
        data = request_device_code(payload.client_id.strip())
    except OAuthError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {
        "device_code": data.get("device_code", ""),
        "user_code": data.get("user_code", ""),
        "verification_uri": data.get("verification_uri") or data.get("verification_url", ""),
        "message": data.get("message", ""),
        "interval": int(data.get("interval") or 5),
        "expires_in": int(data.get("expires_in") or 900),
    }


@router.post("/mail/oauth/poll")
def oauth_poll(payload: OAuthPoll, request: Request) -> dict:
    db: Database = request.app.state.db
    secrets: Secrets = request.app.state.secrets
    account = _account(db)
    if account is None:
        raise HTTPException(status_code=400, detail="还没配置邮箱")
    try:
        data = poll_device_code(payload.client_id.strip(), payload.device_code)
    except Pending:
        return {"ok": False, "pending": True}
    except OAuthError as exc:
        return {"ok": False, "pending": False, "message": str(exc)}
    store_tokens(secrets, account["id"], data)
    return {"ok": True}


class MailTest(BaseModel):
    email: str | None = Field(default=None, max_length=200)
    provider: str | None = Field(default=None, max_length=20)
    auth_kind: str | None = Field(default=None, max_length=20)
    imap_host: str | None = Field(default=None, max_length=200)
    imap_port: int | None = Field(default=None, ge=1, le=65535)
    smtp_host: str | None = Field(default=None, max_length=200)
    smtp_port: int | None = Field(default=None, ge=1, le=65535)
    username: str | None = Field(default=None, max_length=200)
    folder: str | None = Field(default=None, max_length=100)
    password: str | None = Field(default=None, max_length=200)
    client_id: str | None = Field(default=None, max_length=200)


@router.post("/mail/test")
def test_mail(request: Request, payload: MailTest | None = None) -> dict:
    """测试连接：可以带未保存的表单值，不必先保存。"""
    db: Database = request.app.state.db
    secrets: Secrets = request.app.state.secrets
    saved = _account(db)

    if payload is None or not (payload.email or payload.imap_host):
        _account_row, transport = _transport(request)
    else:
        base = dict(saved) if saved else {"id": "preview", "auth_kind": "password"}
        for key, value in payload.model_dump(exclude_none=True).items():
            if key != "password":
                base[key] = value
        password = payload.password or (
            secrets.get(_secret_key(base["id"])) if saved else ""
        )
        if base.get("auth_kind") == "oauth2":
            if not saved or saved["id"] != base.get("id"):
                return {"ok": False, "message": "OAuth2 账号需要先保存并完成授权，再测试"}
            transport = request.app.state.mail_transport_factory(base)
        else:
            transport = ImapSmtpTransport(base, password)

    try:
        message = transport.test()
    except MailError as exc:
        return {"ok": False, "message": str(exc)}
    return {"ok": True, "message": message}


@router.post("/mail/sync")
def sync_mail(request: Request) -> dict:
    db: Database = request.app.state.db
    settings = request.app.state.settings
    account, transport = _transport(request)
    try:
        result = sync_inbox(db, settings, transport, account, limit=50)
    except MailError as exc:
        write_mail_error(db, str(exc))
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    write_mail_error(db, "")
    return result


@router.get("/mail/messages")
def list_messages(request: Request, limit: int = 30) -> list[dict]:
    db: Database = request.app.state.db
    limit = max(1, min(limit, 100))
    with db.session() as conn:
        rows = conn.execute(
            "SELECT * FROM mail_messages ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return [{**dict(row), "read": bool(row["read_at"])} for row in rows]


@router.delete("/mail/messages/read")
def clear_read_messages(request: Request) -> dict:
    """只删除 Margin 里已读的收信记录，不动邮箱里的邮件。"""
    db: Database = request.app.state.db
    with db.session() as conn:
        cursor = conn.execute("DELETE FROM mail_messages WHERE read_at <> ''")
    return {"deleted": cursor.rowcount}


@router.post("/mail/messages/{message_id}/read")
def mark_message_read(message_id: str, request: Request) -> dict:
    db: Database = request.app.state.db
    with db.session() as conn:
        row = conn.execute(
            "SELECT id, read_at FROM mail_messages WHERE id = ?", (message_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="找不到这封邮件")
        if not row["read_at"]:
            conn.execute(
                "UPDATE mail_messages SET read_at = ? WHERE id = ?", (now_iso(), message_id)
            )
    return {"id": message_id, "read": True}


@router.post("/jobs/{job_id}/reply")
def reply_to_job(job_id: str, payload: ReplyRequest, request: Request) -> dict:
    db: Database = request.app.state.db
    settings = request.app.state.settings

    with db.session() as conn:
        job = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if job is None:
            raise HTTPException(status_code=404, detail="找不到这个任务")
        message = conn.execute(
            "SELECT * FROM mail_messages WHERE job_id = ? AND status = 'job_created'"
            " ORDER BY created_at DESC LIMIT 1",
            (job_id,),
        ).fetchone()
        document = conn.execute(
            "SELECT rel_path FROM documents WHERE job_id = ? ORDER BY created_at DESC LIMIT 1",
            (job_id,),
        ).fetchone()
    if message is None:
        raise HTTPException(status_code=400, detail="这个任务不是从邮件建的，没有原邮件可回")

    attachments: list[tuple[str, bytes]] = []
    if payload.attach_output and document:
        source = settings.root / document["rel_path"]
        output_dir = source.parent.parent / "output"
        candidates = sorted(
            output_dir.glob(f"{source.stem}_译文*{source.suffix}"),
            key=lambda item: item.stat().st_mtime,
            reverse=True,
        )
        if not candidates:
            raise HTTPException(status_code=400, detail="还没有导出译文，先导出再回信")
        output = candidates[0]
        attachments.append((output.name, output.read_bytes()))

    account, transport = _transport(request)
    original = SimpleNamespace(
        message_id=message["message_id"],
        sender_email=message["sender"],
        subject=message["subject"],
    )
    raw = build_reply(
        original=original,
        from_addr=account["email"],
        body=payload.body,
        attachments=attachments,
        subject=payload.subject,
    )
    try:
        transport.send(raw, from_addr=account["email"], to_addr=original.sender_email)
    except MailError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"sent": True, "to": original.sender_email, "attachments": [name for name, _ in attachments]}
