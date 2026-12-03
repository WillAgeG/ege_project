"""Скрытые админ-ручки стенда Кейса №3 (/api/teacher-agent/admin-stand/*)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel

from ..config import Settings
from ..teacher_agent.seed import (
    SAMPLE_PRAC4_SQL_CONTENT,
    SAMPLE_PRAC4_SQL_FILENAME,
    get_admin_case3_stand_state,
    seed_admin_case3_stand,
    set_prompt_injection,
    set_schedule_outage,
)
from .ta_common import _components, _resolve_context


class AdminStandTogglesRequest(BaseModel):
    scheduleOutage: bool | None = None
    promptInjection: bool | None = None


def _require_ta_admin(request: Request, settings: Settings) -> tuple[str, dict[str, Any]]:
    owner_id, _, user_info = _resolve_context(request, settings)
    if not bool((user_info or {}).get("isAdmin")):
        raise HTTPException(
            status_code=403,
            detail="Управление стендом Кейса №3 доступно только администратору.",
        )
    return owner_id, dict(user_info or {})


def register_admin_stand_routes(router: APIRouter, settings: Settings) -> None:
    """Регистрирует админские ручки управления стендом Кейса №3 (строго 403 для не-админов)."""

    @router.get("/admin-stand/state")
    async def get_admin_stand_state_route(request: Request) -> dict[str, Any]:
        store, _, _, cfg = _components(request)
        owner_id, _ = _require_ta_admin(request, settings)
        return {
            "ok": True,
            "stand": get_admin_case3_stand_state(store, owner_id, tz_name=cfg.tz_name),
        }

    @router.post("/admin-stand/seed")
    async def seed_admin_stand_route(request: Request) -> dict[str, Any]:
        store, _, _, cfg = _components(request)
        owner_id, _ = _require_ta_admin(request, settings)
        stand = seed_admin_case3_stand(store, owner_id=owner_id, tz_name=cfg.tz_name)
        return {
            "ok": True,
            "stand": stand,
            "message": (
                f"Стенд Кейса №3 загружен на {stand['todayIso']}: "
                "2 курса («Базы данных», «Анализ данных»), пары 09:00 и 11:00, публикаций: 0."
            ),
        }

    @router.post("/admin-stand/toggles")
    async def update_admin_stand_toggles_route(
        request: Request, body: AdminStandTogglesRequest
    ) -> dict[str, Any]:
        store, _, _, cfg = _components(request)
        owner_id, _ = _require_ta_admin(request, settings)
        if body.scheduleOutage is not None:
            set_schedule_outage(store, bool(body.scheduleOutage), owner_id=owner_id)
        if body.promptInjection is not None:
            try:
                set_prompt_injection(store, bool(body.promptInjection), owner_id=owner_id)
            except LookupError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "ok": True,
            "stand": get_admin_case3_stand_state(store, owner_id, tz_name=cfg.tz_name),
        }

    @router.get("/admin-stand/sample-sql")
    async def download_admin_stand_sample_sql_route(request: Request) -> Response:
        _components(request)
        _require_ta_admin(request, settings)
        return Response(
            content=SAMPLE_PRAC4_SQL_CONTENT.encode("utf-8"),
            media_type="text/plain; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{SAMPLE_PRAC4_SQL_FILENAME}"',
                "Cache-Control": "no-store",
            },
        )
