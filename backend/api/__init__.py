"""Headless API пакет: только JSON / SSE / WebSocket / .ics роуты без HTML и UI-Kit."""

from __future__ import annotations

import asyncio
import contextlib
from contextlib import asynccontextmanager
import ipaddress
import logging
import os
import sys
from typing import Iterable
from urllib.parse import urlsplit

from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
import httpx
from starlette.middleware.gzip import GZipMiddleware

from .. import fast_json as json
from ..ai import AIError
from ..backups import BackupManager
from ..config import Settings, env_or_dotenv, load_settings
from ..fast_json import FastORJSONResponse
from ..llm_gateway import NewApiChannelMonitor
from ..media_storage import MediaStorageError, MediaValidationError, create_media_storage
from ..monitoring import ErrorMonitor, ErrorMonitoringMiddleware
from ..npd_fns import FnsNpdClient, NpdError
from ..observability import MetricsRegistry, RequestObservabilityMiddleware, configure_logging
from ..otp_delivery import OtpDeliveryService
from ..pally import PallyClient, PallyError
from ..payouts import PayoutGatewayError, YooKassaPayoutsClient
from ..realtime import RealtimeBroker
from ..scheduler import BackgroundScheduler
from ..tbank import TBankClient, TBankError
from ..teacher_agent import (
    DshSandboxWorker,
    TeacherAgentAutomationRunner,
    TeacherAgentOrchestrator,
    TeacherAgentStore,
    TeacherAgentTools,
    ensure_platform_courses,
    load_dsh_worker_config,
    load_teacher_agent_config,
)
from ..teacher_agent.artifact_storage import ArtifactStorageBridge
from ..teacher_agent.cbr_rates import fetch_cbr_usd_rate, is_pytest_running, should_auto_refresh_cbr
from ..telegram_bot import TelegramBotService
from ..yookassa import YooKassaClient, YooKassaError
from databases.postgres.store import create_store
from databases.common import StorageError
from .admin import create_admin_router
from .auth_docs import (
    PhoneOtpStore,
    RateLimiter,
    _normalize_ip_literal,
    _trusted_proxy_networks,
    create_auth_docs_router,
    is_trusted_proxy_peer,
)
from .chat import create_chat_router
from .courses import close_python_sandbox_pool, create_courses_router
from .feedback import create_feedback_router
from .marketplace import create_marketplace_router
from .media import create_media_router
from .payments import create_payments_router
from .payouts import create_payouts_router
from .realtime_calendar import create_realtime_calendar_router
from .teacher_agent import create_teacher_agent_router
from .telegram import create_telegram_router

DEFAULT_CORS_ORIGINS = [
    "http://127.0.0.1:8770",
    "http://localhost:8770",
    "http://127.0.0.1:8772",
    "http://localhost:8772",
]

_CSRF_SAFE_METHODS = {"GET", "HEAD", "OPTIONS", "TRACE"}
_CSRF_EXEMPT_PATHS = {
    "/api/payments/yookassa/webhook",
    "/api/payments/pally/webhook",
    "/api/payments/tbank/webhook",
    "/api/payouts/yookassa/webhook",
    "/api/payouts/pally/webhook",
    "/api/telegram/webhook",
}


def _normalize_origin(raw: str | None) -> str | None:
    txt = str(raw or "").strip()
    if not txt or txt.lower() == "null":
        return None
    parsed = urlsplit(txt)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return None
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def _has_cookie(headers: dict[bytes, bytes], cookie_name: str) -> bool:
    raw_cookie = headers.get(b"cookie", b"").decode("latin-1", errors="ignore")
    if not raw_cookie:
        return False
    prefix = f"{cookie_name}="
    for part in raw_cookie.split(";"):
        if part.strip().startswith(prefix):
            return True
    return False


