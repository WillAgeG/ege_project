"""Привязка Telegram-чатов, одноразовые токены и поиск получателей уведомлений (PostgreSQL 17)."""

from datetime import datetime, timedelta, timezone
import re
import secrets
from typing import Any

from databases.common import StorageError, User, _norm_tg_phone, hash_token
from .schema import _iso_utc, _row_to_user, _utc_now

TELEGRAM_MUTE_DURATION_DAYS = 365


def _coerce_utc_dt(val: Any) -> datetime | None:
    if val is None or val == "":
        return None
    if isinstance(val, datetime):
        return val.astimezone(timezone.utc) if val.tzinfo else val.replace(tzinfo=timezone.utc)
    raw = str(val).strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _effective_notifications_enabled(row: dict[str, Any], *, now: datetime | None = None) -> bool:
    if bool(row.get("notifications_enabled")):
        return True
    muted_until = _coerce_utc_dt(row.get("notifications_muted_until"))
    if muted_until is None:
        return False
    now_dt = _coerce_utc_dt(now) if now is not None else _utc_now()
    return muted_until <= now_dt


def _pg_row_to_tg_binding(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "chatId": str(row["chat_id"]),
        "userId": int(row["user_id"]) if row.get("user_id") is not None else None,
        "telegramUserId": str(row.get("telegram_user_id") or ""),
        "telegramUsername": str(row.get("telegram_username") or ""),
        "phoneDigits": str(row.get("phone_digits") or ""),
        "firstName": str(row.get("first_name") or ""),
        "notificationsEnabled": _effective_notifications_enabled(row),
        "linkedAt": _iso_utc(row.get("linked_at")),
        "updatedAt": _iso_utc(row.get("updated_at")),
    }


