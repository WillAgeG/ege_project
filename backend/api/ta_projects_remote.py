"""Роуты рабочих проектов и подключений внешних источников (Google Drive / GitHub)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import json
import os
import re
import sys
import time
from typing import Any, Callable
import uuid
from zoneinfo import ZoneInfo

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import StreamingResponse

from ..config import Settings
from ..pally import PallyClient, PallyError
from ..yookassa import YooKassaClient, YooKassaError
from ..teacher_agent import (
    SUBSCRIPTION_PLANS,
    apply_course_proposal,
    apply_publish_assignment,
    build_assignment_proposal,
    build_quota_summary,
    decorate_available_models,
    get_plan,
    handle_mcp_jsonrpc,
    list_mcp_tools,
    list_paid_plans_public,
    run_system_rag_search,
    send_announcement_to_group_chat,
)
from ..teacher_agent.activity_trace import TurnActivityCollector
from ..teacher_agent.remote_sources import (
    RemoteSourceError,
    gdrive_import_source,
    gdrive_list_files,
    github_import_repo,
    github_list_repos,
    refresh_gdrive_access_token_if_needed,
)
from .auth_docs import RateLimiter, client_ip, current_user, public_base_url, sanitize_next_url
from .ta_common import (
    AppendSessionEntryRequest,
    ApplyCourseProposalRequest,
    ApplyPublishAssignmentRequest,
    CancelPublishAssignmentRequest,
    ChatRequest,
    RevisePublishAssignmentRequest,
    CreateChatSessionRequest,
    CreateWorkProjectRequest,
    CreateWorkSessionRequest,
    DemoTogglesRequest,
    DshApprovalResolveRequest,
    DshQuestionAnswerRequest,
    DshWorkerRunRequest,
    EmbeddingsRequest,
    PatchChatSessionRequest,
    PatchWorkProjectRequest,
    PatchWorkSessionRequest,
    RagSearchRequest,
    RemoteDisconnectRequest,
    RemoteGDriveImportRequest,
    RemoteGitHubImportRequest,
    ReorderItemsRequest,
    ReorderWorkSessionsRequest,
    RewindSessionRequest,
    SendAnnouncementChatRequest,
    SessionMessageRequest,
    SpeechRequest,
    SubscriptionCheckoutRequest,
    TaskProposalRequest,
    _assert_model_subscription_allowed,
    _build_assistant_meta,
    _build_state_payload,
    _components,
    _dsh_worker,
    _is_subscription_demo_allowed,
    _resolve_context,
    _safe_att_list,
    _translate_store_err,
    normalize_attachment_images,
)



def register_projects_remote_routes(router: APIRouter, settings: Settings) -> None:
    """Регистрирует эндпоинты рабочих проектов и импорта из внешних источников."""

    @router.get("/work-projects")
    async def list_work_projects(request: Request) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        return {"ok": True, "projects": store.list_work_projects(owner_id=owner_id)}

    @router.post("/work-projects")
    async def create_work_project(request: Request, body: CreateWorkProjectRequest) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            proj = store.create_work_project(
                owner_id=owner_id,
                title=body.title,
                description=body.description,
                instructions=body.instructions,
                course_id=body.courseId,
                color=body.color,
                source_mode=body.sourceMode,
                files=body.files,
                remote_config=body.remoteConfig,
                is_pinned=body.isPinned,
            )
            return {"ok": True, "project": proj}
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

    def _remote_tokens_and_transport(store: Any, tools: Any, owner_id: str) -> tuple[str, str, Any]:
        gd_conn = store.get_remote_connection(owner_id, "gdrive", include_tokens=True)
        transport = getattr(tools, "_remote_http_transport", None)
        gd_tok = refresh_gdrive_access_token_if_needed(
            gd_conn,
            client_id=settings.google.client_id,
            client_secret=settings.google.client_secret,
            store=store,
            owner_id=owner_id,
            transport=transport,
        )
        gh_conn = store.get_remote_connection(owner_id, "github", include_tokens=True)
        gh_tok = str((gh_conn or {}).get("accessToken") or "")
        return gd_tok, gh_tok, transport

    @router.get("/remote/status")
    async def get_remote_status(request: Request) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        return {
            "ok": True,
            "connections": store.list_remote_connections(owner_id),
            "oauth": {
                "google": bool(settings.google.enabled),
                "github": bool(settings.github.enabled),
            },
        }

    @router.post("/remote/disconnect")
    async def disconnect_remote_provider(request: Request, body: RemoteDisconnectRequest) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        removed = store.delete_remote_connection(owner_id, body.provider)
        return {
            "ok": True,
            "removed": removed,
            "connections": store.list_remote_connections(owner_id),
        }

    @router.get("/remote/gdrive/files")
    async def list_remote_gdrive_files(
        request: Request,
        folder_id: str = Query(default="", max_length=120),
        q: str = Query(default="", max_length=120),
        limit: int = Query(default=25, ge=1, le=50),
    ) -> dict[str, Any]:
        store, tools, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        gd_tok, _, transport = _remote_tokens_and_transport(store, tools, owner_id)
        try:
            res = await asyncio.to_thread(
                gdrive_list_files,
                access_token=gd_tok,
                folder_id=folder_id,
                query=q,
                limit=limit,
                transport=transport,
            )
            return res
        except RemoteSourceError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    @router.post("/remote/gdrive/import")
    async def import_remote_gdrive(request: Request, body: RemoteGDriveImportRequest) -> dict[str, Any]:
        store, tools, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        gd_tok, _, transport = _remote_tokens_and_transport(store, tools, owner_id)
        try:
            res = await asyncio.to_thread(
                gdrive_import_source,
                url_or_id=body.urlOrId,
                access_token=gd_tok,
                transport=transport,
            )
            return res
        except RemoteSourceError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    @router.get("/remote/github/repos")
    async def list_remote_github_repos(
        request: Request,
        q: str = Query(default="", max_length=120),
        limit: int = Query(default=25, ge=1, le=50),
    ) -> dict[str, Any]:
        store, tools, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        _, gh_tok, transport = _remote_tokens_and_transport(store, tools, owner_id)
        try:
            res = await asyncio.to_thread(
                github_list_repos,
                access_token=gh_tok,
                query=q,
                limit=limit,
                transport=transport,
            )
            return res
        except RemoteSourceError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    @router.post("/remote/github/import")
    async def import_remote_github(request: Request, body: RemoteGitHubImportRequest) -> dict[str, Any]:
        store, tools, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        _, gh_tok, transport = _remote_tokens_and_transport(store, tools, owner_id)
        try:
            res = await asyncio.to_thread(
                github_import_repo,
                repo_ref=body.repo,
                branch=body.branch,
                subpath=body.subpath,
                access_token=gh_tok,
                transport=transport,
            )
            return res
        except RemoteSourceError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    @router.post("/work-projects/reorder")
    async def reorder_work_projects_route(
        request: Request, body: ReorderItemsRequest
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        projects = store.reorder_work_projects(body.orderedIds, owner_id=owner_id)
        return {"ok": True, "projects": projects}

    @router.get("/work-projects/{project_id}")
    async def get_work_project(request: Request, project_id: str) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            proj = store.get_work_project(project_id, owner_id=owner_id)
            if not proj:
                raise LookupError(f"Проект «{project_id}» не найден.")
            sessions = store.list_work_sessions(owner_id=owner_id, project_id=project_id)
            return {"ok": True, "project": proj, "sessions": sessions}
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

    @router.patch("/work-projects/{project_id}")
    async def patch_work_project(
        request: Request, project_id: str, body: PatchWorkProjectRequest
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            proj = store.update_work_project(
                project_id,
                owner_id=owner_id,
                title=body.title,
                description=body.description,
                instructions=body.instructions,
                course_id=body.courseId,
                clear_course=body.clearCourse,
                color=body.color,
                source_mode=body.sourceMode,
                files=body.files,
                remote_config=body.remoteConfig,
                is_pinned=body.isPinned,
            )
            return {"ok": True, "project": proj}
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

    @router.post("/work-projects/{project_id}/sync-remote")
    async def sync_work_project_remote(request: Request, project_id: str) -> dict[str, Any]:
        store, tools, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            cur = store.get_work_project(project_id, owner_id=owner_id, include_file_contents=True)
            if not cur:
                raise LookupError(f"Проект «{project_id}» не найден.")
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

        rc = dict(cur.get("remoteConfig") or {})
        gd_tok, gh_tok, transport = _remote_tokens_and_transport(store, tools, owner_id)
        existing_map = dict(cur.get("filesContent") or {})
        merged: dict[str, dict[str, Any]] = {
            name: {"name": name, "content": content, "size": len(str(content).encode("utf-8", errors="ignore"))}
            for name, content in existing_map.items()
        }
        synced_any = False

        if isinstance(rc.get("gdrive"), dict) and (rc["gdrive"].get("url") or rc["gdrive"].get("id")):
            try:
                gd_ref = str(rc["gdrive"].get("url") or rc["gdrive"].get("id"))
                gd_res = await asyncio.to_thread(
                    gdrive_import_source,
                    url_or_id=gd_ref,
                    access_token=gd_tok,
                    transport=transport,
                )
                rc["gdrive"] = gd_res["source"]
                for f in gd_res.get("files") or []:
                    merged[f["name"]] = f
                synced_any = True
            except RemoteSourceError as exc:
                raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

        if isinstance(rc.get("github"), dict) and (rc["github"].get("repo") or rc["github"].get("url")):
            try:
                gh_ref = str(rc["github"].get("repo") or rc["github"].get("url"))
                gh_res = await asyncio.to_thread(
                    github_import_repo,
                    repo_ref=gh_ref,
                    branch=str(rc["github"].get("branch") or ""),
                    subpath=str(rc["github"].get("subpath") or ""),
                    access_token=gh_tok,
                    transport=transport,
                )
                rc["github"] = gh_res["source"]
                for f in gh_res.get("files") or []:
                    merged[f["name"]] = f
                synced_any = True
            except RemoteSourceError as exc:
                raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

        if not synced_any:
            raise HTTPException(status_code=400, detail="У проекта не настроены источники Google Drive или GitHub.")

        updated = store.update_work_project(
            project_id,
            owner_id=owner_id,
            files=list(merged.values()),
            remote_config=rc,
        )
        return {"ok": True, "project": updated}

    @router.delete("/work-projects/{project_id}")
    async def delete_work_project(request: Request, project_id: str) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            store.delete_work_project(project_id, owner_id=owner_id)
            return {"ok": True, "deletedId": project_id}
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

