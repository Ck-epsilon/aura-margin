"""签发离线授权（只在签发机器上运行，私钥不进安装包）。

用法：
  python tools/license/issue.py --plan yearly --days 365 --customer "张三" --out license.json
  python tools/license/issue.py --plan perpetual --customer "李四" --out perpetual.json
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[2]
sys_path = ROOT / "backend"
import sys

if str(sys_path) not in sys.path:
    sys.path.insert(0, str(sys_path))

from app.core.license import canonical  # noqa: E402

PLAN_DAYS = {"monthly": 30, "quarterly": 90, "yearly": 365}
PLAN_PRICES = {"monthly": "¥39", "quarterly": "¥99", "yearly": "¥299", "perpetual": "¥899"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", choices=["monthly", "quarterly", "yearly", "perpetual"], required=True)
    parser.add_argument("--days", type=int, default=0)
    parser.add_argument("--customer", default="")
    parser.add_argument("--machine", default="")
    parser.add_argument("--license-id", default="")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    private_hex = (Path(__file__).parent / "private_key.hex").read_text().strip()
    key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(private_hex))
    now = datetime.now(timezone.utc)
    perpetual = args.plan == "perpetual"
    days = args.days or PLAN_DAYS.get(args.plan, 365)
    license_id = args.license_id or f"lic_{now.strftime('%Y%m%d%H%M%S')}"
    payload = {
        "v": 1,
        "kid": "aura-2026-01",
        "license_id": license_id,
        "plan": args.plan,
        "issued_at": now.isoformat(),
        "expires_at": None if perpetual else (now + timedelta(days=days)).isoformat(),
        "perpetual": perpetual,
        "seats": 1,
        "machine": args.machine,
        "features": ["pro"],
        "customer": args.customer,
    }
    signature = key.sign(canonical(payload)).hex()
    document = json.dumps({"payload": payload, "signature": signature}, ensure_ascii=False, indent=2)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(document, encoding="utf-8")
    print(f"issued {args.plan} {PLAN_PRICES[args.plan]} -> {args.out}")
    print(f"license_id: {license_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
