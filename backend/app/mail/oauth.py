"""微软个人账号的 OAuth2 设备码登录。

只做 consumers（个人账号）；企业租户需要管理员同意，不在这一版范围内。
设备码流程不需要回调地址，适合本地工具；但必须先注册一个允许公共客户端的应用，
把客户端 ID 填进来。
"""

from __future__ import annotations

import httpx

AUTHORITY = "https://login.microsoftonline.com/consumers/oauth2/v2.0"
SCOPE = (
    "https://outlook.office.com/IMAP.AccessAsUser.All "
    "https://outlook.office.com/SMTP.Send "
    "offline_access openid profile"
)


class OAuthError(Exception):
    """给用户看的大白话错误。"""


class Pending(Exception):
    """用户还没在浏览器里完成授权。"""


def _post(path: str, data: dict, transport: httpx.BaseTransport | None, timeout: float = 30.0) -> httpx.Response:
    with httpx.Client(transport=transport, timeout=timeout) as client:
        return client.post(f"{AUTHORITY}/{path}", data=data)


def request_device_code(client_id: str, transport: httpx.BaseTransport | None = None) -> dict:
    if not client_id:
        raise OAuthError("还没填客户端 ID")
    response = _post("devicecode", {"client_id": client_id, "scope": SCOPE}, transport)
    try:
        data = response.json()
    except ValueError as exc:
        raise OAuthError("登录服务返回了看不懂的内容") from exc
    if response.status_code >= 400 or data.get("error"):
        raise OAuthError(data.get("error_description") or data.get("error") or "申请登录代码失败")
    return data


def poll_device_code(
    client_id: str, device_code: str, transport: httpx.BaseTransport | None = None
) -> dict:
    response = _post(
        "token",
        {
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
            "client_id": client_id,
            "device_code": device_code,
        },
        transport,
    )
    try:
        data = response.json()
    except ValueError as exc:
        raise OAuthError("登录服务返回了看不懂的内容") from exc
    if response.status_code < 400 and not data.get("error"):
        return data
    error = str(data.get("error") or "")
    if error in {"authorization_pending", "slow_down"}:
        raise Pending(error)
    raise OAuthError(data.get("error_description") or error or "登录失败")


def refresh_access_token(
    client_id: str, refresh_token: str, transport: httpx.BaseTransport | None = None
) -> dict:
    response = _post(
        "token",
        {
            "grant_type": "refresh_token",
            "client_id": client_id,
            "refresh_token": refresh_token,
            "scope": SCOPE,
        },
        transport,
    )
    try:
        data = response.json()
    except ValueError as exc:
        raise OAuthError("登录服务返回了看不懂的内容") from exc
    if response.status_code >= 400 or data.get("error"):
        raise OAuthError(data.get("error_description") or data.get("error") or "刷新令牌失败")
    return data
