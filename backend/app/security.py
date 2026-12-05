"""本地服务闸门。

三道检查各挡一类攻击，缺一不可：
- Host：防 DNS rebinding（外部域名解析到 127.0.0.1 后借浏览器读取本地数据）。
- Origin：跨站 POST 即使拿到 token 也会被拒。
- Token：页面加载时注入，别的网页读不到。
"""

from __future__ import annotations

import hmac

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse


class LocalGuard(BaseHTTPMiddleware):
    def __init__(self, app, *, token: str, port: int):
        super().__init__(app)
        self.token = token
        self.allowed_hosts = {
            f"127.0.0.1:{port}",
            f"localhost:{port}",
            f"[::1]:{port}",
        }
        self.allowed_origins = {f"http://{host}" for host in self.allowed_hosts}

    async def dispatch(self, request: Request, call_next):
        if request.url.path.startswith("/api/"):
            host = request.headers.get("host", "")
            if host not in self.allowed_hosts:
                return JSONResponse({"detail": "访问地址不合法"}, status_code=403)
            origin = request.headers.get("origin")
            if origin and origin not in self.allowed_origins:
                return JSONResponse({"detail": "拒绝跨站请求"}, status_code=403)
            supplied = request.headers.get("x-studio-token", "")
            if not hmac.compare_digest(supplied, self.token):
                return JSONResponse({"detail": "缺少访问凭证"}, status_code=401)
        return await call_next(request)
