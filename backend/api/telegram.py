"""Headless API роуты Telegram-бота: статус, токен привязки, уведомления, Login Widget и webhook."""

from __future__ import annotations

import hmac
import json
import secrets
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

from ..config import Settings
from ..telegram_bot import verify_telegram_login_widget
from .auth_docs import (
    append_auth_error,
    append_query_param,
    claim_pending_phone_subscription,
    client_ip,
    current_user,
    normalize_oauth_role,
    require_user,
    sanitize_next_url,
    serialize_user,
    set_session_cookie,
)


class TelegramNotifyPayload(BaseModel):
    enabled: bool = Field(default=True)


class TelegramLoginPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: int = Field(..., ge=1)
    auth_date: int = Field(..., ge=1)
    hash: str = Field(..., min_length=16, max_length=128)
    first_name: str = Field(default="", max_length=64)
    last_name: str = Field(default="", max_length=64)
    username: str = Field(default="", max_length=64)
    photo_url: str = Field(default="", max_length=500)
    role: str = Field(default="student", max_length=16)
    mode: str = Field(default="", max_length=16)


class TelegramBotAuthStartPayload(BaseModel):
    role: str = Field(default="student", max_length=16)
    mode: str = Field(default="login", max_length=16)
    phone: str = Field(default="", max_length=36)
    country: str = Field(default="RU", max_length=8)
    inviteCode: str = Field(default="", max_length=64)


def resolve_bot_auth_origin(request: Request, settings: Settings) -> str:
    """Возвращает безопасный origin текущего браузера (localhost/127.0.0.1, public_base_url или admin_public_url)."""
    pub = (getattr(settings, "public_base_url", None) or "").strip().rstrip("/")
    admin_pub = (getattr(settings, "admin_public_url", None) or "").strip().rstrip("/")
    pub_parts = urlsplit(pub) if pub else None
    admin_parts = urlsplit(admin_pub) if admin_pub else None
    candidates = [
        (request.headers.get("origin") or "").strip(),
        f"{request.url.scheme}://{request.url.netloc}",
    ]
    for raw in candidates:
        if not raw:
            continue
        parts = urlsplit(raw)
        host = (parts.hostname or "").lower()
        if parts.scheme in ("http", "https") and host in ("127.0.0.1", "localhost"):
            return f"{parts.scheme}://{parts.netloc}"
        if pub_parts and parts.scheme == pub_parts.scheme and parts.netloc == pub_parts.netloc:
            return f"{parts.scheme}://{parts.netloc}"
        if admin_parts and parts.scheme == admin_parts.scheme and parts.netloc == admin_parts.netloc:
            return f"{parts.scheme}://{parts.netloc}"
    if admin_pub and str(request.url.path or "").startswith("/api/admin/"):
        return admin_pub
    return pub or admin_pub or "http://127.0.0.1:8788"


def create_bot_auth_session_record(
    db: Any,
    settings: Settings,
    *,
    role: str = "student",
    mode: str = "login",
    link_user_id: int | None = None,
    expected_digits: str = "",
    return_origin: str = "",
    next_url: str = "",
) -> dict[str, Any]:
    """Создаёт временную сессию авторизации/подтверждения номера через собственного Telegram-бота."""
    bot_user = (settings.telegram.bot_username or "").strip().lstrip("@")
    tok = secrets.token_urlsafe(18)
    clean_role = normalize_oauth_role(role)
    clean_mode = "register" if (mode or "").strip().lower() == "register" else "login"
    clean_next = sanitize_next_url(next_url or ("/tutor" if clean_role == "tutor" else "/"))
    clean_origin = (return_origin or (settings.public_base_url or "").strip()).rstrip("/")
    ttl_sec = 600
    meta = {
        "status": "pending",
        "mode": clean_mode,
        "role": clean_role,
        "returnOrigin": clean_origin,
        "expectedDigits": str(expected_digits or ""),
        "phoneDigits": "",
        "chatId": "",
        "telegramUserId": "",
        "telegramUsername": "",
        "firstName": "",
    }
    db.upsert_oauth_state_by_key(
        tok,
        "telegram_bot_auth",
        json.dumps(meta, ensure_ascii=False),
        "",
        ttl_sec=ttl_sec,
        role=clean_role,
        next_url=clean_next,
        link_user_id=link_user_id,
    )
    return {
        "token": tok,
        "botUsername": bot_user,
        "deepLink": f"https://t.me/{bot_user}?start=auth_{tok}" if bot_user else None,
        "expiresInSec": ttl_sec,
    }


