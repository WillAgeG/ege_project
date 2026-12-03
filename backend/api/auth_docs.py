"""Headless API роуты здоровья, аутентификации, документов и ИИ-прокси."""

from __future__ import annotations

import base64
from collections import deque
import hashlib
import hmac
import ipaddress
import logging
from pathlib import Path
import re
import secrets
import threading
import time
from typing import Any, Callable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import APIRouter, Body, HTTPException, Request, Response
from fastapi.responses import RedirectResponse, StreamingResponse
import httpx
from pydantic import BaseModel, Field

from .. import fast_json as json
from ..fast_json import FastORJSONResponse

from ..ai import AIError, complete_ai_json, stream_ai_text
from ..config import Settings
from ..llm_gateway import build_session_cache_key
from ..otp_delivery import OtpDeliveryService
from databases.common import User, hash_token

logger = logging.getLogger("vektor.auth")


async def _cleanup_teacher_agent_owner(
    request: Request,
    *,
    user_id: int,
    verified_phone_digits: str = "",
) -> dict[str, Any]:
    """Полностью удаляет данные, фоновые задачи, файлы и песочницу `teacher_agent` для user_id."""
    owner_id = f"user-{int(user_id)}"
    ta_store = getattr(request.app.state, "teacher_agent_store", None)
    if ta_store is None:
        return {"cleaned": False, "skipped": True, "removedFiles": 0}

    ta_runner = getattr(request.app.state, "ta_automation_runner", None)
    dsh_worker = getattr(request.app.state, "dsh_worker", None)
    ta_cfg = getattr(request.app.state, "teacher_agent_config", None)

    if ta_runner is not None and hasattr(ta_runner, "cancel_owner_jobs"):
        try:
            await ta_runner.cancel_owner_jobs(owner_id)
        except Exception:
            logger.exception("Failed to cancel teacher_agent jobs for %s", owner_id)

    if dsh_worker is not None and hasattr(dsh_worker, "cleanup_owner"):
        try:
            dsh_worker.cleanup_owner(owner_id)
        except Exception:
            logger.exception("Failed to cleanup dsh_worker state for %s", owner_id)

    db_ok = True
    removed_paths: list[str] = []
    artifact_refs: list[dict[str, Any]] = []
    if hasattr(ta_store, "collect_owner_artifact_refs"):
        try:
            artifact_refs = ta_store.collect_owner_artifact_refs(owner_id)
        except Exception:
            artifact_refs = []
            logger.exception("Failed to collect teacher_agent artifact refs for %s", owner_id)
    try:
        removed_paths = ta_store.clear_owner_data(
            owner_id,
            include_account_data=True,
            user_id=int(user_id),
            phone_digits=verified_phone_digits or None,
        )
    except Exception:
        db_ok = False
        removed_paths = []
        logger.exception("Failed to clear teacher_agent DB data for %s", owner_id)

    allowed_roots: list[Path] = []
    data_dir = getattr(ta_store, "data_dir", None)
    if data_dir is not None:
        allowed_roots.append(Path(data_dir).resolve())
    if ta_cfg is not None and getattr(ta_cfg, "presentations_dir", None) is not None:
        allowed_roots.append(Path(ta_cfg.presentations_dir).resolve())
    if dsh_worker is not None and getattr(getattr(dsh_worker, "config", None), "root_dir", None) is not None:
        allowed_roots.append(Path(dsh_worker.config.root_dir).resolve())

    removed_files = 0
    for raw_fp in removed_paths:
        try:
            p = Path(str(raw_fp))
            if p.is_symlink():
                continue
            p_res = p.resolve()
            if not any(p_res.is_relative_to(root) for root in allowed_roots):
                continue
            if p_res.is_file():
                p_res.unlink(missing_ok=True)
                removed_files += 1
        except OSError:
            continue

    ta_artifact_storage = getattr(request.app.state, "ta_artifact_storage", None)
    media_storage = getattr(request.app.state, "media_storage", None)
    if artifact_refs:
        for ref in artifact_refs:
            try:
                had_s3 = bool(ref.get("s3Bucket") and ref.get("s3Key"))
                if ta_artifact_storage is not None:
                    await ta_artifact_storage.delete_artifact_blob(
                        ref,
                        kind=str(ref.get("kind") or "file"),
                        allowed_root=Path(data_dir) if data_dir is not None else None,
                    )
                    if had_s3:
                        removed_files += 1
                elif media_storage is not None and had_s3:
                    await media_storage.delete_object(ref["s3Bucket"], ref["s3Key"])
                    removed_files += 1
            except Exception:
                logger.exception("Failed to cleanup S3 artifact for %s", owner_id)

    if data_dir is not None:
        try:
            from ..teacher_agent.chunk_uploads import ChunkUploadManager

            up_stats = ChunkUploadManager(Path(data_dir) / "course_files").clear_owner_uploads(owner_id)
            removed_files += int(up_stats.get("filesRemoved") or 0)
        except Exception:
            logger.exception("Failed to clear uploaded course files for %s", owner_id)

    return {"cleaned": db_ok, "removedFiles": removed_files}


class RateLimiter:
    """Ограничение частоты запросов (sliding-window в БД при наличии store либо fallback в памяти)."""

    def __init__(self, db_getter: Callable[[], Any] | None = None) -> None:
        self._db_getter = db_getter
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _db(self) -> Any | None:
        if self._db_getter is None:
            return None
        try:
            db = self._db_getter()
        except Exception:
            return None
        return db if (db is not None and hasattr(db, "check_rate_limit")) else None

    @property
    def backend_name(self) -> str:
        return "database" if self._db() is not None else "memory"

    def check(self, key: str, limit: int, window_sec: int) -> None:
        db = self._db()
        if db is not None:
            allowed, _ = db.check_rate_limit(key, limit, window_sec)
            if not allowed:
                raise HTTPException(
                    status_code=429,
                    detail={"code": "rate_limited", "message": "Слишком много запросов. Подожди немного."},
                )
            return

        now = time.time()
        cutoff = now - window_sec
        with self._lock:
            if len(self._hits) > 2048:
                stale_keys: list[str] = []
                for k, dq in self._hits.items():
                    while dq and dq[0] <= cutoff:
                        dq.popleft()
                    if not dq:
                        stale_keys.append(k)
                for k in stale_keys:
                    self._hits.pop(k, None)
            q = self._hits.get(key)
            if q is not None:
                while q and q[0] <= cutoff:
                    q.popleft()
                if not q:
                    self._hits.pop(key, None)
                    q = None
            if q is None:
                q = deque()
                self._hits[key] = q
            if len(q) >= limit:
                raise HTTPException(
                    status_code=429,
                    detail={"code": "rate_limited", "message": "Слишком много запросов. Подожди немного."},
                )
            q.append(now)


class AuthPayload(BaseModel):
    username: str = Field(..., min_length=1, max_length=254)
    password: str = Field(..., min_length=1, max_length=256)
    email: str = Field(default="", max_length=254)
    displayName: str = Field(default="", max_length=64)
    inviteCode: str = Field(default="", max_length=128)
    role: str = Field(default="student", max_length=16)


