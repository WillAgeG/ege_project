"""Домашние работы, логи использования и подписки — PostgreSQL-миксин для `TeacherAgentStore`."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import re
from typing import Any
import uuid

from .store_common import (
    HW_GRADE_TO_STATUS,
    VALID_HW_GRADES,
    _dump_json,
    _parse_json,
    _utc_iso,
)


class _StoreHomeworkUsageMixin:
    @staticmethod
    def _row_to_hw_submission(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": str(row["id"]),
            "ownerId": str(row["owner_id"]),
            "courseId": str(row["course_id"] or ""),
            "courseTitle": str(row["course_title"] or ""),
            "subject": str(row["subject"] or row["course_title"] or ""),
            "lessonId": str(row["lesson_id"] or ""),
            "stepId": str(row["step_id"] or ""),
            "assignmentTitle": str(row["assignment_title"] or ""),
            "assignmentPrompt": str(row["assignment_prompt"] or ""),
            "deliverableFormat": str(row["deliverable_format"] or ""),
            "deadline": row["deadline"],
            "rubric": _parse_json(row["rubric_json"], []),
            "maxScore": int(row["max_score"] or 10),
            "studentId": str(row["student_id"] or ""),
            "studentName": str(row["student_name"] or "Ученик"),
            "groupName": str(row["group_name"] or ""),
            "submissionText": str(row["submission_text"] or ""),
            "files": _parse_json(row["files_json"], []),
            "status": str(row["status"] or "pending"),
            "grade": str(row["grade"] or ""),
            "score": int(row["score"]) if row["score"] is not None else None,
            "teacherComment": str(row["teacher_comment"] or ""),
            "criteriaScores": _parse_json(row["criteria_scores_json"], []),
            "aiReview": _parse_json(row["ai_review_json"], None),
            "aiModelId": str(row["ai_model_id"] or ""),
            "aiModelLabel": str(row["ai_model_label"] or ""),
            "aiCheckedAt": row["ai_checked_at"],
            "submittedAt": str(row["submitted_at"] or ""),
            "gradedAt": row["graded_at"],
            "updatedAt": str(row["updated_at"] or ""),
        }

    def count_pending_hw_submissions(self, owner_id: str) -> int:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM ta_hw_submissions WHERE owner_id = %s AND status IN ('pending', 'needs_revision')",
                (owner_id,),
            ).fetchone()
            return int(row["cnt"]) if row else 0

    def get_hw_submissions_stats(self, owner_id: str) -> dict[str, Any]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT status, grade, score, max_score FROM ta_hw_submissions WHERE owner_id = %s",
                (owner_id,),
            ).fetchall()
            pending = sum(1 for r in rows if r["status"] == "pending")
            needs_rev = sum(1 for r in rows if r["status"] == "needs_revision")
            checked_rows = [r for r in rows if r["status"] == "checked"]
            by_grade: dict[str, int] = {}
            for r in rows:
                g = str(r["grade"] or "").strip()
                if g:
                    by_grade[g] = by_grade.get(g, 0) + 1
            scored = [
                (int(r["score"]) / max(1, int(r["max_score"] or 10))) * 100.0
                for r in checked_rows
                if r["score"] is not None
            ]
            avg_pct = round(sum(scored) / len(scored)) if scored else None
            return {
                "total": len(rows),
                "pending": pending,
                "needsRevision": needs_rev,
                "checked": len(checked_rows),
                "byGrade": by_grade,
                "avgPct": avg_pct,
            }

    def list_hw_submissions(
        self,
        owner_id: str,
        *,
        status: str | None = None,
        course_id: str | None = None,
        group_name: str | None = None,
        subject: str | None = None,
        assignment: str | None = None,
        search: str | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM ta_hw_submissions WHERE owner_id = %s ORDER BY CASE status WHEN 'pending' THEN 0 WHEN 'needs_revision' THEN 1 ELSE 2 END, submitted_at DESC",
                (owner_id,),
            ).fetchall()
            all_items = [self._row_to_hw_submission(r) for r in rows]
            stats = self.get_hw_submissions_stats(owner_id)
            filtered = all_items
            if status and status in {"pending", "needs_revision", "checked"}:
                filtered = [x for x in filtered if x["status"] == status]
            if course_id and course_id != "all":
                filtered = [x for x in filtered if x["courseId"] == course_id]
            grp = str(group_name or "").strip().lower()
            if grp and grp != "all":
                filtered = [x for x in filtered if x["groupName"].strip().lower() == grp]
            subj = str(subject or "").strip().lower()
            if subj and subj != "all":
                filtered = [
                    x
                    for x in filtered
                    if (x.get("subject") or x.get("courseTitle") or "").strip().lower() == subj
                ]
            asg = str(assignment or "").strip().lower()
            if asg and asg != "all":
                filtered = [x for x in filtered if x["assignmentTitle"].strip().lower() == asg]
            q = str(search or "").strip().lower()
            if q:
                filtered = [
                    x
                    for x in filtered
                    if q in x["studentName"].lower()
                    or q in x["assignmentTitle"].lower()
                    or q in x["courseTitle"].lower()
                    or q in str(x.get("subject") or "").lower()
                    or q in x["groupName"].lower()
                    or any(q in str(f.get("name") or "").lower() for f in (x.get("files") or []))
                ]
            return filtered, stats

    def get_hw_submission(self, submission_id: str, owner_id: str | None = None) -> dict[str, Any] | None:
        with self.connection() as conn:
            if owner_id is not None:
                row = conn.execute(
                    "SELECT * FROM ta_hw_submissions WHERE id = %s AND owner_id = %s",
                    (submission_id, owner_id),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM ta_hw_submissions WHERE id = %s",
                    (submission_id,),
                ).fetchone()
            return self._row_to_hw_submission(row) if row else None

    def create_hw_submission(
        self,
        *,
        owner_id: str,
        assignment_title: str,
        student_name: str,
        course_id: str = "",
        course_title: str = "",
        subject: str = "",
        lesson_id: str = "",
        step_id: str = "",
        assignment_prompt: str = "",
        deliverable_format: str = "Любой файл",
        deadline: str | None = None,
        rubric: list[dict[str, Any]] | None = None,
        max_score: int = 10,
        student_id: str = "",
        group_name: str = "",
        submission_text: str = "",
        files: list[dict[str, Any]] | None = None,
        status: str = "pending",
        grade: str = "",
        score: int | None = None,
        teacher_comment: str = "",
        submitted_at: str | None = None,
        submission_id: str | None = None,
    ) -> dict[str, Any]:
        with self.transaction() as conn:
            sid = submission_id or f"hwsub-{uuid.uuid4().hex[:12]}"
            now = _utc_iso()
            sub_ts = str(submitted_at or now)
            norm_grade = str(grade or "").strip().lower()
            if norm_grade not in VALID_HW_GRADES:
                norm_grade = ""
            if norm_grade:
                norm_status = HW_GRADE_TO_STATUS[norm_grade]
            else:
                norm_status = status if status in {"pending", "needs_revision", "checked"} else "pending"
                if norm_status == "needs_revision":
                    norm_grade = "revision"
            graded_ts = now if norm_status in {"checked", "needs_revision"} else None
            norm_subject = str(subject or course_title or "").strip()[:200]
            conn.execute(
                """
                INSERT INTO ta_hw_submissions(
                    id, owner_id, course_id, course_title, subject, lesson_id, step_id,
                    assignment_title, assignment_prompt, deliverable_format, deadline,
                    rubric_json, max_score, student_id, student_name, group_name,
                    submission_text, files_json, status, grade, score, teacher_comment,
                    criteria_scores_json, submitted_at, graded_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    sid,
                    owner_id,
                    str(course_id or "").strip(),
                    str(course_title or norm_subject).strip(),
                    norm_subject,
                    str(lesson_id or "").strip(),
                    str(step_id or "").strip(),
                    str(assignment_title or "Домашнее задание").strip()[:240],
                    str(assignment_prompt or "").strip()[:6000],
                    str(deliverable_format or "Любой файл").strip()[:160],
                    (str(deadline).strip()[:64] if deadline else None),
                    _dump_json(list(rubric or [])),
                    max(1, min(100, int(max_score or 10))),
                    str(student_id or "").strip(),
                    str(student_name or "Ученик").strip()[:120],
                    str(group_name or "").strip()[:80],
                    str(submission_text or "").strip()[:24000],
                    _dump_json(list(files or [])),
                    norm_status,
                    norm_grade,
                    score,
                    str(teacher_comment or "").strip()[:4000],
                    _dump_json([]),
                    sub_ts,
                    graded_ts,
                    now,
                ),
            )
            created = self.get_hw_submission(sid, owner_id=owner_id)
            assert created is not None
            return created

    def save_hw_ai_review(
        self,
        submission_id: str,
        owner_id: str,
        *,
        ai_review: dict[str, Any],
        model_id: str,
        model_label: str,
    ) -> dict[str, Any]:
        with self.transaction() as conn:
            cur = self.get_hw_submission(submission_id, owner_id=owner_id)
            if not cur:
                raise LookupError(f"Работа «{submission_id}» не найдена.")
            now = _utc_iso()
            conn.execute(
                """
                UPDATE ta_hw_submissions
                SET ai_review_json = %s, ai_model_id = %s, ai_model_label = %s, ai_checked_at = %s, updated_at = %s
                WHERE id = %s AND owner_id = %s
                """,
                (
                    _dump_json(ai_review),
                    str(model_id or "")[:64],
                    str(model_label or "")[:120],
                    now,
                    now,
                    submission_id,
                    owner_id,
                ),
            )
            updated = self.get_hw_submission(submission_id, owner_id=owner_id)
            assert updated is not None
            return updated

    def grade_hw_submission(
        self,
        submission_id: str,
        owner_id: str,
        *,
        status: str | None = None,
        grade: str | None = None,
        score: int | None = None,
        teacher_comment: str = "",
        criteria_scores: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        with self.transaction() as conn:
            cur = self.get_hw_submission(submission_id, owner_id=owner_id)
            if not cur:
                raise LookupError(f"Работа «{submission_id}» не найдена.")
            norm_grade = str(cur.get("grade") or "")
            if grade is not None:
                norm_grade = str(grade).strip().lower()
                if norm_grade not in VALID_HW_GRADES:
                    raise ValueError("Недопустимая оценка.")
                if norm_grade:
                    norm_status = HW_GRADE_TO_STATUS[norm_grade]
                else:
                    norm_status = status if status in {"pending", "needs_revision", "checked"} else "pending"
            else:
                norm_status = str(status or "checked")
                if norm_status not in {"pending", "needs_revision", "checked"}:
                    raise ValueError("Недопустимый статус проверки.")
                if norm_status == "pending":
                    norm_grade = ""
                elif norm_status == "needs_revision" and not norm_grade:
                    norm_grade = "revision"
            max_sc = max(1, int(cur.get("maxScore") or 10))
            norm_score = max(0, min(max_sc, int(score))) if score is not None else None
            now = _utc_iso()
            graded_at = now if norm_status in {"checked", "needs_revision"} else None
            conn.execute(
                """
                UPDATE ta_hw_submissions
                SET status = %s, grade = %s, score = %s, teacher_comment = %s, criteria_scores_json = %s, graded_at = %s, updated_at = %s
                WHERE id = %s AND owner_id = %s
                """,
                (
                    norm_status,
                    norm_grade,
                    norm_score,
                    str(teacher_comment or "").strip()[:4000],
                    _dump_json(list(criteria_scores or [])),
                    graded_at,
                    now,
                    submission_id,
                    owner_id,
                ),
            )
            updated = self.get_hw_submission(submission_id, owner_id=owner_id)
            assert updated is not None
            return updated

    def delete_hw_submission(self, submission_id: str, owner_id: str) -> bool:
        with self.transaction() as conn:
            cur = self.get_hw_submission(submission_id, owner_id=owner_id)
            if not cur:
                return False
            conn.execute(
                "DELETE FROM ta_hw_submissions WHERE id = %s AND owner_id = %s",
                (submission_id, owner_id),
            )
            return True

    def delete_hw_submissions_by_ids(self, owner_id: str, submission_ids: set[str]) -> int:
        if not submission_ids:
            return 0
        with self.transaction() as conn:
            placeholders = ",".join("%s" for _ in submission_ids)
            cur = conn.execute(
                f"DELETE FROM ta_hw_submissions WHERE owner_id = %s AND id IN ({placeholders})",
                (owner_id, *tuple(submission_ids)),
            )
            return int(cur.rowcount or 0)

    def list_hw_directory(self, owner_id: str, *, q: str = "") -> dict[str, Any]:
        """Собирает справочник учеников, групп, предметов/видов работ и заданий из БД преподавателя."""
        default_work_types = (
            "Производственная практика",
            "Учебная практика",
            "Преддипломная практика",
            "Курсовая работа",
            "ВКР / Дипломная работа",
            "Проектная работа",
            "Лабораторная работа",
        )
        default_assignments = (
            ("Отчёт по учебной практике", "Учебная практика"),
            ("Отчёт по производственной практике", "Производственная практика"),
            ("Дневник практики", "Производственная практика"),
            ("Курсовая работа", "Курсовая работа"),
            ("Лабораторная работа", "Лабораторная работа"),
            ("Реферат / Эссе", ""),
            ("Конспект", ""),
        )
        students_map: dict[str, dict[str, str]] = {}
        groups_map: dict[str, dict[str, str]] = {}
        subjects_map: dict[str, dict[str, str]] = {}
        assignments_map: dict[str, dict[str, str]] = {}

        def _add_student(name: str, group: str = "", subject: str = "") -> None:
            clean = str(name or "").strip()
            if not clean:
                return
            key = clean.lower()
            prev = students_map.get(key)
            if prev is None:
                students_map[key] = {
                    "name": clean,
                    "group": str(group or "").strip(),
                    "subject": str(subject or "").strip(),
                    "source": "db",
                }
            else:
                if group and not prev["group"]:
                    prev["group"] = str(group).strip()
                if subject and not prev["subject"]:
                    prev["subject"] = str(subject).strip()

        def _add_group(name: str, course_title: str = "", subject: str = "") -> None:
            clean = str(name or "").strip()
            if not clean:
                return
            key = clean.lower()
            prev = groups_map.get(key)
            if prev is None:
                groups_map[key] = {
                    "name": clean,
                    "courseTitle": str(course_title or "").strip(),
                    "subject": str(subject or "").strip(),
                }
            else:
                if course_title and not prev["courseTitle"]:
                    prev["courseTitle"] = str(course_title).strip()
                if subject and not prev["subject"]:
                    prev["subject"] = str(subject).strip()

        def _add_subject(name: str, kind: str = "subject", course_id: str = "") -> None:
            clean = str(name or "").strip()
            if not clean or clean.lower() == "без предмета":
                return
            key = clean.lower()
            prev = subjects_map.get(key)
            if prev is None:
                subjects_map[key] = {
                    "name": clean,
                    "kind": kind,
                    "courseId": str(course_id or "").strip(),
                }
            elif course_id and not prev["courseId"]:
                prev["courseId"] = str(course_id).strip()
                if kind == "course":
                    prev["kind"] = "course"

        def _add_assignment(title: str, subject: str = "", course_id: str = "") -> None:
            clean = str(title or "").strip()
            if not clean:
                return
            key = clean.lower()
            prev = assignments_map.get(key)
            if prev is None:
                assignments_map[key] = {
                    "title": clean,
                    "subject": str(subject or "").strip(),
                    "courseId": str(course_id or "").strip(),
                }
            else:
                if subject and not prev["subject"]:
                    prev["subject"] = str(subject).strip()
                if course_id and not prev["courseId"]:
                    prev["courseId"] = str(course_id).strip()

        with self.connection() as conn:
            hw_rows = conn.execute(
                """
                SELECT student_name, group_name, subject, course_title, course_id, assignment_title
                FROM ta_hw_submissions
                WHERE owner_id = %s
                ORDER BY submitted_at DESC
                """,
                (owner_id,),
            ).fetchall()
            for r in hw_rows:
                subj = str(r["subject"] or r["course_title"] or "").strip()
                cid = str(r["course_id"] or "").strip()
                grp = str(r["group_name"] or "").strip()
                _add_student(r["student_name"], grp, subj)
                _add_group(grp, str(r["course_title"] or ""), subj)
                _add_subject(subj, "subject", cid)
                _add_assignment(r["assignment_title"], subj, cid)

            course_rows = conn.execute(
                """
                SELECT id, title, subject, groups_json, template_steps_json
                FROM ta_courses
                WHERE owner_id = %s
                ORDER BY updated_at DESC
                """,
                (owner_id,),
            ).fetchall()
            course_map: dict[str, tuple[str, str]] = {}
            for c in course_rows:
                cid = str(c["id"] or "").strip()
                ctitle = str(c["title"] or "").strip()
                csubj = str(c["subject"] or "").strip() or ctitle
                course_map[cid] = (ctitle, csubj)
                _add_subject(csubj, "course", cid)
                if ctitle and ctitle.lower() != csubj.lower():
                    _add_subject(ctitle, "course", cid)
                for g in _parse_json(c["groups_json"], []):
                    _add_group(str(g), ctitle, csubj)
                for step in _parse_json(c["template_steps_json"], []):
                    if isinstance(step, dict) and str(step.get("kind") or "").lower() == "homework":
                        _add_assignment(str(step.get("title") or ""), csubj, cid)

            sched_rows = conn.execute(
                """
                SELECT s.course_id, s.group_name
                FROM ta_schedule s
                JOIN ta_courses c ON c.id = s.course_id
                WHERE c.owner_id = %s
                """,
                (owner_id,),
            ).fetchall()
            for sr in sched_rows:
                ctitle, csubj = course_map.get(str(sr["course_id"] or ""), ("", ""))
                _add_group(sr["group_name"], ctitle, csubj)

            msg_rows = conn.execute(
                """
                SELECT gm.course_id, gm.group_name, gm.sender_role, gm.sender_name
                FROM ta_group_messages gm
                JOIN ta_courses c ON c.id = gm.course_id
                WHERE c.owner_id = %s
                ORDER BY gm.created_at DESC
                """,
                (owner_id,),
            ).fetchall()
            for mr in msg_rows:
                ctitle, csubj = course_map.get(str(mr["course_id"] or ""), ("", ""))
                grp = str(mr["group_name"] or "").strip()
                _add_group(grp, ctitle, csubj)
                if str(mr["sender_role"] or "").lower() == "student":
                    _add_student(mr["sender_name"], grp, csubj)

            mat_rows = conn.execute(
                """
                SELECT m.course_id, m.title, m.deliverable_format
                FROM ta_materials m
                JOIN ta_courses c ON c.id = m.course_id
                WHERE c.owner_id = %s
                """,
                (owner_id,),
            ).fetchall()
            for mt in mat_rows:
                if str(mt["deliverable_format"] or "").strip():
                    _, csubj = course_map.get(str(mt["course_id"] or ""), ("", ""))
                    _add_assignment(mt["title"], csubj, str(mt["course_id"] or ""))

            draft_rows = conn.execute(
                """
                SELECT course_id, group_name, title, kind
                FROM ta_drafts
                WHERE owner_id = %s
                """,
                (owner_id,),
            ).fetchall()
            for dr in draft_rows:
                ctitle, csubj = course_map.get(str(dr["course_id"] or ""), ("", ""))
                _add_group(dr["group_name"], ctitle, csubj)
                if str(dr["kind"] or "").lower() in {"homework", "assignment", "task"}:
                    _add_assignment(dr["title"], csubj, str(dr["course_id"] or ""))

        for wt in default_work_types:
            _add_subject(wt, "work_type", "")
        for title, subj in default_assignments:
            _add_assignment(title, subj, "")

        students = list(students_map.values())
        groups = list(groups_map.values())
        subjects = list(subjects_map.values())
        assignments = list(assignments_map.values())

        needle = str(q or "").strip().lower()
        if needle:
            students = [
                x for x in students
                if needle in x["name"].lower() or needle in x["group"].lower() or needle in x["subject"].lower()
            ]
            groups = [
                x for x in groups
                if needle in x["name"].lower() or needle in x["courseTitle"].lower() or needle in x["subject"].lower()
            ]
            subjects = [x for x in subjects if needle in x["name"].lower()]
            assignments = [
                x for x in assignments
                if needle in x["title"].lower() or needle in x["subject"].lower()
            ]

        return {
            "students": students,
            "groups": groups,
            "subjects": subjects,
            "assignments": assignments,
        }

    # --- Учёт токенов, кэша и себестоимости DeepSeek Harness -----------------

    def record_usage_log(
        self,
        *,
        owner_id: str,
        session_id: str = "",
        request_id: str = "",
        agent_mode: str = "chat",
        provider: str = "",
        model: str = "",
        usage: dict[str, Any] | None = None,
        cost_usd: float = 0.0,
        cost_rub: float = 0.0,
        duration_ms: int = 0,
        ttft_ms: int = 0,
        status: str = "ok",
        error_code: str = "",
    ) -> dict[str, Any]:
        u = usage if isinstance(usage, dict) else {}
        inp = max(0, int(u.get("inputTokens") or u.get("input_tokens") or 0))
        cread = max(0, int(u.get("cacheReadTokens") or u.get("cache_read_tokens") or 0))
        cwrite = max(0, int(u.get("cacheWriteTokens") or u.get("cache_write_tokens") or 0))
        out = max(0, int(u.get("outputTokens") or u.get("output_tokens") or 0))
        tot = max(0, int(u.get("totalTokens") or u.get("total_tokens") or (inp + cread + cwrite + out)))
        raw_steps = u.get("steps")
        steps = max(0, int(raw_steps if raw_steps is not None else (1 if tot > 0 else 0)))
        eff_usd = float(cost_usd or 0.0)
        eff_rub = float(cost_rub or 0.0)
        if tot > 0 and model and steps > 0:
            try:
                from .dsh_events import _has_price_override, estimate_usage_cost

                price_overrides = self.get_model_prices_overrides()
                has_custom_price = _has_price_override(model, price_overrides)
                if (eff_usd <= 0.0 and eff_rub <= 0.0) or has_custom_price:
                    eff_usd, eff_rub = estimate_usage_cost(
                        model,
                        {
                            "inputTokens": inp,
                            "cacheReadTokens": cread,
                            "cacheWriteTokens": cwrite,
                            "outputTokens": out,
                        },
                        price_overrides=price_overrides,
                    )
            except Exception:
                pass
        clean_status = str(status or "ok").strip().lower()[:24] or "ok"
        clean_err = str(error_code or "").strip()[:64]
        uid = f"usg-{uuid.uuid4().hex[:10]}"
        now_iso = datetime.now(timezone.utc).isoformat()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO ta_usage_logs (
                    id, owner_id, session_id, request_id, agent_mode, provider, model,
                    steps, input_tokens, cache_read_tokens, cache_write_tokens, output_tokens,
                    total_tokens, cost_usd, cost_rub, duration_ms, ttft_ms, status, error_code, created_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    uid,
                    str(owner_id or "demo-teacher"),
                    str(session_id or "")[:80],
                    str(request_id or "")[:64],
                    str(agent_mode or "chat")[:24],
                    str(provider or "")[:48],
                    str(model or "")[:96],
                    steps,
                    inp,
                    cread,
                    cwrite,
                    out,
                    tot,
                    round(eff_usd, 6),
                    round(eff_rub, 4),
                    max(0, int(duration_ms or 0)),
                    max(0, int(ttft_ms or 0)),
                    clean_status,
                    clean_err,
                    now_iso,
                ),
            )
        return {
            "id": uid,
            "ownerId": owner_id,
            "sessionId": session_id,
            "requestId": request_id,
            "agentMode": agent_mode,
            "provider": provider,
            "model": model,
            "steps": steps,
            "inputTokens": inp,
            "cacheReadTokens": cread,
            "cacheWriteTokens": cwrite,
            "outputTokens": out,
            "totalTokens": tot,
            "costUsd": round(eff_usd, 6),
            "costRub": round(eff_rub, 4),
            "durationMs": max(0, int(duration_ms or 0)),
            "ttftMs": max(0, int(ttft_ms or 0)),
            "status": clean_status,
            "errorCode": clean_err,
            "createdAt": now_iso,
        }

    def summarize_usage(
        self,
        owner_id: str,
        *,
        window_hours: float | None = None,
    ) -> dict[str, Any]:
        sql = """
            SELECT model, COUNT(*) AS reqs,
                   COALESCE(SUM(steps), 0) AS steps,
                   COALESCE(SUM(input_tokens), 0) AS inp,
                   COALESCE(SUM(cache_read_tokens), 0) AS cread,
                   COALESCE(SUM(cache_write_tokens), 0) AS cwrite,
                   COALESCE(SUM(output_tokens), 0) AS outp,
                   COALESCE(SUM(total_tokens), 0) AS tot,
                   COALESCE(SUM(cost_usd), 0.0) AS cusd,
                   COALESCE(SUM(cost_rub), 0.0) AS crub,
                   MIN(CASE WHEN COALESCE(total_tokens, 0) > 0
                              OR COALESCE(input_tokens, 0) > 0
                              OR COALESCE(output_tokens, 0) > 0
                              OR COALESCE(cache_read_tokens, 0) > 0
                              OR COALESCE(cache_write_tokens, 0) > 0
                            THEN created_at END) AS oldest_tok_at,
                   MIN(created_at) AS oldest_any_at
            FROM ta_usage_logs
            WHERE owner_id = %s
              AND NOT (steps = 0 AND COALESCE(status, 'ok') = 'ok')
        """
        params: list[Any] = [str(owner_id or "demo-teacher")]
        if window_hours is not None and window_hours > 0:
            cutoff = (datetime.now(timezone.utc) - timedelta(hours=float(window_hours))).isoformat()
            sql += " AND created_at >= %s"
            params.append(cutoff)
        sql += " GROUP BY model ORDER BY cusd DESC, tot DESC"
        with self.connection() as conn:
            rows = conn.execute(sql, params).fetchall()

        total_reqs = 0
        total_steps = 0
        total_inp = 0
        total_cread = 0
        total_cwrite = 0
        total_out = 0
        total_tok = 0
        total_usd = 0.0
        total_rub = 0.0
        oldest_tok_dt: datetime | None = None
        oldest_any_dt: datetime | None = None
        by_model: list[dict[str, Any]] = []
        for r in rows:
            row_oldest_tok_dt: datetime | None = None
            row_oldest_any_dt: datetime | None = None
            for cand_raw, is_tok in ((r.get("oldest_tok_at"), True), (r.get("oldest_any_at"), False)):
                raw_ts = str(cand_raw or "").strip()
                if not raw_ts:
                    continue
                norm_ts = raw_ts[:-1] + "+00:00" if raw_ts.endswith("Z") else raw_ts
                try:
                    parsed_dt = datetime.fromisoformat(norm_ts)
                except ValueError:
                    continue
                dt_utc = parsed_dt.replace(tzinfo=timezone.utc) if parsed_dt.tzinfo is None else parsed_dt.astimezone(timezone.utc)
                if is_tok:
                    row_oldest_tok_dt = dt_utc
                    if oldest_tok_dt is None or dt_utc < oldest_tok_dt:
                        oldest_tok_dt = dt_utc
                else:
                    row_oldest_any_dt = dt_utc
                    if oldest_any_dt is None or dt_utc < oldest_any_dt:
                        oldest_any_dt = dt_utc

            reqs = int(r["reqs"] or 0)
            steps = int(r["steps"] or 0)
            inp = int(r["inp"] or 0)
            cread = int(r["cread"] or 0)
            cwrite = int(r["cwrite"] or 0)
            outp = int(r["outp"] or 0)
            tot = int(r["tot"] or 0)
            cusd = float(r["cusd"] or 0.0)
            crub = float(r["crub"] or 0.0)
            denom = inp + cread + cwrite
            has_row_tokens = tot > 0 or (inp + cread + cwrite + outp) > 0
            row_oldest_dt = row_oldest_tok_dt or (row_oldest_any_dt if has_row_tokens else None)
            by_model.append(
                {
                    "model": str(r["model"] or ""),
                    "requests": reqs,
                    "steps": steps,
                    "inputTokens": inp,
                    "cacheReadTokens": cread,
                    "cacheWriteTokens": cwrite,
                    "outputTokens": outp,
                    "totalTokens": tot,
                    "cacheHitPct": round((cread / denom) * 100.0, 1) if denom > 0 else 0.0,
                    "costUsd": round(cusd, 6),
                    "costRub": round(crub, 4),
                    "oldestCreatedAt": row_oldest_dt.isoformat() if row_oldest_dt is not None else None,
                }
            )
            total_reqs += reqs
            total_steps += steps
            total_inp += inp
            total_cread += cread
            total_cwrite += cwrite
            total_out += outp
            total_tok += tot
            total_usd += cusd
            total_rub += crub

        tot_denom = total_inp + total_cread + total_cwrite
        eff_oldest_dt = oldest_tok_dt or oldest_any_dt
        return {
            "requests": total_reqs,
            "steps": total_steps,
            "inputTokens": total_inp,
            "cacheReadTokens": total_cread,
            "cacheWriteTokens": total_cwrite,
            "outputTokens": total_out,
            "totalTokens": total_tok,
            "cacheHitPct": round((total_cread / tot_denom) * 100.0, 1) if tot_denom > 0 else 0.0,
            "costUsd": round(total_usd, 6),
            "costRub": round(total_rub, 4),
            "oldestCreatedAt": eff_oldest_dt.isoformat() if eff_oldest_dt is not None else None,
            "byModel": by_model,
        }

    def list_usage_logs(self, owner_id: str, *, limit: int = 30) -> list[dict[str, Any]]:
        lim = max(1, min(200, int(limit or 30)))
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT id, owner_id, session_id, request_id, agent_mode, provider, model,
                       steps, input_tokens, cache_read_tokens, cache_write_tokens, output_tokens,
                       total_tokens, cost_usd, cost_rub, duration_ms, created_at
                FROM ta_usage_logs
                WHERE owner_id = %s
                ORDER BY created_at DESC, id DESC
                LIMIT %s
                """,
                (str(owner_id or "demo-teacher"), lim),
            ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            inp = int(r["input_tokens"] or 0)
            cread = int(r["cache_read_tokens"] or 0)
            cwrite = int(r["cache_write_tokens"] or 0)
            denom = inp + cread + cwrite
            out.append(
                {
                    "id": str(r["id"]),
                    "ownerId": str(r["owner_id"]),
                    "sessionId": str(r["session_id"]),
                    "requestId": str(r["request_id"]),
                    "agentMode": str(r["agent_mode"]),
                    "provider": str(r["provider"]),
                    "model": str(r["model"]),
                    "steps": int(r["steps"] or 0),
                    "inputTokens": inp,
                    "cacheReadTokens": cread,
                    "cacheWriteTokens": cwrite,
                    "outputTokens": int(r["output_tokens"] or 0),
                    "totalTokens": int(r["total_tokens"] or 0),
                    "cacheHitPct": round((cread / denom) * 100.0, 1) if denom > 0 else 0.0,
                    "costUsd": round(float(r["cost_usd"] or 0.0), 6),
                    "costRub": round(float(r["cost_rub"] or 0.0), 4),
                    "durationMs": int(r["duration_ms"] or 0),
                    "createdAt": str(r["created_at"]),
                }
            )
        return out

    def get_session_context_usage(self, owner_id: str, session_id: str) -> dict[str, Any]:
        """Возвращает оценку занятого контекста (токенов) последнего хода сессии."""
        clean_owner = str(owner_id or "demo-teacher").strip() or "demo-teacher"
        clean_sid = str(session_id or "").strip()
        if not clean_sid:
            return {"usedTokens": 0, "model": "", "createdAt": ""}
        cand_ids = [clean_sid, f"chat-{clean_sid}"]
        placeholders = ",".join("%s" for _ in cand_ids)
        with self.connection() as conn:
            row = conn.execute(
                f"""
                SELECT input_tokens, cache_read_tokens, cache_write_tokens, output_tokens, model, created_at
                FROM ta_usage_logs
                WHERE owner_id = %s AND session_id IN ({placeholders})
                ORDER BY created_at DESC, id DESC
                LIMIT 1
                """,
                [clean_owner, *cand_ids],
            ).fetchone()
        if not row:
            return {"usedTokens": 0, "model": "", "createdAt": ""}
        used = (
            max(0, int(row["input_tokens"] or 0))
            + max(0, int(row["cache_read_tokens"] or 0))
            + max(0, int(row["cache_write_tokens"] or 0))
            + max(0, int(row["output_tokens"] or 0))
        )
        return {
            "usedTokens": used,
            "model": str(row["model"] or ""),
            "createdAt": str(row["created_at"] or ""),
        }

    @staticmethod
    def _compute_subscription_period(
        existing_row: Any,
        plan_id: str,
        now_dt: datetime,
        *,
        duration_days: int = 30,
        extend: bool = False,
    ) -> tuple[str, str | None]:
        from .subscriptions import normalize_plan_id

        now_iso = now_dt.isoformat()
        if plan_id == "free":
            return now_iso, None
        days = max(1, int(duration_days or 30))
        base_dt = now_dt
        started_iso = now_iso
        if extend and existing_row is not None:
            prev_plan = normalize_plan_id(existing_row["plan_id"])
            cur_exp_raw = existing_row["expires_at"]
            if prev_plan == plan_id and cur_exp_raw:
                try:
                    cur_exp_dt = datetime.fromisoformat(str(cur_exp_raw))
                    if cur_exp_dt.tzinfo is None:
                        cur_exp_dt = cur_exp_dt.replace(tzinfo=timezone.utc)
                    if cur_exp_dt > now_dt:
                        base_dt = cur_exp_dt
                        started_iso = str(existing_row["started_at"] or now_iso)
                except ValueError:
                    pass
        expires_iso = (base_dt + timedelta(days=days)).isoformat()
        return started_iso, expires_iso

    def get_subscription(self, owner_id: str) -> dict[str, Any]:
        clean_owner = str(owner_id or "demo-teacher").strip() or "demo-teacher"
        with self.connection() as conn:
            row = conn.execute(
                """
                SELECT owner_id, plan_id, status, provider, price_rub, started_at, expires_at, updated_at
                FROM ta_subscriptions
                WHERE owner_id = %s
                """,
                (clean_owner,),
            ).fetchone()
        return self._serialize_sub_row_or_free(clean_owner, row)

    def list_subscriptions_for_owners(self, owner_ids: list[str]) -> dict[str, dict[str, Any]]:
        clean_ids: list[str] = []
        seen: set[str] = set()
        for oid in owner_ids or []:
            val = str(oid or "").strip()
            if val and val not in seen:
                seen.add(val)
                clean_ids.append(val)
        if not clean_ids:
            return {}
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT owner_id, plan_id, status, provider, price_rub, started_at, expires_at, updated_at
                FROM ta_subscriptions
                WHERE owner_id = ANY(%s)
                """,
                (clean_ids,),
            ).fetchall()
        by_owner = {str(r["owner_id"]): r for r in rows}
        return {oid: self._serialize_sub_row_or_free(oid, by_owner.get(oid)) for oid in clean_ids}

    def set_subscription(
        self,
        owner_id: str,
        plan_id: str,
        *,
        price_rub: int | None = None,
        provider: str = "manual",
        duration_days: int = 30,
        extend: bool = False,
    ) -> dict[str, Any]:
        from .subscriptions import get_plan

        clean_owner = str(owner_id or "demo-teacher").strip() or "demo-teacher"
        plan = get_plan(plan_id)
        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.isoformat()
        eff_price = int(price_rub) if price_rub is not None else int(plan["priceRub"])
        if plan["id"] == "free":
            eff_price = 0
            eff_provider = "free"
        else:
            eff_provider = str(provider or "manual")[:32]
        with self.transaction() as conn:
            existing_row = None
            if extend and plan["id"] != "free":
                existing_row = conn.execute(
                    """
                    SELECT owner_id, plan_id, status, provider, price_rub, started_at, expires_at, updated_at
                    FROM ta_subscriptions
                    WHERE owner_id = %s
                    FOR UPDATE
                    """,
                    (clean_owner,),
                ).fetchone()
            started_iso, expires_iso = self._compute_subscription_period(
                existing_row,
                plan["id"],
                now_dt,
                duration_days=duration_days,
                extend=extend,
            )
            conn.execute(
                """
                INSERT INTO ta_subscriptions (
                    owner_id, plan_id, status, provider, price_rub, started_at, expires_at, updated_at
                ) VALUES (%s, %s, 'active', %s, %s, %s, %s, %s)
                ON CONFLICT (owner_id) DO UPDATE SET
                    plan_id = EXCLUDED.plan_id,
                    status = 'active',
                    provider = EXCLUDED.provider,
                    price_rub = EXCLUDED.price_rub,
                    started_at = EXCLUDED.started_at,
                    expires_at = EXCLUDED.expires_at,
                    updated_at = EXCLUDED.updated_at
                """,
                (clean_owner, plan["id"], eff_provider, eff_price, started_iso, expires_iso, now_iso),
            )
        return self.get_subscription(clean_owner)

    def list_expiring_subscriptions(
        self,
        *,
        now_utc: datetime | None = None,
        lookahead_hours: int = 72,
        lookback_hours: int = 24,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        """Возвращает платные подписки, срок которых истекает в пределах окна уведомлений.

        В отличие от `_serialize_sub_row_or_free`, просроченные записи не сбрасываются
        в «Бесплатный», чтобы бот мог назвать исходный тариф и стоимость продления.
        """
        from .subscriptions import format_rub, get_plan, normalize_plan_id

        if now_utc is None:
            eff_now = datetime.now(timezone.utc)
        elif now_utc.tzinfo is None:
            eff_now = now_utc.replace(tzinfo=timezone.utc)
        else:
            eff_now = now_utc.astimezone(timezone.utc)

        ahead_h = max(1, int(lookahead_hours))
        back_h = max(1, int(lookback_hours))
        min_dt = eff_now - timedelta(hours=back_h)
        max_dt = eff_now + timedelta(hours=ahead_h)
        low_iso = (eff_now - timedelta(hours=back_h + 24)).isoformat()
        high_iso = (eff_now + timedelta(hours=ahead_h + 24)).isoformat()
        eff_limit = max(1, min(2000, int(limit or 500)))

        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT owner_id, plan_id, status, provider, price_rub, started_at, expires_at, updated_at
                FROM ta_subscriptions
                WHERE plan_id != 'free'
                  AND expires_at IS NOT NULL
                  AND expires_at != ''
                  AND expires_at >= %s
                  AND expires_at <= %s
                ORDER BY expires_at ASC
                LIMIT %s
                """,
                (low_iso, high_iso, eff_limit),
            ).fetchall()

        out: list[dict[str, Any]] = []
        for row in rows:
            pid = normalize_plan_id(row["plan_id"])
            if pid == "free":
                continue
            raw_exp = str(row["expires_at"] or "").strip()
            if not raw_exp:
                continue
            norm_exp = raw_exp[:-1] + "+00:00" if raw_exp.endswith("Z") else raw_exp
            try:
                exp_dt = datetime.fromisoformat(norm_exp)
            except ValueError:
                continue
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            else:
                exp_dt = exp_dt.astimezone(timezone.utc)
            if not (min_dt <= exp_dt <= max_dt):
                continue

            plan = get_plan(pid)
            price_rub = int(plan["priceRub"] or 0)
            out.append(
                {
                    "ownerId": str(row["owner_id"]),
                    "planId": plan["id"],
                    "planName": plan["name"],
                    "priceRub": price_rub,
                    "priceFormatted": format_rub(price_rub),
                    "status": "expired" if exp_dt <= eff_now else str(row["status"] or "active"),
                    "provider": str(row["provider"] or "manual"),
                    "startedAt": str(row["started_at"] or ""),
                    "expiresAt": raw_exp,
                }
            )
        return out

    def has_subscription_reminder_sent(
        self,
        owner_id: str,
        expires_at: str,
        kind: str,
        *,
        channel: str = "telegram",
    ) -> bool:
        clean_owner = str(owner_id or "").strip()
        clean_exp = str(expires_at or "").strip()
        clean_kind = str(kind or "").strip()
        clean_chan = str(channel or "telegram").strip() or "telegram"
        if not clean_owner or not clean_exp or not clean_kind:
            return False
        with self.connection() as conn:
            row = conn.execute(
                """
                SELECT 1
                FROM ta_subscription_reminders_sent
                WHERE owner_id = %s AND expires_at = %s AND kind = %s AND channel = %s
                """,
                (clean_owner, clean_exp, clean_kind, clean_chan),
            ).fetchone()
            return row is not None

    def mark_subscription_reminder_sent(
        self,
        owner_id: str,
        expires_at: str,
        kind: str,
        *,
        channel: str = "telegram",
        chat_id: str = "",
        plan_id: str = "",
    ) -> None:
        clean_owner = str(owner_id or "").strip()
        clean_exp = str(expires_at or "").strip()
        clean_kind = str(kind or "").strip()
        clean_chan = str(channel or "telegram").strip() or "telegram"
        if not clean_owner or not clean_exp or not clean_kind:
            return
        now_iso = datetime.now(timezone.utc).isoformat()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO ta_subscription_reminders_sent (
                    owner_id, expires_at, kind, channel, chat_id, plan_id, sent_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (owner_id, expires_at, kind, channel) DO NOTHING
                """,
                (
                    clean_owner,
                    clean_exp,
                    clean_kind,
                    clean_chan,
                    str(chat_id or "").strip(),
                    str(plan_id or "").strip(),
                    now_iso,
                ),
            )

    @staticmethod
    def _serialize_subscription_order(row: Any) -> dict[str, Any]:
        return {
            "orderId": str(row["order_id"]),
            "ownerId": str(row["owner_id"]),
            "planId": str(row["plan_id"]),
            "provider": str(row["provider"] or "tbank"),
            "providerPaymentId": str(row["provider_payment_id"]) if row["provider_payment_id"] else None,
            "method": str(row["method"] or "sbp"),
            "amountRub": int(row["amount_rub"] or 0),
            "status": str(row["status"] or "pending"),
            "confirmationUrl": str(row["confirmation_url"] or ""),
            "sbpPayload": str(row["sbp_payload"] or ""),
            "errorMessage": str(row["error_message"] or ""),
            "createdAt": str(row["created_at"] or ""),
            "updatedAt": str(row["updated_at"] or ""),
            "paidAt": row["paid_at"],
        }

    def create_subscription_order(
        self,
        *,
        order_id: str,
        owner_id: str,
        plan_id: str,
        provider: str,
        provider_payment_id: str | None,
        method: str,
        amount_rub: int,
        confirmation_url: str = "",
        sbp_payload: str = "",
        status: str = "pending",
        ignore_conflict: bool = False,
    ) -> dict[str, Any]:
        clean_oid = str(order_id or "").strip()
        clean_owner = str(owner_id or "demo-teacher").strip() or "demo-teacher"
        clean_plan = str(plan_id or "start").strip().lower()
        clean_prov = str(provider or "tbank").strip().lower()[:32] or "tbank"
        clean_method = "card" if str(method or "").strip().lower() == "card" else "sbp"
        now_iso = datetime.now(timezone.utc).isoformat()
        conflict_sql = "ON CONFLICT (order_id) DO NOTHING" if ignore_conflict else ""
        with self.transaction() as conn:
            conn.execute(
                f"""
                INSERT INTO ta_subscription_orders (
                    order_id, owner_id, plan_id, provider, provider_payment_id,
                    method, amount_rub, status, confirmation_url, sbp_payload,
                    error_message, created_at, updated_at, paid_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, '', %s, %s, NULL)
                {conflict_sql}
                """,
                (
                    clean_oid,
                    clean_owner,
                    clean_plan,
                    clean_prov,
                    str(provider_payment_id or "").strip() or None,
                    clean_method,
                    max(0, int(amount_rub or 0)),
                    str(status or "pending").strip().lower() or "pending",
                    str(confirmation_url or "").strip()[:1000],
                    str(sbp_payload or "").strip()[:1000],
                    now_iso,
                    now_iso,
                ),
            )
        return self.get_subscription_order(clean_oid) or {"orderId": clean_oid, "ownerId": clean_owner}

    def get_subscription_order(self, order_id: str) -> dict[str, Any] | None:
        clean_oid = str(order_id or "").strip()
        if not clean_oid:
            return None
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM ta_subscription_orders WHERE order_id = %s",
                (clean_oid,),
            ).fetchone()
        return self._serialize_subscription_order(row) if row else None

    def get_subscription_order_by_provider_id(self, provider_payment_id: str) -> dict[str, Any] | None:
        pid = str(provider_payment_id or "").strip()
        if not pid:
            return None
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM ta_subscription_orders WHERE provider_payment_id = %s",
                (pid,),
            ).fetchone()
        return self._serialize_subscription_order(row) if row else None

    def list_pending_subscription_orders(
        self,
        *,
        status: str = "pending",
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        lim = max(1, min(int(limit), 500))
        clean_st = str(status or "pending").strip().lower() or "pending"
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM ta_subscription_orders
                WHERE status = %s
                  AND provider_payment_id IS NOT NULL
                  AND provider_payment_id != ''
                ORDER BY created_at ASC, order_id ASC
                LIMIT %s
                """,
                (clean_st, lim),
            ).fetchall()
        return [self._serialize_subscription_order(r) for r in rows]

    def complete_subscription_order_succeeded(
        self,
        order_id: str,
        *,
        provider_payment_id: str = "",
    ) -> dict[str, Any]:
        from .subscriptions import get_plan

        clean_oid = str(order_id or "").strip()
        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.isoformat()
        with self.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM ta_subscription_orders WHERE order_id = %s FOR UPDATE",
                (clean_oid,),
            ).fetchone()
            if not row:
                raise LookupError("Заказ подписки не найден.")
            if str(row["status"] or "") == "succeeded":
                order = self._serialize_subscription_order(row)
                owner_id = order["ownerId"]
                sub_row = conn.execute(
                    "SELECT owner_id, plan_id, status, provider, price_rub, started_at, expires_at, updated_at FROM ta_subscriptions WHERE owner_id = %s",
                    (owner_id,),
                ).fetchone()
                sub = self._serialize_sub_row_or_free(owner_id, sub_row)
                return {"order": order, "subscription": sub, "activatedNow": False}

            pid_val = str(provider_payment_id or row["provider_payment_id"] or "").strip() or None
            conn.execute(
                """
                UPDATE ta_subscription_orders
                SET status = 'succeeded',
                    provider_payment_id = COALESCE(%s, provider_payment_id),
                    paid_at = COALESCE(paid_at, %s),
                    updated_at = %s
                WHERE order_id = %s
                """,
                (pid_val, now_iso, now_iso, clean_oid),
            )
            owner_id = str(row["owner_id"])
            plan = get_plan(str(row["plan_id"]))
            eff_price = int(row["amount_rub"] or plan["priceRub"])
            eff_provider = str(row["provider"] or "tbank")[:32]
            existing_sub_row = conn.execute(
                "SELECT owner_id, plan_id, status, provider, price_rub, started_at, expires_at, updated_at FROM ta_subscriptions WHERE owner_id = %s FOR UPDATE",
                (owner_id,),
            ).fetchone()
            started_iso, expires_iso = self._compute_subscription_period(
                existing_sub_row,
                plan["id"],
                now_dt,
                duration_days=30,
                extend=True,
            )
            conn.execute(
                """
                INSERT INTO ta_subscriptions (
                    owner_id, plan_id, status, provider, price_rub, started_at, expires_at, updated_at
                ) VALUES (%s, %s, 'active', %s, %s, %s, %s, %s)
                ON CONFLICT (owner_id) DO UPDATE SET
                    plan_id = EXCLUDED.plan_id,
                    status = 'active',
                    provider = EXCLUDED.provider,
                    price_rub = EXCLUDED.price_rub,
                    started_at = EXCLUDED.started_at,
                    expires_at = EXCLUDED.expires_at,
                    updated_at = EXCLUDED.updated_at
                """,
                (owner_id, plan["id"], eff_provider, eff_price, started_iso, expires_iso, now_iso),
            )
        order = self.get_subscription_order(clean_oid)
        sub = self.get_subscription(owner_id)
        return {"order": order, "subscription": sub, "activatedNow": True}

    def _serialize_sub_row_or_free(self, owner_id: str, row: Any) -> dict[str, Any]:
        from .subscriptions import get_plan, normalize_plan_id

        if not row:
            plan = get_plan("free")
            return {
                "ownerId": owner_id,
                "planId": plan["id"],
                "planName": plan["name"],
                "priceRub": 0,
                "priceFormatted": "0 ₽",
                "status": "active",
                "provider": "free",
                "startedAt": None,
                "expiresAt": None,
                "isPaid": False,
            }
        pid = normalize_plan_id(row["plan_id"])
        status = str(row["status"] or "active")
        expires_at = row["expires_at"]
        if pid != "free" and expires_at:
            try:
                exp_dt = datetime.fromisoformat(str(expires_at))
                if exp_dt.tzinfo is None:
                    exp_dt = exp_dt.replace(tzinfo=timezone.utc)
                if exp_dt < datetime.now(timezone.utc):
                    pid = "free"
                    status = "expired"
            except ValueError:
                pass
        plan = get_plan(pid)
        eff_price = int(plan["priceRub"] if pid != "free" else 0)
        return {
            "ownerId": owner_id,
            "planId": plan["id"],
            "planName": plan["name"],
            "priceRub": eff_price,
            "priceFormatted": plan["priceFormatted"],
            "status": status,
            "provider": str(row["provider"] or ("free" if pid == "free" else "manual")),
            "startedAt": str(row["started_at"] or "") or None,
            "expiresAt": str(expires_at or "") or None,
            "isPaid": pid != "free",
        }

    def mark_subscription_order_canceled(self, order_id: str, *, reason: str = "") -> dict[str, Any] | None:
        clean_oid = str(order_id or "").strip()
        if not clean_oid:
            return None
        now_iso = datetime.now(timezone.utc).isoformat()
        clean_reason = str(reason or "").strip()[:300]
        with self.transaction() as conn:
            conn.execute(
                """
                UPDATE ta_subscription_orders
                SET status = 'canceled',
                    error_message = COALESCE(NULLIF(%s::text, ''), error_message),
                    updated_at = %s
                WHERE order_id = %s AND status != 'succeeded'
                """,
                (clean_reason, now_iso, clean_oid),
            )
        return self.get_subscription_order(clean_oid)

    @staticmethod
    def _normalize_sub_phone_digits(raw_phone: str | None, country: str = "RU") -> str:
        digits = re.sub(r"\D+", "", str(raw_phone or ""))[:20]
        if (country or "RU").strip().upper() == "RU":
            if len(digits) == 11 and digits.startswith("8"):
                digits = "7" + digits[1:]
            elif len(digits) == 10 and digits.startswith("9"):
                digits = "7" + digits
        return digits

    @staticmethod
    def _format_sub_phone_display(digits: str) -> str:
        clean = str(digits or "").strip()
        if len(clean) == 11 and clean.startswith("7"):
            return f"+7 ({clean[1:4]}) {clean[4:7]}-{clean[7:9]}-{clean[9:11]}"
        return f"+{clean}" if clean else ""

    @classmethod
    def _serialize_phone_subscription(cls, row: Any) -> dict[str, Any]:
        from .subscriptions import get_plan

        digits = str(row["phone_digits"] or "")
        plan = get_plan(str(row["plan_id"] or "start"))
        return {
            "phoneDigits": digits,
            "phone": str(row["phone_display"] or "") or cls._format_sub_phone_display(digits),
            "planId": plan["id"],
            "planName": plan["name"],
            "priceRub": int(plan["priceRub"]),
            "priceFormatted": plan["priceFormatted"],
            "durationDays": max(1, int(row["duration_days"] or 30)),
            "note": str(row["note"] or ""),
            "addedBy": str(row["added_by"] or "admin"),
            "status": str(row["status"] or "pending"),
            "claimedByUserId": int(row["claimed_by_user_id"]) if row["claimed_by_user_id"] is not None else None,
            "claimedAt": str(row["claimed_at"] or "") or None,
            "createdAt": str(row["created_at"] or ""),
            "updatedAt": str(row["updated_at"] or ""),
        }

    def list_phone_subscriptions(self, *, limit: int = 200) -> list[dict[str, Any]]:
        eff_limit = max(1, min(1000, int(limit or 200)))
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT phone_digits, phone_display, plan_id, duration_days, note, added_by,
                       status, claimed_by_user_id, claimed_at, created_at, updated_at
                FROM ta_phone_subscriptions
                ORDER BY CASE WHEN status = 'pending' THEN 0 ELSE 1 END, updated_at DESC
                LIMIT %s
                """,
                (eff_limit,),
            ).fetchall()
        return [self._serialize_phone_subscription(r) for r in rows]

    def upsert_phone_subscription(
        self,
        phone: str,
        plan_id: str,
        *,
        country: str = "RU",
        duration_days: int = 30,
        note: str = "",
        added_by: str = "admin",
        extend: bool = False,
    ) -> dict[str, Any]:
        from .subscriptions import PAID_PLAN_ORDER, get_plan

        digits = self._normalize_sub_phone_digits(phone, country)
        if not (7 <= len(digits) <= 15):
            raise ValueError("Введите корректный номер телефона (7–15 цифр).")
        clean_plan = str(plan_id or "").strip().lower()
        if clean_plan not in PAID_PLAN_ORDER:
            raise ValueError("Выберите платный тариф: Старт, Про или Максимум.")
        plan = get_plan(clean_plan)
        add_days = max(1, min(3650, int(duration_days or 30)))
        clean_note = str(note or "").strip()[:200]
        clean_actor = str(added_by or "admin").strip()[:64] or "admin"
        display_phone = self._format_sub_phone_display(digits)
        now_iso = datetime.now(timezone.utc).isoformat()

        with self.transaction() as conn:
            existing = conn.execute(
                """
                SELECT phone_digits, phone_display, plan_id, duration_days, note, status, created_at
                FROM ta_phone_subscriptions
                WHERE phone_digits = %s
                FOR UPDATE
                """,
                (digits,),
            ).fetchone()
            eff_days = add_days
            eff_note = clean_note
            if extend and existing is not None and str(existing["status"] or "") == "pending":
                if str(existing["plan_id"] or "").strip().lower() == plan["id"]:
                    eff_days = min(3650, max(1, int(existing["duration_days"] or 30)) + add_days)
                if not eff_note:
                    eff_note = str(existing["note"] or "")
            conn.execute(
                """
                INSERT INTO ta_phone_subscriptions (
                    phone_digits, phone_display, plan_id, duration_days, note, added_by,
                    status, claimed_by_user_id, claimed_at, created_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, 'pending', NULL, NULL, %s, %s)
                ON CONFLICT (phone_digits) DO UPDATE SET
                    phone_display = EXCLUDED.phone_display,
                    plan_id = EXCLUDED.plan_id,
                    duration_days = EXCLUDED.duration_days,
                    note = EXCLUDED.note,
                    added_by = EXCLUDED.added_by,
                    status = 'pending',
                    claimed_by_user_id = NULL,
                    claimed_at = NULL,
                    updated_at = EXCLUDED.updated_at
                """,
                (digits, display_phone, plan["id"], eff_days, eff_note, clean_actor, now_iso, now_iso),
            )
            saved = conn.execute(
                """
                SELECT phone_digits, phone_display, plan_id, duration_days, note, added_by,
                       status, claimed_by_user_id, claimed_at, created_at, updated_at
                FROM ta_phone_subscriptions
                WHERE phone_digits = %s
                """,
                (digits,),
            ).fetchone()
        assert saved is not None
        return self._serialize_phone_subscription(saved)

    def delete_phone_subscription(self, phone: str, *, country: str = "RU") -> bool:
        digits = self._normalize_sub_phone_digits(phone, country)
        if not digits:
            return False
        with self.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM ta_phone_subscriptions WHERE phone_digits = %s",
                (digits,),
            )
            return int(cur.rowcount or 0) > 0

    def claim_phone_subscription(
        self,
        phone: str,
        user_id: int,
        *,
        country: str = "RU",
    ) -> dict[str, Any] | None:
        from .subscriptions import PAID_PLAN_ORDER, get_plan

        digits = self._normalize_sub_phone_digits(phone, country)
        uid = int(user_id or 0)
        if not (7 <= len(digits) <= 15) or uid <= 0:
            return None
        owner_id = f"user-{uid}"
        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.isoformat()

        with self.transaction() as conn:
            row = conn.execute(
                """
                SELECT phone_digits, plan_id, duration_days
                FROM ta_phone_subscriptions
                WHERE phone_digits = %s AND status = 'pending'
                FOR UPDATE
                """,
                (digits,),
            ).fetchone()
            if not row:
                return None
            clean_plan = str(row["plan_id"] or "").strip().lower()
            if clean_plan not in PAID_PLAN_ORDER:
                conn.execute(
                    """
                    UPDATE ta_phone_subscriptions
                    SET status = 'claimed', claimed_by_user_id = %s, claimed_at = %s, updated_at = %s
                    WHERE phone_digits = %s
                    """,
                    (uid, now_iso, now_iso, digits),
                )
                return None
            plan = get_plan(clean_plan)
            days = max(1, min(3650, int(row["duration_days"] or 30)))
            conn.execute(
                """
                UPDATE ta_phone_subscriptions
                SET status = 'claimed', claimed_by_user_id = %s, claimed_at = %s, updated_at = %s
                WHERE phone_digits = %s
                """,
                (uid, now_iso, now_iso, digits),
            )
            existing_sub_row = conn.execute(
                """
                SELECT owner_id, plan_id, status, provider, price_rub, started_at, expires_at, updated_at
                FROM ta_subscriptions
                WHERE owner_id = %s
                """,
                (owner_id,),
            ).fetchone()
            started_iso, expires_iso = self._compute_subscription_period(
                existing_sub_row,
                plan["id"],
                now_dt,
                duration_days=days,
                extend=True,
            )
            conn.execute(
                """
                INSERT INTO ta_subscriptions (
                    owner_id, plan_id, status, provider, price_rub, started_at, expires_at, updated_at
                ) VALUES (%s, %s, 'active', 'admin', %s, %s, %s, %s)
                ON CONFLICT (owner_id) DO UPDATE SET
                    plan_id = EXCLUDED.plan_id,
                    status = 'active',
                    provider = 'admin',
                    price_rub = EXCLUDED.price_rub,
                    started_at = EXCLUDED.started_at,
                    expires_at = EXCLUDED.expires_at,
                    updated_at = EXCLUDED.updated_at
                """,
                (owner_id, plan["id"], int(plan["priceRub"]), started_iso, expires_iso, now_iso),
            )
        return self.get_subscription(owner_id)

    def get_plan_limits_overrides(self) -> dict[str, dict[str, Any]]:
        """Возвращает сохранённые админом переопределения лимитов тарифов из PostgreSQL."""
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT plan_id, has_5h_limit, limit_5h_tokens, limit_7d_tokens,
                       limit_5h_rub, limit_7d_rub, cache_read_weight, updated_by, updated_at
                FROM ta_plan_limits
                """
            ).fetchall()
        out: dict[str, dict[str, Any]] = {}
        for r in rows:
            pid = str(r["plan_id"] or "").strip().lower()
            if not pid:
                continue
            out[pid] = {
                "has5hLimit": bool(r["has_5h_limit"]),
                "limit5hTokens": max(0, int(r["limit_5h_tokens"] or 0)),
                "limit7dTokens": max(0, int(r["limit_7d_tokens"] or 0)),
                "limit5hRub": max(0.0, float(r["limit_5h_rub"] or 0.0)),
                "limit7dRub": max(0.0, float(r["limit_7d_rub"] or 0.0)),
                "cacheReadWeight": max(0.0, min(1.0, float(r["cache_read_weight"] if r["cache_read_weight"] is not None else 0.10))),
                "updatedBy": str(r["updated_by"] or ""),
                "updatedAt": str(r["updated_at"] or ""),
            }
        return out

    def list_plan_limits(self) -> list[dict[str, Any]]:
        from .subscriptions import list_plan_limits_config

        return list_plan_limits_config(self.get_plan_limits_overrides())

    def upsert_plan_limit(
        self,
        plan_id: str,
        *,
        has_5h_limit: bool | None = None,
        limit_5h_tokens: int | None = None,
        limit_7d_tokens: int | None = None,
        limit_5h_rub: float | None = None,
        limit_7d_rub: float | None = None,
        cache_read_weight: float | None = None,
        updated_by: str = "admin",
    ) -> dict[str, Any]:
        import math
        from .subscriptions import SUBSCRIPTION_PLANS, get_plan

        clean_plan = str(plan_id or "").strip().lower()
        if clean_plan not in SUBSCRIPTION_PLANS:
            raise ValueError("Допустимые тарифы: free, start, pro, ultra.")
        cur = get_plan(clean_plan, overrides=self.get_plan_limits_overrides())
        has5 = bool(has_5h_limit) if has_5h_limit is not None else bool(cur.get("has5hLimit", True))
        raw_rub5 = limit_5h_rub if limit_5h_rub is not None else cur.get("limit5hRub", 0.0)
        raw_rub7 = limit_7d_rub if limit_7d_rub is not None else cur.get("limit7dRub", 0.0)
        del limit_5h_tokens, limit_7d_tokens, cache_read_weight
        val_rub5 = float(raw_rub5 or 0.0)
        val_rub7 = float(raw_rub7 or 0.0)
        if not (math.isfinite(val_rub5) and math.isfinite(val_rub7)):
            raise ValueError("Лимит бюджета должен быть конечным числом.")
        tok5 = 0
        tok7 = 0
        rub5 = round(max(0.0, min(1_000_000.0, val_rub5)), 2)
        rub7 = round(max(0.0, min(10_000_000.0, val_rub7)), 2)
        crw = 0.10
        clean_actor = str(updated_by or "admin").strip()[:64] or "admin"
        now_iso = datetime.now(timezone.utc).isoformat()

        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO ta_plan_limits (
                    plan_id, has_5h_limit, limit_5h_tokens, limit_7d_tokens,
                    limit_5h_rub, limit_7d_rub, cache_read_weight, updated_by, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (plan_id) DO UPDATE SET
                    has_5h_limit = EXCLUDED.has_5h_limit,
                    limit_5h_tokens = EXCLUDED.limit_5h_tokens,
                    limit_7d_tokens = EXCLUDED.limit_7d_tokens,
                    limit_5h_rub = EXCLUDED.limit_5h_rub,
                    limit_7d_rub = EXCLUDED.limit_7d_rub,
                    cache_read_weight = EXCLUDED.cache_read_weight,
                    updated_by = EXCLUDED.updated_by,
                    updated_at = EXCLUDED.updated_at
                """,
                (clean_plan, 1 if has5 else 0, tok5, tok7, rub5, rub7, crw, clean_actor, now_iso),
            )
        items = self.list_plan_limits()
        return next(it for it in items if it["planId"] == clean_plan)

    def reset_plan_limit(self, plan_id: str | None = None) -> list[dict[str, Any]]:
        from .subscriptions import SUBSCRIPTION_PLANS

        clean = str(plan_id or "").strip().lower()
        with self.transaction() as conn:
            if not clean or clean == "all":
                conn.execute("DELETE FROM ta_plan_limits")
            else:
                if clean not in SUBSCRIPTION_PLANS:
                    raise ValueError("Допустимые тарифы: free, start, pro, ultra.")
                conn.execute("DELETE FROM ta_plan_limits WHERE plan_id = %s", (clean,))
        return self.list_plan_limits()

    def get_model_prices_overrides(self) -> dict[str, dict[str, Any]]:
        """Возвращает сохранённые админом цены моделей (₽ за 1M) из PostgreSQL."""
        from .dsh_events import normalize_model_price_id

        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT model_id, input_rub, cache_read_rub, output_rub, updated_by, updated_at
                FROM ta_model_prices
                """
            ).fetchall()
        out: dict[str, dict[str, Any]] = {}
        for r in rows:
            mid = normalize_model_price_id(r.get("model_id"))
            if not mid:
                continue
            out[mid] = {
                "inputRub": max(0.0, min(100_000.0, float(r.get("input_rub") or 0.0))),
                "cacheReadRub": max(0.0, min(100_000.0, float(r.get("cache_read_rub") or 0.0))),
                "outputRub": max(0.0, min(500_000.0, float(r.get("output_rub") or 0.0))),
                "updatedBy": str(r.get("updated_by") or ""),
                "updatedAt": str(r.get("updated_at") or ""),
            }
        return out

    def list_model_prices(
        self,
        *,
        extra_models: list[Any] | None = None,
        plan_overrides: dict[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        from .subscriptions import list_model_prices_config

        return list_model_prices_config(
            self.get_model_prices_overrides(),
            extra_models=extra_models,
            plan_overrides=plan_overrides,
        )

    def _sync_usage_logs_for_model(
        self,
        conn: Any,
        canonical_model_id: str,
        in_r: float,
        cr_r: float,
        out_r: float,
        usd_rub: float,
    ) -> None:
        from .dsh_events import _MODEL_PRICE_ALIASES, DEFAULT_USD_RUB_RATE

        clean_mid = str(canonical_model_id or "").strip().lower()
        if not clean_mid:
            return
        aliases = [clean_mid] + [a for a, t in _MODEL_PRICE_ALIASES.items() if t == clean_mid]
        placeholders = ", ".join(["%s"] * len(aliases))
        if clean_mid == "gigachat3":
            model_where = f"(LOWER(model) IN ({placeholders}) OR LOWER(model) LIKE %s OR LOWER(model) LIKE %s)"
            model_params: tuple[Any, ...] = (*aliases, "gigachat%", "ai-sage/gigachat%")
        else:
            model_where = f"LOWER(model) IN ({placeholders})"
            model_params = tuple(aliases)
        safe_rate = float(usd_rub) if float(usd_rub or 0.0) > 0.0 else DEFAULT_USD_RUB_RATE
        conn.execute(
            f"""
            UPDATE ta_usage_logs
            SET cost_rub = ROUND(
                    ((((COALESCE(input_tokens, 0) + COALESCE(cache_write_tokens, 0)) * %s)
                      + (COALESCE(cache_read_tokens, 0) * %s)
                      + (COALESCE(output_tokens, 0) * %s)) / 1000000.0)::numeric,
                    4
                )::double precision,
                cost_usd = ROUND(
                    (((((COALESCE(input_tokens, 0) + COALESCE(cache_write_tokens, 0)) * %s)
                       + (COALESCE(cache_read_tokens, 0) * %s)
                       + (COALESCE(output_tokens, 0) * %s)) / 1000000.0) / %s)::numeric,
                    6
                )::double precision
            WHERE {model_where}
              AND steps > 0
              AND (
                  COALESCE(input_tokens, 0)
                  + COALESCE(cache_read_tokens, 0)
                  + COALESCE(cache_write_tokens, 0)
                  + COALESCE(output_tokens, 0)
              ) > 0
            """,
            (float(in_r), float(cr_r), float(out_r), float(in_r), float(cr_r), float(out_r), safe_rate, *model_params),
        )

    def upsert_model_price(
        self,
        model_id: str,
        *,
        input_rub: float,
        cache_read_rub: float,
        output_rub: float,
        updated_by: str = "admin",
    ) -> dict[str, Any]:
        import math
        from .dsh_events import get_usd_rub_rate, normalize_model_price_id

        clean_id = normalize_model_price_id(model_id)
        if not clean_id or len(clean_id) > 96:
            raise ValueError("Укажите корректный идентификатор модели.")
        in_r = float(input_rub)
        cr_r = float(cache_read_rub)
        out_r = float(output_rub)
        if not (math.isfinite(in_r) and 0.0 <= in_r <= 100_000.0):
            raise ValueError("Цена входа должна быть от 0 до 100 000 ₽.")
        if not (math.isfinite(cr_r) and 0.0 <= cr_r <= 100_000.0):
            raise ValueError("Цена чтения кэша должна быть от 0 до 100 000 ₽.")
        if not (math.isfinite(out_r) and 0.0 <= out_r <= 500_000.0):
            raise ValueError("Цена выхода должна быть от 0 до 500 000 ₽.")
        eff_in = round(in_r, 4)
        eff_cr = round(cr_r, 4)
        eff_out = round(out_r, 4)
        clean_actor = str(updated_by or "admin").strip()[:64] or "admin"
        now_iso = datetime.now(timezone.utc).isoformat()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO ta_model_prices (
                    model_id, input_rub, cache_read_rub, output_rub, updated_by, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (model_id) DO UPDATE SET
                    input_rub = EXCLUDED.input_rub,
                    cache_read_rub = EXCLUDED.cache_read_rub,
                    output_rub = EXCLUDED.output_rub,
                    updated_by = EXCLUDED.updated_by,
                    updated_at = EXCLUDED.updated_at
                """,
                (clean_id, eff_in, eff_cr, eff_out, clean_actor, now_iso),
            )
            self._sync_usage_logs_for_model(
                conn,
                clean_id,
                eff_in,
                eff_cr,
                eff_out,
                get_usd_rub_rate(),
            )
        items = self.list_model_prices()
        return next(it for it in items if it["modelId"] == clean_id)

    def reset_model_price(self, model_id: str | None = None) -> list[dict[str, Any]]:
        from .dsh_events import get_model_price_rub, get_usd_rub_rate, normalize_model_price_id

        clean = str(model_id or "").strip().lower()
        usd_rub = get_usd_rub_rate()
        with self.transaction() as conn:
            if not clean or clean == "all":
                rows = conn.execute("SELECT model_id FROM ta_model_prices").fetchall()
                affected: list[str] = []
                for r in rows:
                    mid = normalize_model_price_id(r.get("model_id"))
                    if mid and mid not in affected:
                        affected.append(mid)
                conn.execute("DELETE FROM ta_model_prices")
                for mid in affected:
                    def_in, def_cr, def_out = get_model_price_rub(mid)
                    self._sync_usage_logs_for_model(conn, mid, def_in, def_cr, def_out, usd_rub)
            else:
                canon = normalize_model_price_id(clean)
                if not canon:
                    raise ValueError("Укажите корректный идентификатор модели.")
                conn.execute("DELETE FROM ta_model_prices WHERE model_id = %s", (canon,))
                def_in, def_cr, def_out = get_model_price_rub(canon)
                self._sync_usage_logs_for_model(conn, canon, def_in, def_cr, def_out, usd_rub)
        return self.list_model_prices()

    @staticmethod
    def _row_to_catalog_entry(row: dict[str, Any]) -> dict[str, Any]:
        raw_tl = str(row.get("thinking_levels_json") or "").strip()
        thinking_levels: list[str] | None = None
        if raw_tl:
            try:
                parsed = json.loads(raw_tl)
                if isinstance(parsed, list):
                    thinking_levels = [str(x).strip() for x in parsed if str(x).strip()]
            except ValueError:
                thinking_levels = None
        rec_raw = row.get("recommended")
        sort_raw = row.get("sort_order")
        return {
            "modelId": str(row.get("model_id") or "").strip(),
            "displayName": str(row.get("display_name") or "").strip(),
            "apiModel": str(row.get("api_model") or "").strip(),
            "provider": str(row.get("provider") or "").strip().lower(),
            "sub": str(row.get("sub") or ""),
            "badge": str(row.get("badge") or ""),
            "tone": str(row.get("tone") or "").strip().lower(),
            "requiredPlan": str(row.get("required_plan") or "").strip().lower(),
            "thinkingLevels": thinking_levels,
            "defaultEffort": str(row.get("default_effort") or "").strip() if row.get("default_effort") is not None else "",
            "contextWindow": max(0, int(row.get("context_window") or 0)),
            "baseUrl": str(row.get("base_url") or "").strip(),
            "enabled": bool(int(row.get("enabled") if row.get("enabled") is not None else 1)),
            "recommended": bool(int(rec_raw)) if rec_raw is not None else None,
            "isDefault": bool(int(row.get("is_default") or 0)),
            "sortOrder": int(sort_raw) if sort_raw is not None else None,
            "source": str(row.get("source") or "admin").strip() or "admin",
            "updatedBy": str(row.get("updated_by") or ""),
            "createdAt": str(row.get("created_at") or ""),
            "updatedAt": str(row.get("updated_at") or ""),
        }

    def list_model_catalog_overrides(self) -> dict[str, dict[str, Any]]:
        """Возвращает сохранённые в PostgreSQL настройки/добавления моделей (ключ — lowercase model_id)."""
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT model_id, display_name, api_model, provider, sub, badge, tone,
                       required_plan, thinking_levels_json, default_effort, context_window,
                       base_url, enabled, recommended, is_default, sort_order, source,
                       updated_by, created_at, updated_at
                FROM ta_model_catalog
                """
            ).fetchall()
        out: dict[str, dict[str, Any]] = {}
        for row in rows:
            entry = self._row_to_catalog_entry(row)
            key = entry["modelId"].lower()
            if key:
                out[key] = entry
        return out

    def upsert_model_catalog_entry(
        self,
        model_id: str,
        *,
        display_name: str | None = None,
        api_model: str | None = None,
        provider: str | None = None,
        sub: str | None = None,
        badge: str | None = None,
        tone: str | None = None,
        required_plan: str | None = None,
        thinking_levels: list[str] | tuple[str, ...] | None = None,
        default_effort: str | None = None,
        context_window: int | None = None,
        base_url: str | None = None,
        enabled: bool | None = None,
        recommended: bool | None = None,
        is_default: bool | None = None,
        sort_order: int | None = None,
        source: str | None = None,
        updated_by: str = "admin",
    ) -> dict[str, Any]:
        """Создаёт или обновляет запись модели в `ta_model_catalog`."""
        from .model_catalog import VALID_TONES, normalize_provider_key

        clean_id = str(model_id or "").strip()
        if not clean_id or len(clean_id) > 128 or any(ch.isspace() for ch in clean_id):
            raise ValueError("Укажите корректный идентификатор модели (до 128 символов, без пробелов).")
        low_key = clean_id.lower()
        clean_plan = str(required_plan or "").strip().lower() if required_plan is not None else None
        if clean_plan is not None and clean_plan not in {"", "free", "start", "pro", "ultra"}:
            raise ValueError("Допустимый тариф модели: free, start, pro, ultra.")
        clean_tone = str(tone or "").strip().lower() if tone is not None else None
        if clean_tone and clean_tone not in VALID_TONES:
            raise ValueError("Недопустимый цвет метки модели.")
        if context_window is not None:
            ctx_val = int(context_window)
            if ctx_val < 0 or ctx_val > 10_000_000:
                raise ValueError("Контекстное окно должно быть от 0 до 10 000 000 токенов.")
        else:
            ctx_val = None

        now_iso = datetime.now(timezone.utc).isoformat()
        clean_actor = str(updated_by or "admin").strip()[:64] or "admin"

        with self.transaction() as conn:
            prev_row = conn.execute(
                """
                SELECT model_id, display_name, api_model, provider, sub, badge, tone,
                       required_plan, thinking_levels_json, default_effort, context_window,
                       base_url, enabled, recommended, is_default, sort_order, source,
                       updated_by, created_at, updated_at
                FROM ta_model_catalog
                WHERE LOWER(model_id) = %s
                """,
                (low_key,),
            ).fetchone()

            stored_id = str(prev_row["model_id"]) if prev_row else clean_id
            created_at = str(prev_row["created_at"]) if (prev_row and prev_row.get("created_at")) else now_iso

            eff_name = (
                str(display_name).strip()[:120]
                if display_name is not None
                else (str(prev_row["display_name"]) if prev_row else "")
            )
            eff_api = (
                str(api_model).strip()[:128]
                if api_model is not None
                else (str(prev_row["api_model"]) if prev_row else "")
            )
            eff_prov = (
                (normalize_provider_key(provider, stored_id) if str(provider).strip() else "")
                if provider is not None
                else (str(prev_row["provider"]) if prev_row else "")
            )
            eff_sub = (
                str(sub).strip()[:64]
                if sub is not None
                else (str(prev_row["sub"]) if prev_row else "")
            )
            eff_badge = (
                str(badge).strip()[:48]
                if badge is not None
                else (str(prev_row["badge"]) if prev_row else "")
            )
            eff_tone = (
                clean_tone
                if clean_tone is not None
                else (str(prev_row["tone"]) if prev_row else "")
            )
            eff_plan = (
                clean_plan
                if clean_plan is not None
                else (str(prev_row["required_plan"]) if prev_row else "")
            )
            if thinking_levels is not None:
                eff_tl_json = json.dumps([str(x).strip() for x in thinking_levels if str(x).strip()], ensure_ascii=False)
            elif prev_row:
                eff_tl_json = str(prev_row.get("thinking_levels_json") or "")
            else:
                eff_tl_json = ""
            eff_effort = (
                str(default_effort).strip()[:32]
                if default_effort is not None
                else (str(prev_row["default_effort"]) if prev_row else "")
            )
            eff_ctx = ctx_val if ctx_val is not None else (int(prev_row["context_window"] or 0) if prev_row else 0)
            eff_base = (
                str(base_url).strip().rstrip("/")[:256]
                if base_url is not None
                else (str(prev_row["base_url"]) if prev_row else "")
            )
            eff_enabled = (
                (1 if enabled else 0)
                if enabled is not None
                else (int(prev_row["enabled"]) if prev_row and prev_row.get("enabled") is not None else 1)
            )
            eff_rec = (
                (1 if recommended else 0)
                if recommended is not None
                else (prev_row.get("recommended") if prev_row else None)
            )
            eff_def = (
                (1 if is_default else 0)
                if is_default is not None
                else (int(prev_row["is_default"] or 0) if prev_row else 0)
            )
            if eff_enabled == 0:
                eff_def = 0
            eff_sort = (
                int(sort_order)
                if sort_order is not None
                else (prev_row.get("sort_order") if prev_row else None)
            )
            eff_source = (
                str(source).strip()[:32]
                if source is not None
                else (str(prev_row["source"]) if prev_row else "admin")
            ) or "admin"

            if eff_def == 1:
                conn.execute("UPDATE ta_model_catalog SET is_default = 0 WHERE is_default != 0 AND LOWER(model_id) != %s", (low_key,))

            if prev_row:
                conn.execute(
                    """
                    UPDATE ta_model_catalog
                    SET display_name = %s,
                        api_model = %s,
                        provider = %s,
                        sub = %s,
                        badge = %s,
                        tone = %s,
                        required_plan = %s,
                        thinking_levels_json = %s,
                        default_effort = %s,
                        context_window = %s,
                        base_url = %s,
                        enabled = %s,
                        recommended = %s,
                        is_default = %s,
                        sort_order = %s,
                        source = %s,
                        updated_by = %s,
                        updated_at = %s
                    WHERE LOWER(model_id) = %s
                    """,
                    (
                        eff_name,
                        eff_api,
                        eff_prov,
                        eff_sub,
                        eff_badge,
                        eff_tone,
                        eff_plan,
                        eff_tl_json,
                        eff_effort,
                        eff_ctx,
                        eff_base,
                        eff_enabled,
                        eff_rec,
                        eff_def,
                        eff_sort,
                        eff_source,
                        clean_actor,
                        now_iso,
                        low_key,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO ta_model_catalog (
                        model_id, display_name, api_model, provider, sub, badge, tone,
                        required_plan, thinking_levels_json, default_effort, context_window,
                        base_url, enabled, recommended, is_default, sort_order, source,
                        updated_by, created_at, updated_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        stored_id,
                        eff_name,
                        eff_api,
                        eff_prov,
                        eff_sub,
                        eff_badge,
                        eff_tone,
                        eff_plan,
                        eff_tl_json,
                        eff_effort,
                        eff_ctx,
                        eff_base,
                        eff_enabled,
                        eff_rec,
                        eff_def,
                        eff_sort,
                        eff_source,
                        clean_actor,
                        created_at,
                        now_iso,
                    ),
                )
            saved = conn.execute(
                """
                SELECT model_id, display_name, api_model, provider, sub, badge, tone,
                       required_plan, thinking_levels_json, default_effort, context_window,
                       base_url, enabled, recommended, is_default, sort_order, source,
                       updated_by, created_at, updated_at
                FROM ta_model_catalog
                WHERE LOWER(model_id) = %s
                """,
                (low_key,),
            ).fetchone()
        return self._row_to_catalog_entry(saved)

    def set_model_catalog_enabled(
        self,
        model_id: str,
        enabled: bool,
        *,
        updated_by: str = "admin",
    ) -> dict[str, Any]:
        """Включает или скрывает модель в каталоге без потери её настроек."""
        return self.upsert_model_catalog_entry(
            model_id,
            enabled=bool(enabled),
            is_default=(False if not enabled else None),
            updated_by=updated_by,
        )

    def delete_model_catalog_entry(self, model_id: str) -> bool:
        """Удаляет пользовательскую запись модели из `ta_model_catalog`."""
        clean_low = str(model_id or "").strip().lower()
        if not clean_low:
            return False
        with self.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM ta_model_catalog WHERE LOWER(model_id) = %s",
                (clean_low,),
            )
        return bool(cur.rowcount and cur.rowcount > 0)