async def send_telegram_to_user(
    db: Any,
    telegram: Any | None,
    user_id: int | None,
    text: str,
) -> bool:
    """Отправляет Telegram-уведомление пользователю по user_id, если привязка активна и уведомления включены."""
    if telegram is None or not user_id or db is None:
        return False
    try:
        binding = db.get_telegram_binding_by_user(int(user_id))
        chat_id = binding.get("chatId") if binding else None
        if not chat_id or not binding.get("notificationsEnabled", True):
            return False
        await telegram._safe_send(chat_id, text)
        return True
    except Exception:
        return False


def _complete_bot_auth_record(
    db: Any,
    settings: Settings,
    request: Request,
    response: Response,
    token: str,
    rec: dict[str, Any],
    meta: dict[str, Any],
) -> dict[str, Any]:
    """Завершает подтверждённую ботом сессию: привязывает/создаёт аккаунт, ставит cookie и помечает токен completed."""
    digits = str(meta.get("phoneDigits") or "")
    chat_id = str(meta.get("chatId") or "").strip()
    tg_uid = str(meta.get("telegramUserId") or "").strip()
    tg_username = str(meta.get("telegramUsername") or "").strip()
    first_name = str(meta.get("firstName") or "").strip()
    role = normalize_oauth_role(str(meta.get("role") or rec.get("role") or "student"))
    cur = current_user(request, settings)
    link_uid = rec.get("linkUserId") or (cur.id if cur else None)
    clean_phone = f"+{digits}"

    existing_user = db.get_user_by_id(int(link_uid)) if link_uid else None
    if existing_user is not None:
        existing_user = db.mark_phone_verified(
            existing_user.id,
            clean_phone,
            phone_digits=digits,
            channel="tg",
        )
        claim_pending_phone_subscription(request, int(existing_user.id), digits)
        meta_done = dict(meta)
        meta_done["status"] = "completed"
        db.upsert_oauth_state_by_key(
            token,
            "telegram_bot_auth",
            json.dumps(meta_done, ensure_ascii=False),
            str(rec.get("redirectUri") or ""),
            ttl_sec=90,
            role=role,
            next_url=str(rec.get("nextUrl") or "/"),
            link_user_id=link_uid,
        )
        if tg_uid and hasattr(db, "link_oauth_identity"):
            try:
                db.link_oauth_identity(existing_user.id, "telegram", f"tg:{tg_uid}")
            except Exception:
                pass
        binding = (
            db.upsert_telegram_binding(
                chat_id,
                user_id=existing_user.id,
                telegram_user_id=tg_uid,
                telegram_username=tg_username,
                phone_digits=digits,
                first_name=first_name,
            )
            if chat_id
            else None
        )
        return {
            "ok": True,
            "verified": True,
            "user": serialize_user(existing_user, db),
            "phone": clean_phone,
            "digits": digits,
            "channel": "tg",
            "binding": binding,
        }

    meta_done = dict(meta)
    meta_done["status"] = "completed"
    db.upsert_oauth_state_by_key(
        token,
        "telegram_bot_auth",
        json.dumps(meta_done, ensure_ascii=False),
        str(rec.get("redirectUri") or ""),
        ttl_sec=90,
        role=role,
        next_url=str(rec.get("nextUrl") or "/"),
        link_user_id=link_uid,
    )

    user = db.upsert_oauth_user(
        "telegram",
        f"phone:{digits}",
        display_name=first_name or clean_phone,
        role=role,
        max_users=settings.max_users,
    )
    user = db.mark_phone_verified(
        user.id,
        clean_phone,
        phone_digits=digits,
        channel="tg",
    )
    claim_pending_phone_subscription(request, int(user.id), digits)
    binding = (
        db.upsert_telegram_binding(
            chat_id,
            user_id=user.id,
            telegram_user_id=tg_uid,
            telegram_username=tg_username,
            phone_digits=digits,
            first_name=first_name,
        )
        if chat_id
        else None
    )
    sess_tok = db.create_session(user.id, settings.session_ttl_sec)
    set_session_cookie(response, request, settings, sess_tok)
    return {
        "ok": True,
        "user": serialize_user(user, db),
        "phone": clean_phone,
        "digits": digits,
        "channel": "tg",
        "binding": binding,
    }