class PhoneOtpSendPayload(BaseModel):
    phone: str = Field(..., min_length=1, max_length=36)
    country: str = Field(default="RU", max_length=12)
    channel: str = Field(default="wa", max_length=16)
    mode: str = Field(default="login", max_length=16)
    role: str = Field(default="student", max_length=16)
    inviteCode: str = Field(default="", max_length=128)
    resend: bool = Field(default=False)


class PhoneOtpVerifyPayload(BaseModel):
    phone: str = Field(..., min_length=1, max_length=36)
    country: str = Field(default="RU", max_length=12)
    channel: str = Field(default="wa", max_length=16)
    code: str = Field(..., min_length=4, max_length=8)
    role: str = Field(default="student", max_length=16)
    inviteCode: str = Field(default="", max_length=128)
    authProvider: str = Field(default="phone", max_length=24)
    displayName: str = Field(default="", max_length=64)


class PhoneDirectSavePayload(BaseModel):
    phone: str = Field(..., min_length=1, max_length=36)
    country: str = Field(default="RU", max_length=12)


class PhoneOtpStore:
    """Потокобезопасное хранилище 4-значных кодов подтверждения для WhatsApp и Telegram (БД или память)."""

    def __init__(
        self,
        ttl_sec: int = 600,
        max_attempts: int = 5,
        db_getter: Callable[[], Any] | None = None,
    ) -> None:
        self._ttl_sec = ttl_sec
        self._max_attempts = max_attempts
        self._db_getter = db_getter
        self._records: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def _db(self) -> Any | None:
        if self._db_getter is None:
            return None
        try:
            db = self._db_getter()
        except Exception:
            return None
        needed = ("get_phone_otp", "upsert_phone_otp", "verify_and_consume_phone_otp")
        return db if (db is not None and all(hasattr(db, m) for m in needed)) else None

    @property
    def backend_name(self) -> str:
        return "database" if self._db() is not None else "memory"

    @staticmethod
    def _otp_hash(digits: str, code: str) -> str:
        return hash_token(f"otp:{digits}:{code}")

    def _prune_locked(self, now: float) -> None:
        if len(self._records) <= 2048:
            return
        expired = [k for k, v in self._records.items() if float(v.get("expires_at", 0)) <= now]
        for k in expired:
            self._records.pop(k, None)

    def send(
        self,
        digits: str,
        channel: str,
        *,
        mode: str = "login",
        resend: bool = False,
        invite_ok: bool = False,
        dev_demo_mode: bool = False,
    ) -> str:
        del dev_demo_mode
        db = self._db()
        if db is not None:
            prev = db.get_phone_otp(digits)
            prev_hash = str(prev.get("codeHash") or "") if resend and prev else ""
            while True:
                code = f"{secrets.randbelow(10000):04d}"
                if not prev_hash or not hmac.compare_digest(self._otp_hash(digits, code), prev_hash):
                    break
            db.upsert_phone_otp(
                digits,
                code_hash=self._otp_hash(digits, code),
                channel=channel,
                mode=mode,
                invite_ok=invite_ok,
                ttl_sec=self._ttl_sec,
            )
            return code

        now = time.time()
        with self._lock:
            self._prune_locked(now)
            prev = self._records.get(digits)
            prev_code = str(prev.get("code") or "") if resend and prev else ""
            while True:
                code = f"{secrets.randbelow(10000):04d}"
                if code != prev_code:
                    break
            self._records[digits] = {
                "code": code,
                "channel": channel,
                "mode": mode,
                "invite_ok": invite_ok,
                "attempts": 0,
                "expires_at": now + self._ttl_sec,
            }
            return code

    def verify(
        self,
        digits: str,
        code: str,
        *,
        server_invite: str = "",
        invite_code: str = "",
    ) -> dict[str, Any]:
        clean_code = re.sub(r"\D+", "", str(code or ""))
        db = self._db()
        if db is not None:
            cand_hash = self._otp_hash(digits, clean_code) if len(clean_code) == 4 else ""
            status, rec = db.verify_and_consume_phone_otp(
                digits,
                cand_hash,
                max_attempts=self._max_attempts,
                server_invite=server_invite,
                invite_code=invite_code,
            )
            if status == "expired":
                raise HTTPException(
                    status_code=400,
                    detail={
                        "code": "otp_expired",
                        "message": "Сначала запроси 4-значный код в WhatsApp или Telegram.",
                    },
                )
            if status == "max_attempts":
                raise HTTPException(
                    status_code=429,
                    detail={
                        "code": "otp_attempts",
                        "message": "Слишком много неверных попыток. Запроси новый код.",
                    },
                )
            if status == "invalid_invite":
                raise HTTPException(
                    status_code=403,
                    detail={"code": "invalid_invite", "message": "Неверный код приглашения."},
                )
            if status != "ok" or not rec:
                raise HTTPException(
                    status_code=400,
                    detail={
                        "code": "invalid_code",
                        "message": "Неверный код подтверждения. Проверьте сообщение в WhatsApp или Telegram.",
                    },
                )
            return rec

        now = time.time()
        with self._lock:
            rec = self._records.get(digits)
            if not rec or float(rec.get("expires_at", 0)) <= now:
                self._records.pop(digits, None)
                raise HTTPException(
                    status_code=400,
                    detail={
                        "code": "otp_expired",
                        "message": "Сначала запроси 4-значный код в WhatsApp или Telegram.",
                    },
                )
            rec["attempts"] = int(rec.get("attempts", 0)) + 1
            if rec["attempts"] > self._max_attempts:
                self._records.pop(digits, None)
                raise HTTPException(
                    status_code=429,
                    detail={
                        "code": "otp_attempts",
                        "message": "Слишком много неверных попыток. Запроси новый код.",
                    },
                )
            if len(clean_code) != 4 or not hmac.compare_digest(clean_code, str(rec["code"])):
                raise HTTPException(
                    status_code=400,
                    detail={
                        "code": "invalid_code",
                        "message": "Неверный код подтверждения. Проверьте сообщение в WhatsApp или Telegram.",
                    },
                )
            if server_invite and rec.get("mode") == "register" and not rec.get("invite_ok"):
                if not hmac.compare_digest((invite_code or "").strip(), server_invite):
                    raise HTTPException(
                        status_code=403,
                        detail={"code": "invalid_invite", "message": "Неверный код приглашения."},
                    )
            self._records.pop(digits, None)
            return dict(rec)


def _normalize_phone_digits(raw_phone: str, country: str = "RU") -> str:
    digits = re.sub(r"\D+", "", str(raw_phone or ""))
    c = (country or "RU").strip().upper()
    if c == "RU" and len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    return digits


def _normalize_otp_channel(raw_channel: str) -> str:
    ch = (raw_channel or "wa").strip().lower()
    if ch in ("tg", "telegram"):
        return "tg"
    if ch in ("sms", "phone"):
        return "sms"
    return "wa"


def _otp_channel_name(channel: str) -> str:
    if channel == "tg":
        return "Telegram"
    if channel == "sms":
        return "SMS"
    return "WhatsApp"


