"""Миксин авторизации через Telegram-бота и общие утилиты форматирования/отправки."""

from __future__ import annotations

import html
import json
import os
from typing import Any

from databases.common import _norm_tg_phone

from .telegram_bot_client import logger


class TelegramBotAuthMixin:
    """Хелперы OAuth/deeplink-авторизации, форматирования и безопасной отправки сообщений."""

    @staticmethod
    def _parse_json_meta(raw: Any) -> dict[str, Any]:
        try:
            meta = json.loads(raw or "{}")
            return meta if isinstance(meta, dict) else {}
        except ValueError:
            return {}

    def _mark_bot_auth_verified(
        self,
        auth_tok: str,
        *,
        phone_digits: str,
        chat_id: str,
        tg_uid: str,
        tg_username: str,
        first_name: str,
    ) -> bool:
        if not auth_tok or not hasattr(self.db, "get_oauth_state_data") or not hasattr(self.db, "upsert_oauth_state_by_key"):
            return False
        auth_rec = self.db.get_oauth_state_data(auth_tok, "telegram_bot_auth")
        if not auth_rec:
            return False
        meta = self._parse_json_meta(auth_rec.get("codeVerifier"))
        meta.update({
            "status": "verified",
            "phoneDigits": str(phone_digits or ""),
            "chatId": str(chat_id or ""),
            "telegramUserId": str(tg_uid or ""),
            "telegramUsername": str(tg_username or ""),
            "firstName": str(first_name or ""),
        })
        self.db.upsert_oauth_state_by_key(
            auth_tok,
            "telegram_bot_auth",
            json.dumps(meta, ensure_ascii=False),
            str(auth_rec.get("redirectUri") or ""),
            ttl_sec=300,
            role=str(auth_rec.get("role") or "student"),
            next_url=str(auth_rec.get("nextUrl") or "/"),
            link_user_id=auth_rec.get("linkUserId"),
        )
        return True

    def _site_url(self) -> str:
        base = (self.settings.public_base_url or "").strip().rstrip("/")
        if base:
            return base
        if getattr(self.settings, "is_production", False):
            logger.warning("PUBLIC_BASE_URL is not configured in production; falling back to localhost URL")
        port = (os.environ.get("PORT") or "8770").strip() or "8770"
        return f"http://127.0.0.1:{port}"

    def _bot_auth_open_url(self, auth_tok: str, meta: dict[str, Any] | None = None) -> str:
        origin = str((meta or {}).get("returnOrigin") or "").strip().rstrip("/") or self._site_url()
        return f"{origin}/api/auth/telegram/bot-session/{auth_tok}/open"

    async def _send_auth_confirmed(self, chat_id: str, phone_digits: str, open_url: str) -> None:
        if open_url.startswith("https://"):
            text = (
                f"✅ <b>Телефон +{self._esc(phone_digits)} подтверждён!</b>\n\n"
                "Нажмите кнопку ниже, чтобы вернуться на сайт:"
            )
            reply_markup: dict[str, Any] = {
                "inline_keyboard": [[{"text": "🌐 Вернуться на сайт Вектор", "url": open_url}]]
            }
        else:
            text = (
                f"✅ <b>Телефон +{self._esc(phone_digits)} подтверждён!</b>\n\n"
                f"👉 Вернуться в браузер:\n{self._esc(open_url)}"
            )
            reply_markup = {"remove_keyboard": True}
        await self._safe_send(chat_id, text, reply_markup=reply_markup)

    def _mark_admin_bot_auth_verified(
        self,
        auth_tok: str,
        *,
        phone_digits: str,
        chat_id: str,
        tg_uid: str,
        tg_username: str,
        first_name: str,
    ) -> tuple[bool, str]:
        if not auth_tok or not hasattr(self.db, "get_oauth_state_data") or not hasattr(self.db, "upsert_oauth_state_by_key"):
            return False, "expired"
        auth_rec = self.db.get_oauth_state_data(auth_tok, "admin_telegram_bot_auth")
        if not auth_rec:
            return False, "expired"
        meta = self._parse_json_meta(auth_rec.get("codeVerifier"))
        clean_phone = _norm_tg_phone(phone_digits)
        expected = _norm_tg_phone(str(meta.get("expectedDigits") or ""))
        if expected and clean_phone != expected:
            meta.update(
                {
                    "status": "denied",
                    "error": "Номер телефона в Telegram не совпадает с указанным на сайте.",
                    "phoneDigits": clean_phone,
                    "chatId": str(chat_id or ""),
                }
            )
            self.db.upsert_oauth_state_by_key(
                auth_tok,
                "admin_telegram_bot_auth",
                json.dumps(meta, ensure_ascii=False),
                str(auth_rec.get("redirectUri") or ""),
                ttl_sec=120,
                role="tutor",
                next_url="/admin",
                link_user_id=auth_rec.get("linkUserId"),
            )
            return False, "phone_mismatch"
        meta.update(
            {
                "status": "verified",
                "error": "",
                "phoneDigits": clean_phone,
                "chatId": str(chat_id or ""),
                "telegramUserId": str(tg_uid or ""),
                "telegramUsername": str(tg_username or ""),
                "firstName": str(first_name or ""),
            }
        )
        self.db.upsert_oauth_state_by_key(
            auth_tok,
            "admin_telegram_bot_auth",
            json.dumps(meta, ensure_ascii=False),
            str(auth_rec.get("redirectUri") or ""),
            ttl_sec=300,
            role="tutor",
            next_url="/admin",
            link_user_id=auth_rec.get("linkUserId"),
        )
        return True, "ok"

    def _admin_bot_auth_open_url(self, auth_tok: str, meta: dict[str, Any] | None = None) -> str:
        origin = str((meta or {}).get("returnOrigin") or "").strip().rstrip("/") or self._site_url()
        return f"{origin}/api/admin/auth/bot-session/{auth_tok}/open"

    async def _send_admin_auth_confirmed(self, chat_id: str, phone_digits: str, open_url: str) -> None:
        if open_url.startswith("https://"):
            text = (
                f"🛡️ <b>Вход в админ-панель для +{self._esc(phone_digits)} подтверждён!</b>\n\n"
                "Нажмите кнопку ниже, чтобы вернуться в админку:"
            )
            reply_markup: dict[str, Any] = {
                "inline_keyboard": [[{"text": "🛡️ Вернуться в админ-панель", "url": open_url}]]
            }
        else:
            text = (
                f"🛡️ <b>Вход в админ-панель для +{self._esc(phone_digits)} подтверждён!</b>\n\n"
                f"👉 Вернуться в браузер:\n{self._esc(open_url)}"
            )
            reply_markup = {"remove_keyboard": True}
        await self._safe_send(chat_id, text, reply_markup=reply_markup)

    @staticmethod
    def _esc(val: Any) -> str:
        return html.escape(str(val or ""), quote=True)

    @staticmethod
    def _fmt_rub(val: Any) -> str:
        try:
            n = int(val or 0)
        except (TypeError, ValueError):
            n = 0
        return f"{n:,}".replace(",", " ") + " ₽"

    async def _safe_send(
        self,
        chat_id: str | int,
        text: str,
        *,
        reply_markup: dict[str, Any] | None = None,
    ) -> bool:
        if not self.client.enabled:
            return False
        try:
            await self.client.send_message(chat_id, text, reply_markup=reply_markup)
            return True
        except Exception as exc:
            logger.warning("Telegram send_message failed for chat %s: %s", chat_id, exc)
            return False

    def _publish_rt(
        self,
        *,
        channel: str,
        event_type: str,
        title: str,
        message: str,
        tutor_slug: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        if self._realtime is None:
            return
        try:
            self._realtime.publish(
                self.db,
                channel=channel,
                event_type=event_type,
                title=title,
                message=message,
                tutor_slug=tutor_slug,
                payload=payload or {},
            )
        except Exception as exc:
            logger.warning("Realtime publish from Telegram bot failed: %s", exc)
