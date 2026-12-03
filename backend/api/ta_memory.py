"""REST API долговременной памяти пользователя (`mem0ai`) и персональных инструкций."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from ..config import Settings
from ..teacher_agent.user_memory import UserMemoryService
from .ta_common import (
    _check_ta_rate_limit,
    _components,
    _resolve_context,
    _translate_store_err,
)


class MemorySettingsUpdateRequest(BaseModel):
    enabled: bool | None = None
    customInstructions: str | None = Field(default=None, max_length=3000)


class MemoryCreateRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=1000)
    infer: bool = False


class MemoryUpdateRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=1000)


class MemorySearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=500)
    limit: int = Field(default=8, ge=1, le=30)


def _get_memory_service(request: Request) -> UserMemoryService:
    store, _, orch, cfg = _components(request)
    svc = getattr(orch, "memory_service", None)
    if svc is None:
        svc = UserMemoryService(store, cfg)
        orch.memory_service = svc
    return svc


def register_memory_routes(router: APIRouter, settings: Settings) -> None:
    """Регистрирует эндпоинты `/api/teacher-agent/memory*`."""

    @router.get("/memory")
    async def get_user_memory(
        request: Request,
        limit: int = Query(default=200, ge=1, le=500),
    ) -> dict[str, Any]:
        owner_id, _, _ = _resolve_context(request, settings)
        svc = _get_memory_service(request)
        st = svc.get_settings(owner_id)
        memories = await svc.list_memories(owner_id, limit=limit)
        return {
            "ok": True,
            "enabled": bool(st["enabled"]),
            "customInstructions": str(st["customInstructions"]),
            "updatedAt": str(st["updatedAt"]),
            "memories": memories,
            "count": len(memories),
            "engine": "mem0ai",
            "llmReady": svc.has_live_llm(),
        }

    @router.patch("/memory/settings")
    async def patch_user_memory_settings(
        request: Request,
        body: MemorySettingsUpdateRequest,
    ) -> dict[str, Any]:
        owner_id, _, _ = _resolve_context(request, settings)
        _check_ta_rate_limit(request, owner_id, bucket="write")
        svc = _get_memory_service(request)
        updated = svc.update_settings(
            owner_id,
            enabled=body.enabled,
            custom_instructions=body.customInstructions,
        )
        return {
            "ok": True,
            **updated,
        }

    @router.post("/memory")
    async def create_user_memory(
        request: Request,
        body: MemoryCreateRequest,
    ) -> dict[str, Any]:
        owner_id, _, _ = _resolve_context(request, settings)
        _check_ta_rate_limit(request, owner_id, bucket="write")
        svc = _get_memory_service(request)
        try:
            added = await svc.add_manual_memory(
                owner_id,
                body.text,
                infer=bool(body.infer),
            )
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc
        memories = await svc.list_memories(owner_id, limit=200)
        return {
            "ok": True,
            "added": added,
            "memories": memories,
            "count": len(memories),
        }

    @router.put("/memory/{memory_id}")
    async def update_user_memory(
        request: Request,
        memory_id: str,
        body: MemoryUpdateRequest,
    ) -> dict[str, Any]:
        owner_id, _, _ = _resolve_context(request, settings)
        _check_ta_rate_limit(request, owner_id, bucket="write")
        svc = _get_memory_service(request)
        try:
            item = await svc.update_memory(owner_id, memory_id, body.text)
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc
        return {"ok": True, "item": item}

    @router.delete("/memory/{memory_id}")
    async def delete_user_memory(
        request: Request,
        memory_id: str,
    ) -> dict[str, Any]:
        owner_id, _, _ = _resolve_context(request, settings)
        _check_ta_rate_limit(request, owner_id, bucket="write")
        svc = _get_memory_service(request)
        try:
            await svc.delete_memory(owner_id, memory_id)
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc
        count = svc.store.count_user_memories(owner_id)
        return {"ok": True, "deletedId": memory_id, "count": count}

    @router.delete("/memory")
    async def clear_user_memory(request: Request) -> dict[str, Any]:
        owner_id, _, _ = _resolve_context(request, settings)
        _check_ta_rate_limit(request, owner_id, bucket="write")
        svc = _get_memory_service(request)
        await svc.clear_memories(owner_id)
        return {"ok": True, "count": 0}

    @router.post("/memory/search")
    async def search_user_memory(
        request: Request,
        body: MemorySearchRequest,
    ) -> dict[str, Any]:
        owner_id, _, _ = _resolve_context(request, settings)
        _check_ta_rate_limit(request, owner_id, bucket="chat")
        svc = _get_memory_service(request)
        if not body.query.strip():
            raise HTTPException(status_code=400, detail="Пустой поисковый запрос.")
        results = await svc.search_memories(owner_id, body.query, limit=body.limit)
        return {"ok": True, "results": results, "count": len(results)}
