"""Роуты RAG-поиска, предложений в курсы, публикаций, объявлений, MCP и демо-стенда."""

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
    MCP_RESOURCE_CATEGORIES,
    SUBSCRIPTION_PLANS,
    apply_course_proposal,
    apply_publish_assignment,
    build_assignment_proposal,
    build_quota_summary,
    decorate_available_models,
    get_plan,
    handle_mcp_jsonrpc,
    list_mcp_resource_templates,
    list_mcp_resources,
    list_mcp_tools,
    list_paid_plans_public,
    read_mcp_resource,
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
    _resolve_and_assert_turn_model,
    _resolve_context,
    _safe_att_list,
    _translate_store_err,
    normalize_attachment_images,
)



def register_proposal_routes(router: APIRouter, settings: Settings) -> None:
    """Регистрирует эндпоинты RAG, предложений курсов, публикаций и MCP."""

    @router.post("/rag-search")
    async def system_rag_search_route(request: Request, payload: RagSearchRequest) -> dict[str, Any]:
        store, _, orch, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        return await run_system_rag_search(
            store=store,
            orchestrator=orch,
            owner_id=owner_id,
            query=payload.query,
            main_database_url=settings.database_url,
            limit=payload.limit,
            scope=payload.scope,
            include_proposal=payload.includeProposal,
        )

    @router.post("/task-proposal")
    async def task_proposal_route(request: Request, payload: TaskProposalRequest) -> dict[str, Any]:
        store, _, orch, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        eff_duration = payload.durationMin
        eff_topics = payload.topics
        eff_homework = payload.homework
        if (
            not eff_topics
            and orch is not None
            and not payload.forceLocal
            and (
                orch._assignment_generator_enabled()
                if hasattr(orch, "_assignment_generator_enabled")
                else getattr(orch, "_use_assignment_generator", False)
            )
            and getattr(orch.config, "enabled", False)
        ):
            eff_mid, _, _ = _resolve_and_assert_turn_model(
                request,
                store,
                cfg,
                owner_id,
                payload.model,
                force_local=bool(payload.forceLocal),
            )
            expanded = await orch.maybe_expand_assignment_args(
                {
                    "query": payload.query,
                    "course_query": payload.courseQuery,
                    "duration_min": eff_duration,
                    "homework": eff_homework,
                },
                owner_id=owner_id,
                message=payload.query,
                model_id=eff_mid,
                force_local=bool(payload.forceLocal),
            )
            eff_duration = expanded.get("duration_min", eff_duration)
            eff_topics = expanded.get("topics", eff_topics)
            eff_homework = expanded.get("homework", eff_homework)
        return build_assignment_proposal(
            store=store,
            owner_id=owner_id,
            query=payload.query,
            course_query=payload.courseQuery,
            duration_min=eff_duration,
            topics=eff_topics,
            homework=eff_homework,
        )

    @router.post("/course-proposals/apply")
    async def apply_course_proposal_route(request: Request, body: ApplyCourseProposalRequest) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            payload = body.model_dump()
            if (
                not payload.get("topicsPlan")
                and body.proposalKind == "assignment"
                and (body.action == "create_new_course" or body.placementMode == "new_topic")
                and body.sessionId
            ):
                stored_dc = store.get_session_message_proposal_draft(
                    body.sessionId,
                    owner_id=owner_id,
                    session_mode=body.sessionMode or "chat",
                    message_id=body.messageId or None,
                )
                stored_tp = stored_dc.get("topicsPlan") if isinstance(stored_dc, dict) else None
                if isinstance(stored_tp, list) and stored_tp:
                    stored_title = str(stored_dc.get("topicTitle") or "").strip()
                    req_title = str(body.topicTitle or "").strip()
                    if not req_title or not stored_title or req_title == stored_title:
                        payload["topicsPlan"] = stored_tp

            res = apply_course_proposal(
                store=store,
                owner_id=owner_id,
                payload=payload,
            )
            if body.sessionId and isinstance(res, dict) and res.get("ok"):
                applied_mem = {
                    "ok": True,
                    "action": res.get("action") or body.action,
                    "placementMode": res.get("placementMode") or body.placementMode,
                    "courseId": res.get("courseId") or body.courseId,
                    "courseTitle": res.get("courseTitle") or "",
                    "moduleId": res.get("moduleId") or body.moduleId,
                    "moduleTitle": res.get("moduleTitle") or body.moduleTitle,
                    "topicId": res.get("topicId") or body.topicId,
                    "topicTitle": res.get("topicTitle") or body.topicTitle,
                    "homeworkTopicId": res.get("homeworkTopicId") or "",
                    "homeworkTopicTitle": res.get("homeworkTopicTitle") or "",
                    "addedTopicsCount": len(res.get("addedTopics") or []),
                    "addedTopicIds": [
                        str(t["topicId"])
                        for t in (res.get("addedTopics") or [])
                        if isinstance(t, dict) and t.get("topicId")
                    ],
                    "stepTitle": res.get("stepTitle") or body.stepTitle,
                    "groupName": res.get("groupName") or body.groupName,
                    "tab": res.get("tab") or "program",
                    "summary": res.get("summary") or "",
                    "appliedAt": time.time(),
                }
                store.record_session_applied_practice(
                    body.sessionId,
                    owner_id=owner_id,
                    session_mode=body.sessionMode or "chat",
                    message_id=body.messageId or None,
                    applied=applied_mem,
                )
            return res
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

    @router.post("/publish-assignment/cancel")
    async def cancel_publish_assignment_route(
        request: Request, body: CancelPublishAssignmentRequest
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        info = store.cancel_chat_publish_preview(owner_id=owner_id, preview_key=body.previewKey)
        return {
            "ok": True,
            **info,
            "publicationsCount": len(store.list_publications(owner_id=owner_id)),
        }

    @router.post("/publish-assignment/revise")
    async def revise_publish_assignment_route(
        request: Request, body: RevisePublishAssignmentRequest
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        info = store.revise_chat_publish_preview(
            owner_id=owner_id,
            preview_key=body.previewKey,
            title=body.title,
            content_md=body.contentMd,
            deadline=body.deadline,
        )
        return {
            "ok": True,
            **info,
            "publicationsCount": len(store.list_publications(owner_id=owner_id)),
        }

    @router.post("/publish-assignment/apply")
    async def apply_publish_assignment_route(request: Request, body: ApplyPublishAssignmentRequest) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            payload = body.model_dump()
            if body.previewKey or body.previewToken:
                ok_prev, err_prev, prev_info = store.validate_chat_publish_preview(
                    owner_id=owner_id,
                    preview_key=body.previewKey,
                    preview_token=body.previewToken,
                    expected_version=body.expectedVersion,
                )
                if not ok_prev:
                    raise HTTPException(
                        status_code=409,
                        detail={
                            "error": err_prev,
                            "needsRefresh": True,
                            "currentVersion": (prev_info or {}).get("version"),
                            "publicationsCount": len(store.list_publications(owner_id=owner_id)),
                        },
                    )
                if (
                    isinstance(prev_info, dict)
                    and prev_info.get("status") == "published"
                    and isinstance(prev_info.get("publishedResult"), dict)
                ):
                    return {**prev_info["publishedResult"], "ok": True, "wasDuplicate": True}
                if isinstance(prev_info, dict):
                    if not str(payload.get("contentMd") or "").strip() and prev_info.get("contentMd"):
                        payload["contentMd"] = prev_info["contentMd"]
                    if not str(payload.get("title") or "").strip() and prev_info.get("title"):
                        payload["title"] = prev_info["title"]
                    if not str(payload.get("deadline") or "").strip() and prev_info.get("deadline"):
                        payload["deadline"] = prev_info["deadline"]
            if not body.topicId and body.proposalMessageId and body.sessionId:
                stored_dc = store.get_session_message_proposal_draft(
                    body.sessionId,
                    owner_id=owner_id,
                    session_mode=body.sessionMode or "chat",
                    message_id=body.proposalMessageId,
                )
                if isinstance(stored_dc, dict):
                    payload["proposalDraft"] = stored_dc
            res = apply_publish_assignment(
                store=store,
                owner_id=owner_id,
                payload=payload,
            )
            if body.previewKey and isinstance(res, dict) and res.get("ok"):
                pub_snap = {
                    k: res.get(k)
                    for k in (
                        "courseId",
                        "courseTitle",
                        "moduleId",
                        "moduleTitle",
                        "topicId",
                        "topicTitle",
                        "scope",
                        "groupName",
                        "publicationId",
                        "publication",
                        "courseUrl",
                        "tab",
                        "summary",
                    )
                }
                store.mark_chat_publish_preview_published(
                    owner_id=owner_id,
                    preview_key=body.previewKey,
                    preview_token=body.previewToken,
                    published_result=pub_snap,
                )
            if body.sessionId and isinstance(res, dict) and res.get("ok"):
                pub_mem = {
                    "ok": True,
                    "courseId": res.get("courseId") or body.courseId,
                    "courseTitle": res.get("courseTitle") or "",
                    "moduleId": res.get("moduleId") or body.moduleId,
                    "moduleTitle": res.get("moduleTitle") or "",
                    "topicId": res.get("topicId") or body.topicId,
                    "topicTitle": res.get("topicTitle") or "",
                    "scope": res.get("scope") or body.scope,
                    "groupName": res.get("groupName") or body.groupName,
                    "publicationId": res.get("publicationId") or "",
                    "courseUrl": res.get("courseUrl") or "",
                    "tab": "program",
                    "summary": res.get("summary") or "",
                }
                store.record_session_published_assignment(
                    body.sessionId,
                    owner_id=owner_id,
                    session_mode=body.sessionMode or "chat",
                    message_id=body.messageId or None,
                    published=pub_mem,
                )
            return res
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

    @router.post("/announcements/send-chat")
    async def send_announcement_chat_route(
        request: Request,
        body: SendAnnouncementChatRequest,
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, scope, user_info = _resolve_context(request, settings)
        sender_name = "Преподаватель (демо)"
        if scope == "workspace" and user_info:
            sender_name = str(user_info.get("name") or "Преподаватель")
        try:
            res = send_announcement_to_group_chat(
                store=store,
                owner_id=owner_id,
                payload=body.model_dump(),
                sender_name=sender_name,
            )
            if body.sessionId and isinstance(res, dict) and res.get("ok"):
                eff_cid = res.get("courseId") or body.courseId
                eff_grp = res.get("groupName") or body.groupName
                sent_meta = {
                    "ok": True,
                    "courseId": eff_cid,
                    "courseTitle": res.get("courseTitle") or "",
                    "groupName": eff_grp,
                    "displayName": res.get("displayName") or body.groupName,
                    "selectedGroupKey": f"{eff_cid}::{eff_grp}",
                    "topic": body.topic,
                    "eventDate": body.eventDate,
                    "deadline": body.deadline,
                    "body": (res.get("message") or {}).get("body") or body.body,
                    "messageId": (res.get("message") or {}).get("id") or "",
                    "summary": res.get("summary") or "",
                }
                store.record_session_sent_announcement(
                    body.sessionId,
                    owner_id=owner_id,
                    session_mode=body.sessionMode or "chat",
                    message_id=body.messageId or None,
                    sent=sent_meta,
                )
            return res
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

    @router.get("/mcp/tools")
    async def list_mcp_tools_route(request: Request, mode: str = Query(default="work")) -> dict[str, Any]:
        _components(request)
        _resolve_context(request, settings)
        return {"ok": True, "tools": list_mcp_tools(agent_mode=mode)}

    @router.get("/mcp/resources")
    async def list_mcp_resources_route(request: Request) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            res_list = list_mcp_resources(store, owner_id, include_ui_meta=True)
            tpl_list = list_mcp_resource_templates(include_ui_meta=True)
            return {
                "ok": True,
                "server": "vektor",
                "resources": res_list["resources"],
                "templates": tpl_list["resourceTemplates"],
                "categories": list(MCP_RESOURCE_CATEGORIES),
            }
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

    @router.get("/mcp/resources/read")
    async def read_mcp_resource_route(
        request: Request,
        uri: str = Query(..., min_length=1, max_length=256),
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            res = read_mcp_resource(store, owner_id, uri)
            first = (res.get("contents") or [{}])[0]
            return {
                "ok": True,
                "uri": first.get("uri") or uri,
                "mimeType": first.get("mimeType") or "text/markdown",
                "text": first.get("text") or "",
                "meta": res.get("meta") or {},
            }
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

    @router.post("/mcp")
    async def mcp_jsonrpc_route(request: Request) -> dict[str, Any]:
        _, tools, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            payload = await request.json()
        except Exception:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        return handle_mcp_jsonrpc(
            payload,
            tools=tools,
            owner_id=owner_id,
            request_id=f"req-{uuid.uuid4().hex[:8]}",
            trace_id=f"tr-{uuid.uuid4().hex[:8]}",
        )

    @router.post("/workspace/starter-course")
    async def create_starter_course(request: Request) -> dict[str, Any]:
        store, _, _, cfg = _components(request)
        owner_id, scope, user_info = _resolve_context(request, settings)
        if user_info is None or scope != "workspace":
            raise HTTPException(
                status_code=401 if user_info is None else 400,
                detail="Стартовый курс создаётся только в авторизованном личном кабинете преподавателя.",
            )
        existing = store.list_courses(owner_id=owner_id)
        if not existing:
            cid = f"ws-{uuid.uuid4().hex[:6]}"
            store.create_course(
                course_id=cid,
                title="Мой первый курс",
                description="Персональный курс преподавателя: теория, практика и задания с ИИ.",
                groups=["Группа-1"],
                owner_id=owner_id,
                template_steps=[
                    {
                        "id": f"{cid}-intro",
                        "kind": "theory",
                        "badge": "Модуль 1",
                        "title": "Вводное занятие и регламент курса",
                        "blocks": [{"type": "p", "text": "Изучите цели курса и требования к практическим заданиям."}],
                    },
                    {
                        "id": f"{cid}-check",
                        "kind": "practice",
                        "qtype": "single",
                        "badge": "Мини-проверка",
                        "title": "Контроль освоения темы",
                        "prompt": "Готовы приступить к выполнению практического задания?",
                        "options": ["Да, приступаю", "Нужна консультация"],
                        "answer": 0,
                    },
                ],
            )
            store.add_material(
                course_id=cid,
                doc_id=f"{cid}-manual",
                doc_title="Рабочая программа курса «Мой первый курс»",
                section="Практика 1",
                title="Базовая практика и критерии оценки",
                content_md="Выполните практическое задание, оформите решение и приложите краткий комментарий по результатам.",
                deliverable_format="Файл отчёта или исходный код (.sql / .py / .pdf)",
                rubric=[
                    {"name": "Корректность решения", "maxPoints": 6},
                    {"name": "Пояснение и оформление", "maxPoints": 4},
                ],
                priority=10,
            )
            now_dt = datetime.now(ZoneInfo(cfg.tz_name))
            lesson_date = now_dt.date()
            while lesson_date.weekday() >= 5:
                lesson_date += timedelta(days=1)
            store.create_lesson(
                course_id=cid,
                group_name="Группа-1",
                date_iso=lesson_date.isoformat(),
                start_time="10:00",
                end_time="11:30",
                topic="Вводная практика курса",
                kind="практика",
                room="аудитория А-101",
                owner_id=owner_id,
            )
        return _build_state_payload(store, cfg, owner_id, scope, user_info, dsh_worker=_dsh_worker(request, settings), settings=settings, request=request)

