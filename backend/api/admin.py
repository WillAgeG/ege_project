"""Headless API роуты админ-панели («Вектор» — модерация, роли, заявки, выплаты, outbox)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import hmac
import json
import os
import secrets
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from databases.common import VALID_USER_ROLES
from databases.migrations_status import get_migration_status
from ..ai_analytics import build_ai_analytics_payload, estimate_smart_key_capacity
from ..ai_key_vault import AiKeyVault, POOL_LABELS, normalize_pool, parse_smart_key_input
from ..backups import BackupManager
from ..config import Settings, env_or_dotenv
from ..llm_gateway import GATEWAY_TELEMETRY, NewApiChannelMonitor
from ..media_storage import create_media_storage
from ..npd_fns import FnsNpdClient
from ..observability import MetricsRegistry
from ..otp_delivery import OtpDeliveryService
from ..pally import PallyClient
from ..payouts import YooKassaPayoutsClient
from ..scheduler import parse_iso_utc
from ..tbank import TBankClient
from ..teacher_agent.cbr_rates import (
    fetch_cbr_usd_rate,
    is_pytest_running,
    should_auto_refresh_cbr,
)
from ..teacher_agent.dsh_events import get_usd_rub_rate
from ..teacher_agent.model_catalog import (
    PROVIDER_META,
    infer_model_metadata,
    normalize_provider_key,
    resolve_live_model_catalog,
)
from ..teacher_agent.subscriptions import (
    PAID_PLAN_ORDER,
    SUBSCRIPTION_PLANS,
    build_quota_summary,
    compute_proportional_quota_grant,
    get_plan,
    list_model_prices_config,
    list_plan_limits_config,
    normalize_pricing_settings,
)
from ..yookassa import YooKassaClient
from .auth_docs import (
    _cleanup_teacher_agent_owner,
    _get_otp_store,
    _normalize_phone_digits,
    claim_pending_phone_subscription,
    client_ip,
    current_user,
    is_https,
    require_user,
    serialize_user,
    set_session_cookie,
)
from .telegram import resolve_bot_auth_origin


class AdminPhoneAuthStartPayload(BaseModel):
    phone: str = Field(..., min_length=1, max_length=36)
    country: str = Field(default="RU", max_length=12)
    resend: bool = Field(default=False)


class AdminPhoneAuthVerifyPayload(BaseModel):
    phone: str = Field(..., min_length=1, max_length=36)
    country: str = Field(default="RU", max_length=12)
    code: str = Field(..., min_length=4, max_length=8)


class AdminWhitelistAddPayload(BaseModel):
    phone: str = Field(..., min_length=1, max_length=36)
    country: str = Field(default="RU", max_length=12)
    label: str = Field(default="", max_length=80)


class AdminBlacklistAddPayload(BaseModel):
    phone: str = Field(default="", max_length=36)
    country: str = Field(default="RU", max_length=12)
    userId: int | None = None
    displayName: str = Field(default="", max_length=120)
    reason: str = Field(default="", max_length=300)


class AdminUserRolePayload(BaseModel):
    role: str | None = Field(default=None, max_length=32)
    roles: list[str] | None = None


class AdminUserSubscriptionPayload(BaseModel):
    planId: str = Field(..., min_length=1, max_length=24)
    durationDays: int = Field(default=30, ge=1, le=3650)
    extend: bool = Field(default=False)


class AdminPhoneSubscriptionPayload(BaseModel):
    phone: str = Field(..., min_length=1, max_length=36)
    country: str = Field(default="RU", max_length=12)
    planId: str = Field(..., min_length=1, max_length=24)
    durationDays: int = Field(default=30, ge=1, le=3650)
    note: str = Field(default="", max_length=200)
    extend: bool = Field(default=False)


class AdminUserBalancePayload(BaseModel):
    deltaRub: int = Field(..., ge=-500_000, le=500_000)
    reason: str = Field(default="", max_length=240)


class AdminUserAiQuotaPayload(BaseModel):
    has5hLimit: bool | None = None
    limit5hRub: float | None = Field(default=None, ge=0.0, le=1_000_000.0)
    limit7dRub: float | None = Field(default=None, ge=0.0, le=10_000_000.0)
    addBudgetRub: float | None = Field(default=None, ge=0.0, le=10_000_000.0)
    addBudgetWindow: str = Field(default="7d", max_length=12)
    resetUsageNow: bool = False
    clearOverride: bool = False


class AdminModerateUserPayload(BaseModel):
    verified: bool | None = None
    bumped: bool | None = None
    bumpDays: int | None = Field(default=None, ge=1, le=365)
    bumpedUntil: str | None = Field(default=None, max_length=40)
    extend: bool = Field(default=False)


class AdminModerateTutorPayload(BaseModel):
    verified: bool | None = None
    bumped: bool | None = None
    tariffId: str | None = Field(default=None, max_length=32)
    bumpDays: int | None = Field(default=None, ge=1, le=365)
    bumpedUntil: str | None = Field(default=None, max_length=40)


class AdminTutorApplicationReviewPayload(BaseModel):
    status: str = Field(..., min_length=1, max_length=32)
    reviewNote: str = Field(default="", max_length=400)
    publishToCatalog: bool = Field(default=False)


class AdminRequestStatusPayload(BaseModel):
    status: str = Field(..., min_length=1, max_length=32)


class AdminPayoutStatusPayload(BaseModel):
    status: str = Field(..., min_length=1, max_length=32)


class AdminDisputeResolvePayload(BaseModel):
    action: str = Field(..., min_length=1, max_length=16)
    resolutionNote: str = Field(default="", max_length=300)


class AdminAiKeysPreviewPayload(BaseModel):
    rawText: str = Field(default="", max_length=32000)
    pool: str = Field(default="paid", max_length=24)
    baseUrl: str = Field(default="", max_length=400)
    models: str = Field(default="", max_length=1000)
    label: str = Field(default="", max_length=120)
    provider: str = Field(default="", max_length=64)


class AdminAiKeysAddPayload(BaseModel):
    rawText: str = Field(..., min_length=1, max_length=32000)
    pool: str = Field(default="paid", max_length=24)
    baseUrl: str = Field(default="", max_length=400)
    models: str = Field(default="", max_length=1000)
    label: str = Field(default="", max_length=120)
    provider: str = Field(default="", max_length=64)
    probe: bool = Field(default=True)


class AdminAiKeyTrashPayload(BaseModel):
    reason: str = Field(default="", max_length=200)


class AdminPlanLimitPayload(BaseModel):
    has5hLimit: bool | None = None
    limit5hTokens: int | None = Field(default=None, ge=0, le=5_000_000_000)
    limit7dTokens: int | None = Field(default=None, ge=0, le=50_000_000_000)
    limit5hRub: float | None = Field(default=None, ge=0.0, le=1_000_000.0)
    limit7dRub: float | None = Field(default=None, ge=0.0, le=10_000_000.0)
    baseWeeklyNormRub: float | None = Field(default=None, ge=0.0, le=1_000_000.0)
    weeklyUsagePct: float | None = Field(default=None, ge=0.0, le=500.0)
    window5hPct: float | None = Field(default=None, ge=0.0, le=100.0)
    cacheReadWeight: float | None = Field(default=None, ge=0.0, le=1.0)


class AdminPlanLimitResetPayload(BaseModel):
    planId: str | None = Field(default=None, max_length=24)


class AdminPricingSettingsPayload(BaseModel):
    discountPct: float | None = Field(default=None, ge=0.0, le=95.0)
    usdRubRate: float | None = Field(default=None, ge=10.0, le=500.0)
    rateMode: str | None = Field(default=None, max_length=16)


class AdminPricingCbrRefreshPayload(BaseModel):
    switchToCbr: bool = Field(default=True)


class AdminModelPricePayload(BaseModel):
    inputUsd: float | None = Field(default=None, ge=0.0, le=5_000.0)
    cacheReadUsd: float | None = Field(default=None, ge=0.0, le=5_000.0)
    outputUsd: float | None = Field(default=None, ge=0.0, le=20_000.0)
    inputRub: float | None = Field(default=None, ge=0.0, le=100_000.0)
    cacheReadRub: float | None = Field(default=None, ge=0.0, le=100_000.0)
    outputRub: float | None = Field(default=None, ge=0.0, le=500_000.0)


class AdminModelPriceResetPayload(BaseModel):
    modelId: str | None = Field(default=None, max_length=96)


class AdminAiModelPreviewPayload(BaseModel):
    modelId: str = Field(..., min_length=1, max_length=128)


class AdminAiModelUpsertPayload(BaseModel):
    modelId: str = Field(..., min_length=1, max_length=128)
    name: str | None = Field(default=None, max_length=120)
    apiModel: str | None = Field(default=None, max_length=128)
    provider: str | None = Field(default=None, max_length=32)
    sub: str | None = Field(default=None, max_length=64)
    badge: str | None = Field(default=None, max_length=48)
    tone: str | None = Field(default=None, max_length=24)
    requiredPlan: str | None = Field(default=None, max_length=24)
    thinkingLevels: list[str] | None = None
    defaultEffort: str | None = Field(default=None, max_length=32)
    contextWindow: int | None = Field(default=None, ge=0, le=10_000_000)
    baseUrl: str | None = Field(default=None, max_length=256)
    enabled: bool | None = None
    recommended: bool | None = None
    isDefault: bool | None = None
    sortOrder: int | None = Field(default=None, ge=-1000, le=100_000)
    inputRub: float | None = Field(default=None, ge=0.0, le=100_000.0)
    cacheReadRub: float | None = Field(default=None, ge=0.0, le=100_000.0)
    outputRub: float | None = Field(default=None, ge=0.0, le=500_000.0)


class AdminAiModelTogglePayload(BaseModel):
    modelId: str = Field(..., min_length=1, max_length=128)
    enabled: bool = Field(...)


class AdminAiModelSyncPayload(BaseModel):
    disableMissing: bool = Field(default=False)


class AdminNotificationRulePayload(BaseModel):
    enabled: bool = Field(default=True)
    leadHours: float = Field(default=24.0, ge=0.0, le=336.0)
    titleTemplate: str = Field(default="", max_length=200)
    bodyTemplate: str = Field(default="", max_length=2000)
    buttonText: str = Field(default="", max_length=64)
    buttonUrl: str = Field(default="", max_length=500)


class AdminNotificationRuleResetPayload(BaseModel):
    ruleId: str | None = Field(default="all", max_length=64)


class AdminNotificationSendPayload(BaseModel):
    channel: str = Field(default="telegram", max_length=16)
    audience: str = Field(default="self", max_length=48)
    targetUser: str = Field(default="", max_length=64)
    title: str = Field(default="", max_length=200)
    body: str = Field(..., min_length=1, max_length=2000)
    buttonText: str = Field(default="", max_length=64)
    buttonUrl: str = Field(default="", max_length=500)
    respectMute: bool = Field(default=True)


def _architecture_layers() -> list[dict[str, Any]]:
    return [
        {
            "id": "uiKit",
            "name": "@vektor-ege/ui-kit",
            "layer": "ui-kit",
            "port": 8772,
            "url": "http://127.0.0.1:8772",
            "status": "decoupled",
            "repo": "vektor-ui-kit",
            "summary": "Zero-API дизайн-система, Design Tokens, DataViz и /brandbook",
            "endpoints": ["/brandbook", "/tokens.json", "/components/kit.js"],
        },
        {
            "id": "headlessApi",
            "name": "vektor-api",
            "layer": "headless-api",
            "port": 8771,
            "url": "http://127.0.0.1:8771",
            "status": "active",
            "repo": "vektor-api",
            "summary": "Headless FastAPI (JSON / SSE / WebSocket / .ics / Admin REST)",
            "endpoints": ["/api/health/storage", "/api/admin/overview", "/docs"],
        },
        {
            "id": "spaShell",
            "name": "Preparation SPA Shell",
            "layer": "spa-shell",
            "port": 8770,
            "url": "http://127.0.0.1:8770",
            "status": "active",
            "repo": "Preparation",
            "summary": "Единая точка сборки SPA-оболочки, EGE.api клиента и модульных вьюх",
            "endpoints": ["/", "/landing", "/market", "/brandbook", "/fees"],
        },
        {
            "id": "postgres",
            "name": "PostgreSQL 17 OLTP + Outbox",
            "layer": "postgres",
            "port": 5432,
            "url": "postgresql://127.0.0.1:5432/vektor_ege",
            "status": "active",
            "repo": "vektor-postgres",
            "summary": "Схемы oltp.*, silver.*, gold.* и outbox.kafka_outbox (Envelope v1)",
            "endpoints": ["oltp.users", "oltp.tutors", "oltp.lesson_requests", "outbox.kafka_outbox"],
        },
        {
            "id": "polars",
            "name": "Polars 2.1 + DuckDB Engine",
            "layer": "polars",
            "port": None,
            "url": None,
            "status": "active",
            "repo": "vektor-polars-engine",
            "summary": "Medallion Bronze -> Silver -> Gold ZSTD Parquet (arm64, 12 потоков)",
            "endpoints": ["run-medallion", "run-sales-elt", "run-clickstream"],
        },
        {
            "id": "airflow",
            "name": "Apache Airflow 3.4.0",
            "layer": "airflow",
            "port": 8085,
            "url": "http://127.0.0.1:8085",
            "status": "active",
            "repo": "vektor-airflow",
            "summary": "3 оркестрируемых DAG (Medallion, Sales/Escrow ELT, Clickstream)",
            "endpoints": ["/api/v2/monitor/health"],
        },
        {
            "id": "grafana",
            "name": "Grafana 11.3 BI",
            "layer": "grafana",
            "port": 3000,
            "url": "http://127.0.0.1:3000",
            "status": "active",
            "repo": "vektor-grafana",
            "summary": "4 дашборда по GMV, комиссии 5%, воронке кликстрима и SLA",
            "endpoints": ["/api/health"],
        },
    ]


def _clamp_limit(limit: int, *, default: int = 100, maximum: int = 500) -> int:
    try:
        val = int(limit)
    except (TypeError, ValueError):
        return default
    return max(1, min(maximum, val))


def _extract_admin_token(request: Request) -> str:
    direct = (request.headers.get("x-admin-token") or "").strip()
    if direct:
        return direct
    auth_hdr = (request.headers.get("authorization") or "").strip()
    if auth_hdr.lower().startswith("bearer "):
        return auth_hdr[7:].strip()
    return ""


def set_admin_session_cookie(response: Response, request: Request, settings: Settings, token: str) -> None:
    response.set_cookie(
        key=settings.admin_session_cookie,
        value=token,
        max_age=settings.admin_session_ttl_sec,
        httponly=True,
        samesite="lax",
        secure=is_https(request, settings),
        path="/",
    )


def clear_admin_session_cookie(response: Response, request: Request, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.admin_session_cookie,
        httponly=True,
        samesite="lax",
        secure=is_https(request, settings),
        path="/",
    )


def _is_admin_identity_allowed(
    db: Any,
    settings: Settings,
    *,
    phone_digits: str = "",
    chat_id: str = "",
) -> tuple[bool, Any | None]:
    clean_digits = _normalize_phone_digits(phone_digits, "RU") if phone_digits else ""
    clean_chat = str(chat_id or "").strip()
    user = db.find_user_by_phone(clean_digits) if (clean_digits and hasattr(db, "find_user_by_phone")) else None
    if user is None and clean_chat and hasattr(db, "get_telegram_binding_by_chat"):
        binding = db.get_telegram_binding_by_chat(clean_chat)
        if binding and binding.get("userId") is not None:
            user = db.get_user_by_id(int(binding["userId"]))

    if not clean_digits:
        return False, user

    allowed_phones = tuple(getattr(settings, "admin_allowed_phones", ()) or ())
    if clean_digits in allowed_phones:
        return True, user

    if hasattr(db, "is_admin_phone_whitelisted") and db.is_admin_phone_whitelisted(clean_digits):
        return True, user

    return False, user


def current_admin_session(request: Request, settings: Settings) -> dict[str, Any] | None:
    cookie_name = getattr(settings, "admin_session_cookie", "pvm_admin_session") or "pvm_admin_session"
    raw_tok = (request.cookies.get(cookie_name) or "").strip()
    if not raw_tok:
        return None
    db = getattr(request.app.state, "db", None)
    if db is None or not hasattr(db, "get_oauth_state_data"):
        return None
    rec = db.get_oauth_state_data(raw_tok, "admin_web_session")
    if not rec:
        return None
    uid = rec.get("linkUserId")
    if uid is None:
        return None
    user = db.get_user_by_id(int(uid))
    if not user:
        return None
    try:
        meta = json.loads(rec.get("codeVerifier") or "{}")
        if not isinstance(meta, dict):
            meta = {}
    except ValueError:
        meta = {}
    phone_digits = str(meta.get("phoneDigits") or "")
    chat_id = str(meta.get("chatId") or "")
    allowed, _ = _is_admin_identity_allowed(db, settings, phone_digits=phone_digits, chat_id=chat_id)
    if not allowed:
        return None
    return {
        "token": raw_tok,
        "user": user,
        "phoneDigits": phone_digits,
        "chatId": chat_id,
    }


def _create_admin_bot_auth_session(
    db: Any,
    settings: Settings,
    *,
    expected_digits: str = "",
    return_origin: str = "",
) -> dict[str, Any]:
    bot_user = (settings.telegram.bot_username or "").strip().lstrip("@")
    tok = secrets.token_urlsafe(18)
    clean_origin = (return_origin or (settings.public_base_url or "").strip()).rstrip("/")
    ttl_sec = 600
    meta = {
        "status": "pending",
        "returnOrigin": clean_origin,
        "expectedDigits": str(expected_digits or ""),
        "phoneDigits": "",
        "chatId": "",
        "telegramUserId": "",
        "telegramUsername": "",
        "firstName": "",
        "error": "",
    }
    db.upsert_oauth_state_by_key(
        tok,
        "admin_telegram_bot_auth",
        json.dumps(meta, ensure_ascii=False),
        "",
        ttl_sec=ttl_sec,
        role="tutor",
        next_url="/admin",
        link_user_id=None,
    )
    return {
        "token": tok,
        "botUsername": bot_user,
        "deepLink": f"https://t.me/{bot_user}?start=admauth_{tok}" if bot_user else None,
        "expiresInSec": ttl_sec,
    }


def _finalize_admin_login(
    db: Any,
    settings: Settings,
    request: Request,
    response: Response,
    *,
    phone_digits: str,
    chat_id: str = "",
    tg_uid: str = "",
    tg_username: str = "",
    first_name: str = "",
) -> dict[str, Any]:
    clean_digits = _normalize_phone_digits(phone_digits, "RU")
    clean_chat = str(chat_id or "").strip()
    allowed, existing_user = _is_admin_identity_allowed(
        db,
        settings,
        phone_digits=clean_digits,
        chat_id=clean_chat,
    )
    if not allowed:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "admin_phone_denied",
                "message": "Этот номер телефона не входит в белый список администраторов.",
            },
        )
    clean_phone = f"+{clean_digits}"
    user = existing_user
    if user is None:
        user = db.upsert_oauth_user(
            "telegram",
            f"phone:{clean_digits}",
            display_name=(first_name or "").strip() or clean_phone,
            role="tutor",
            max_users=0,
        )
    if str(getattr(user, "role", "") or "").strip().lower() != "admin":
        if hasattr(db, "ensure_admin_role"):
            promoted = db.ensure_admin_role(user.id)
            if promoted is not None:
                user = promoted
        else:
            db.admin_set_user_role(user.id, "admin")
            refreshed = db.get_user_by_id(user.id)
            if refreshed is not None:
                user = refreshed

    claim_pending_phone_subscription(request, int(user.id), clean_digits)

    binding = None
    if clean_chat:
        binding = db.upsert_telegram_binding(
            clean_chat,
            user_id=user.id,
            telegram_user_id=tg_uid,
            telegram_username=tg_username,
            phone_digits=clean_digits,
            first_name=first_name,
        )
    elif hasattr(db, "get_telegram_binding_by_user"):
        binding = db.get_telegram_binding_by_user(user.id)

    sess_tok = db.create_session(user.id, settings.session_ttl_sec)
    set_session_cookie(response, request, settings, sess_tok)

    admin_tok = secrets.token_urlsafe(32)
    admin_meta = {
        "phoneDigits": clean_digits,
        "chatId": clean_chat or (str(binding.get("chatId") or "") if binding else ""),
    }
    db.upsert_oauth_state_by_key(
        admin_tok,
        "admin_web_session",
        json.dumps(admin_meta, ensure_ascii=False),
        "",
        ttl_sec=settings.admin_session_ttl_sec,
        role="tutor",
        next_url="/admin",
        link_user_id=user.id,
    )
    set_admin_session_cookie(response, request, settings, admin_tok)

    return {
        "ok": True,
        "authenticated": True,
        "authMode": "admin_session",
        "phone": clean_phone,
        "digits": clean_digits,
        "user": serialize_user(user, db),
        "binding": binding,
    }


def _require_admin(request: Request, settings: Settings) -> str:
    expected_token = (getattr(settings, "admin_api_token", "") or "").strip()
    candidate = _extract_admin_token(request)
    if expected_token and candidate:
        if hmac.compare_digest(candidate, expected_token):
            return "token"
        raise HTTPException(
            status_code=403,
            detail={"code": "invalid_admin_token", "message": "Неверный токен администратора."},
        )
    if current_admin_session(request, settings) is not None:
        return "admin_session"
    user = require_user(request, settings)
    is_adm = bool(getattr(user, "is_admin", False) or str(getattr(user, "role", "student") or "").lower() == "admin")
    if not is_adm:
        raise HTTPException(
            status_code=403,
            detail={"code": "admin_only", "message": "Доступ только для администратора."},
        )
    return "session"


def create_admin_router(settings: Settings) -> APIRouter:
    router = APIRouter()

    @router.get("/api/admin/auth/status")
    async def admin_auth_status(request: Request) -> dict[str, Any]:
        db = request.app.state.db
        expected_token = (getattr(settings, "admin_api_token", "") or "").strip()
        candidate = _extract_admin_token(request)
        if expected_token and candidate and hmac.compare_digest(candidate, expected_token):
            return {
                "ok": True,
                "authenticated": True,
                "authMode": "token",
                "phone": "",
                "user": None,
                "botEnabled": bool(settings.telegram.enabled),
                "botUsername": settings.telegram.bot_username,
                "demoMode": False,
                "allowlistConfigured": bool(
                    getattr(settings, "admin_allowed_phones", ())
                    or getattr(settings.telegram, "admin_chat_id", None)
                ),
            }
        adm_sess = current_admin_session(request, settings)
        if adm_sess is not None:
            digits = str(adm_sess.get("phoneDigits") or "")
            return {
                "ok": True,
                "authenticated": True,
                "authMode": "admin_session",
                "phone": f"+{digits}" if digits else "",
                "user": serialize_user(adm_sess["user"], db),
                "botEnabled": bool(settings.telegram.enabled),
                "botUsername": settings.telegram.bot_username,
                "demoMode": False,
                "allowlistConfigured": bool(
                    getattr(settings, "admin_allowed_phones", ())
                    or getattr(settings.telegram, "admin_chat_id", None)
                ),
            }
        return {
            "ok": True,
            "authenticated": False,
            "authMode": None,
            "phone": "",
            "user": None,
            "botEnabled": bool(settings.telegram.enabled),
            "botUsername": settings.telegram.bot_username,
            "demoMode": False,
            "allowlistConfigured": bool(
                getattr(settings, "admin_allowed_phones", ())
                or getattr(settings.telegram, "admin_chat_id", None)
            ),
        }

    @router.post("/api/admin/auth/phone/start")
    async def admin_auth_phone_start(
        payload: AdminPhoneAuthStartPayload,
        request: Request,
    ) -> dict[str, Any]:
        request.app.state.limiter.check(
            f"admin_auth:{client_ip(request)}",
            settings.auth_rate_limit,
            settings.auth_rate_window_sec,
        )
        digits = _normalize_phone_digits(payload.phone, payload.country)
        if not (7 <= len(digits) <= 15):
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_phone", "message": "Введите корректный номер телефона."},
            )
        db = request.app.state.db
        linked_chat = (
            db.find_telegram_chat_by_phone(digits, include_muted=True)
            if hasattr(db, "find_telegram_chat_by_phone")
            else None
        )
        allowed, _ = _is_admin_identity_allowed(
            db,
            settings,
            phone_digits=digits,
            chat_id=linked_chat or "",
        )
        if not allowed:
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "admin_phone_denied",
                    "message": "Этот номер телефона не входит в белый список администраторов.",
                },
            )

        clean_phone = payload.phone.strip() or f"+{digits}"
        tg_svc = getattr(request.app.state, "telegram", None)
        origin = resolve_bot_auth_origin(request, settings)

        if (
            settings.telegram.bot_api_enabled
            and tg_svc is not None
            and linked_chat
        ):
            code = _get_otp_store(request).send(
                f"admin:{digits}",
                "tg",
                mode="login",
                resend=bool(payload.resend),
                invite_ok=True,
                dev_demo_mode=False,
            )
            sent_bot = False
            if hasattr(tg_svc, "send_admin_otp_by_phone"):
                sent_bot = bool(await tg_svc.send_admin_otp_by_phone(digits, code))
            elif hasattr(tg_svc, "send_otp_by_phone"):
                sent_bot = bool(await tg_svc.send_otp_by_phone(digits, code))
            if sent_bot:
                bot_sess = (
                    _create_admin_bot_auth_session(db, settings, expected_digits=digits, return_origin=origin)
                    if settings.telegram.enabled
                    else None
                )
                return {
                    "ok": True,
                    "step": "code",
                    "phone": clean_phone,
                    "digits": digits,
                    "deliveredViaBot": True,
                    "botUsername": settings.telegram.bot_username,
                    "botAuthToken": bot_sess["token"] if bot_sess else None,
                    "botAuthDeepLink": bot_sess["deepLink"] if bot_sess else None,
                    "demoMode": False,
                }

        if settings.telegram.enabled:
            bot_sess = _create_admin_bot_auth_session(
                db,
                settings,
                expected_digits=digits,
                return_origin=origin,
            )
            return {
                "ok": True,
                "step": "bot_link",
                "phone": clean_phone,
                "digits": digits,
                "deliveredViaBot": False,
                "botUsername": bot_sess["botUsername"],
                "botAuthToken": bot_sess["token"],
                "botAuthDeepLink": bot_sess["deepLink"],
                "expiresInSec": bot_sess["expiresInSec"],
                "demoMode": False,
            }

        raise HTTPException(
            status_code=503,
            detail={
                "code": "telegram_not_configured",
                "message": "Telegram-бот не настроен для подтверждения входа в админ-панель.",
            },
        )

    @router.post("/api/admin/auth/phone/verify")
    async def admin_auth_phone_verify(
        payload: AdminPhoneAuthVerifyPayload,
        request: Request,
        response: Response,
    ) -> dict[str, Any]:
        request.app.state.limiter.check(
            f"admin_auth:{client_ip(request)}",
            settings.auth_rate_limit,
            settings.auth_rate_window_sec,
        )
        digits = _normalize_phone_digits(payload.phone, payload.country)
        if not (7 <= len(digits) <= 15):
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_phone", "message": "Введите корректный номер телефона."},
            )
        _get_otp_store(request).verify(f"admin:{digits}", payload.code)
        db = request.app.state.db
        chat_id = (
            db.find_telegram_chat_by_phone(digits, include_muted=True)
            if hasattr(db, "find_telegram_chat_by_phone")
            else None
        )
        return _finalize_admin_login(
            db,
            settings,
            request,
            response,
            phone_digits=digits,
            chat_id=chat_id or "",
        )

    @router.get("/api/admin/auth/bot-session/{token}")
    async def admin_auth_bot_session_status(token: str, request: Request) -> dict[str, Any]:
        rec = request.app.state.db.get_oauth_state_data(token, "admin_telegram_bot_auth")
        if not rec:
            return {"ok": True, "status": "expired"}
        try:
            meta = json.loads(rec.get("codeVerifier") or "{}")
            if not isinstance(meta, dict):
                meta = {}
        except ValueError:
            meta = {}
        status = str(meta.get("status") or "pending")
        digits = str(meta.get("phoneDigits") or "")
        if status == "denied":
            return {
                "ok": True,
                "status": "denied",
                "phone": f"+{digits}" if digits else None,
                "error": str(meta.get("error") or "Доступ в админ-панель запрещён."),
            }
        if status == "completed" and digits:
            return {
                "ok": True,
                "status": "completed",
                "phone": f"+{digits}",
                "digits": digits,
            }
        is_verified = status == "verified" and bool(digits)
        return {
            "ok": True,
            "status": "verified" if is_verified else "pending",
            "phone": f"+{digits}" if is_verified else None,
            "digits": digits if is_verified else None,
        }

    @router.post("/api/admin/auth/bot-session/{token}/complete")
    async def admin_auth_bot_session_complete(
        token: str,
        request: Request,
        response: Response,
    ) -> dict[str, Any]:
        request.app.state.limiter.check(
            f"admin_auth:{client_ip(request)}",
            settings.auth_rate_limit,
            settings.auth_rate_window_sec,
        )
        db = request.app.state.db
        rec = db.get_oauth_state_data(token, "admin_telegram_bot_auth")
        if not rec:
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "bot_auth_expired",
                    "message": "Ссылка для входа в админ-панель устарела. Запросите новую.",
                },
            )
        try:
            meta = json.loads(rec.get("codeVerifier") or "{}")
            if not isinstance(meta, dict):
                meta = {}
        except ValueError:
            meta = {}
        status = str(meta.get("status") or "pending")
        digits = str(meta.get("phoneDigits") or "")
        if status == "denied":
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "admin_phone_denied",
                    "message": str(meta.get("error") or "Этот номер не входит в список администраторов."),
                },
            )
        if status == "completed":
            adm_sess = current_admin_session(request, settings)
            if adm_sess is not None:
                return {
                    "ok": True,
                    "authenticated": True,
                    "authMode": "admin_session",
                    "phone": f"+{digits}" if digits else "",
                    "user": serialize_user(adm_sess["user"], db),
                    "alreadyCompleted": True,
                }
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "bot_auth_expired",
                    "message": "Ссылка для входа в админ-панель устарела. Запросите новую.",
                },
            )
        if status != "verified" or not digits:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "bot_auth_pending",
                    "message": "Подтверждение номера в Telegram-боте ещё не завершено.",
                },
            )
        try:
            res = _finalize_admin_login(
                db,
                settings,
                request,
                response,
                phone_digits=digits,
                chat_id=str(meta.get("chatId") or ""),
                tg_uid=str(meta.get("telegramUserId") or ""),
                tg_username=str(meta.get("telegramUsername") or ""),
                first_name=str(meta.get("firstName") or ""),
            )
        except HTTPException as exc:
            if exc.status_code == 403:
                meta_denied = dict(meta)
                meta_denied["status"] = "denied"
                meta_denied["error"] = "Этот номер телефона не входит в список администраторов."
                db.upsert_oauth_state_by_key(
                    token,
                    "admin_telegram_bot_auth",
                    json.dumps(meta_denied, ensure_ascii=False),
                    str(rec.get("redirectUri") or ""),
                    ttl_sec=120,
                    role="tutor",
                    next_url="/admin",
                    link_user_id=None,
                )
            raise
        meta_done = dict(meta)
        meta_done["status"] = "completed"
        db.upsert_oauth_state_by_key(
            token,
            "admin_telegram_bot_auth",
            json.dumps(meta_done, ensure_ascii=False),
            str(rec.get("redirectUri") or ""),
            ttl_sec=90,
            role="tutor",
            next_url="/admin",
            link_user_id=res["user"]["id"],
        )
        return res

    @router.get("/api/admin/auth/bot-session/{token}/open")
    async def admin_auth_bot_session_open(token: str, request: Request) -> RedirectResponse:
        db = request.app.state.db
        rec = db.get_oauth_state_data(token, "admin_telegram_bot_auth")
        if not rec:
            return RedirectResponse(url="/admin", status_code=302)
        try:
            meta = json.loads(rec.get("codeVerifier") or "{}")
            if not isinstance(meta, dict):
                meta = {}
        except ValueError:
            meta = {}
        if meta.get("status") == "denied":
            return RedirectResponse(url="/admin?admin_auth_error=admin_phone_denied", status_code=302)
        if meta.get("status") == "verified" and str(meta.get("phoneDigits") or ""):
            resp = RedirectResponse(url="/admin", status_code=302)
            try:
                res = _finalize_admin_login(
                    db,
                    settings,
                    request,
                    resp,
                    phone_digits=str(meta.get("phoneDigits") or ""),
                    chat_id=str(meta.get("chatId") or ""),
                    tg_uid=str(meta.get("telegramUserId") or ""),
                    tg_username=str(meta.get("telegramUsername") or ""),
                    first_name=str(meta.get("firstName") or ""),
                )
                meta_done = dict(meta)
                meta_done["status"] = "completed"
                db.upsert_oauth_state_by_key(
                    token,
                    "admin_telegram_bot_auth",
                    json.dumps(meta_done, ensure_ascii=False),
                    str(rec.get("redirectUri") or ""),
                    ttl_sec=90,
                    role="tutor",
                    next_url="/admin",
                    link_user_id=res["user"]["id"],
                )
                return resp
            except HTTPException:
                return RedirectResponse(url="/admin?admin_auth_error=admin_phone_denied", status_code=302)
        return RedirectResponse(url="/admin", status_code=302)

    @router.post("/api/admin/auth/logout")
    async def admin_auth_logout(request: Request, response: Response) -> dict[str, bool]:
        cookie_name = getattr(settings, "admin_session_cookie", "pvm_admin_session") or "pvm_admin_session"
        raw_tok = (request.cookies.get(cookie_name) or "").strip()
        if raw_tok and hasattr(request.app.state.db, "consume_oauth_state_data"):
            request.app.state.db.consume_oauth_state_data(raw_tok, "admin_web_session")
        clear_admin_session_cookie(response, request, settings)
        return {"ok": True}

    @router.get("/api/admin/whitelist")
    async def admin_list_whitelist(request: Request) -> dict[str, Any]:
        _require_admin(request, settings)
        db = request.app.state.db
        items = db.admin_list_phone_whitelist() if hasattr(db, "admin_list_phone_whitelist") else []
        env_phones = list(getattr(settings, "admin_allowed_phones", ()) or ())
        return {"ok": True, "items": items, "envPhones": env_phones}

    @router.post("/api/admin/whitelist")
    async def admin_add_whitelist(
        payload: AdminWhitelistAddPayload,
        request: Request,
    ) -> dict[str, Any]:
        auth_mode = _require_admin(request, settings)
        digits = _normalize_phone_digits(payload.phone, payload.country)
        if not (7 <= len(digits) <= 15):
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_phone", "message": "Введите корректный номер телефона (7–15 цифр)."},
            )
        adm_sess = current_admin_session(request, settings)
        actor = f"+{adm_sess['phoneDigits']}" if (adm_sess and adm_sess.get("phoneDigits")) else auth_mode
        db = request.app.state.db
        item = db.admin_add_phone_whitelist(digits, label=payload.label, added_by=actor)
        return {
            "ok": True,
            "item": item,
            "items": db.admin_list_phone_whitelist(),
            "envPhones": list(getattr(settings, "admin_allowed_phones", ()) or ()),
        }

    @router.delete("/api/admin/whitelist/{phone_digits}")
    async def admin_remove_whitelist(phone_digits: str, request: Request) -> dict[str, Any]:
        _require_admin(request, settings)
        digits = _normalize_phone_digits(phone_digits, "RU")
        db = request.app.state.db
        items = db.admin_list_phone_whitelist() if hasattr(db, "admin_list_phone_whitelist") else []
        env_phones = tuple(getattr(settings, "admin_allowed_phones", ()) or ())
        active_db_digits = [str(it.get("phoneDigits") or "") for it in items]
        if digits in active_db_digits:
            remaining = [d for d in active_db_digits if d != digits]
            if not remaining and not env_phones:
                raise HTTPException(
                    status_code=400,
                    detail={
                        "code": "last_admin_phone",
                        "message": "Нельзя удалить последний номер из белого списка администраторов.",
                    },
                )
        removed = db.admin_remove_phone_whitelist(digits)
        return {
            "ok": True,
            "removed": bool(removed),
            "items": db.admin_list_phone_whitelist(),
            "envPhones": list(env_phones),
        }

    @router.get("/api/admin/ping")
    async def admin_ping(request: Request) -> dict[str, Any]:
        auth_mode = _require_admin(request, settings)
        return {"ok": True, "authMode": auth_mode}

    @router.get("/api/admin/architecture")
    async def admin_architecture(request: Request) -> dict[str, Any]:
        _require_admin(request, settings)
        db = request.app.state.db
        storage = db.storage_health() if hasattr(db, "storage_health") else {"ok": True, "mode": "postgres", "postgres": "ok", "outboxPending": 0}
        return {
            "ok": True,
            "layers": _architecture_layers(),
            "storage": storage,
        }

    @router.get("/api/admin/overview")
    async def admin_overview(request: Request) -> dict[str, Any]:
        _require_admin(request, settings)
        return request.app.state.db.admin_overview()

    def _enrich_users_with_subscriptions(request: Request, users: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not users:
            return []
        ta_store = getattr(request.app.state, "teacher_agent_store", None)
        owner_ids = [f"user-{int(u['id'])}" for u in users if u.get("id") is not None]
        subs_map: dict[str, dict[str, Any]] = {}
        if ta_store is not None:
            if hasattr(ta_store, "list_subscriptions_for_owners"):
                subs_map = ta_store.list_subscriptions_for_owners(owner_ids)
            elif hasattr(ta_store, "get_subscription"):
                subs_map = {oid: ta_store.get_subscription(oid) for oid in owner_ids}
        free_plan = get_plan("free")
        resolved_subs: dict[str, dict[str, Any]] = {}
        for u in users:
            oid = f"user-{int(u['id'])}"
            resolved_subs[oid] = subs_map.get(oid) or {
                "ownerId": oid,
                "planId": free_plan["id"],
                "planName": free_plan["name"],
                "priceRub": 0,
                "priceFormatted": "0 ₽",
                "status": "active",
                "provider": "free",
                "startedAt": None,
                "expiresAt": None,
                "isPaid": False,
            }
        quota_map: dict[str, dict[str, Any]] = {}
        if ta_store is not None and owner_ids and hasattr(ta_store, "get_owners_quota_summaries"):
            try:
                quota_map = ta_store.get_owners_quota_summaries(owner_ids, subs_map=resolved_subs)
            except Exception:
                quota_map = {}
        plan_overrides = (
            ta_store.get_plan_limits_overrides()
            if (ta_store is not None and hasattr(ta_store, "get_plan_limits_overrides"))
            else None
        )
        pricing_settings = (
            ta_store.get_pricing_settings()
            if (ta_store is not None and hasattr(ta_store, "get_pricing_settings"))
            else None
        )
        out: list[dict[str, Any]] = []
        for u in users:
            oid = f"user-{int(u['id'])}"
            sub = resolved_subs[oid]
            ai_q = quota_map.get(oid) or build_quota_summary(
                sub["planId"],
                None,
                None,
                overrides=plan_overrides,
                pricing_settings=pricing_settings,
            )
            out.append({**u, "subscription": sub, "aiQuota": ai_q})
        return out

    @router.get("/api/admin/users")
    async def admin_users(request: Request, limit: int = 100) -> dict[str, Any]:
        _require_admin(request, settings)
        users = request.app.state.db.admin_list_users(limit=_clamp_limit(limit))
        return {"ok": True, "users": _enrich_users_with_subscriptions(request, users)}

    @router.post("/api/admin/users/{user_id}/role")
    async def admin_set_user_role(user_id: int, payload: AdminUserRolePayload, request: Request) -> dict[str, Any]:
        auth_mode = _require_admin(request, settings)
        target_roles: list[str]
        if payload.roles is not None:
            target_roles = [str(r or "").strip().lower() for r in payload.roles if str(r or "").strip()]
        elif payload.role is not None and str(payload.role).strip():
            target_roles = [str(payload.role).strip().lower()]
        else:
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_role", "message": "Укажите роль или список ролей пользователя."},
            )
        if not target_roles or any(r not in VALID_USER_ROLES for r in target_roles):
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_role", "message": "Допустимые роли: student, tutor, ai-user, admin."},
            )
        adm_sess = current_admin_session(request, settings)
        cur = current_user(request, settings)
        self_ids = {
            int(u.id)
            for u in ((adm_sess["user"] if adm_sess else None), cur)
            if u is not None and getattr(u, "id", None) is not None
        }
        db = request.app.state.db
        if auth_mode in ("session", "admin_session") and int(user_id) in self_ids and "admin" not in target_roles:
            existing_target = db.get_user_by_id(int(user_id)) if hasattr(db, "get_user_by_id") else None
            if existing_target is not None and getattr(existing_target, "is_admin", False):
                raise HTTPException(
                    status_code=400,
                    detail={"code": "cannot_demote_self", "message": "Нельзя снять роль admin с собственного аккаунта."},
                )
        if hasattr(db, "admin_set_user_roles"):
            user = db.admin_set_user_roles(user_id, target_roles)
        else:
            user = db.admin_set_user_role(user_id, target_roles[0])
        enriched = _enrich_users_with_subscriptions(request, [user])[0]
        return {"ok": True, "user": enriched}

    @router.post("/api/admin/users/{user_id}/subscription")
    async def admin_set_user_subscription(
        user_id: int,
        payload: AdminUserSubscriptionPayload,
        request: Request,
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        clean_plan = str(payload.planId or "").strip().lower()
        if clean_plan not in SUBSCRIPTION_PLANS:
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_plan", "message": "Допустимые тарифы: free, start, pro, ultra."},
            )
        if bool(payload.extend) and clean_plan == "free":
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "cannot_extend_free",
                    "message": "Сначала выберите платный тариф (Старт, Про или Максимум), чтобы продлить на месяц.",
                },
            )
        db = request.app.state.db
        uid = int(user_id)
        if hasattr(db, "get_user_by_id") and db.get_user_by_id(uid) is None:
            raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Пользователь не найден."})
        ta_store = getattr(request.app.state, "teacher_agent_store", None)
        if ta_store is None:
            raise HTTPException(status_code=503, detail={"code": "store_unavailable", "message": "Хранилище подписок не инициализировано."})
        plan = get_plan(clean_plan)
        sub = ta_store.set_subscription(
            f"user-{uid}",
            plan["id"],
            price_rub=int(plan["priceRub"]),
            provider="admin" if plan["id"] != "free" else "free",
            duration_days=int(payload.durationDays or 30),
            extend=bool(payload.extend),
        )
        users = [u for u in db.admin_list_users(limit=500) if int(u["id"]) == uid]
        enriched = _enrich_users_with_subscriptions(request, users)
        return {"ok": True, "subscription": sub, "user": enriched[0] if enriched else None}

    @router.post("/api/admin/users/{user_id}/ai-quota")
    async def admin_set_user_ai_quota(
        user_id: int,
        payload: AdminUserAiQuotaPayload,
        request: Request,
    ) -> dict[str, Any]:
        auth_mode = _require_admin(request, settings)
        db = request.app.state.db
        uid = int(user_id)
        if hasattr(db, "get_user_by_id") and db.get_user_by_id(uid) is None:
            raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Пользователь не найден."})
        ta_store = getattr(request.app.state, "teacher_agent_store", None)
        if ta_store is None or not hasattr(ta_store, "upsert_user_quota_override"):
            raise HTTPException(
                status_code=503,
                detail={"code": "store_unavailable", "message": "Хранилище лимитов не инициализировано."},
            )
        owner_id = f"user-{uid}"
        actor = _plan_limits_actor(request, auth_mode)
        granted_info: dict[str, Any] | None = None
        try:
            if payload.addBudgetRub is not None:
                cur_q = ta_store.get_owner_quota_summary(owner_id)
                grant = compute_proportional_quota_grant(
                    cur_q,
                    add_budget_rub=float(payload.addBudgetRub),
                    window=payload.addBudgetWindow,
                )
                ta_store.upsert_user_quota_override(
                    owner_id,
                    has_5h_limit=bool(grant["has5hLimit"]),
                    limit_5h_rub=float(grant["limit5hRub"]),
                    limit_7d_rub=float(grant["limit7dRub"]),
                    reset_usage_now=bool(payload.resetUsageNow),
                    clear_limits=False,
                    updated_by=actor,
                )
                granted_info = {
                    "delta5hRub": float(grant["delta5hRub"]),
                    "delta7dRub": float(grant["delta7dRub"]),
                }
            elif payload.clearOverride and not payload.resetUsageNow:
                ta_store.delete_user_quota_override(owner_id)
            else:
                ta_store.upsert_user_quota_override(
                    owner_id,
                    has_5h_limit=payload.has5hLimit,
                    limit_5h_rub=payload.limit5hRub,
                    limit_7d_rub=payload.limit7dRub,
                    reset_usage_now=bool(payload.resetUsageNow),
                    clear_limits=bool(payload.clearOverride),
                    updated_by=actor,
                )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail={"code": "invalid_quota", "message": str(exc)}) from exc

        ai_quota = ta_store.get_owner_quota_summary(owner_id)
        users = [u for u in db.admin_list_users(limit=1000) if int(u["id"]) == uid]
        enriched = _enrich_users_with_subscriptions(request, users)
        out: dict[str, Any] = {"ok": True, "aiQuota": ai_quota, "user": enriched[0] if enriched else None}
        if granted_info is not None:
            out["granted"] = granted_info
        return out

    @router.get("/api/admin/phone-subscriptions")
    async def admin_list_phone_subscriptions(request: Request) -> dict[str, Any]:
        _require_admin(request, settings)
        ta_store = getattr(request.app.state, "teacher_agent_store", None)
        if ta_store is None or not hasattr(ta_store, "list_phone_subscriptions"):
            raise HTTPException(
                status_code=503,
                detail={"code": "store_unavailable", "message": "Хранилище подписок не инициализировано."},
            )
        return {"ok": True, "items": ta_store.list_phone_subscriptions(limit=300)}

    @router.post("/api/admin/phone-subscriptions")
    async def admin_upsert_phone_subscription(
        payload: AdminPhoneSubscriptionPayload,
        request: Request,
    ) -> dict[str, Any]:
        auth_mode = _require_admin(request, settings)
        ta_store = getattr(request.app.state, "teacher_agent_store", None)
        if ta_store is None or not hasattr(ta_store, "upsert_phone_subscription"):
            raise HTTPException(
                status_code=503,
                detail={"code": "store_unavailable", "message": "Хранилище подписок не инициализировано."},
            )
        clean_plan = str(payload.planId or "").strip().lower()
        if clean_plan not in PAID_PLAN_ORDER:
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_plan", "message": "Выберите платный тариф: Старт, Про или Максимум."},
            )
        digits = ta_store._normalize_sub_phone_digits(payload.phone, payload.country)
        if not (7 <= len(digits) <= 15):
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_phone", "message": "Введите корректный номер телефона (7–15 цифр)."},
            )
        adm_sess = current_admin_session(request, settings)
        cur = current_user(request, settings)
        actor = f"+{adm_sess['phoneDigits']}" if (adm_sess and adm_sess.get("phoneDigits")) else (f"u:{cur.id}" if cur is not None else auth_mode)

        db = request.app.state.db
        existing_user = db.find_user_by_phone(digits) if hasattr(db, "find_user_by_phone") else None
        plan = get_plan(clean_plan)
        days = max(1, min(3650, int(payload.durationDays or 30)))

        if existing_user is not None:
            sub = ta_store.set_subscription(
                f"user-{existing_user.id}",
                plan["id"],
                price_rub=int(plan["priceRub"]),
                provider="admin",
                duration_days=days,
                extend=True,
            )
            for row in ta_store.list_phone_subscriptions(limit=500):
                if row.get("phoneDigits") == digits and row.get("status") == "pending":
                    ta_store.delete_phone_subscription(digits)
                    break
            return {
                "ok": True,
                "appliedImmediately": True,
                "userId": int(existing_user.id),
                "subscription": sub,
                "items": ta_store.list_phone_subscriptions(limit=300),
            }

        item = ta_store.upsert_phone_subscription(
            digits,
            plan["id"],
            country=payload.country,
            duration_days=days,
            note=payload.note,
            added_by=actor,
            extend=bool(payload.extend),
        )
        return {
            "ok": True,
            "appliedImmediately": False,
            "item": item,
            "items": ta_store.list_phone_subscriptions(limit=300),
        }

    @router.delete("/api/admin/phone-subscriptions/{phone_digits}")
    async def admin_delete_phone_subscription(phone_digits: str, request: Request) -> dict[str, Any]:
        _require_admin(request, settings)
        ta_store = getattr(request.app.state, "teacher_agent_store", None)
        if ta_store is None or not hasattr(ta_store, "delete_phone_subscription"):
            raise HTTPException(
                status_code=503,
                detail={"code": "store_unavailable", "message": "Хранилище подписок не инициализировано."},
            )
        removed = ta_store.delete_phone_subscription(phone_digits)
        return {
            "ok": True,
            "removed": bool(removed),
            "items": ta_store.list_phone_subscriptions(limit=300),
        }

    @router.post("/api/admin/users/{user_id}/balance")
    async def admin_adjust_user_balance(
        user_id: int,
        payload: AdminUserBalancePayload,
        request: Request,
    ) -> dict[str, Any]:
        auth_mode = _require_admin(request, settings)
        if int(payload.deltaRub) == 0:
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_amount", "message": "Укажите ненулевую сумму изменения баланса."},
            )
        adm_sess = current_admin_session(request, settings)
        cur = current_user(request, settings)
        actor = auth_mode
        if adm_sess and adm_sess.get("phoneDigits"):
            actor = f"+{adm_sess['phoneDigits']}"
        elif cur is not None:
            actor = f"u:{cur.id}"
        db = request.app.state.db
        uid = int(user_id)
        wallet = db.admin_adjust_wallet_balance(
            uid,
            delta_rub=int(payload.deltaRub),
            reason=payload.reason,
            actor=actor,
        )
        users = [u for u in db.admin_list_users(limit=500) if int(u["id"]) == uid]
        enriched = _enrich_users_with_subscriptions(request, users)
        return {"ok": True, "wallet": wallet, "user": enriched[0] if enriched else None}

    @router.post("/api/admin/users/{user_id}/moderate")
    async def admin_moderate_user(
        user_id: int,
        payload: AdminModerateUserPayload,
        request: Request,
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        db = request.app.state.db
        user = db.admin_moderate_user(
            int(user_id),
            verified=payload.verified,
            bumped=payload.bumped,
            bump_days=payload.bumpDays,
            bumped_until=payload.bumpedUntil,
            extend=payload.extend,
        )
        enriched = _enrich_users_with_subscriptions(request, [user])
        return {"ok": True, "user": enriched[0]}

    @router.delete("/api/admin/users/{user_id}")
    async def admin_delete_user(user_id: int, request: Request) -> dict[str, Any]:
        _require_admin(request, settings)
        adm_sess = current_admin_session(request, settings)
        cur = current_user(request, settings)
        self_ids = {
            int(u.id)
            for u in ((adm_sess["user"] if adm_sess else None), cur)
            if u is not None and getattr(u, "id", None) is not None
        }
        uid = int(user_id)
        if uid in self_ids:
            raise HTTPException(
                status_code=400,
                detail={"code": "cannot_delete_self", "message": "Нельзя удалить собственный аккаунт администратора."},
            )
        db = request.app.state.db
        target_user = db.get_user_by_id(uid) if hasattr(db, "get_user_by_id") else None
        verified_phone_digits = (
            _normalize_phone_digits(getattr(target_user, "phone", ""), "RU")
            if (target_user is not None and getattr(target_user, "phone", "") and bool(getattr(target_user, "contact_verified", False)))
            else ""
        )
        res = db.admin_delete_user(uid)
        await _cleanup_teacher_agent_owner(
            request,
            user_id=uid,
            verified_phone_digits=verified_phone_digits,
        )
        return {"ok": True, **res}

    @router.get("/api/admin/blacklist")
    async def admin_list_blacklist(request: Request, limit: int = 200) -> dict[str, Any]:
        _require_admin(request, settings)
        db = request.app.state.db
        items = db.admin_list_blacklist(limit=_clamp_limit(limit, default=200)) if hasattr(db, "admin_list_blacklist") else []
        return {"ok": True, "items": items}

    @router.post("/api/admin/blacklist")
    async def admin_add_blacklist(
        payload: AdminBlacklistAddPayload,
        request: Request,
    ) -> dict[str, Any]:
        auth_mode = _require_admin(request, settings)
        clean_phone = _normalize_phone_digits(payload.phone, payload.country) if str(payload.phone or "").strip() else ""
        if str(payload.phone or "").strip() and not (7 <= len(clean_phone) <= 15):
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_phone", "message": "Введите корректный номер телефона (7–15 цифр)."},
            )
        adm_sess = current_admin_session(request, settings)
        cur = current_user(request, settings)
        self_ids = {
            int(u.id)
            for u in ((adm_sess["user"] if adm_sess else None), cur)
            if u is not None and getattr(u, "id", None) is not None
        }
        self_phone = str((adm_sess or {}).get("phoneDigits") or "")
        if (payload.userId is not None and int(payload.userId) in self_ids) or (clean_phone and self_phone and clean_phone == self_phone):
            raise HTTPException(
                status_code=400,
                detail={"code": "cannot_blacklist_self", "message": "Нельзя добавить в чёрный список текущий аккаунт администратора."},
            )
        actor = f"+{self_phone}" if self_phone else auth_mode
        db = request.app.state.db
        item = db.admin_add_blacklist(
            phone_digits=clean_phone,
            user_id=payload.userId,
            display_name=payload.displayName,
            reason=payload.reason,
            added_by=actor,
        )
        return {"ok": True, "item": item, "items": db.admin_list_blacklist()}

    @router.delete("/api/admin/blacklist/{entry_id}")
    async def admin_remove_blacklist(entry_id: str, request: Request) -> dict[str, Any]:
        _require_admin(request, settings)
        db = request.app.state.db
        removed = db.admin_remove_blacklist(entry_id) if hasattr(db, "admin_remove_blacklist") else False
        return {
            "ok": True,
            "removed": bool(removed),
            "items": db.admin_list_blacklist() if hasattr(db, "admin_list_blacklist") else [],
        }

    @router.get("/api/admin/tutors")
    async def admin_tutors(request: Request, limit: int = 100) -> dict[str, Any]:
        _require_admin(request, settings)
        return {"ok": True, "tutors": request.app.state.db.admin_list_tutors(limit=_clamp_limit(limit))}

    @router.post("/api/admin/tutors/{tutor_id}/moderate")
    async def admin_moderate_tutor(
        tutor_id: str,
        payload: AdminModerateTutorPayload,
        request: Request,
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        tutor = request.app.state.db.admin_moderate_tutor(
            tutor_id,
            verified=payload.verified,
            bumped=payload.bumped,
            tariff_id=payload.tariffId,
            bump_days=payload.bumpDays,
            bumped_until=payload.bumpedUntil,
        )
        return {"ok": True, "tutor": tutor}

    @router.get("/api/admin/tutor-applications")
    async def admin_tutor_applications(
        request: Request,
        status: str = "all",
        limit: int = 200,
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        items = request.app.state.db.admin_list_tutor_applications(
            status=status,
            limit=_clamp_limit(limit, default=200),
        )
        return {"ok": True, "applications": items}

    @router.post("/api/admin/tutor-applications/{app_id}/review")
    async def admin_review_tutor_application(
        app_id: str,
        payload: AdminTutorApplicationReviewPayload,
        request: Request,
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        res = request.app.state.db.admin_review_tutor_application(
            app_id,
            status=payload.status,
            review_note=payload.reviewNote,
            publish_to_catalog=payload.publishToCatalog,
        )
        app_item = res["application"]
        rt = getattr(request.app.state, "realtime", None)
        if rt is not None:
            rt.publish(
                request.app.state.db,
                channel="all",
                event_type=f"admin.tutor_application.{app_item['status']}",
                title="Статус заявки преподавателя обновлён",
                message=f"{app_item['name']} · {app_item['status']}",
                payload={"applicationId": app_id, "application": app_item},
            )
        return {"ok": True, **res}

    @router.get("/api/admin/requests")
    async def admin_requests(request: Request, limit: int = 100) -> dict[str, Any]:
        _require_admin(request, settings)
        return {"ok": True, "requests": request.app.state.db.admin_list_requests(limit=_clamp_limit(limit))}

    @router.post("/api/admin/requests/{req_id}/status")
    async def admin_set_request_status(
        req_id: str,
        payload: AdminRequestStatusPayload,
        request: Request,
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        req_item = request.app.state.db.admin_set_request_status(req_id, payload.status)
        rt = getattr(request.app.state, "realtime", None)
        if rt is not None:
            rt.publish(
                request.app.state.db,
                channel="all",
                event_type=f"admin.request.{req_item.get('status', payload.status)}",
                title="Статус заявки обновлён администратором",
                message=f"{req_item.get('tutorName') or req_item.get('tutorId')} · {req_item.get('status')}",
                tutor_slug=str(req_item.get("tutorId") or "") or None,
                payload={"requestId": req_id, "booking": req_item},
            )
        return {"ok": True, "request": req_item}

    @router.get("/api/admin/payouts")
    async def admin_payouts(request: Request, limit: int = 100) -> dict[str, Any]:
        _require_admin(request, settings)
        return {"ok": True, "payouts": request.app.state.db.admin_list_payouts(limit=_clamp_limit(limit))}

    @router.post("/api/admin/payouts/{payout_id}/status")
    async def admin_set_payout_status(
        payout_id: str,
        payload: AdminPayoutStatusPayload,
        request: Request,
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        payout = request.app.state.db.admin_set_payout_status(payout_id, payload.status)
        if (
            payout.get("status") == "succeeded"
            and payout.get("npdRequested")
            and payout.get("npdStatus") in ("pending", "failed")
            and settings.payouts.active_npd_provider in ("partner", "lknpd")
        ):
            from ..npd_fns import NpdError
            from .payouts import register_payout_npd_receipt

            npd_client = getattr(request.app.state, "npd_client", None) or FnsNpdClient(
                settings.payouts,
                http_getter=lambda: getattr(request.app.state, "http", None),
            )
            try:
                await register_payout_npd_receipt(
                    request.app.state.db,
                    npd_client,
                    payout_id,
                    realtime=getattr(request.app.state, "realtime", None),
                )
                payout = request.app.state.db.get_payout(payout_id) or payout
            except NpdError:
                payout = request.app.state.db.get_payout(payout_id) or payout
        rt = getattr(request.app.state, "realtime", None)
        if rt is not None:
            rt.publish(
                request.app.state.db,
                channel="tutor",
                event_type=f"admin.payout.{payout.get('status', payload.status)}",
                title="Статус выплаты обновлён",
                message=f"{int(payout.get('amountRub') or 0)} ₽ · {payout.get('status')}",
                tutor_slug=str(payout.get("tutorId") or "") or None,
                payload={"payoutId": payout_id, "payout": payout},
            )
        return {"ok": True, "payout": payout}

    @router.get("/api/admin/disputes")
    async def admin_disputes(request: Request, limit: int = 100) -> dict[str, Any]:
        _require_admin(request, settings)
        return {"ok": True, "disputes": request.app.state.db.list_disputes(limit=_clamp_limit(limit))}

    @router.post("/api/admin/disputes/{dispute_id}/resolve")
    async def admin_resolve_dispute(
        dispute_id: str,
        payload: AdminDisputeResolvePayload,
        request: Request,
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        res = request.app.state.db.resolve_dispute(
            dispute_id,
            payload.action,
            resolution_note=payload.resolutionNote,
        )
        dsp = res["dispute"]
        rt = getattr(request.app.state, "realtime", None)
        if rt is not None:
            rt.publish(
                request.app.state.db,
                channel="all",
                event_type=f"payments.dispute.{dsp.get('status', payload.action)}",
                title="Решение по спору" if dsp.get("status") == "rejected" else "Возврат по гарантии одобрен",
                message=f"{dsp.get('tutorName') or dsp.get('tutorId')} · {int(res.get('refundedRub') or 0)} ₽",
                tutor_slug=str(dsp.get("tutorId") or "") or None,
                payload={"disputeId": dispute_id, "dispute": dsp, "refundedRub": res.get("refundedRub", 0)},
            )
        return {"ok": True, **res}

    @router.get("/api/admin/outbox")
    async def admin_outbox(request: Request, limit: int = 50) -> dict[str, Any]:
        _require_admin(request, settings)
        return {"ok": True, "events": request.app.state.db.admin_list_outbox(limit=_clamp_limit(limit, default=50))}

    @router.get("/api/admin/scheduler")
    async def admin_scheduler_status(request: Request) -> dict[str, Any]:
        _require_admin(request, settings)
        sched = getattr(request.app.state, "scheduler", None)
        if sched is None:
            return {"ok": True, "enabled": False, "running": False, "ticksTotal": 0, "totals": {}}
        return {"ok": True, **sched.status()}

    @router.post("/api/admin/scheduler/run")
    async def admin_scheduler_run(request: Request) -> dict[str, Any]:
        _require_admin(request, settings)
        sched = getattr(request.app.state, "scheduler", None)
        if sched is None:
            raise HTTPException(
                status_code=503,
                detail={"code": "scheduler_unavailable", "message": "Планировщик не инициализирован."},
            )
        result = await sched.run_once()
        return {"ok": True, "result": result, "scheduler": sched.status()}

    @router.get("/api/admin/ops")
    async def admin_ops_status(request: Request) -> dict[str, Any]:
        _require_admin(request, settings)
        backups = getattr(request.app.state, "backups", None) or BackupManager(settings)
        media_storage = getattr(request.app.state, "media_storage", None) or create_media_storage(
            settings,
            http_getter=lambda: getattr(request.app.state, "http", None),
        )
        yookassa = getattr(request.app.state, "yookassa", None) or YooKassaClient(
            settings.payments,
            http_getter=lambda: getattr(request.app.state, "http", None),
        )
        pally = getattr(request.app.state, "pally", None) or PallyClient(
            settings.payments,
            payouts_cfg=settings.payouts,
            http_getter=lambda: getattr(request.app.state, "http", None),
        )
        tbank = getattr(request.app.state, "tbank", None) or TBankClient(
            settings.payments,
            http_getter=lambda: getattr(request.app.state, "http", None),
        )
        payout_gw = getattr(request.app.state, "payout_gateway", None) or (
            pally
            if settings.payouts.active_provider == "pally"
            else YooKassaPayoutsClient(
                settings.payouts,
                http_getter=lambda: getattr(request.app.state, "http", None),
            )
        )
        npd_client = getattr(request.app.state, "npd_client", None) or FnsNpdClient(
            settings.payouts,
            http_getter=lambda: getattr(request.app.state, "http", None),
        )
        monitor = getattr(request.app.state, "monitor", None)
        limiter = getattr(request.app.state, "limiter", None)
        otp_store = getattr(request.app.state, "otp_store", None)
        otp_delivery = getattr(request.app.state, "otp_delivery", None) or OtpDeliveryService(
            settings.otp,
            http_getter=lambda: getattr(request.app.state, "http", None),
        )
        payments_st = dict(yookassa.status())
        pally_st = pally.status()
        tbank_st = tbank.status()
        payments_st.update(
            {
                "pallyConfigured": bool(pally_st.get("pallyConfigured")),
                "pallyShopIdMasked": pally_st.get("pallyShopIdMasked"),
                "pallyApiUrl": pally_st.get("pallyApiUrl"),
                "pallyPayerPaysCommission": bool(pally_st.get("pallyPayerPaysCommission")),
                "tbankConfigured": bool(tbank_st.get("tbankConfigured")),
                "tbankTerminalKeyMasked": tbank_st.get("tbankTerminalKeyMasked"),
                "tbankApiUrl": tbank_st.get("tbankApiUrl"),
                "tbankSandbox": bool(tbank_st.get("tbankSandbox")),
                "tbankLocalMock": bool(tbank_st.get("tbankLocalMock")),
                "tbankSbpQrEnabled": bool(tbank_st.get("tbankSbpQrEnabled")),
                "tbankReceiptEnabled": bool(tbank_st.get("tbankReceiptEnabled")),
                "tbankTaxation": tbank_st.get("tbankTaxation"),
                "tbankTax": tbank_st.get("tbankTax"),
                "tbankCheckWebhookIp": bool(tbank_st.get("tbankCheckWebhookIp")),
            }
        )
        payouts_st = (
            dict(pally.payout_status())
            if settings.payouts.active_provider == "pally"
            else {
                **payout_gw.status(),
                "pallyConfigured": bool(settings.payouts.pally_payouts_configured),
            }
        )
        return {
            "ok": True,
            "migrations": get_migration_status(settings),
            "backups": backups.status(),
            "media": media_storage.status(),
            "payments": payments_st,
            "payouts": payouts_st,
            "npd": npd_client.status(),
            "otpDelivery": otp_delivery.status(),
            "security": {
                "rateLimiterStore": getattr(limiter, "backend_name", "memory"),
                "otpStore": getattr(otp_store, "backend_name", "memory"),
                "demoMode": False,
            },
            "monitoring": (
                monitor.status()
                if monitor is not None
                else {
                    "enabled": False,
                    "cooldownSec": int(settings.monitoring.alert_cooldown_sec),
                    "total5xx": 0,
                    "alertsSent": 0,
                    "alertsSuppressed": 0,
                    "telegramAlertsEnabled": False,
                    "sentryEnabled": bool(settings.monitoring.sentry_dsn),
                    "sentrySent": 0,
                    "lastAlertAt": None,
                    "recentErrors": [],
                }
            ),
            "analytics": {
                "enabled": bool(settings.analytics.enabled),
                "yandexMetrikaId": settings.analytics.yandex_metrika_id,
                "webvisor": bool(settings.analytics.yandex_metrika_webvisor),
            },
            "realtime": (
                rt.status()
                if (rt := getattr(request.app.state, "realtime", None)) is not None and hasattr(rt, "status")
                else {}
            ),
            "observability": {
                "jsonLogs": bool(settings.monitoring.json_logs),
                "logLevel": settings.monitoring.log_level,
                "metricsEnabled": bool(settings.monitoring.metrics_enabled),
            },
        }

    @router.get("/metrics")
    async def prometheus_metrics(request: Request) -> Response:
        if not getattr(settings.monitoring, "metrics_enabled", True):
            raise HTTPException(
                status_code=404,
                detail={"code": "metrics_disabled", "message": "Экспорт метрик отключён."},
            )
        expected_metrics_tok = str(getattr(settings.monitoring, "metrics_token", "") or "").strip()
        if expected_metrics_tok:
            cand = (request.headers.get("x-metrics-token") or "").strip()
            if not cand:
                auth_hdr = (request.headers.get("authorization") or "").strip()
                if auth_hdr.lower().startswith("bearer "):
                    cand = auth_hdr[7:].strip()
            if not cand or not hmac.compare_digest(cand, expected_metrics_tok):
                raise HTTPException(
                    status_code=403,
                    detail={"code": "invalid_metrics_token", "message": "Неверный токен доступа к /metrics."},
                )
        else:
            _require_admin(request, settings)

        registry = getattr(request.app.state, "metrics", None)
        if not isinstance(registry, MetricsRegistry):
            registry = MetricsRegistry()
        body = registry.render_prometheus(request.app.state)
        return Response(
            content=body,
            media_type="text/plain; version=0.0.4; charset=utf-8",
            headers={"Cache-Control": "no-store"},
        )

    @router.post("/api/admin/backups/run")
    async def admin_backups_run(request: Request) -> dict[str, Any]:
        _require_admin(request, settings)
        backups = getattr(request.app.state, "backups", None)
        if backups is None:
            backups = BackupManager(settings)
            request.app.state.backups = backups
        result = await asyncio.to_thread(backups.run_backup)
        return {"ok": True, "backup": result, "backups": backups.status()}

    @router.get("/api/admin/backups/snapshots")
    async def admin_backups_snapshots(request: Request) -> dict[str, Any]:
        _require_admin(request, settings)
        backups = getattr(request.app.state, "backups", None)
        if backups is None:
            backups = BackupManager(settings)
            request.app.state.backups = backups
        snapshots = await asyncio.to_thread(backups.list_snapshots)
        st = backups.status()
        return {
            "ok": True,
            "backupEngine": st.get("backupEngine"),
            "snapshots": snapshots,
        }

    @router.post("/api/admin/monitoring/test-alert")
    async def admin_monitoring_test_alert(request: Request) -> dict[str, Any]:
        _require_admin(request, settings)
        monitor = getattr(request.app.state, "monitor", None)
        if monitor is None:
            raise HTTPException(
                status_code=503,
                detail={"code": "monitor_unavailable", "message": "Сервис мониторинга не инициализирован."},
            )
        res = await monitor.send_test_alert()
        return {"ok": True, **res, "monitoring": monitor.status()}

    def _get_key_vault(request: Request, *, require: bool = False) -> AiKeyVault | None:
        kv = getattr(request.app.state, "ai_key_vault", None)
        if kv is None:
            ta_store = getattr(request.app.state, "teacher_agent_store", None)
            if ta_store is not None:
                vault_secret = (
                    env_or_dotenv("AI_KEY_VAULT_SECRET")
                    or env_or_dotenv("SESSION_SECRET")
                    or str(getattr(settings, "session_secret", "") or "").strip()
                    or str(getattr(settings, "admin_api_token", "") or "").strip()
                    or str(getattr(settings, "database_url", "") or "").strip()
                )
                kv = AiKeyVault(
                    ta_store,
                    secret=vault_secret,
                )
                request.app.state.ai_key_vault = kv
                orch = getattr(request.app.state, "teacher_agent", None)
                if orch is not None:
                    if hasattr(orch, "key_vault") and getattr(orch, "key_vault", None) is None:
                        orch.key_vault = kv
                    dr = getattr(orch, "decision_router", None)
                    if dr is not None and getattr(dr, "key_vault", None) is None:
                        dr.key_vault = kv
        if kv is None and require:
            raise HTTPException(
                status_code=503,
                detail={"code": "vault_unavailable", "message": "Хранилище ключей PostgreSQL не инициализировано."},
            )
        return kv

    def _sync_decision_router(request: Request) -> None:
        orch = getattr(request.app.state, "teacher_agent", None)
        dr = getattr(orch, "decision_router", None) if orch is not None else None
        if dr is not None and hasattr(dr, "_sync_key_pool"):
            dr._sync_key_pool()

    def _collect_gateway_live_state(request: Request) -> tuple[Any, Any, Any]:
        ta_cfg = getattr(request.app.state, "teacher_agent_config", None)
        orch = getattr(request.app.state, "teacher_agent", None)
        monitor = getattr(request.app.state, "new_api_monitor", None)
        if monitor is None and ta_cfg is not None:
            monitor = NewApiChannelMonitor(
                base_url=ta_cfg.new_api_base_url,
                admin_token=ta_cfg.new_api_admin_token,
                user_id=ta_cfg.new_api_user_id,
                min_healthy_ratio=ta_cfg.new_api_alert_min_healthy_ratio,
            )
            request.app.state.new_api_monitor = monitor
        decision_pool_status = (
            orch.decision_router.key_pool.status()
            if (orch is not None and hasattr(orch, "decision_router") and hasattr(orch.decision_router, "key_pool"))
            else {"totalKeys": 0, "availableKeys": 0, "cooledDownKeys": 0, "totalRequests": 0, "totalRateLimited": 0, "slots": []}
        )
        return ta_cfg, monitor, decision_pool_status

    @router.get("/api/admin/ai-gateway")
    async def admin_ai_gateway_status(request: Request) -> dict[str, Any]:
        _require_admin(request, settings)
        ta_cfg, monitor, decision_pool_status = _collect_gateway_live_state(request)
        http = getattr(request.app.state, "http", None)
        channels_summary = (
            await monitor.fetch_summary(client=http)
            if monitor is not None
            else {"configured": False, "ok": False, "totalChannels": 0, "enabledChannels": 0, "models": {}, "channels": []}
        )
        gw_enabled = bool(ta_cfg and ta_cfg.new_api_base_url and ta_cfg.new_api_api_key)
        kv = _get_key_vault(request)
        vault_keys = kv.list_keys() if kv is not None else []
        vault_pool_summary = kv.pool_summary() if kv is not None else None
        smart_caps = estimate_smart_key_capacity(
            channels_summary=channels_summary,
            decision_pool_status=decision_pool_status,
            ta_cfg=ta_cfg,
            ai_cfg=settings.ai,
            vault_keys=vault_keys,
            vault_pool_summary=vault_pool_summary,
        )
        return {
            "ok": True,
            "gateway": {
                "enabled": gw_enabled,
                "baseUrl": (ta_cfg.new_api_base_url or "") if ta_cfg is not None else "",
                "retryAttempts": int(ta_cfg.new_api_retry_attempts) if ta_cfg is not None else 2,
                "modelsCount": len(ta_cfg.model_specs) if ta_cfg is not None else 0,
            },
            "telemetry": GATEWAY_TELEMETRY.snapshot(),
            "decisionKeyPool": decision_pool_status,
            "channels": channels_summary,
            "smartKeyCapacity": smart_caps,
        }

    @router.get("/api/admin/ai-analytics")
    async def admin_ai_analytics(
        request: Request,
        window: str = "24h",
        model: str = "all",
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        ta_cfg, monitor, decision_pool_status = _collect_gateway_live_state(request)
        ta_store = getattr(request.app.state, "teacher_agent_store", None)
        await _ensure_fresh_cbr_rate(request, ta_store, force=False)
        http = getattr(request.app.state, "http", None)
        channels_summary = (
            await monitor.fetch_summary(client=http)
            if monitor is not None
            else {"configured": False, "ok": False, "totalChannels": 0, "enabledChannels": 0, "models": {}, "channels": []}
        )
        kv = _get_key_vault(request)
        vault_keys = kv.list_keys() if kv is not None else []
        vault_pool_summary = kv.pool_summary() if kv is not None else None
        live_cat = resolve_live_model_catalog(
            ta_cfg,
            ta_store,
            key_vault=kv,
            new_api_channels=channels_summary,
            include_disabled=True,
        )
        active_cat_entries = [m for m in live_cat.all_entries if isinstance(m, dict) and m.get("enabled", True)]
        payload = await build_ai_analytics_payload(
            ta_store=ta_store,
            db=request.app.state.db,
            ta_cfg=ta_cfg,
            ai_cfg=settings.ai,
            channels_summary=channels_summary,
            decision_pool_status=decision_pool_status,
            vault_keys=vault_keys,
            vault_pool_summary=vault_pool_summary,
            active_catalog_entries=active_cat_entries,
            window=window,
            model_filter=model,
            http_client=http,
        )
        pricing_settings = (
            ta_store.get_pricing_settings()
            if (ta_store is not None and hasattr(ta_store, "get_pricing_settings"))
            else normalize_pricing_settings(None)
        )
        plan_limits = (
            ta_store.list_plan_limits()
            if (ta_store is not None and hasattr(ta_store, "list_plan_limits"))
            else list_plan_limits_config(pricing_settings=pricing_settings)
        )
        model_prices = (
            ta_store.list_model_prices(
                extra_models=live_cat.all_entries,
                plan_overrides=live_cat.required_plans,
            )
            if (ta_store is not None and hasattr(ta_store, "list_model_prices"))
            else list_model_prices_config(
                extra_models=live_cat.all_entries,
                plan_overrides=live_cat.required_plans,
                usd_rub_rate=pricing_settings["usdRubRate"],
            )
        )
        return {
            "ok": True,
            **payload,
            "modelCatalog": live_cat.all_entries,
            "defaultModelId": live_cat.default_model_id,
            "providerMeta": PROVIDER_META,
            "planLimits": plan_limits,
            "modelPrices": model_prices,
            "pricingSettings": pricing_settings,
            "usdRubRate": pricing_settings["usdRubRate"],
        }

    @router.get("/api/admin/ai-keys")
    async def admin_ai_keys_list(
        request: Request,
        pool: str = "all",
        status: str = "all",
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        kv = _get_key_vault(request, require=True)
        assert kv is not None
        pool_filter = None if str(pool or "all").strip().lower() in {"", "all"} else normalize_pool(pool)
        status_clean = str(status or "all").strip().lower()
        status_filter = None if status_clean in {"", "all"} else status_clean
        all_keys = kv.list_keys(pool=pool_filter, status=status_filter)
        return {
            "ok": True,
            "poolSummary": kv.pool_summary(),
            "keys": all_keys,
            "activeKeys": [k for k in all_keys if k.get("status") != "trash"],
            "unusedKeys": [k for k in all_keys if k.get("status") == "trash"],
        }

    @router.post("/api/admin/ai-keys/preview")
    async def admin_ai_keys_preview(
        payload: AdminAiKeysPreviewPayload,
        request: Request,
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        kv = _get_key_vault(request)
        if kv is not None:
            items = kv.preview_keys(
                payload.rawText,
                pool=payload.pool,
                base_url=payload.baseUrl,
                models=payload.models,
                label=payload.label,
                provider=payload.provider,
            )
        else:
            parsed = parse_smart_key_input(
                payload.rawText,
                pool=payload.pool,
                base_url_override=payload.baseUrl,
                models_override=payload.models,
                label_override=payload.label,
                provider_override=payload.provider,
            )
            items = [
                {
                    "pool": it["pool"],
                    "poolLabel": POOL_LABELS.get(it["pool"], it["pool"]),
                    "keyMasked": it["keyMasked"],
                    "provider": it["provider"],
                    "providerLabel": it["providerLabel"],
                    "baseUrl": it["baseUrl"],
                    "models": it["models"],
                    "label": it["label"],
                    "duplicate": False,
                    "existingStatus": None,
                }
                for it in parsed
            ]
        return {
            "ok": True,
            "count": len(items),
            "duplicates": sum(1 for it in items if it.get("duplicate")),
            "items": items,
        }

    @router.post("/api/admin/ai-keys")
    async def admin_ai_keys_add(
        payload: AdminAiKeysAddPayload,
        request: Request,
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        kv = _get_key_vault(request, require=True)
        assert kv is not None
        http = getattr(request.app.state, "http", None)
        res = await kv.add_keys(
            payload.rawText,
            pool=payload.pool,
            base_url=payload.baseUrl,
            models=payload.models,
            label=payload.label,
            provider=payload.provider,
            probe=payload.probe,
            http_client=http,
        )
        if res["added"] == 0 and res["trashedOnAdd"] == 0 and res["duplicates"] == 0:
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "no_keys_recognized",
                    "message": "Не удалось распознать ни одного API-ключа. Вставьте ключ (AIza..., sk-...), блок .env или JSON.",
                },
            )
        _sync_decision_router(request)
        return {
            "ok": True,
            **res,
            "poolSummary": kv.pool_summary(),
        }

    @router.post("/api/admin/ai-keys/trash/clear")
    async def admin_ai_keys_clear_trash(
        request: Request,
        pool: str = "all",
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        kv = _get_key_vault(request, require=True)
        assert kv is not None
        pool_filter = None if str(pool or "all").strip().lower() in {"", "all"} else normalize_pool(pool)
        deleted = kv.clear_trash(pool=pool_filter)
        _sync_decision_router(request)
        return {
            "ok": True,
            "deleted": deleted,
            "poolSummary": kv.pool_summary(),
        }

    @router.post("/api/admin/ai-keys/{key_id}/probe")
    async def admin_ai_key_probe(
        key_id: str,
        request: Request,
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        kv = _get_key_vault(request, require=True)
        assert kv is not None
        http = getattr(request.app.state, "http", None)
        try:
            res = await kv.probe_stored_key(key_id, http_client=http)
        except LookupError as exc:
            raise HTTPException(
                status_code=404,
                detail={"code": "key_not_found", "message": str(exc)},
            ) from exc
        _sync_decision_router(request)
        return {
            "ok": True,
            **res,
            "poolSummary": kv.pool_summary(),
        }

    @router.post("/api/admin/ai-keys/{key_id}/trash")
    async def admin_ai_key_trash(
        key_id: str,
        request: Request,
        payload: AdminAiKeyTrashPayload | None = None,
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        kv = _get_key_vault(request, require=True)
        assert kv is not None
        reason = payload.reason if payload is not None else ""
        try:
            item = kv.trash_key(key_id, reason=reason)
        except LookupError as exc:
            raise HTTPException(
                status_code=404,
                detail={"code": "key_not_found", "message": str(exc)},
            ) from exc
        _sync_decision_router(request)
        return {
            "ok": True,
            "item": item,
            "poolSummary": kv.pool_summary(),
        }

    @router.post("/api/admin/ai-keys/{key_id}/restore")
    async def admin_ai_key_restore(
        key_id: str,
        request: Request,
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        kv = _get_key_vault(request, require=True)
        assert kv is not None
        try:
            item = kv.restore_key(key_id)
        except LookupError as exc:
            raise HTTPException(
                status_code=404,
                detail={"code": "key_not_found", "message": str(exc)},
            ) from exc
        _sync_decision_router(request)
        return {
            "ok": True,
            "item": item,
            "poolSummary": kv.pool_summary(),
        }

    @router.delete("/api/admin/ai-keys/{key_id}")
    async def admin_ai_key_delete(
        key_id: str,
        request: Request,
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        kv = _get_key_vault(request, require=True)
        assert kv is not None
        deleted = kv.delete_key(key_id)
        if not deleted:
            raise HTTPException(
                status_code=404,
                detail={"code": "key_not_found", "message": f"Ключ «{key_id}» не найден."},
            )
        _sync_decision_router(request)
        return {
            "ok": True,
            "deleted": True,
            "poolSummary": kv.pool_summary(),
        }

    def _resolve_admin_live_catalog(
        request: Request,
        *,
        channels_summary: dict[str, Any] | None = None,
    ):
        ta_cfg, monitor, _ = _collect_gateway_live_state(request)
        ta_store = getattr(request.app.state, "teacher_agent_store", None)
        kv = _get_key_vault(request)
        ch = channels_summary if channels_summary is not None else getattr(monitor, "_last_summary", None)
        return resolve_live_model_catalog(
            ta_cfg,
            ta_store,
            key_vault=kv,
            new_api_channels=ch,
            include_disabled=True,
        )

    def _admin_pricing_settings_snapshot(ta_store: Any) -> dict[str, Any]:
        if ta_store is not None and hasattr(ta_store, "get_pricing_settings"):
            return ta_store.get_pricing_settings()
        return normalize_pricing_settings(None)

    async def _ensure_fresh_cbr_rate(
        request: Request,
        ta_store: Any,
        *,
        force: bool = False,
        switch_to_cbr: bool = False,
    ) -> tuple[dict[str, Any], bool]:
        if ta_store is None or not hasattr(ta_store, "get_pricing_settings"):
            return normalize_pricing_settings(None), False
        pricing = ta_store.get_pricing_settings()
        if not force:
            allow_in_tests = bool(getattr(request.app.state, "allow_cbr_auto_refresh_in_tests", False))
            if is_pytest_running() and not allow_in_tests:
                return pricing, False
            if not should_auto_refresh_cbr(pricing.get("cbrFetchedAt")):
                return pricing, False
        fetcher = getattr(request.app.state, "cbr_rate_fetcher", None) or fetch_cbr_usd_rate
        http = getattr(request.app.state, "http", None)
        try:
            res = await fetcher(client=http, respect_error_cooldown=(not force))
        except TypeError:
            res = await fetcher(client=http)
        except Exception:
            res = None
        if isinstance(res, dict) and res.get("rate") is not None and hasattr(ta_store, "save_cbr_usd_rate"):
            try:
                updated = ta_store.save_cbr_usd_rate(
                    rate=float(res["rate"]),
                    rate_date=str(res.get("date") or ""),
                    fetched_at=str(res.get("fetchedAt") or ""),
                    switch_to_cbr=switch_to_cbr,
                )
                return updated, True
            except Exception:
                return pricing, False
        return pricing, False

    def _admin_model_prices_snapshot(request: Request, ta_store: Any) -> list[dict[str, Any]]:
        live_cat = _resolve_admin_live_catalog(request)
        if ta_store is not None and hasattr(ta_store, "list_model_prices"):
            return ta_store.list_model_prices(
                extra_models=live_cat.all_entries,
                plan_overrides=live_cat.required_plans,
            )
        pricing = _admin_pricing_settings_snapshot(ta_store)
        return list_model_prices_config(
            extra_models=live_cat.all_entries,
            plan_overrides=live_cat.required_plans,
            usd_rub_rate=pricing["usdRubRate"],
        )

    @router.get("/api/admin/ai-models")
    async def admin_ai_models_list(request: Request) -> dict[str, Any]:
        _require_admin(request, settings)
        ta_cfg, monitor, _ = _collect_gateway_live_state(request)
        http = getattr(request.app.state, "http", None)
        channels_summary = (
            await monitor.fetch_summary(client=http)
            if (monitor is not None and monitor.configured)
            else getattr(monitor, "_last_summary", None)
        )
        live_cat = _resolve_admin_live_catalog(request, channels_summary=channels_summary)
        return {
            "ok": True,
            "items": live_cat.all_entries,
            "defaultModelId": live_cat.default_model_id,
            "providerMeta": PROVIDER_META,
            "gatewayConfigured": bool(ta_cfg and ta_cfg.new_api_base_url and ta_cfg.new_api_api_key),
        }

    @router.post("/api/admin/ai-models/preview")
    async def admin_ai_models_preview(
        payload: AdminAiModelPreviewPayload,
        request: Request,
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        inferred = infer_model_metadata(payload.modelId)
        return {
            "ok": True,
            "preview": {
                "modelId": inferred["id"],
                "name": inferred["name"],
                "apiModel": inferred["id"],
                "provider": inferred["provider"],
                "providerLabel": PROVIDER_META.get(inferred["provider"], PROVIDER_META["custom"])["label"],
                "sub": inferred["sub"],
                "badge": inferred["badge"],
                "tone": inferred["tone"],
                "requiredPlan": inferred["required_plan"],
                "thinkingLevels": list(inferred["thinking_levels"]),
                "defaultEffort": inferred["default_effort"],
                "contextWindow": int(inferred["context_window"]),
            },
        }

    @router.post("/api/admin/ai-models/toggle")
    async def admin_ai_models_toggle(
        payload: AdminAiModelTogglePayload,
        request: Request,
    ) -> dict[str, Any]:
        auth_mode = _require_admin(request, settings)
        ta_store = getattr(request.app.state, "teacher_agent_store", None)
        if ta_store is None or not hasattr(ta_store, "set_model_catalog_enabled"):
            raise HTTPException(
                status_code=503,
                detail={"code": "store_unavailable", "message": "Каталог моделей PostgreSQL не инициализирован."},
            )
        try:
            ta_store.set_model_catalog_enabled(
                payload.modelId,
                payload.enabled,
                updated_by=_plan_limits_actor(request, auth_mode),
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_model_id", "message": str(exc)},
            ) from exc
        live_cat = _resolve_admin_live_catalog(request)
        return {
            "ok": True,
            "items": live_cat.all_entries,
            "defaultModelId": live_cat.default_model_id,
            "modelPrices": _admin_model_prices_snapshot(request, ta_store),
        }

    @router.post("/api/admin/ai-models/sync")
    async def admin_ai_models_sync(
        request: Request,
        payload: AdminAiModelSyncPayload | None = None,
    ) -> dict[str, Any]:
        auth_mode = _require_admin(request, settings)
        ta_cfg, monitor, _ = _collect_gateway_live_state(request)
        ta_store = getattr(request.app.state, "teacher_agent_store", None)
        if ta_store is None or not hasattr(ta_store, "upsert_model_catalog_entry"):
            raise HTTPException(
                status_code=503,
                detail={"code": "store_unavailable", "message": "Каталог моделей PostgreSQL не инициализирован."},
            )
        http = getattr(request.app.state, "http", None)
        channels_summary = (
            await monitor.fetch_summary(client=http)
            if (monitor is not None and monitor.configured)
            else getattr(monitor, "_last_summary", None)
        )
        kv = _get_key_vault(request)
        actor = _plan_limits_actor(request, auth_mode)

        discovered: dict[str, str] = {}
        if isinstance(channels_summary, dict) and isinstance(channels_summary.get("models"), dict):
            for raw_m, m_info in channels_summary["models"].items():
                clean_m = str(raw_m or "").strip()
                if clean_m and (not isinstance(m_info, dict) or int(m_info.get("enabled") or 0) > 0):
                    discovered.setdefault(clean_m.lower(), "new_api")
        if kv is not None and hasattr(kv, "list_active_keys"):
            for vk in kv.list_active_keys() or []:
                if not isinstance(vk, dict):
                    continue
                for raw_m in vk.get("models") or []:
                    clean_m = str(raw_m or "").strip()
                    if clean_m and clean_m.lower() not in {"unknown", "*"}:
                        discovered.setdefault(clean_m.lower(), "vault")

        # Сохраняем канонический регистр из источников при авто-импорте в БД.
        raw_names_by_low: dict[str, str] = {}
        if isinstance(channels_summary, dict) and isinstance(channels_summary.get("models"), dict):
            for raw_m in channels_summary["models"].keys():
                c = str(raw_m or "").strip()
                if c:
                    raw_names_by_low.setdefault(c.lower(), c)
        if kv is not None and hasattr(kv, "list_active_keys"):
            for vk in kv.list_active_keys() or []:
                if isinstance(vk, dict):
                    for raw_m in vk.get("models") or []:
                        c = str(raw_m or "").strip()
                        if c and c.lower() not in {"unknown", "*"}:
                            raw_names_by_low.setdefault(c.lower(), c)

        existing_ov = ta_store.list_model_catalog_overrides()
        builtin_low = {s.id.lower() for s in (getattr(ta_cfg, "model_specs", ()) or ())}
        added_ids: list[str] = []
        for low_m, src_name in discovered.items():
            if low_m in existing_ov or low_m in builtin_low:
                continue
            raw_m = raw_names_by_low.get(low_m, low_m)
            ta_store.upsert_model_catalog_entry(
                raw_m,
                enabled=True,
                source=src_name,
                updated_by=actor,
            )
            added_ids.append(raw_m)

        disabled_ids: list[str] = []
        if payload is not None and payload.disableMissing:
            for low_m, ov in existing_ov.items():
                if not ov.get("enabled", True):
                    continue
                if low_m in discovered or low_m in builtin_low:
                    continue
                if ov.get("source") in {"new_api", "vault"}:
                    ta_store.set_model_catalog_enabled(ov["modelId"], False, updated_by=actor)
                    disabled_ids.append(ov["modelId"])

        live_cat = resolve_live_model_catalog(
            ta_cfg,
            ta_store,
            key_vault=kv,
            new_api_channels=channels_summary,
            include_disabled=True,
        )
        return {
            "ok": True,
            "added": added_ids,
            "disabled": disabled_ids,
            "items": live_cat.all_entries,
            "defaultModelId": live_cat.default_model_id,
            "modelPrices": _admin_model_prices_snapshot(request, ta_store),
        }

    @router.post("/api/admin/ai-models")
    async def admin_ai_models_upsert(
        payload: AdminAiModelUpsertPayload,
        request: Request,
    ) -> dict[str, Any]:
        auth_mode = _require_admin(request, settings)
        ta_store = getattr(request.app.state, "teacher_agent_store", None)
        if ta_store is None or not hasattr(ta_store, "upsert_model_catalog_entry"):
            raise HTTPException(
                status_code=503,
                detail={"code": "store_unavailable", "message": "Каталог моделей PostgreSQL не инициализирован."},
            )
        actor = _plan_limits_actor(request, auth_mode)
        clean_id = str(payload.modelId or "").strip()
        try:
            saved = ta_store.upsert_model_catalog_entry(
                clean_id,
                display_name=payload.name,
                api_model=payload.apiModel,
                provider=(
                    normalize_provider_key(payload.provider, clean_id)
                    if payload.provider is not None and str(payload.provider).strip()
                    else None
                ),
                sub=payload.sub,
                badge=payload.badge,
                tone=payload.tone,
                required_plan=payload.requiredPlan,
                thinking_levels=payload.thinkingLevels,
                default_effort=payload.defaultEffort,
                context_window=payload.contextWindow,
                base_url=payload.baseUrl,
                enabled=payload.enabled,
                recommended=payload.recommended,
                is_default=payload.isDefault,
                sort_order=payload.sortOrder,
                source=None,
                updated_by=actor,
            )
            if (
                payload.inputRub is not None
                and payload.cacheReadRub is not None
                and payload.outputRub is not None
                and hasattr(ta_store, "upsert_model_price")
            ):
                ta_store.upsert_model_price(
                    clean_id,
                    input_rub=payload.inputRub,
                    cache_read_rub=payload.cacheReadRub,
                    output_rub=payload.outputRub,
                    updated_by=actor,
                )
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_model_payload", "message": str(exc)},
            ) from exc
        live_cat = _resolve_admin_live_catalog(request)
        return {
            "ok": True,
            "item": next((x for x in live_cat.all_entries if x["id"].lower() == saved["modelId"].lower()), saved),
            "items": live_cat.all_entries,
            "defaultModelId": live_cat.default_model_id,
            "modelPrices": _admin_model_prices_snapshot(request, ta_store),
        }

    @router.delete("/api/admin/ai-models/{model_id:path}")
    async def admin_ai_models_delete(
        model_id: str,
        request: Request,
    ) -> dict[str, Any]:
        auth_mode = _require_admin(request, settings)
        ta_cfg, monitor, _ = _collect_gateway_live_state(request)
        ta_store = getattr(request.app.state, "teacher_agent_store", None)
        if ta_store is None or not hasattr(ta_store, "delete_model_catalog_entry"):
            raise HTTPException(
                status_code=503,
                detail={"code": "store_unavailable", "message": "Каталог моделей PostgreSQL не инициализирован."},
            )
        clean_id = str(model_id or "").strip()
        low_id = clean_id.lower()
        actor = _plan_limits_actor(request, auth_mode)

        live_before = _resolve_admin_live_catalog(request)
        target = next((x for x in live_before.all_entries if x["id"].lower() == low_id), None)
        if target is None:
            raise HTTPException(
                status_code=404,
                detail={"code": "model_not_found", "message": f"Модель «{clean_id}» не найдена."},
            )

        kv = _get_key_vault(request)
        ch_models = ((getattr(monitor, "_last_summary", None) or {}).get("models") or {}) if monitor else {}
        in_live_source = bool(target.get("builtIn")) or any(
            str(k).strip().lower() == low_id for k in ch_models
        )
        if not in_live_source and kv is not None and hasattr(kv, "list_active_keys"):
            for vk in kv.list_active_keys() or []:
                if any(str(m).strip().lower() == low_id for m in (vk.get("models") or [])):
                    in_live_source = True
                    break

        if in_live_source:
            ta_store.set_model_catalog_enabled(target["id"], False, updated_by=actor)
            mode = "disabled"
        else:
            ta_store.delete_model_catalog_entry(clean_id)
            mode = "deleted"

        live_cat = _resolve_admin_live_catalog(request)
        return {
            "ok": True,
            "mode": mode,
            "items": live_cat.all_entries,
            "defaultModelId": live_cat.default_model_id,
            "modelPrices": _admin_model_prices_snapshot(request, ta_store),
        }

    def _plan_limits_actor(request: Request, auth_mode: str) -> str:
        adm_sess = current_admin_session(request, settings)
        cur = current_user(request, settings)
        if adm_sess and adm_sess.get("phoneDigits"):
            return f"+{adm_sess['phoneDigits']}"
        if cur is not None:
            return f"u:{cur.id}"
        return auth_mode or "admin"

    @router.get("/api/admin/plan-limits")
    async def admin_plan_limits_list(request: Request) -> dict[str, Any]:
        _require_admin(request, settings)
        ta_store = getattr(request.app.state, "teacher_agent_store", None)
        pricing, _ = await _ensure_fresh_cbr_rate(request, ta_store, force=False)
        items = (
            ta_store.list_plan_limits()
            if (ta_store is not None and hasattr(ta_store, "list_plan_limits"))
            else list_plan_limits_config(pricing_settings=pricing)
        )
        model_prices = _admin_model_prices_snapshot(request, ta_store)
        return {
            "ok": True,
            "items": items,
            "modelPrices": model_prices,
            "pricingSettings": pricing,
            "usdRubRate": pricing["usdRubRate"],
        }

    @router.post("/api/admin/plan-limits/reset")
    async def admin_plan_limits_reset(
        request: Request,
        payload: AdminPlanLimitResetPayload | None = None,
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        ta_store = getattr(request.app.state, "teacher_agent_store", None)
        if ta_store is None or not hasattr(ta_store, "reset_plan_limit"):
            raise HTTPException(
                status_code=503,
                detail={"code": "store_unavailable", "message": "Хранилище лимитов не инициализировано."},
            )
        target = str((payload.planId if payload is not None else None) or "").strip().lower() or "all"
        if target != "all" and target not in SUBSCRIPTION_PLANS:
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_plan", "message": "Допустимые тарифы: free, start, pro, ultra или all."},
            )
        items = ta_store.reset_plan_limit(None if target == "all" else target)
        pricing = _admin_pricing_settings_snapshot(ta_store)
        return {"ok": True, "items": items, "pricingSettings": pricing, "usdRubRate": pricing["usdRubRate"]}

    @router.post("/api/admin/plan-limits/{plan_id}")
    async def admin_plan_limit_update(
        plan_id: str,
        payload: AdminPlanLimitPayload,
        request: Request,
    ) -> dict[str, Any]:
        auth_mode = _require_admin(request, settings)
        clean_plan = str(plan_id or "").strip().lower()
        if clean_plan not in SUBSCRIPTION_PLANS:
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_plan", "message": "Допустимые тарифы: free, start, pro, ultra."},
            )
        ta_store = getattr(request.app.state, "teacher_agent_store", None)
        if ta_store is None or not hasattr(ta_store, "upsert_plan_limit"):
            raise HTTPException(
                status_code=503,
                detail={"code": "store_unavailable", "message": "Хранилище лимитов не инициализировано."},
            )
        try:
            item = ta_store.upsert_plan_limit(
                clean_plan,
                has_5h_limit=payload.has5hLimit,
                limit_5h_tokens=payload.limit5hTokens,
                limit_7d_tokens=payload.limit7dTokens,
                limit_5h_rub=payload.limit5hRub,
                limit_7d_rub=payload.limit7dRub,
                base_weekly_norm_rub=payload.baseWeeklyNormRub,
                weekly_usage_pct=payload.weeklyUsagePct,
                window_5h_pct=payload.window5hPct,
                cache_read_weight=payload.cacheReadWeight,
                updated_by=_plan_limits_actor(request, auth_mode),
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_plan_limit", "message": str(exc)},
            ) from exc
        pricing = _admin_pricing_settings_snapshot(ta_store)
        return {"ok": True, "item": item, "items": ta_store.list_plan_limits(), "pricingSettings": pricing}

    @router.post("/api/admin/pricing-settings")
    async def admin_pricing_settings_update(
        payload: AdminPricingSettingsPayload,
        request: Request,
    ) -> dict[str, Any]:
        auth_mode = _require_admin(request, settings)
        ta_store = getattr(request.app.state, "teacher_agent_store", None)
        if ta_store is None or not hasattr(ta_store, "upsert_pricing_settings"):
            raise HTTPException(
                status_code=503,
                detail={"code": "store_unavailable", "message": "Хранилище настроек скидки и курса не инициализировано."},
            )
        try:
            pricing = ta_store.upsert_pricing_settings(
                discount_pct=payload.discountPct,
                usd_rub_rate=payload.usdRubRate,
                rate_mode=payload.rateMode,
                updated_by=_plan_limits_actor(request, auth_mode),
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_pricing_settings", "message": str(exc)},
            ) from exc
        plan_limits = ta_store.list_plan_limits()
        return {
            "ok": True,
            "pricingSettings": pricing,
            "usdRubRate": pricing["usdRubRate"],
            "items": plan_limits,
            "planLimits": plan_limits,
            "modelPrices": _admin_model_prices_snapshot(request, ta_store),
        }

    @router.post("/api/admin/pricing-settings/refresh-cbr")
    async def admin_pricing_settings_refresh_cbr(
        request: Request,
        payload: AdminPricingCbrRefreshPayload | None = None,
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        ta_store = getattr(request.app.state, "teacher_agent_store", None)
        if ta_store is None or not hasattr(ta_store, "save_cbr_usd_rate"):
            raise HTTPException(
                status_code=503,
                detail={"code": "store_unavailable", "message": "Хранилище настроек скидки и курса не инициализировано."},
            )
        switch_to_cbr = True if payload is None else bool(payload.switchToCbr)
        pricing, refreshed = await _ensure_fresh_cbr_rate(
            request,
            ta_store,
            force=True,
            switch_to_cbr=switch_to_cbr,
        )
        if not refreshed:
            raise HTTPException(
                status_code=502,
                detail={
                    "code": "cbr_unavailable",
                    "message": "Не удалось получить официальный курс ЦБ РФ. Используется сохранённое значение.",
                },
            )
        plan_limits = ta_store.list_plan_limits()
        return {
            "ok": True,
            "refreshed": True,
            "pricingSettings": pricing,
            "usdRubRate": pricing["usdRubRate"],
            "items": plan_limits,
            "planLimits": plan_limits,
            "modelPrices": _admin_model_prices_snapshot(request, ta_store),
        }

    @router.post("/api/admin/pricing-settings/reset")
    async def admin_pricing_settings_reset(request: Request) -> dict[str, Any]:
        _require_admin(request, settings)
        ta_store = getattr(request.app.state, "teacher_agent_store", None)
        if ta_store is None or not hasattr(ta_store, "reset_pricing_settings"):
            raise HTTPException(
                status_code=503,
                detail={"code": "store_unavailable", "message": "Хранилище настроек скидки и курса не инициализировано."},
            )
        pricing = ta_store.reset_pricing_settings()
        plan_limits = ta_store.list_plan_limits()
        return {
            "ok": True,
            "pricingSettings": pricing,
            "usdRubRate": pricing["usdRubRate"],
            "items": plan_limits,
            "planLimits": plan_limits,
            "modelPrices": _admin_model_prices_snapshot(request, ta_store),
        }

    @router.get("/api/admin/model-prices")
    async def admin_model_prices_list(request: Request) -> dict[str, Any]:
        _require_admin(request, settings)
        ta_store = getattr(request.app.state, "teacher_agent_store", None)
        pricing, _ = await _ensure_fresh_cbr_rate(request, ta_store, force=False)
        items = _admin_model_prices_snapshot(request, ta_store)
        return {"ok": True, "items": items, "pricingSettings": pricing, "usdRubRate": pricing["usdRubRate"]}

    @router.post("/api/admin/model-prices/reset")
    async def admin_model_prices_reset(
        request: Request,
        payload: AdminModelPriceResetPayload | None = None,
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        ta_store = getattr(request.app.state, "teacher_agent_store", None)
        if ta_store is None or not hasattr(ta_store, "reset_model_price"):
            raise HTTPException(
                status_code=503,
                detail={"code": "store_unavailable", "message": "Хранилище прайса моделей не инициализировано."},
            )
        target = str((payload.modelId if payload is not None else None) or "").strip().lower() or "all"
        try:
            ta_store.reset_model_price(None if target == "all" else target)
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_model_id", "message": str(exc)},
            ) from exc
        pricing = _admin_pricing_settings_snapshot(ta_store)
        return {"ok": True, "items": _admin_model_prices_snapshot(request, ta_store), "usdRubRate": pricing["usdRubRate"]}

    @router.post("/api/admin/model-prices/{model_id:path}")
    async def admin_model_price_update(
        model_id: str,
        payload: AdminModelPricePayload,
        request: Request,
    ) -> dict[str, Any]:
        auth_mode = _require_admin(request, settings)
        ta_store = getattr(request.app.state, "teacher_agent_store", None)
        if ta_store is None or not hasattr(ta_store, "upsert_model_price"):
            raise HTTPException(
                status_code=503,
                detail={"code": "store_unavailable", "message": "Хранилище прайса моделей не инициализировано."},
            )
        try:
            item = ta_store.upsert_model_price(
                model_id,
                input_rub=payload.inputRub,
                cache_read_rub=payload.cacheReadRub,
                output_rub=payload.outputRub,
                input_usd=payload.inputUsd,
                cache_read_usd=payload.cacheReadUsd,
                output_usd=payload.outputUsd,
                updated_by=_plan_limits_actor(request, auth_mode),
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_model_id", "message": str(exc)},
            ) from exc
        pricing = _admin_pricing_settings_snapshot(ta_store)
        return {"ok": True, "item": item, "items": _admin_model_prices_snapshot(request, ta_store), "usdRubRate": pricing["usdRubRate"]}

    def _compute_subscription_state(sub: dict[str, Any] | None, now_utc: datetime) -> tuple[bool, float | None]:
        plan_id = str((sub or {}).get("planId") or "free").strip().lower()
        status = str((sub or {}).get("status") or "").strip().lower()
        exp_dt = parse_iso_utc((sub or {}).get("expiresAt"))
        is_paid = plan_id in {"start", "pro", "ultra"} and status == "active" and (exp_dt is None or exp_dt > now_utc)
        rem_h = ((exp_dt - now_utc).total_seconds() / 3600.0) if (is_paid and exp_dt is not None) else None
        return is_paid, rem_h

    def _resolve_admin_self_chat(request: Request) -> tuple[str, int | None]:
        db = getattr(request.app.state, "db", None)
        fallback_uid: int | None = None

        adm_sess = current_admin_session(request, settings)
        if adm_sess:
            u = adm_sess.get("user")
            uid = int(u.id) if (u is not None and getattr(u, "id", None) is not None) else None
            if uid is not None:
                fallback_uid = uid
            cid = str(adm_sess.get("chatId") or "").strip()
            if cid:
                return cid, uid
            pdig = str(adm_sess.get("phoneDigits") or "").strip()
            if pdig and db is not None and hasattr(db, "find_telegram_chat_by_phone"):
                cid = str(db.find_telegram_chat_by_phone(pdig, include_muted=True) or "").strip()
                if cid:
                    return cid, uid
            if uid is not None and db is not None and hasattr(db, "get_telegram_binding_by_user"):
                binding = db.get_telegram_binding_by_user(uid)
                cid = str((binding or {}).get("chatId") or "").strip()
                if cid:
                    return cid, uid

        cur = current_user(request, settings)
        if cur is not None:
            cuid = int(cur.id)
            if fallback_uid is None:
                fallback_uid = cuid
            if db is not None and hasattr(db, "get_telegram_binding_by_user"):
                binding = db.get_telegram_binding_by_user(cuid)
                cid = str((binding or {}).get("chatId") or "").strip()
                if cid:
                    return cid, cuid
            if getattr(cur, "phone", None) and db is not None and hasattr(db, "find_telegram_chat_by_phone"):
                pdig = _normalize_phone_digits(cur.phone, getattr(cur, "country", "RU") or "RU")
                if pdig:
                    cid = str(db.find_telegram_chat_by_phone(pdig, include_muted=True) or "").strip()
                    if cid:
                        return cid, cuid

        for phone in tuple(getattr(settings, "admin_allowed_phones", ()) or ()):
            pdig = _normalize_phone_digits(phone, "RU")
            if not pdig or db is None:
                continue
            if fallback_uid is None and hasattr(db, "find_user_by_phone"):
                u = db.find_user_by_phone(pdig)
                if u is not None and getattr(u, "id", None) is not None:
                    fallback_uid = int(u.id)
            if hasattr(db, "find_telegram_chat_by_phone"):
                cid = str(db.find_telegram_chat_by_phone(pdig, include_muted=True) or "").strip()
                if cid:
                    return cid, fallback_uid

        return "", fallback_uid

    def _build_notifications_summary(db: Any, ta_store: Any) -> dict[str, Any]:
        now_utc = datetime.now(timezone.utc)
        users = db.admin_list_users(limit=2000) if (db is not None and hasattr(db, "admin_list_users")) else []
        owner_ids = [f"user-{int(u['id'])}" for u in users if u.get("id") is not None]
        subs_map = (
            ta_store.list_subscriptions_for_owners(owner_ids)
            if (ta_store is not None and hasattr(ta_store, "list_subscriptions_for_owners") and owner_ids)
            else {}
        )
        active_paid = 0
        free_cnt = 0
        exp_24h = 0
        exp_72h = 0
        for u in users:
            uid = u.get("id")
            if uid is None:
                continue
            is_paid, rem_h = _compute_subscription_state(subs_map.get(f"user-{int(uid)}"), now_utc)
            if is_paid:
                active_paid += 1
                if rem_h is not None:
                    if 0.0 < rem_h <= 24.0:
                        exp_24h += 1
                    if 0.0 < rem_h <= 72.0:
                        exp_72h += 1
            else:
                free_cnt += 1

        tg_stats = (
            db.get_telegram_binding_stats()
            if (db is not None and hasattr(db, "get_telegram_binding_stats"))
            else {"totalBindings": 0, "activeCount": 0, "mutedCount": 0}
        )
        act_stats = (
            ta_store.summarize_notification_activity()
            if (ta_store is not None and hasattr(ta_store, "summarize_notification_activity"))
            else {"autoSent7d": 0, "autoSentTotal": 0, "campaignsTotal": 0}
        )
        return {
            "totalUsersCount": len(owner_ids),
            "activePaidCount": active_paid,
            "freeUsersCount": free_cnt,
            "expiring24hCount": exp_24h,
            "expiring72hCount": exp_72h,
            "tgTotalBindings": int(tg_stats.get("totalBindings") or 0),
            "tgActiveCount": int(tg_stats.get("activeCount") or 0),
            "tgMutedCount": int(tg_stats.get("mutedCount") or 0),
            "autoSent7d": int(act_stats.get("autoSent7d") or 0),
            "autoSentTotal": int(act_stats.get("autoSentTotal") or 0),
            "campaignsTotal": int(act_stats.get("campaignsTotal") or 0),
        }

    def _build_notifications_payload(request: Request, db: Any, ta_store: Any) -> dict[str, Any]:
        tg = getattr(request.app.state, "telegram", None)
        self_chat, _ = _resolve_admin_self_chat(request)
        return {
            "ok": True,
            "rules": ta_store.list_notification_rules(),
            "campaigns": ta_store.list_notification_campaigns(limit=50),
            "recentReminders": ta_store.list_recent_subscription_reminders(limit=50),
            "summary": _build_notifications_summary(db, ta_store),
            "botConfigured": bool(getattr(tg, "enabled", False)),
            "botUsername": (settings.telegram.bot_username or "").strip().lstrip("@"),
            "adminSelfChatLinked": bool(self_chat),
            "siteUrl": (settings.public_base_url or "").strip().rstrip("/"),
        }

    def _resolve_uid_telegram_chat(
        db: Any,
        tg: Any,
        uid: int,
        *,
        respect_mute: bool,
        user_item: dict[str, Any] | None = None,
    ) -> tuple[str, bool]:
        """Возвращает (chat_id, was_skipped_because_muted)."""
        if respect_mute:
            if tg is not None and hasattr(tg, "resolve_user_notif_chat_id"):
                cid = str(tg.resolve_user_notif_chat_id(uid) or "").strip()
                if cid:
                    return cid, False
                binding = db.get_telegram_binding_by_user(uid) if hasattr(db, "get_telegram_binding_by_user") else None
                was_muted = bool(binding and not binding.get("notificationsEnabled", True))
                return "", was_muted
            binding = db.get_telegram_binding_by_user(uid) if hasattr(db, "get_telegram_binding_by_user") else None
            if binding:
                if not binding.get("notificationsEnabled", True):
                    return "", True
                return str(binding.get("chatId") or "").strip(), False
            return "", False

        linked_tg = (user_item or {}).get("linked", {}).get("telegram", {}) if isinstance(user_item, dict) else {}
        cid = str(linked_tg.get("chatId") or "").strip()
        if cid:
            return cid, False
        if db is not None and hasattr(db, "get_telegram_binding_by_user"):
            binding = db.get_telegram_binding_by_user(uid)
            cid = str((binding or {}).get("chatId") or "").strip()
            if cid:
                return cid, False
        phone_digits = str((user_item or {}).get("phoneDigits") or "").strip() if isinstance(user_item, dict) else ""
        if not phone_digits and db is not None and hasattr(db, "get_user_by_id"):
            u_obj = db.get_user_by_id(uid)
            if u_obj is not None and getattr(u_obj, "phone", None):
                phone_digits = _normalize_phone_digits(u_obj.phone, getattr(u_obj, "country", "RU") or "RU")
        if phone_digits and db is not None and hasattr(db, "find_telegram_chat_by_phone"):
            cid = str(db.find_telegram_chat_by_phone(phone_digits, include_muted=True) or "").strip()
            if cid:
                return cid, False
        return "", False

    def _require_notifications_store(request: Request) -> Any:
        ta_store = getattr(request.app.state, "teacher_agent_store", None)
        if ta_store is None or not hasattr(ta_store, "list_notification_rules"):
            raise HTTPException(
                status_code=503,
                detail={"code": "store_unavailable", "message": "Хранилище уведомлений PostgreSQL не инициализировано."},
            )
        return ta_store

    @router.get("/api/admin/notifications")
    async def admin_notifications_state(request: Request) -> dict[str, Any]:
        _require_admin(request, settings)
        ta_store = _require_notifications_store(request)
        return _build_notifications_payload(request, request.app.state.db, ta_store)

    @router.post("/api/admin/notifications/rules/reset")
    async def admin_notifications_rules_reset(
        request: Request,
        payload: AdminNotificationRuleResetPayload | None = None,
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        ta_store = _require_notifications_store(request)
        target = str((payload.ruleId if payload is not None else None) or "").strip() or "all"
        try:
            rules = ta_store.reset_notification_rule(None if target == "all" else target)
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_rule_id", "message": str(exc)},
            ) from exc
        return {"ok": True, "rules": rules}

    @router.post("/api/admin/notifications/rules/{rule_id}")
    async def admin_notifications_rule_update(
        rule_id: str,
        payload: AdminNotificationRulePayload,
        request: Request,
    ) -> dict[str, Any]:
        auth_mode = _require_admin(request, settings)
        ta_store = _require_notifications_store(request)
        try:
            rule = ta_store.upsert_notification_rule(
                rule_id,
                enabled=payload.enabled,
                lead_hours=payload.leadHours,
                title_template=payload.titleTemplate,
                body_template=payload.bodyTemplate,
                button_text=payload.buttonText,
                button_url=payload.buttonUrl,
                updated_by=_plan_limits_actor(request, auth_mode),
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_notification_rule", "message": str(exc)},
            ) from exc
        return {"ok": True, "rule": rule, "rules": ta_store.list_notification_rules()}

    @router.post("/api/admin/notifications/send")
    async def admin_notifications_send(
        payload: AdminNotificationSendPayload,
        request: Request,
    ) -> dict[str, Any]:
        auth_mode = _require_admin(request, settings)
        ta_store = _require_notifications_store(request)
        db = request.app.state.db
        tg = getattr(request.app.state, "telegram", None)
        rt = getattr(request.app.state, "realtime", None)

        channel = str(payload.channel or "telegram").strip().lower()
        if channel not in {"telegram", "site", "both"}:
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_channel", "message": "Канал должен быть telegram, site или both."},
            )
        audience = str(payload.audience or "self").strip().lower()
        if audience not in {"self", "expiring_24h", "expiring_72h", "paid", "free", "all", "user"}:
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_audience", "message": "Неизвестная аудитория получателей."},
            )
        clean_body = str(payload.body or "").strip()[:2000]
        if not clean_body:
            raise HTTPException(
                status_code=400,
                detail={"code": "empty_body", "message": "Текст уведомления не может быть пустым."},
            )
        clean_title = str(payload.title or "").strip()[:200] or "Уведомление Вектор"
        clean_btn_text = str(payload.buttonText or "").strip()[:64]
        clean_btn_url = str(payload.buttonUrl or "").strip()[:500]
        respect_mute = bool(payload.respectMute)

        target_uids: list[int] = []
        tg_chats: list[str] = []
        skipped_tg = 0
        audience_label = audience

        if audience == "self":
            self_chat, self_uid = _resolve_admin_self_chat(request)
            if channel == "telegram" and not self_chat:
                raise HTTPException(
                    status_code=400,
                    detail={
                        "code": "admin_tg_not_linked",
                        "message": "К вашему профилю администратора не привязан Telegram-бот.",
                    },
                )
            if self_uid is not None:
                target_uids.append(self_uid)
            if self_chat:
                tg_chats.append(self_chat)
        elif audience == "user":
            raw_target = str(payload.targetUser or "").strip()
            if not raw_target:
                raise HTTPException(
                    status_code=400,
                    detail={"code": "target_user_required", "message": "Укажите ID пользователя или номер телефона."},
                )
            raw_low = raw_target.lower()
            if raw_low.startswith("user-"):
                raw_num = raw_target[5:]
            elif raw_low.startswith("u_"):
                raw_num = raw_target[2:]
            else:
                raw_num = raw_target.lstrip("#")
            target_user = None
            if raw_num.isdigit() and hasattr(db, "get_user_by_id"):
                target_user = db.get_user_by_id(int(raw_num))
            if target_user is None and hasattr(db, "find_user_by_phone"):
                pdig = _normalize_phone_digits(raw_target, "RU")
                if 7 <= len(pdig) <= 15:
                    target_user = db.find_user_by_phone(pdig)
            if target_user is None:
                raise HTTPException(
                    status_code=404,
                    detail={"code": "user_not_found", "message": "Пользователь с таким ID или телефоном не найден."},
                )
            uid = int(target_user.id)
            target_uids.append(uid)
            audience_label = f"user:{uid}"
            if channel in {"telegram", "both"}:
                cid, muted = _resolve_uid_telegram_chat(db, tg, uid, respect_mute=respect_mute)
                if cid:
                    tg_chats.append(cid)
                elif muted:
                    skipped_tg += 1
        else:
            users = db.admin_list_users(limit=2000) if hasattr(db, "admin_list_users") else []
            owner_ids = [f"user-{int(u['id'])}" for u in users if u.get("id") is not None]
            subs_map = (
                ta_store.list_subscriptions_for_owners(owner_ids)
                if (hasattr(ta_store, "list_subscriptions_for_owners") and owner_ids)
                else {}
            )
            now_utc = datetime.now(timezone.utc)
            seen_chats: set[str] = set()
            for u in users:
                uid_raw = u.get("id")
                if uid_raw is None:
                    continue
                uid = int(uid_raw)
                is_paid, rem_h = _compute_subscription_state(subs_map.get(f"user-{uid}"), now_utc)
                matches = (
                    audience == "all"
                    or (audience == "paid" and is_paid)
                    or (audience == "free" and not is_paid)
                    or (audience == "expiring_24h" and is_paid and rem_h is not None and 0.0 < rem_h <= 24.0)
                    or (audience == "expiring_72h" and is_paid and rem_h is not None and 0.0 < rem_h <= 72.0)
                )
                if not matches:
                    continue
                target_uids.append(uid)
                if channel in {"telegram", "both"}:
                    cid, muted = _resolve_uid_telegram_chat(db, tg, uid, respect_mute=respect_mute, user_item=u)
                    if cid and cid not in seen_chats:
                        seen_chats.add(cid)
                        tg_chats.append(cid)
                    elif muted:
                        skipped_tg += 1

        sent_tg = 0
        failed_tg = 0
        if channel in {"telegram", "both"} and tg_chats:
            can_send_tg = tg is not None and bool(getattr(tg, "enabled", False)) and hasattr(tg, "send_custom_notification")
            if can_send_tg:
                for chat_id in tg_chats:
                    ok = await tg.send_custom_notification(
                        chat_id,
                        title=clean_title,
                        body=clean_body,
                        button_text=clean_btn_text,
                        button_url=clean_btn_url,
                    )
                    if ok:
                        sent_tg += 1
                    else:
                        failed_tg += 1
            else:
                failed_tg = len(tg_chats)

        site_published = False
        if channel in {"site", "both"} and rt is not None and (audience == "all" or target_uids):
            notice_id = f"ntf-{secrets.token_hex(6)}"
            rt_payload = {
                "campaignId": notice_id,
                "broadcast": audience == "all",
                "targetUserIds": [] if audience == "all" else target_uids,
                "title": clean_title,
                "message": clean_body,
                "buttonText": clean_btn_text,
                "buttonUrl": clean_btn_url,
            }
            for rt_chan in ("student", "tutor"):
                rt.publish(
                    db,
                    channel=rt_chan,
                    event_type="admin.notice",
                    title=clean_title,
                    message=clean_body,
                    payload=rt_payload,
                )
            site_published = True

        recipients_total = len(tg_chats) if channel == "telegram" else max(len(target_uids), len(tg_chats))
        if audience == "self" and site_published and recipients_total == 0:
            recipients_total = 1
        sent_site = len(target_uids) if (site_published and target_uids) else (1 if site_published else 0)
        sent_total = sent_tg if channel == "telegram" else (sent_site if channel == "site" else max(sent_tg, sent_site))

        campaign = ta_store.record_notification_campaign(
            kind="manual",
            channel=channel,
            audience=audience_label,
            title=clean_title,
            body=clean_body,
            button_text=clean_btn_text,
            button_url=clean_btn_url,
            recipients_total=recipients_total,
            sent_count=sent_total,
            failed_count=failed_tg,
            created_by=_plan_limits_actor(request, auth_mode),
        )
        return {
            "ok": True,
            "campaign": campaign,
            "sentTelegram": sent_tg,
            "failedTelegram": failed_tg,
            "skippedTelegram": skipped_tg,
            "sitePublished": site_published,
            "recipientsTotal": recipients_total,
        }

    @router.post("/api/admin/notifications/run-reminders")
    async def admin_notifications_run_reminders(request: Request) -> dict[str, Any]:
        _require_admin(request, settings)
        ta_store = _require_notifications_store(request)
        sched = getattr(request.app.state, "scheduler", None)
        if sched is None or not hasattr(sched, "run_once"):
            raise HTTPException(
                status_code=503,
                detail={"code": "scheduler_unavailable", "message": "Планировщик не инициализирован."},
            )
        result = await sched.run_once()
        return {
            "ok": True,
            "result": result,
            "recentReminders": ta_store.list_recent_subscription_reminders(limit=50),
            "summary": _build_notifications_summary(request.app.state.db, ta_store),
        }

    return router
