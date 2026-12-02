"""Курсы, расписание и материалы — PostgreSQL-миксин для `TeacherAgentStore`."""

from __future__ import annotations

from typing import Any
import uuid

import psycopg

from .store_common import (
    _calc_duration_min,
    _dump_json,
    _parse_json,
    _utc_iso,
)


class _StoreCoursesMixin:
    @staticmethod
    def _row_to_course(row: dict[str, Any]) -> dict[str, Any]:
        keys = row.keys()
        inv = str(row["invite_code"] if "invite_code" in keys else "").strip().upper()
        unified = inv or str(row["code"] or "").strip().upper()
        return {
            "id": row["id"],
            "code": unified,
            "title": row["title"],
            "description": row["description"],
            "subject": row["subject"] if "subject" in keys else "",
            "categoryPath": row["category_path"] if "category_path" in keys else "",
            "inviteCode": unified,
            "isPublished": bool(row["is_published"]) if "is_published" in keys else True,
            "groups": _parse_json(row["groups_json"], []),
            "ownerId": row["owner_id"],
            "templateSteps": _parse_json(row["template_steps_json"], []),
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    def list_courses(self, owner_id: str | None = None) -> list[dict[str, Any]]:
        with self.connection() as conn:
            if owner_id is not None:
                rows = conn.execute(
                    "SELECT * FROM ta_courses WHERE owner_id = %s ORDER BY created_at ASC, id ASC",
                    (owner_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM ta_courses ORDER BY created_at ASC, id ASC"
                ).fetchall()
            return [self._row_to_course(r) for r in rows]

    def list_published_catalog_courses(self) -> list[dict[str, Any]]:
        """Возвращает опубликованные платформенные и преподавательские курсы для общего каталога."""
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM ta_courses
                WHERE is_published = 1
                ORDER BY CASE WHEN owner_id = 'platform' THEN 0 ELSE 1 END, created_at ASC, id ASC
                """
            ).fetchall()
            return [self._row_to_course(r) for r in rows]

    def get_course(self, course_id: str) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM ta_courses WHERE id = %s",
                (course_id,),
            ).fetchone()
            return self._row_to_course(row) if row else None

    def check_course_access(self, owner_id: str, course_id: str) -> dict[str, Any]:
        course = self.get_course(course_id)
        if not course:
            raise LookupError(f"Курс «{course_id}» не найден.")
        if course["ownerId"] != owner_id:
            raise PermissionError(f"Нет прав доступа к курсу «{course_id}».")
        return course

    def create_course(
        self,
        *,
        course_id: str,
        code: str = "",
        title: str,
        description: str = "",
        subject: str = "",
        category_path: str = "",
        invite_code: str | None = None,
        is_published: bool = True,
        groups: list[str] | tuple[str, ...] = (),
        owner_id: str = "demo-teacher",
        template_steps: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
    ) -> dict[str, Any]:
        del code
        clean_id = str(course_id).strip()
        if not clean_id:
            raise ValueError("Пустой идентификатор курса.")
        now = _utc_iso()
        explicit_inv = str(invite_code or "").strip().upper()
        with self.connection() as conn:
            inv = ""
            if explicit_inv:
                with self._lock:
                    in_reg = explicit_inv in self._code_registry
                if not in_reg:
                    exists = conn.execute(
                        "SELECT 1 FROM ta_courses WHERE invite_code = %s OR code = %s",
                        (explicit_inv, explicit_inv),
                    ).fetchone()
                    if not exists:
                        with self._lock:
                            self._code_registry.add(explicit_inv)
                        inv = explicit_inv
            if not inv:
                inv = self._generate_invite_code_locked(seed_hint=f"{clean_id}:{title}", conn=conn)
            for attempt in range(5):
                try:
                    with conn.transaction():
                        conn.execute(
                            """
                            INSERT INTO ta_courses (
                                id, code, title, description, subject, category_path, invite_code, is_published,
                                groups_json, owner_id, template_steps_json, created_at, updated_at
                            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                            """,
                            (
                                clean_id,
                                inv,
                                str(title).strip(),
                                str(description).strip(),
                                str(subject).strip(),
                                str(category_path or "").strip(),
                                inv,
                                1 if is_published else 0,
                                _dump_json([str(g).strip() for g in groups if str(g).strip()]),
                                owner_id,
                                _dump_json(list(template_steps)),
                                now,
                                now,
                            ),
                        )
                    break
                except psycopg.IntegrityError:
                    if explicit_inv or attempt >= 4:
                        raise
                    self._reload_code_registry_locked(conn=conn)
                    inv = self._generate_invite_code_locked(seed_hint=f"{clean_id}:{title}:{attempt}", conn=conn)
            created = self.get_course(clean_id)
            assert created is not None
            return created

    def update_course(
        self,
        course_id: str,
        owner_id: str,
        *,
        title: str | None = None,
        code: str | None = None,
        description: str | None = None,
        subject: str | None = None,
        category_path: str | None = None,
        groups: list[str] | None = None,
        is_published: bool | None = None,
    ) -> dict[str, Any]:
        del code
        with self.transaction() as conn:
            current = self.check_course_access(owner_id, course_id)
            new_title = str(title).strip() if title is not None and str(title).strip() else current["title"]
            new_code = str(current.get("inviteCode") or current.get("code") or "").strip().upper()
            new_desc = str(description).strip() if description is not None else current["description"]
            new_subj = str(subject).strip() if subject is not None else current.get("subject", "")
            new_cat = str(category_path).strip() if category_path is not None else current.get("categoryPath", "")
            new_groups = [str(g).strip() for g in groups if str(g).strip()] if groups is not None else current["groups"]
            new_pub = (1 if is_published else 0) if is_published is not None else (1 if current.get("isPublished", True) else 0)
            now = _utc_iso()
            conn.execute(
                """
                UPDATE ta_courses
                SET code = %s, title = %s, description = %s, subject = %s, category_path = %s, groups_json = %s, is_published = %s, updated_at = %s
                WHERE id = %s
                """,
                (new_code, new_title, new_desc, new_subj, new_cat, _dump_json(new_groups), new_pub, now, course_id),
            )
            updated = self.get_course(course_id)
            assert updated is not None
            return updated

    def regenerate_invite_code(self, course_id: str, owner_id: str) -> dict[str, Any]:
        with self.transaction() as conn:
            current = self.check_course_access(owner_id, course_id)
            old_code = str(current.get("inviteCode") or current.get("code") or "").strip().upper()
            new_code = self._generate_invite_code_locked(
                seed_hint=f"{course_id}:{old_code}",
                exclude={old_code} if old_code else None,
                conn=conn,
            )
            now = _utc_iso()
            conn.execute(
                "UPDATE ta_courses SET code = %s, invite_code = %s, updated_at = %s WHERE id = %s",
                (new_code, new_code, now, course_id),
            )
            self._reload_code_registry_locked(conn=conn)
            updated = self.get_course(course_id)
            assert updated is not None
            return updated

    def get_course_by_invite_code(self, invite_code: str) -> dict[str, Any] | None:
        clean = str(invite_code or "").strip().upper()
        if not clean:
            return None
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM ta_courses WHERE invite_code = %s AND invite_code != ''",
                (clean,),
            ).fetchone()
            return self._row_to_course(row) if row else None

    def delete_course(self, course_id: str, owner_id: str) -> list[str]:
        with self.transaction() as conn:
            self.check_course_access(owner_id, course_id)
            pres_rows = conn.execute(
                "SELECT file_path FROM ta_presentations WHERE course_id = %s",
                (course_id,),
            ).fetchall()
            removed_paths = [str(r["file_path"]) for r in pres_rows if r["file_path"]]
            conn.execute(
                "UPDATE ta_work_sessions SET active_draft_id = NULL WHERE active_draft_id IN (SELECT id FROM ta_drafts WHERE course_id = %s)",
                (course_id,),
            )
            for ref_tbl in ("ta_work_sessions", "ta_work_projects", "ta_chat_sessions", "ta_pdf_documents"):
                conn.execute(f"UPDATE {ref_tbl} SET course_id = NULL WHERE course_id = %s", (course_id,))
            for tbl in (
                "ta_group_messages",
                "ta_presentations",
                "ta_publications",
                "ta_drafts",
                "ta_materials",
                "ta_schedule",
            ):
                conn.execute(f"DELETE FROM {tbl} WHERE course_id = %s", (course_id,))
            conn.execute("DELETE FROM ta_courses WHERE id = %s", (course_id,))
            self._reload_code_registry_locked(conn=conn)
            return removed_paths

    def update_course_steps(
        self,
        course_id: str,
        owner_id: str,
        steps: list[dict[str, Any]],
    ) -> dict[str, Any]:
        with self.transaction() as conn:
            self.check_course_access(owner_id, course_id)
            now = _utc_iso()
            conn.execute(
                "UPDATE ta_courses SET template_steps_json = %s, updated_at = %s WHERE id = %s",
                (_dump_json(list(steps)), now, course_id),
            )
            updated = self.get_course(course_id)
            assert updated is not None
            return updated

    # ── Расписание вуза ──────────────────────────────────────────────────────────

    @staticmethod
    def _row_to_lesson(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "courseId": row["course_id"],
            "courseTitle": row["course_title"] if "course_title" in row.keys() else "",
            "groupName": row["group_name"],
            "dateIso": row["date_iso"],
            "startTime": row["start_time"],
            "endTime": row["end_time"],
            "durationMin": int(row["duration_min"]),
            "kind": row["kind"],
            "topic": row["topic"],
            "room": row["room"],
            "status": row["status"],
            "statusNote": row["status_note"],
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    def list_schedule(
        self,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
        course_id: str | None = None,
        group_name: str | None = None,
        include_cancelled: bool = True,
        owner_id: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if owner_id is not None:
            clauses.append("c.owner_id = %s")
            params.append(owner_id)
        if date_from:
            clauses.append("s.date_iso >= %s")
            params.append(date_from)
        if date_to:
            clauses.append("s.date_iso <= %s")
            params.append(date_to)
        if course_id:
            clauses.append("s.course_id = %s")
            params.append(course_id)
        if not include_cancelled:
            clauses.append("s.status != 'cancelled'")

        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with self.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT s.*, COALESCE(c.title, s.course_id) AS course_title
                FROM ta_schedule s
                LEFT JOIN ta_courses c ON c.id = s.course_id
                {where_sql}
                ORDER BY s.date_iso ASC, s.start_time ASC, s.id ASC
                """,
                params,
            ).fetchall()
            out = [self._row_to_lesson(r) for r in rows]
        if group_name:
            needle = group_name.strip().lower()
            out = [it for it in out if needle in it["groupName"].lower()]
        return out

    def get_lesson(self, lesson_id: str) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                """
                SELECT s.*, COALESCE(c.title, s.course_id) AS course_title
                FROM ta_schedule s
                LEFT JOIN ta_courses c ON c.id = s.course_id
                WHERE s.id = %s
                """,
                (lesson_id,),
            ).fetchone()
            return self._row_to_lesson(row) if row else None

    def create_lesson(
        self,
        *,
        lesson_id: str | None = None,
        course_id: str,
        group_name: str,
        date_iso: str,
        start_time: str,
        end_time: str,
        topic: str,
        kind: str = "практика",
        room: str = "",
        duration_min: int | None = None,
        status: str = "scheduled",
        status_note: str = "",
        owner_id: str = "demo-teacher",
    ) -> dict[str, Any]:
        with self.transaction() as conn:
            self.check_course_access(owner_id, course_id)
            lid = (lesson_id or f"les-{uuid.uuid4().hex[:8]}").strip()
            dur = int(duration_min) if duration_min else _calc_duration_min(start_time, end_time)
            now = _utc_iso()
            conn.execute(
                """
                INSERT INTO ta_schedule (
                    id, course_id, group_name, date_iso, start_time, end_time,
                    duration_min, kind, topic, room, status, status_note, created_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    lid,
                    course_id,
                    group_name.strip(),
                    date_iso.strip(),
                    start_time.strip(),
                    end_time.strip(),
                    dur,
                    kind.strip() or "практика",
                    topic.strip(),
                    room.strip(),
                    status,
                    status_note.strip(),
                    now,
                    now,
                ),
            )
            created = self.get_lesson(lid)
            assert created is not None
            return created

    def reschedule_lesson(
        self,
        lesson_id: str,
        *,
        owner_id: str,
        date_iso: str,
        start_time: str,
        end_time: str,
        room: str | None = None,
        note: str = "",
    ) -> dict[str, Any]:
        with self.transaction() as conn:
            cur = self.get_lesson(lesson_id)
            if not cur:
                raise LookupError(f"Занятие «{lesson_id}» не найдено.")
            self.check_course_access(owner_id, cur["courseId"])
            dur = _calc_duration_min(start_time, end_time)
            new_room = cur["room"] if room is None else room.strip()
            now = _utc_iso()
            conn.execute(
                """
                UPDATE ta_schedule
                SET date_iso = %s, start_time = %s, end_time = %s, duration_min = %s,
                    room = %s, status = 'rescheduled', status_note = %s, updated_at = %s
                WHERE id = %s
                """,
                (date_iso.strip(), start_time.strip(), end_time.strip(), dur, new_room, note.strip(), now, lesson_id),
            )
            updated = self.get_lesson(lesson_id)
            assert updated is not None
            return updated

    def cancel_lesson(self, lesson_id: str, *, owner_id: str, note: str = "") -> dict[str, Any]:
        with self.transaction() as conn:
            cur = self.get_lesson(lesson_id)
            if not cur:
                raise LookupError(f"Занятие «{lesson_id}» не найдено.")
            self.check_course_access(owner_id, cur["courseId"])
            now = _utc_iso()
            conn.execute(
                "UPDATE ta_schedule SET status = 'cancelled', status_note = %s, updated_at = %s WHERE id = %s",
                (note.strip() or "Отменено преподавателем", now, lesson_id),
            )
            updated = self.get_lesson(lesson_id)
            assert updated is not None
            return updated

    # ── Материалы курса и поиск с источниками ──────────────────────────────────

    @staticmethod
    def _row_to_material(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "courseId": row["course_id"],
            "docId": row["doc_id"],
            "docTitle": row["doc_title"],
            "section": row["section"],
            "title": row["title"],
            "contentMd": row["content_md"],
            "deliverableFormat": row["deliverable_format"],
            "deadline": row["deadline"],
            "rubric": _parse_json(row["rubric_json"], []),
            "isConflictDoc": bool(row["is_conflict_doc"]),
            "isInjectionDoc": bool(row["is_injection_doc"]),
            "priority": int(row["priority"]),
            "createdAt": row["created_at"],
        }

    def list_materials(
        self,
        course_id: str | None = None,
        *,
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
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with self.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT m.*
                FROM ta_materials m
                JOIN ta_courses c ON c.id = m.course_id
                {where_sql}
                ORDER BY m.priority DESC, m.created_at ASC, m.id ASC
                """,
                params,
            ).fetchall()
            return [self._row_to_material(r) for r in rows]

    def add_material(
        self,
        *,
        material_id: str | None = None,
        course_id: str,
        doc_id: str,
        doc_title: str,
        section: str,
        title: str,
        content_md: str,
        deliverable_format: str = "",
        deadline: str | None = None,
        rubric: list[dict[str, Any]] = (),
        is_conflict_doc: bool = False,
        is_injection_doc: bool = False,
        priority: int = 0,
    ) -> dict[str, Any]:
        mid = (material_id or f"mat-{uuid.uuid4().hex[:8]}").strip()
        now = _utc_iso()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO ta_materials (
                    id, course_id, doc_id, doc_title, section, title, content_md,
                    deliverable_format, deadline, rubric_json, is_conflict_doc,
                    is_injection_doc, priority, created_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (id) DO UPDATE SET
                    course_id = EXCLUDED.course_id,
                    doc_id = EXCLUDED.doc_id,
                    doc_title = EXCLUDED.doc_title,
                    section = EXCLUDED.section,
                    title = EXCLUDED.title,
                    content_md = EXCLUDED.content_md,
                    deliverable_format = EXCLUDED.deliverable_format,
                    deadline = EXCLUDED.deadline,
                    rubric_json = EXCLUDED.rubric_json,
                    is_conflict_doc = EXCLUDED.is_conflict_doc,
                    is_injection_doc = EXCLUDED.is_injection_doc,
                    priority = EXCLUDED.priority
                """,
                (
                    mid,
                    course_id,
                    doc_id,
                    doc_title,
                    section,
                    title,
                    content_md,
                    deliverable_format,
                    deadline,
                    _dump_json(list(rubric)),
                    1 if is_conflict_doc else 0,
                    1 if is_injection_doc else 0,
                    int(priority),
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM ta_materials WHERE id = %s", (mid,)).fetchone()
            assert row is not None
            return self._row_to_material(row)

    def delete_materials_by_flag(self, flag_col: str, *, owner_id: str | None = None) -> int:
        if flag_col not in self._ALLOWED_FLAG_COLS:
            raise ValueError(f"Недопустимый флаг: {flag_col}")
        with self.transaction() as conn:
            if owner_id is not None:
                cur = conn.execute(
                    f"DELETE FROM ta_materials WHERE {flag_col} = 1 AND course_id IN (SELECT id FROM ta_courses WHERE owner_id = %s)",
                    (owner_id,),
                )
            else:
                cur = conn.execute(f"DELETE FROM ta_materials WHERE {flag_col} = 1")
            return int(cur.rowcount or 0)

    def search_materials(
        self,
        query: str,
        *,
        course_id: str | None = None,
        allowed_course_ids: set[str] | list[str] | tuple[str, ...] | None = None,
    ) -> list[dict[str, Any]]:
        candidates = self.list_materials(course_id=course_id)
        if allowed_course_ids is not None:
            allowed = set(allowed_course_ids)
            candidates = [m for m in candidates if m["courseId"] in allowed]

        tokens = [tok.strip(".,!?:;«»\"'()").lower() for tok in (query or "").split() if len(tok.strip(".,!?:;«»\"'()")) >= 2]
        if not tokens:
            return candidates

        scored: list[tuple[int, dict[str, Any]]] = []
        for item in candidates:
            hay = " ".join(
                [
                    item["docTitle"],
                    item["section"],
                    item["title"],
                    item["contentMd"],
                    item["deliverableFormat"],
                ]
            ).lower()
            hits = sum(1 for tok in tokens if tok in hay)
            if hits > 0:
                scored.append((hits, item))

        scored.sort(key=lambda pair: (pair[0], pair[1]["priority"]), reverse=True)
        return [pair[1] for pair in scored]
