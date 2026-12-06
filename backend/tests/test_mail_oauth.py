from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from app.mail import tokens
from app.mail.oauth import OAuthError, Pending, poll_device_code, refresh_access_token, request_device_code
from app.mail.transport import xoauth2_string


def test_xoauth2_string_format() -> None:
    assert xoauth2_string("a@b.com", "tok") == "user=a@b.com\x01auth=Bearer tok\x01\x01"


def test_device_code_then_token() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/devicecode"):
            return httpx.Response(
                200,
                json={
                    "device_code": "dc",
                    "user_code": "AB12",
                    "verification_uri": "https://www.microsoft.com/link",
                    "expires_in": 900,
                    "interval": 5,
                    "message": "去浏览器里输入代码",
                },
            )
        return httpx.Response(
            200, json={"access_token": "at", "refresh_token": "rt", "expires_in": 3600}
        )

    transport = httpx.MockTransport(handler)
    code = request_device_code("client-id", transport=transport)
    assert code["user_code"] == "AB12"
    assert code["interval"] == 5

    data = poll_device_code("client-id", "dc", transport=transport)
    assert data["access_token"] == "at"
    assert data["refresh_token"] == "rt"


def test_pending_is_not_an_error() -> None:
    transport = httpx.MockTransport(
        lambda request: httpx.Response(400, json={"error": "authorization_pending"})
    )
    with pytest.raises(Pending):
        poll_device_code("cid", "dc", transport=transport)


def test_expired_device_code_raises() -> None:
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            400, json={"error": "expired_token", "error_description": "代码过期了"}
        )
    )
    with pytest.raises(OAuthError, match="代码过期"):
        poll_device_code("cid", "dc", transport=transport)


def test_refresh_token_request_shape() -> None:
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = request.content.decode()
        return httpx.Response(200, json={"access_token": "new", "expires_in": 3600})

    data = refresh_access_token("cid", "rt", transport=httpx.MockTransport(handler))
    assert data["access_token"] == "new"
    assert "grant_type=refresh_token" in captured["body"]


def test_access_token_refreshes_when_expired(client: TestClient, monkeypatch) -> None:
    secrets = client.app.state.secrets
    account = {"id": "acc-1", "client_id": "cid", "auth_kind": "oauth2"}
    secrets.set("mail_access:acc-1", "old")
    secrets.set("mail_expires:acc-1", "1")
    secrets.set("mail_refresh:acc-1", "rt")

    monkeypatch.setattr(
        tokens,
        "refresh_access_token",
        lambda client_id, refresh: {"access_token": "fresh", "expires_in": 3600},
    )

    value = tokens.access_token(client.app.state.db, secrets, account)
    assert value == "fresh"
    assert secrets.get("mail_access:acc-1") == "fresh"


def test_api_oauth_flow(client: TestClient, monkeypatch) -> None:
    client.put(
        "/api/mail/account",
        json={"email": "me@outlook.com", "imap_host": "outlook.office365.com", "smtp_host": "smtp-mail.outlook.com", "keywords": "翻译"},
    )

    import app.api.mail as mail_api

    monkeypatch.setattr(
        mail_api,
        "request_device_code",
        lambda client_id: {
            "device_code": "dc",
            "user_code": "AB12",
            "verification_uri": "https://www.microsoft.com/link",
            "message": "去浏览器输入 AB12",
            "interval": 5,
            "expires_in": 900,
        },
    )
    monkeypatch.setattr(
        mail_api,
        "poll_device_code",
        lambda client_id, device_code: {
            "access_token": "at",
            "refresh_token": "rt",
            "expires_in": 3600,
        },
    )

    start = client.post("/api/mail/oauth/start", json={"client_id": "cid"}).json()
    assert start["user_code"] == "AB12"

    poll = client.post(
        "/api/mail/oauth/poll", json={"client_id": "cid", "device_code": "dc"}
    ).json()
    assert poll["ok"] is True

    view = client.get("/api/mail/account").json()
    assert view["auth_kind"] == "oauth2"
    assert view["client_id"] == "cid"
    assert view["has_token"] is True