class CsrfOriginMiddleware:
    """Pure-ASGI защита от CSRF через проверку Sec-Fetch-Site / Origin / Referer для cookie-запросов."""

    def __init__(
        self,
        app,
        *,
        settings: Settings,
        allowed_origins: Iterable[str] = (),
    ) -> None:
        self.app = app
        self.settings = settings
        self.session_cookie = str(getattr(settings, "session_cookie", "pvm_session") or "pvm_session")
        self.admin_session_cookie = str(getattr(settings, "admin_session_cookie", "pvm_admin_session") or "pvm_admin_session")
        self.allowed_origins: set[str] = {
            norm for item in allowed_origins if (norm := _normalize_origin(item))
        }
        pub = _normalize_origin(getattr(settings, "public_base_url", None))
        if pub:
            self.allowed_origins.add(pub)
        admin_pub = _normalize_origin(getattr(settings, "admin_public_url", None))
        if admin_pub:
            self.allowed_origins.add(admin_pub)

    def _allowed_for_scope(self, scope: dict, hdrs: dict[bytes, bytes]) -> set[str]:
        allowed = set(self.allowed_origins)
        peer_info = scope.get("client")
        peer_host = peer_info[0] if (isinstance(peer_info, (tuple, list)) and peer_info) else ""
        hosts: list[str] = []
        raw_host = hdrs.get(b"host", b"").decode("latin-1", errors="ignore").strip().lower()
        if raw_host:
            hosts.append(raw_host)
        if scope.get("_vektor_trusted_proxy") or is_trusted_proxy_peer(peer_host, self.settings):
            fwd_host = hdrs.get(b"x-forwarded-host", b"").decode("latin-1", errors="ignore").split(",")[0].strip().lower()
            if fwd_host:
                hosts.append(fwd_host)
        for h in hosts:
            allowed.add(f"http://{h}")
            allowed.add(f"https://{h}")
        return allowed

    @staticmethod
    async def _send_csrf_error(send) -> None:
        body = json.dumps(
            {
                "detail": {
                    "code": "csrf_origin_forbidden",
                    "message": "Запрос отклонён защитой CSRF: недопустимый Origin.",
                }
            },
            ensure_ascii=False,
        ).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 403,
                "headers": [
                    (b"content-type", b"application/json; charset=utf-8"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        method = str(scope.get("method") or "GET").upper()
        if method in _CSRF_SAFE_METHODS:
            await self.app(scope, receive, send)
            return
        path = str(scope.get("path") or "")
        if path in _CSRF_EXEMPT_PATHS or not path.startswith("/api/"):
            await self.app(scope, receive, send)
            return

        hdrs = {k.lower(): v for k, v in (scope.get("headers") or ())}
        if hdrs.get(b"x-admin-token") or hdrs.get(b"authorization", b"").lower().startswith(b"bearer "):
            await self.app(scope, receive, send)
            return
        if not (_has_cookie(hdrs, self.session_cookie) or _has_cookie(hdrs, self.admin_session_cookie)):
            await self.app(scope, receive, send)
            return

        sec_fetch_site = hdrs.get(b"sec-fetch-site", b"").decode("latin-1", errors="ignore").strip().lower()
        if sec_fetch_site == "cross-site":
            await self._send_csrf_error(send)
            return

        allowed = self._allowed_for_scope(scope, hdrs)
        raw_origin = hdrs.get(b"origin")
        if raw_origin is not None:
            origin_norm = _normalize_origin(raw_origin.decode("latin-1", errors="ignore"))
            if not origin_norm or origin_norm not in allowed:
                await self._send_csrf_error(send)
                return
        else:
            raw_referer = hdrs.get(b"referer")
            if raw_referer is not None:
                ref_norm = _normalize_origin(raw_referer.decode("latin-1", errors="ignore"))
                if not ref_norm or ref_norm not in allowed:
                    await self._send_csrf_error(send)
                    return

        await self.app(scope, receive, send)


def _build_csp_policy(settings: Settings | None) -> str:
    script_src = ["'self'"]
    style_src = ["'self'", "'unsafe-inline'", "https://fonts.googleapis.com"]
    font_src = ["'self'", "https://fonts.gstatic.com", "data:"]
    img_src = ["'self'", "data:", "blob:", "https:"]
    connect_src = ["'self'", "ws:", "wss:", "https:"]
    frame_src = ["'self'"]
    form_action = ["'self'", "https://accounts.google.com"]

    if settings is not None and getattr(getattr(settings, "analytics", None), "enabled", False):
        for origin in ("https://mc.yandex.ru", "https://mc.yandex.com"):
            script_src.append(origin)
            img_src.append(origin)
            connect_src.append(origin)
            frame_src.append(origin)
        connect_src.append("wss://mc.yandex.ru")

    if settings is not None and getattr(getattr(settings, "telegram", None), "enabled", False):
        script_src.append("https://telegram.org")
        frame_src.append("https://oauth.telegram.org")
        form_action.append("https://oauth.telegram.org")

    if settings is not None and getattr(getattr(settings, "payments", None), "yookassa_configured", False):
        form_action.extend(["https://yookassa.ru", "https://yoomoney.ru"])
    if settings is not None and getattr(getattr(settings, "payments", None), "pally_configured", False):
        form_action.extend(["https://pally.info", "https://pal24.pro"])
    if settings is not None and getattr(getattr(settings, "payments", None), "tbank_configured", False):
        form_action.extend(
            [
                "https://securepay.tinkoff.ru",
                "https://rest-api-test.tinkoff.ru",
                "https://pay.tbank.ru",
                "https://qr.nspk.ru",
            ]
        )

    return (
        "default-src 'self'; "
        f"script-src {' '.join(script_src)}; "
        f"style-src {' '.join(style_src)}; "
        f"font-src {' '.join(font_src)}; "
        f"img-src {' '.join(img_src)}; "
        "media-src 'self' blob: data:; "
        f"connect-src {' '.join(connect_src)}; "
        f"frame-src {' '.join(frame_src)}; "
        "frame-ancestors 'self'; "
        "object-src 'none'; "
        "base-uri 'self'; "
        f"form-action {' '.join(form_action)}"
    )


_CSP_POLICY = _build_csp_policy(None)


class SecurityHeadersMiddleware:
    """Pure-ASGI middleware добавляющий security-заголовки без буферизации SSE/WS."""

    def __init__(self, app, *, csp_policy: str = _CSP_POLICY, is_prod: bool = False) -> None:
        self.app = app
        self._csp_bytes = csp_policy.encode("latin-1")
        self._is_prod = bool(is_prod)

    @staticmethod
    def _is_https_scope(scope: dict) -> bool:
        if scope.get("scheme") == "https":
            return True
        for k, v in scope.get("headers") or ():
            if k.lower() == b"x-forwarded-proto":
                proto = v.decode("latin-1", errors="ignore").split(",")[0].strip().lower()
                if proto == "https":
                    return True
        return False

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "") or ""
        skip_csp = (not self._is_prod) and (
            path in ("/docs", "/redoc", "/design", "/studio")
            or path.startswith(("/docs/", "/redoc/"))
        )
        https_req = self._is_https_scope(scope)

        async def send_with_security_headers(message) -> None:
            if message.get("type") == "http.response.start":
                raw_headers = list(message.get("headers") or [])
                present = {k.lower() for k, _ in raw_headers}

                def _set_if_missing(name: bytes, val: bytes) -> None:
                    if name not in present:
                        raw_headers.append((name, val))
                        present.add(name)

                _set_if_missing(b"x-content-type-options", b"nosniff")
                _set_if_missing(b"x-frame-options", b"SAMEORIGIN")
                _set_if_missing(b"referrer-policy", b"strict-origin-when-cross-origin")
                _set_if_missing(b"permissions-policy", b"camera=(self), microphone=(self), geolocation=(), payment=()")
                _set_if_missing(b"x-permitted-cross-domain-policies", b"none")
                if not skip_csp:
                    _set_if_missing(b"content-security-policy", self._csp_bytes)
                if https_req:
                    _set_if_missing(b"strict-transport-security", b"max-age=31536000; includeSubDomains")
                message["headers"] = raw_headers
            await send(message)

        await self.app(scope, receive, send_with_security_headers)


def _resolve_cors_origins(settings: Settings, explicit: Iterable[str] | None) -> list[str]:
    base = (
        list(explicit)
        if explicit is not None
        else (list(settings.cors_origins) if settings.cors_origins else list(DEFAULT_CORS_ORIGINS))
    )
    pub = (settings.public_base_url or "").strip().rstrip("/")
    if pub and pub not in base:
        base.append(pub)
    admin_pub = (getattr(settings, "admin_public_url", None) or "").strip().rstrip("/")
    if admin_pub and admin_pub not in base:
        base.append(admin_pub)
    return base


def _include_api_routers(target: APIRouter | FastAPI, settings: Settings) -> None:
    target.include_router(create_auth_docs_router(settings))
    target.include_router(create_realtime_calendar_router(settings))
    target.include_router(create_marketplace_router(settings))
    target.include_router(create_media_router(settings))
    target.include_router(create_payments_router(settings))
    target.include_router(create_payouts_router(settings))
    target.include_router(create_admin_router(settings))
    target.include_router(create_feedback_router(settings))
    target.include_router(create_telegram_router(settings))
    target.include_router(create_chat_router(settings))
    target.include_router(create_courses_router(settings))
    target.include_router(create_teacher_agent_router(settings))


def create_api_router(settings: Settings) -> APIRouter:
    router = APIRouter()
    _include_api_routers(router, settings)
    return router


class TrustedProxyHeadersMiddleware:
    """Обрабатывает X-Forwarded-Proto / X-Forwarded-For от доверенных прокси (Granian behind Nginx/Railway)."""

    def __init__(self, app, *, settings: Settings) -> None:
        self.app = app
        self.settings = settings
        self.trusted_nets = _trusted_proxy_networks(settings)

    async def __call__(self, scope, receive, send) -> None:
        stype = scope.get("type")
        if stype not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        peer_info = scope.get("client")
        peer_host = peer_info[0] if (isinstance(peer_info, (tuple, list)) and peer_info) else ""
        peer_port = int(peer_info[1]) if (isinstance(peer_info, (tuple, list)) and len(peer_info) > 1 and peer_info[1]) else 0

        if not is_trusted_proxy_peer(peer_host, self.settings):
            await self.app(scope, receive, send)
            return

        new_scope = dict(scope)
        new_scope["_vektor_trusted_proxy"] = True
        hdrs = {bytes(k).lower(): bytes(v) for k, v in (scope.get("headers") or ())}

        raw_proto = hdrs.get(b"x-forwarded-proto", b"").decode("latin-1", errors="ignore").split(",")[0].strip().lower()
        if stype == "http" and raw_proto in ("http", "https"):
            new_scope["scheme"] = raw_proto
        elif stype == "websocket" and raw_proto in ("http", "https", "ws", "wss"):
            new_scope["scheme"] = "wss" if raw_proto in ("https", "wss") else "ws"

        picked_ip = ""
        xff = hdrs.get(b"x-forwarded-for", b"").decode("latin-1", errors="ignore")
        if xff:
            valid_ips = [ip for part in xff.split(",") if (ip := _normalize_ip_literal(part))]
            for ip_str in reversed(valid_ips):
                addr = ipaddress.ip_address(ip_str)
                if not any(addr in net for net in self.trusted_nets):
                    picked_ip = ip_str
                    break
            if not picked_ip and valid_ips:
                picked_ip = valid_ips[-1]
        if not picked_ip:
            picked_ip = _normalize_ip_literal(hdrs.get(b"x-real-ip", b"").decode("latin-1", errors="ignore")) or ""
        if picked_ip:
            new_scope["client"] = (picked_ip, peer_port)

        await self.app(new_scope, receive, send)


class SseSafeGZipMiddleware:
    """Сжимает статику и API JSON через GZip, не буферизуя SSE и AI-потоки."""

    def __init__(self, app, minimum_size: int = 800) -> None:
        self.app = app
        self.gzip_app = GZipMiddleware(app, minimum_size=minimum_size)

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http":
            path = scope.get("path", "")
            if (
                path.startswith((
                    "/api/realtime/stream",
                    "/api/ai/",
                    "/api/teacher-agent/files",
                    "/api/teacher-agent/uploads",
                ))
                or path.endswith("/stream")
            ):
                await self.app(scope, receive, send)
                return
        await self.gzip_app(scope, receive, send)


def register_common_middlewares_and_handlers(
    app: FastAPI,
    settings: Settings,
    *,
    enable_cors: bool = True,
    cors_origins: list[str] | None = None,
    expose_docs: bool = True,
) -> None:
    resolved_cors = _resolve_cors_origins(settings, cors_origins)

    app.add_middleware(ErrorMonitoringMiddleware)
    app.add_middleware(CsrfOriginMiddleware, settings=settings, allowed_origins=resolved_cors)

    if settings.security_headers:
        app.add_middleware(
            SecurityHeadersMiddleware,
            csp_policy=_build_csp_policy(settings),
            is_prod=not expose_docs,
        )

    if enable_cors:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=resolved_cors,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=[
                "Content-Type",
                "Authorization",
                "X-Admin-Token",
                "X-Metrics-Token",
                "X-Request-ID",
                "X-Requested-With",
                "Last-Event-ID",
            ],
            expose_headers=["X-Request-ID"],
        )

    app.add_middleware(RequestObservabilityMiddleware)

    @app.exception_handler(StorageError)
    async def handle_storage_error(_: Request, exc: StorageError) -> FastORJSONResponse:
        return FastORJSONResponse(status_code=exc.status, content={"code": exc.code, "message": exc.message})

    @app.exception_handler(AIError)
    async def handle_ai_error(_: Request, exc: AIError) -> FastORJSONResponse:
        return FastORJSONResponse(status_code=exc.status, content={"code": exc.code, "message": exc.message})

    @app.exception_handler(MediaValidationError)
    async def handle_media_validation_error(_: Request, exc: MediaValidationError) -> FastORJSONResponse:
        return FastORJSONResponse(status_code=exc.status, content={"code": exc.code, "message": exc.message})

    @app.exception_handler(MediaStorageError)
    async def handle_media_storage_error(_: Request, exc: MediaStorageError) -> FastORJSONResponse:
        return FastORJSONResponse(status_code=exc.status, content={"code": exc.code, "message": exc.message})

    @app.exception_handler(YooKassaError)
    async def handle_yookassa_error(_: Request, exc: YooKassaError) -> FastORJSONResponse:
        return FastORJSONResponse(status_code=exc.status, content={"code": exc.code, "message": exc.message})

    @app.exception_handler(PallyError)
    async def handle_pally_error(_: Request, exc: PallyError) -> FastORJSONResponse:
        return FastORJSONResponse(status_code=exc.status, content={"code": exc.code, "message": exc.message})

    @app.exception_handler(TBankError)
    async def handle_tbank_error(_: Request, exc: TBankError) -> FastORJSONResponse:
        return FastORJSONResponse(status_code=exc.status, content={"code": exc.code, "message": exc.message})

    @app.exception_handler(PayoutGatewayError)
    async def handle_payout_gateway_error(_: Request, exc: PayoutGatewayError) -> FastORJSONResponse:
        return FastORJSONResponse(status_code=exc.status, content={"code": exc.code, "message": exc.message})

    @app.exception_handler(NpdError)
    async def handle_npd_error(_: Request, exc: NpdError) -> FastORJSONResponse:
        return FastORJSONResponse(status_code=exc.status, content={"code": exc.code, "message": exc.message})