def _otp_delivery_error_message(error_code: str | None) -> str:
    err = str(error_code or "").upper()
    if "PHONE_NUMBER_INVALID" in err:
        return "Некорректный номер телефона для Telegram. Проверьте формат (+7 ...)."
    if "PHONE_NUMBER_NOT_FOUND" in err or "NO_TELEGRAM" in err:
        return "К этому номеру не привязан аккаунт Telegram. Попробуйте другой номер или SMS."
    if "FLOOD_WAIT" in err:
        return "Слишком много запросов кода. Подождите минуту и попробуйте снова."
    if "BALANCE_NOT_ENOUGH" in err:
        return "Временно недоступна отправка кодов в Telegram (недостаточно средств на балансе шлюза)."
    if "ACCESS_TOKEN_INVALID" in err or "UNAUTHORIZED" in err:
        return "Ошибка настройки Telegram Gateway (проверьте токен)."
    if "SENDER_USERNAME" in err:
        return "Ошибка настройки отправителя Telegram Gateway (проверьте TELEGRAM_GATEWAY_SENDER_USERNAME)."
    return "Не удалось доставить код подтверждения. Попробуйте другой канал (Telegram / WhatsApp / SMS) или повторите позже."


class AIRequestPayload(BaseModel):
    mode: str = Field(default="text")
    messages: str | list[dict[str, Any]]
    modelTier: str | None = Field(default=None)


_DEFAULT_TRUSTED_PROXIES = (
    "127.0.0.1/32",
    "::1/128",
    "10.0.0.0/8",
    "100.64.0.0/10",
    "172.16.0.0/12",
    "192.168.0.0/16",
)


def _normalize_ip_literal(raw: str | None) -> str | None:
    candidate = str(raw or "").strip().split("%", 1)[0]
    if not candidate:
        return None
    if candidate.startswith("[") and "]" in candidate:
        candidate = candidate[1:candidate.index("]")]
    elif candidate.count(":") == 1 and "." in candidate:
        candidate = candidate.split(":", 1)[0]
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


def _trusted_proxy_networks(settings: Settings | None = None) -> list[ipaddress._BaseNetwork]:
    raw_items = getattr(settings, "trusted_proxy_ips", None) or _DEFAULT_TRUSTED_PROXIES
    nets: list[ipaddress._BaseNetwork] = []
    for item in raw_items:
        txt = str(item or "").strip()
        if not txt or txt == "testclient":
            continue
        try:
            nets.append(ipaddress.ip_network(txt, strict=False))
        except ValueError:
            continue
    return nets


def is_trusted_proxy_peer(peer_host: str | None, settings: Settings | None = None) -> bool:
    peer = str(peer_host or "").strip()
    if not peer:
        return False
    if peer == "testclient":
        return True
    norm = _normalize_ip_literal(peer)
    if not norm:
        return False
    addr = ipaddress.ip_address(norm)
    return any(addr in net for net in _trusted_proxy_networks(settings))


def _resolve_request_settings(request: Request, settings: Settings | None = None) -> Settings | None:
    if settings is not None:
        return settings
    app_obj = getattr(request, "app", None)
    state_obj = getattr(app_obj, "state", None)
    return getattr(state_obj, "settings", None)


def client_ip(request: Request, settings: Settings | None = None) -> str:
    eff_settings = _resolve_request_settings(request, settings)
    peer_raw = (request.client.host if request.client else "") or "unknown"
    if not is_trusted_proxy_peer(peer_raw, eff_settings):
        return _normalize_ip_literal(peer_raw) or peer_raw

    xff = request.headers.get("x-forwarded-for", "")
    if xff:
        nets = _trusted_proxy_networks(eff_settings)
        valid_ips = [ip for part in xff.split(",") if (ip := _normalize_ip_literal(part))]
        for ip_str in reversed(valid_ips):
            addr = ipaddress.ip_address(ip_str)
            if not any(addr in net for net in nets):
                return ip_str
        if valid_ips:
            return valid_ips[-1]

    x_real = _normalize_ip_literal(request.headers.get("x-real-ip"))
    if x_real:
        return x_real
    return _normalize_ip_literal(peer_raw) or peer_raw


def is_https(request: Request, settings: Settings | None = None) -> bool:
    eff_settings = _resolve_request_settings(request, settings)
    peer_raw = (request.client.host if request.client else "") or ""
    if is_trusted_proxy_peer(peer_raw, eff_settings):
        proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
        if proto:
            return proto == "https"
    return request.url.scheme == "https"


def set_session_cookie(response: Response, request: Request, settings: Settings, token: str) -> None:
    response.set_cookie(
        key=settings.session_cookie,
        value=token,
        max_age=settings.session_ttl_sec,
        httponly=True,
        samesite="lax",
        secure=is_https(request),
        path="/",
    )


def clear_session_cookie(response: Response, request: Request, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.session_cookie,
        httponly=True,
        samesite="lax",
        secure=is_https(request),
        path="/",
    )


def serialize_user(user: User, db: Any | None = None) -> dict[str, Any]:
    auth_prov = str(getattr(user, "auth_provider", "local") or "local").strip().lower()
    if db is not None and hasattr(db, "get_user_linked_providers"):
        linked_providers = db.get_user_linked_providers(user.id)
    else:
        linked_providers = {
            "local": {"connected": auth_prov == "local"},
            "phone": {"connected": auth_prov == "phone"},
            "google": {"connected": auth_prov == "google", "email": (user.email or "") if auth_prov == "google" else ""},
            "github": {
                "connected": auth_prov == "github",
                "email": (user.email or "") if auth_prov == "github" else "",
                "username": user.username if auth_prov == "github" else "",
            },
            "telegram": {"connected": auth_prov == "telegram", "username": "", "botLinked": False},
        }
    user_phone = str(getattr(user, "phone", "") or "").strip()
    phone_verified = bool(getattr(user, "contact_verified", False))
    return {
        "id": user.id,
        "username": user.username,
        "displayName": user.display_name or user.username,
        "email": user.email,
        "avatarUrl": user.avatar_url,
        "authProvider": user.auth_provider,
        "role": getattr(user, "role", "student"),
        "roles": list(getattr(user, "roles", ()) or (getattr(user, "role", "student"),)),
        "isAdmin": bool(getattr(user, "is_admin", False) or str(getattr(user, "role", "")).lower() == "admin"),
        "phone": user_phone,
        "phoneVerified": phone_verified,
        "contactVerified": phone_verified,
        "linkedProviders": linked_providers,
    }


def public_base_url(request: Request, settings: Settings) -> str:
    if settings.public_base_url:
        return settings.public_base_url.rstrip("/")
    scheme = "https" if is_https(request, settings) else request.url.scheme
    peer_raw = (request.client.host if request.client else "") or ""
    fwd_host = ""
    if is_trusted_proxy_peer(peer_raw, settings):
        fwd_host = request.headers.get("x-forwarded-host", "").split(",")[0].strip()
    host = (
        fwd_host
        or request.headers.get("host", "").strip()
        or request.url.netloc
    )
    return f"{scheme}://{host}".rstrip("/")


def google_redirect_uri(request: Request, settings: Settings) -> str:
    return f"{public_base_url(request, settings)}/api/auth/google/callback"


def github_redirect_uri(request: Request, settings: Settings) -> str:
    return f"{public_base_url(request, settings)}/api/auth/github/callback"


def pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def normalize_oauth_role(raw_role: str | None) -> str:
    return "tutor" if str(raw_role or "").strip().lower() == "tutor" else "student"


