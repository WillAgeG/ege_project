"""Изолированный FastAPI-сервер админ-панели «Вектор» (vektor-admin)."""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import replace
import logging
import os
from typing import Any

from fastapi import FastAPI, HTTPException, Request
import httpx

from databases.postgres.store import create_store
from .ai_key_vault import AiKeyVault
from .api import (
    register_common_middlewares_and_handlers,
    register_http_proxy_and_gzip_middlewares,
)
from .api.admin import create_admin_router
from .api.auth_docs import (
    PhoneOtpStore,
    RateLimiter,
    build_me_payload,
    build_storage_health_payload,
)
from .backups import BackupManager
from .config import ROOT_DIR, Settings, env_or_dotenv, load_settings
from .fast_json import FastORJSONResponse
from .llm_gateway import NewApiChannelMonitor
from .media_storage import create_media_storage
from .monitoring import ErrorMonitor
from .npd_fns import FnsNpdClient
from .observability import MetricsRegistry, configure_logging
from .otp_delivery import OtpDeliveryService
from .pally import PallyClient
from .payouts import YooKassaPayoutsClient
from .realtime import RealtimeBroker
from .scheduler import BackgroundScheduler
from .shell import register_admin_shell_routes
from .tbank import TBankClient
from .teacher_agent.config import load_teacher_agent_config
from .teacher_agent.store import TeacherAgentStore
from .telegram_bot import TelegramBotService
from .yookassa import YooKassaClient


def create_admin_app(
    custom_settings: Settings | None = None,
    *,
    enable_cors: bool = True,
    cors_origins: list[str] | None = None,
) -> FastAPI:
    """Создаёт изолированное FastAPI-приложение админ-панели без пользовательских роутов и фоновых демонов."""
    settings = custom_settings or load_settings()
    if not getattr(settings, "admin_public_url", None):
        rw_domain = (
            os.environ.get("RAILWAY_PUBLIC_DOMAIN", "")
            .strip()
            .removeprefix("https://")
            .removeprefix("http://")
            .strip("/")
        )
        if rw_domain:
            settings = replace(settings, admin_public_url=f"https://{rw_domain}")

    configure_logging(
        json_logs=bool(getattr(settings.monitoring, "json_logs", False)),
        level=str(getattr(settings.monitoring, "log_level", "INFO") or "INFO"),
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db = create_store(settings)
        http = httpx.AsyncClient(timeout=httpx.Timeout(90.0, connect=15.0))
        realtime = RealtimeBroker()
        app.state.db = db
        app.state.http = http
        app.state.limiter = RateLimiter(db_getter=lambda: getattr(app.state, "db", None))
        app.state.otp_store = PhoneOtpStore(db_getter=lambda: getattr(app.state, "db", None))
        app.state.realtime = realtime

        telegram = TelegramBotService(
            settings=settings,
            db=db,
            http_getter=lambda: app.state.http,
            realtime=realtime,
        )
        app.state.telegram = telegram
        app.state.otp_delivery = OtpDeliveryService(
            settings.otp,
            http_getter=lambda: app.state.http,
        )
        app.state.backups = BackupManager(settings)
        app.state.media_storage = create_media_storage(
            settings,
            http_getter=lambda: app.state.http,
        )
        app.state.yookassa = YooKassaClient(
            settings.payments,
            http_getter=lambda: app.state.http,
        )
        app.state.pally = PallyClient(
            settings.payments,
            payouts_cfg=settings.payouts,
            http_getter=lambda: app.state.http,
        )
        app.state.tbank = TBankClient(
            settings.payments,
            http_getter=lambda: app.state.http,
        )
        app.state.payout_gateway = (
            app.state.pally
            if settings.payouts.active_provider == "pally"
            else YooKassaPayoutsClient(
                settings.payouts,
                http_getter=lambda: app.state.http,
            )
        )
        app.state.npd_client = FnsNpdClient(
            settings.payouts,
            http_getter=lambda: app.state.http,
        )
        app.state.monitor = ErrorMonitor(
            settings=settings,
            telegram=telegram,
            http_getter=lambda: app.state.http,
        )

        scheduler = BackgroundScheduler(
            settings=settings,
            db=db,
            realtime=realtime,
            telegram=telegram,
            otp_delivery=app.state.otp_delivery,
            backups=app.state.backups,
            monitor=app.state.monitor,
            yookassa=app.state.yookassa,
            pally=app.state.pally,
            tbank=app.state.tbank,
            payout_gateway=app.state.payout_gateway,
            npd_client=app.state.npd_client,
        )
        ta_cfg = load_teacher_agent_config(settings)
        ta_store = TeacherAgentStore(ta_cfg.database_url, data_dir=ta_cfg.data_dir)
        vault_env_secret = env_or_dotenv("AI_KEY_VAULT_SECRET") or env_or_dotenv("SESSION_SECRET")
        if not vault_env_secret and str(getattr(settings, "env", "development") or "").strip().lower() == "production":
            logging.getLogger("vektor.security").warning(
                "AI_KEY_VAULT_SECRET (or SESSION_SECRET) is not set in production; falling back to admin/database secret."
            )
        ai_key_vault = AiKeyVault(
            ta_store,
            secret=(vault_env_secret or settings.admin_api_token or settings.database_url or ""),
        )
        new_api_monitor = NewApiChannelMonitor(
            base_url=ta_cfg.new_api_base_url,
            admin_token=ta_cfg.new_api_admin_token,
            user_id=ta_cfg.new_api_user_id,
            min_healthy_ratio=ta_cfg.new_api_alert_min_healthy_ratio,
        )
        scheduler.ta_store = ta_store
        scheduler.new_api_monitor = new_api_monitor
        app.state.scheduler = scheduler
        app.state.ai_key_vault = ai_key_vault
        app.state.teacher_agent_config = ta_cfg
        app.state.teacher_agent_store = ta_store
        app.state.new_api_monitor = new_api_monitor
        try:
            yield
        finally:
            await http.aclose()
            ta_store.close()
            db.close()

    expose_docs = str(getattr(settings, "env", "development") or "development").strip().lower() != "production"
    app = FastAPI(
        title="Вектор — Админ-панель",
        version="1.2.0",
        docs_url="/docs" if expose_docs else None,
        redoc_url="/redoc" if expose_docs else None,
        openapi_url="/openapi.json" if expose_docs else None,
        default_response_class=FastORJSONResponse,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.metrics = MetricsRegistry()
    register_common_middlewares_and_handlers(
        app,
        settings,
        enable_cors=enable_cors,
        cors_origins=cors_origins,
        expose_docs=expose_docs,
    )

    @app.get("/api/health")
    async def admin_health(request: Request) -> dict[str, Any]:
        request.app.state.db.ping()
        return {
            "ok": True,
            "service": "vektor-admin",
            "db": "ok",
            "ai": {"enabled": settings.ai.enabled, "provider": settings.ai.provider},
        }

    @app.get("/api/health/storage")
    async def admin_storage_health(request: Request) -> dict[str, Any]:
        return build_storage_health_payload(request.app.state.db)

    @app.get("/api/me")
    async def admin_me(request: Request) -> dict[str, Any]:
        return build_me_payload(request, settings)

    app.include_router(create_admin_router(settings))

    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    async def admin_api_not_found(rest: str) -> None:
        del rest
        raise HTTPException(status_code=404, detail="Not found")

    register_admin_shell_routes(app, root_dir=ROOT_DIR, settings=settings)
    register_http_proxy_and_gzip_middlewares(app, settings)
    return app


app = create_admin_app()

__all__ = [
    "app",
    "create_admin_app",
]