class PgTelegramMixin:
    def insert_telegram_link_token_hash(self, token_hash: str, user_id: int, ttl_sec: int = 900) -> None:
        expires_at = _utc_now() + timedelta(seconds=max(60, int(ttl_sec)))
        with self._pool.connection() as conn:
            with conn.transaction():
                conn.execute("DELETE FROM oltp.telegram_link_tokens WHERE expires_at <= NOW()")
                conn.execute(
                    """
                    INSERT INTO oltp.telegram_link_tokens (token_hash, user_id, expires_at)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (token_hash) DO UPDATE SET
                        user_id = EXCLUDED.user_id,
                        expires_at = EXCLUDED.expires_at
                    """,
                    (token_hash, int(user_id), expires_at),
                )

    def create_telegram_link_token(self, user_id: int, ttl_sec: int = 900) -> str:
        raw_token = secrets.token_urlsafe(18)
        self.insert_telegram_link_token_hash(hash_token(raw_token), user_id, ttl_sec)
        return raw_token

    def consume_telegram_link_token(self, raw_token: str) -> int | None:
        clean = (raw_token or "").strip()
        if not clean:
            return None
        th = hash_token(clean)
        with self._pool.connection() as conn:
            with conn.transaction():
                row = conn.execute(
                    """
                    DELETE FROM oltp.telegram_link_tokens
                    WHERE token_hash = %s
                    RETURNING user_id, expires_at
                    """,
                    (th,),
                ).fetchone()
                conn.execute("DELETE FROM oltp.telegram_link_tokens WHERE expires_at <= NOW()")
        if not row or row["expires_at"] <= _utc_now():
            return None
        return int(row["user_id"])

    def get_user_by_id(self, user_id: int) -> User | None:
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT id, username, display_name, email, avatar_url, auth_provider, role, roles, phone, contact_verified FROM oltp.users WHERE id = %s",
                (int(user_id),),
            ).fetchone()
        return _row_to_user(row) if row else None

    def upsert_telegram_binding(
        self,
        chat_id: str,
        *,
        user_id: int | None = None,
        telegram_user_id: str = "",
        telegram_username: str = "",
        phone_digits: str = "",
        first_name: str = "",
        notifications_enabled: bool | None = None,
    ) -> dict[str, Any]:
        cid = str(chat_id or "").strip()[:64]
        if not cid:
            raise StorageError("invalid_chat", "Не указан chat_id Telegram.", 400)
        clean_tg_uid = str(telegram_user_id or "").strip()[:64]
        clean_uname = str(telegram_username or "").strip().lstrip("@")[:64]
        clean_phone = _norm_tg_phone(phone_digits)
        clean_first = re.sub(r"\s+", " ", str(first_name or "")).strip()[:80]

        with self._pool.connection() as conn:
            with conn.transaction():
                prev = conn.execute(
                    "SELECT * FROM oltp.telegram_bindings WHERE chat_id = %s FOR UPDATE",
                    (cid,),
                ).fetchone()
                resolved_uid: int | None = int(user_id) if user_id is not None else (
                    int(prev["user_id"]) if prev and prev.get("user_id") is not None else None
                )
                if resolved_uid is None and clean_phone:
                    id_row = conn.execute(
                        """
                        SELECT user_id FROM oltp.user_identities
                        WHERE provider IN ('phone', 'telegram') AND provider_subject = %s
                        LIMIT 1
                        """,
                        (f"phone:{clean_phone}",),
                    ).fetchone()
                    if id_row:
                        resolved_uid = int(id_row["user_id"])
                if resolved_uid is None and clean_tg_uid:
                    id_row = conn.execute(
                        """
                        SELECT user_id FROM oltp.user_identities
                        WHERE provider = 'telegram' AND provider_subject = %s
                        LIMIT 1
                        """,
                        (f"tg:{clean_tg_uid}",),
                    ).fetchone()
                    if id_row:
                        resolved_uid = int(id_row["user_id"])

                if resolved_uid is not None:
                    conn.execute(
                        "DELETE FROM oltp.telegram_bindings WHERE user_id = %s AND chat_id <> %s",
                        (resolved_uid, cid),
                    )

                next_tg_uid = clean_tg_uid or (str(prev["telegram_user_id"]) if prev else "")
                next_uname = clean_uname or (str(prev["telegram_username"]) if prev else "")
                next_phone = clean_phone or (str(prev["phone_digits"]) if prev else "")
                next_first = clean_first or (str(prev["first_name"]) if prev else "")
                now_dt = _utc_now()
                if notifications_enabled is True:
                    next_notif = True
                    next_muted_until = None
                elif notifications_enabled is False:
                    next_notif = False
                    next_muted_until = now_dt + timedelta(days=TELEGRAM_MUTE_DURATION_DAYS)
                elif prev:
                    if _effective_notifications_enabled(prev, now=now_dt):
                        next_notif = True
                        next_muted_until = None
                    else:
                        next_notif = False
                        next_muted_until = prev.get("notifications_muted_until")
                else:
                    next_notif = True
                    next_muted_until = None
                row = conn.execute(
                    """
                    INSERT INTO oltp.telegram_bindings (
                        chat_id, user_id, telegram_user_id, telegram_username,
                        phone_digits, first_name, notifications_enabled, notifications_muted_until,
                        linked_at, updated_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NOW(), NOW())
                    ON CONFLICT (chat_id) DO UPDATE SET
                        user_id = EXCLUDED.user_id,
                        telegram_user_id = EXCLUDED.telegram_user_id,
                        telegram_username = EXCLUDED.telegram_username,
                        phone_digits = EXCLUDED.phone_digits,
                        first_name = EXCLUDED.first_name,
                        notifications_enabled = EXCLUDED.notifications_enabled,
                        notifications_muted_until = EXCLUDED.notifications_muted_until,
                        updated_at = NOW()
                    RETURNING *
                    """,
                    (
                        cid,
                        resolved_uid,
                        next_tg_uid,
                        next_uname,
                        next_phone,
                        next_first,
                        next_notif,
                        next_muted_until,
                    ),
                ).fetchone()
                return _pg_row_to_tg_binding(row)

    def _maybe_reenable_expired_mute(
        self,
        row: dict[str, Any] | None,
        *,
        now: datetime | None = None,
    ) -> dict[str, Any] | None:
        if row is None or bool(row.get("notifications_enabled")):
            return row
        muted_until = _coerce_utc_dt(row.get("notifications_muted_until"))
        if muted_until is None:
            return row
        now_dt = _coerce_utc_dt(now) if now is not None else _utc_now()
        if muted_until > now_dt:
            return row
        cid = str(row.get("chat_id") or "").strip()
        if not cid:
            return row
        with self._pool.connection() as wconn:
            with wconn.transaction():
                updated = wconn.execute(
                    """
                    UPDATE oltp.telegram_bindings
                    SET notifications_enabled = TRUE,
                        notifications_muted_until = NULL,
                        updated_at = NOW()
                    WHERE chat_id = %s
                      AND notifications_enabled = FALSE
                      AND notifications_muted_until IS NOT NULL
                      AND notifications_muted_until <= %s
                    RETURNING *
                    """,
                    (cid, now_dt),
                ).fetchone()
        return updated or row

    def reenable_expired_telegram_mutes(self, *, now: datetime | None = None) -> int:
        now_dt = _coerce_utc_dt(now) if now is not None else _utc_now()
        with self._pool.connection() as conn:
            with conn.transaction():
                cur = conn.execute(
                    """
                    UPDATE oltp.telegram_bindings
                    SET notifications_enabled = TRUE,
                        notifications_muted_until = NULL,
                        updated_at = NOW()
                    WHERE notifications_enabled = FALSE
                      AND notifications_muted_until IS NOT NULL
                      AND notifications_muted_until <= %s
                    """,
                    (now_dt,),
                )
                return int(cur.rowcount or 0)

    def get_telegram_binding_by_user(self, user_id: int) -> dict[str, Any] | None:
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT * FROM oltp.telegram_bindings WHERE user_id = %s ORDER BY updated_at DESC LIMIT 1",
                (int(user_id),),
            ).fetchone()
        row = self._maybe_reenable_expired_mute(row)
        return _pg_row_to_tg_binding(row) if row else None

    def get_telegram_binding_by_chat(self, chat_id: str) -> dict[str, Any] | None:
        cid = str(chat_id or "").strip()
        if not cid:
            return None
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT * FROM oltp.telegram_bindings WHERE chat_id = %s",
                (cid,),
            ).fetchone()
        row = self._maybe_reenable_expired_mute(row)
        return _pg_row_to_tg_binding(row) if row else None

    def find_telegram_chat_by_phone(self, phone_digits: str, *, include_muted: bool = False) -> str | None:
        clean = _norm_tg_phone(phone_digits)
        if not clean:
            return None
        row: dict[str, Any] | None = None
        with self._pool.connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM oltp.telegram_bindings
                WHERE phone_digits = %s
                ORDER BY updated_at DESC LIMIT 1
                """,
                (clean,),
            ).fetchone()
            if not row:
                row = conn.execute(
                    """
                    SELECT tb.* FROM oltp.user_identities ui
                    JOIN oltp.telegram_bindings tb ON tb.user_id = ui.user_id
                    WHERE ui.provider IN ('phone', 'telegram')
                      AND ui.provider_subject = %s
                    ORDER BY tb.updated_at DESC LIMIT 1
                    """,
                    (f"phone:{clean}",),
                ).fetchone()
        if not row:
            return None
        if include_muted:
            return str(row["chat_id"])
        row = self._maybe_reenable_expired_mute(row)
        if row and bool(row.get("notifications_enabled")):
            return str(row["chat_id"])
        return None

    def find_user_by_phone(self, phone_digits: str) -> User | None:
        clean = _norm_tg_phone(phone_digits)
        if not clean:
            return None
        with self._pool.connection() as conn:
            row = conn.execute(
                """
                SELECT u.id, u.username, u.display_name, u.email, u.avatar_url, u.auth_provider, u.role, u.roles, u.phone, u.contact_verified
                FROM oltp.user_identities ui
                JOIN oltp.users u ON u.id = ui.user_id
                WHERE ui.provider IN ('phone', 'telegram') AND ui.provider_subject = %s
                ORDER BY CASE WHEN 'admin' = ANY(COALESCE(u.roles, ARRAY[]::text[])) OR LOWER(COALESCE(u.role, '')) = 'admin' THEN 0 ELSE 1 END, u.id ASC
                LIMIT 1
                """,
                (f"phone:{clean}",),
            ).fetchone()
            if not row:
                row = conn.execute(
                    """
                    SELECT u.id, u.username, u.display_name, u.email, u.avatar_url, u.auth_provider, u.role, u.roles, u.phone, u.contact_verified
                    FROM oltp.telegram_bindings tb
                    JOIN oltp.users u ON u.id = tb.user_id
                    WHERE tb.phone_digits = %s AND tb.user_id IS NOT NULL
                    ORDER BY CASE WHEN 'admin' = ANY(COALESCE(u.roles, ARRAY[]::text[])) OR LOWER(COALESCE(u.role, '')) = 'admin' THEN 0 ELSE 1 END, tb.updated_at DESC
                    LIMIT 1
                    """,
                    (clean,),
                ).fetchone()
        return _row_to_user(row) if row else None

    def find_telegram_chat_for_tutor(self, tutor_id: str) -> str | None:
        tid = str(tutor_id or "").strip()
        if not tid:
            return None
        row: dict[str, Any] | None = None
        with self._pool.connection() as conn:
            tut = conn.execute(
                "SELECT user_id, telegram_handle, whatsapp_phone FROM oltp.tutors WHERE id = %s",
                (tid,),
            ).fetchone()
            if not tut:
                return None
            if tut.get("user_id") is not None:
                row = conn.execute(
                    """
                    SELECT * FROM oltp.telegram_bindings
                    WHERE user_id = %s
                    ORDER BY updated_at DESC LIMIT 1
                    """,
                    (int(tut["user_id"]),),
                ).fetchone()
            if not row:
                handle = str(tut.get("telegram_handle") or "").strip().lstrip("@").lower()
                if handle and not handle.lstrip("+").isdigit():
                    row = conn.execute(
                        """
                        SELECT * FROM oltp.telegram_bindings
                        WHERE LOWER(LTRIM(telegram_username, '@')) = %s
                        ORDER BY updated_at DESC LIMIT 1
                        """,
                        (handle,),
                    ).fetchone()
            if not row:
                wa = _norm_tg_phone(str(tut.get("whatsapp_phone") or ""))
                if wa:
                    row = conn.execute(
                        """
                        SELECT * FROM oltp.telegram_bindings
                        WHERE phone_digits = %s
                        ORDER BY updated_at DESC LIMIT 1
                        """,
                        (wa,),
                    ).fetchone()
        if not row:
            return None
        row = self._maybe_reenable_expired_mute(row)
        if row and bool(row.get("notifications_enabled")):
            return str(row["chat_id"])
        return None

    def set_telegram_notifications(
        self,
        chat_id_or_user_id: str | int,
        enabled: bool,
        *,
        by_user: bool = False,
    ) -> dict[str, Any] | None:
        flag = bool(enabled)
        muted_until = None if flag else (_utc_now() + timedelta(days=TELEGRAM_MUTE_DURATION_DAYS))
        with self._pool.connection() as conn:
            with conn.transaction():
                if by_user:
                    row = conn.execute(
                        """
                        UPDATE oltp.telegram_bindings
                        SET notifications_enabled = %s,
                            notifications_muted_until = %s,
                            updated_at = NOW()
                        WHERE user_id = %s
                        RETURNING *
                        """,
                        (flag, muted_until, int(chat_id_or_user_id)),
                    ).fetchone()
                else:
                    row = conn.execute(
                        """
                        UPDATE oltp.telegram_bindings
                        SET notifications_enabled = %s,
                            notifications_muted_until = %s,
                            updated_at = NOW()
                        WHERE chat_id = %s
                        RETURNING *
                        """,
                        (flag, muted_until, str(chat_id_or_user_id or "").strip()),
                    ).fetchone()
        return _pg_row_to_tg_binding(row) if row else None

    def unlink_telegram_binding(self, user_id: int) -> bool:
        with self._pool.connection() as conn:
            with conn.transaction():
                cur = conn.execute("DELETE FROM oltp.telegram_bindings WHERE user_id = %s", (int(user_id),))
                return int(cur.rowcount or 0) > 0

    def unlink_telegram_chat(self, chat_id: str) -> bool:
        cid = str(chat_id or "").strip()
        if not cid:
            return False
        with self._pool.connection() as conn:
            with conn.transaction():
                cur = conn.execute("DELETE FROM oltp.telegram_bindings WHERE chat_id = %s", (cid,))
                return int(cur.rowcount or 0) > 0

    def get_telegram_binding_stats(self) -> dict[str, int]:
        now_dt = _utc_now()
        with self._pool.connection() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*)::int AS total_bindings,
                    COUNT(*) FILTER (
                        WHERE notifications_enabled = TRUE
                           OR (notifications_muted_until IS NOT NULL AND notifications_muted_until <= %s)
                    )::int AS active_count,
                    COUNT(*) FILTER (
                        WHERE notifications_enabled = FALSE
                          AND (notifications_muted_until IS NULL OR notifications_muted_until > %s)
                    )::int AS muted_count
                FROM oltp.telegram_bindings
                """,
                (now_dt, now_dt),
            ).fetchone()
        return {
            "totalBindings": int((row or {}).get("total_bindings") or 0),
            "activeCount": int((row or {}).get("active_count") or 0),
            "mutedCount": int((row or {}).get("muted_count") or 0),
        }
