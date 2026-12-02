"""Авторизация, OAuth, сессии и документы прогресса (PostgreSQL 17)."""

from datetime import datetime, timedelta, timezone
import hmac
import re
import secrets
import time
from typing import Any

from backend import fast_json as json

import psycopg
from psycopg.types.json import Jsonb

from databases.common import (
    StorageError,
    User,
    deep_merge,
    hash_password,
    hash_token,
    validate_display_name,
    validate_doc_name,
    validate_email,
    validate_password,
    validate_registration_role,
    validate_username,
    verify_password,
)
from .schema import _doc_outbox_meta, _iso_utc, _row_to_user, _utc_now


class PgAuthDocsMixin:
    def _sync_user_profile_from_doc(
        self,
        conn: psycopg.Connection[Any],
        user_id: int,
        doc: dict[str, Any],
        changed_keys: set[str],
        *,
        allow_phone_sync: bool = True,
    ) -> None:
        sets: list[str] = []
        params: list[Any] = []
        if "name" in changed_keys:
            clean_name = validate_display_name(doc.get("name"))
            if clean_name:
                sets.append("display_name = %s")
                params.append(clean_name)
        if "photo" in changed_keys:
            raw_photo = str(doc.get("photo") or "").strip()
            sets.append("avatar_url = %s")
            params.append(raw_photo[:220_000] if raw_photo else None)
        if allow_phone_sync and "phone" in changed_keys:
            sets.append("phone = %s")
            params.append(str(doc.get("phone") or "").strip()[:32])
        if allow_phone_sync and "phoneCountry" in changed_keys:
            sets.append("phone_country = %s")
            params.append(str(doc.get("phoneCountry") or "RU").strip().upper()[:12] or "RU")
        if "city" in changed_keys:
            sets.append("city = %s")
            params.append(str(doc.get("city") or "").strip()[:64])
        if "grade" in changed_keys:
            sets.append("grade = %s")
            params.append(str(doc.get("grade") or "").strip()[:64])
        if "goal" in changed_keys:
            sets.append("goal = %s")
            params.append(str(doc.get("goal") or "").strip()[:320])
        if sets:
            params.append(int(user_id))
            conn.execute(f"UPDATE oltp.users SET {', '.join(sets)} WHERE id = %s", tuple(params))

    def create_user(
        self,
        raw_username: str,
        raw_password: str,
        *,
        email: str | None = None,
        display_name: str = "",
        role: str = "student",
        max_users: int = 0,
    ) -> User:
        username = validate_username(raw_username)
        password = validate_password(raw_password)
        clean_email = validate_email(email)
        clean_display = validate_display_name(display_name)
        clean_role = validate_registration_role(role)
        email_lower = clean_email.lower() if clean_email else None
        pw_hash = hash_password(password)

        with self._pool.connection() as conn:
            with conn.transaction():
                if max_users > 0:
                    cnt_row = conn.execute("SELECT COUNT(*) AS cnt FROM oltp.users").fetchone()
                    if cnt_row and int(cnt_row["cnt"]) >= max_users:
                        raise StorageError(
                            "user_limit",
                            "Достигнут лимит регистраций на этом сервере.",
                            403,
                        )
                if conn.execute(
                    "SELECT 1 FROM oltp.users WHERE username_lower = %s",
                    (username.lower(),),
                ).fetchone():
                    raise StorageError("username_taken", "Такой логин уже занят.", 409)
                if email_lower and conn.execute(
                    "SELECT 1 FROM oltp.users WHERE email_lower = %s",
                    (email_lower,),
                ).fetchone():
                    raise StorageError("email_taken", "Этот email уже зарегистрирован.", 409)

                try:
                    row = conn.execute(
                        """
                        INSERT INTO oltp.users (
                            username, username_lower, password_hash, display_name,
                            email, email_lower, avatar_url, auth_provider, role, roles
                        ) VALUES (%s, %s, %s, %s, %s, %s, NULL, 'local', %s, ARRAY[%s]::text[])
                        RETURNING id, username, display_name, email, avatar_url, auth_provider, role, roles, phone, contact_verified
                        """,
                        (username, username.lower(), pw_hash, clean_display, clean_email, email_lower, clean_role, clean_role),
                    ).fetchone()
                except psycopg.errors.UniqueViolation as exc:
                    msg = str(exc).lower()
                    if "email" in msg:
                        raise StorageError("email_taken", "Этот email уже зарегистрирован.", 409) from exc
                    raise StorageError("username_taken", "Такой логин уже занят.", 409) from exc

                uid = int(row["id"])
                conn.execute(
                    """
                    INSERT INTO oltp.user_identities (provider, provider_subject, user_id, email)
                    VALUES ('local', %s, %s, %s)
                    ON CONFLICT (provider, provider_subject) DO NOTHING
                    """,
                    (username.lower(), uid, clean_email),
                )
                self._insert_outbox(
                    conn,
                    topic="vektor.user.clickstream.v1",
                    partition_key=str(uid),
                    event_type="auth.user.registered",
                    user_id=uid,
                    role=clean_role,
                    view="auth",
                    payload={"username": username, "authProvider": "local", "role": clean_role},
                )
                return _row_to_user(row)

    def authenticate(self, raw_login: str, raw_password: str) -> User | None:
        login_val = (raw_login or "").strip().lower()
        if not login_val or not isinstance(raw_password, str):
            return None
        with self._pool.connection() as conn:
            row = conn.execute(
                """
                SELECT id, username, password_hash, display_name, email, avatar_url, auth_provider, role, roles, phone, contact_verified
                FROM oltp.users
                WHERE username_lower = %s OR (email_lower IS NOT NULL AND email_lower = %s)
                """,
                (login_val, login_val),
            ).fetchone()
        if not row or not verify_password(raw_password, str(row["password_hash"] or "")):
            return None
        return _row_to_user(row)

    def insert_oauth_state_hash(
        self,
        state_hash: str,
        provider: str,
        code_verifier: str,
        redirect_uri: str,
        ttl_sec: int = 600,
        *,
        role: str = "student",
        next_url: str = "/",
        link_user_id: int | None = None,
    ) -> None:
        clean_role = validate_registration_role(role)
        clean_next = str(next_url or "/").strip()[:256] or "/"
        clean_link_uid = int(link_user_id) if link_user_id is not None else None
        expires_at = _utc_now() + timedelta(seconds=ttl_sec)
        with self._pool.connection() as conn:
            with conn.transaction():
                conn.execute("DELETE FROM oltp.oauth_states WHERE expires_at <= NOW()")
                conn.execute(
                    """
                    INSERT INTO oltp.oauth_states (
                        state_hash, provider, code_verifier, redirect_uri, role, next_url, link_user_id, expires_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (state_hash) DO NOTHING
                    """,
                    (state_hash, provider, code_verifier, redirect_uri, clean_role, clean_next, clean_link_uid, expires_at),
                )

    def create_oauth_state(
        self,
        provider: str,
        code_verifier: str,
        redirect_uri: str,
        ttl_sec: int = 600,
        *,
        role: str = "student",
        next_url: str = "/",
        link_user_id: int | None = None,
    ) -> str:
        raw_state = secrets.token_urlsafe(32)
        self.insert_oauth_state_hash(
            hash_token(raw_state),
            provider,
            code_verifier,
            redirect_uri,
            ttl_sec,
            role=role,
            next_url=next_url,
            link_user_id=link_user_id,
        )
        return raw_state

    def upsert_oauth_state_by_key(
        self,
        raw_state: str,
        provider: str,
        code_verifier: str,
        redirect_uri: str = "",
        ttl_sec: int = 600,
        *,
        role: str = "student",
        next_url: str = "/",
        link_user_id: int | None = None,
    ) -> None:
        if not raw_state:
            return
        sh = hash_token(raw_state)
        clean_role = validate_registration_role(role)
        clean_next = str(next_url or "/").strip()[:256] or "/"
        clean_link_uid = int(link_user_id) if link_user_id is not None else None
        expires_at = _utc_now() + timedelta(seconds=max(30, int(ttl_sec)))
        with self._pool.connection() as conn:
            with conn.transaction():
                conn.execute("DELETE FROM oltp.oauth_states WHERE expires_at <= NOW()")
                conn.execute(
                    """
                    INSERT INTO oltp.oauth_states (
                        state_hash, provider, code_verifier, redirect_uri, role, next_url, link_user_id, expires_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (state_hash) DO UPDATE SET
                        provider = excluded.provider,
                        code_verifier = excluded.code_verifier,
                        redirect_uri = excluded.redirect_uri,
                        role = excluded.role,
                        next_url = excluded.next_url,
                        link_user_id = excluded.link_user_id,
                        expires_at = excluded.expires_at
                    """,
                    (sh, provider, code_verifier, redirect_uri, clean_role, clean_next, clean_link_uid, expires_at),
                )

    def get_oauth_state_data(self, raw_state: str, provider: str) -> dict[str, Any] | None:
        if not raw_state:
            return None
        sh = hash_token(raw_state)
        with self._pool.connection() as conn:
            row = conn.execute(
                """
                SELECT code_verifier, redirect_uri, role, next_url, link_user_id, expires_at
                FROM oltp.oauth_states
                WHERE state_hash = %s AND provider = %s
                """,
                (sh, provider),
            ).fetchone()
        if not row or row["expires_at"] <= _utc_now():
            return None
        role_val = "tutor" if str(row.get("role") or "").strip().lower() == "tutor" else "student"
        next_val = str(row.get("next_url") or "/").strip()[:256] or "/"
        link_uid = int(row["link_user_id"]) if row.get("link_user_id") is not None else None
        return {
            "codeVerifier": str(row["code_verifier"]),
            "redirectUri": str(row["redirect_uri"]),
            "role": role_val,
            "nextUrl": next_val,
            "linkUserId": link_uid,
        }

    def consume_oauth_state_data(self, raw_state: str, provider: str) -> dict[str, Any] | None:
        if not raw_state:
            return None
        sh = hash_token(raw_state)
        with self._pool.connection() as conn:
            with conn.transaction():
                row = conn.execute(
                    """
                    DELETE FROM oltp.oauth_states
                    WHERE state_hash = %s AND provider = %s
                    RETURNING code_verifier, redirect_uri, role, next_url, link_user_id, expires_at
                    """,
                    (sh, provider),
                ).fetchone()
        if not row or row["expires_at"] <= _utc_now():
            return None
        role_val = "tutor" if str(row.get("role") or "").strip().lower() == "tutor" else "student"
        next_val = str(row.get("next_url") or "/").strip()[:256] or "/"
        link_uid = int(row["link_user_id"]) if row.get("link_user_id") is not None else None
        return {
            "codeVerifier": str(row["code_verifier"]),
            "redirectUri": str(row["redirect_uri"]),
            "role": role_val,
            "nextUrl": next_val,
            "linkUserId": link_uid,
        }

    def consume_oauth_state(self, raw_state: str, provider: str) -> tuple[str, str, str, str] | None:
        data = self.consume_oauth_state_data(raw_state, provider)
        if not data:
            return None
        return data["codeVerifier"], data["redirectUri"], data["role"], data["nextUrl"]

    def _generate_unique_username(self, conn: psycopg.Connection[Any], hint: str) -> str:
        cleaned = re.sub(r"[^0-9A-Za-z_.\-]+", "_", (hint or "").strip()).strip("_.-")
        if len(cleaned) < 2:
            cleaned = "user"
        base = cleaned[:24]
        candidate = base
        for idx in range(50):
            if idx > 0:
                suffix = f"_{idx}"
                candidate = base[: 32 - len(suffix)] + suffix
            if not conn.execute(
                "SELECT 1 FROM oltp.users WHERE username_lower = %s",
                (candidate.lower(),),
            ).fetchone():
                return candidate
        return f"{base[:20]}_{secrets.token_hex(3)}"

    def upsert_oauth_user(
        self,
        provider: str,
        subject: str,
        *,
        email: str | None = None,
        email_verified: bool = False,
        display_name: str = "",
        avatar_url: str | None = None,
        role: str = "student",
        max_users: int = 0,
    ) -> User:
        clean_email = validate_email(email) if email else None
        email_lower = clean_email.lower() if clean_email else None
        clean_display = validate_display_name(display_name)
        clean_avatar = (avatar_url or "").strip()[:500] or None
        clean_role = validate_registration_role(role)

        with self._pool.connection() as conn:
            with conn.transaction():
                id_row = conn.execute(
                    """
                    SELECT u.id, u.username, u.display_name, u.email, u.avatar_url, u.auth_provider, u.role, u.roles, u.phone, u.contact_verified
                    FROM oltp.user_identities ui
                    JOIN oltp.users u ON u.id = ui.user_id
                    WHERE ui.provider = %s AND ui.provider_subject = %s
                    """,
                    (provider, subject),
                ).fetchone()
                is_phone_subj = bool(provider == "phone" or str(subject).startswith("phone:"))
                subj_digits = re.sub(r"\D+", "", str(subject)) if is_phone_subj else ""
                if len(subj_digits) == 11 and subj_digits.startswith("8"):
                    subj_digits = "7" + subj_digits[1:]
                subj_phone = f"+{subj_digits}" if subj_digits else ""
                if id_row:
                    uid = int(id_row["id"])
                    next_display = clean_display or str(id_row["display_name"] or "")
                    next_avatar = clean_avatar or id_row["avatar_url"]
                    next_email = clean_email if (clean_email and email_verified) else id_row["email"]
                    next_email_lower = next_email.lower() if next_email else None
                    next_phone = (str(id_row.get("phone") or "").strip() or subj_phone) if is_phone_subj else str(id_row.get("phone") or "")
                    next_cv = True if is_phone_subj else bool(id_row.get("contact_verified") or False)
                    refreshed = conn.execute(
                        """
                        UPDATE oltp.users
                        SET display_name = %s, avatar_url = %s, email = %s, email_lower = %s,
                            phone = %s, contact_verified = %s
                        WHERE id = %s
                        RETURNING id, username, display_name, email, avatar_url, auth_provider, role, roles, phone, contact_verified
                        """,
                        (next_display, next_avatar, next_email, next_email_lower, next_phone, next_cv, uid),
                    ).fetchone()
                    self._insert_outbox(
                        conn,
                        topic="vektor.user.clickstream.v1",
                        partition_key=str(uid),
                        event_type="auth.user.registered",
                        user_id=uid,
                        role="student",
                        view="auth",
                        payload={"username": str(refreshed["username"]), "authProvider": provider, "action": "login"},
                    )
                    return _row_to_user(refreshed)

                if email_lower and email_verified:
                    email_row = conn.execute(
                        """
                        SELECT id, username, display_name, email, avatar_url, auth_provider, role, roles, phone, contact_verified
                        FROM oltp.users
                        WHERE email_lower = %s
                        """,
                        (email_lower,),
                    ).fetchone()
                    if email_row:
                        uid = int(email_row["id"])
                        next_display = str(email_row["display_name"] or "") or clean_display
                        next_avatar = email_row["avatar_url"] or clean_avatar
                        refreshed = conn.execute(
                            """
                            UPDATE oltp.users
                            SET display_name = %s, avatar_url = %s
                            WHERE id = %s
                            RETURNING id, username, display_name, email, avatar_url, auth_provider, role, roles, phone, contact_verified
                            """,
                            (next_display, next_avatar, uid),
                        ).fetchone()
                        conn.execute(
                            """
                            INSERT INTO oltp.user_identities (provider, provider_subject, user_id, email)
                            VALUES (%s, %s, %s, %s)
                            ON CONFLICT (provider, provider_subject) DO NOTHING
                            """,
                            (provider, subject, uid, clean_email),
                        )
                        self._insert_outbox(
                            conn,
                            topic="vektor.user.clickstream.v1",
                            partition_key=str(uid),
                            event_type="auth.user.registered",
                            user_id=uid,
                            role="student",
                            view="auth",
                            payload={"username": str(refreshed["username"]), "authProvider": provider, "action": "linked"},
                        )
                        return _row_to_user(refreshed)

                if max_users > 0:
                    cnt_row = conn.execute("SELECT COUNT(*) AS cnt FROM oltp.users").fetchone()
                    if cnt_row and int(cnt_row["cnt"]) >= max_users:
                        raise StorageError(
                            "user_limit",
                            "Достигнут лимит регистраций на этом сервере.",
                            403,
                        )

                phone_digits = subj_digits or (re.sub(r"\D+", "", subject) if provider in ("phone", "telegram") else "")
                phone_hint = f"u_{phone_digits[-4:]}" if len(phone_digits) >= 4 else ""
                hint = (clean_email.split("@", 1)[0] if clean_email else "") or phone_hint or clean_display or "user"
                username = self._generate_unique_username(conn, hint)
                stored_email = clean_email if email_verified else None
                stored_email_lower = email_lower if email_verified else None
                init_phone = subj_phone if is_phone_subj else ""
                init_cv = bool(is_phone_subj and subj_digits)
                row = conn.execute(
                    """
                    INSERT INTO oltp.users (
                        username, username_lower, password_hash, display_name,
                        email, email_lower, avatar_url, auth_provider, role, roles,
                        phone, contact_verified
                    ) VALUES (%s, %s, '', %s, %s, %s, %s, %s, %s, ARRAY[%s]::text[], %s, %s)
                    RETURNING id, username, display_name, email, avatar_url, auth_provider, role, roles, phone, contact_verified
                    """,
                    (
                        username,
                        username.lower(),
                        clean_display,
                        stored_email,
                        stored_email_lower,
                        clean_avatar,
                        provider,
                        clean_role,
                        clean_role,
                        init_phone,
                        init_cv,
                    ),
                ).fetchone()
                uid = int(row["id"])
                conn.execute(
                    """
                    INSERT INTO oltp.user_identities (provider, provider_subject, user_id, email)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (provider, provider_subject) DO NOTHING
                    """,
                    (provider, subject, uid, stored_email),
                )
                self._insert_outbox(
                    conn,
                    topic="vektor.user.clickstream.v1",
                    partition_key=str(uid),
                    event_type="auth.user.registered",
                    user_id=uid,
                    role=clean_role,
                    view="auth",
                    payload={"username": username, "authProvider": provider, "role": clean_role, "action": "created"},
                )
                return _row_to_user(row)

    def get_user_linked_providers(self, user_id: int) -> dict[str, Any]:
        uid = int(user_id)
        with self._pool.connection() as conn:
            u_row = conn.execute(
                "SELECT auth_provider, email, username FROM oltp.users WHERE id = %s",
                (uid,),
            ).fetchone()
            id_rows = conn.execute(
                "SELECT provider, provider_subject, email FROM oltp.user_identities WHERE user_id = %s ORDER BY created_at",
                (uid,),
            ).fetchall()
            tg_row = conn.execute(
                "SELECT telegram_username FROM oltp.telegram_bindings WHERE user_id = %s ORDER BY updated_at DESC LIMIT 1",
                (uid,),
            ).fetchone()
        auth_prov = str(u_row.get("auth_provider") or "local") if u_row else "local"
        user_email = str(u_row.get("email") or "").strip() if u_row else ""
        providers_map: dict[str, dict[str, str]] = {}
        for r in id_rows:
            prov = str(r.get("provider") or "").strip().lower()
            if prov and prov not in providers_map:
                providers_map[prov] = {
                    "subject": str(r.get("provider_subject") or ""),
                    "email": str(r.get("email") or "").strip(),
                }
        google_info = providers_map.get("google")
        google_connected = bool(google_info is not None or auth_prov == "google")
        google_email = str((google_info and google_info.get("email")) or (user_email if google_connected else "") or "").strip()
        gh_info = providers_map.get("github")
        gh_connected = bool(gh_info is not None or auth_prov == "github")
        gh_email = str((gh_info and gh_info.get("email")) or (user_email if auth_prov == "github" else "") or "").strip()
        gh_username = str(u_row.get("username") or "").strip() if (u_row and auth_prov == "github") else ""
        tg_info = providers_map.get("telegram")
        tg_bot_linked = bool(tg_row)
        tg_bot_username = str(tg_row.get("telegram_username") or "").strip().lstrip("@") if tg_row else ""
        tg_connected = bool(tg_info is not None or tg_bot_linked or auth_prov == "telegram")
        return {
            "local": {"connected": bool("local" in providers_map or auth_prov == "local")},
            "phone": {"connected": bool("phone" in providers_map or auth_prov == "phone")},
            "google": {"connected": google_connected, "email": google_email},
            "github": {"connected": gh_connected, "email": gh_email, "username": gh_username},
            "telegram": {
                "connected": tg_connected,
                "username": tg_bot_username,
                "botLinked": tg_bot_linked,
            },
        }

    def link_oauth_identity(
        self,
        user_id: int,
        provider: str,
        subject: str,
        *,
        email: str | None = None,
        email_verified: bool = False,
        avatar_url: str | None = None,
    ) -> User:
        uid = int(user_id)
        prov = str(provider or "").strip().lower()
        subj = str(subject or "").strip()
        clean_email = validate_email(email) if email else None
        stored_email = clean_email if (clean_email and email_verified) else None
        clean_email_lower = stored_email.lower() if stored_email else None
        clean_avatar = (avatar_url or "").strip()[:500] or None

        with self._pool.connection() as conn:
            with conn.transaction():
                u_row = conn.execute(
                    "SELECT id, username, display_name, email, email_lower, avatar_url, auth_provider, role, roles, phone, contact_verified FROM oltp.users WHERE id = %s FOR UPDATE",
                    (uid,),
                ).fetchone()
                if not u_row:
                    raise StorageError("not_found", "Пользователь не найден.", 404)

                existing = conn.execute(
                    "SELECT user_id FROM oltp.user_identities WHERE provider = %s AND provider_subject = %s",
                    (prov, subj),
                ).fetchone()
                if existing and int(existing["user_id"]) != uid:
                    label = {"google": "Google", "github": "GitHub", "telegram": "Telegram"}.get(prov, prov)
                    raise StorageError(
                        f"{prov}_already_linked",
                        f"Этот аккаунт {label} уже привязан к другому пользователю.",
                        409,
                    )

                if existing:
                    if stored_email:
                        conn.execute(
                            "UPDATE oltp.user_identities SET email = %s WHERE provider = %s AND provider_subject = %s",
                            (stored_email, prov, subj),
                        )
                else:
                    conn.execute(
                        """
                        INSERT INTO oltp.user_identities (provider, provider_subject, user_id, email)
                        VALUES (%s, %s, %s, %s)
                        """,
                        (prov, subj, uid, stored_email),
                    )

                sets: list[str] = []
                params: list[Any] = []
                if clean_avatar and not u_row.get("avatar_url"):
                    sets.append("avatar_url = %s")
                    params.append(clean_avatar)
                if clean_email_lower and not u_row.get("email"):
                    conflict = conn.execute(
                        "SELECT 1 FROM oltp.users WHERE email_lower = %s AND id <> %s",
                        (clean_email_lower, uid),
                    ).fetchone()
                    if not conflict:
                        sets.append("email = %s")
                        params.append(stored_email)
                        sets.append("email_lower = %s")
                        params.append(clean_email_lower)
                if sets:
                    params.append(uid)
                    conn.execute(f"UPDATE oltp.users SET {', '.join(sets)} WHERE id = %s", tuple(params))

                refreshed = conn.execute(
                    "SELECT id, username, display_name, email, avatar_url, auth_provider, role, roles, phone, contact_verified FROM oltp.users WHERE id = %s",
                    (uid,),
                ).fetchone()
                self._insert_outbox(
                    conn,
                    topic="vektor.user.clickstream.v1",
                    partition_key=str(uid),
                    event_type="auth.user.registered",
                    user_id=uid,
                    role=str(refreshed.get("role") or "student"),
                    view="auth",
                    payload={"username": str(refreshed["username"]), "authProvider": prov, "action": "linked_explicit"},
                )
                return _row_to_user(refreshed)

    def mark_phone_verified(
        self,
        user_id: int,
        phone: str,
        *,
        phone_digits: str,
        phone_country: str = "RU",
        channel: str = "wa",
    ) -> User:
        """Серверно привязывает подтверждённый телефон к пользователю, запрещая дубли на других аккаунтах."""
        uid = int(user_id)
        digits = re.sub(r"\D+", "", str(phone_digits or ""))
        if len(digits) == 11 and digits.startswith("8"):
            digits = "7" + digits[1:]
        if not (7 <= len(digits) <= 15):
            raise StorageError("invalid_phone", "Введи корректный номер телефона.", 400)
        clean_phone = (str(phone or "").strip() or f"+{digits}")[:32]
        clean_country = (str(phone_country or "RU").strip().upper()[:12] or "RU")
        ch_label = {"wa": "WhatsApp", "sms": "SMS", "tg": "Telegram", "direct": "Телефон"}.get(str(channel or "").strip().lower(), "Телефон")
        subj = f"phone:{digits}"

        with self._pool.connection() as conn:
            with conn.transaction():
                u_row = conn.execute(
                    "SELECT id, role FROM oltp.users WHERE id = %s FOR UPDATE",
                    (uid,),
                ).fetchone()
                if not u_row:
                    raise StorageError("not_found", "Пользователь не найден.", 404)

                dup_id = conn.execute(
                    """
                    SELECT user_id FROM oltp.user_identities
                    WHERE provider IN ('phone', 'telegram') AND provider_subject = %s AND user_id <> %s
                    LIMIT 1
                    """,
                    (subj, uid),
                ).fetchone()
                if dup_id:
                    raise StorageError(
                        "phone_already_linked",
                        "Этот номер телефона уже привязан к другому аккаунту.",
                        409,
                    )
                dup_user = conn.execute(
                    """
                    SELECT id FROM oltp.users
                    WHERE contact_verified = TRUE
                      AND id <> %s
                      AND regexp_replace(COALESCE(phone, ''), '\\D', '', 'g') = %s
                    LIMIT 1
                    """,
                    (uid, digits),
                ).fetchone()
                if dup_user:
                    raise StorageError(
                        "phone_already_linked",
                        "Этот номер телефона уже привязан к другому аккаунту.",
                        409,
                    )

                conn.execute(
                    "DELETE FROM oltp.user_identities WHERE user_id = %s AND provider = 'phone' AND provider_subject <> %s",
                    (uid, subj),
                )
                conn.execute(
                    """
                    INSERT INTO oltp.user_identities (provider, provider_subject, user_id, email)
                    VALUES ('phone', %s, %s, NULL)
                    ON CONFLICT (provider, provider_subject) DO NOTHING
                    """,
                    (subj, uid),
                )
                refreshed = conn.execute(
                    """
                    UPDATE oltp.users
                    SET phone = %s,
                        phone_country = %s,
                        contact_verified = TRUE
                    WHERE id = %s
                    RETURNING id, username, display_name, email, avatar_url, auth_provider, role, roles, phone, contact_verified
                    """,
                    (clean_phone, clean_country, uid),
                ).fetchone()

                doc_row = conn.execute(
                    "SELECT data FROM oltp.docs WHERE user_id = %s AND name = 'profile' FOR UPDATE",
                    (uid,),
                ).fetchone()
                cur_prof = doc_row["data"] if (doc_row and isinstance(doc_row["data"], dict)) else {}
                next_prof = deep_merge(
                    cur_prof,
                    {
                        "phone": clean_phone,
                        "phoneCountry": clean_country,
                        "contactVerified": True,
                        "messengerContact": clean_phone,
                        "messengerApp": ch_label,
                    },
                )
                conn.execute(
                    """
                    INSERT INTO oltp.docs (user_id, name, data, updated_at)
                    VALUES (%s, 'profile', %s, NOW())
                    ON CONFLICT (user_id, name) DO UPDATE SET
                        data = EXCLUDED.data,
                        updated_at = NOW()
                    """,
                    (uid, Jsonb(next_prof)),
                )
                self._insert_outbox(
                    conn,
                    topic="vektor.user.clickstream.v1",
                    partition_key=str(uid),
                    event_type="auth.phone.verified",
                    user_id=uid,
                    role=str(refreshed.get("role") or "student"),
                    view="auth",
                    payload={"phoneDigitsTail": digits[-4:], "channel": channel},
                )
                return _row_to_user(refreshed)

    def insert_session_hash(self, token_hash: str, user_id: int, ttl_sec: int) -> None:
        expires_at = _utc_now() + timedelta(seconds=ttl_sec)
        with self._pool.connection() as conn:
            with conn.transaction():
                conn.execute(
                    """
                    INSERT INTO oltp.sessions (token_hash, user_id, expires_at)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (token_hash) DO UPDATE SET
                        user_id = EXCLUDED.user_id,
                        expires_at = EXCLUDED.expires_at
                    """,
                    (token_hash, user_id, expires_at),
                )

    def create_session(self, user_id: int, ttl_sec: int) -> str:
        raw_token = secrets.token_urlsafe(32)
        self.insert_session_hash(hash_token(raw_token), user_id, ttl_sec)
        return raw_token

    def get_user_by_token(self, raw_token: str | None) -> User | None:
        if not raw_token:
            return None
        th = hash_token(raw_token)
        with self._pool.connection() as conn:
            row = conn.execute(
                """
                SELECT u.id, u.username, u.display_name, u.email, u.avatar_url, u.auth_provider, u.role, u.roles, u.phone, u.contact_verified, s.expires_at
                FROM oltp.sessions s
                JOIN oltp.users u ON u.id = s.user_id
                WHERE s.token_hash = %s
                """,
                (th,),
            ).fetchone()
            if not row:
                return None
            if row["expires_at"] <= _utc_now():
                with conn.transaction():
                    conn.execute("DELETE FROM oltp.sessions WHERE token_hash = %s", (th,))
                return None
            return _row_to_user(row)

    def delete_session(self, raw_token: str | None) -> None:
        if not raw_token:
            return
        th = hash_token(raw_token)
        with self._pool.connection() as conn:
            with conn.transaction():
                conn.execute("DELETE FROM oltp.sessions WHERE token_hash = %s", (th,))

    def delete_user_sessions(self, user_id: int) -> int:
        """Удаляет все активные сессии пользователя (выход на всех устройствах) и возвращает их количество."""
        uid = int(user_id)
        if uid <= 0:
            return 0
        with self._pool.connection() as conn:
            with conn.transaction():
                cur = conn.execute("DELETE FROM oltp.sessions WHERE user_id = %s", (uid,))
                revoked = int(cur.rowcount or 0)
                self._insert_outbox(
                    conn,
                    topic="vektor.user.clickstream.v1",
                    partition_key=str(uid),
                    event_type="auth.sessions.revoked_all",
                    user_id=uid,
                    role="student",
                    view="profile",
                    payload={"userId": uid, "revokedSessions": revoked},
                )
                return revoked

    def get_docs(self, user_id: int) -> dict[str, dict[str, Any]]:
        with self._pool.connection() as conn:
            rows = conn.execute(
                "SELECT name, data FROM oltp.docs WHERE user_id = %s",
                (user_id,),
            ).fetchall()
        out: dict[str, dict[str, Any]] = {}
        for row in rows:
            data = row["data"]
            if isinstance(data, str):
                try:
                    data = json.loads(data)
                except json.JSONDecodeError:
                    continue
            if isinstance(data, dict):
                out[str(row["name"])] = data
        return out

    def _serialize_checked(self, data: dict[str, Any], max_bytes: int) -> str:
        encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        if len(encoded.encode("utf-8")) > max_bytes:
            raise StorageError("quota_exceeded", "Документ слишком большой.", 413)
        return encoded

    def patch_doc(self, user_id: int, name: str, patch: dict[str, Any], max_bytes: int) -> None:
        validate_doc_name(name)
        if not isinstance(patch, dict):
            raise StorageError("invalid_body", "Ожидался JSON-объект.", 400)
        topic, role, view = _doc_outbox_meta(name)
        with self._pool.connection() as conn:
            with conn.transaction():
                row = conn.execute(
                    "SELECT data FROM oltp.docs WHERE user_id = %s AND name = %s FOR UPDATE",
                    (user_id, name),
                ).fetchone()
                current = row["data"] if row and isinstance(row["data"], dict) else {}
                merged = deep_merge(current, patch)
                allow_phone_sync = True
                if name == "profile":
                    u_prof = conn.execute(
                        "SELECT phone, contact_verified FROM oltp.users WHERE id = %s FOR UPDATE",
                        (user_id,),
                    ).fetchone()
                    db_verified = bool(u_prof and u_prof.get("contact_verified"))
                    db_phone = str((u_prof and u_prof.get("phone")) or "").strip()
                    allow_phone_sync = not db_verified
                    if db_verified or "contactVerified" in merged:
                        merged["contactVerified"] = db_verified
                    if db_verified and db_phone:
                        merged["phone"] = db_phone
                self._serialize_checked(merged, max_bytes)
                conn.execute(
                    """
                    INSERT INTO oltp.docs (user_id, name, data, updated_at)
                    VALUES (%s, %s, %s, NOW())
                    ON CONFLICT (user_id, name) DO UPDATE SET
                        data = EXCLUDED.data,
                        updated_at = NOW()
                    """,
                    (user_id, name, Jsonb(merged)),
                )
                if name == "profile":
                    self._sync_user_profile_from_doc(
                        conn, user_id, merged, set(patch.keys()), allow_phone_sync=allow_phone_sync
                    )
                self._insert_outbox(
                    conn,
                    topic=topic,
                    partition_key=str(user_id),
                    event_type="doc.patched",
                    user_id=user_id,
                    role=role,
                    view=view,
                    payload={"docName": name, "patchKeys": sorted(patch.keys())},
                )

    def replace_doc(self, user_id: int, name: str, data: dict[str, Any], max_bytes: int) -> None:
        validate_doc_name(name)
        if not isinstance(data, dict):
            raise StorageError("invalid_body", "Ожидался JSON-объект.", 400)
        self._serialize_checked(data, max_bytes)
        topic, role, view = _doc_outbox_meta(name)
        stored_data = dict(data)
        with self._pool.connection() as conn:
            with conn.transaction():
                allow_phone_sync = True
                if name == "profile":
                    u_prof = conn.execute(
                        "SELECT phone, contact_verified FROM oltp.users WHERE id = %s FOR UPDATE",
                        (user_id,),
                    ).fetchone()
                    db_verified = bool(u_prof and u_prof.get("contact_verified"))
                    db_phone = str((u_prof and u_prof.get("phone")) or "").strip()
                    allow_phone_sync = not db_verified
                    if db_verified or "contactVerified" in stored_data:
                        stored_data["contactVerified"] = db_verified
                    if db_verified and db_phone:
                        stored_data["phone"] = db_phone
                self._serialize_checked(stored_data, max_bytes)
                conn.execute(
                    """
                    INSERT INTO oltp.docs (user_id, name, data, updated_at)
                    VALUES (%s, %s, %s, NOW())
                    ON CONFLICT (user_id, name) DO UPDATE SET
                        data = EXCLUDED.data,
                        updated_at = NOW()
                    """,
                    (user_id, name, Jsonb(stored_data)),
                )
                if name == "profile":
                    self._sync_user_profile_from_doc(
                        conn, user_id, stored_data, set(stored_data.keys()), allow_phone_sync=allow_phone_sync
                    )
                self._insert_outbox(
                    conn,
                    topic=topic,
                    partition_key=str(user_id),
                    event_type="doc.replaced",
                    user_id=user_id,
                    role=role,
                    view=view,
                    payload={"docName": name, "keys": sorted(data.keys())},
                )

    def find_user_id_by_username(self, username_lower: str) -> int | None:
        clean = (username_lower or "").strip().lower()
        if not clean:
            return None
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT id FROM oltp.users WHERE username_lower = %s",
                (clean,),
            ).fetchone()
            return int(row["id"]) if row else None

    def export_user_data(self, user_id: int) -> dict[str, Any]:
        uid = int(user_id)
        with self._pool.connection() as conn:
            u = conn.execute(
                """
                SELECT id, username, display_name, email, avatar_url, auth_provider, role, roles,
                       phone, phone_country, city, grade, goal, contact_verified, created_at
                FROM oltp.users WHERE id = %s
                """,
                (uid,),
            ).fetchone()
            if not u:
                raise StorageError("not_found", "Пользователь не найден.", 404)
            id_rows = conn.execute(
                "SELECT provider, email, created_at FROM oltp.user_identities WHERE user_id = %s ORDER BY created_at",
                (uid,),
            ).fetchall()
            doc_rows = conn.execute(
                "SELECT name, data, updated_at FROM oltp.docs WHERE user_id = %s ORDER BY name",
                (uid,),
            ).fetchall()
            wallet_row = conn.execute(
                "SELECT balance_rub, initial_paid, plan_id, saved_cards, updated_at FROM oltp.wallets WHERE user_id = %s",
                (uid,),
            ).fetchone()
            bk_rows = conn.execute(
                """
                SELECT lr.id, lr.tutor_id, COALESCE(t.full_name, '') AS tutor_name, lr.subject, lr.exam, lr.format,
                       lr.city, lr.timezone, lr.slot_date, lr.hour_slot, lr.offer_price_rub,
                       lr.counter_price_rub, lr.final_price_rub, lr.status, lr.created_at
                FROM oltp.lesson_requests lr
                LEFT JOIN oltp.tutors t ON t.id = lr.tutor_id
                WHERE lr.student_user_id = %s
                ORDER BY lr.created_at DESC
                """,
                (uid,),
            ).fetchall()
            lead_rows = conn.execute(
                """
                SELECT id, student_name, subjects, exam, format, target_price_rub,
                       whatsapp, whatsapp_country, comment, status, created_at
                FROM oltp.student_leads WHERE student_user_id = %s ORDER BY created_at DESC
                """,
                (uid,),
            ).fetchall()
            rev_rows = conn.execute(
                """
                SELECT id, tutor_id, booking_id, rating, comment, tags, verified_lesson, created_at
                FROM oltp.tutor_reviews WHERE student_user_id = %s ORDER BY created_at DESC
                """,
                (uid,),
            ).fetchall()
            dsp_rows = conn.execute(
                """
                SELECT id, booking_id, tutor_id, tutor_name, reason, comment, amount_rub,
                       first_lesson_guarantee, status, resolution_note, created_at, resolved_at
                FROM oltp.lesson_disputes WHERE student_user_id = %s ORDER BY created_at DESC
                """,
                (uid,),
            ).fetchall()

        docs_out: dict[str, Any] = {}
        for row in doc_rows:
            data = row["data"]
            if isinstance(data, str):
                try:
                    data = json.loads(data)
                except json.JSONDecodeError:
                    continue
            if isinstance(data, dict):
                docs_out[str(row["name"])] = data

        saved_cards: list[Any] = []
        if wallet_row:
            raw_cards = wallet_row["saved_cards"]
            if isinstance(raw_cards, str):
                try:
                    raw_cards = json.loads(raw_cards)
                except json.JSONDecodeError:
                    raw_cards = []
            if isinstance(raw_cards, list):
                saved_cards = raw_cards

        return {
            "schema": "vektor-ege-personal-data-v1",
            "exportedAt": _iso_utc(_utc_now()),
            "legalBasis": "152-FZ",
            "account": {
                "id": int(u["id"]),
                "username": str(u["username"]),
                "displayName": str(u["display_name"] or ""),
                "email": u["email"],
                "avatarUrl": u["avatar_url"],
                "authProvider": str(u["auth_provider"] or "local"),
                "role": str(u["role"] or "student"),
                "roles": list(u["roles"]) if isinstance(u.get("roles"), (list, tuple)) and u.get("roles") else [str(u["role"] or "student")],
                "phone": str(u["phone"] or ""),
                "phoneCountry": str(u["phone_country"] or "RU"),
                "city": str(u["city"] or ""),
                "grade": str(u["grade"] or ""),
                "goal": str(u["goal"] or ""),
                "contactVerified": bool(u["contact_verified"]),
                "createdAt": _iso_utc(u["created_at"]),
            },
            "identities": [
                {
                    "provider": str(r["provider"]),
                    "email": r["email"],
                    "createdAt": _iso_utc(r["created_at"]),
                }
                for r in id_rows
            ],
            "docs": docs_out,
            "wallet": {
                "balanceRub": int(wallet_row["balance_rub"]) if wallet_row else 0,
                "initialPaid": bool(wallet_row["initial_paid"]) if wallet_row else False,
                "planId": str(wallet_row["plan_id"]) if wallet_row else "trial5k",
                "savedCards": saved_cards,
                "updatedAt": _iso_utc(wallet_row["updated_at"]) if wallet_row else None,
            },
            "bookings": [
                {
                    "id": str(r["id"]),
                    "tutorId": str(r["tutor_id"]),
                    "tutorName": str(r["tutor_name"] or ""),
                    "subject": str(r["subject"] or ""),
                    "exam": str(r["exam"] or "ЕГЭ"),
                    "format": str(r["format"] or "Онлайн"),
                    "city": str(r["city"] or ""),
                    "timezone": str(r["timezone"] or "UTC+9"),
                    "slotDate": str(r["slot_date"]),
                    "hour": str(r["hour_slot"]),
                    "offerPriceRub": int(r["offer_price_rub"] or 0),
                    "counterPriceRub": int(r["counter_price_rub"]) if r["counter_price_rub"] is not None else None,
                    "finalPriceRub": int(r["final_price_rub"]) if r["final_price_rub"] is not None else None,
                    "status": str(r["status"]),
                    "createdAt": _iso_utc(r["created_at"]),
                }
                for r in bk_rows
            ],
            "leads": [
                {
                    "id": str(r["id"]),
                    "studentName": str(r["student_name"] or ""),
                    "subjects": r["subjects"] if isinstance(r["subjects"], list) else [],
                    "exam": str(r["exam"] or "ЕГЭ"),
                    "format": str(r["format"] or "Онлайн"),
                    "targetPriceRub": int(r["target_price_rub"] or 0),
                    "whatsapp": str(r["whatsapp"] or ""),
                    "whatsappCountry": str(r["whatsapp_country"] or "RU"),
                    "comment": str(r["comment"] or ""),
                    "status": str(r["status"]),
                    "createdAt": _iso_utc(r["created_at"]),
                }
                for r in lead_rows
            ],
            "reviews": [
                {
                    "id": str(r["id"]),
                    "tutorId": str(r["tutor_id"]),
                    "bookingId": r["booking_id"],
                    "rating": int(r["rating"]),
                    "comment": str(r["comment"] or ""),
                    "tags": r["tags"] if isinstance(r["tags"], list) else [],
                    "verifiedLesson": bool(r["verified_lesson"]),
                    "createdAt": _iso_utc(r["created_at"]),
                }
                for r in rev_rows
            ],
            "disputes": [
                {
                    "id": str(r["id"]),
                    "bookingId": str(r["booking_id"]),
                    "tutorId": str(r["tutor_id"]),
                    "tutorName": str(r["tutor_name"] or ""),
                    "reason": str(r["reason"]),
                    "comment": str(r["comment"] or ""),
                    "amountRub": int(r["amount_rub"] or 0),
                    "firstLessonGuarantee": bool(r["first_lesson_guarantee"]),
                    "status": str(r["status"]),
                    "resolutionNote": str(r["resolution_note"] or ""),
                    "createdAt": _iso_utc(r["created_at"]),
                    "resolvedAt": _iso_utc(r["resolved_at"]) if r["resolved_at"] else None,
                }
                for r in dsp_rows
            ],
            "telegramBinding": self.get_telegram_binding_by_user(uid) if hasattr(self, "get_telegram_binding_by_user") else None,
        }

    def delete_user_account(self, user_id: int) -> dict[str, Any]:
        uid = int(user_id)
        with self._pool.connection() as conn:
            with conn.transaction():
                exists = conn.execute("SELECT id FROM oltp.users WHERE id = %s FOR UPDATE", (uid,)).fetchone()
                if not exists:
                    raise StorageError("not_found", "Пользователь не найден.", 404)
                sess_row = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM oltp.sessions WHERE user_id = %s",
                    (uid,),
                ).fetchone()
                revoked_sessions = int(sess_row["cnt"]) if sess_row else 0
                conn.execute("DELETE FROM oltp.oauth_states WHERE link_user_id = %s", (uid,))
                conn.execute("DELETE FROM oltp.calendar_sync_tokens WHERE user_id = %s", (uid,))
                conn.execute("DELETE FROM oltp.student_leads WHERE student_user_id = %s", (uid,))
                conn.execute(
                    """
                    UPDATE oltp.tutors
                    SET user_id = NULL,
                        full_name = 'Удалённый преподаватель',
                        whatsapp_phone = '',
                        telegram_handle = '',
                        max_handle = '',
                        photo_url = '',
                        has_photo = FALSE,
                        bio = '',
                        education = '',
                        verified = FALSE,
                        is_published = FALSE,
                        bumped_today = FALSE,
                        bumped_until = NULL,
                        updated_at = NOW()
                    WHERE user_id = %s
                    """,
                    (uid,),
                )
                req_res = conn.execute(
                    """
                    UPDATE oltp.lesson_requests
                    SET student_user_id = NULL,
                        student_name = 'Удалённый пользователь',
                        note = '',
                        updated_at = NOW()
                    WHERE student_user_id = %s
                    """,
                    (uid,),
                )
                anonymized_bookings = int(req_res.rowcount or 0)
                conn.execute(
                    """
                    UPDATE oltp.tutor_reviews
                    SET student_user_id = NULL, student_name = 'Удалённый пользователь'
                    WHERE student_user_id = %s
                    """,
                    (uid,),
                )
                conn.execute(
                    """
                    UPDATE oltp.lesson_disputes
                    SET student_user_id = NULL, student_name = 'Удалённый пользователь'
                    WHERE student_user_id = %s
                    """,
                    (uid,),
                )
                conn.execute("DELETE FROM oltp.users WHERE id = %s", (uid,))
                self._insert_outbox(
                    conn,
                    topic="vektor.user.clickstream.v1",
                    partition_key=str(uid),
                    event_type="auth.user.deleted",
                    user_id=None,
                    role="student",
                    view="profile",
                    payload={"deletedUserId": uid, "reason": "user_request_152fz"},
                )
                return {
                    "deleted": True,
                    "userId": uid,
                    "revokedSessions": revoked_sessions,
                    "anonymizedBookings": anonymized_bookings,
                }

    # ---------- Персистентный RateLimiter и PhoneOtpStore ----------

    def check_rate_limit(
        self,
        key: str,
        limit: int,
        window_sec: int,
        *,
        now_ts: float | None = None,
    ) -> tuple[bool, int]:
        now = float(now_ts if now_ts is not None else time.time())
        win = max(1.0, float(window_sec))
        lim = max(1, int(limit))
        cutoff = now - win
        clean_key = str(key or "").strip()[:160]
        with self._pool.connection() as conn:
            with conn.transaction():
                conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (clean_key,))
                conn.execute(
                    "DELETE FROM oltp.rate_limit_hits WHERE bucket_key = %s AND created_at <= %s",
                    (clean_key, cutoff),
                )
                row = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM oltp.rate_limit_hits WHERE bucket_key = %s AND created_at > %s",
                    (clean_key, cutoff),
                ).fetchone()
                cnt = int(row["cnt"]) if row else 0
                if cnt >= lim:
                    return False, cnt
                conn.execute(
                    """
                    INSERT INTO oltp.rate_limit_hits (bucket_key, created_at, expires_at)
                    VALUES (%s, %s, %s)
                    """,
                    (clean_key, now, now + win),
                )
                return True, cnt + 1

    def get_phone_otp(
        self,
        phone_digits: str,
        *,
        now_ts: float | None = None,
    ) -> dict[str, Any] | None:
        now = float(now_ts if now_ts is not None else time.time())
        digits = str(phone_digits or "").strip()[:24]
        with self._pool.connection() as conn:
            row = conn.execute(
                """
                SELECT phone_digits, code_hash, channel, mode, invite_ok, attempts, created_at, expires_at
                FROM oltp.phone_otp_codes WHERE phone_digits = %s
                """,
                (digits,),
            ).fetchone()
            if not row:
                return None
            if float(row["expires_at"]) <= now:
                with conn.transaction():
                    conn.execute("DELETE FROM oltp.phone_otp_codes WHERE phone_digits = %s", (digits,))
                return None
            return {
                "phoneDigits": str(row["phone_digits"]),
                "codeHash": str(row["code_hash"]),
                "channel": str(row["channel"]),
                "mode": str(row["mode"]),
                "inviteOk": bool(row["invite_ok"]),
                "attempts": int(row["attempts"]),
                "createdAt": float(row["created_at"]),
                "expiresAt": float(row["expires_at"]),
            }

    def upsert_phone_otp(
        self,
        phone_digits: str,
        *,
        code_hash: str,
        channel: str,
        mode: str,
        invite_ok: bool,
        ttl_sec: int,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        now = float(now_ts if now_ts is not None else time.time())
        digits = str(phone_digits or "").strip()[:24]
        raw_ch = str(channel or "").strip().lower()
        ch = raw_ch if raw_ch in ("wa", "tg", "sms") else "wa"
        md = "register" if str(mode or "").strip().lower() == "register" else "login"
        exp = now + max(10.0, float(ttl_sec))
        with self._pool.connection() as conn:
            with conn.transaction():
                conn.execute(
                    """
                    INSERT INTO oltp.phone_otp_codes (
                        phone_digits, code_hash, channel, mode, invite_ok, attempts, created_at, expires_at
                    ) VALUES (%s, %s, %s, %s, %s, 0, %s, %s)
                    ON CONFLICT (phone_digits) DO UPDATE SET
                        code_hash = EXCLUDED.code_hash,
                        channel = EXCLUDED.channel,
                        mode = EXCLUDED.mode,
                        invite_ok = EXCLUDED.invite_ok,
                        attempts = 0,
                        created_at = EXCLUDED.created_at,
                        expires_at = EXCLUDED.expires_at
                    """,
                    (digits, code_hash, ch, md, bool(invite_ok), now, exp),
                )
        return {
            "phoneDigits": digits,
            "channel": ch,
            "mode": md,
            "inviteOk": bool(invite_ok),
            "attempts": 0,
            "createdAt": now,
            "expiresAt": exp,
        }

    def verify_and_consume_phone_otp(
        self,
        phone_digits: str,
        candidate_hash: str,
        *,
        max_attempts: int = 5,
        server_invite: str = "",
        invite_code: str = "",
        now_ts: float | None = None,
    ) -> tuple[str, dict[str, Any] | None]:
        now = float(now_ts if now_ts is not None else time.time())
        digits = str(phone_digits or "").strip()[:24]
        with self._pool.connection() as conn:
            with conn.transaction():
                row = conn.execute(
                    """
                    SELECT phone_digits, code_hash, channel, mode, invite_ok, attempts, expires_at
                    FROM oltp.phone_otp_codes WHERE phone_digits = %s FOR UPDATE
                    """,
                    (digits,),
                ).fetchone()
                if not row or float(row["expires_at"]) <= now:
                    if row:
                        conn.execute("DELETE FROM oltp.phone_otp_codes WHERE phone_digits = %s", (digits,))
                    return "expired", None
                attempts = int(row["attempts"]) + 1
                if attempts > max(1, int(max_attempts)):
                    conn.execute("DELETE FROM oltp.phone_otp_codes WHERE phone_digits = %s", (digits,))
                    return "max_attempts", None
                if not candidate_hash or not hmac.compare_digest(candidate_hash, str(row["code_hash"])):
                    conn.execute(
                        "UPDATE oltp.phone_otp_codes SET attempts = %s WHERE phone_digits = %s",
                        (attempts, digits),
                    )
                    return "invalid_code", None
                if server_invite and str(row["mode"]) == "register" and not bool(row["invite_ok"]):
                    if not hmac.compare_digest((invite_code or "").strip(), server_invite):
                        conn.execute(
                            "UPDATE oltp.phone_otp_codes SET attempts = %s WHERE phone_digits = %s",
                            (attempts, digits),
                        )
                        return "invalid_invite", None
                conn.execute("DELETE FROM oltp.phone_otp_codes WHERE phone_digits = %s", (digits,))
                return "ok", {
                    "channel": str(row["channel"]),
                    "mode": str(row["mode"]),
                    "invite_ok": bool(row["invite_ok"]),
                }

    def prune_expired_security_state(
        self,
        *,
        now_ts: float | None = None,
        realtime_retention_days: int = 30,
    ) -> dict[str, int]:
        now = float(now_ts if now_ts is not None else time.time())
        now_dt = datetime.fromtimestamp(now, tz=timezone.utc)
        rt_days = max(1, int(realtime_retention_days))
        rt_cutoff_dt = datetime.fromtimestamp(now - rt_days * 86400, tz=timezone.utc)
        with self._pool.connection() as conn:
            with conn.transaction():
                r1 = conn.execute("DELETE FROM oltp.rate_limit_hits WHERE expires_at <= %s", (now,))
                r2 = conn.execute("DELETE FROM oltp.phone_otp_codes WHERE expires_at <= %s", (now,))
                r3 = conn.execute("DELETE FROM oltp.sessions WHERE expires_at <= %s", (now_dt,))
                r4 = conn.execute("DELETE FROM oltp.oauth_states WHERE expires_at <= %s", (now_dt,))
                r5 = conn.execute("DELETE FROM oltp.telegram_link_tokens WHERE expires_at <= %s", (now_dt,))
                r6 = conn.execute("DELETE FROM oltp.realtime_notifications WHERE created_at <= %s", (rt_cutoff_dt,))
                return {
                    "rateLimitPruned": int(r1.rowcount or 0),
                    "otpPruned": int(r2.rowcount or 0),
                    "sessionsPruned": int(r3.rowcount or 0),
                    "oauthStatesPruned": int(r4.rowcount or 0),
                    "telegramTokensPruned": int(r5.rowcount or 0),
                    "realtimePruned": int(r6.rowcount or 0),
                }
