"""Серверный раннер отложенных/cron-расписаний и фоновых задач ИИ-помощника преподавателя."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import logging
import re
import threading
import time
from typing import Any

from .activity_trace import sanitize_activity_trace
from .config import TeacherAgentConfig
from .cron_utils import (
    DEFAULT_TZ_NAME,
    compute_next_cron_utc,
    compute_once_run_utc,
    normalize_tz_name,
    parse_cron_expr,
)
from .store import TeacherAgentStore
from .subscriptions import (
    format_reset_countdown_ru,
    is_model_free_quota,
    is_model_unlocked,
    required_plan_for_model,
)

logger = logging.getLogger("vektor.ta.automation")

_BACKGROUND_WORK_TOOLS: dict[str, bool] = {
    "subagent": True,
    "subagentFork": True,
    "agentTeam": False,
    "workflow": True,
    "skills": True,
    "web": True,
    "askUser": False,
    "codeMode": True,
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso_utc(dt: datetime | None = None) -> str:
    cur = dt or _utc_now()
    if cur.tzinfo is None:
        cur = cur.replace(tzinfo=timezone.utc)
    else:
        cur = cur.astimezone(timezone.utc)
    return cur.strftime("%Y-%m-%dT%H:%M:%SZ")


def _compact_preview(text: str, max_len: int = 380) -> str:
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1].rstrip() + "…"


class TeacherAgentAutomationRunner:
    """Управляет жизненным циклом cron-расписаний и асинхронных фоновых задач."""

    def __init__(
        self,
        store: TeacherAgentStore,
        orchestrator: Any,
        config: TeacherAgentConfig,
        *,
        max_concurrency: int = 2,
    ) -> None:
        self.store = store
        self.orchestrator = orchestrator
        self.config = config
        self._max_concurrency = max(1, int(max_concurrency))
        self._loop: asyncio.AbstractEventLoop | None = None
        self._sem: asyncio.Semaphore | None = None
        self._sem_loop: asyncio.AbstractEventLoop | None = None
        self._tasks: dict[str, asyncio.Task[Any]] = {}
        self._lock = threading.Lock()
        self._stopped = False

    def _get_semaphore(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        if self._sem is None or self._sem_loop is not loop:
            self._sem = asyncio.Semaphore(self._max_concurrency)
            self._sem_loop = loop
        return self._sem

    def start(self) -> int:
        """Фиксирует event loop и помечает зависшие задачи после перезапуска сервера."""
        self._stopped = False
        try:
            self._loop = asyncio.get_running_loop()
            self._get_semaphore()
        except RuntimeError:
            self._loop = None
        return self.store.fail_stale_running_jobs(
            "Выполнение прервано из-за перезапуска сервера.",
            stale_after_sec=900,
        )

    async def stop(self) -> None:
        """Корректно отменяет активные фоновые задачи при остановке сервера."""
        self._stopped = True
        with self._lock:
            tasks = list(self._tasks.values())
            self._tasks.clear()
        for task in tasks:
            if not task.done():
                task.cancel()
        for task in tasks:
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass

    # ── Управление расписаниями ─────────────────────────────────────────────────

    def create_schedule(
        self,
        owner_id: str,
        *,
        title: str,
        prompt: str,
        cron_expr: str | None = None,
        delay_minutes: int | None = None,
        run_at_iso: str | None = None,
        tz_name: str | None = None,
        project_id: str | None = None,
        model_id: str | None = None,
        perm_mode: str = "turbo",
        now_utc: datetime | None = None,
    ) -> dict[str, Any]:
        eff_tz = normalize_tz_name(tz_name or self.config.tz_name or DEFAULT_TZ_NAME)
        clean_cron = re.sub(r"\s+", " ", str(cron_expr or "").strip())
        if clean_cron:
            parse_cron_expr(clean_cron)
            next_run_at = compute_next_cron_utc(clean_cron, tz_name=eff_tz, after_utc=now_utc)
            schedule_kind = "cron"
        elif delay_minutes is not None or (run_at_iso and str(run_at_iso).strip()):
            next_run_at = compute_once_run_utc(
                delay_minutes=delay_minutes,
                run_at_iso=run_at_iso,
                tz_name=eff_tz,
                now_utc=now_utc,
            )
            schedule_kind = "once"
            clean_cron = ""
        else:
            raise ValueError("Укажите cron-выражение (`cron_expr`) или время отложенного запуска (`delay_minutes`).")

        return self.store.create_scheduled_task(
            owner_id,
            title=title,
            prompt=prompt,
            schedule_kind=schedule_kind,
            cron_expr=clean_cron,
            tz_name=eff_tz,
            next_run_at=next_run_at,
            project_id=project_id,
            model_id=str(model_id or "").strip(),
            perm_mode=perm_mode,
            active=True,
        )

    def update_schedule(
        self,
        owner_id: str,
        schedule_id: str,
        *,
        action: str | None = None,
        title: str | None = None,
        prompt: str | None = None,
        cron_expr: str | None = None,
        delay_minutes: int | None = None,
        run_at_iso: str | None = None,
        tz_name: str | None = None,
        active: bool | None = None,
        project_id: str | None = None,
        clear_project: bool = False,
        model_id: str | None = None,
        now_utc: datetime | None = None,
    ) -> dict[str, Any]:
        cur = self.store.get_scheduled_task(owner_id, schedule_id)
        if cur is None:
            raise LookupError(f"Расписание «{schedule_id}» не найдено.")

        eff_action = str(action or "update").strip().lower()
        if eff_action == "delete":
            self.store.delete_scheduled_task(owner_id, schedule_id)
            return {"deleted": True, "id": schedule_id}

        eff_tz = normalize_tz_name(tz_name or cur["tzName"])
        new_active = active
        if eff_action == "pause":
            new_active = False
        elif eff_action == "resume":
            new_active = True

        new_kind: str | None = None
        new_cron: str | None = None
        new_next: str | None = None

        if cron_expr is not None and str(cron_expr).strip():
            clean_cron = re.sub(r"\s+", " ", str(cron_expr).strip())
            parse_cron_expr(clean_cron)
            new_kind = "cron"
            new_cron = clean_cron
            new_next = compute_next_cron_utc(clean_cron, tz_name=eff_tz, after_utc=now_utc)
        elif delay_minutes is not None or (run_at_iso and str(run_at_iso).strip()):
            new_kind = "once"
            new_cron = ""
            new_next = compute_once_run_utc(
                delay_minutes=delay_minutes,
                run_at_iso=run_at_iso,
                tz_name=eff_tz,
                now_utc=now_utc,
            )
        elif tz_name is not None and cur["scheduleKind"] == "cron" and cur["cronExpr"]:
            new_next = compute_next_cron_utc(cur["cronExpr"], tz_name=eff_tz, after_utc=now_utc)
        elif new_active is True and cur["scheduleKind"] == "cron" and cur["cronExpr"]:
            cur_next = cur.get("nextRunAt")
            now_iso = _iso_utc(now_utc)
            if not cur_next or str(cur_next) <= now_iso:
                new_next = compute_next_cron_utc(cur["cronExpr"], tz_name=eff_tz, after_utc=now_utc)

        updated = self.store.update_scheduled_task(
            owner_id,
            schedule_id,
            title=title,
            prompt=prompt,
            schedule_kind=new_kind,
            cron_expr=new_cron,
            tz_name=eff_tz if tz_name is not None else None,
            project_id=project_id,
            clear_project=clear_project,
            model_id=model_id,
            active=new_active,
            next_run_at=new_next,
        )
        if updated is None:
            raise LookupError(f"Расписание «{schedule_id}» не найдено.")
        return updated

    # ── Фоновые задачи ──────────────────────────────────────────────────────────

    def _prepare_job_record(
        self,
        owner_id: str,
        *,
        title: str,
        prompt: str,
        kind: str = "manual",
        schedule_id: str | None = None,
        project_id: str | None = None,
        model_id: str | None = None,
        perm_mode: str = "turbo",
    ) -> dict[str, Any]:
        clean_title = str(title or "").strip()[:140] or "Фоновая задача"
        clean_prompt = str(prompt or "").strip()[:8000]
        if not clean_prompt:
            raise ValueError("Укажите задание для фонового запуска.")
        eff_model = str(model_id or self.config.default_model_id or "gigachat3").strip()[:64] or "gigachat3"
        eff_perm = "turbo" if str(perm_mode or "turbo").strip().lower() == "review" else (
            str(perm_mode or "turbo").strip().lower() or "turbo"
        )
        prefix = "⏱" if kind == "scheduled" else "⚙"
        ws = self.store.create_work_session(
            owner_id=owner_id,
            title=f"{prefix} {clean_title}"[:100],
            perm_mode=eff_perm,
            model=eff_model,
            project_id=project_id,
        )
        return self.store.create_background_job(
            owner_id,
            title=clean_title,
            prompt=clean_prompt,
            kind=kind,
            schedule_id=schedule_id,
            project_id=ws.get("projectId") or project_id,
            session_id=ws["id"],
            model_id=eff_model,
            perm_mode=eff_perm,
            progress_label="В очереди…",
        )

    def _schedule_existing_job_on_loop(self, job_id: str, force_local: bool = False) -> asyncio.Task[Any]:
        if self._loop is None:
            try:
                self._loop = asyncio.get_running_loop()
            except RuntimeError:
                pass
        task = asyncio.create_task(
            self._execute_job(job_id, force_local=force_local),
            name=f"ta-bg-job-{job_id}",
        )
        with self._lock:
            self._tasks[job_id] = task
        return task

    def launch_job_threadsafe(
        self,
        owner_id: str,
        *,
        title: str,
        prompt: str,
        kind: str = "agent",
        schedule_id: str | None = None,
        project_id: str | None = None,
        model_id: str | None = None,
        perm_mode: str = "turbo",
        force_local: bool = False,
    ) -> dict[str, Any]:
        """Безопасно создаёт и ставит в фон задачу из рабочего потока (например MCP-моста) или из event loop."""
        job = self._prepare_job_record(
            owner_id,
            title=title,
            prompt=prompt,
            kind=kind,
            schedule_id=schedule_id,
            project_id=project_id,
            model_id=model_id,
            perm_mode=perm_mode,
        )
        try:
            running_loop = asyncio.get_running_loop()
        except RuntimeError:
            running_loop = None

        if running_loop is not None:
            self._loop = running_loop
            self._schedule_existing_job_on_loop(job["id"], force_local=force_local)
        elif self._loop is not None and not self._loop.is_closed() and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._schedule_existing_job_on_loop, job["id"], force_local)
        return job

    async def launch_job(
        self,
        owner_id: str,
        *,
        title: str,
        prompt: str,
        kind: str = "manual",
        schedule_id: str | None = None,
        project_id: str | None = None,
        model_id: str | None = None,
        perm_mode: str = "turbo",
        force_local: bool = False,
    ) -> dict[str, Any]:
        """Асинхронно создаёт и сразу ставит в выполнение фоновую задачу."""
        self._loop = asyncio.get_running_loop()
        job = self._prepare_job_record(
            owner_id,
            title=title,
            prompt=prompt,
            kind=kind,
            schedule_id=schedule_id,
            project_id=project_id,
            model_id=model_id,
            perm_mode=perm_mode,
        )
        self._schedule_existing_job_on_loop(job["id"], force_local=force_local)
        return job

    async def run_job_by_id(self, job_id: str, *, force_local: bool = False) -> dict[str, Any]:
        """Выполняет ранее поставленную в очередь задачу до завершения (удобно в тестах и воркерах)."""
        return await self._execute_job(job_id, force_local=force_local)

    async def wait_job(self, job_id: str, *, timeout: float = 30.0) -> dict[str, Any] | None:
        with self._lock:
            task = self._tasks.get(job_id)
        if task is not None and not task.done():
            await asyncio.wait_for(asyncio.shield(task), timeout=timeout)
        return self.store.get_background_job(None, job_id)

    async def _execute_job(self, job_id: str, *, force_local: bool = False) -> dict[str, Any]:
        sem = self._get_semaphore()
        t0 = time.monotonic()
        try:
            async with sem:
                job = self.store.get_background_job(None, job_id)
                if job is None:
                    return {"ok": False, "error": "Задача удалена."}
                if job["status"] == "cancelled":
                    return job

                owner_id = job["ownerId"]
                session_id = job.get("sessionId")
                started_iso = _iso_utc()
                self.store.update_background_job(
                    job_id,
                    status="running",
                    started_at=started_iso,
                    progress_label="Запускаю агента…",
                )

                eff_model = str(job.get("modelId") or self.config.default_model_id or "gigachat3").strip() or "gigachat3"
                if not force_local and getattr(getattr(self.orchestrator, "config", None), "enforce_subscriptions", False):
                    live_cat = (
                        self.orchestrator._resolve_live_catalog()
                        if hasattr(self.orchestrator, "_resolve_live_catalog")
                        else None
                    )
                    plan_overrides = getattr(live_cat, "required_plans", None) if live_cat is not None else None
                    sub = self.store.get_subscription(owner_id)
                    if not is_model_unlocked(eff_model, sub.get("planId"), plan_overrides=plan_overrides):
                        req = required_plan_for_model(eff_model, plan_overrides=plan_overrides)
                        err_msg = (
                            f"Модель «{eff_model}» доступна на тарифе «{req['name']}» ({req['priceFormatted']}/мес). "
                            "Фоновый запуск отменён."
                        )
                        return self.store.update_background_job(
                            job_id,
                            status="failed",
                            progress_label="Требуется подписка",
                            output_preview=err_msg[:220],
                            error_text=err_msg,
                            duration_ms=max(1, int(round((time.monotonic() - t0) * 1000))),
                            finished_at=_iso_utc(),
                        )
                    model_prices = (
                        self.store.get_model_prices_overrides()
                        if hasattr(self.store, "get_model_prices_overrides")
                        else None
                    )
                    if not is_model_free_quota(eff_model, price_overrides=model_prices):
                        quota = self.store.get_owner_quota_summary(owner_id, sub=sub, model_prices=model_prices)
                        if quota.get("exceeded"):
                            win = str(quota.get("exceededWindow") or "7d")
                            countdown = format_reset_countdown_ru(quota.get("resetInSec"))
                            win_label = "5-часовой" if win == "5h" else "недельный"
                            err_msg = (
                                f"Исчерпан {win_label} лимит тарифа «{quota['planName']}». Лимит обновится через {countdown}."
                                if countdown
                                else f"Исчерпан {win_label} лимит тарифа «{quota['planName']}»."
                            )
                            return self.store.update_background_job(
                                job_id,
                                status="failed",
                                progress_label="Лимит квоты исчерпан",
                                output_preview=err_msg[:220],
                                error_text=err_msg,
                                duration_ms=max(1, int(round((time.monotonic() - t0) * 1000))),
                                finished_at=_iso_utc(),
                            )

                if session_id:
                    try:
                        self.store.add_work_message(
                            session_id,
                            owner_id=owner_id,
                            role="user",
                            content=job["prompt"],
                            meta={"backgroundJobId": job_id, "scheduleId": job.get("scheduleId")},
                        )
                    except (LookupError, PermissionError, ValueError):
                        session_id = None

                proj_ctx: dict[str, Any] | None = None
                if job.get("projectId"):
                    try:
                        proj_ctx = self.store.get_work_project(
                            str(job["projectId"]),
                            owner_id=owner_id,
                            include_file_contents=True,
                        )
                    except (LookupError, PermissionError):
                        proj_ctx = None

                last_progress_ts = 0.0

                def _on_event(ev: dict[str, Any]) -> None:
                    nonlocal last_progress_ts
                    if not isinstance(ev, dict):
                        return
                    ev_type = str(ev.get("type") or "")
                    label = ""
                    if ev_type == "status":
                        label = str(ev.get("label") or "").strip()
                    elif ev_type == "step":
                        st = ev.get("step") if isinstance(ev.get("step"), dict) else {}
                        label = str(st.get("label") or st.get("title") or "").strip()
                    if not label:
                        return
                    now_m = time.monotonic()
                    if now_m - last_progress_ts < 0.65:
                        return
                    last_progress_ts = now_m
                    try:
                        cur_row = self.store.get_background_job(None, job_id)
                        if cur_row and cur_row["status"] == "running":
                            self.store.update_background_job(job_id, progress_label=label[:160])
                    except Exception:
                        pass

                res = await self.orchestrator.handle_message(
                    message=job["prompt"],
                    owner_id=owner_id,
                    history=[],
                    active_draft_id=None,
                    selected_course=proj_ctx.get("courseId") if isinstance(proj_ctx, dict) else None,
                    force_local=force_local,
                    agent_mode="work",
                    perm_mode=job.get("permMode") or "turbo",
                    work_tools=dict(_BACKGROUND_WORK_TOOLS),
                    project_context=proj_ctx,
                    session_memory=None,
                    model_id=job.get("modelId") or None,
                    session_id=session_id,
                    on_event=_on_event,
                )

                cur_after = self.store.get_background_job(None, job_id)
                if cur_after and cur_after["status"] == "cancelled":
                    return cur_after

                dur_ms = max(1, int(round((time.monotonic() - t0) * 1000)))
                finished_iso = _iso_utc()
                ok = bool(isinstance(res, dict) and res.get("ok", False))
                reply_text = str((res or {}).get("reply") or (res or {}).get("error") or ("Готово." if ok else "Ошибка выполнения."))
                preview = _compact_preview(reply_text)

                if session_id and isinstance(res, dict):
                    try:
                        draft_obj = res.get("draft")
                        next_draft = draft_obj.get("id") if isinstance(draft_obj, dict) else None
                        meta = {
                            "origQuery": job["prompt"][:2000],
                            "traceId": res.get("traceId") or "",
                            "presentation": res.get("presentation") or None,
                            "pdfDocument": res.get("pdfDocument") or None,
                            "generatedFiles": res.get("generatedFiles") or [],
                            "hasDraft": bool(res.get("draft") or res.get("preview")),
                            "toolsCalled": res.get("toolsCalled") or [],
                            "scheduleCard": res.get("scheduleCard") or None,
                            "searchCard": res.get("searchCard") or None,
                            "requirementsCard": res.get("requirementsCard") or None,
                            "courseProposal": res.get("courseProposal") or None,
                            "publishProposal": res.get("publishProposal") or None,
                            "announcementProposal": res.get("announcementProposal") or None,
                            "reviewCard": res.get("reviewCard") or None,
                            "dshWorker": res.get("dshWorker") or None,
                            "activityTrace": sanitize_activity_trace(res.get("activityTrace")),
                            "backgroundJobId": job_id,
                            "scheduleId": job.get("scheduleId"),
                        }
                        self.store.add_work_message(
                            session_id,
                            owner_id=owner_id,
                            role="assistant",
                            content=reply_text,
                            model_label=str(res.get("modelUsed") or job.get("modelId") or ""),
                            tools_called=res.get("toolsCalled") or [],
                            sources=res.get("sources") or [],
                            meta=meta,
                            active_draft_id=next_draft,
                            status="completed" if ok else "active",
                        )
                    except (LookupError, PermissionError, ValueError):
                        pass

                final_status = "completed" if ok else "failed"
                updated = self.store.update_background_job(
                    job_id,
                    status=final_status,
                    progress_label="Готово" if ok else "Ошибка выполнения",
                    output_preview=preview,
                    result_text=reply_text if ok else "",
                    error_text="" if ok else reply_text[:2000],
                    duration_ms=dur_ms,
                    finished_at=finished_iso,
                )
                if job.get("scheduleId"):
                    self.store.update_scheduled_task_last_result(
                        str(job["scheduleId"]),
                        last_status=final_status,
                        last_summary=preview[:200],
                        session_id=session_id,
                    )
                return updated or {"ok": ok, "id": job_id, "status": final_status}
        except asyncio.CancelledError:
            dur_ms = max(1, int(round((time.monotonic() - t0) * 1000)))
            job = self.store.get_background_job(None, job_id)
            self.store.update_background_job(
                job_id,
                status="cancelled",
                progress_label="Отменено",
                duration_ms=dur_ms,
                finished_at=_iso_utc(),
            )
            if job and job.get("scheduleId"):
                self.store.update_scheduled_task_last_result(
                    str(job["scheduleId"]),
                    last_status="cancelled",
                    last_summary="Отменено пользователем",
                )
            raise
        except Exception as exc:
            logger.exception("Background job %s failed: %s", job_id, exc)
            dur_ms = max(1, int(round((time.monotonic() - t0) * 1000)))
            job = self.store.get_background_job(None, job_id)
            err_msg = f"Ошибка фонового выполнения: {type(exc).__name__}: {exc}"
            updated = self.store.update_background_job(
                job_id,
                status="failed",
                progress_label="Ошибка выполнения",
                error_text=err_msg[:2000],
                duration_ms=dur_ms,
                finished_at=_iso_utc(),
            )
            if job and job.get("scheduleId"):
                self.store.update_scheduled_task_last_result(
                    str(job["scheduleId"]),
                    last_status="failed",
                    last_summary=err_msg[:200],
                )
            return updated or {"ok": False, "id": job_id, "status": "failed", "error": err_msg}
        finally:
            with self._lock:
                self._tasks.pop(job_id, None)

    def cancel_job(self, owner_id: str, job_id: str) -> dict[str, Any]:
        cur = self.store.get_background_job(owner_id, job_id)
        if cur is None:
            raise LookupError(f"Фоновая задача «{job_id}» не найдена.")
        if cur["status"] in ("queued", "running"):
            updated = self.store.update_background_job(
                job_id,
                status="cancelled",
                progress_label="Отменено пользователем",
                finished_at=_iso_utc(),
            )
            with self._lock:
                task = self._tasks.get(job_id)
            if task is not None and not task.done():
                try:
                    running_loop = asyncio.get_running_loop()
                except RuntimeError:
                    running_loop = None
                if running_loop is task.get_loop():
                    task.cancel()
                elif self._loop is not None and not self._loop.is_closed():
                    self._loop.call_soon_threadsafe(task.cancel)
            dsh_worker = getattr(self.orchestrator, "dsh_worker", None)
            if dsh_worker is not None and cur.get("sessionId") and hasattr(dsh_worker, "cancel_turn"):
                try:
                    dsh_worker.cancel_turn(owner_id, str(cur["sessionId"]))
                except Exception:
                    pass
            return updated or cur
        return cur

    async def cancel_owner_jobs(self, owner_id: str, *, wait_timeout: float = 2.0) -> int:
        """Отменяет активные и поставленные в очередь фоновые задачи указанного владельца."""
        clean_owner = str(owner_id or "").strip()
        if not clean_owner:
            return 0
        running_jobs = self.store.list_background_jobs(clean_owner, status="running", limit=100)
        queued_jobs = self.store.list_background_jobs(clean_owner, status="queued", limit=100)
        active_jobs = running_jobs + queued_jobs

        cancelled_tasks: list[asyncio.Task[Any]] = []
        cancelled_count = 0
        dsh_worker = getattr(self.orchestrator, "dsh_worker", None)

        try:
            running_loop = asyncio.get_running_loop()
        except RuntimeError:
            running_loop = None

        seen_ids: set[str] = set()
        for job in active_jobs:
            jid = str(job.get("id") or "").strip()
            if not jid or jid in seen_ids:
                continue
            seen_ids.add(jid)
            with self._lock:
                task = self._tasks.get(jid)
            if task is not None and not task.done():
                if running_loop is task.get_loop():
                    task.cancel()
                elif self._loop is not None and not self._loop.is_closed():
                    self._loop.call_soon_threadsafe(task.cancel)
                cancelled_tasks.append(task)
                cancelled_count += 1
            elif job.get("status") in ("queued", "running"):
                cancelled_count += 1

            sid = str(job.get("sessionId") or "").strip()
            if dsh_worker is not None and sid and hasattr(dsh_worker, "cancel_turn"):
                try:
                    dsh_worker.cancel_turn(clean_owner, sid)
                except Exception:
                    pass

        if cancelled_tasks:
            try:
                await asyncio.wait_for(
                    asyncio.gather(*cancelled_tasks, return_exceptions=True),
                    timeout=max(0.1, float(wait_timeout)),
                )
            except (asyncio.TimeoutError, Exception):
                pass
        return cancelled_count

    # ── Триггер расписаний ─────────────────────────────────────────────────────

    async def trigger_schedule_now(
        self,
        owner_id: str,
        schedule_id: str,
        *,
        force_local: bool = False,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        sched = self.store.get_scheduled_task(owner_id, schedule_id)
        if sched is None:
            raise LookupError(f"Расписание «{schedule_id}» не найдено.")
        job = await self.launch_job(
            owner_id,
            title=sched["title"],
            prompt=sched["prompt"],
            kind="scheduled",
            schedule_id=sched["id"],
            project_id=sched.get("projectId"),
            model_id=sched.get("modelId") or None,
            perm_mode=sched.get("permMode") or "turbo",
            force_local=force_local,
        )
        updated_sched = self.store.mark_scheduled_task_triggered(
            sched["id"],
            last_run_at=_iso_utc(),
            last_job_id=job["id"],
            update_next_run=False,
            last_status="running",
            session_id=job.get("sessionId"),
        )
        return job, (updated_sched or sched)

    def trigger_schedule_now_threadsafe(
        self,
        owner_id: str,
        schedule_id: str,
        *,
        force_local: bool = False,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        sched = self.store.get_scheduled_task(owner_id, schedule_id)
        if sched is None:
            raise LookupError(f"Расписание «{schedule_id}» не найдено.")
        job = self.launch_job_threadsafe(
            owner_id,
            title=sched["title"],
            prompt=sched["prompt"],
            kind="scheduled",
            schedule_id=sched["id"],
            project_id=sched.get("projectId"),
            model_id=sched.get("modelId") or None,
            perm_mode=sched.get("permMode") or "turbo",
            force_local=force_local,
        )
        updated_sched = self.store.mark_scheduled_task_triggered(
            sched["id"],
            last_run_at=_iso_utc(),
            last_job_id=job["id"],
            update_next_run=False,
            last_status="running",
            session_id=job.get("sessionId"),
        )
        return job, (updated_sched or sched)

    async def tick_due_schedules(
        self,
        *,
        now_utc: datetime | None = None,
        force_local: bool = False,
    ) -> dict[str, Any]:
        eff_now = now_utc or _utc_now()
        now_iso = _iso_utc(eff_now)
        due = self.store.list_due_scheduled_tasks(now_iso, limit=25)
        job_ids: list[str] = []
        triggered_ids: list[str] = []

        for sched in due:
            try:
                if sched["scheduleKind"] == "cron" and sched.get("cronExpr"):
                    next_run = compute_next_cron_utc(
                        sched["cronExpr"],
                        tz_name=sched.get("tzName") or DEFAULT_TZ_NAME,
                        after_utc=eff_now,
                    )
                    next_active = True
                else:
                    next_run = None
                    next_active = False

                claimed = self.store.claim_due_scheduled_task(
                    sched["id"],
                    now_iso,
                    next_run_at=next_run,
                    active=next_active,
                    last_status="running",
                )
                if claimed is None:
                    continue

                job = self._prepare_job_record(
                    claimed["ownerId"],
                    title=claimed["title"],
                    prompt=claimed["prompt"],
                    kind="scheduled",
                    schedule_id=claimed["id"],
                    project_id=claimed.get("projectId"),
                    model_id=claimed.get("modelId") or None,
                    perm_mode=claimed.get("permMode") or "turbo",
                )
                self.store.attach_scheduled_task_job(
                    claimed["id"],
                    last_job_id=job["id"],
                    session_id=job.get("sessionId"),
                )
                self._schedule_existing_job_on_loop(job["id"], force_local=force_local)
                job_ids.append(job["id"])
                triggered_ids.append(claimed["id"])
            except Exception as exc:
                logger.warning("Failed to trigger scheduled task %s: %s", sched.get("id"), exc)

        return {
            "ok": True,
            "checkedAt": now_iso,
            "triggeredCount": len(triggered_ids),
            "scheduleIds": triggered_ids,
            "jobIds": job_ids,
        }
