from __future__ import annotations

import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from app.api import assets as assets_api
from app.api import activity as activity_api
from app.api import assist as assist_api
from app.api import clients as clients_api
from app.api import delivery as delivery_api
from app.api import documents as documents_api
from app.api import glossary as glossary_api
from app.api import health as health_api
from app.api import jobs as jobs_api
from app.api import license as license_api
from app.api import ledger as ledger_api
from app.api import mail as mail_api
from app.api import pricing as pricing_api
from app.api import settings as settings_api
from app.api import system as system_api
from app.api import templates as templates_api
from app.api import translate as translate_api
from app.config import APP_NAME, APP_VERSION, Settings, load_settings
from app.core.maintenance import health_report
from app.llm.service import build_gateway
from app.mail.poller import start_poller
from app.mail.transport import ImapSmtpTransport
from app.security import LocalGuard
from app.store.db import Database
from app.store.secrets import Secrets
from app.store.seed import seed_pricing, seed_rules


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    settings.ensure_layout()
    database = Database(settings.db_path)
    database.migrate()
    seed_rules(database)
    seed_pricing(database)

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI):
        app_instance.state.stop_poller = threading.Event()
        app_instance.state.poller = start_poller(app_instance)
        try:
            yield
        finally:
            app_instance.state.stop_poller.set()

    app = FastAPI(
        title=APP_NAME,
        version=APP_VERSION,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.db = database
    app.state.startup_health = health_report(database, settings)
    app.state.secrets = Secrets(settings.root / "secrets" / "credentials.json")
    app.state.llm_factory = lambda: build_gateway(database, app.state.secrets)

    def _mail_transport(account: dict):
        if account.get("auth_kind") == "oauth2":
            from app.mail.tokens import access_token

            return ImapSmtpTransport(
                account,
                token_provider=lambda: access_token(database, app.state.secrets, account),
            )
        return ImapSmtpTransport(
            account, app.state.secrets.get(f"mail_password:{account['id']}")
        )

    app.state.mail_transport_factory = _mail_transport

    app.add_middleware(LocalGuard, token=settings.token, port=settings.port)
    for module in (
        health_api,
        activity_api,
        jobs_api,
        license_api,
        documents_api,
        settings_api,
        clients_api,
        delivery_api,
        pricing_api,
        translate_api,
        assets_api,
        ledger_api,
        mail_api,
        glossary_api,
        system_api,
        templates_api,
        assist_api,
    ):
        app.include_router(module.router, prefix="/api")

    @app.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        return HTMLResponse(
            render_index(settings),
            headers={"Cache-Control": "no-store, max-age=0"},
        )

    return app


def render_index(settings: Settings) -> str:
    template = (settings.web_dir / "index.html").read_text(encoding="utf-8")
    return template.replace("__STUDIO_TOKEN__", settings.token).replace(
        "__STUDIO_PORT__", str(settings.port)
    )
