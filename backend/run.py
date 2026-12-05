"""启动入口：python run.py"""

from __future__ import annotations

import uvicorn

from app.config import load_settings
from app.main import create_app


def main() -> None:
    settings = load_settings()
    app = create_app(settings)
    print(f"Aura Margin 工作区：{settings.root}")
    print(f"打开：http://127.0.0.1:{settings.port}")
    uvicorn.run(app, host="127.0.0.1", port=settings.port, log_level="warning")


if __name__ == "__main__":
    main()
