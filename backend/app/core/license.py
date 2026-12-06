"""离线授权：Ed25519 签名、设备绑定、临期与时钟回拨检测。

桌面端只验签，不签发。私钥只在签发工具里，进不了安装包。
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import platform
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

DEFAULT_PUBLIC_KEY_HEX = "a7434cf40eb548261e11988d41b0b3a4277b4ae89c26daab3db3f4afb32ef00c"
PLANS = {"monthly", "quarterly", "yearly", "perpetual"}
EXPIRING_DAYS = 3


class LicenseError(Exception):
    def __init__(self, message: str, reason: str = "invalid") -> None:
        super().__init__(message)
        self.reason = reason


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise LicenseError("授权时间格式不对", "invalid_time") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def canonical(payload: dict) -> bytes:
    return json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def public_key() -> Ed25519PublicKey:
    value = os.environ.get("AURA_LICENSE_PUBLIC_KEY", "").strip() or DEFAULT_PUBLIC_KEY_HEX
    try:
        return Ed25519PublicKey.from_public_bytes(bytes.fromhex(value))
    except (ValueError, TypeError) as exc:
        raise LicenseError("授权公钥配置无效", "bad_public_key") from exc


def machine_id() -> str:
    parts = [platform.node() or "", str(uuid.getnode())]
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography"
        ) as key:
            parts.append(str(winreg.QueryValueEx(key, "MachineGuid")[0]))
    except (ImportError, OSError):
        pass
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
    return digest[:32]


def _license_path(root: Path) -> Path:
    return root / "license" / "license.json"


def _state_path(root: Path) -> Path:
    return root / "license" / "state.json"


def _read_state(root: Path) -> dict:
    path = _state_path(root)
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_state(root: Path, state: dict) -> None:
    path = _state_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def _parse_document(token: str) -> tuple[dict, bytes]:
    try:
        data = json.loads(token)
    except ValueError as exc:
        raise LicenseError("授权文件不是合法 JSON", "bad_json") from exc
    payload = data.get("payload")
    signature = data.get("signature")
    if not isinstance(payload, dict) or not isinstance(signature, str):
        raise LicenseError("授权文件缺 payload 或 signature", "bad_shape")
    try:
        raw = bytes.fromhex(signature)
    except ValueError as exc:
        raise LicenseError("签名格式不对", "bad_signature") from exc
    return payload, raw


def verify(token: str, *, machine: str | None = None) -> dict:
    payload, signature = _parse_document(token)
    try:
        public_key().verify(signature, canonical(payload))
    except InvalidSignature as exc:
        raise LicenseError("授权签名校验失败", "bad_signature") from exc
    plan = payload.get("plan")
    if plan not in PLANS:
        raise LicenseError("授权方案未知", "bad_plan")
    bound = str(payload.get("machine") or "")
    if bound and machine and bound != machine:
        raise LicenseError("授权绑定了另一台设备", "machine_mismatch")
    issued = _parse_time(payload.get("issued_at"))
    if issued and issued > _now() + timedelta(hours=24):
        raise LicenseError("授权签发时间在未来", "future_issued")
    return payload


def _days_left(expires: datetime | None) -> int | None:
    if expires is None:
        return None
    return max(0, (expires - _now()).days + (1 if (expires - _now()).seconds else 0))


def status(root: Path) -> dict:
    path = _license_path(root)
    state = _read_state(root)
    if not path.exists():
        return {
            "state": "missing",
            "plan": None,
            "expires_at": None,
            "days_left": None,
            "perpetual": False,
            "auto_renew": bool(state.get("auto_renew")),
            "license_id": None,
            "reason": "no_license",
        }
    try:
        token = path.read_text(encoding="utf-8")
        payload = verify(token, machine=machine_id())
    except (OSError, LicenseError) as exc:
        reason = getattr(exc, "reason", "read_error")
        return {
            "state": "invalid",
            "plan": None,
            "expires_at": None,
            "days_left": None,
            "perpetual": False,
            "auto_renew": bool(state.get("auto_renew")),
            "license_id": None,
            "reason": reason,
        }

    now = _now()
    last_seen = _parse_time(state.get("last_seen"))
    perpetual = bool(payload.get("perpetual")) or payload.get("plan") == "perpetual"
    expires = None if perpetual else _parse_time(payload.get("expires_at"))
    auto_renew = bool(state.get("auto_renew", payload.get("auto_renew", False)))

    if not perpetual and last_seen and now < last_seen - timedelta(hours=24):
        return {
            "state": "clock_tampered",
            "plan": payload["plan"],
            "expires_at": payload.get("expires_at"),
            "days_left": _days_left(expires),
            "perpetual": False,
            "auto_renew": auto_renew,
            "license_id": payload.get("license_id"),
            "reason": "clock_rollback",
        }

    state["last_seen"] = now.isoformat()
    _write_state(root, state)

    if perpetual:
        result_state = "perpetual"
        days_left = None
    elif expires is None:
        result_state = "invalid"
        days_left = None
    elif now >= expires:
        result_state = "expired"
        days_left = 0
    else:
        days_left = _days_left(expires)
        result_state = "expiring" if days_left is not None and days_left <= EXPIRING_DAYS else "active"

    return {
        "state": result_state,
        "plan": payload["plan"],
        "expires_at": payload.get("expires_at"),
        "days_left": days_left,
        "perpetual": perpetual,
        "auto_renew": auto_renew,
        "license_id": payload.get("license_id"),
        "reason": "",
    }


def activate(root: Path, token: str) -> dict:
    payload = verify(token, machine=machine_id())
    path = _license_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(token, encoding="utf-8")
    state = _read_state(root)
    state["last_seen"] = _now().isoformat()
    state.setdefault("auto_renew", bool(payload.get("auto_renew", False)))
    _write_state(root, state)
    return status(root)


def set_auto_renew(root: Path, enabled: bool) -> dict:
    state = _read_state(root)
    state["auto_renew"] = bool(enabled)
    _write_state(root, state)
    return status(root)


def deactivate(root: Path) -> dict:
    for path in (_license_path(root), _state_path(root)):
        if path.exists():
            path.unlink()
    return status(root)
