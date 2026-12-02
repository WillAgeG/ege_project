"""Обращения о багах и сотрудничестве (feedback_tickets + вложения, PostgreSQL 17)."""

from __future__ import annotations

import secrets
from typing import Any

from backend import fast_json as json

import psycopg
from psycopg.types.json import Jsonb

from databases.common import StorageError

from .schema import _iso_utc


class PgAdminFeedbackMixin:
    """Создание, чтение и админ-модерация тикетов обратной связи."""

    @staticmethod
    def _feedback_attachment_row_to_dict(row: dict[str, Any]) -> dict[str, Any]:
        tid = str(row["ticket_id"])
        aid = str(row["asset_id"])
        return {
            "id": str(row["id"]),
            "ticketId": tid,
            "assetId": aid,
            "originalFilename": str(row.get("original_filename") or f"{aid}.bin"),
            "contentType": str(row.get("content_type") or "application/octet-stream"),
            "sizeBytes": int(row.get("size_bytes") or 0),
            "fileUrl": f"/api/admin/feedback/{tid}/files/{aid}",
            "createdAt": _iso_utc(row.get("created_at")),
        }

    @staticmethod
    def _feedback_ticket_row_to_dict(
        row: dict[str, Any],
        attachments: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        raw_ctx = row.get("context_json")
        if isinstance(raw_ctx, dict):
            ctx = raw_ctx
        elif isinstance(raw_ctx, str):
            try:
                parsed = json.loads(raw_ctx)
                ctx = parsed if isinstance(parsed, dict) else {}
            except Exception:
                ctx = {}
        else:
            ctx = {}
        atts = list(attachments or [])
        return {
            "id": str(row["id"]),
            "kind": str(row.get("kind") or "bug"),
            "userId": int(row["user_id"]) if row.get("user_id") is not None else None,
            "authorName": str(row.get("author_name") or ""),
            "contact": str(row.get("contact") or ""),
            "subject": str(row.get("subject") or ""),
            "message": str(row.get("message") or ""),
            "pageUrl": str(row.get("page_url") or ""),
            "context": ctx,
            "status": str(row.get("status") or "new"),
            "reviewNote": str(row.get("review_note") or ""),
            "reviewedBy": str(row.get("reviewed_by") or ""),
            "attachments": atts,
            "attachmentsCount": len(atts),
            "createdAt": _iso_utc(row.get("created_at")),
            "updatedAt": _iso_utc(row.get("updated_at")),
            "reviewedAt": _iso_utc(row["reviewed_at"]) if row.get("reviewed_at") is not None else None,
        }

    def _pg_load_feedback_attachments_map(
        self,
        conn: psycopg.Connection[Any],
        ticket_ids: list[str],
    ) -> dict[str, list[dict[str, Any]]]:
        clean_ids = [str(tid).strip() for tid in ticket_ids if str(tid).strip()]
        if not clean_ids:
            return {}
        rows = conn.execute(
            """
            SELECT fa.id, fa.ticket_id, fa.asset_id, fa.created_at,
                   m.original_filename, m.content_type, m.size_bytes
            FROM oltp.feedback_attachments fa
            JOIN oltp.media_assets m ON m.id = fa.asset_id
            WHERE fa.ticket_id = ANY(%s)
            ORDER BY fa.created_at ASC, fa.id ASC
            """,
            (clean_ids,),
        ).fetchall()
        out: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            item = self._feedback_attachment_row_to_dict(r)
            out.setdefault(item["ticketId"], []).append(item)
        return out

    def create_feedback_ticket(
        self,
        payload: dict[str, Any],
        *,
        user_id: int | None = None,
        asset_ids: list[str] | None = None,
        ticket_id: str | None = None,
    ) -> dict[str, Any]:
        kind = str(payload.get("kind") or "bug").strip().lower()
        if kind not in ("bug", "cooperation"):
            raise StorageError("invalid_kind", "Допустимые типы обращения: bug, cooperation.", 400)
        message = str(payload.get("message") or "").strip()[:4000]
        if len(message) < 3:
            raise StorageError("invalid_message", "Опишите обращение подробнее (минимум 3 символа).", 400)
        contact = str(payload.get("contact") or "").strip()[:160]
        if kind == "cooperation" and len(contact) < 3:
            raise StorageError("invalid_contact", "Укажите Telegram, телефон или email для обратной связи.", 400)
        subject = str(payload.get("subject") or "").strip()[:200]
        author_name = str(payload.get("authorName") or payload.get("author_name") or "").strip()[:120]
        page_url = str(payload.get("pageUrl") or payload.get("page_url") or "").strip()[:500]
        raw_ctx = payload.get("context")
        ctx = raw_ctx if isinstance(raw_ctx, dict) else {}
        clean_assets = [str(aid).strip() for aid in (asset_ids or []) if str(aid).strip()]
        tid = str(ticket_id or f"fb-{secrets.token_hex(5)}").strip()[:64]
        uid = int(user_id) if user_id is not None else None

        with self._pool.connection() as conn:
            with conn.transaction():
                row = conn.execute(
                    """
                    INSERT INTO oltp.feedback_tickets (
                        id, kind, user_id, author_name, contact, subject, message,
                        page_url, context_json, status, review_note, reviewed_by
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'new', '', '')
                    RETURNING *
                    """,
                    (tid, kind, uid, author_name, contact, subject, message, page_url, Jsonb(ctx)),
                ).fetchone()
                for idx, aid in enumerate(clean_assets, start=1):
                    att_id = f"fbat-{idx:02d}-{secrets.token_hex(4)}"
                    conn.execute(
                        """
                        INSERT INTO oltp.feedback_attachments (id, ticket_id, asset_id)
                        VALUES (%s, %s, %s)
                        """,
                        (att_id, tid, aid),
                    )
                self._insert_outbox(
                    conn,
                    topic="vektor.support.raw.v1",
                    partition_key=tid,
                    event_type="feedback.ticket.submitted",
                    user_id=uid,
                    role="guest" if uid is None else "student",
                    view="feedback",
                    payload={
                        "ticketId": tid,
                        "kind": kind,
                        "userId": uid,
                        "subject": subject,
                        "contact": contact,
                        "attachmentsCount": len(clean_assets),
                    },
                )
                att_map = self._pg_load_feedback_attachments_map(conn, [tid])
        return self._feedback_ticket_row_to_dict(row, att_map.get(tid, []))

    def get_feedback_ticket(self, ticket_id: str) -> dict[str, Any] | None:
        tid = str(ticket_id or "").strip()
        if not tid:
            return None
        with self._pool.connection() as conn:
            row = conn.execute("SELECT * FROM oltp.feedback_tickets WHERE id = %s", (tid,)).fetchone()
            if not row:
                return None
            att_map = self._pg_load_feedback_attachments_map(conn, [tid])
        return self._feedback_ticket_row_to_dict(row, att_map.get(tid, []))

    def get_feedback_attachment_asset(self, ticket_id: str, asset_id: str) -> dict[str, Any] | None:
        tid = str(ticket_id or "").strip()
        aid = str(asset_id or "").strip()
        if not tid or not aid:
            return None
        with self._pool.connection() as conn:
            row = conn.execute(
                """
                SELECT m.id, m.user_id, m.kind, m.storage_driver, m.bucket, m.object_key,
                       m.content_type, m.size_bytes, m.sha256, m.original_filename, m.public_url, m.created_at
                FROM oltp.feedback_attachments fa
                JOIN oltp.media_assets m ON m.id = fa.asset_id
                WHERE fa.ticket_id = %s AND fa.asset_id = %s
                """,
                (tid, aid),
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

    def admin_list_feedback_tickets(
        self,
        *,
        kind: str | None = None,
        status: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        lim = max(1, min(int(limit or 200), 500))
        clean_kind = str(kind or "").strip().lower()
        clean_status = str(status or "").strip().lower()
        clauses: list[str] = []
        params: list[Any] = []
        if clean_kind in ("bug", "cooperation"):
            clauses.append("kind = %s")
            params.append(clean_kind)
        if clean_status in ("new", "in_progress", "resolved", "closed"):
            clauses.append("status = %s")
            params.append(clean_status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(lim)
        with self._pool.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM oltp.feedback_tickets
                {where}
                ORDER BY created_at DESC, id DESC
                LIMIT %s
                """,
                tuple(params),
            ).fetchall()
            att_map = self._pg_load_feedback_attachments_map(conn, [str(r["id"]) for r in rows])
        return [self._feedback_ticket_row_to_dict(r, att_map.get(str(r["id"]), [])) for r in rows]

    def admin_review_feedback_ticket(
        self,
        ticket_id: Any,
        *,
        status: str,
        review_note: str = "",
        reviewed_by: str = "",
    ) -> dict[str, Any]:
        tid = str(ticket_id or "").strip()
        clean_status = str(status or "").strip().lower()
        if clean_status not in ("new", "in_progress", "resolved", "closed"):
            raise StorageError(
                "invalid_status",
                "Допустимые статусы обращения: new, in_progress, resolved, closed.",
                400,
            )
        clean_note = str(review_note or "").strip()[:1000]
        clean_reviewer = str(reviewed_by or "").strip()[:120]
        with self._pool.connection() as conn:
            with conn.transaction():
                row = conn.execute(
                    "SELECT * FROM oltp.feedback_tickets WHERE id = %s FOR UPDATE",
                    (tid,),
                ).fetchone()
                if not row:
                    raise StorageError("not_found", "Обращение не найдено.", 404)
                updated = conn.execute(
                    """
                    UPDATE oltp.feedback_tickets
                    SET status = %s,
                        review_note = %s,
                        reviewed_by = %s,
                        updated_at = NOW(),
                        reviewed_at = CASE WHEN %s = 'new' THEN NULL ELSE COALESCE(reviewed_at, NOW()) END
                    WHERE id = %s
                    RETURNING *
                    """,
                    (clean_status, clean_note, clean_reviewer, clean_status, tid),
                ).fetchone()
                self._insert_outbox(
                    conn,
                    topic="vektor.support.raw.v1",
                    partition_key=tid,
                    event_type=f"admin.feedback.{clean_status}",
                    role="admin",
                    view="admin",
                    payload={"ticketId": tid, "status": clean_status, "reviewedBy": clean_reviewer},
                )
                att_map = self._pg_load_feedback_attachments_map(conn, [tid])
        return self._feedback_ticket_row_to_dict(updated, att_map.get(tid, []))