def create_telegram_router(settings: Settings) -> APIRouter:
    router = APIRouter()

    @router.get("/api/telegram/status")
    async def telegram_status(request: Request) -> dict[str, Any]:
        user = current_user(request, settings)
        binding = request.app.state.db.get_telegram_binding_by_user(user.id) if user else None
        return {
            "ok": True,
            "enabled": settings.telegram.enabled,
            "botApiEnabled": settings.telegram.bot_api_enabled,
            "botUsername": settings.telegram.bot_username,
            "linked": bool(binding),
            "binding": binding,
        }

    @router.post("/api/telegram/link-token")
    async def telegram_link_token(request: Request) -> dict[str, Any]:
        user = require_user(request, settings)
        ttl_sec = 900
        token = request.app.state.db.create_telegram_link_token(user.id, ttl_sec=ttl_sec)
        bot = settings.telegram.bot_username
        return {
            "ok": True,
            "token": token,
            "botUsername": bot,
            "deepLink": f"https://t.me/{bot}?start=link_{token}" if bot else None,
            "expiresInSec": ttl_sec,
        }

    @router.delete("/api/telegram/binding")
    async def telegram_unlink(request: Request) -> dict[str, Any]:
        user = require_user(request, settings)
        unlinked = request.app.state.db.unlink_telegram_binding(user.id)
        return {"ok": True, "unlinked": bool(unlinked)}

    @router.patch("/api/telegram/notifications")
    async def telegram_notifications(
        payload: TelegramNotifyPayload,
        request: Request,
    ) -> dict[str, Any]:
        user = require_user(request, settings)
        binding = request.app.state.db.set_telegram_notifications(
            user.id, bool(payload.enabled), by_user=True
        )
        if not binding:
            raise HTTPException(
                status_code=404,
                detail={"code": "telegram_not_linked", "message": "Telegram-бот ещё не привязан к аккаунту."},
            )
        return {"ok": True, "binding": binding}

    @router.post("/api/auth/telegram/login")
    async def telegram_login(
        payload: TelegramLoginPayload,
        request: Request,
        response: Response,
    ) -> dict[str, Any]:
        request.app.state.limiter.check(
            f"auth:{client_ip(request)}",
            settings.auth_rate_limit,
            settings.auth_rate_window_sec,
        )
        bot_token = (settings.telegram.bot_token or "").strip()
        if not bot_token:
            raise HTTPException(
                status_code=503,
                detail={"code": "telegram_not_configured", "message": "Вход через Telegram не настроен на сервере."},
            )
        raw = payload.model_dump()
        role = normalize_oauth_role(str(raw.pop("role", "student") or "student"))
        mode = str(raw.pop("mode", "") or "").strip().lower()
        raw.pop("next", None)
        try:
            tg = verify_telegram_login_widget(raw, bot_token)
        except ValueError as exc:
            code = str(exc)
            if code == "auth_expired":
                raise HTTPException(
                    status_code=400,
                    detail={"code": "auth_expired", "message": "Срок авторизации Telegram истёк. Повторите вход."},
                ) from exc
            if code == "invalid_signature":
                raise HTTPException(
                    status_code=403,
                    detail={"code": "invalid_signature", "message": "Неверная подпись Telegram Login."},
                ) from exc
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_payload", "message": "Некорректные данные входа Telegram."},
            ) from exc

        if mode == "link":
            cur = current_user(request, settings)
            if not cur:
                raise HTTPException(
                    status_code=401,
                    detail={
                        "code": "oauth_link_auth",
                        "message": "Чтобы привязать Telegram, сначала войдите в аккаунт.",
                    },
                )
            user = request.app.state.db.link_oauth_identity(
                cur.id,
                "telegram",
                f"tg:{tg['id']}",
                avatar_url=tg["photo_url"],
            )
            binding = request.app.state.db.upsert_telegram_binding(
                str(tg["id"]),
                user_id=user.id,
                telegram_user_id=str(tg["id"]),
                telegram_username=tg["username"],
                first_name=tg["first_name"],
            )
            return {
                "ok": True,
                "linked": True,
                "user": serialize_user(user, request.app.state.db),
                "binding": binding,
            }

        user = request.app.state.db.upsert_oauth_user(
            "telegram",
            f"tg:{tg['id']}",
            display_name=tg["display_name"],
            avatar_url=tg["photo_url"],
            role=role,
            max_users=settings.max_users,
        )
        binding = request.app.state.db.upsert_telegram_binding(
            str(tg["id"]),
            user_id=user.id,
            telegram_user_id=str(tg["id"]),
            telegram_username=tg["username"],
            first_name=tg["first_name"],
        )
        token = request.app.state.db.create_session(user.id, settings.session_ttl_sec)
        set_session_cookie(response, request, settings, token)
        return {"ok": True, "user": serialize_user(user, request.app.state.db), "binding": binding}

    @router.get("/api/auth/telegram/callback")
    async def telegram_callback(request: Request) -> RedirectResponse:
        request.app.state.limiter.check(
            f"auth:{client_ip(request)}",
            settings.auth_rate_limit,
            settings.auth_rate_window_sec,
        )
        raw = dict(request.query_params)
        clean_role = normalize_oauth_role(raw.pop("role", "student"))
        mode = str(raw.pop("mode", "") or "").strip().lower()
        default_next = "/tutor" if clean_role == "tutor" else "/"
        clean_next = sanitize_next_url(raw.pop("next", ""), default_url=default_next)

        bot_token = (settings.telegram.bot_token or "").strip()
        if not bot_token:
            return RedirectResponse(url=append_auth_error(clean_next, "telegram_not_configured"), status_code=302)

        try:
            tg = verify_telegram_login_widget(raw, bot_token)
        except ValueError as exc:
            err_code = "telegram_expired" if str(exc) == "auth_expired" else "telegram_invalid"
            return RedirectResponse(url=append_auth_error(clean_next, err_code), status_code=302)

        if mode == "link":
            cur = current_user(request, settings)
            if not cur:
                return RedirectResponse(url=append_auth_error(clean_next, "oauth_link_auth"), status_code=302)
            try:
                user = request.app.state.db.link_oauth_identity(
                    cur.id,
                    "telegram",
                    f"tg:{tg['id']}",
                    avatar_url=tg["photo_url"],
                )
            except Exception as exc:
                err_code = getattr(exc, "code", None)
                if err_code in ("telegram_already_linked", "invalid_email", "not_found"):
                    return RedirectResponse(url=append_auth_error(clean_next, str(err_code)), status_code=302)
                raise
            request.app.state.db.upsert_telegram_binding(
                str(tg["id"]),
                user_id=user.id,
                telegram_user_id=str(tg["id"]),
                telegram_username=tg["username"],
                first_name=tg["first_name"],
            )
            return RedirectResponse(url=append_query_param(clean_next, "linked", "telegram"), status_code=302)

        try:
            user = request.app.state.db.upsert_oauth_user(
                "telegram",
                f"tg:{tg['id']}",
                display_name=tg["display_name"],
                avatar_url=tg["photo_url"],
                role=clean_role,
                max_users=settings.max_users,
            )
        except Exception as exc:
            err_code = getattr(exc, "code", None)
            if err_code in ("user_limit", "invalid_email"):
                return RedirectResponse(url=append_auth_error(clean_next, str(err_code)), status_code=302)
            raise

        request.app.state.db.upsert_telegram_binding(
            str(tg["id"]),
            user_id=user.id,
            telegram_user_id=str(tg["id"]),
            telegram_username=tg["username"],
            first_name=tg["first_name"],
        )
        token = request.app.state.db.create_session(user.id, settings.session_ttl_sec)
        resp = RedirectResponse(url=clean_next, status_code=302)
        set_session_cookie(resp, request, settings, token)
        return resp

    @router.post("/api/telegram/webhook")
    async def telegram_webhook(request: Request) -> dict[str, Any]:
        expected_secret = (settings.telegram.webhook_secret or "").strip()
        if not expected_secret:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "webhook_secret_not_configured",
                    "message": "TELEGRAM_WEBHOOK_SECRET не настроен на сервере.",
                },
            )
        got_secret = (request.headers.get("x-telegram-bot-api-secret-token") or "").strip()
        if not got_secret or not hmac.compare_digest(got_secret, expected_secret):
            raise HTTPException(
                status_code=403,
                detail={"code": "invalid_webhook_secret", "message": "Forbidden"},
            )
        try:
            update = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail={"code": "invalid_json", "message": "Invalid JSON"}) from exc

        tg_svc = getattr(request.app.state, "telegram", None)
        if tg_svc is None:
            return {"ok": False, "handled": False}
        res = await tg_svc.handle_update(update if isinstance(update, dict) else {})
        return {"ok": True, **res}

    @router.post("/api/auth/telegram/bot-session")
    async def telegram_bot_auth_start(
        payload: TelegramBotAuthStartPayload,
        request: Request,
    ) -> dict[str, Any]:
        request.app.state.limiter.check(
            f"auth:{client_ip(request)}",
            settings.auth_rate_limit,
            settings.auth_rate_window_sec,
        )
        if not settings.telegram.enabled:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "telegram_not_configured",
                    "message": "Telegram-бот ещё не настроен на сервере.",
                },
            )
        mode = "register" if (payload.mode or "").strip().lower() == "register" else "login"
        if settings.invite_code and mode == "register":
            if not hmac.compare_digest(payload.inviteCode.strip(), settings.invite_code):
                raise HTTPException(
                    status_code=403,
                    detail={"code": "invalid_invite", "message": "Неверный код приглашения."},
                )
        cur = current_user(request, settings)
        clean_role = normalize_oauth_role(payload.role)
        expected_digits = "".join(ch for ch in (payload.phone or "") if ch.isdigit())[:15]
        sess = create_bot_auth_session_record(
            request.app.state.db,
            settings,
            role=clean_role,
            mode=mode,
            link_user_id=cur.id if cur else None,
            expected_digits=expected_digits,
            return_origin=resolve_bot_auth_origin(request, settings),
            next_url="/tutor" if clean_role == "tutor" else "/",
        )
        return {"ok": True, **sess}

    @router.get("/api/auth/telegram/bot-session/{token}")
    async def telegram_bot_auth_status(token: str, request: Request) -> dict[str, Any]:
        rec = request.app.state.db.get_oauth_state_data(token, "telegram_bot_auth")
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

    @router.get("/api/auth/telegram/bot-session/{token}/open")
    async def telegram_bot_auth_open(token: str, request: Request) -> RedirectResponse:
        db = request.app.state.db
        rec = db.get_oauth_state_data(token, "telegram_bot_auth")
        if not rec:
            return RedirectResponse(url="/", status_code=302)
        try:
            meta = json.loads(rec.get("codeVerifier") or "{}")
            if not isinstance(meta, dict):
                meta = {}
        except ValueError:
            meta = {}
        target_next = sanitize_next_url(str(rec.get("nextUrl") or "/"))
        resp = RedirectResponse(url=target_next, status_code=302)
        if meta.get("status") == "verified" and str(meta.get("phoneDigits") or ""):
            _complete_bot_auth_record(db, settings, request, resp, token, rec, meta)
        return resp

    @router.post("/api/auth/telegram/bot-session/{token}/complete")
    async def telegram_bot_auth_complete(
        token: str,
        request: Request,
        response: Response,
    ) -> dict[str, Any]:
        request.app.state.limiter.check(
            f"auth:{client_ip(request)}",
            settings.auth_rate_limit,
            settings.auth_rate_window_sec,
        )
        db = request.app.state.db
        rec = db.get_oauth_state_data(token, "telegram_bot_auth")
        if not rec:
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "bot_auth_expired",
                    "message": "Ссылка для входа через Telegram-бота устарела. Запросите новую.",
                },
            )
        try:
            meta = json.loads(rec.get("codeVerifier") or "{}")
            if not isinstance(meta, dict):
                meta = {}
        except ValueError:
            meta = {}
        digits = str(meta.get("phoneDigits") or "")
        if meta.get("status") == "completed":
            cur = current_user(request, settings)
            if cur is not None:
                return {
                    "ok": True,
                    "user": serialize_user(cur, db),
                    "phone": f"+{digits}" if digits else "",
                    "digits": digits,
                    "channel": "tg",
                    "alreadyCompleted": True,
                }
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "bot_auth_expired",
                    "message": "Ссылка для входа через Telegram-бота устарела. Запросите новую.",
                },
            )
        if meta.get("status") != "verified" or not digits:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "bot_auth_pending",
                    "message": "Подтверждение номера в Telegram-боте ещё не завершено.",
                },
            )
        return _complete_bot_auth_record(db, settings, request, response, token, rec, meta)

    return router
