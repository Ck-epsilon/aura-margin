"""OAuth2 令牌的存取与自动刷新。"""

from __future__ import annotations

import time

from app.mail.oauth import OAuthError, refresh_access_token
from app.mail.transport import MailError
from app.store.db import Database
from app.store.secrets import Secrets


def _key(account_id: str, name: str) -> str:
    return f"mail_{name}:{account_id}"


def store_tokens(secrets: Secrets, account_id: str, data: dict) -> None:
    secrets.set(_key(account_id, "access"), str(data.get("access_token") or ""))
    if data.get("refresh_token"):
        secrets.set(_key(account_id, "refresh"), str(data["refresh_token"]))
    try:
        expires_in = int(data.get("expires_in") or 3600)
    except (TypeError, ValueError):
        expires_in = 3600
    secrets.set(_key(account_id, "expires"), str(int(time.time()) + expires_in))


def access_token(db: Database, secrets: Secrets, account: dict) -> str:
    account_id = account["id"]
    token = secrets.get(_key(account_id, "access"))
    try:
        expires = float(secrets.get(_key(account_id, "expires")) or 0)
    except ValueError:
        expires = 0.0
    if token and time.time() < expires - 120:
        return token

    refresh = secrets.get(_key(account_id, "refresh"))
    if not refresh:
        raise MailError("还没完成微软账号授权，点「用微软账号登录」")
    client_id = account.get("client_id") or ""
    if not client_id:
        raise MailError("缺少客户端 ID，先在设置里填写")

    try:
        data = refresh_access_token(client_id, refresh)
    except OAuthError as exc:
        raise MailError(f"刷新授权失败：{exc}") from exc
    store_tokens(secrets, account_id, data)
    return str(data["access_token"])
