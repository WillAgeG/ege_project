"""FastAPI роуты серверных расписаний (cron) и фоновых задач ИИ-помощника преподавателя."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from ..config import Settings
from ..teacher_agent import (
    SCHEDULE_PRESETS,
    STARTER_TEMPLATES,
    TeacherAgentAutomationRunner,
)
from ..teacher_agent.cron_utils import DEFAULT_TZ_NAME, SUPPORTED_TIMEZONES
from .ta_common import (
    _components,
    _resolve_and_assert_turn_model,
    _resolve_context,
    _translate_store_err,
)


class CreateScheduleRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=140)
    prompt: str = Field(..., min_length=1, max_length=8000)
    cronExpr: str | None = Field(default=None, max_length=120)
    delayMinutes: int | None = Field(default=None, ge=1, le=525600)
    runAtIso: str | None = Field(default=None, max_length=64)
    tzName: str | None = Field(default=None, max_length=64)
    projectId: str | None = Field(default=None, max_length=64)
    modelId: str | None = Field(default=None, max_length=64)
    permMode: str = Field(default="turbo", max_length=16)


class PatchScheduleRequest(BaseModel):
    action: str | None = Field(default=None, max_length=16)
    title: str | None = Field(default=None, min_length=1, max_length=140)
    prompt: str | None = Field(default=None, min_length=1, max_length=8000)
    cronExpr: str | None = Field(default=None, max_length=120)
    delayMinutes: int | None = Field(default=None, ge=1, le=525600)
    runAtIso: str | None = Field(default=None, max_length=64)
    tzName: str | None = Field(default=None, max_length=64)
    projectId: str | None = Field(default=None, max_length=64)
    clearProject: bool = False
    modelId: str | None = Field(default=None, max_length=64)
    active: bool | None = None


class LaunchBackgroundJobRequest(BaseModel):
    title: str = Field(default="", max_length=140)
    prompt: str = Field(..., min_length=1, max_length=8000)
    projectId: str | None = Field(default=None, max_length=64)
    modelId: str | None = Field(default=None, max_length=64)
    permMode: str = Field(default="turbo", max_length=16)
    forceLocal: bool = False


class RunNowRequest(BaseModel):
    forceLocal: bool = False


def _automation_runner(request: Request) -> TeacherAgentAutomationRunner:
    st = request.app.state
    runner: TeacherAgentAutomationRunner | None = getattr(st, "ta_automation_runner", None)
    if runner is None:
        store, tools, orch, cfg = _components(request)
        runner = TeacherAgentAutomationRunner(store, orch, cfg)
        runner.start()
        tools.attach_automation_runner(runner)
        st.ta_automation_runner = runner
    return runner


def register_automation_routes(router: APIRouter, settings: Settings) -> None:
    """Регистрирует эндпоинты `/api/teacher-agent/automations/*`."""

    @router.get("/automations")
    async def list_automations(request: Request, limit: int = Query(default=40, ge=1, le=100)) -> dict:
        store, _, _, cfg = _components(request)
        owner_id, scope, _ = _resolve_context(request, settings)
        schedules = store.list_scheduled_tasks(owner_id)
        jobs = store.list_background_jobs(owner_id, limit=limit)
        return {
            "ok": True,
            "scope": scope,
            "schedules": schedules,
            "jobs": jobs,
            "summary": store.summarize_automations(owner_id),
            "presets": list(SCHEDULE_PRESETS),
            "starterTemplates": list(STARTER_TEMPLATES),
            "timezones": list(SUPPORTED_TIMEZONES),
            "tzDefault": cfg.tz_name or DEFAULT_TZ_NAME,
        }

    @router.post("/automations/schedules")
    async def create_schedule(body: CreateScheduleRequest, request: Request) -> dict:
        store, _, _, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        runner = _automation_runner(request)
        resolved_mid, _, _ = _resolve_and_assert_turn_model(request, store, cfg, owner_id, body.modelId)
        eff_mid = resolved_mid or body.modelId
        try:
            sched = runner.create_schedule(
                owner_id,
                title=body.title,
                prompt=body.prompt,
                cron_expr=body.cronExpr,
                delay_minutes=body.delayMinutes,
                run_at_iso=body.runAtIso,
                tz_name=body.tzName,
                project_id=body.projectId,
                model_id=eff_mid,
                perm_mode=body.permMode,
            )
            return {
                "ok": True,
                "schedule": sched,
                "summary": store.summarize_automations(owner_id),
            }
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

    @router.patch("/automations/schedules/{schedule_id}")
    async def patch_schedule(schedule_id: str, body: PatchScheduleRequest, request: Request) -> dict:
        store, _, _, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        runner = _automation_runner(request)
        eff_mid = body.modelId
        if body.modelId:
            resolved_mid, _, _ = _resolve_and_assert_turn_model(request, store, cfg, owner_id, body.modelId)
            if resolved_mid is not None:
                eff_mid = resolved_mid
        try:
            res = runner.update_schedule(
                owner_id,
                schedule_id,
                action=body.action,
                title=body.title,
                prompt=body.prompt,
                cron_expr=body.cronExpr,
                delay_minutes=body.delayMinutes,
                run_at_iso=body.runAtIso,
                tz_name=body.tzName,
                project_id=body.projectId,
                clear_project=body.clearProject,
                model_id=eff_mid,
                active=body.active,
            )
            return {
                "ok": True,
                "schedule": None if res.get("deleted") else res,
                "deleted": bool(res.get("deleted")),
                "summary": store.summarize_automations(owner_id),
            }
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

    @router.delete("/automations/schedules/{schedule_id}")
    async def delete_schedule(schedule_id: str, request: Request) -> dict:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            deleted = store.delete_scheduled_task(owner_id, schedule_id)
            if not deleted:
                raise HTTPException(status_code=404, detail=f"Расписание «{schedule_id}» не найдено.")
            return {
                "ok": True,
                "deleted": True,
                "summary": store.summarize_automations(owner_id),
            }
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

    @router.post("/automations/schedules/{schedule_id}/run-now")
    async def run_schedule_now(
        schedule_id: str,
        request: Request,
        body: RunNowRequest | None = None,
    ) -> dict:
        store, _, _, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        runner = _automation_runner(request)
        force_local = bool(body.forceLocal) if body else False
        sched_row = store.get_scheduled_task(owner_id, schedule_id)
        if sched_row is None:
            raise HTTPException(status_code=404, detail=f"Расписание «{schedule_id}» не найдено.")
        _resolve_and_assert_turn_model(
            request,
            store,
            cfg,
            owner_id,
            sched_row.get("modelId"),
            force_local=force_local,
        )
        try:
            job, sched = await runner.trigger_schedule_now(
                owner_id,
                schedule_id,
                force_local=force_local,
            )
            return {
                "ok": True,
                "job": job,
                "schedule": sched,
                "summary": store.summarize_automations(owner_id),
            }
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

    @router.get("/automations/jobs")
    async def list_jobs(
        request: Request,
        status: str | None = Query(default=None),
        limit: int = Query(default=40, ge=1, le=100),
    ) -> dict:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        return {
            "ok": True,
            "jobs": store.list_background_jobs(owner_id, status=status, limit=limit),
            "summary": store.summarize_automations(owner_id),
        }

    @router.post("/automations/jobs")
    async def create_job(body: LaunchBackgroundJobRequest, request: Request) -> dict:
        store, _, _, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        runner = _automation_runner(request)
        clean_title = body.title.strip() or body.prompt.strip().splitlines()[0][:64]
        resolved_mid, _, _ = _resolve_and_assert_turn_model(
            request, store, cfg, owner_id, body.modelId, force_local=body.forceLocal
        )
        eff_mid = resolved_mid or body.modelId
        try:
            job = await runner.launch_job(
                owner_id,
                title=clean_title,
                prompt=body.prompt,
                kind="manual",
                project_id=body.projectId,
                model_id=eff_mid,
                perm_mode=body.permMode,
                force_local=body.forceLocal,
            )
            return {
                "ok": True,
                "job": job,
                "summary": store.summarize_automations(owner_id),
            }
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

    @router.get("/automations/jobs/{job_id}")
    async def get_job(job_id: str, request: Request) -> dict:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            job = store.get_background_job(owner_id, job_id)
            if job is None:
                raise HTTPException(status_code=404, detail=f"Фоновая задача «{job_id}» не найдена.")
            return {"ok": True, "job": job}
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

    @router.post("/automations/jobs/{job_id}/cancel")
    async def cancel_job(job_id: str, request: Request) -> dict:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        runner = _automation_runner(request)
        try:
            job = runner.cancel_job(owner_id, job_id)
            return {
                "ok": True,
                "job": job,
                "summary": store.summarize_automations(owner_id),
            }
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

    @router.delete("/automations/jobs/{job_id}")
    async def delete_job(job_id: str, request: Request) -> dict:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            deleted = store.delete_background_job(owner_id, job_id)
            if not deleted:
                raise HTTPException(status_code=404, detail=f"Фоновая задача «{job_id}» не найдена.")
            return {
                "ok": True,
                "deleted": True,
                "summary": store.summarize_automations(owner_id),
            }
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (LookupError, PermissionError) as exc:
            raise _translate_store_err(exc) from exc

    @router.post("/automations/tick")
    async def tick_automations(
        request: Request,
        body: RunNowRequest | None = None,
    ) -> dict:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        runner = _automation_runner(request)
        res = await runner.tick_due_schedules(
            force_local=bool(body.forceLocal) if body else False,
        )
        return {
            **res,
            "summary": store.summarize_automations(owner_id),
        }
