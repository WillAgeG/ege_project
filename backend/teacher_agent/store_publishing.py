"""Черновики, предпросмотры, публикации и сообщения групп — PostgreSQL-миксин для `TeacherAgentStore`."""

from __future__ import annotations

import hmac
import secrets
from typing import Any
import uuid

from .. import fast_json as json

from .store_common import (
    _compute_draft_hash,
    _dump_json,
    _parse_json,
    _utc_iso,
)


class _StorePublishingMixin:
    @staticmethod
    def _row_to_draft(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "kind": row["kind"],
            "courseId": row["course_id"],
            "groupName": row["group_name"],
            "title": row["title"],
            "contentMd": row["content_md"],
            "plan": _parse_json(row["plan_json"], []),
            "criteria": _parse_json(row["criteria_json"], []),
            "proposals": _parse_json(row["proposals_json"], []),
            "sources": _parse_json(row["sources_json"], []),
            "deadline": row["deadline"],
            "version": int(row["version"]),
            "contentHash": row["content_hash"],
            "previewToken": row["preview_token"],
            "previewVersion": row["preview_version"],
            "status": row["status"],
            "ownerId": row["owner_id"],
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    @staticmethod
    def _row_to_publication(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "draftId": row["draft_id"],
            "draftVersion": int(row["draft_version"]),
            "idempotencyKey": row["idempotency_key"],
            "kind": row["kind"],
            "courseId": row["course_id"],
            "groupName": row["group_name"],
            "title": row["title"],
            "contentMd": row["content_md"],
            "deadline": row["deadline"],
            "status": row["status"],
            "ownerId": row["owner_id"],
            "publishedAt": row["published_at"],
        }

    def get_draft(self, draft_id: str) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM ta_drafts WHERE id = %s", (draft_id,)).fetchone()
            return self._row_to_draft(row) if row else None

    def list_drafts(self, course_id: str | None = None, owner_id: str | None = None) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if course_id:
            clauses.append("course_id = %s")
            params.append(course_id)
        if owner_id:
            clauses.append("owner_id = %s")
            params.append(owner_id)
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with self.connection() as conn:
            rows = conn.execute(
                f"SELECT * FROM ta_drafts {where_sql} ORDER BY updated_at DESC, id DESC",
                params,
            ).fetchall()
            return [self._row_to_draft(r) for r in rows]

    def create_draft(
        self,
        *,
        kind: str,
        course_id: str,
        group_name: str,
        title: str,
        content_md: str,
        plan: list[dict[str, Any]] = (),
        criteria: list[dict[str, Any]] = (),
        proposals: list[str] = (),
        sources: list[dict[str, Any]] = (),
        deadline: str | None = None,
        owner_id: str = "demo-teacher",
        draft_id: str | None = None,
    ) -> dict[str, Any]:
        with self.transaction() as conn:
            self.check_course_access(owner_id, course_id)
            did = (draft_id or f"drf-{uuid.uuid4().hex[:8]}").strip()
            plan_list = list(plan)
            crit_list = list(criteria)
            clean_deadline = deadline.strip() if isinstance(deadline, str) and deadline.strip() else None
            chash = _compute_draft_hash(
                kind=kind,
                course_id=course_id,
                group_name=group_name.strip(),
                title=title.strip(),
                content_md=content_md,
                plan=plan_list,
                criteria=crit_list,
                deadline=clean_deadline,
            )
            now = _utc_iso()
            conn.execute(
                """
                INSERT INTO ta_drafts (
                    id, kind, course_id, group_name, title, content_md, plan_json,
                    criteria_json, proposals_json, sources_json, deadline, version,
                    content_hash, preview_token, preview_version, status, owner_id, created_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 1, %s, NULL, NULL, 'draft', %s, %s, %s)
                """,
                (
                    did,
                    kind,
                    course_id,
                    group_name.strip(),
                    title.strip(),
                    content_md,
                    _dump_json(plan_list),
                    _dump_json(crit_list),
                    _dump_json(list(proposals)),
                    _dump_json(list(sources)),
                    clean_deadline,
                    chash,
                    owner_id,
                    now,
                    now,
                ),
            )
            created = self.get_draft(did)
            assert created is not None
            return created

    def update_draft(
        self,
        draft_id: str,
        *,
        owner_id: str,
        title: str | None = None,
        content_md: str | None = None,
        group_name: str | None = None,
        plan: list[dict[str, Any]] | None = None,
        criteria: list[dict[str, Any]] | None = None,
        deadline: str | None = None,
        clear_deadline: bool = False,
    ) -> dict[str, Any]:
        with self.transaction() as conn:
            cur = self.get_draft(draft_id)
            if not cur:
                raise LookupError(f"Черновик «{draft_id}» не найден.")
            self.check_course_access(owner_id, cur["courseId"])

            new_title = cur["title"] if title is None else title.strip()
            new_content = cur["contentMd"] if content_md is None else content_md
            new_group = cur["groupName"] if group_name is None else group_name.strip()
            new_plan = cur["plan"] if plan is None else list(plan)
            new_criteria = cur["criteria"] if criteria is None else list(criteria)
            if clear_deadline:
                new_deadline = None
            elif deadline is not None:
                new_deadline = deadline.strip() or None
            else:
                new_deadline = cur["deadline"]

            new_version = cur["version"] + 1
            chash = _compute_draft_hash(
                kind=cur["kind"],
                course_id=cur["courseId"],
                group_name=new_group,
                title=new_title,
                content_md=new_content,
                plan=new_plan,
                criteria=new_criteria,
                deadline=new_deadline,
            )
            now = _utc_iso()
            # Любая правка сбрасывает preview_token и preview_version (п. 2.6 ТЗ)
            conn.execute(
                """
                UPDATE ta_drafts
                SET title = %s, content_md = %s, group_name = %s, plan_json = %s,
                    criteria_json = %s, deadline = %s, version = %s, content_hash = %s,
                    preview_token = NULL, preview_version = NULL, status = 'draft', updated_at = %s
                WHERE id = %s
                """,
                (
                    new_title,
                    new_content,
                    new_group,
                    _dump_json(new_plan),
                    _dump_json(new_criteria),
                    new_deadline,
                    new_version,
                    chash,
                    now,
                    draft_id,
                ),
            )
            updated = self.get_draft(draft_id)
            assert updated is not None
            return updated

    def prepare_preview(self, draft_id: str, owner_id: str) -> dict[str, Any]:
        with self.transaction() as conn:
            cur = self.get_draft(draft_id)
            if not cur:
                raise LookupError(f"Черновик «{draft_id}» не найден.")
            course = self.check_course_access(owner_id, cur["courseId"])
            if cur["kind"] == "homework" and not (cur["deadline"] or "").strip():
                raise ValueError("Не указан дедлайн домашнего задания. Задайте срок перед предпросмотром публикации.")
            token = secrets.token_urlsafe(16)
            now = _utc_iso()
            conn.execute(
                """
                UPDATE ta_drafts
                SET preview_token = %s, preview_version = %s, status = 'previewed', updated_at = %s
                WHERE id = %s
                """,
                (token, cur["version"], now, draft_id),
            )
            return {
                "draftId": draft_id,
                "kind": cur["kind"],
                "courseId": cur["courseId"],
                "courseTitle": course["title"],
                "groupName": cur["groupName"],
                "title": cur["title"],
                "contentMd": cur["contentMd"],
                "deadline": cur["deadline"],
                "version": cur["version"],
                "previewToken": token,
            }

    def cancel_preview(self, draft_id: str, owner_id: str) -> dict[str, Any]:
        with self.transaction() as conn:
            cur = self.get_draft(draft_id)
            if not cur:
                raise LookupError(f"Черновик «{draft_id}» не найден.")
            self.check_course_access(owner_id, cur["courseId"])
            now = _utc_iso()
            conn.execute(
                """
                UPDATE ta_drafts
                SET preview_token = NULL, preview_version = NULL, status = 'draft', updated_at = %s
                WHERE id = %s
                """,
                (now, draft_id),
            )
            updated = self.get_draft(draft_id)
            assert updated is not None
            return updated

    def confirm_publish(
        self,
        draft_id: str,
        *,
        owner_id: str,
        preview_token: str,
        expected_version: int,
    ) -> tuple[dict[str, Any], bool]:
        """Публикует черновик после подтверждения. Возвращает (публикация, was_duplicate)."""
        with self.transaction() as conn:
            cur = self.get_draft(draft_id)
            if not cur:
                raise LookupError(f"Черновик «{draft_id}» не найден.")
            self.check_course_access(owner_id, cur["courseId"])

            idem_key = f"{draft_id}:{int(expected_version)}"
            existing_row = conn.execute(
                "SELECT * FROM ta_publications WHERE idempotency_key = %s",
                (idem_key,),
            ).fetchone()
            if (
                existing_row is not None
                and cur["version"] == int(expected_version)
                and cur["previewToken"]
                and hmac.compare_digest(cur["previewToken"], preview_token or "")
            ):
                return self._row_to_publication(existing_row), True

            if not cur["previewToken"] or cur["previewVersion"] != int(expected_version):
                raise ValueError(
                    "Предпросмотр неактуален или отменён. Откройте предпросмотр актуальной версии и подтвердите публикацию заново."
                )
            if cur["version"] != int(expected_version):
                raise ValueError(
                    "Версия черновика изменилась после предпросмотра. Проверьте актуальную версию перед публикацией."
                )
            if not hmac.compare_digest(cur["previewToken"], preview_token or ""):
                raise ValueError("Недействительный токен подтверждения. Проверьте актуальную версию перед публикацией.")
            if cur["kind"] == "homework" and not (cur["deadline"] or "").strip():
                raise ValueError("Не указан дедлайн домашнего задания.")

            pub_id = f"pub-{uuid.uuid4().hex[:8]}"
            now = _utc_iso()
            conn.execute(
                """
                INSERT INTO ta_publications (
                    id, draft_id, draft_version, idempotency_key, kind, course_id,
                    group_name, title, content_md, deadline, status, owner_id, published_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'published', %s, %s)
                """,
                (
                    pub_id,
                    draft_id,
                    int(expected_version),
                    idem_key,
                    cur["kind"],
                    cur["courseId"],
                    cur["groupName"],
                    cur["title"],
                    cur["contentMd"],
                    cur["deadline"],
                    owner_id,
                    now,
                ),
            )
            conn.execute(
                "UPDATE ta_drafts SET status = 'published', updated_at = %s WHERE id = %s",
                (now, draft_id),
            )

            kind_label = "Домашнее задание" if cur["kind"] == "homework" else "Объявление"
            deadline_line = f"\nСрок сдачи: {cur['deadline']}" if cur["deadline"] else ""
            chat_body = f"[{kind_label}] {cur['title']}{deadline_line}\n\n{cur['contentMd']}"
            self._insert_group_message_locked(
                course_id=cur["courseId"],
                group_name=cur["groupName"],
                sender_role="teacher",
                sender_name="Преподаватель (демо)",
                body=chat_body,
                publication_id=pub_id,
                conn=conn,
            )
            pub_row = conn.execute("SELECT * FROM ta_publications WHERE id = %s", (pub_id,)).fetchone()
            assert pub_row is not None
            return self._row_to_publication(pub_row), False

    def record_course_topic_publication(
        self,
        *,
        owner_id: str,
        course_id: str,
        group_name: str,
        topic_id: str,
        title: str,
        content_md: str,
        deadline: str | None = None,
    ) -> tuple[dict[str, Any], bool]:
        """Создаёт одну идемпотентную запись о публикации темы/задания курса и возвращает (publication, was_duplicate)."""
        clean_cid = str(course_id or "").strip()
        clean_tid = str(topic_id or "").strip() or "topic"
        clean_grp = str(group_name or "").strip()
        idem_key = f"course_topic:{clean_cid}:{clean_tid}:{clean_grp or 'all'}"
        with self.transaction() as conn:
            existing = conn.execute(
                "SELECT * FROM ta_publications WHERE idempotency_key = %s",
                (idem_key,),
            ).fetchone()
            if existing is not None:
                return self._row_to_publication(existing), True

            pub_id = f"pub-{uuid.uuid4().hex[:8]}"
            now = _utc_iso()
            dl = str(deadline or "").strip() or None
            eff_title = str(title or "Задание курса").strip() or "Задание курса"
            eff_body = str(content_md or eff_title).strip() or eff_title
            conn.execute(
                """
                INSERT INTO ta_publications (
                    id, draft_id, draft_version, idempotency_key, kind, course_id,
                    group_name, title, content_md, deadline, status, owner_id, published_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'published', %s, %s)
                """,
                (
                    pub_id,
                    f"course-topic:{clean_tid}",
                    1,
                    idem_key,
                    "homework",
                    clean_cid,
                    clean_grp or "Общий поток",
                    eff_title,
                    eff_body,
                    dl,
                    owner_id,
                    now,
                ),
            )
            if clean_grp:
                dl_line = f"\nСрок сдачи: {dl}" if dl else ""
                chat_body = f"[Задание] {eff_title}{dl_line}\n\n{eff_body[:800]}"
                self._insert_group_message_locked(
                    course_id=clean_cid,
                    group_name=clean_grp,
                    sender_role="teacher",
                    sender_name="Преподаватель (демо)",
                    body=chat_body,
                    publication_id=pub_id,
                    conn=conn,
                )
            pub_row = conn.execute("SELECT * FROM ta_publications WHERE id = %s", (pub_id,)).fetchone()
            assert pub_row is not None
            return self._row_to_publication(pub_row), False

    def register_chat_publish_preview(
        self,
        *,
        owner_id: str,
        session_id: str,
        preview_key: str,
        title: str = "",
        content_md: str = "",
        deadline: str = "",
    ) -> dict[str, Any]:
        """Регистрирует или обновляет версионированный предпросмотр публикации в чате (с токеном)."""
        clean_key = str(preview_key or "").strip()
        clean_title = str(title or "").strip()
        clean_md = str(content_md or "").strip()
        clean_dl = str(deadline or "").strip()
        now = _utc_iso()
        with self.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM ta_publish_previews WHERE preview_key = %s",
                (clean_key,),
            ).fetchone()
            if row is None:
                tok = f"ptok-{secrets.token_hex(8)}"
                conn.execute(
                    """
                    INSERT INTO ta_publish_previews (
                        preview_key, owner_id, session_id, version, active_token,
                        status, title, content_md, deadline, updated_at
                    ) VALUES (%s, %s, %s, 1, %s, 'previewed', %s, %s, %s, %s)
                    """,
                    (clean_key, owner_id, session_id, tok, clean_title, clean_md, clean_dl, now),
                )
                return {
                    "previewKey": clean_key,
                    "version": 1,
                    "previewToken": tok,
                    "status": "previewed",
                    "title": clean_title,
                    "contentMd": clean_md,
                    "deadline": clean_dl,
                }
            cur_ver = int(row["version"] or 1)
            cur_status = str(row["status"] or "previewed")
            cur_tok = str(row["active_token"] or "")
            eff_title = clean_title or str(row["title"] or "")
            eff_md = clean_md or str(row["content_md"] or "")
            eff_dl = clean_dl or str(row["deadline"] or "")
            changed = (
                cur_status == "cancelled"
                or not cur_tok
                or (eff_title != str(row["title"] or ""))
                or (eff_md != str(row["content_md"] or ""))
                or (eff_dl != str(row["deadline"] or ""))
            )
            if changed:
                next_ver = cur_ver + 1
                next_tok = f"ptok-{secrets.token_hex(8)}"
                conn.execute(
                    """
                    UPDATE ta_publish_previews
                    SET version = %s, active_token = %s, status = 'previewed',
                        title = %s, content_md = %s, deadline = %s, published_result_json = '', updated_at = %s
                    WHERE preview_key = %s
                    """,
                    (next_ver, next_tok, eff_title, eff_md, eff_dl, now, clean_key),
                )
                return {
                    "previewKey": clean_key,
                    "version": next_ver,
                    "previewToken": next_tok,
                    "status": "previewed",
                    "title": eff_title,
                    "contentMd": eff_md,
                    "deadline": eff_dl,
                }
            return {
                "previewKey": clean_key,
                "version": cur_ver,
                "previewToken": cur_tok,
                "status": cur_status,
                "title": eff_title,
                "contentMd": eff_md,
                "deadline": eff_dl,
            }

    def cancel_chat_publish_preview(
        self,
        *,
        owner_id: str,
        preview_key: str,
    ) -> dict[str, Any]:
        """Отменяет текущий предпросмотр публикации в чате и сбрасывает активный токен."""
        clean_key = str(preview_key or "").strip()
        now = _utc_iso()
        with self.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM ta_publish_previews WHERE preview_key = %s AND owner_id = %s",
                (clean_key, owner_id),
            ).fetchone()
            if row is None:
                return {"previewKey": clean_key, "version": 1, "status": "cancelled"}
            conn.execute(
                "UPDATE ta_publish_previews SET status = 'cancelled', active_token = '', updated_at = %s WHERE preview_key = %s",
                (now, clean_key),
            )
            return {
                "previewKey": clean_key,
                "version": int(row["version"] or 1),
                "status": "cancelled",
            }

    def revise_chat_publish_preview(
        self,
        *,
        owner_id: str,
        preview_key: str,
        title: str | None = None,
        content_md: str | None = None,
        deadline: str | None = None,
    ) -> dict[str, Any]:
        """Обновляет текст или срок в карточке публикации, повышает версию и выдаёт новый токен."""
        clean_key = str(preview_key or "").strip()
        now = _utc_iso()
        with self.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM ta_publish_previews WHERE preview_key = %s AND owner_id = %s",
                (clean_key, owner_id),
            ).fetchone()
            next_tok = f"ptok-{secrets.token_hex(8)}"
            if row is None:
                eff_title = str(title or "").strip()
                eff_md = str(content_md or "").strip()
                eff_dl = str(deadline or "").strip()
                conn.execute(
                    """
                    INSERT INTO ta_publish_previews (
                        preview_key, owner_id, session_id, version, active_token,
                        status, title, content_md, deadline, updated_at
                    ) VALUES (%s, %s, '', 1, %s, 'previewed', %s, %s, %s, %s)
                    """,
                    (clean_key, owner_id, next_tok, eff_title, eff_md, eff_dl, now),
                )
                return {
                    "previewKey": clean_key,
                    "version": 1,
                    "previewToken": next_tok,
                    "status": "previewed",
                    "title": eff_title,
                    "contentMd": eff_md,
                    "deadline": eff_dl,
                }
            next_ver = int(row["version"] or 1) + 1
            eff_title = str(title).strip() if title is not None and str(title).strip() else str(row["title"] or "")
            eff_md = str(content_md).strip() if content_md is not None and str(content_md).strip() else str(row["content_md"] or "")
            eff_dl = str(deadline).strip() if deadline is not None else str(row["deadline"] or "")
            conn.execute(
                """
                UPDATE ta_publish_previews
                SET version = %s, active_token = %s, status = 'previewed',
                    title = %s, content_md = %s, deadline = %s, published_result_json = '', updated_at = %s
                WHERE preview_key = %s
                """,
                (next_ver, next_tok, eff_title, eff_md, eff_dl, now, clean_key),
            )
            return {
                "previewKey": clean_key,
                "version": next_ver,
                "previewToken": next_tok,
                "status": "previewed",
                "title": eff_title,
                "contentMd": eff_md,
                "deadline": eff_dl,
            }

    def validate_chat_publish_preview(
        self,
        *,
        owner_id: str,
        preview_key: str,
        preview_token: str = "",
        expected_version: int | None = None,
    ) -> tuple[bool, str, dict[str, Any] | None]:
        """Проверяет актуальность токена и версии предпросмотра перед публикацией."""
        clean_key = str(preview_key or "").strip()
        if not clean_key:
            return True, "", None
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM ta_publish_previews WHERE preview_key = %s AND owner_id = %s",
                (clean_key, owner_id),
            ).fetchone()
        if row is None:
            return True, "", None
        cur_ver = int(row["version"] or 1)
        cur_tok = str(row["active_token"] or "")
        cur_status = str(row["status"] or "previewed")
        info = {
            "previewKey": clean_key,
            "version": cur_ver,
            "status": cur_status,
            "title": str(row["title"] or ""),
            "contentMd": str(row["content_md"] or ""),
            "deadline": str(row["deadline"] or ""),
            "publishedResult": _parse_json(row["published_result_json"], None) if "published_result_json" in row.keys() else None,
        }
        if cur_status == "cancelled":
            return (
                False,
                f"Предпросмотр версии v{cur_ver} был отменён. Проверьте актуальную версию и обновите предпросмотр перед публикацией.",
                info,
            )
        if preview_token and cur_tok and preview_token != cur_tok:
            return (
                False,
                f"Передано устаревшее подтверждение (актуальна версия v{cur_ver}). Проверьте актуальную версию перед публикацией.",
                info,
            )
        if expected_version is not None and int(expected_version) != cur_ver:
            return (
                False,
                f"Версия предпросмотра изменилась (отправлена v{expected_version}, актуальна v{cur_ver}). Проверьте актуальную версию перед публикацией.",
                info,
            )
        return True, "", info

    def mark_chat_publish_preview_published(
        self,
        *,
        owner_id: str,
        preview_key: str,
        preview_token: str = "",
        published_result: dict[str, Any] | None = None,
    ) -> None:
        """Фиксирует публикацию для актуального предпросмотра (допускает идемпотентный повторный клик)."""
        clean_key = str(preview_key or "").strip()
        if not clean_key:
            return
        res_raw = json.dumps(published_result, ensure_ascii=False) if isinstance(published_result, dict) else ""
        with self.transaction() as conn:
            conn.execute(
                """
                UPDATE ta_publish_previews
                SET status = 'published',
                    active_token = CASE WHEN %s::text != '' THEN %s::text ELSE active_token END,
                    published_result_json = CASE WHEN %s::text != '' THEN %s::text ELSE published_result_json END,
                    updated_at = %s
                WHERE preview_key = %s AND owner_id = %s
                """,
                (str(preview_token or ""), str(preview_token or ""), res_raw, res_raw, _utc_iso(), clean_key, owner_id),
            )

    def list_publications(
        self,
        *,
        course_id: str | None = None,
        group_name: str | None = None,
        owner_id: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if owner_id is not None:
            clauses.append("owner_id = %s")
            params.append(owner_id)
        if course_id:
            clauses.append("course_id = %s")
            params.append(course_id)
        if group_name:
            clauses.append("group_name = %s")
            params.append(group_name)
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with self.connection() as conn:
            rows = conn.execute(
                f"SELECT * FROM ta_publications {where_sql} ORDER BY published_at DESC, id DESC",
                params,
            ).fetchall()
            return [self._row_to_publication(r) for r in rows]

    # ── Чат группы со студентами ─────────────────────────────────────────────────

    @staticmethod
    def _row_to_message(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "courseId": row["course_id"],
            "groupName": row["group_name"],
            "senderRole": row["sender_role"],
            "senderName": row["sender_name"],
            "body": row["body"],
            "publicationId": row["publication_id"],
            "createdAt": row["created_at"],
        }

    def _insert_group_message_locked(
        self,
        *,
        course_id: str,
        group_name: str,
        sender_role: str,
        sender_name: str,
        body: str,
        publication_id: str | None = None,
        conn: Any | None = None,
    ) -> dict[str, Any]:
        if conn is None:
            with self.transaction() as c:
                return self._insert_group_message_locked(
                    course_id=course_id,
                    group_name=group_name,
                    sender_role=sender_role,
                    sender_name=sender_name,
                    body=body,
                    publication_id=publication_id,
                    conn=c,
                )
        mid = f"msg-{uuid.uuid4().hex[:8]}"
        now = _utc_iso()
        conn.execute(
            """
            INSERT INTO ta_group_messages (
                id, course_id, group_name, sender_role, sender_name, body, publication_id, created_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (mid, course_id, group_name.strip(), sender_role, sender_name.strip(), body, publication_id, now),
        )
        row = conn.execute("SELECT * FROM ta_group_messages WHERE id = %s", (mid,)).fetchone()
        assert row is not None
        return self._row_to_message(row)

    def post_group_message(
        self,
        *,
        course_id: str,
        group_name: str,
        sender_role: str,
        sender_name: str,
        body: str,
        publication_id: str | None = None,
    ) -> dict[str, Any]:
        clean_body = str(body or "").strip()
        if not clean_body:
            raise ValueError("Текст сообщения не может быть пустым.")
        with self.transaction() as conn:
            return self._insert_group_message_locked(
                course_id=course_id,
                group_name=group_name,
                sender_role=sender_role,
                sender_name=sender_name,
                body=clean_body,
                publication_id=publication_id,
                conn=conn,
            )

    def list_group_messages(
        self,
        *,
        course_id: str | None = None,
        group_name: str | None = None,
        owner_id: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if owner_id is not None:
            clauses.append("c.owner_id = %s")
            params.append(owner_id)
        if course_id:
            clauses.append("m.course_id = %s")
            params.append(course_id)
        if group_name:
            clauses.append("m.group_name = %s")
            params.append(group_name)
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with self.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT m.*
                FROM ta_group_messages m
                JOIN ta_courses c ON c.id = m.course_id
                {where_sql}
                ORDER BY m.created_at ASC, m.id ASC
                """,
                params,
            ).fetchall()
            return [self._row_to_message(r) for r in rows]
