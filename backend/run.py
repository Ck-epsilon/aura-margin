"""启动入口：双击 start.cmd，或在这里执行 python run.py。"""

from __future__ import annotations

import os
import socket
import threading
import time
import webbrowser

import uvicorn

from app.config import load_settings
from app.main import create_app

HOST = "127.0.0.1"
BROWSER_WAIT_SECONDS = 15


def _port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((HOST, port))
        except OSError:
            return True
    return False


def _open_browser_when_ready(url: str, port: int) -> None:
    deadline = time.monotonic() + BROWSER_WAIT_SECONDS
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((HOST, port), timeout=0.3):
                break
        except OSError:
            time.sleep(0.2)
    else:
        return
    webbrowser.open(url)


def main() -> int:
    settings = load_settings()
    url = f"http://{HOST}:{settings.port}"
    if _port_in_use(settings.port):
        print(f"端口 {settings.port} 已被占用。")
        print(f"如果这是上一次没关掉的 Aura Margin，直接打开 {url}")
        print("若不是，改环境变量 AURA_MARGIN_PORT 换个端口再启动。")
        return 1

    app = create_app(settings)
    print(f"Aura Margin 工作区：{settings.root}")
    print(f"打开：{url}")
    print("关闭这个窗口就停止服务。")
    if os.environ.get("AURA_MARGIN_NO_BROWSER") != "1":
        threading.Thread(
            target=_open_browser_when_ready, args=(url, settings.port), daemon=True
        ).start()
    uvicorn.run(app, host=HOST, port=settings.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
