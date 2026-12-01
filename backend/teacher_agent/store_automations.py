"""PostgreSQL-миксин хранилища расписаний (`ta_scheduled_tasks`) и фоновых задач (`ta_background_jobs`)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
import uuid

from .cron_utils import DEFAULT_TZ_NAME, describe_cron_ru, normalize_tz_name
from .store_common import _utc_iso


class _StoreAutomationsMixin:
    """CRUD для серверных cron-расписаний и фоновых задач ИИ-помощника преподавателя."""

    _VALID_SCHEDULE_KINDS = frozenset({"cron", "once"})
    _VALID_JOB_KINDS = frozenset({"manual", "scheduled", "agent"})
    _VALID_JOB_STATUSES = frozenset({"queued", "running", "completed", "failed", "cancelled"})

    def _row_to_schedule(self, row: dict[str, Any]) -> dict[str, Any]:
        kind = str(row["schedule_kind"] or "cron")
        expr = str(row["cron_expr"] or "")
        tz_name = str(row["tz_name"] or DEFAULT_TZ_NAME)
        human = (
            describe_cron_ru(expr, tz_name)
            if kind == "cron" and expr
            else "Одноразовый отложенный запуск"
        )
        return {
            "id": row["id"],
            "ownerId": row["owner_id"],
            "title": row["title"],
            "prompt": row["prompt"],
            "scheduleKind": kind,
            "cronExpr": expr,
            "cronHuman": human,
            "tzName": tz_name,
            "projectId": row["project_id"],
            "sessionId": row["session_id"],
            "modelId": row["model_id"] or "",
            "permMode": row["perm_mode"] or "turbo",
            "active": bool(row["active"]),
            "nextRunAt": row["next_run_at"],
            "lastRunAt": row["last_run_at"],
            "lastJobId": row["last_job_id"],
            "lastStatus": row["last_status"] or "",
            "lastSummary": row["last_summary"] or "",
            "runCount": int(row["run_count"] or 0),
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    def _row_to_job(self, row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "ownerId": row["owner_id"],
            "scheduleId": row["schedule_id"],
            "title": row["title"],
            "prompt": row["prompt"],
            "kind": row["kind"] or "manual",
            "status": row["status"] or "queued",
            "projectId": row["project_id"],
            "sessionId": row["session_id"],
            "modelId": row["model_id"] or "",
            "permMode": row["perm_mode"] or "turbo",
            "progressLabel": row["progress_label"] or "",
            "outputPreview": row["output_preview"] or "",
            "resultText": row["result_text"] or "",
            "errorText": row["error_text"] or "",
            "durationMs": int(row["duration_ms"] or 0),
            "createdAt": row["created_at"],
            "startedAt": row["started_at"],
            "finishedAt": row["finished_at"],
            "updatedAt": row["updated_at"],
        }

    # ── Расписания (ta_scheduled_tasks) ─────────────────────────────────────────

    def create_scheduled_task(
        self,
        owner_id: str,
        *,
        title: str,
        prompt: str,
        schedule_kind: str = "cron",
        cron_expr: str = "",
        tz_name: str = DEFAULT_TZ_NAME,
        next_run_at: str | None = None,
        project_id: str | None = None,
        model_id: str = "",
        perm_mode: str = "turbo",
        active: bool = True,
        schedule_id: str | None = None,
    ) -> dict[str, Any]:
        clean_kind = str(schedule_kind or "cron").strip().lower()
        if clean_kind not in self._VALID_SCHEDULE_KINDS:
            raise ValueError(f"Недопустимый тип расписания: {schedule_kind}")
        clean_title = str(title or "").strip()[:140]
        clean_prompt = str(prompt or "").strip()[:8000]
        if not clean_title:
            raise ValueError("Укажите название расписания.")
        if not clean_prompt:
            raise ValueError("Укажите инструкцию для агента.")
        sid = (schedule_id or f"sched-{uuid.uuid4().hex[:8]}").strip()
        eff_tz = normalize_tz_name(tz_name)
        eff_proj = str(project_id).strip() if isinstance(project_id, str) and project_id.strip() else None
        eff_perm = "turbo" if str(perm_mode or "turbo").strip().lower() == "review" else (
            str(perm_mode or "turbo").strip().lower() if str(perm_mode or "").strip().lower() in self._VALID_PERM_MODES else "turbo"
        )
        now = _utc_iso()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO ta_scheduled_tasks (
                    id, owner_id, title, prompt, schedule_kind, cron_expr, tz_name,
                    project_id, session_id, model_id, perm_mode, active,
                    next_run_at, last_run_at, last_job_id, last_status, last_summary,
                    run_count, created_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NULL, %s, %s, %s, %s, NULL, NULL, '', '', 0, %s, %s)
                """,
                (
                    sid,
                    owner_id,
                    clean_title,
                    clean_prompt,
                    clean_kind,
                    str(cron_expr or "").strip(),
                    eff_tz,
                    eff_proj,
                    str(model_id or "").strip()[:64],
                    eff_perm,
                    1 if active else 0,
                    next_run_at,
                    now,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM ta_scheduled_tasks WHERE id = %s", (sid,)).fetchone()
            assert row is not None
            return self._row_to_schedule(row)

    def list_scheduled_tasks(
        self,
        owner_id: str,
        *,
        active_only: bool = False,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        where_parts = ["owner_id = %s"]
        params: list[Any] = [owner_id]
        if active_only:
            where_parts.append("active = 1")
        params.append(max(1, min(int(limit), 200)))
        with self.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM ta_scheduled_tasks
                WHERE {' AND '.join(where_parts)}
                ORDER BY active DESC, updated_at DESC, seq_id DESC
                LIMIT %s
                """,
                params,
            ).fetchall()
            return [self._row_to_schedule(r) for r in rows]

    def get_scheduled_task(self, owner_id: str, schedule_id: str) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM ta_scheduled_tasks WHERE id = %s",
                (str(schedule_id or "").strip(),),
            ).fetchone()
            if not row:
                return None
            if row["owner_id"] != owner_id:
                raise PermissionError(f"Нет прав доступа к расписанию «{schedule_id}».")
            return self._row_to_schedule(row)

    def update_scheduled_task(
        self,
        owner_id: str,
        schedule_id: str,
        *,
        title: str | None = None,
        prompt: str | None = None,
        schedule_kind: str | None = None,
        cron_expr: str | None = None,
        tz_name: str | None = None,
        project_id: str | None = None,
        clear_project: bool = False,
        model_id: str | None = None,
        active: bool | None = None,
        next_run_at: str | None = None,
        clear_next_run: bool = False,
    ) -> dict[str, Any] | None:
        with self.transaction() as conn:
            cur = self.get_scheduled_task(owner_id, schedule_id)
            if cur is None:
                return None
            new_title = str(title).strip()[:140] if title is not None else cur["title"]
            new_prompt = str(prompt).strip()[:8000] if prompt is not None else cur["prompt"]
            if not new_title:
                raise ValueError("Название расписания не может быть пустым.")
            if not new_prompt:
                raise ValueError("Инструкция расписания не может быть пустой.")
            new_kind = str(schedule_kind).strip().lower() if schedule_kind is not None else cur["scheduleKind"]
            if new_kind not in self._VALID_SCHEDULE_KINDS:
                raise ValueError(f"Недопустимый тип расписания: {new_kind}")
            new_cron = str(cron_expr).strip() if cron_expr is not None else cur["cronExpr"]
            new_tz = normalize_tz_name(tz_name) if tz_name is not None else cur["tzName"]
            if clear_project:
                new_proj = None
            elif project_id is not None:
                new_proj = str(project_id).strip() or None
            else:
                new_proj = cur["projectId"]
            new_model = str(model_id).strip()[:64] if model_id is not None else cur["modelId"]
            new_active = (1 if active else 0) if active is not None else (1 if cur["active"] else 0)
            if clear_next_run:
                new_next = None
            elif next_run_at is not None:
                new_next = next_run_at
            else:
                new_next = cur["nextRunAt"]
            now = _utc_iso()
            conn.execute(
                """
                UPDATE ta_scheduled_tasks
                SET title = %s, prompt = %s, schedule_kind = %s, cron_expr = %s, tz_name = %s,
                    project_id = %s, model_id = %s, active = %s, next_run_at = %s, updated_at = %s
                WHERE id = %s AND owner_id = %s
                """,
                (
                    new_title,
                    new_prompt,
                    new_kind,
                    new_cron,
                    new_tz,
                    new_proj,
                    new_model,
                    new_active,
                    new_next,
                    now,
                    schedule_id,
                    owner_id,
                ),
            )
            return self.get_scheduled_task(owner_id, schedule_id)

    def delete_scheduled_task(self, owner_id: str, schedule_id: str) -> bool:
        with self.transaction() as conn:
            cur = self.get_scheduled_task(owner_id, schedule_id)
            if cur is None:
                return False
            conn.execute(
                "DELETE FROM ta_scheduled_tasks WHERE id = %s AND owner_id = %s",
                (schedule_id, owner_id),
            )
            return True

    def list_due_scheduled_tasks(self, now_utc_iso: str, *, limit: int = 20) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM ta_scheduled_tasks
                WHERE active = 1 AND next_run_at IS NOT NULL AND next_run_at != '' AND next_run_at <= %s
                ORDER BY next_run_at ASC
                LIMIT %s
                """,
                (str(now_utc_iso), max(1, min(int(limit), 100))),
            ).fetchall()
            return [self._row_to_schedule(r) for r in rows]

    def claim_due_scheduled_task(
        self,
        schedule_id: str,
        now_utc_iso: str,
        *,
        next_run_at: str | None,
        active: bool,
        last_status: str = "running",
    ) -> dict[str, Any] | None:
        now = _utc_iso()
        with self.transaction() as conn:
            row = conn.execute(
                """
                SELECT * FROM ta_scheduled_tasks
                WHERE id = %s AND active = 1 AND next_run_at IS NOT NULL AND next_run_at != '' AND next_run_at <= %s
                FOR UPDATE SKIP LOCKED
                """,
                (str(schedule_id or "").strip(), str(now_utc_iso)),
            ).fetchone()
            if not row:
                return None
            conn.execute(
                """
                UPDATE ta_scheduled_tasks
                SET last_run_at = %s,
                    last_status = %s,
                    next_run_at = %s,
                    active = %s,
                    run_count = run_count + 1,
                    updated_at = %s
                WHERE id = %s
                """,
                (now_utc_iso, last_status, next_run_at, 1 if active else 0, now, row["id"]),
            )
            updated = conn.execute("SELECT * FROM ta_scheduled_tasks WHERE id = %s", (row["id"],)).fetchone()
            return self._row_to_schedule(updated) if updated else None

    def attach_scheduled_task_job(
        self,
        schedule_id: str,
        *,
        last_job_id: str,
        session_id: str | None = None,
    ) -> None:
        now = _utc_iso()
        with self.transaction() as conn:
            if session_id is not None:
                conn.execute(
                    """
                    UPDATE ta_scheduled_tasks
                    SET last_job_id = %s, session_id = %s, updated_at = %s
                    WHERE id = %s
                    """,
                    (str(last_job_id), session_id, now, str(schedule_id)),
                )
            else:
                conn.execute(
                    """
                    UPDATE ta_scheduled_tasks
                    SET last_job_id = %s, updated_at = %s
                    WHERE id = %s
                    """,
                    (str(last_job_id), now, str(schedule_id)),
                )

    def mark_scheduled_task_triggered(
        self,
        schedule_id: str,
        *,
        last_run_at: str,
        last_job_id: str,
        next_run_at: str | None = None,
        update_next_run: bool = True,
        active: bool | None = None,
        last_status: str = "running",
        session_id: str | None = None,
    ) -> dict[str, Any] | None:
        now = _utc_iso()
        with self.transaction() as conn:
            row = conn.execute("SELECT * FROM ta_scheduled_tasks WHERE id = %s", (schedule_id,)).fetchone()
            if not row:
                return None
            new_next = next_run_at if update_next_run else row["next_run_at"]
            new_active = (1 if active else 0) if active is not None else int(row["active"] or 0)
            new_sess = session_id if session_id is not None else row["session_id"]
            conn.execute(
                """
                UPDATE ta_scheduled_tasks
                SET last_run_at = %s, last_job_id = %s, last_status = %s, next_run_at = %s,
                    active = %s, session_id = %s, run_count = run_count + 1, updated_at = %s
                WHERE id = %s
                """,
                (last_run_at, last_job_id, last_status, new_next, new_active, new_sess, now, schedule_id),
            )
            updated = conn.execute("SELECT * FROM ta_scheduled_tasks WHERE id = %s", (schedule_id,)).fetchone()
            return self._row_to_schedule(updated) if updated else None

    def update_scheduled_task_last_result(
        self,
        schedule_id: str,
        *,
        last_status: str,
        last_summary: str = "",
        session_id: str | None = None,
    ) -> None:
        now = _utc_iso()
        with self.transaction() as conn:
            if session_id is not None:
                conn.execute(
                    """
                    UPDATE ta_scheduled_tasks
                    SET last_status = %s, last_summary = %s, session_id = %s, updated_at = %s
                    WHERE id = %s
                    """,
                    (str(last_status or ""), str(last_summary or "")[:300], session_id, now, schedule_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE ta_scheduled_tasks
                    SET last_status = %s, last_summary = %s, updated_at = %s
                    WHERE id = %s
                    """,
                    (str(last_status or ""), str(last_summary or "")[:300], now, schedule_id),
                )

    # ── Фоновые задачи (ta_background_jobs) ─────────────────────────────────────

    def create_background_job(
        self,
        owner_id: str,
        *,
        title: str,
        prompt: str,
        kind: str = "manual",
        schedule_id: str | None = None,
        project_id: str | None = None,
        session_id: str | None = None,
        model_id: str = "",
        perm_mode: str = "turbo",
        progress_label: str = "В очереди…",
        job_id: str | None = None,
    ) -> dict[str, Any]:
        clean_kind = str(kind or "manual").strip().lower()
        if clean_kind not in self._VALID_JOB_KINDS:
            clean_kind = "manual"
        clean_title = str(title or "").strip()[:140] or "Фоновая задача"
        clean_prompt = str(prompt or "").strip()[:8000]
        if not clean_prompt:
            raise ValueError("Укажите описание задачи для фонового запуска.")
        jid = (job_id or f"job-{uuid.uuid4().hex[:8]}").strip()
        eff_proj = str(project_id).strip() if isinstance(project_id, str) and project_id.strip() else None
        eff_sess = str(session_id).strip() if isinstance(session_id, str) and session_id.strip() else None
        eff_sched = str(schedule_id).strip() if isinstance(schedule_id, str) and schedule_id.strip() else None
        eff_perm = "turbo" if str(perm_mode or "turbo").strip().lower() == "review" else (
            str(perm_mode or "turbo").strip().lower() if str(perm_mode or "").strip().lower() in self._VALID_PERM_MODES else "turbo"
        )
        now = _utc_iso()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO ta_background_jobs (
                    id, owner_id, schedule_id, title, prompt, kind, status,
                    project_id, session_id, model_id, perm_mode,
                    progress_label, output_preview, result_text, error_text, duration_ms,
                    created_at, started_at, finished_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, 'queued', %s, %s, %s, %s, %s, '', '', '', 0, %s, NULL, NULL, %s)
                """,
                (
                    jid,
                    owner_id,
                    eff_sched,
                    clean_title,
                    clean_prompt,
                    clean_kind,
                    eff_proj,
                    eff_sess,
                    str(model_id or "").strip()[:64],
                    eff_perm,
                    str(progress_label or "В очереди…")[:160],
                    now,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM ta_background_jobs WHERE id = %s", (jid,)).fetchone()
            assert row is not None
            return self._row_to_job(row)

    def list_background_jobs(
        self,
        owner_id: str,
        *,
        status: str | None = None,
        limit: int = 40,
    ) -> list[dict[str, Any]]:
        where_parts = ["owner_id = %s"]
        params: list[Any] = [owner_id]
        clean_st = str(status or "").strip().lower()
        if clean_st and clean_st in self._VALID_JOB_STATUSES:
            where_parts.append("status = %s")
            params.append(clean_st)
        params.append(max(1, min(int(limit), 100)))
        with self.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM ta_background_jobs
                WHERE {' AND '.join(where_parts)}
                ORDER BY
                    CASE WHEN status IN ('running', 'queued') THEN 0 ELSE 1 END ASC,
                    created_at DESC,
                    seq_id DESC
                LIMIT %s
                """,
                params,
            ).fetchall()
            return [self._row_to_job(r) for r in rows]

    def get_background_job(self, owner_id: str | None, job_id: str) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM ta_background_jobs WHERE id = %s",
                (str(job_id or "").strip(),),
            ).fetchone()
            if not row:
                return None
            if owner_id is not None and row["owner_id"] != owner_id:
                raise PermissionError(f"Нет прав доступа к фоновой задаче «{job_id}».")
            return self._row_to_job(row)

    def update_background_job(
        self,
        job_id: str,
        *,
        status: str | None = None,
        session_id: str | None = None,
        progress_label: str | None = None,
        output_preview: str | None = None,
        result_text: str | None = None,
        error_text: str | None = None,
        duration_ms: int | None = None,
        started_at: str | None = None,
        finished_at: str | None = None,
    ) -> dict[str, Any] | None:
        now = _utc_iso()
        with self.transaction() as conn:
            row = conn.execute("SELECT * FROM ta_background_jobs WHERE id = %s", (job_id,)).fetchone()
            if not row:
                return None
            new_status = str(status).strip().lower() if status is not None else row["status"]
            if new_status not in self._VALID_JOB_STATUSES:
                raise ValueError(f"Недопустимый статус фоновой задачи: {status}")
            new_sess = session_id if session_id is not None else row["session_id"]
            new_prog = str(progress_label)[:160] if progress_label is not None else row["progress_label"]
            new_prev = str(output_preview)[:600] if output_preview is not None else row["output_preview"]
            new_res = str(result_text)[:40000] if result_text is not None else row["result_text"]
            new_err = str(error_text)[:2000] if error_text is not None else row["error_text"]
            new_dur = max(0, int(duration_ms)) if duration_ms is not None else int(row["duration_ms"] or 0)
            new_start = started_at if started_at is not None else row["started_at"]
            new_fin = finished_at if finished_at is not None else row["finished_at"]
            conn.execute(
                """
                UPDATE ta_background_jobs
                SET status = %s, session_id = %s, progress_label = %s, output_preview = %s,
                    result_text = %s, error_text = %s, duration_ms = %s,
                    started_at = %s, finished_at = %s, updated_at = %s
                WHERE id = %s
                """,
                (
                    new_status,
                    new_sess,
                    new_prog,
                    new_prev,
                    new_res,
                    new_err,
                    new_dur,
                    new_start,
                    new_fin,
                    now,
                    job_id,
                ),
            )
            updated = conn.execute("SELECT * FROM ta_background_jobs WHERE id = %s", (job_id,)).fetchone()
            return self._row_to_job(updated) if updated else None

    def delete_background_job(self, owner_id: str, job_id: str) -> bool:
        with self.transaction() as conn:
            cur = self.get_background_job(owner_id, job_id)
            if cur is None:
                return False
            if cur["status"] in ("queued", "running"):
                raise ValueError("Сначала остановите выполняющуюся фоновую задачу.")
            conn.execute(
                "DELETE FROM ta_background_jobs WHERE id = %s AND owner_id = %s",
                (job_id, owner_id),
            )
            return True

    def fail_stale_running_jobs(
        self,
        reason: str = "Прервано при перезапуске сервера",
        *,
        stale_after_sec: int | None = None,
    ) -> int:
        now = _utc_iso()
        with self.transaction() as conn:
            if stale_after_sec is not None and int(stale_after_sec) > 0:
                cutoff_dt = datetime.now(timezone.utc) - timedelta(seconds=int(stale_after_sec))
                rows = conn.execute(
                    "SELECT id, updated_at FROM ta_background_jobs WHERE status IN ('queued', 'running') FOR UPDATE"
                ).fetchall()
                stale_ids: list[str] = []
                for row in rows:
                    raw_ts = str(row.get("updated_at") or "").strip()
                    if raw_ts.endswith("Z"):
                        raw_ts = raw_ts[:-1] + "+00:00"
                    try:
                        row_dt = datetime.fromisoformat(raw_ts) if raw_ts else None
                        if row_dt is not None and row_dt.tzinfo is None:
                            row_dt = row_dt.replace(tzinfo=timezone.utc)
                    except ValueError:
                        row_dt = None
                    if row_dt is None or row_dt <= cutoff_dt:
                        stale_ids.append(str(row["id"]))
                if not stale_ids:
                    return 0
                cur = conn.execute(
                    """
                    UPDATE ta_background_jobs
                    SET status = 'failed',
                        progress_label = %s,
                        error_text = %s,
                        finished_at = COALESCE(finished_at, %s),
                        updated_at = %s
                    WHERE id = ANY(%s)
                    """,
                    (reason[:160], reason[:2000], now, now, stale_ids),
                )
                return int(cur.rowcount or 0)

            cur = conn.execute(
                """
                UPDATE ta_background_jobs
                SET status = 'failed',
                    progress_label = %s,
                    error_text = %s,
                    finished_at = COALESCE(finished_at, %s),
                    updated_at = %s
                WHERE status IN ('queued', 'running')
                """,
                (reason[:160], reason[:2000], now, now),
            )
            return int(cur.rowcount or 0)

    def summarize_automations(self, owner_id: str) -> dict[str, int]:
        with self.connection() as conn:
            s_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_schedules,
                    COALESCE(SUM(CASE WHEN active = 1 THEN 1 ELSE 0 END), 0) AS active_schedules
                FROM ta_scheduled_tasks
                WHERE owner_id = %s
                """,
                (owner_id,),
            ).fetchone()
            j_row = conn.execute(
                """
                SELECT
                    COALESCE(SUM(CASE WHEN status IN ('queued', 'running') THEN 1 ELSE 0 END), 0) AS running_jobs,
                    COALESCE(SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END), 0) AS completed_jobs,
                    COALESCE(SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END), 0) AS failed_jobs,
                    COUNT(*) AS total_jobs
                FROM ta_background_jobs
                WHERE owner_id = %s
                """,
                (owner_id,),
            ).fetchone()
            return {
                "totalSchedules": int(s_row["total_schedules"] or 0) if s_row else 0,
                "activeSchedules": int(s_row["active_schedules"] or 0) if s_row else 0,
                "runningJobs": int(j_row["running_jobs"] or 0) if j_row else 0,
                "completedJobs": int(j_row["completed_jobs"] or 0) if j_row else 0,
                "failedJobs": int(j_row["failed_jobs"] or 0) if j_row else 0,
                "totalJobs": int(j_row["total_jobs"] or 0) if j_row else 0,
            }
