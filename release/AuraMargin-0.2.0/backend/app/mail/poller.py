"""后台定时收信。

只在配置里打开自动收信时才会真的去连邮箱；进程退出时由 lifespan 停掉。
"""

from __future__ import annotations

import threading

from app.mail.service import sync_inbox
from app.store.preferences import read_mail_auto, write_mail_error


def poll_once(app) -> dict | None:
    db = app.state.db
    config = read_mail_auto(db)
    if not config["enabled"]:
        return None
    with db.session() as conn:
        row = conn.execute(
            "SELECT * FROM mail_accounts ORDER BY created_at LIMIT 1"
        ).fetchone()
    if row is None:
        return None
    account = dict(row)
    transport = app.state.mail_transport_factory(account)
    try:
        result = sync_inbox(db, app.state.settings, transport, account, limit=50)
    except Exception as exc:  # noqa: BLE001
        write_mail_error(db, str(exc))
        raise
    write_mail_error(db, "")
    return result


def start_poller(app) -> threading.Thread:
    def loop() -> None:
        while True:
            interval = read_mail_auto(app.state.db)["interval_minutes"]
            if app.state.stop_poller.wait(max(1, interval) * 60):
                return
            try:
                poll_once(app)
            except Exception:
                continue

    thread = threading.Thread(target=loop, name="mail-poller", daemon=True)
    thread.start()
    return thread
