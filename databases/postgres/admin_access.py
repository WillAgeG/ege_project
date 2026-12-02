"""Управление белым списком телефонов администраторов и чёрным списком пользователей (PostgreSQL 17)."""

from __future__ import annotations

import re
import secrets
from typing import Any

import psycopg

from databases.common import (
    StorageError,
    _format_ru_phone,
    _norm_admin_whitelist_phone,
)

from .schema import _iso_utc


class PgAdminAccessMixin:
    """Whitelist телефонов администраторов и чёрный список (бан + отзыв сессий)."""

    @staticmethod
    def _admin_whitelist_row_to_dict(row: dict[str, Any]) -> dict[str, Any]:
        digits = str(row["phone_digits"])
        return {
            "phoneDigits": digits,
            "phone": f"+{digits}" if digits else "",
            "label": str(row.get("label") or ""),
            "addedBy": str(row.get("added_by") or "system"),
            "active": bool(row.get("active", True)),
            "createdAt": _iso_utc(row.get("created_at")),
            "updatedAt": _iso_utc(row.get("updated_at")),
        }

    def admin_list_phone_whitelist(self) -> list[dict[str, Any]]:
        with self._pool.connection() as conn:
            rows = conn.execute(
                """
                SELECT phone_digits, label, added_by, active, created_at, updated_at
                FROM oltp.admin_phone_whitelist
                WHERE active = TRUE
                ORDER BY created_at ASC, phone_digits ASC
                """
            ).fetchall()
        return [self._admin_whitelist_row_to_dict(r) for r in rows]

    def is_admin_phone_whitelisted(self, phone_digits: str) -> bool:
        clean = _norm_admin_whitelist_phone(phone_digits)
        if not (7 <= len(clean) <= 15):
            return False
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT 1 FROM oltp.admin_phone_whitelist WHERE phone_digits = %s AND active = TRUE LIMIT 1",
                (clean,),
            ).fetchone()
        return bool(row)

    def admin_add_phone_whitelist(
        self,
        phone_digits: str,
        *,
        label: str = "",
        added_by: str = "admin",
    ) -> dict[str, Any]:
        clean = _norm_admin_whitelist_phone(phone_digits)
        if not (7 <= len(clean) <= 15):
            raise StorageError("invalid_phone", "Введите корректный номер телефона (7–15 цифр).", 400)
        clean_label = re.sub(r"\s+", " ", str(label or "")).strip()[:80]
        clean_actor = str(added_by or "admin").strip()[:64] or "admin"
        with self._pool.connection() as conn:
            with conn.transaction():
                row = conn.execute(
                    """
                    INSERT INTO oltp.admin_phone_whitelist (
                        phone_digits, label, added_by, active, created_at, updated_at
                    ) VALUES (%s, %s, %s, TRUE, NOW(), NOW())
                    ON CONFLICT (phone_digits) DO UPDATE SET
                        label = CASE WHEN EXCLUDED.label <> '' THEN EXCLUDED.label ELSE oltp.admin_phone_whitelist.label END,
                        added_by = EXCLUDED.added_by,
                        active = TRUE,
                        updated_at = NOW()
                    RETURNING phone_digits, label, added_by, active, created_at, updated_at
                    """,
                    (clean, clean_label, clean_actor),
                ).fetchone()
                self._insert_outbox(
                    conn,
                    topic="vektor.user.clickstream.v1",
                    partition_key=clean,
                    event_type="admin.whitelist.added",
                    role="admin",
                    view="admin",
                    payload={"phoneDigits": clean, "label": clean_label, "addedBy": clean_actor},
                )
        return self._admin_whitelist_row_to_dict(row)

    def admin_remove_phone_whitelist(self, phone_digits: str) -> bool:
        clean = _norm_admin_whitelist_phone(phone_digits)
        if not clean:
            return False
        with self._pool.connection() as conn:
            with conn.transaction():
                cur = conn.execute(
                    "DELETE FROM oltp.admin_phone_whitelist WHERE phone_digits = %s",
                    (clean,),
                )
                removed = int(cur.rowcount or 0) > 0
                if removed:
                    self._insert_outbox(
                        conn,
                        topic="vektor.user.clickstream.v1",
                        partition_key=clean,
                        event_type="admin.whitelist.removed",
                        role="admin",
                        view="admin",
                        payload={"phoneDigits": clean},
                    )
        return removed

    @staticmethod
    def _pg_admin_blacklist_row_to_dict(row: dict[str, Any]) -> dict[str, Any]:
        pdig = _norm_admin_whitelist_phone(row.get("phone_digits"))
        u_name = str(row.get("u_display_name") or row.get("u_username") or "").strip()
        uname = str(row.get("u_username") or "").strip()
        return {
            "id": str(row["id"]),
            "userId": int(row["user_id"]) if row.get("user_id") is not None else None,
            "phoneDigits": pdig,
            "phone": _format_ru_phone(pdig),
            "displayName": str(row.get("display_name") or u_name or (f"Пользователь #{row['user_id']}" if row.get("user_id") is not None else "")),
            "username": uname,
            "reason": str(row.get("reason") or ""),
            "addedBy": str(row.get("added_by") or "admin"),
            "createdAt": _iso_utc(row.get("created_at")),
        }

    def _pg_revoke_sessions_for_blacklist(
        self,
        conn: psycopg.Connection[Any],
        *,
        user_id: int | None = None,
        phone_digits: str = "",
    ) -> None:
        uids: set[int] = set()
        if user_id is not None:
            uids.add(int(user_id))
        clean_phone = _norm_admin_whitelist_phone(phone_digits)
        if 7 <= len(clean_phone) <= 15:
            for r in conn.execute("SELECT user_id FROM oltp.user_identities WHERE provider_subject = %s", (f"phone:{clean_phone}",)).fetchall():
                uids.add(int(r["user_id"]))
            for r in conn.execute("SELECT user_id FROM oltp.telegram_bindings WHERE phone_digits = %s AND user_id IS NOT NULL", (clean_phone,)).fetchall():
                uids.add(int(r["user_id"]))
            for r in conn.execute("SELECT id, phone FROM oltp.users WHERE phone <> ''").fetchall():
                if _norm_admin_whitelist_phone(r.get("phone")) == clean_phone:
                    uids.add(int(r["id"]))
        if uids:
            conn.execute("DELETE FROM oltp.sessions WHERE user_id = ANY(%s)", (list(uids),))

    def admin_list_blacklist(self, limit: int = 200) -> list[dict[str, Any]]:
        lim = max(1, min(int(limit or 200), 500))
        with self._pool.connection() as conn:
            rows = conn.execute(
                """
                SELECT bl.*, u.username AS u_username, u.display_name AS u_display_name
                FROM oltp.user_blacklist bl
                LEFT JOIN oltp.users u ON u.id = bl.user_id
                ORDER BY bl.created_at DESC, bl.id DESC
                LIMIT %s
                """,
                (lim,),
            ).fetchall()
        return [self._pg_admin_blacklist_row_to_dict(r) for r in rows]

    def is_user_blacklisted(self, *, user_id: int | None = None, phone_digits: str = "") -> bool:
        clean_phone = _norm_admin_whitelist_phone(phone_digits)
        uid = int(user_id) if user_id is not None else None
        if uid is None and not (7 <= len(clean_phone) <= 15):
            return False
        with self._pool.connection() as conn:
            if uid is not None and 7 <= len(clean_phone) <= 15:
                row = conn.execute(
                    "SELECT 1 FROM oltp.user_blacklist WHERE user_id = %s OR phone_digits = %s LIMIT 1",
                    (uid, clean_phone),
                ).fetchone()
                return bool(row)
            if uid is not None:
                row = conn.execute("SELECT 1 FROM oltp.user_blacklist WHERE user_id = %s LIMIT 1", (uid,)).fetchone()
                if row:
                    return True
                trow = conn.execute(
                    "SELECT phone_digits FROM oltp.telegram_bindings WHERE user_id = %s AND phone_digits <> '' LIMIT 1",
                    (uid,),
                ).fetchone()
                if trow:
                    p_tg = _norm_admin_whitelist_phone(trow["phone_digits"])
                    if p_tg and conn.execute("SELECT 1 FROM oltp.user_blacklist WHERE phone_digits = %s LIMIT 1", (p_tg,)).fetchone():
                        return True
                irow = conn.execute(
                    "SELECT provider_subject FROM oltp.user_identities WHERE user_id = %s AND provider_subject LIKE 'phone:%%' LIMIT 1",
                    (uid,),
                ).fetchone()
                if irow:
                    p_id = _norm_admin_whitelist_phone(str(irow["provider_subject"])[len("phone:"):])
                    if p_id and conn.execute("SELECT 1 FROM oltp.user_blacklist WHERE phone_digits = %s LIMIT 1", (p_id,)).fetchone():
                        return True
                return False
            row = conn.execute("SELECT 1 FROM oltp.user_blacklist WHERE phone_digits = %s LIMIT 1", (clean_phone,)).fetchone()
            return bool(row)

    def admin_add_blacklist(
        self,
        *,
        phone_digits: str = "",
        user_id: int | None = None,
        display_name: str = "",
        reason: str = "",
        added_by: str = "admin",
        entry_id: str | None = None,
    ) -> dict[str, Any]:
        clean_phone = _norm_admin_whitelist_phone(phone_digits)
        if clean_phone and not (7 <= len(clean_phone) <= 15):
            raise StorageError("invalid_phone", "Введите корректный номер телефона (7–15 цифр).", 400)
        eff_uid = int(user_id) if user_id is not None else None
        clean_name = re.sub(r"\s+", " ", str(display_name or "")).strip()[:120]
        clean_reason = str(reason or "").strip()[:300]
        clean_actor = str(added_by or "admin").strip()[:64] or "admin"

        with self._pool.connection() as conn:
            with conn.transaction():
                if eff_uid is not None:
                    urow = conn.execute(
                        "SELECT id, username, display_name, email, phone, auth_provider, role, roles, verified, bumped_until, created_at FROM oltp.users WHERE id = %s",
                        (eff_uid,),
                    ).fetchone()
                    if not urow:
                        raise StorageError("not_found", "Пользователь не найден.", 404)
                    if not clean_name:
                        clean_name = str(urow.get("display_name") or urow["username"] or "").strip()[:120]
                    if not clean_phone:
                        enriched = self._pg_enrich_admin_users(conn, [urow])
                        if enriched:
                            clean_phone = enriched[0].get("phoneDigits") or ""
                elif clean_phone:
                    found_row = conn.execute(
                        """
                        SELECT u.id, u.username, u.display_name
                        FROM oltp.user_identities ui
                        JOIN oltp.users u ON u.id = ui.user_id
                        WHERE ui.provider IN ('phone', 'telegram') AND ui.provider_subject = %s
                        ORDER BY CASE WHEN 'admin' = ANY(COALESCE(u.roles, ARRAY[]::text[])) OR LOWER(COALESCE(u.role, '')) = 'admin' THEN 0 ELSE 1 END, u.id ASC
                        LIMIT 1
                        """,
                        (f"phone:{clean_phone}",),
                    ).fetchone()
                    if not found_row:
                        found_row = conn.execute(
                            """
                            SELECT u.id, u.username, u.display_name
                            FROM oltp.telegram_bindings tb
                            JOIN oltp.users u ON u.id = tb.user_id
                            WHERE tb.phone_digits = %s AND tb.user_id IS NOT NULL
                            ORDER BY CASE WHEN 'admin' = ANY(COALESCE(u.roles, ARRAY[]::text[])) OR LOWER(COALESCE(u.role, '')) = 'admin' THEN 0 ELSE 1 END, tb.updated_at DESC
                            LIMIT 1
                            """,
                            (clean_phone,),
                        ).fetchone()
                    if not found_row:
                        found_row = conn.execute(
                            """
                            SELECT id, username, display_name
                            FROM oltp.users
                            WHERE phone <> ''
                              AND (
                                  CASE
                                      WHEN length(regexp_replace(phone, '\\D', '', 'g')) = 11
                                           AND left(regexp_replace(phone, '\\D', '', 'g'), 1) = '8'
                                          THEN '7' || substr(regexp_replace(phone, '\\D', '', 'g'), 2)
                                      ELSE regexp_replace(phone, '\\D', '', 'g')
                                  END
                              ) = %s
                            ORDER BY id ASC
                            LIMIT 1
                            """,
                            (clean_phone,),
                        ).fetchone()
                    if found_row:
                        eff_uid = int(found_row["id"])
                        if not clean_name:
                            clean_name = str(found_row.get("display_name") or found_row["username"] or "").strip()[:120]

                if eff_uid is None and not clean_phone:
                    raise StorageError("invalid_blacklist_target", "Укажите номер телефона или пользователя для блокировки.", 400)

                existing_by_uid = (
                    conn.execute("SELECT * FROM oltp.user_blacklist WHERE user_id = %s FOR UPDATE", (eff_uid,)).fetchone()
                    if eff_uid is not None
                    else None
                )
                existing_by_phone = (
                    conn.execute("SELECT * FROM oltp.user_blacklist WHERE phone_digits = %s FOR UPDATE", (clean_phone,)).fetchone()
                    if clean_phone
                    else None
                )
                if existing_by_uid and existing_by_phone and str(existing_by_uid["id"]) != str(existing_by_phone["id"]):
                    if not clean_name:
                        clean_name = str(existing_by_phone.get("display_name") or "").strip()[:120]
                    if not clean_reason:
                        clean_reason = str(existing_by_phone.get("reason") or "").strip()[:300]
                    conn.execute("DELETE FROM oltp.user_blacklist WHERE id = %s", (existing_by_phone["id"],))
                    existing = existing_by_uid
                else:
                    existing = existing_by_uid or existing_by_phone

                if existing:
                    eid = str(existing["id"])
                    conn.execute(
                        """
                        UPDATE oltp.user_blacklist
                        SET user_id = COALESCE(user_id, %s),
                            phone_digits = CASE WHEN %s <> '' THEN %s ELSE phone_digits END,
                            display_name = CASE WHEN %s <> '' THEN %s ELSE display_name END,
                            reason = CASE WHEN %s <> '' THEN %s ELSE reason END,
                            added_by = %s
                        WHERE id = %s
                        """,
                        (eff_uid, clean_phone, clean_phone, clean_name, clean_name, clean_reason, clean_reason, clean_actor, eid),
                    )
                else:
                    eid = str(entry_id or f"bl-{secrets.token_hex(6)}").strip()[:64]
                    conn.execute(
                        """
                        INSERT INTO oltp.user_blacklist (id, user_id, phone_digits, display_name, reason, added_by, created_at)
                        VALUES (%s, %s, %s, %s, %s, %s, NOW())
                        """,
                        (eid, eff_uid, clean_phone, clean_name, clean_reason, clean_actor),
                    )
                self._pg_revoke_sessions_for_blacklist(conn, user_id=eff_uid, phone_digits=clean_phone)
                self._insert_outbox(
                    conn,
                    topic="vektor.user.clickstream.v1",
                    partition_key=eid,
                    event_type="admin.blacklist.added",
                    role="admin",
                    view="admin",
                    payload={"id": eid, "userId": eff_uid, "phoneDigits": clean_phone, "reason": clean_reason},
                )
                row = conn.execute(
                    """
                    SELECT bl.*, u.username AS u_username, u.display_name AS u_display_name
                    FROM oltp.user_blacklist bl
                    LEFT JOIN oltp.users u ON u.id = bl.user_id
                    WHERE bl.id = %s
                    """,
                    (eid,),
                ).fetchone()
        return self._pg_admin_blacklist_row_to_dict(row)

    def admin_remove_blacklist(self, entry_id: str) -> bool:
        clean_id = str(entry_id or "").strip()
        if not clean_id:
            return False
        clean_phone = _norm_admin_whitelist_phone(clean_id)
        with self._pool.connection() as conn:
            with conn.transaction():
                row = conn.execute(
                    "SELECT id FROM oltp.user_blacklist WHERE id = %s OR (phone_digits <> '' AND phone_digits = %s) LIMIT 1",
                    (clean_id, clean_phone),
                ).fetchone()
                if not row:
                    return False
                eid = str(row["id"])
                conn.execute("DELETE FROM oltp.user_blacklist WHERE id = %s", (eid,))
                self._insert_outbox(
                    conn,
                    topic="vektor.user.clickstream.v1",
                    partition_key=eid,
                    event_type="admin.blacklist.removed",
                    role="admin",
                    view="admin",
                    payload={"id": eid},
                )
        return True
