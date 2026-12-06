from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from app.core import license as license_core

KEY = Ed25519PrivateKey.generate()


@pytest.fixture(autouse=True)
def _public_key(monkeypatch: pytest.MonkeyPatch) -> None:
    public = KEY.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    monkeypatch.setenv("AURA_LICENSE_PUBLIC_KEY", public.hex())


def _sign(payload: dict) -> str:
    signature = KEY.sign(license_core.canonical(payload)).hex()
    return json.dumps({"payload": payload, "signature": signature}, ensure_ascii=False)


def _payload(days: int = 30, *, plan: str = "yearly", machine: str = "", perpetual: bool = False) -> dict:
    now = datetime.now(timezone.utc)
    return {
        "v": 1,
        "license_id": f"lic_test_{days}",
        "plan": plan,
        "issued_at": now.isoformat(),
        "expires_at": None if perpetual else (now + timedelta(days=days)).isoformat(),
        "perpetual": perpetual,
        "seats": 1,
        "machine": machine,
        "features": ["pro"],
        "customer": "测试",
    }


def test_activate_valid_license(client: TestClient) -> None:
    response = client.post("/api/license/activate", json={"token": _sign(_payload(30))})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["state"] == "active"
    assert body["plan"] == "yearly"
    assert body["days_left"] >= 29

    status = client.get("/api/license").json()
    assert status["state"] == "active"


def test_expiring_and_expired_states(client: TestClient) -> None:
    response = client.post("/api/license/activate", json={"token": _sign(_payload(2))})
    assert response.status_code == 200
    assert response.json()["state"] == "expiring"
    assert response.json()["days_left"] <= 3

    response = client.post("/api/license/activate", json={"token": _sign(_payload(-1))})
    assert response.status_code == 200
    assert response.json()["state"] == "expired"


def test_perpetual_license_and_auto_renew(client: TestClient) -> None:
    token = _sign(_payload(0, plan="perpetual", perpetual=True))
    activated = client.post("/api/license/activate", json={"token": token}).json()
    assert activated["state"] == "perpetual"
    assert activated["perpetual"] is True

    toggled = client.post("/api/license/auto-renew", json={"enabled": True})
    assert toggled.status_code == 200
    assert toggled.json()["auto_renew"] is True
    assert client.get("/api/license").json()["auto_renew"] is True


def test_tampered_signature_is_rejected(client: TestClient) -> None:
    signed = json.loads(_sign(_payload(30)))
    signed["payload"]["plan"] = "perpetual"
    response = client.post(
        "/api/license/activate",
        json={"token": json.dumps(signed, ensure_ascii=False)},
    )
    assert response.status_code == 400
    assert response.json()["detail"]["reason"] == "bad_signature"


def test_machine_binding_mismatch_is_rejected(client: TestClient) -> None:
    token = _sign(_payload(30, machine="another-machine"))
    response = client.post("/api/license/activate", json={"token": token})
    assert response.status_code == 400
    assert response.json()["detail"]["reason"] == "machine_mismatch"


def test_missing_license_state(client: TestClient) -> None:
    status = client.get("/api/license").json()
    assert status["state"] == "missing"
    assert status["days_left"] is None
