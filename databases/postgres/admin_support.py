"""Чаты техподдержки, вложения и синхронизация тикетов обратной связи (PostgreSQL 17)."""

from __future__ import annotations

import re
import secrets
from typing import Any
from urllib.parse import quote

from backend import fast_json as json

import psycopg

from databases.common import StorageError

from .schema import _iso_utc


class PgAdminSupportMixin:
    """Диалоги техподдержки, сообщения, вложения и статусы."""

    @staticmethod
    def _support_ticket_to_thread_status(status: str) -> str:
        s = str(status or "").strip().lower()
        return s if s in ("in_progress", "resolved", "closed") else "open"

    @staticmethod
    def _support_thread_to_ticket_status(status: str) -> str:
        s = str(status or "").strip().lower()
        return s if s in ("in_progress", "resolved", "closed") else "new"

    def _pg_allocate_support_code(
        self,
        conn: psycopg.Connection[Any],
        thread_id: str,
        *,
        user_id: int | None = None,
        ticket_id: str = "",
    ) -> str:
        existing = conn.execute(
            "SELECT code FROM oltp.support_threads WHERE thread_id = %s",
            (thread_id,),
        ).fetchone()
        if existing and str(existing["code"] or "").strip():
            return str(existing["code"]).strip()

        candidates: list[str] = []
        if user_id is not None:
            candidates.append(f"SUP-{int(user_id):04d}")
        if ticket_id:
            raw = re.sub(r"[^A-Za-z0-9]", "", str(ticket_id).replace("fb-", "")).upper()
            if len(raw) >= 4:
                candidates.append(f"FB-{raw[:4]}")
            if len(raw) >= 6:
                candidates.append(f"FB-{raw[:6]}")
            if raw:
                candidates.append(f"FB-{raw[:8]}")
        for cand in candidates:
            hit = conn.execute(
                "SELECT thread_id FROM oltp.support_threads WHERE code = %s",
                (cand,),
            ).fetchone()
            if not hit:
                return cand
        base = candidates[0] if candidates else f"SUP-{secrets.token_hex(2).upper()}"
        for idx in range(2, 100):
            cand = f"{base}-{idx}"
            hit = conn.execute(
                "SELECT thread_id FROM oltp.support_threads WHERE code = %s",
                (cand,),
            ).fetchone()
            if not hit:
                return cand
        return f"SUP-{secrets.token_hex(3).upper()}"

    @staticmethod
    def _serialize_support_attachment(
        row: dict[str, Any],
        thread_id: str,
        *,
        viewer: str = "admin",
    ) -> dict[str, Any]:
        aid = str(row["id"])
        ctype = str(row["content_type"] or "application/octet-stream")
        fname = str(row["original_filename"] or f"{aid}.bin")
        url = (
            f"/api/admin/support/threads/{quote(thread_id, safe='')}/files/{quote(aid, safe='')}"
            if viewer == "admin"
            else f"/api/support/files/{quote(aid, safe='')}"
        )
        return {
            "id": aid,
            "filename": fname,
            "contentType": ctype,
            "sizeBytes": int(row["size_bytes"] or 0),
            "isImage": ctype.startswith("image/"),
            "url": url,
        }

    def _pg_support_attachments_map(
        self,
        conn: psycopg.Connection[Any],
        thread_id: str,
        message_ids: list[str],
        *,
        viewer: str = "admin",
    ) -> dict[str, list[dict[str, Any]]]:
        if not message_ids:
            return {}
        rows = conn.execute(
            """
            SELECT sma.message_id, ma.id, ma.content_type, ma.size_bytes, ma.original_filename
            FROM oltp.support_message_attachments sma
            JOIN oltp.media_assets ma ON ma.id = sma.asset_id
            WHERE sma.message_id = ANY(%s)
            ORDER BY sma.created_at ASC, sma.id ASC
            """,
            (message_ids,),
        ).fetchall()
        out: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            mid = str(r["message_id"])
            out.setdefault(mid, []).append(
                self._serialize_support_attachment(r, thread_id, viewer=viewer)
            )
        return out

    def _pg_support_thread_row_to_dict(
        self,
        row: dict[str, Any],
        *,
        viewer: str = "admin",
        message_count: int = 0,
    ) -> dict[str, Any]:
        uid = int(row["user_id"]) if row.get("user_id") is not None else None
        unread = int(row.get("unread_for_admin") or 0) if viewer == "admin" else int(row.get("unread_for_user") or 0)
        return {
            "threadId": str(row["thread_id"]),
            "code": str(row["code"]),
            "userId": uid,
            "userName": str(row.get("user_name") or (f"Пользователь #{uid}" if uid else "Гость")),
            "userRole": str(row.get("user_role") or ("student" if uid else "guest")),
            "contact": str(row.get("contact") or ""),
            "status": str(row.get("status") or "open"),
            "unreadCount": unread,
            "unreadForAdmin": int(row.get("unread_for_admin") or 0),
            "unreadForUser": int(row.get("unread_for_user") or 0),
            "lastMessage": str(row.get("last_message") or ""),
            "lastSenderRole": str(row.get("last_sender_role") or "user"),
            "lastMessageAt": _iso_utc(row.get("last_message_at")),
            "createdAt": _iso_utc(row.get("created_at")),
            "updatedAt": _iso_utc(row.get("updated_at")),
            "messageCount": int(message_count),
        }

    @staticmethod
    def _pg_support_msg_row_to_dict(
        row: dict[str, Any],
        attachments: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        return {
            "id": str(row["id"]),
            "threadId": str(row["thread_id"]),
            "senderUserId": int(row["sender_user_id"]) if row.get("sender_user_id") is not None else None,
            "senderRole": str(row.get("sender_role") or "user"),
            "senderName": str(row.get("sender_name") or ""),
            "body": str(row.get("body") or ""),
            "feedbackTicketId": str(row["feedback_ticket_id"]) if row.get("feedback_ticket_id") else None,
            "attachments": list(attachments or []),
            "createdAt": _iso_utc(row.get("created_at")),
        }

    def _pg_sync_feedback_tickets_to_support(self, conn: psycopg.Connection[Any]) -> None:
        rows = conn.execute(
            """
            SELECT ft.*,
                   u.username AS u_username,
                   u.display_name AS u_display_name,
                   u.role AS u_role,
                   u.email AS u_email
            FROM oltp.feedback_tickets ft
            LEFT JOIN oltp.users u ON u.id = ft.user_id
            WHERE NOT EXISTS (
                SELECT 1 FROM oltp.support_messages sm WHERE sm.feedback_ticket_id = ft.id
            )
            ORDER BY ft.created_at ASC, ft.id ASC
            """
        ).fetchall()
        if not rows:
            return
        for ft in rows:
            ticket_id = str(ft["id"])
            uid = int(ft["user_id"]) if ft.get("user_id") is not None else None
            raw_ctx = ft.get("context_json")
            if isinstance(raw_ctx, str):
                try:
                    raw_ctx = json.loads(raw_ctx)
                except Exception:
                    raw_ctx = {}
            ctx = raw_ctx if isinstance(raw_ctx, dict) else {}

            if uid is not None:
                thread_id = f"support:u:{uid}"
                user_name = str(
                    ft.get("u_display_name")
                    or ft.get("author_name")
                    or ft.get("u_username")
                    or f"Пользователь #{uid}"
                ).strip()[:120]
                user_role = str(ft.get("u_role") or ctx.get("role") or "student").strip()[:32]
                contact = str(ft.get("contact") or ft.get("u_email") or "").strip()[:160]
            else:
                thread_id = f"support:ticket:{ticket_id}"
                user_name = str(ft.get("author_name") or ctx.get("authorName") or "Гость").strip()[:120]
                user_role = str(ctx.get("role") or "guest").strip()[:32]
                contact = str(ft.get("contact") or "").strip()[:160]

            mapped_status = self._support_ticket_to_thread_status(str(ft.get("status") or "new"))
            created_at = ft.get("created_at")
            updated_at = ft.get("updated_at") or created_at
            msg_text = str(ft.get("message") or "").strip()
            subj = str(ft.get("subject") or "").strip()
            if subj and subj not in ("Техподдержка (чат)", "Баг на сайте Вектор") and msg_text:
                full_body = f"[{subj}] {msg_text}"
            else:
                full_body = msg_text or subj or "Обращение в техподдержку"
            full_body = full_body[:2000]

            existing_th = conn.execute(
                "SELECT * FROM oltp.support_threads WHERE thread_id = %s FOR UPDATE",
                (thread_id,),
            ).fetchone()
            if not existing_th:
                code = self._pg_allocate_support_code(
                    conn,
                    thread_id,
                    user_id=uid,
                    ticket_id="" if uid is not None else ticket_id,
                )
                conn.execute(
                    """
                    INSERT INTO oltp.support_threads (
                        thread_id, code, user_id, user_name, user_role, contact,
                        status, unread_for_admin, unread_for_user,
                        last_message, last_sender_role, last_message_at,
                        created_at, updated_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 0, %s, 'user', %s, %s, %s)
                    ON CONFLICT (thread_id) DO NOTHING
                    """,
                    (
                        thread_id,
                        code,
                        uid,
                        user_name,
                        user_role,
                        contact,
                        mapped_status,
                        1 if str(ft.get("status") or "new") == "new" else 0,
                        full_body[:200],
                        created_at,
                        created_at,
                        updated_at,
                    ),
                )

            msg_id = f"supm-{secrets.token_hex(8)}"
            conn.execute(
                """
                INSERT INTO oltp.support_messages (
                    id, thread_id, sender_user_id, sender_role, sender_name,
                    body, feedback_ticket_id, created_at
                ) VALUES (%s, %s, %s, 'user', %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (msg_id, thread_id, uid, user_name, full_body, ticket_id, created_at),
            )
            fa_rows = conn.execute(
                "SELECT asset_id FROM oltp.feedback_attachments WHERE ticket_id = %s ORDER BY created_at ASC, id ASC",
                (ticket_id,),
            ).fetchall()
            for fa in fa_rows:
                conn.execute(
                    """
                    INSERT INTO oltp.support_message_attachments (id, message_id, asset_id, created_at)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT DO NOTHING
                    """,
                    (f"supa-{secrets.token_hex(6)}", msg_id, str(fa["asset_id"]), created_at),
                )

            last_body = full_body
            last_role = "user"
            last_at = created_at
            review_note = str(ft.get("review_note") or "").strip()
            if review_note:
                rep_at = ft.get("reviewed_at") or updated_at or created_at
                rep_id = f"supm-{secrets.token_hex(8)}"
                conn.execute(
                    """
                    INSERT INTO oltp.support_messages (
                        id, thread_id, sender_user_id, sender_role, sender_name,
                        body, feedback_ticket_id, created_at
                    ) VALUES (%s, %s, NULL, 'admin', %s, %s, NULL, %s)
                    """,
                    (
                        rep_id,
                        thread_id,
                        str(ft.get("reviewed_by") or "Техподдержка Вектор")[:120],
                        review_note[:2000],
                        rep_at,
                    ),
                )
                last_body = review_note
                last_role = "admin"
                last_at = rep_at

            if existing_th:
                add_unread = 1 if str(ft.get("status") or "new") == "new" and not review_note else 0
                conn.execute(
                    """
                    UPDATE oltp.support_threads
                    SET last_message = CASE WHEN last_message_at IS NULL OR %s >= last_message_at THEN %s ELSE last_message END,
                        last_sender_role = CASE WHEN last_message_at IS NULL OR %s >= last_message_at THEN %s ELSE last_sender_role END,
                        last_message_at = GREATEST(last_message_at, %s),
                        unread_for_admin = unread_for_admin + %s,
                        updated_at = NOW()
                    WHERE thread_id = %s
                    """,
                    (last_at, last_body[:200], last_at, last_role, last_at, add_unread, thread_id),
                )

    def _pg_build_virtual_user_support_thread(self, conn: psycopg.Connection[Any], uid: int) -> dict[str, Any]:
        urow = conn.execute(
            "SELECT id, username, display_name, role, email FROM oltp.users WHERE id = %s",
            (int(uid),),
        ).fetchone()
        uname = str(
            (urow.get("display_name") if urow else "")
            or (urow.get("username") if urow else "")
            or f"Пользователь #{uid}"
        ).strip()
        urole = str((urow.get("role") if urow else "") or "student")
        ucontact = str((urow.get("email") if urow else "") or "").strip()
        return {
            "threadId": f"support:u:{int(uid)}",
            "code": f"SUP-{int(uid):04d}",
            "userId": int(uid),
            "userName": uname,
            "userRole": urole,
            "contact": ucontact,
            "status": "open",
            "unreadCount": 0,
            "unreadForAdmin": 0,
            "unreadForUser": 0,
            "lastMessage": "",
            "lastSenderRole": "user",
            "lastMessageAt": "",
            "createdAt": "",
            "updatedAt": "",
            "messageCount": 0,
        }

    def list_admin_support_threads(
        self,
        *,
        status: str = "all",
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        lim = max(1, min(int(limit or 200), 500))
        clean_status = str(status or "all").strip().lower()
        where = ""
        params: list[Any] = []
        if clean_status in ("open", "in_progress", "resolved", "closed"):
            where = "WHERE st.status = %s"
            params.append(clean_status)
        params.append(lim)
        with self._pool.connection() as conn:
            with conn.transaction():
                self._pg_sync_feedback_tickets_to_support(conn)
                rows = conn.execute(
                    f"""
                    SELECT st.*,
                           (SELECT COUNT(*) FROM oltp.support_messages sm WHERE sm.thread_id = st.thread_id) AS msg_cnt
                    FROM oltp.support_threads st
                    {where}
                    ORDER BY
                        CASE WHEN st.unread_for_admin > 0 THEN 0 ELSE 1 END ASC,
                        CASE st.status WHEN 'open' THEN 0 WHEN 'in_progress' THEN 1 ELSE 2 END ASC,
                        st.last_message_at DESC,
                        st.thread_id DESC
                    LIMIT %s
                    """,
                    tuple(params),
                ).fetchall()
        return [
            self._pg_support_thread_row_to_dict(
                r, viewer="admin", message_count=int(r.get("msg_cnt") or 0)
            )
            for r in rows
        ]

    def list_support_messages(
        self,
        thread_id: str,
        *,
        viewer: str = "admin",
        user_id: int | None = None,
        mark_read: bool = True,
        limit: int = 200,
    ) -> dict[str, Any]:
        clean_tid = str(thread_id or "").strip()
        clean_viewer = "user" if str(viewer or "").strip().lower() == "user" else "admin"
        lim = max(1, min(int(limit or 200), 500))
        if clean_viewer == "user":
            if user_id is None:
                raise StorageError("unauthorized", "Требуется авторизация.", 401)
            expected_tid = f"support:u:{int(user_id)}"
            clean_tid = clean_tid or expected_tid
            if clean_tid != expected_tid:
                raise StorageError("forbidden", "Нет доступа к чужому обращению.", 403)
        elif not clean_tid or not clean_tid.startswith("support:"):
            raise StorageError("not_found", "Диалог техподдержки не найден.", 404)

        with self._pool.connection() as conn:
            with conn.transaction():
                self._pg_sync_feedback_tickets_to_support(conn)
                th_row = conn.execute(
                    "SELECT * FROM oltp.support_threads WHERE thread_id = %s FOR UPDATE",
                    (clean_tid,),
                ).fetchone()
                if not th_row:
                    if clean_viewer == "user" and user_id is not None:
                        return {
                            "thread": self._pg_build_virtual_user_support_thread(conn, int(user_id)),
                            "messages": [],
                        }
                    raise StorageError("not_found", "Диалог техподдержки не найден.", 404)

                if mark_read:
                    if clean_viewer == "admin" and int(th_row.get("unread_for_admin") or 0) > 0:
                        th_row = conn.execute(
                            "UPDATE oltp.support_threads SET unread_for_admin = 0 WHERE thread_id = %s RETURNING *",
                            (clean_tid,),
                        ).fetchone()
                    elif clean_viewer == "user" and int(th_row.get("unread_for_user") or 0) > 0:
                        th_row = conn.execute(
                            "UPDATE oltp.support_threads SET unread_for_user = 0 WHERE thread_id = %s RETURNING *",
                            (clean_tid,),
                        ).fetchone()

                msg_rows = conn.execute(
                    """
                    SELECT * FROM oltp.support_messages
                    WHERE thread_id = %s
                    ORDER BY created_at ASC, id ASC
                    LIMIT %s
                    """,
                    (clean_tid, lim),
                ).fetchall()
                att_map = self._pg_support_attachments_map(
                    conn, clean_tid, [str(r["id"]) for r in msg_rows], viewer=clean_viewer
                )
        return {
            "thread": self._pg_support_thread_row_to_dict(
                th_row, viewer=clean_viewer, message_count=len(msg_rows)
            ),
            "messages": [
                self._pg_support_msg_row_to_dict(r, att_map.get(str(r["id"]), []))
                for r in msg_rows
            ],
        }

    def mark_support_read(
        self,
        thread_id: str,
        *,
        viewer: str = "user",
        user_id: int | None = None,
    ) -> dict[str, Any]:
        clean_viewer = "user" if str(viewer or "").strip().lower() == "user" else "admin"
        clean_tid = str(thread_id or "").strip()
        if clean_viewer == "user":
            if user_id is None:
                raise StorageError("unauthorized", "Требуется авторизация.", 401)
            clean_tid = f"support:u:{int(user_id)}"
        col = "unread_for_user" if clean_viewer == "user" else "unread_for_admin"
        with self._pool.connection() as conn:
            with conn.transaction():
                conn.execute(
                    f"UPDATE oltp.support_threads SET {col} = 0 WHERE thread_id = %s",
                    (clean_tid,),
                )
        return {"ok": True, "threadId": clean_tid}

    def create_support_message(
        self,
        thread_id: str,
        *,
        sender_user_id: int | None,
        sender_role: str,
        sender_name: str,
        body: str,
        user_id: int | None = None,
        user_name: str = "",
        user_role: str = "student",
        contact: str = "",
        asset_ids: list[str] | None = None,
        feedback_ticket_id: str | None = None,
        viewer_for_urls: str = "user",
    ) -> dict[str, Any]:
        clean_tid = str(thread_id or "").strip()
        if not clean_tid or not clean_tid.startswith("support:"):
            raise StorageError("invalid_thread", "Некорректный ID треда техподдержки.", 400)
        clean_role = str(sender_role or "user").strip().lower()
        if clean_role not in ("user", "admin", "system"):
            clean_role = "user"
        clean_body = str(body or "").strip()[:2000]
        clean_assets = [str(aid).strip() for aid in (asset_ids or []) if str(aid).strip()]
        if not clean_body and not clean_assets:
            raise StorageError("empty_message", "Введите сообщение или прикрепите файл.", 400)

        clean_sender = str(sender_name or "").strip()[:120]
        clean_uname = str(user_name or clean_sender or "").strip()[:120]
        clean_urole = str(user_role or "student").strip()[:32]
        clean_contact = str(contact or "").strip()[:160]
        preview = clean_body or (f"📎 Вложение ({len(clean_assets)})" if clean_assets else "")
        preview = preview[:200]

        with self._pool.connection() as conn:
            with conn.transaction():
                self._pg_sync_feedback_tickets_to_support(conn)
                if feedback_ticket_id:
                    dup = conn.execute(
                        "SELECT id FROM oltp.support_messages WHERE feedback_ticket_id = %s",
                        (str(feedback_ticket_id),),
                    ).fetchone()
                    if dup:
                        th_row = conn.execute(
                            "SELECT * FROM oltp.support_threads WHERE thread_id = %s",
                            (clean_tid,),
                        ).fetchone()
                        msg_row = conn.execute(
                            "SELECT * FROM oltp.support_messages WHERE id = %s",
                            (str(dup["id"]),),
                        ).fetchone()
                        att_map = self._pg_support_attachments_map(
                            conn, clean_tid, [str(dup["id"])], viewer=viewer_for_urls
                        )
                        return {
                            "thread": self._pg_support_thread_row_to_dict(th_row, viewer=viewer_for_urls),
                            "message": self._pg_support_msg_row_to_dict(
                                msg_row, att_map.get(str(dup["id"]), [])
                            ),
                        }

                th_row = conn.execute(
                    "SELECT * FROM oltp.support_threads WHERE thread_id = %s FOR UPDATE",
                    (clean_tid,),
                ).fetchone()
                if not th_row:
                    if clean_role != "user":
                        raise StorageError("not_found", "Диалог техподдержки не найден.", 404)
                    eff_uid = int(user_id) if user_id is not None else (int(sender_user_id) if sender_user_id is not None else None)
                    if eff_uid is not None:
                        urow = conn.execute(
                            "SELECT username, display_name, role, email FROM oltp.users WHERE id = %s",
                            (eff_uid,),
                        ).fetchone()
                        if urow:
                            clean_uname = str(urow.get("display_name") or clean_uname or urow.get("username") or f"Пользователь #{eff_uid}").strip()[:120]
                            clean_urole = str(urow.get("role") or clean_urole or "student").strip()[:32]
                            if not clean_contact:
                                clean_contact = str(urow.get("email") or "").strip()[:160]
                    code = self._pg_allocate_support_code(
                        conn,
                        clean_tid,
                        user_id=eff_uid,
                        ticket_id=str(feedback_ticket_id or "") if eff_uid is None else "",
                    )
                    th_row = conn.execute(
                        """
                        INSERT INTO oltp.support_threads (
                            thread_id, code, user_id, user_name, user_role, contact,
                            status, unread_for_admin, unread_for_user,
                            last_message, last_sender_role, last_message_at,
                            created_at, updated_at
                        ) VALUES (%s, %s, %s, %s, %s, %s, 'open', %s, %s, %s, %s, NOW(), NOW(), NOW())
                        RETURNING *
                        """,
                        (
                            clean_tid,
                            code,
                            eff_uid,
                            clean_uname or (f"Пользователь #{eff_uid}" if eff_uid else "Гость"),
                            clean_urole or "student",
                            clean_contact,
                            1 if clean_role == "user" else 0,
                            1 if clean_role == "admin" else 0,
                            preview,
                            clean_role,
                        ),
                    ).fetchone()
                else:
                    cur_status = str(th_row.get("status") or "open")
                    next_status = cur_status
                    if clean_role == "user" and cur_status in ("resolved", "closed"):
                        next_status = "open"
                    elif clean_role == "admin" and cur_status == "open":
                        next_status = "in_progress"
                    if clean_role == "user":
                        th_row = conn.execute(
                            """
                            UPDATE oltp.support_threads
                            SET user_name = CASE WHEN %s <> '' THEN %s ELSE user_name END,
                                user_role = CASE WHEN %s <> '' THEN %s ELSE user_role END,
                                contact = CASE WHEN %s <> '' THEN %s ELSE contact END,
                                status = %s,
                                unread_for_admin = unread_for_admin + 1,
                                unread_for_user = 0,
                                last_message = %s,
                                last_sender_role = 'user',
                                last_message_at = NOW(),
                                updated_at = NOW()
                            WHERE thread_id = %s
                            RETURNING *
                            """,
                            (clean_uname, clean_uname, clean_urole, clean_urole, clean_contact, clean_contact, next_status, preview, clean_tid),
                        ).fetchone()
                    else:
                        th_row = conn.execute(
                            """
                            UPDATE oltp.support_threads
                            SET status = %s,
                                unread_for_admin = 0,
                                unread_for_user = unread_for_user + 1,
                                last_message = %s,
                                last_sender_role = 'admin',
                                last_message_at = NOW(),
                                updated_at = NOW()
                            WHERE thread_id = %s
                            RETURNING *
                            """,
                            (next_status, preview, clean_tid),
                        ).fetchone()

                msg_id = f"supm-{secrets.token_hex(8)}"
                msg_row = conn.execute(
                    """
                    INSERT INTO oltp.support_messages (
                        id, thread_id, sender_user_id, sender_role, sender_name,
                        body, feedback_ticket_id, created_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())
                    RETURNING *
                    """,
                    (
                        msg_id,
                        clean_tid,
                        int(sender_user_id) if sender_user_id is not None else None,
                        clean_role,
                        clean_sender or ("Техподдержка Вектор" if clean_role == "admin" else clean_uname or "Пользователь"),
                        clean_body,
                        str(feedback_ticket_id) if feedback_ticket_id else None,
                    ),
                ).fetchone()
                for aid in clean_assets:
                    conn.execute(
                        """
                        INSERT INTO oltp.support_message_attachments (id, message_id, asset_id, created_at)
                        VALUES (%s, %s, %s, NOW())
                        """,
                        (f"supa-{secrets.token_hex(6)}", msg_id, aid),
                    )
                msg_cnt = int(
                    conn.execute(
                        "SELECT COUNT(*) AS cnt FROM oltp.support_messages WHERE thread_id = %s",
                        (clean_tid,),
                    ).fetchone()["cnt"]
                )
                att_map = self._pg_support_attachments_map(
                    conn, clean_tid, [msg_id], viewer=viewer_for_urls
                )
        return {
            "thread": self._pg_support_thread_row_to_dict(
                th_row, viewer=viewer_for_urls, message_count=msg_cnt
            ),
            "message": self._pg_support_msg_row_to_dict(msg_row, att_map.get(msg_id, [])),
        }

    def admin_update_support_status(
        self,
        thread_id: str,
        *,
        status: str,
        reviewed_by: str = "",
    ) -> dict[str, Any]:
        clean_tid = str(thread_id or "").strip()
        clean_status = str(status or "").strip().lower()
        if clean_status not in ("open", "in_progress", "resolved", "closed"):
            raise StorageError(
                "invalid_status",
                "Допустимые статусы: open, in_progress, resolved, closed.",
                400,
            )
        clean_rev = str(reviewed_by or "").strip()[:120]
        ticket_status = self._support_thread_to_ticket_status(clean_status)
        with self._pool.connection() as conn:
            with conn.transaction():
                self._pg_sync_feedback_tickets_to_support(conn)
                th_row = conn.execute(
                    """
                    UPDATE oltp.support_threads
                    SET status = %s,
                        unread_for_admin = CASE WHEN %s IN ('resolved', 'closed') THEN 0 ELSE unread_for_admin END,
                        updated_at = NOW()
                    WHERE thread_id = %s
                    RETURNING *
                    """,
                    (clean_status, clean_status, clean_tid),
                ).fetchone()
                if not th_row:
                    raise StorageError("not_found", "Диалог техподдержки не найден.", 404)
                conn.execute(
                    """
                    UPDATE oltp.feedback_tickets
                    SET status = %s,
                        reviewed_by = CASE WHEN %s <> '' THEN %s ELSE reviewed_by END,
                        updated_at = NOW(),
                        reviewed_at = CASE WHEN %s = 'new' THEN NULL ELSE COALESCE(reviewed_at, NOW()) END
                    WHERE id IN (
                        SELECT feedback_ticket_id FROM oltp.support_messages
                        WHERE thread_id = %s AND feedback_ticket_id IS NOT NULL
                    )
                    """,
                    (ticket_status, clean_rev, clean_rev, ticket_status, clean_tid),
                )
                msg_cnt = int(
                    conn.execute(
                        "SELECT COUNT(*) AS cnt FROM oltp.support_messages WHERE thread_id = %s",
                        (clean_tid,),
                    ).fetchone()["cnt"]
                )
        return self._pg_support_thread_row_to_dict(th_row, viewer="admin", message_count=msg_cnt)

    def get_support_attachment_asset(
        self,
        thread_id: str,
        asset_id: str,
        *,
        viewer: str = "admin",
        user_id: int | None = None,
    ) -> dict[str, Any] | None:
        clean_tid = str(thread_id or "").strip()
        aid = str(asset_id or "").strip()
        clean_viewer = "user" if str(viewer or "").strip().lower() == "user" else "admin"
        if clean_viewer == "user":
            if user_id is None:
                return None
            expected = f"support:u:{int(user_id)}"
            clean_tid = clean_tid or expected
            if clean_tid != expected:
                return None
        if not clean_tid or not aid:
            return None
        with self._pool.connection() as conn:
            row = conn.execute(
                """
                SELECT m.id, m.user_id, m.kind, m.storage_driver, m.bucket, m.object_key,
                       m.content_type, m.size_bytes, m.sha256, m.original_filename, m.public_url, m.created_at
                FROM oltp.support_message_attachments sma
                JOIN oltp.support_messages sm ON sm.id = sma.message_id
                JOIN oltp.media_assets m ON m.id = sma.asset_id
                WHERE sm.thread_id = %s AND sma.asset_id = %s
                LIMIT 1
                """,
                (clean_tid, aid),
            ).fetchone()
        if not row:
            return None
        return {
            "id": str(row["id"]),
            "userId": int(row["user_id"]) if row.get("user_id") is not None else None,
            "kind": str(row["kind"]),
            "storageDriver": str(row["storage_driver"]),
            "bucket": str(row["bucket"]),
            "objectKey": str(row["object_key"]),
            "contentType": str(row["content_type"]),
            "sizeBytes": int(row["size_bytes"] or 0),
            "sha256": str(row.get("sha256") or ""),
            "originalFilename": str(row.get("original_filename") or ""),
            "publicUrl": row.get("public_url"),
            "createdAt": _iso_utc(row.get("created_at")),
        }