def register_http_proxy_and_gzip_middlewares(app: FastAPI, settings: Settings) -> None:
    app.add_middleware(SseSafeGZipMiddleware, minimum_size=800)
    app.add_middleware(TrustedProxyHeadersMiddleware, settings=settings)


def create_api_app(
    custom_settings: Settings | None = None,
    *,
    enable_cors: bool = True,
    cors_origins: list[str] | None = None,
) -> FastAPI:
    """Создаёт чистое headless FastAPI приложение без HTML-оболочки и статики."""
    settings = custom_settings or load_settings()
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
        if settings.database_url and bool(getattr(settings, "realtime_pg_notify_enabled", True)):
            realtime.start_pg_listener(settings.database_url, db=db)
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
        app.state.scheduler = scheduler
        ta_cfg = load_teacher_agent_config(settings)
        ta_store = TeacherAgentStore(ta_cfg.database_url, data_dir=ta_cfg.data_dir)
        ensure_platform_courses(ta_store)
        from ..ai_key_vault import AiKeyVault

        vault_env_secret = env_or_dotenv("AI_KEY_VAULT_SECRET") or env_or_dotenv("SESSION_SECRET")
        if not vault_env_secret and str(getattr(settings, "env", "development") or "").strip().lower() == "production":
            logging.getLogger("vektor.security").warning(
                "AI_KEY_VAULT_SECRET (or SESSION_SECRET) is not set in production; falling back to admin/database secret."
            )
        ai_key_vault = AiKeyVault(
            ta_store,
            secret=(vault_env_secret or settings.admin_api_token or settings.database_url or ""),
        )
        ta_tools = TeacherAgentTools(ta_store, ta_cfg)
        ta_artifact_storage = ArtifactStorageBridge(
            app.state.media_storage,
            cache_root=ta_cfg.presentations_dir,
            bucket=settings.media.s3_bucket_artifacts,
        )
        ta_tools.artifact_storage = ta_artifact_storage
        dsh_worker = DshSandboxWorker(load_dsh_worker_config(ta_cfg, settings))
        ta_orch = TeacherAgentOrchestrator(ta_tools, ta_cfg, dsh_worker=dsh_worker, key_vault=ai_key_vault)
        ta_orch.artifact_storage = ta_artifact_storage
        ta_automation_runner = TeacherAgentAutomationRunner(ta_store, ta_orch, ta_cfg)
        ta_tools.attach_automation_runner(ta_automation_runner)
        ta_automation_runner.start()
        scheduler.ta_automation_runner = ta_automation_runner
        scheduler.ta_store = ta_store
        scheduler.ta_artifact_storage = ta_artifact_storage
        dsh_worker.attach_vektor_mcp(ta_tools, ta_orch)
        app.state.ai_key_vault = ai_key_vault
        app.state.teacher_agent_config = ta_cfg
        app.state.teacher_agent_store = ta_store
        app.state.teacher_agent_tools = ta_tools
        app.state.ta_artifact_storage = ta_artifact_storage
        app.state.teacher_agent = ta_orch
        app.state.ta_automation_runner = ta_automation_runner
        app.state.dsh_worker = dsh_worker
        new_api_monitor = NewApiChannelMonitor(
            base_url=ta_cfg.new_api_base_url,
            admin_token=ta_cfg.new_api_admin_token,
            user_id=ta_cfg.new_api_user_id,
            min_healthy_ratio=ta_cfg.new_api_alert_min_healthy_ratio,
        )
        ta_orch.new_api_monitor = new_api_monitor
        app.state.new_api_monitor = new_api_monitor
        scheduler.new_api_monitor = new_api_monitor
        scheduler.start()
        should_poll_tg = bool(
            settings.telegram.bot_api_enabled
            and (
                settings.telegram.polling_mode == "1"
                or (
                    settings.telegram.polling_mode == "auto"
                    and str(getattr(settings, "env", "development") or "").strip().lower() != "production"
                    and "pytest" not in sys.modules
                    and not os.environ.get("PYTEST_CURRENT_TEST")
                )
            )
        )
        if should_poll_tg:
            telegram.start_polling_task()
        elif (
            settings.telegram.bot_api_enabled
            and str(getattr(settings, "env", "development") or "").strip().lower() == "production"
            and "pytest" not in sys.modules
            and not os.environ.get("PYTEST_CURRENT_TEST")
        ):
            telegram.start_webhook_sync_task()

        async def _warmup_cbr_rate() -> None:
            try:
                cur_ps = ta_store.get_pricing_settings()
                if should_auto_refresh_cbr(cur_ps.get("cbrFetchedAt")):
                    cbr_res = await fetch_cbr_usd_rate(client=http, respect_error_cooldown=True)
                    if isinstance(cbr_res, dict) and cbr_res.get("rate") is not None:
                        ta_store.save_cbr_usd_rate(
                            rate=float(cbr_res["rate"]),
                            rate_date=str(cbr_res.get("date") or ""),
                            fetched_at=str(cbr_res.get("fetchedAt") or ""),
                        )
            except Exception as exc:
                logging.getLogger("vektor.startup").debug("CBR rate warmup skipped: %s", exc)

        cbr_warmup_task: asyncio.Task[None] | None = (
            None if is_pytest_running() else asyncio.create_task(_warmup_cbr_rate())
        )
        try:
            yield
        finally:
            if cbr_warmup_task is not None and not cbr_warmup_task.done():
                cbr_warmup_task.cancel()
                with contextlib.suppress(BaseException):
                    await cbr_warmup_task
            await telegram.stop_polling_task()
            await scheduler.stop()
            await ta_automation_runner.stop()
            realtime.stop_pg_listener()
            close_python_sandbox_pool()
            dsh_worker.close()
            await ta_orch.aclose()
            await http.aclose()
            ta_store.close()
            db.close()

    expose_docs = str(getattr(settings, "env", "development") or "development").strip().lower() != "production"
    app = FastAPI(
        title="Вектор — Headless API",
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
    _include_api_routers(app, settings)
    return app


__all__ = [
    "CsrfOriginMiddleware",
    "DEFAULT_CORS_ORIGINS",
    "SecurityHeadersMiddleware",
    "SseSafeGZipMiddleware",
    "TrustedProxyHeadersMiddleware",
    "create_api_app",
    "create_api_router",
    "register_common_middlewares_and_handlers",
    "register_http_proxy_and_gzip_middlewares",
]