def sanitize_next_url(raw_next: str | None, *, default_url: str = "/") -> str:
    val = str(raw_next or "").strip()
    if not val or len(val) > 256:
        return default_url
    if any(ord(ch) < 32 for ch in val) or "\\" in val:
        return default_url
    if not val.startswith("/") or val.startswith("//"):
        return default_url
    parts = urlsplit(val)
    if parts.scheme or parts.netloc:
        return default_url
    path = parts.path or "/"
    if not path.startswith("/") or path.startswith("//"):
        return default_url
    return urlunsplit(("", "", path, parts.query, parts.fragment))


def append_query_param(next_url: str, key: str, value: str) -> str:
    safe_next = sanitize_next_url(next_url, default_url="/")
    parts = urlsplit(safe_next)
    query_items = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != key]
    query_items.append((str(key), str(value)))
    return urlunsplit(("", "", parts.path or "/", urlencode(query_items), parts.fragment))


def append_auth_error(next_url: str, error_code: str) -> str:
    return append_query_param(next_url, "auth_error", str(error_code or "oauth_failed"))


def _telegram_bot_id(settings: Settings) -> str | None:
    if not settings.telegram.enabled:
        return None
    prefix = str(settings.telegram.bot_token or "").split(":", 1)[0].strip()
    return prefix if prefix.isdigit() else None


def claim_pending_phone_subscription(
    request: Request,
    user_id: int,
    phone_digits: str,
) -> dict[str, Any] | None:
    """Активирует предвыданную по номеру телефона подписку ИИ сразу при подтверждении/регистрации."""
    clean_digits = str(phone_digits or "").strip()
    uid = int(user_id or 0)
    if not clean_digits or uid <= 0:
        return None
    ta_store = getattr(request.app.state, "teacher_agent_store", None)
    if ta_store is None or not hasattr(ta_store, "claim_phone_subscription"):
        return None
    try:
        return ta_store.claim_phone_subscription(clean_digits, uid)
    except Exception:
        return None


def _check_not_blacklisted(db: Any, *, user_id: int | None = None, phone_digits: str = "") -> None:
    if db is not None and hasattr(db, "is_user_blacklisted"):
        if db.is_user_blacklisted(user_id=user_id, phone_digits=phone_digits):
            raise HTTPException(
                status_code=403,
                detail={"code": "user_blacklisted", "message": "Доступ ограничен: аккаунт находится в чёрном списке."},
            )


def current_user(request: Request, settings: Settings) -> User | None:
    token = request.cookies.get(settings.session_cookie)
    db = request.app.state.db
    user = db.get_user_by_token(token)
    if user is not None and hasattr(db, "is_user_blacklisted"):
        pdig = _normalize_phone_digits(getattr(user, "phone", ""), "RU") if getattr(user, "phone", "") else ""
        if db.is_user_blacklisted(user_id=int(user.id), phone_digits=pdig):
            return None
    return user


def require_user(request: Request, settings: Settings, *, allow_unverified_phone: bool = False) -> User:
    user = current_user(request, settings)
    if not user:
        raise HTTPException(
            status_code=401,
            detail={"code": "session_expired", "message": "Нужно войти в аккаунт."},
        )
    if (
        not allow_unverified_phone
        and bool(getattr(settings, "phone_verification_required", False))
        and not bool(getattr(user, "contact_verified", False))
    ):
        raise HTTPException(
            status_code=403,
            detail={
                "code": "phone_verification_required",
                "message": "Укажите номер телефона, чтобы продолжить работу в сервисе.",
            },
        )
    return user


def require_tutor(request: Request, settings: Settings) -> User:
    user = require_user(request, settings)
    role = str(getattr(user, "role", "student") or "student").strip().lower()
    has_tutor = bool(
        role in ("tutor", "admin")
        or (hasattr(user, "has_role") and (user.has_role("tutor") or user.has_role("admin")))
    )
    if not has_tutor:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "tutor_only",
                "message": "Доступ разрешён только для преподавателей.",
            },
        )
    return user


def _get_otp_store(request: Request) -> PhoneOtpStore:
    store = getattr(request.app.state, "otp_store", None)
    if store is None:
        store = PhoneOtpStore(db_getter=lambda: getattr(request.app.state, "db", None))
        request.app.state.otp_store = store
    return store


def build_storage_health_payload(db: Any) -> dict[str, Any]:
    if hasattr(db, "storage_health"):
        return db.storage_health()
    db.ping()
    return {
        "ok": True,
        "mode": "postgres",
        "postgres": "ok",
        "outboxPending": 0,
    }


def build_me_payload(request: Request, settings: Settings) -> dict[str, Any]:
    user = current_user(request, settings)
    pay_enabled = bool(
        (settings.payments.active_provider == "tbank" and settings.payments.tbank_configured)
        or (settings.payments.active_provider == "pally" and settings.payments.pally_configured)
        or (settings.payments.active_provider == "yookassa" and settings.payments.yookassa_configured)
    )
    eff_pay_provider = (
        settings.payments.active_provider
        if pay_enabled
        else "none"
    )
    phone_req = bool(getattr(settings, "phone_verification_required", False))
    return {
        "user": serialize_user(user, request.app.state.db) if user else None,
        "ai": {"enabled": settings.ai.enabled, "provider": settings.ai.provider},
        "inviteRequired": bool(settings.invite_code),
        "demoMode": False,
        "phoneRequired": phone_req,
        "telegramBotUsername": settings.telegram.bot_username,
        "telegramBotId": _telegram_bot_id(settings),
        "payments": {
            "provider": eff_pay_provider,
            "enabled": pay_enabled,
            "demoPaymentsAllowed": False,
            "tbankEnabled": bool(
                settings.payments.active_provider == "tbank" and settings.payments.tbank_configured
            ),
            "tbankSandbox": bool(
                settings.payments.active_provider == "tbank" and settings.payments.tbank_is_sandbox
            ),
            "tbankLocalMock": bool(
                settings.payments.active_provider == "tbank"
                and settings.payments.tbank_sandbox
                and settings.payments.tbank_local_mock
                and not (settings.payments.tbank_terminal_key and settings.payments.tbank_password)
            ),
            "pallyEnabled": bool(
                settings.payments.active_provider == "pally" and settings.payments.pally_configured
            ),
            "yookassaEnabled": bool(
                settings.payments.active_provider == "yookassa" and settings.payments.yookassa_configured
            ),
            "receiptEnabled": bool(
                (
                    settings.payments.yookassa_receipt_enabled
                    and settings.payments.active_provider == "yookassa"
                )
                or (
                    settings.payments.tbank_receipt_enabled
                    and settings.payments.active_provider == "tbank"
                )
            ),
        },
        "payouts": {
            "provider": settings.payouts.active_provider,
            "pallyEnabled": bool(
                settings.payouts.active_provider == "pally" and settings.payouts.pally_payouts_configured
            ),
            "yookassaEnabled": bool(
                settings.payouts.active_provider == "yookassa" and settings.payouts.yookassa_payouts_configured
            ),
            "autoDispatch": bool(settings.payouts.auto_dispatch),
            "npdProvider": settings.payouts.active_npd_provider,
            "npdLive": settings.payouts.active_npd_provider in ("partner", "lknpd"),
        },
        "providers": {
            "local": not phone_req,
            "phone": True,
            "google": settings.google.enabled,
            "github": settings.github.enabled,
            "telegram": settings.telegram.enabled,
        },
        "otpChannels": {
            "wa": True,
            "tg": True,
            "sms": True,
            "whatsappLive": settings.otp.active_whatsapp_provider != "none",
            "telegramGatewayLive": bool(settings.otp.telegram_gateway_configured),
            "telegramBotLive": bool(settings.telegram.bot_api_enabled),
            "smsLive": settings.otp.active_sms_provider != "none",
            "smsFallback": bool(settings.otp.sms_fallback_enabled and settings.otp.active_sms_provider != "none"),
        },
    }


