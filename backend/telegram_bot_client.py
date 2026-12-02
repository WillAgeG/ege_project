"""Низкоуровневый клиент Telegram Bot API, проверка Login Widget и общие клавиатуры."""

from __future__ import annotations

import hashlib
import hmac
import logging
import time
from typing import Any, Callable

import httpx

logger = logging.getLogger("vektor.telegram")

BOT_COMMANDS = [
    {"command": "start", "description": "Запуск и привязка аккаунта Вектор"},
    {"command": "bookings", "description": "Мои заявки и входящие ставки"},
    {"command": "tutors", "description": "Найти репетитора (можно /tutors химия)"},
    {"command": "balance", "description": "Баланс эскроу и выплаты"},
    {"command": "notify", "description": "Включить или выключить уведомления"},
    {"command": "unlink", "description": "Отвязать Telegram от аккаунта"},
    {"command": "help", "description": "Список команд бота"},
]

MAIN_REPLY_KEYBOARD = {
    "keyboard": [
        [{"text": "📚 Мои заявки"}, {"text": "🔎 Репетиторы"}],
        [{"text": "💳 Баланс"}, {"text": "🔔 Уведомления"}],
        [{"text": "❓ Помощь"}],
    ],
    "resize_keyboard": True,
}

CONTACT_REQUEST_KEYBOARD = {
    "keyboard": [[{"text": "📱 Поделиться телефоном", "request_contact": True}]],
    "resize_keyboard": True,
    "one_time_keyboard": True,
}


def verify_telegram_login_widget(
    data: dict[str, Any],
    bot_token: str,
    *,
    max_age_sec: int = 86400,
) -> dict[str, Any]:
    """Проверяет подпись Telegram Login Widget по официальному HMAC-SHA256."""
    if not bot_token:
        raise ValueError("bot_not_configured")
    if not isinstance(data, dict):
        raise ValueError("invalid_payload")
    check_hash = str(data.get("hash") or "").strip().lower()
    raw_id = data.get("id")
    raw_auth_date = data.get("auth_date")
    if not check_hash or raw_id in (None, "") or raw_auth_date in (None, ""):
        raise ValueError("invalid_payload")
    try:
        tg_id = int(raw_id)
        auth_date = int(raw_auth_date)
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid_payload") from exc
    if tg_id <= 0:
        raise ValueError("invalid_payload")
    now = int(time.time())
    if auth_date > now + 300 or (now - auth_date) > max(60, int(max_age_sec)):
        raise ValueError("auth_expired")

    pairs: list[str] = []
    for k in sorted(data.keys()):
        if k == "hash":
            continue
        v = data.get(k)
        if v is None or v == "":
            continue
        pairs.append(f"{k}={v}")
    data_check_string = "\n".join(pairs)
    secret_key = hashlib.sha256(bot_token.encode("utf-8")).digest()
    expected = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, check_hash):
        raise ValueError("invalid_signature")

    username = str(data.get("username") or "").strip().lstrip("@")[:64]
    first_name = str(data.get("first_name") or "").strip()[:64]
    last_name = str(data.get("last_name") or "").strip()[:64]
    photo_url = str(data.get("photo_url") or "").strip()[:500] or None
    display = " ".join(x for x in (first_name, last_name) if x).strip() or (f"@{username}" if username else f"TG {tg_id}")
    return {
        "id": tg_id,
        "username": username,
        "first_name": first_name,
        "last_name": last_name,
        "photo_url": photo_url,
        "display_name": display[:40],
    }


class TelegramBotClient:
    """Лёгкий async-клиент Telegram Bot API поверх httpx."""

    def __init__(
        self,
        bot_token: str | None,
        http_getter: Callable[[], httpx.AsyncClient],
        *,
        api_base: str = "https://api.telegram.org",
    ) -> None:
        self._token = (bot_token or "").strip()
        self._http_getter = http_getter
        self._api_base = api_base.rstrip("/")

    @property
    def enabled(self) -> bool:
        return bool(self._token)

    async def call(
        self,
        method: str,
        payload: dict[str, Any] | None = None,
        *,
        timeout: float | None = None,
    ) -> Any:
        if not self._token:
            raise RuntimeError("TELEGRAM_BOT_TOKEN is not configured")
        url = f"{self._api_base}/bot{self._token}/{method}"
        client = self._http_getter()
        kwargs: dict[str, Any] = {"json": payload or {}}
        if timeout is not None:
            kwargs["timeout"] = timeout
        resp = await client.post(url, **kwargs)
        resp.raise_for_status()
        body = resp.json()
        if not isinstance(body, dict) or not body.get("ok"):
            desc = body.get("description") if isinstance(body, dict) else "unknown error"
            raise RuntimeError(f"Telegram API {method} error: {desc}")
        return body.get("result")

    async def send_message(
        self,
        chat_id: str | int,
        text: str,
        *,
        reply_markup: dict[str, Any] | None = None,
        parse_mode: str = "HTML",
        disable_web_page_preview: bool = True,
    ) -> Any:
        payload: dict[str, Any] = {
            "chat_id": str(chat_id),
            "text": text,
            "parse_mode": parse_mode,
            "disable_web_page_preview": disable_web_page_preview,
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        return await self.call("sendMessage", payload)

    async def edit_message_text(
        self,
        chat_id: str | int,
        message_id: int,
        text: str,
        *,
        reply_markup: dict[str, Any] | None = None,
        parse_mode: str = "HTML",
        disable_web_page_preview: bool = True,
    ) -> Any:
        payload: dict[str, Any] = {
            "chat_id": str(chat_id),
            "message_id": int(message_id),
            "text": text,
            "parse_mode": parse_mode,
            "disable_web_page_preview": disable_web_page_preview,
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        return await self.call("editMessageText", payload)

    async def answer_callback_query(
        self,
        callback_query_id: str,
        *,
        text: str = "",
        show_alert: bool = False,
    ) -> Any:
        return await self.call(
            "answerCallbackQuery",
            {
                "callback_query_id": callback_query_id,
                "text": text[:200],
                "show_alert": show_alert,
            },
        )

    async def get_me(self) -> Any:
        return await self.call("getMe", {})

    async def get_webhook_info(self) -> dict[str, Any]:
        res = await self.call("getWebhookInfo", {})
        return res if isinstance(res, dict) else {}

    async def get_updates(self, *, offset: int | None = None, timeout: int = 25) -> list[dict[str, Any]]:
        payload: dict[str, Any] = {
            "timeout": timeout,
            "allowed_updates": ["message", "callback_query"],
        }
        if offset is not None:
            payload["offset"] = int(offset)
        res = await self.call("getUpdates", payload, timeout=float(timeout + 10))
        return res if isinstance(res, list) else []

    async def set_webhook(self, url: str, *, secret_token: str | None = None) -> Any:
        payload: dict[str, Any] = {
            "url": url,
            "allowed_updates": ["message", "callback_query"],
        }
        if secret_token:
            payload["secret_token"] = secret_token
        return await self.call("setWebhook", payload)

    async def delete_webhook(self, *, drop_pending_updates: bool = False) -> Any:
        return await self.call("deleteWebhook", {"drop_pending_updates": drop_pending_updates})

    async def set_my_commands(self, commands: list[dict[str, str]] | None = None) -> Any:
        return await self.call("setMyCommands", {"commands": commands or BOT_COMMANDS})
