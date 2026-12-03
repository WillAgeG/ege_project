"""Чат-сессии, рабочие сессии, проекты и внешние источники — PostgreSQL-миксин для `TeacherAgentStore`."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import re
from typing import Any
import uuid

from .store_common import (
    _derive_session_title,
    _dump_json,
    _parse_json,
    _utc_iso,
)


class _StoreSessionsMixin:
    @staticmethod
    def _row_to_chat_session(row: dict[str, Any]) -> dict[str, Any]:
        keys = row.keys()
        return {
            "id": row["id"],
            "ownerId": row["owner_id"],
            "title": row["title"],
            "model": row["model"],
            "courseId": row["course_id"],
            "isPinned": bool(row["is_pinned"]) if "is_pinned" in keys else False,
            "sortOrder": int(row["sort_order"]) if "sort_order" in keys and row["sort_order"] is not None else 0,
            "messageCount": int(row["message_count"]) if "message_count" in keys and row["message_count"] is not None else 0,
            "lastMessagePreview": str(row["last_preview"] or "") if "last_preview" in keys else "",
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    @staticmethod
    def _row_to_chat_message(row: dict[str, Any]) -> dict[str, Any]:
        meta = _parse_json(row["meta_json"], {})
        if not isinstance(meta, dict):
            meta = {}
        return {
            "id": row["id"],
            "sessionId": row["session_id"],
            "role": row["role"],
            "content": row["content"],
            "modelLabel": row["model_label"],
            "sources": meta.get("sources") if isinstance(meta.get("sources"), list) else [],
            "meta": meta,
            "createdAt": row["created_at"],
        }

    def list_chat_sessions(self, *, owner_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        lim = max(1, min(200, int(limit)))
        where_sql = "WHERE s.owner_id = %s" if owner_id is not None else ""
        params: tuple[Any, ...] = (owner_id, lim) if owner_id is not None else (lim,)
        with self.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT s.*,
                    (SELECT COUNT(*) FROM ta_chat_messages m WHERE m.session_id = s.id) AS message_count,
                    COALESCE(
                        (SELECT SUBSTR(m.content, 1, 90)
                         FROM ta_chat_messages m
                         WHERE m.session_id = s.id
                         ORDER BY m.created_at DESC, m.seq_id DESC
                         LIMIT 1),
                        ''
                    ) AS last_preview
                FROM ta_chat_sessions s
                {where_sql}
                ORDER BY s.is_pinned DESC, s.sort_order ASC, s.updated_at DESC, s.seq_id DESC
                LIMIT %s
                """,
                params,
            ).fetchall()
            return [self._row_to_chat_session(r) for r in rows]

    def get_chat_session(self, session_id: str, *, owner_id: str | None = None) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                """
                SELECT s.*,
                    (SELECT COUNT(*) FROM ta_chat_messages m WHERE m.session_id = s.id) AS message_count,
                    COALESCE(
                        (SELECT SUBSTR(m.content, 1, 90)
                         FROM ta_chat_messages m
                         WHERE m.session_id = s.id
                         ORDER BY m.created_at DESC, m.seq_id DESC
                         LIMIT 1),
                        ''
                    ) AS last_preview
                FROM ta_chat_sessions s
                WHERE s.id = %s
                """,
                (session_id,),
            ).fetchone()
            if not row:
                return None
            if owner_id is not None and row["owner_id"] != owner_id:
                raise PermissionError(f"Нет прав доступа к чату «{session_id}».")
            return self._row_to_chat_session(row)

    def create_chat_session(
        self,
        *,
        owner_id: str = "demo-teacher",
        title: str = "Новый чат",
        model: str = "gigachat3",
        course_id: str | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        sid = (session_id or f"chat-{uuid.uuid4().hex[:8]}").strip()
        clean_title = _derive_session_title(title, "Новый чат")
        clean_model = str(model or "gigachat3").strip()[:64] or "gigachat3"
        clean_course = str(course_id).strip() if isinstance(course_id, str) and course_id.strip() else None
        now = _utc_iso()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO ta_chat_sessions (id, owner_id, title, model, course_id, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (sid, owner_id, clean_title, clean_model, clean_course, now, now),
            )
            created = self.get_chat_session(sid)
            assert created is not None
            return created

    def update_chat_session(
        self,
        session_id: str,
        *,
        owner_id: str,
        title: str | None = None,
        model: str | None = None,
        course_id: str | None = None,
        is_pinned: bool | None = None,
    ) -> dict[str, Any]:
        with self.transaction() as conn:
            cur = self.get_chat_session(session_id, owner_id=owner_id)
            if not cur:
                raise LookupError(f"Чат «{session_id}» не найден.")
            new_title = _derive_session_title(title, cur["title"]) if title is not None else cur["title"]
            new_model = (str(model).strip()[:64] or cur["model"]) if model is not None else cur["model"]
            new_course = (
                (str(course_id).strip() or None) if course_id is not None else cur["courseId"]
            )
            new_pinned = (1 if is_pinned else 0) if is_pinned is not None else (1 if cur.get("isPinned") else 0)
            now = _utc_iso()
            conn.execute(
                """
                UPDATE ta_chat_sessions
                SET title = %s, model = %s, course_id = %s, is_pinned = %s, updated_at = %s
                WHERE id = %s
                """,
                (new_title, new_model, new_course, new_pinned, now, session_id),
            )
            updated = self.get_chat_session(session_id)
            assert updated is not None
            return updated

    def delete_chat_session(self, session_id: str, *, owner_id: str) -> bool:
        with self.transaction() as conn:
            cur = self.get_chat_session(session_id, owner_id=owner_id)
            if not cur:
                raise LookupError(f"Чат «{session_id}» не найден.")
            conn.execute("DELETE FROM ta_chat_messages WHERE session_id = %s", (session_id,))
            conn.execute("DELETE FROM ta_chat_sessions WHERE id = %s", (session_id,))
            return True

    def _assign_sort_order(self, table: str, ordered_ids: list[str], owner_id: str, *, conn: Any) -> None:
        """Assign incremental sort_order values for items owned by owner_id."""
        if table not in {"ta_chat_sessions", "ta_work_projects", "ta_work_sessions"}:
            raise ValueError(f"Unsupported reorder table: {table}")
        seen: set[str] = set()
        idx = 0
        for raw_id in ordered_ids or []:
            item_id = str(raw_id or "").strip()
            if not item_id or item_id in seen:
                continue
            seen.add(item_id)
            idx += 1
            conn.execute(
                f"UPDATE {table} SET sort_order = %s WHERE id = %s AND owner_id = %s",
                (idx * 10, item_id, owner_id),
            )

    def reorder_chat_sessions(self, ordered_ids: list[str], *, owner_id: str) -> list[dict[str, Any]]:
        """Persist custom order of chat sessions."""
        with self.transaction() as conn:
            self._assign_sort_order("ta_chat_sessions", ordered_ids, owner_id, conn=conn)
        return self.list_chat_sessions(owner_id=owner_id)

    def list_chat_messages(self, session_id: str, *, owner_id: str | None = None) -> list[dict[str, Any]]:
        with self.connection() as conn:
            sess = self.get_chat_session(session_id, owner_id=owner_id)
            if not sess:
                raise LookupError(f"Чат «{session_id}» не найден.")
            rows = conn.execute(
                "SELECT * FROM ta_chat_messages WHERE session_id = %s ORDER BY created_at ASC, seq_id ASC",
                (session_id,),
            ).fetchall()
            return [self._row_to_chat_message(r) for r in rows]

    def add_chat_message(
        self,
        session_id: str,
        *,
        owner_id: str,
        role: str,
        content: str,
        model_label: str = "",
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        clean_role = str(role or "").strip().lower()
        if clean_role not in ("user", "assistant"):
            raise ValueError("Недопустимая роль сообщения чата.")
        clean_content = str(content or "")
        mid = f"cmsg-{uuid.uuid4().hex[:8]}"
        now = _utc_iso()
        with self.transaction() as conn:
            sess = self.get_chat_session(session_id, owner_id=owner_id)
            if not sess:
                raise LookupError(f"Чат «{session_id}» не найден.")
            conn.execute(
                """
                INSERT INTO ta_chat_messages (id, session_id, role, content, model_label, meta_json, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (mid, session_id, clean_role, clean_content, str(model_label or ""), _dump_json(meta or {}), now),
            )
            new_title = sess["title"]
            if clean_role == "user" and sess["title"] == "Новый чат":
                new_title = _derive_session_title(clean_content, "Новый чат")
            conn.execute(
                "UPDATE ta_chat_sessions SET title = %s, updated_at = %s WHERE id = %s",
                (new_title, now, session_id),
            )
            row = conn.execute("SELECT * FROM ta_chat_messages WHERE id = %s", (mid,)).fetchone()
            assert row is not None
            return self._row_to_chat_message(row)

    def _update_assistant_msg_meta(
        self,
        session_id: str,
        *,
        owner_id: str,
        session_mode: str = "chat",
        message_id: str | None = None,
        updater: Any,
        course_id: str = "",
    ) -> bool:
        clean_sid = str(session_id or "").strip()
        if not clean_sid:
            return False
        is_work = str(session_mode or "").strip().lower() == "work"
        sess_tbl = "ta_work_sessions" if is_work else "ta_chat_sessions"
        msg_tbl = "ta_work_messages" if is_work else "ta_chat_messages"
        get_fn = self.get_work_session if is_work else self.get_chat_session
        clean_mid = str(message_id or "").strip()
        now = _utc_iso()
        with self.transaction() as conn:
            sess = get_fn(clean_sid, owner_id=owner_id)
            if not sess:
                return False
            row = None
            if clean_mid:
                row = conn.execute(
                    f"SELECT id, meta_json FROM {msg_tbl} WHERE session_id = %s AND id = %s AND role = 'assistant'",
                    (clean_sid, clean_mid),
                ).fetchone()
            if row is None:
                row = conn.execute(
                    f"SELECT id, meta_json FROM {msg_tbl} WHERE session_id = %s AND role = 'assistant' ORDER BY created_at DESC, seq_id DESC LIMIT 1",
                    (clean_sid,),
                ).fetchone()
            if row is None:
                return False
            meta_obj = _parse_json(row["meta_json"], {})
            if not isinstance(meta_obj, dict):
                meta_obj = {}
            updater(meta_obj)
            conn.execute(
                f"UPDATE {msg_tbl} SET meta_json = %s WHERE id = %s",
                (_dump_json(meta_obj), row["id"]),
            )
            clean_cid = str(course_id or "").strip()
            if clean_cid:
                conn.execute(
                    f"UPDATE {sess_tbl} SET course_id = %s, updated_at = %s WHERE id = %s",
                    (clean_cid, now, clean_sid),
                )
            else:
                conn.execute(
                    f"UPDATE {sess_tbl} SET updated_at = %s WHERE id = %s",
                    (now, clean_sid),
                )
            return True

    def get_session_message_proposal_draft(
        self,
        session_id: str,
        *,
        owner_id: str,
        session_mode: str = "chat",
        message_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Возвращает сохранённый draftContent из meta.courseProposal сообщения сессии."""
        clean_sid = str(session_id or "").strip()
        if not clean_sid:
            return None
        is_work = str(session_mode or "").strip().lower() == "work"
        msg_tbl = "ta_work_messages" if is_work else "ta_chat_messages"
        get_fn = self.get_work_session if is_work else self.get_chat_session
        clean_mid = str(message_id or "").strip()
        with self.connection() as conn:
            sess = get_fn(clean_sid, owner_id=owner_id)
            if not sess:
                return None
            rows: list[Any] = []
            if clean_mid:
                row = conn.execute(
                    f"SELECT meta_json FROM {msg_tbl} WHERE session_id = %s AND id = %s AND role = 'assistant'",
                    (clean_sid, clean_mid),
                ).fetchone()
                if row is not None:
                    rows = [row]
            if not rows:
                rows = conn.execute(
                    f"SELECT meta_json FROM {msg_tbl} WHERE session_id = %s AND role = 'assistant' "
                    "ORDER BY created_at DESC, seq_id DESC LIMIT 10",
                    (clean_sid,),
                ).fetchall()
            for r in rows:
                meta_obj = _parse_json(r["meta_json"], {})
                if not isinstance(meta_obj, dict):
                    continue
                cp = meta_obj.get("courseProposal")
                if not isinstance(cp, dict):
                    continue
                dc = cp.get("draftContent")
                if isinstance(dc, dict):
                    return dc
            return None

    def record_session_applied_practice(
        self,
        session_id: str,
        *,
        owner_id: str,
        session_mode: str = "chat",
        message_id: str | None = None,
        applied: dict[str, Any],
    ) -> bool:
        """Сохраняет в meta сообщения применённую практику как память текущего чата."""
        if not isinstance(applied, dict):
            return False

        def _apply(meta_obj: dict[str, Any]) -> None:
            meta_obj["appliedPractice"] = applied

        return self._update_assistant_msg_meta(
            session_id,
            owner_id=owner_id,
            session_mode=session_mode,
            message_id=message_id,
            updater=_apply,
            course_id=str(applied.get("courseId") or ""),
        )

    def record_session_published_assignment(
        self,
        session_id: str,
        *,
        owner_id: str,
        session_mode: str = "chat",
        message_id: str | None = None,
        published: dict[str, Any],
    ) -> bool:
        """Сохраняет в meta сообщения опубликованное задание и обновляет память текущего чата."""
        if not isinstance(published, dict):
            return False

        def _apply(meta_obj: dict[str, Any]) -> None:
            meta_obj["publishedAssignment"] = published
            if published.get("courseId"):
                meta_obj["appliedPractice"] = {
                    "ok": True,
                    "action": "publish_assignment",
                    "placementMode": "publish_hidden",
                    "courseId": published.get("courseId") or "",
                    "courseTitle": published.get("courseTitle") or "",
                    "moduleId": published.get("moduleId") or "",
                    "moduleTitle": published.get("moduleTitle") or "",
                    "topicId": published.get("topicId") or "",
                    "topicTitle": published.get("topicTitle") or "",
                    "stepTitle": published.get("topicTitle") or "",
                    "groupName": published.get("groupName") or "",
                    "tab": "program",
                    "summary": published.get("summary") or "",
                    "appliedAt": datetime.now(timezone.utc).timestamp(),
                }

        return self._update_assistant_msg_meta(
            session_id,
            owner_id=owner_id,
            session_mode=session_mode,
            message_id=message_id,
            updater=_apply,
            course_id=str(published.get("courseId") or ""),
        )

    def record_session_sent_announcement(
        self,
        session_id: str,
        *,
        owner_id: str,
        session_mode: str = "chat",
        message_id: str | None = None,
        sent: dict[str, Any],
    ) -> bool:
        """Сохраняет в meta сообщения факт отправки объявления в чат группы."""
        if not isinstance(sent, dict):
            return False

        def _apply(meta_obj: dict[str, Any]) -> None:
            meta_obj["sentAnnouncement"] = sent

        return self._update_assistant_msg_meta(
            session_id,
            owner_id=owner_id,
            session_mode=session_mode,
            message_id=message_id,
            updater=_apply,
            course_id=str(sent.get("courseId") or ""),
        )

    def _rewind_session_messages(
        self,
        *,
        session_id: str,
        owner_id: str,
        msg_table: str,
        sess_table: str,
        get_session_fn: Any,
        row_to_msg_fn: Any,
        message_id: str | None = None,
        message_index: int | None = None,
    ) -> dict[str, Any]:
        clean_mid = str(message_id or "").strip()
        with self.transaction() as conn:
            sess = get_session_fn(session_id, owner_id=owner_id)
            if not sess:
                raise LookupError(f"Сессия «{session_id}» не найдена.")
            rows = conn.execute(
                f"SELECT seq_id AS _rid, * FROM {msg_table} WHERE session_id = %s ORDER BY created_at ASC, seq_id ASC",
                (session_id,),
            ).fetchall()
            target_idx = -1
            if clean_mid:
                for idx, row in enumerate(rows):
                    if row["id"] == clean_mid:
                        target_idx = idx
                        break
            if target_idx < 0 and message_index is not None and 0 <= int(message_index) < len(rows):
                target_idx = int(message_index)
            if target_idx < 0:
                raise LookupError("Сообщение не найдено.")
            restored_content = str(rows[target_idx]["content"] or "")
            del_rids = [int(r["_rid"]) for r in rows[target_idx:]]
            placeholders = ",".join("%s" for _ in del_rids)
            conn.execute(
                f"DELETE FROM {msg_table} WHERE session_id = %s AND seq_id IN ({placeholders})",
                [session_id, *del_rids],
            )
            now = _utc_iso()
            conn.execute(
                f"UPDATE {sess_table} SET updated_at = %s WHERE id = %s",
                (now, session_id),
            )
            return {
                "session": get_session_fn(session_id, owner_id=owner_id),
                "messages": [row_to_msg_fn(r) for r in rows[:target_idx]],
                "restoredContent": restored_content,
                "removedCount": len(del_rids),
            }

    def rewind_chat_session(
        self,
        session_id: str,
        *,
        owner_id: str,
        message_id: str | None = None,
        message_index: int | None = None,
    ) -> dict[str, Any]:
        return self._rewind_session_messages(
            session_id=session_id,
            owner_id=owner_id,
            msg_table="ta_chat_messages",
            sess_table="ta_chat_sessions",
            get_session_fn=self.get_chat_session,
            row_to_msg_fn=self._row_to_chat_message,
            message_id=message_id,
            message_index=message_index,
        )

    # ── Сущность «Работа» (агентские задачи с инструментами и черновиками) ──────

    @staticmethod
    def _row_to_work_session(row: dict[str, Any]) -> dict[str, Any]:
        keys = row.keys()
        return {
            "id": row["id"],
            "ownerId": row["owner_id"],
            "title": row["title"],
            "status": row["status"],
            "permMode": row["perm_mode"],
            "model": row["model"],
            "courseId": row["course_id"],
            "activeDraftId": row["active_draft_id"],
            "projectId": row["project_id"] if "project_id" in keys else None,
            "isPinned": bool(row["is_pinned"]) if "is_pinned" in keys else False,
            "sortOrder": int(row["sort_order"]) if "sort_order" in keys and row["sort_order"] is not None else 0,
            "messageCount": int(row["message_count"]) if "message_count" in keys and row["message_count"] is not None else 0,
            "lastMessagePreview": str(row["last_preview"] or "") if "last_preview" in keys else "",
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    @staticmethod
    def _row_to_work_message(row: dict[str, Any]) -> dict[str, Any]:
        meta = _parse_json(row["meta_json"], {})
        if not isinstance(meta, dict):
            meta = {}
        tools = _parse_json(row["tools_json"], [])
        sources = _parse_json(row["sources_json"], [])
        return {
            "id": row["id"],
            "sessionId": row["session_id"],
            "role": row["role"],
            "content": row["content"],
            "modelLabel": row["model_label"],
            "toolsCalled": tools if isinstance(tools, list) else [],
            "sources": sources if isinstance(sources, list) else [],
            "meta": meta,
            "createdAt": row["created_at"],
        }

    def list_work_sessions(
        self,
        *,
        owner_id: str | None = None,
        project_id: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        lim = max(1, min(200, int(limit)))
        clauses: list[str] = []
        params: list[Any] = []
        if owner_id is not None:
            clauses.append("s.owner_id = %s")
            params.append(owner_id)
        if project_id == "__none__":
            clauses.append("s.project_id IS NULL")
        elif project_id:
            clauses.append("s.project_id = %s")
            params.append(project_id)
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        params.append(lim)
        with self.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT s.*,
                    (SELECT COUNT(*) FROM ta_work_messages m WHERE m.session_id = s.id) AS message_count,
                    COALESCE(
                        (SELECT SUBSTR(m.content, 1, 90)
                         FROM ta_work_messages m
                         WHERE m.session_id = s.id
                         ORDER BY m.created_at DESC, m.seq_id DESC
                         LIMIT 1),
                        ''
                    ) AS last_preview
                FROM ta_work_sessions s
                {where_sql}
                ORDER BY s.is_pinned DESC, s.sort_order ASC, s.updated_at DESC, s.seq_id DESC
                LIMIT %s
                """,
                params,
            ).fetchall()
            return [self._row_to_work_session(r) for r in rows]

    def get_work_session(self, session_id: str, *, owner_id: str | None = None) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                """
                SELECT s.*,
                    (SELECT COUNT(*) FROM ta_work_messages m WHERE m.session_id = s.id) AS message_count,
                    COALESCE(
                        (SELECT SUBSTR(m.content, 1, 90)
                         FROM ta_work_messages m
                         WHERE m.session_id = s.id
                         ORDER BY m.created_at DESC, m.seq_id DESC
                         LIMIT 1),
                        ''
                    ) AS last_preview
                FROM ta_work_sessions s
                WHERE s.id = %s
                """,
                (session_id,),
            ).fetchone()
            if not row:
                return None
            if owner_id is not None and row["owner_id"] != owner_id:
                raise PermissionError(f"Нет прав доступа к рабочей задаче «{session_id}».")
            return self._row_to_work_session(row)

    def create_work_session(
        self,
        *,
        owner_id: str = "demo-teacher",
        title: str = "Новая задача",
        perm_mode: str = "turbo",
        model: str = "gigachat3",
        course_id: str | None = None,
        active_draft_id: str | None = None,
        project_id: str | None = None,
        is_pinned: bool = False,
        status: str = "active",
        session_id: str | None = None,
    ) -> dict[str, Any]:
        sid = (session_id or f"work-{uuid.uuid4().hex[:8]}").strip()
        clean_title = _derive_session_title(title, "Новая задача")
        clean_perm = str(perm_mode or "turbo").strip().lower()
        if clean_perm not in self._VALID_PERM_MODES:
            raise ValueError(f"Недопустимый режим разрешений: {perm_mode}")
        clean_status = str(status or "active").strip().lower()
        if clean_status not in self._VALID_WORK_STATUSES:
            raise ValueError(f"Недопустимый статус задачи: {status}")
        clean_model = str(model or "gigachat3").strip()[:64] or "gigachat3"
        clean_course = str(course_id).strip() if isinstance(course_id, str) and course_id.strip() else None
        clean_draft = str(active_draft_id).strip() if isinstance(active_draft_id, str) and active_draft_id.strip() else None
        clean_proj = str(project_id).strip() if isinstance(project_id, str) and project_id.strip() else None
        now = _utc_iso()
        with self.transaction() as conn:
            if clean_proj:
                proj = self.get_work_project(clean_proj, owner_id=owner_id)
                if not proj:
                    raise LookupError(f"Проект «{clean_proj}» не найден.")
                if not clean_course and proj.get("courseId"):
                    clean_course = proj["courseId"]
            conn.execute(
                """
                INSERT INTO ta_work_sessions (
                    id, owner_id, title, status, perm_mode, model, course_id, active_draft_id, project_id, is_pinned, created_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (sid, owner_id, clean_title, clean_status, clean_perm, clean_model, clean_course, clean_draft, clean_proj, 1 if is_pinned else 0, now, now),
            )
            created = self.get_work_session(sid)
            assert created is not None
            return created

    def update_work_session(
        self,
        session_id: str,
        *,
        owner_id: str,
        title: str | None = None,
        status: str | None = None,
        perm_mode: str | None = None,
        model: str | None = None,
        course_id: str | None = None,
        active_draft_id: str | None = None,
        project_id: str | None = None,
        clear_project: bool = False,
        is_pinned: bool | None = None,
    ) -> dict[str, Any]:
        with self.transaction() as conn:
            cur = self.get_work_session(session_id, owner_id=owner_id)
            if not cur:
                raise LookupError(f"Рабочая задача «{session_id}» не найдена.")
            new_title = _derive_session_title(title, cur["title"]) if title is not None else cur["title"]
            if status is not None:
                new_status = str(status).strip().lower()
                if new_status not in self._VALID_WORK_STATUSES:
                    raise ValueError(f"Недопустимый статус задачи: {status}")
            else:
                new_status = cur["status"]
            if perm_mode is not None:
                new_perm = str(perm_mode).strip().lower()
                if new_perm not in self._VALID_PERM_MODES:
                    raise ValueError(f"Недопустимый режим разрешений: {perm_mode}")
            else:
                new_perm = cur["permMode"]
            new_model = (str(model).strip()[:64] or cur["model"]) if model is not None else cur["model"]
            new_course = (
                (str(course_id).strip() or None) if course_id is not None else cur["courseId"]
            )
            new_draft = (
                (str(active_draft_id).strip() or None) if active_draft_id is not None else cur["activeDraftId"]
            )
            if clear_project:
                new_proj = None
            elif project_id is not None:
                cand_proj = str(project_id).strip() or None
                if cand_proj:
                    proj = self.get_work_project(cand_proj, owner_id=owner_id)
                    if not proj:
                        raise LookupError(f"Проект «{cand_proj}» не найден.")
                new_proj = cand_proj
            else:
                new_proj = cur.get("projectId")
            new_pinned = (1 if is_pinned else 0) if is_pinned is not None else (1 if cur.get("isPinned") else 0)
            now = _utc_iso()
            conn.execute(
                """
                UPDATE ta_work_sessions
                SET title = %s, status = %s, perm_mode = %s, model = %s, course_id = %s, active_draft_id = %s, project_id = %s, is_pinned = %s, updated_at = %s
                WHERE id = %s
                """,
                (new_title, new_status, new_perm, new_model, new_course, new_draft, new_proj, new_pinned, now, session_id),
            )
            updated = self.get_work_session(session_id)
            assert updated is not None
            return updated

    def delete_work_session(self, session_id: str, *, owner_id: str) -> bool:
        with self.transaction() as conn:
            cur = self.get_work_session(session_id, owner_id=owner_id)
            if not cur:
                raise LookupError(f"Рабочая задача «{session_id}» не найдена.")
            conn.execute("DELETE FROM ta_work_messages WHERE session_id = %s", (session_id,))
            conn.execute("DELETE FROM ta_work_sessions WHERE id = %s", (session_id,))
            return True

    def reorder_work_sessions(
        self,
        ordered_ids: list[str],
        *,
        owner_id: str,
        moved_id: str | None = None,
        project_id: str | None = None,
        clear_project: bool = False,
    ) -> list[dict[str, Any]]:
        """Persist custom order of work sessions and optionally move a session to another project."""
        with self.transaction() as conn:
            clean_moved = str(moved_id or "").strip() or None
            if clean_moved and (clear_project or project_id is not None):
                cur = self.get_work_session(clean_moved, owner_id=owner_id)
                if not cur:
                    raise LookupError(f"Рабочая задача «{clean_moved}» не найдена.")
                new_proj = None if clear_project else (str(project_id or "").strip() or None)
                if new_proj:
                    proj = self.get_work_project(new_proj, owner_id=owner_id)
                    if not proj:
                        raise LookupError(f"Проект «{new_proj}» не найден.")
                conn.execute(
                    "UPDATE ta_work_sessions SET project_id = %s, updated_at = %s WHERE id = %s AND owner_id = %s",
                    (new_proj, _utc_iso(), clean_moved, owner_id),
                )
            self._assign_sort_order("ta_work_sessions", ordered_ids, owner_id, conn=conn)
        return self.list_work_sessions(owner_id=owner_id)

    def list_work_messages(self, session_id: str, *, owner_id: str | None = None) -> list[dict[str, Any]]:
        with self.connection() as conn:
            sess = self.get_work_session(session_id, owner_id=owner_id)
            if not sess:
                raise LookupError(f"Рабочая задача «{session_id}» не найдена.")
            rows = conn.execute(
                "SELECT * FROM ta_work_messages WHERE session_id = %s ORDER BY created_at ASC, seq_id ASC",
                (session_id,),
            ).fetchall()
            return [self._row_to_work_message(r) for r in rows]

    def add_work_message(
        self,
        session_id: str,
        *,
        owner_id: str,
        role: str,
        content: str,
        model_label: str = "",
        tools_called: list[str] | tuple[str, ...] = (),
        sources: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
        meta: dict[str, Any] | None = None,
        active_draft_id: str | None = None,
        status: str | None = None,
    ) -> dict[str, Any]:
        clean_role = str(role or "").strip().lower()
        if clean_role not in ("user", "assistant"):
            raise ValueError("Недопустимая роль сообщения рабочей задачи.")
        clean_content = str(content or "")
        mid = f"wmsg-{uuid.uuid4().hex[:8]}"
        now = _utc_iso()
        with self.transaction() as conn:
            sess = self.get_work_session(session_id, owner_id=owner_id)
            if not sess:
                raise LookupError(f"Рабочая задача «{session_id}» не найдена.")
            conn.execute(
                """
                INSERT INTO ta_work_messages (
                    id, session_id, role, content, model_label, tools_json, sources_json, meta_json, created_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    mid,
                    session_id,
                    clean_role,
                    clean_content,
                    str(model_label or ""),
                    _dump_json(list(tools_called)),
                    _dump_json(list(sources)),
                    _dump_json(meta or {}),
                    now,
                ),
            )
            new_title = sess["title"]
            if clean_role == "user" and sess["title"] == "Новая задача":
                new_title = _derive_session_title(clean_content, "Новая задача")
            new_draft = active_draft_id if active_draft_id is not None else sess["activeDraftId"]
            if status is not None:
                new_status = str(status).strip().lower()
                if new_status not in self._VALID_WORK_STATUSES:
                    raise ValueError(f"Недопустимый статус задачи: {status}")
            else:
                new_status = sess["status"]
            conn.execute(
                """
                UPDATE ta_work_sessions
                SET title = %s, active_draft_id = %s, status = %s, updated_at = %s
                WHERE id = %s
                """,
                (new_title, new_draft, new_status, now, session_id),
            )
            row = conn.execute("SELECT * FROM ta_work_messages WHERE id = %s", (mid,)).fetchone()
            assert row is not None
            return self._row_to_work_message(row)

    def rewind_work_session(
        self,
        session_id: str,
        *,
        owner_id: str,
        message_id: str | None = None,
        message_index: int | None = None,
    ) -> dict[str, Any]:
        return self._rewind_session_messages(
            session_id=session_id,
            owner_id=owner_id,
            msg_table="ta_work_messages",
            sess_table="ta_work_sessions",
            get_session_fn=self.get_work_session,
            row_to_msg_fn=self._row_to_work_message,
            message_id=message_id,
            message_index=message_index,
        )

    # ── Проекты внутри сущности «Работа» ────────────────────────────────────────

    @staticmethod
    def _sanitize_project_files(
        raw_files: Any,
        existing_map: dict[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        if not isinstance(raw_files, list):
            return []
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in raw_files:
            if len(out) >= 15:
                break
            if not isinstance(item, dict):
                continue
            raw_name = str(item.get("name") or "").replace("\\", "/")
            if "\x00" in raw_name:
                continue
            clean_name = Path(raw_name).name.strip().lstrip(".")
            clean_name = re.sub(r"[^A-Za-zА-Яа-яЁё0-9._-]", "_", clean_name)[:120]
            if not clean_name or clean_name in {".", ".."} or clean_name in seen:
                continue
            seen.add(clean_name)
            has_content = "content" in item and item.get("content") is not None and str(item.get("content")) != ""
            if has_content:
                raw_text = str(item.get("content") or "")
            elif item.get("existing") and existing_map and clean_name in existing_map:
                raw_text = str(existing_map.get(clean_name) or "")
            else:
                raw_text = str(item.get("content") or "")
            encoded = raw_text.encode("utf-8", errors="replace")
            if len(encoded) > 65536:
                encoded = encoded[:65536]
                raw_text = encoded.decode("utf-8", errors="ignore")
            out.append({"name": clean_name, "content": raw_text, "size": len(encoded)})
        return out

    @staticmethod
    def _sanitize_remote_config(raw: Any) -> dict[str, Any]:
        if not isinstance(raw, dict):
            return {}
        out: dict[str, Any] = {}
        gd = raw.get("gdrive")
        if isinstance(gd, dict) and (gd.get("id") or gd.get("url")):
            out["gdrive"] = {
                "connected": bool(gd.get("connected", True)),
                "id": str(gd.get("id") or "")[:120],
                "kind": str(gd.get("kind") or "file")[:24],
                "name": str(gd.get("name") or "")[:160],
                "url": str(gd.get("url") or "")[:400],
                "syncedCount": max(0, int(gd.get("syncedCount") or 0)),
                "mode": str(gd.get("mode") or "public_link")[:24],
            }
        gh = raw.get("github")
        if isinstance(gh, dict) and (gh.get("repo") or gh.get("url")):
            out["github"] = {
                "connected": bool(gh.get("connected", True)),
                "repo": str(gh.get("repo") or "")[:180],
                "branch": str(gh.get("branch") or "")[:120],
                "subpath": str(gh.get("subpath") or "")[:240],
                "url": str(gh.get("url") or "")[:400],
                "syncedCount": max(0, int(gh.get("syncedCount") or 0)),
                "mode": str(gh.get("mode") or "public")[:24],
            }
        return out

    def upsert_remote_connection(
        self,
        *,
        owner_id: str,
        provider: str,
        access_token: str,
        refresh_token: str = "",
        account_label: str = "",
        account_email: str = "",
        scope: str = "",
        expires_at: int = 0,
    ) -> dict[str, Any]:
        clean_prov = str(provider or "").strip().lower()
        if clean_prov not in {"gdrive", "github"}:
            raise ValueError("Неподдерживаемый провайдер удалённого подключения.")
        now = _utc_iso()
        with self.transaction() as conn:
            prev = conn.execute(
                "SELECT refresh_token FROM ta_remote_connections WHERE owner_id = %s AND provider = %s",
                (owner_id, clean_prov),
            ).fetchone()
            eff_refresh = str(refresh_token or "").strip() or (str(prev["refresh_token"] or "") if prev else "")
            conn.execute(
                """
                INSERT INTO ta_remote_connections (
                    owner_id, provider, account_label, account_email,
                    access_token, refresh_token, scope, expires_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (owner_id, provider) DO UPDATE SET
                    account_label = EXCLUDED.account_label,
                    account_email = EXCLUDED.account_email,
                    access_token = EXCLUDED.access_token,
                    refresh_token = CASE WHEN EXCLUDED.refresh_token != '' THEN EXCLUDED.refresh_token ELSE ta_remote_connections.refresh_token END,
                    scope = EXCLUDED.scope,
                    expires_at = EXCLUDED.expires_at,
                    updated_at = EXCLUDED.updated_at
                """,
                (
                    owner_id,
                    clean_prov,
                    str(account_label or "")[:160],
                    str(account_email or "")[:160],
                    str(access_token or "")[:2000],
                    eff_refresh[:2000],
                    str(scope or "")[:400],
                    int(expires_at or 0),
                    now,
                ),
            )
        res = self.get_remote_connection(owner_id, clean_prov, include_tokens=False)
        assert res is not None
        return res

    def get_remote_connection(
        self,
        owner_id: str,
        provider: str,
        *,
        include_tokens: bool = False,
    ) -> dict[str, Any] | None:
        clean_prov = str(provider or "").strip().lower()
        if clean_prov not in {"gdrive", "github"}:
            return None
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM ta_remote_connections WHERE owner_id = %s AND provider = %s",
                (owner_id, clean_prov),
            ).fetchone()
        if not row:
            return None
        out: dict[str, Any] = {
            "connected": bool(str(row["access_token"] or "").strip()),
            "provider": str(row["provider"]),
            "accountLabel": str(row["account_label"] or ""),
            "accountEmail": str(row["account_email"] or ""),
            "scope": str(row["scope"] or ""),
            "expiresAt": int(row["expires_at"] or 0),
            "updatedAt": str(row["updated_at"] or ""),
        }
        if include_tokens:
            out["accessToken"] = str(row["access_token"] or "")
            out["refreshToken"] = str(row["refresh_token"] or "")
        return out

    def list_remote_connections(self, owner_id: str) -> dict[str, dict[str, Any]]:
        res: dict[str, dict[str, Any]] = {
            "gdrive": {"connected": False, "provider": "gdrive", "accountLabel": "", "accountEmail": ""},
            "github": {"connected": False, "provider": "github", "accountLabel": "", "accountEmail": ""},
        }
        for prov in ("gdrive", "github"):
            row = self.get_remote_connection(owner_id, prov, include_tokens=False)
            if row and row.get("connected"):
                res[prov] = row
        return res

    def delete_remote_connection(self, owner_id: str, provider: str) -> bool:
        clean_prov = str(provider or "").strip().lower()
        if clean_prov not in {"gdrive", "github"}:
            return False
        with self.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM ta_remote_connections WHERE owner_id = %s AND provider = %s",
                (owner_id, clean_prov),
            )
            return int(cur.rowcount or 0) > 0

    @staticmethod
    def _row_to_work_project(
        row: dict[str, Any],
        *,
        include_file_contents: bool = False,
    ) -> dict[str, Any]:
        keys = row.keys()
        raw_files = _parse_json(row["files_json"], []) if "files_json" in keys else []
        parsed_files = [f for f in raw_files if isinstance(f, dict) and str(f.get("name") or "").strip()]
        raw_rc = _parse_json(row["remote_config_json"], {}) if "remote_config_json" in keys else {}
        out: dict[str, Any] = {
            "id": row["id"],
            "ownerId": row["owner_id"],
            "title": row["title"],
            "description": row["description"],
            "instructions": row["instructions"],
            "courseId": row["course_id"],
            "courseTitle": str(row["course_title"] or "") if "course_title" in keys else "",
            "color": row["color"] or "blue",
            "sourceMode": (row["source_mode"] or "courses") if "source_mode" in keys else "courses",
            "remoteConfig": raw_rc if isinstance(raw_rc, dict) else {},
            "files": [
                {"name": str(f["name"]), "size": int(f.get("size") or len(str(f.get("content") or "").encode("utf-8", errors="ignore")))}
                for f in parsed_files
            ],
            "isPinned": bool(row["is_pinned"]),
            "sortOrder": int(row["sort_order"]) if "sort_order" in keys and row["sort_order"] is not None else 0,
            "sessionCount": int(row["session_count"]) if "session_count" in keys and row["session_count"] is not None else 0,
            "awaitingCount": int(row["awaiting_count"]) if "awaiting_count" in keys and row["awaiting_count"] is not None else 0,
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }
        if include_file_contents:
            out["filesContent"] = {
                str(f["name"]): str(f.get("content") or "")
                for f in parsed_files
                if str(f.get("name") or "").strip()
            }
        return out

    def list_work_projects(self, *, owner_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        lim = max(1, min(200, int(limit)))
        where_sql = "WHERE p.owner_id = %s" if owner_id is not None else ""
        params: tuple[Any, ...] = (owner_id, lim) if owner_id is not None else (lim,)
        with self.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT p.*,
                    COALESCE(c.title, '') AS course_title,
                    (SELECT COUNT(*) FROM ta_work_sessions s WHERE s.project_id = p.id) AS session_count,
                    (SELECT COUNT(*) FROM ta_work_sessions s WHERE s.project_id = p.id AND s.status = 'awaiting_approval') AS awaiting_count
                FROM ta_work_projects p
                LEFT JOIN ta_courses c ON c.id = p.course_id
                {where_sql}
                ORDER BY p.is_pinned DESC, p.sort_order ASC, p.updated_at DESC, p.seq_id DESC
                LIMIT %s
                """,
                params,
            ).fetchall()
            return [self._row_to_work_project(r) for r in rows]

    def get_work_project(
        self,
        project_id: str,
        *,
        owner_id: str | None = None,
        include_file_contents: bool = False,
    ) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                """
                SELECT p.*,
                    COALESCE(c.title, '') AS course_title,
                    (SELECT COUNT(*) FROM ta_work_sessions s WHERE s.project_id = p.id) AS session_count,
                    (SELECT COUNT(*) FROM ta_work_sessions s WHERE s.project_id = p.id AND s.status = 'awaiting_approval') AS awaiting_count
                FROM ta_work_projects p
                LEFT JOIN ta_courses c ON c.id = p.course_id
                WHERE p.id = %s
                """,
                (project_id,),
            ).fetchone()
            if not row:
                return None
            if owner_id is not None and row["owner_id"] != owner_id:
                raise PermissionError(f"Нет прав доступа к проекту «{project_id}».")
            return self._row_to_work_project(row, include_file_contents=include_file_contents)

    def create_work_project(
        self,
        *,
        owner_id: str = "demo-teacher",
        title: str,
        description: str = "",
        instructions: str = "",
        course_id: str | None = None,
        color: str = "blue",
        source_mode: str = "courses",
        files: list[dict[str, Any]] | None = None,
        remote_config: dict[str, Any] | None = None,
        is_pinned: bool = False,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        clean_title = _derive_session_title(title, "")
        if not clean_title:
            raise ValueError("Укажите название проекта.")
        clean_color = str(color or "blue").strip().lower()
        if clean_color not in self._VALID_PROJECT_COLORS:
            clean_color = "blue"
        clean_source = str(source_mode or "courses").strip().lower()
        if clean_source not in self._VALID_SOURCE_MODES:
            clean_source = "courses"
        clean_files = self._sanitize_project_files(files)
        clean_remote = self._sanitize_remote_config(remote_config)
        clean_course = str(course_id).strip() if isinstance(course_id, str) and course_id.strip() else None
        pid = (project_id or f"proj-{uuid.uuid4().hex[:8]}").strip()
        now = _utc_iso()
        with self.transaction() as conn:
            if clean_course:
                self.check_course_access(owner_id, clean_course)
            conn.execute(
                """
                INSERT INTO ta_work_projects (
                    id, owner_id, title, description, instructions, course_id, color, source_mode, files_json, remote_config_json, is_pinned, created_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    pid,
                    owner_id,
                    clean_title,
                    str(description or "").strip()[:1000],
                    str(instructions or "").strip()[:4000],
                    clean_course,
                    clean_color,
                    clean_source,
                    _dump_json(clean_files),
                    _dump_json(clean_remote),
                    1 if is_pinned else 0,
                    now,
                    now,
                ),
            )
            created = self.get_work_project(pid)
            assert created is not None
            return created

    def update_work_project(
        self,
        project_id: str,
        *,
        owner_id: str,
        title: str | None = None,
        description: str | None = None,
        instructions: str | None = None,
        course_id: str | None = None,
        clear_course: bool = False,
        color: str | None = None,
        source_mode: str | None = None,
        files: list[dict[str, Any]] | None = None,
        remote_config: dict[str, Any] | None = None,
        is_pinned: bool | None = None,
    ) -> dict[str, Any]:
        with self.transaction() as conn:
            cur = self.get_work_project(project_id, owner_id=owner_id, include_file_contents=True)
            if not cur:
                raise LookupError(f"Проект «{project_id}» не найден.")
            new_title = _derive_session_title(title, cur["title"]) if title is not None and str(title).strip() else cur["title"]
            new_desc = str(description).strip()[:1000] if description is not None else cur["description"]
            new_instr = str(instructions).strip()[:4000] if instructions is not None else cur["instructions"]
            if clear_course:
                new_course = None
            elif course_id is not None:
                cand = str(course_id).strip() or None
                if cand:
                    self.check_course_access(owner_id, cand)
                new_course = cand
            else:
                new_course = cur["courseId"]
            if color is not None:
                cand_color = str(color).strip().lower()
                new_color = cand_color if cand_color in self._VALID_PROJECT_COLORS else cur["color"]
            else:
                new_color = cur["color"]
            if source_mode is not None:
                cand_src = str(source_mode).strip().lower()
                new_src = cand_src if cand_src in self._VALID_SOURCE_MODES else cur["sourceMode"]
            else:
                new_src = cur["sourceMode"]
            existing_map = cur.get("filesContent") if isinstance(cur.get("filesContent"), dict) else {}
            if files is not None:
                sanitized_files = self._sanitize_project_files(files, existing_map)
                new_files_json = _dump_json(sanitized_files)
            else:
                preserved = [{"name": n, "content": c, "size": len(str(c).encode("utf-8", errors="ignore"))} for n, c in existing_map.items()]
                new_files_json = _dump_json(preserved)
            if remote_config is not None:
                new_remote_json = _dump_json(self._sanitize_remote_config(remote_config))
            else:
                new_remote_json = _dump_json(cur.get("remoteConfig") or {})
            new_pinned = (1 if is_pinned else 0) if is_pinned is not None else (1 if cur.get("isPinned") else 0)
            now = _utc_iso()
            conn.execute(
                """
                UPDATE ta_work_projects
                SET title = %s, description = %s, instructions = %s, course_id = %s, color = %s, source_mode = %s, files_json = %s, remote_config_json = %s, is_pinned = %s, updated_at = %s
                WHERE id = %s
                """,
                (new_title, new_desc, new_instr, new_course, new_color, new_src, new_files_json, new_remote_json, new_pinned, now, project_id),
            )
            updated = self.get_work_project(project_id)
            assert updated is not None
            return updated

    def delete_work_project(self, project_id: str, *, owner_id: str) -> bool:
        with self.transaction() as conn:
            cur = self.get_work_project(project_id, owner_id=owner_id)
            if not cur:
                raise LookupError(f"Проект «{project_id}» не найден.")
            conn.execute("UPDATE ta_work_sessions SET project_id = NULL WHERE project_id = %s", (project_id,))
            conn.execute("DELETE FROM ta_work_projects WHERE id = %s", (project_id,))
            return True

    def reorder_work_projects(self, ordered_ids: list[str], *, owner_id: str) -> list[dict[str, Any]]:
        """Persist custom order of work projects."""
        with self.transaction() as conn:
            self._assign_sort_order("ta_work_projects", ordered_ids, owner_id, conn=conn)
        return self.list_work_projects(owner_id=owner_id)