def create_auth_docs_router(settings: Settings) -> APIRouter:
    router = APIRouter()

    @router.get("/api/health")
    async def health(request: Request) -> dict[str, Any]:
        request.app.state.db.ping()
        return {
            "ok": True,
            "db": "ok",
            "ai": {"enabled": settings.ai.enabled, "provider": settings.ai.provider},
        }

    @router.get("/api/health/storage")
    async def storage_health(request: Request) -> dict[str, Any]:
        return build_storage_health_payload(request.app.state.db)

    @router.get("/api/me")
    async def me(request: Request) -> dict[str, Any]:
        return build_me_payload(request, settings)

    @router.get("/api/me/export")
    async def export_me(request: Request) -> FastORJSONResponse:
        user = require_user(request, settings, allow_unverified_phone=True)
        data = request.app.state.db.export_user_data(user.id)
        return FastORJSONResponse(
            content=data,
            headers={
                "Cache-Control": "no-store",
                "Content-Disposition": 'attachment; filename="vektor-personal-data.json"',
            },
        )

    @router.delete("/api/me")
    @router.post("/api/auth/account/delete")
    async def delete_me(request: Request, response: Response) -> dict[str, Any]:
        request.app.state.limiter.check(
            f"auth:{client_ip(request)}",
            settings.auth_rate_limit,
            settings.auth_rate_window_sec,
        )
        user = require_user(request, settings, allow_unverified_phone=True)
        uid = int(user.id)
        verified_phone_digits = (
            _normalize_phone_digits(getattr(user, "phone", ""), "RU")
            if (getattr(user, "phone", "") and bool(getattr(user, "contact_verified", False)))
            else ""
        )
        summary = request.app.state.db.delete_user_account(uid)
        ta_cleanup = await _cleanup_teacher_agent_owner(
            request,
            user_id=uid,
            verified_phone_digits=verified_phone_digits,
        )
        clear_session_cookie(response, request, settings)
        return {
            "ok": True,
            **summary,
            "teacherAgentDeleted": bool(ta_cleanup.get("cleaned", False)),
            "teacherAgentRemovedFiles": int(ta_cleanup.get("removedFiles", 0)),
        }

    @router.post("/api/auth/phone/send")
    async def phone_send(payload: PhoneOtpSendPayload, request: Request) -> dict[str, Any]:
        request.app.state.limiter.check(
            f"auth:{client_ip(request)}",
            settings.auth_rate_limit,
            settings.auth_rate_window_sec,
        )
        digits = _normalize_phone_digits(payload.phone, payload.country)
        if not (7 <= len(digits) <= 15):
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "invalid_phone",
                    "message": "Введи корректный номер телефона для отправки кода в WhatsApp, Telegram или по SMS.",
                },
            )
        _check_not_blacklisted(request.app.state.db, phone_digits=digits)
        channel = _normalize_otp_channel(payload.channel)
        mode = "register" if (payload.mode or "").strip().lower() == "register" else "login"
        invite_ok = True
        if settings.invite_code:
            invite_ok = hmac.compare_digest(payload.inviteCode.strip(), settings.invite_code)
            if mode == "register" and not invite_ok:
                raise HTTPException(
                    status_code=403,
                    detail={"code": "invalid_invite", "message": "Неверный код приглашения."},
                )
        code = _get_otp_store(request).send(
            digits,
            channel,
            mode=mode,
            resend=bool(payload.resend),
            invite_ok=invite_ok,
            dev_demo_mode=False,
        )
        tg_svc = getattr(request.app.state, "telegram", None)
        otp_svc = getattr(request.app.state, "otp_delivery", None) or OtpDeliveryService(
            settings.otp,
            http_getter=lambda: getattr(request.app.state, "http", None),
        )
        delivery = await otp_svc.deliver_otp(
            digits,
            code,
            channel=channel,
            telegram_bot=tg_svc,
            bot_api_enabled=bool(settings.telegram.bot_api_enabled),
        )
        clean_phone = payload.phone.strip() or f"+{digits}"
        channel_name = _otp_channel_name(channel)
        if (
            channel == "tg"
            and not delivery.delivered
            and settings.telegram.enabled
            and not settings.otp.telegram_gateway_configured
            and not (settings.otp.sms_fallback_enabled and settings.otp.active_sms_provider != "none")
        ):
            from .telegram import create_bot_auth_session_record, resolve_bot_auth_origin

            cur = current_user(request, settings)
            clean_role = normalize_oauth_role(payload.role)
            bot_sess = create_bot_auth_session_record(
                request.app.state.db,
                settings,
                role=clean_role,
                mode=mode,
                link_user_id=cur.id if cur else None,
                expected_digits=digits,
                return_origin=resolve_bot_auth_origin(request, settings),
                next_url="/tutor" if clean_role == "tutor" else "/",
            )
            return {
                "ok": True,
                "phone": clean_phone,
                "digits": digits,
                "channel": "tg",
                "channelName": channel_name,
                "demoMode": False,
                "delivered": False,
                "deliveredViaBot": False,
                "deliveredChannel": "tg",
                "deliveredChannelName": channel_name,
                "deliveryProvider": None,
                "fallbackUsed": False,
                "botAuthRequired": True,
                "botAuthToken": bot_sess["token"],
                "botAuthDeepLink": bot_sess["deepLink"],
                "botUsername": bot_sess["botUsername"],
            }
        if not delivery.delivered:
            err_upper = str(delivery.error or "").upper()
            status_code = 400 if "PHONE_NUMBER_INVALID" in err_upper else 503
            raise HTTPException(
                status_code=status_code,
                detail={
                    "code": "otp_delivery_unavailable",
                    "message": _otp_delivery_error_message(delivery.error),
                },
            )
        delivered_ch = delivery.delivered_channel or channel
        out: dict[str, Any] = {
            "ok": True,
            "phone": clean_phone,
            "digits": digits,
            "channel": channel,
            "channelName": channel_name,
            "demoMode": False,
            "delivered": True,
            "deliveredViaBot": bool(delivery.delivered_via_bot),
            "deliveredChannel": delivered_ch,
            "deliveredChannelName": _otp_channel_name(delivered_ch),
            "deliveryProvider": delivery.provider,
            "fallbackUsed": bool(delivery.fallback_used),
        }
        if delivery.external_id:
            out["externalId"] = delivery.external_id
        return out

    @router.post("/api/auth/phone/verify")
    async def phone_verify(
        payload: PhoneOtpVerifyPayload,
        request: Request,
        response: Response,
    ) -> dict[str, Any]:
        request.app.state.limiter.check(
            f"auth:{client_ip(request)}",
            settings.auth_rate_limit,
            settings.auth_rate_window_sec,
        )
        digits = _normalize_phone_digits(payload.phone, payload.country)
        if not (7 <= len(digits) <= 15):
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_phone", "message": "Введи корректный номер телефона."},
            )
        _check_not_blacklisted(request.app.state.db, phone_digits=digits)
        channel = _normalize_otp_channel(payload.channel)
        rec = _get_otp_store(request).verify(
            digits,
            payload.code,
            server_invite=settings.invite_code,
            invite_code=payload.inviteCode,
        )
        resolved_channel = rec.get("channel") or channel
        raw_prov = (payload.authProvider or "phone").strip().lower()
        resolved_provider = (
            raw_prov if raw_prov in ("telegram", "google", "github") else "phone"
        )
        clean_phone = payload.phone.strip() or f"+{digits}"
        clean_display = (payload.displayName or "").strip() or clean_phone
        cur = current_user(request, settings)
        db = request.app.state.db
        if cur is not None:
            _check_not_blacklisted(db, user_id=int(cur.id), phone_digits=digits)
            user = db.mark_phone_verified(
                cur.id,
                clean_phone,
                phone_digits=digits,
                phone_country=payload.country,
                channel=resolved_channel,
            )
            claim_pending_phone_subscription(request, int(user.id), digits)
            return {
                "user": serialize_user(user, db),
                "phone": clean_phone,
                "channel": resolved_channel,
                "linked": True,
            }
        user = db.upsert_oauth_user(
            resolved_provider,
            f"phone:{digits}",
            display_name=clean_display,
            role=payload.role,
            max_users=settings.max_users,
        )
        user = db.mark_phone_verified(
            user.id,
            clean_phone,
            phone_digits=digits,
            phone_country=payload.country,
            channel=resolved_channel,
        )
        _check_not_blacklisted(db, user_id=int(user.id), phone_digits=digits)
        claim_pending_phone_subscription(request, int(user.id), digits)
        token = db.create_session(user.id, settings.session_ttl_sec)
        set_session_cookie(response, request, settings, token)
        return {
            "user": serialize_user(user, db),
            "phone": clean_phone,
            "channel": resolved_channel,
        }

    @router.post("/api/auth/phone/save")
    async def phone_save(
        payload: PhoneDirectSavePayload,
        request: Request,
    ) -> dict[str, Any]:
        request.app.state.limiter.check(
            f"auth:{client_ip(request)}",
            settings.auth_rate_limit,
            settings.auth_rate_window_sec,
        )
        cur = require_user(request, settings, allow_unverified_phone=True)
        digits = _normalize_phone_digits(payload.phone, payload.country)
        if (payload.country or "RU").strip().upper() == "RU" and len(digits) == 10 and digits.startswith("9"):
            digits = "7" + digits
        if not (7 <= len(digits) <= 15):
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_phone", "message": "Введите корректный номер телефона."},
            )
        db = request.app.state.db
        _check_not_blacklisted(db, user_id=int(cur.id), phone_digits=digits)
        clean_phone = (payload.phone or "").strip() or f"+{digits}"
        user = db.mark_phone_verified(
            cur.id,
            clean_phone,
            phone_digits=digits,
            phone_country=payload.country,
            channel="direct",
        )
        claimed_sub = claim_pending_phone_subscription(request, int(user.id), digits)
        return {
            "ok": True,
            "user": serialize_user(user, db),
            "phone": clean_phone,
            "digits": digits,
            "linked": True,
            "subscription": claimed_sub,
        }

    @router.post("/api/auth/register")
    async def register(payload: AuthPayload, request: Request, response: Response) -> dict[str, Any]:
        request.app.state.limiter.check(
            f"auth:{client_ip(request)}",
            settings.auth_rate_limit,
            settings.auth_rate_window_sec,
        )
        if bool(getattr(settings, "phone_verification_required", False)):
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "phone_verification_required",
                    "message": "Регистрация доступна только с подтверждением номера телефона.",
                },
            )
        if settings.invite_code and not hmac.compare_digest(payload.inviteCode.strip(), settings.invite_code):
            raise HTTPException(
                status_code=403,
                detail={"code": "invalid_invite", "message": "Неверный код приглашения."},
            )
        user = request.app.state.db.create_user(
            payload.username,
            payload.password,
            email=payload.email or None,
            display_name=payload.displayName,
            role=payload.role,
            max_users=settings.max_users,
        )
        token = request.app.state.db.create_session(user.id, settings.session_ttl_sec)
        set_session_cookie(response, request, settings, token)
        return {"user": serialize_user(user, request.app.state.db)}

    @router.post("/api/auth/login")
    async def login(payload: AuthPayload, request: Request, response: Response) -> dict[str, Any]:
        request.app.state.limiter.check(
            f"auth:{client_ip(request)}",
            settings.auth_rate_limit,
            settings.auth_rate_window_sec,
        )
        user = request.app.state.db.authenticate(payload.username, payload.password)
        if not user:
            raise HTTPException(
                status_code=401,
                detail={"code": "invalid_credentials", "message": "Неверный логин или пароль."},
            )
        pdig = _normalize_phone_digits(getattr(user, "phone", ""), "RU") if getattr(user, "phone", "") else ""
        _check_not_blacklisted(request.app.state.db, user_id=int(user.id), phone_digits=pdig)
        token = request.app.state.db.create_session(user.id, settings.session_ttl_sec)
        set_session_cookie(response, request, settings, token)
        return {"user": serialize_user(user, request.app.state.db)}

    @router.post("/api/auth/logout")
    async def logout(request: Request, response: Response) -> dict[str, bool]:
        request.app.state.db.delete_session(request.cookies.get(settings.session_cookie))
        clear_session_cookie(response, request, settings)
        return {"ok": True}

    @router.post("/api/auth/logout-all")
    async def logout_all(request: Request, response: Response) -> dict[str, Any]:
        request.app.state.limiter.check(
            f"auth:{client_ip(request)}",
            settings.auth_rate_limit,
            settings.auth_rate_window_sec,
        )
        user = require_user(request, settings, allow_unverified_phone=True)
        revoked = request.app.state.db.delete_user_sessions(int(user.id))
        clear_session_cookie(response, request, settings)
        return {"ok": True, "revokedSessions": int(revoked)}

    @router.get("/api/auth/google/start")
    async def google_start(
        request: Request,
        role: str = "",
        next: str = "",
        mode: str = "",
        scope: str = "",
    ) -> RedirectResponse:
        if not settings.google.enabled:
            raise HTTPException(
                status_code=503,
                detail={"code": "google_not_configured", "message": "Вход через Google не настроен на сервере."},
            )
        request.app.state.limiter.check(
            f"auth:{client_ip(request)}",
            settings.auth_rate_limit,
            settings.auth_rate_window_sec,
        )
        clean_role = normalize_oauth_role(role)
        default_next = "/tutor" if clean_role == "tutor" else "/"
        clean_next = sanitize_next_url(next, default_url=default_next)
        link_user_id: int | None = None
        if str(mode or "").strip().lower() == "link":
            cur = current_user(request, settings)
            if not cur:
                return RedirectResponse(url=append_auth_error(clean_next, "oauth_link_auth"), status_code=302)
            link_user_id = cur.id
        code_verifier = secrets.token_urlsafe(48)
        redirect_uri = google_redirect_uri(request, settings)
        state = request.app.state.db.create_oauth_state(
            "google",
            code_verifier,
            redirect_uri,
            role=clean_role,
            next_url=clean_next,
            link_user_id=link_user_id,
        )
        want_drive = str(scope or "").strip().lower() == "drive"
        query_params: dict[str, str] = {
            "client_id": settings.google.client_id or "",
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": (
                "openid email profile https://www.googleapis.com/auth/drive.readonly"
                if want_drive
                else "openid email profile"
            ),
            "state": state,
            "code_challenge": pkce_challenge(code_verifier),
            "code_challenge_method": "S256",
            "prompt": "consent select_account" if want_drive else "select_account",
        }
        if want_drive:
            query_params["access_type"] = "offline"
        params = urlencode(query_params)
        return RedirectResponse(url=f"https://accounts.google.com/o/oauth2/v2/auth?{params}", status_code=302)

    @router.get("/api/auth/google/callback")
    async def google_callback(
        request: Request,
        code: str = "",
        state: str = "",
        error: str = "",
    ) -> RedirectResponse:
        if not settings.google.enabled or error or not code or not state:
            err_next = "/"
            if state:
                consumed_err = request.app.state.db.consume_oauth_state_data(state, "google")
                if consumed_err:
                    err_next = sanitize_next_url(consumed_err.get("nextUrl"), default_url="/")
            return RedirectResponse(url=append_auth_error(err_next, "google_denied"), status_code=302)

        consumed = request.app.state.db.consume_oauth_state_data(state, "google")
        if not consumed:
            return RedirectResponse(url="/?auth_error=oauth_state", status_code=302)
        code_verifier = str(consumed["codeVerifier"])
        redirect_uri = str(consumed["redirectUri"])
        clean_role = normalize_oauth_role(consumed.get("role"))
        next_url = sanitize_next_url(consumed.get("nextUrl"), default_url="/tutor" if clean_role == "tutor" else "/")
        link_user_id = consumed.get("linkUserId")

        if link_user_id is not None:
            cur = current_user(request, settings)
            if not cur or int(cur.id) != int(link_user_id):
                return RedirectResponse(url=append_auth_error(next_url, "oauth_state"), status_code=302)

        try:
            token_resp = await request.app.state.http.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": settings.google.client_id or "",
                    "client_secret": settings.google.client_secret or "",
                    "redirect_uri": redirect_uri,
                    "grant_type": "authorization_code",
                    "code_verifier": code_verifier,
                },
            )
            if token_resp.status_code != 200:
                return RedirectResponse(url=append_auth_error(next_url, "oauth_exchange"), status_code=302)
            token_json = token_resp.json() or {}
            access_token = token_json.get("access_token")
            if not access_token:
                return RedirectResponse(url=append_auth_error(next_url, "oauth_exchange"), status_code=302)

            info_resp = await request.app.state.http.get(
                "https://openidconnect.googleapis.com/v1/userinfo",
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if info_resp.status_code != 200:
                return RedirectResponse(url=append_auth_error(next_url, "oauth_profile"), status_code=302)
            info = info_resp.json() or {}
            sub = str(info.get("sub") or "").strip()
            if not sub:
                return RedirectResponse(url=append_auth_error(next_url, "oauth_profile"), status_code=302)
            granted_scope = str(token_json.get("scope") or "")
            has_drive_scope = "drive" in granted_scope.lower()

            def _save_gdrive_remote(uid_val: int) -> None:
                ta_store = getattr(request.app.state, "teacher_agent_store", None)
                if has_drive_scope and ta_store is not None and hasattr(ta_store, "upsert_remote_connection"):
                    ta_store.upsert_remote_connection(
                        owner_id=f"user-{int(uid_val)}",
                        provider="gdrive",
                        access_token=str(access_token),
                        refresh_token=str(token_json.get("refresh_token") or ""),
                        account_label=str(info.get("email") or info.get("name") or "Google Drive"),
                        account_email=str(info.get("email") or ""),
                        scope=granted_scope,
                        expires_at=int(time.time()) + int(token_json.get("expires_in") or 3600),
                    )

            if link_user_id is not None:
                request.app.state.db.link_oauth_identity(
                    int(link_user_id),
                    "google",
                    sub,
                    email=info.get("email"),
                    email_verified=bool(info.get("email_verified")),
                    avatar_url=info.get("picture"),
                )
                _save_gdrive_remote(int(link_user_id))
                linked_tag = "gdrive" if has_drive_scope else "google"
                return RedirectResponse(url=append_query_param(next_url, "linked", linked_tag), status_code=302)
            user = request.app.state.db.upsert_oauth_user(
                "google",
                sub,
                email=info.get("email"),
                email_verified=bool(info.get("email_verified")),
                display_name=str(info.get("name") or ""),
                avatar_url=info.get("picture"),
                role=clean_role,
                max_users=settings.max_users,
            )
            _save_gdrive_remote(user.id)
        except Exception as exc:
            err_code = getattr(exc, "code", None)
            if err_code in ("user_limit", "invalid_email", "google_already_linked", "not_found"):
                return RedirectResponse(url=append_auth_error(next_url, str(err_code)), status_code=302)
            if isinstance(exc, httpx.HTTPError):
                return RedirectResponse(url=append_auth_error(next_url, "oauth_failed"), status_code=302)
            raise

        token = request.app.state.db.create_session(user.id, settings.session_ttl_sec)
        resp = RedirectResponse(url=next_url, status_code=302)
        set_session_cookie(resp, request, settings, token)
        return resp

    @router.get("/api/auth/github/start")
    async def github_start(
        request: Request,
        role: str = "",
        next: str = "",
        mode: str = "",
        scope: str = "",
    ) -> RedirectResponse:
        if not settings.github.enabled:
            raise HTTPException(
                status_code=503,
                detail={"code": "github_not_configured", "message": "Вход через GitHub не настроен на сервере."},
            )
        request.app.state.limiter.check(
            f"auth:{client_ip(request)}",
            settings.auth_rate_limit,
            settings.auth_rate_window_sec,
        )
        clean_role = normalize_oauth_role(role)
        default_next = "/tutor" if clean_role == "tutor" else "/"
        clean_next = sanitize_next_url(next, default_url=default_next)
        link_user_id: int | None = None
        if str(mode or "").strip().lower() == "link":
            cur = current_user(request, settings)
            if not cur:
                return RedirectResponse(url=append_auth_error(clean_next, "oauth_link_auth"), status_code=302)
            link_user_id = cur.id
        code_verifier = secrets.token_urlsafe(32)
        redirect_uri = github_redirect_uri(request, settings)
        state = request.app.state.db.create_oauth_state(
            "github",
            code_verifier,
            redirect_uri,
            role=clean_role,
            next_url=clean_next,
            link_user_id=link_user_id,
        )
        want_repo = str(scope or "").strip().lower() == "repo"
        params = urlencode(
            {
                "client_id": settings.github.client_id or "",
                "redirect_uri": redirect_uri,
                "scope": "read:user user:email repo" if want_repo else "read:user user:email",
                "state": state,
            }
        )
        return RedirectResponse(url=f"https://github.com/login/oauth/authorize?{params}", status_code=302)

    @router.get("/api/auth/github/callback")
    async def github_callback(
        request: Request,
        code: str = "",
        state: str = "",
        error: str = "",
    ) -> RedirectResponse:
        if not settings.github.enabled or error or not code or not state:
            err_next = "/"
            if state:
                consumed_err = request.app.state.db.consume_oauth_state_data(state, "github")
                if consumed_err:
                    err_next = sanitize_next_url(consumed_err.get("nextUrl"), default_url="/")
            return RedirectResponse(url=append_auth_error(err_next, "github_denied"), status_code=302)

        consumed = request.app.state.db.consume_oauth_state_data(state, "github")
        if not consumed:
            return RedirectResponse(url="/?auth_error=oauth_state", status_code=302)
        redirect_uri = str(consumed["redirectUri"])
        clean_role = normalize_oauth_role(consumed.get("role"))
        next_url = sanitize_next_url(consumed.get("nextUrl"), default_url="/tutor" if clean_role == "tutor" else "/")
        link_user_id = consumed.get("linkUserId")

        if link_user_id is not None:
            cur = current_user(request, settings)
            if not cur or int(cur.id) != int(link_user_id):
                return RedirectResponse(url=append_auth_error(next_url, "oauth_state"), status_code=302)

        try:
            token_resp = await request.app.state.http.post(
                "https://github.com/login/oauth/access_token",
                headers={"Accept": "application/json"},
                data={
                    "client_id": settings.github.client_id or "",
                    "client_secret": settings.github.client_secret or "",
                    "code": code,
                    "redirect_uri": redirect_uri,
                },
            )
            if token_resp.status_code != 200:
                return RedirectResponse(url=append_auth_error(next_url, "oauth_exchange"), status_code=302)
            token_json = token_resp.json() or {}
            access_token = str(token_json.get("access_token") or "").strip()
            if not access_token:
                return RedirectResponse(url=append_auth_error(next_url, "oauth_exchange"), status_code=302)

            gh_headers = {
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/vnd.github+json",
                "User-Agent": "Vektor-EGE",
            }
            info_resp = await request.app.state.http.get("https://api.github.com/user", headers=gh_headers)
            if info_resp.status_code != 200:
                return RedirectResponse(url=append_auth_error(next_url, "oauth_profile"), status_code=302)
            info = info_resp.json() or {}
            gh_id = str(info.get("id") or "").strip()
            if not gh_id:
                return RedirectResponse(url=append_auth_error(next_url, "oauth_profile"), status_code=302)
            gh_login = str(info.get("login") or "").strip()
            gh_name = str(info.get("name") or gh_login or "GitHub User").strip()
            gh_avatar = str(info.get("avatar_url") or "").strip() or None

            gh_email = str(info.get("email") or "").strip() or None
            email_verified = False
            try:
                emails_resp = await request.app.state.http.get("https://api.github.com/user/emails", headers=gh_headers)
                if emails_resp.status_code == 200:
                    emails_list = emails_resp.json()
                    if isinstance(emails_list, list):
                        verified_primary = next(
                            (e for e in emails_list if isinstance(e, dict) and e.get("verified") and e.get("primary") and e.get("email")),
                            None,
                        )
                        verified_any = verified_primary or next(
                            (e for e in emails_list if isinstance(e, dict) and e.get("verified") and e.get("email")),
                            None,
                        )
                        if verified_any:
                            gh_email = str(verified_any["email"]).strip()
                            email_verified = True
            except httpx.HTTPError:
                pass

            def _save_gh_remote(uid_val: int) -> None:
                ta_store = getattr(request.app.state, "teacher_agent_store", None)
                if ta_store is not None and hasattr(ta_store, "upsert_remote_connection"):
                    ta_store.upsert_remote_connection(
                        owner_id=f"user-{int(uid_val)}",
                        provider="github",
                        access_token=access_token,
                        account_label=f"@{gh_login}" if gh_login else (gh_email or "GitHub"),
                        account_email=gh_email or "",
                        scope=str(token_json.get("scope") or ""),
                    )

            if link_user_id is not None:
                request.app.state.db.link_oauth_identity(
                    int(link_user_id),
                    "github",
                    gh_id,
                    email=gh_email,
                    email_verified=email_verified,
                    avatar_url=gh_avatar,
                )
                _save_gh_remote(int(link_user_id))
                return RedirectResponse(url=append_query_param(next_url, "linked", "github"), status_code=302)

            user = request.app.state.db.upsert_oauth_user(
                "github",
                gh_id,
                email=gh_email,
                email_verified=email_verified,
                display_name=gh_name,
                avatar_url=gh_avatar,
                role=clean_role,
                max_users=settings.max_users,
            )
            _save_gh_remote(user.id)
        except Exception as exc:
            err_code = getattr(exc, "code", None)
            if err_code in ("user_limit", "invalid_email", "github_already_linked", "not_found"):
                return RedirectResponse(url=append_auth_error(next_url, str(err_code)), status_code=302)
            if isinstance(exc, httpx.HTTPError):
                return RedirectResponse(url=append_auth_error(next_url, "oauth_failed"), status_code=302)
            raise

        token = request.app.state.db.create_session(user.id, settings.session_ttl_sec)
        resp = RedirectResponse(url=next_url, status_code=302)
        set_session_cookie(resp, request, settings, token)
        return resp

    @router.get("/api/docs")
    async def list_docs(request: Request) -> dict[str, Any]:
        user = require_user(request, settings, allow_unverified_phone=True)
        return {"docs": request.app.state.db.get_docs(user.id)}

    @router.patch("/api/docs/{name}")
    async def patch_doc(name: str, request: Request, payload: dict[str, Any] = Body(...)) -> dict[str, bool]:
        user = require_user(request, settings)
        request.app.state.db.patch_doc(user.id, name, payload, settings.max_doc_bytes)
        return {"ok": True}

    @router.put("/api/docs/{name}")
    async def put_doc(name: str, request: Request, payload: dict[str, Any] = Body(...)) -> dict[str, bool]:
        user = require_user(request, settings)
        request.app.state.db.replace_doc(user.id, name, payload, settings.max_doc_bytes)
        return {"ok": True}

    @router.post("/api/ai")
    async def ai_proxy(payload: AIRequestPayload, request: Request):
        user = require_user(request, settings)
        if not settings.ai.enabled:
            raise AIError("not_granted", "ИИ-помощник не настроен на сервере.", 503)
        request.app.state.limiter.check(
            f"ai:{user.id}",
            settings.ai_rate_limit,
            settings.ai_rate_window_sec,
        )

        s_key = build_session_cache_key(user.id, "proxy", "ai")
        if payload.mode == "json":
            data = await complete_ai_json(
                request.app.state.http,
                settings.ai,
                payload.messages,
                payload.modelTier,
                session_key=s_key,
            )
            return {"data": data}

        async def sse_gen():
            try:
                async for chunk in stream_ai_text(
                    request.app.state.http,
                    settings.ai,
                    payload.messages,
                    payload.modelTier,
                    session_key=s_key,
                ):
                    yield f"data: {json.dumps({'delta': chunk}, ensure_ascii=False)}\n\n"
                yield f"data: {json.dumps({'done': True})}\n\n"
            except AIError as exc:
                yield f"data: {json.dumps({'error': exc.code, 'message': exc.message}, ensure_ascii=False)}\n\n"

        return StreamingResponse(
            sse_gen(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    return router
