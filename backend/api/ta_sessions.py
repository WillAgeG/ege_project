"""Роуты состояния ИИ-помощника, аудио/RAG/чат-сессий, рабочих проектов и трасс."""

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
from ..teacher_agent.doc_extract import (
    MAX_DOCUMENT_UPLOAD_BYTES,
    extract_document_bytes,
    is_binary_document_filename,
)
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
    _acquire_ta_inflight,
    _assert_model_subscription_allowed,
    _build_assistant_meta,
    _build_state_payload,
    _check_ta_rate_limit,
    _components,
    _dsh_worker,
    _is_subscription_demo_allowed,
    _resolve_and_assert_turn_model,
    _resolve_context,
    _safe_att_list,
    _sanitize_public_turn_result,
    _translate_store_err,
    normalize_attachment_images,
)

from .ta_dsh_billing import register_dsh_billing_routes
from .ta_projects_remote import register_projects_remote_routes
from .ta_proposals import register_proposal_routes


async def _run_work_dsh_turn(
    worker: Any,
    *,
    owner_id: str,
    session_id: str,
    prompt: str,
    attachment_text: str | None = None,
    attachment_filename: str | None = None,
    attachment_images: list[dict[str, Any]] | None = None,
    perm_mode: str = "turbo",
    project_context: dict[str, Any] | None = None,
    on_event: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Запускает изолированный шаг DeepSeek Harness для рабочей задачи и возвращает ответ в формате чата."""
    staged: dict[str, str] = {}
    eff_prompt = str(prompt or "").strip()
    if attachment_text:
        fname = str(attachment_filename or "attachment.txt").strip() or "attachment.txt"
        staged[fname] = attachment_text
        if fname not in eff_prompt:
            eff_prompt = f"{eff_prompt}\n\n(Файл `{fname}` сохранён в текущей директории `./`.)".strip()
    img_names = [
        str(img.get("name") or f"photo-{idx + 1}.jpg")
        for idx, img in enumerate(attachment_images or [])
        if isinstance(img, dict)
    ]
    if img_names:
        if on_event is not None:
            try:
                on_event({"type": "status", "stage": "thinking", "label": "Анализирую изображение…"})
            except Exception:
                pass
        eff_prompt = (
            f"{eff_prompt}\n\n(Изображения: {', '.join(img_names)} переданы мультимодально и сохранены в `./`.)"
        ).strip()

    hint_parts: list[str] = []
    seed_files: dict[str, str] | None = None
    if isinstance(project_context, dict):
        if project_context.get("title"):
            hint_parts.append(f"Проект: {project_context['title']}")
        if project_context.get("instructions"):
            hint_parts.append(str(project_context["instructions"]))
        rc = project_context.get("remoteConfig")
        if isinstance(rc, dict):
            gd = rc.get("gdrive")
            if isinstance(gd, dict) and (gd.get("id") or gd.get("url")):
                hint_parts.append(
                    f"Google Drive проекта: {gd.get('name') or gd.get('id')} ({gd.get('url') or ''})"
                )
            gh = rc.get("github")
            if isinstance(gh, dict) and gh.get("repo"):
                hint_parts.append(f"GitHub проекта: {gh['repo']} (ветка {gh.get('branch') or 'main'})")
        if isinstance(project_context.get("filesContent"), dict) and project_context["filesContent"]:
            seed_files = project_context["filesContent"]
            hint_parts.append("Файлы проекта: " + ", ".join(seed_files.keys()))

    out = await worker.run_session_turn(
        owner_id=owner_id,
        session_id=session_id,
        prompt=eff_prompt,
        files=staged or None,
        seed_files=seed_files,
        attachment_images=attachment_images,
        system_hint="\n".join(hint_parts),
        perm_mode=perm_mode,
        on_event=on_event,
    )
    ok = bool(out.get("ok"))
    reply = str(out.get("finalResponse") or "").strip() if ok else ""
    if not ok:
        reply = str(out.get("error") or "Не удалось выполнить задачу в песочнице DeepSeek Harness.")
    return {
        "ok": ok,
        "mode": "dsh_worker",
        "reply": reply or "Готово.",
        "error": out.get("error") or "",
        "toolsCalled": ["deepseek_harness_sandbox"],
        "sources": [],
        "dshWorker": {
            "provider": out.get("provider"),
            "model": out.get("model"),
            "profile": out.get("profile"),
            "finishReason": out.get("finishReason"),
            "durationMs": out.get("durationMs", 0),
            "workspaceFiles": out.get("workspaceFiles") or [],
            "eventsCount": out.get("eventsCount", 0),
            "usage": out.get("usage") or {},
            "costUsd": float(out.get("costUsd") or 0.0),
            "costRub": float(out.get("costRub") or 0.0),
        },
        "usage": out.get("usage") or {},
        "costUsd": float(out.get("costUsd") or 0.0),
        "costRub": float(out.get("costRub") or 0.0),
    }


def _format_sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _iter_word_chunks(text: str) -> tuple[list[str], float]:
    raw = str(text or "")
    if not raw:
        return [], 0.0
    tokens = re.findall(r"\S+\s*|\s+", raw)
    if not tokens:
        return [raw], 0.0
    n = len(tokens)
    group = max(6, min(18, (n // 16) or 1))
    chunks = ["".join(tokens[i : i + group]) for i in range(0, n, group)]
    return chunks, 0.0


def _build_sse_response(
    *,
    sid: str,
    run_turn: Callable[[Callable[[dict[str, Any]], None]], Any],
    finalize: Callable[[dict[str, Any]], dict[str, Any]],
    on_cancel: Callable[[], None] | None = None,
    on_finish: Callable[[], None] | None = None,
) -> StreamingResponse:
    async def event_stream():
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        loop = asyncio.get_running_loop()
        collector = TurnActivityCollector()
        streamed_parts: list[str] = []

        def push_ev(ev: dict[str, Any]) -> None:
            if not isinstance(ev, dict):
                return
            ev_type = str(ev.get("type") or "")
            if ev_type == "delta":
                try:
                    loop.call_soon_threadsafe(q.put_nowait, ev)
                except RuntimeError:
                    pass
                return
            auto_chk = collector.record_event(ev)
            try:
                loop.call_soon_threadsafe(q.put_nowait, ev)
                if auto_chk:
                    loop.call_soon_threadsafe(
                        q.put_nowait,
                        {"type": "checklist", "items": auto_chk},
                    )
            except RuntimeError:
                pass

        def _render_sse_event(ev: dict[str, Any]) -> str | None:
            ev_type = str(ev.get("type") or "")
            if ev_type == "delta":
                chunk = str(ev.get("text") or "")
                if not chunk:
                    return None
                streamed_parts.append(chunk)
                return _format_sse("delta", {"text": chunk})
            if ev_type in {"status", "step", "checklist", "approval_request", "approval_resolved", "user_question", "user_question_resolved"}:
                return _format_sse(ev_type, {**ev, "sessionId": sid})
            return None

        yield _format_sse("status", {"sessionId": sid, "stage": "thinking", "label": "Думаю…"})
        turn_task = asyncio.create_task(run_turn(push_ev))
        turn_task.add_done_callback(lambda _t: q.put_nowait({"type": "_wakeup"}))
        last_ping = time.monotonic()
        try:
            while not turn_task.done():
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=0.25)
                except asyncio.TimeoutError:
                    now = time.monotonic()
                    if now - last_ping >= 8.0:
                        last_ping = now
                        yield ": ping\n\n"
                    continue
                sse_frame = _render_sse_event(ev)
                if sse_frame is not None:
                    yield sse_frame
            while not q.empty():
                sse_frame = _render_sse_event(q.get_nowait())
                if sse_frame is not None:
                    yield sse_frame
            res = await turn_task
            if isinstance(res, dict) and not res.get("activityTrace"):
                trace = collector.finalize(ok=bool(res.get("ok", True)))
                if trace is not None:
                    res["activityTrace"] = trace
            payload = await asyncio.to_thread(finalize, res)
            reply_text = str(payload.get("reply") or payload.get("error") or "")
            already_streamed = "".join(streamed_parts)
            if not already_streamed:
                chunks, _ = _iter_word_chunks(reply_text)
                for chunk_idx, chunk in enumerate(chunks):
                    yield _format_sse("delta", {"text": chunk})
                    if chunk_idx > 0 and chunk_idx % 16 == 0:
                        await asyncio.sleep(0)
            elif reply_text.startswith(already_streamed):
                tail = reply_text[len(already_streamed) :]
                if tail:
                    yield _format_sse("delta", {"text": tail})
            yield _format_sse("done", payload)
        except (asyncio.CancelledError, GeneratorExit):
            if on_cancel is not None:
                try:
                    on_cancel()
                except Exception:
                    pass
            if not turn_task.done():
                turn_task.cancel()
            raise
        except Exception as exc:
            if on_cancel is not None:
                try:
                    on_cancel()
                except Exception:
                    pass
            if not turn_task.done():
                turn_task.cancel()
            detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
            yield _format_sse("error", {"error": str(detail or "Ошибка потоковой генерации.")})
        finally:
            if not turn_task.done():
                if on_cancel is not None:
                    try:
                        on_cancel()
                    except Exception:
                        pass
                turn_task.cancel()
            if on_finish is not None:
                try:
                    on_finish()
                except Exception:
                    pass

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-store",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


def _build_session_history_and_memory(
    existing_msgs: list[dict[str, Any]],
) -> tuple[list[dict[str, str]], dict[str, Any] | None]:
    """Собирает краткую текстовую историю и структурированную память о применённой и подготовленной практике чата."""
    latest_applied: dict[str, Any] | None = None
    best_applied_rank: tuple[float, int] = (-1.0, -1)
    multi_topic_applied: dict[str, Any] | None = None
    for idx, m in enumerate(existing_msgs or []):
        meta = m.get("meta") if isinstance(m, dict) else None
        if isinstance(meta, dict) and isinstance(meta.get("appliedPractice"), dict):
            ap = meta["appliedPractice"]
            if ap.get("courseId"):
                rank = (float(ap.get("appliedAt") or 0.0), idx)
                if rank > best_applied_rank:
                    best_applied_rank = rank
                    latest_applied = ap
                if isinstance(ap.get("addedTopicIds"), list) and len(ap["addedTopicIds"]) >= 2:
                    multi_topic_applied = ap
    if (
        isinstance(latest_applied, dict)
        and latest_applied.get("action") == "publish_assignment"
        and not latest_applied.get("addedTopicIds")
        and isinstance(multi_topic_applied, dict)
        and str(multi_topic_applied.get("courseId") or "") == str(latest_applied.get("courseId") or "")
    ):
        latest_applied = {
            **latest_applied,
            "addedTopicIds": list(multi_topic_applied.get("addedTopicIds") or []),
            "practiceModuleId": multi_topic_applied.get("moduleId") or latest_applied.get("moduleId") or "",
        }

    latest_proposed: dict[str, Any] | None = None
    for m in reversed(existing_msgs or []):
        if not isinstance(m, dict) or str(m.get("role") or "") != "assistant":
            continue
        meta = m.get("meta")
        if not isinstance(meta, dict):
            continue
        cp = meta.get("courseProposal")
        if isinstance(cp, dict) and str(cp.get("kind") or "assignment") == "assignment":
            rec_cid = str(cp.get("recommendedCourseId") or "").strip()
            rec_course = next(
                (c for c in (cp.get("courses") or []) if isinstance(c, dict) and str(c.get("courseId") or "") == rec_cid),
                None,
            )
            if rec_course is None and isinstance(cp.get("courses"), list) and cp["courses"]:
                rec_course = cp["courses"][0] if isinstance(cp["courses"][0], dict) else None
                rec_cid = str((rec_course or {}).get("courseId") or "")
            rec_mid = str(cp.get("recommendedModuleId") or (rec_course or {}).get("recommendedModuleId") or "").strip()
            rec_mod = next(
                (
                    mod
                    for mod in ((rec_course or {}).get("modules") or [])
                    if isinstance(mod, dict) and str(mod.get("id") or "") == rec_mid
                ),
                None,
            )
            latest_proposed = {
                "messageId": str(m.get("id") or ""),
                "courseId": rec_cid,
                "courseTitle": str((rec_course or {}).get("title") or ""),
                "moduleId": rec_mid,
                "moduleTitle": str((rec_mod or {}).get("title") or ""),
                "topic": str(cp.get("topic") or ""),
                "groupName": str(cp.get("groupName") or ""),
                "draftContent": dict(cp.get("draftContent") or {}) if isinstance(cp.get("draftContent"), dict) else {},
                "requirements": [r for r in (meta.get("requirementsCard") or []) if isinstance(r, dict)],
            }
            break

    history: list[dict[str, str]] = []
    for m in (existing_msgs or [])[-8:]:
        role = str(m.get("role") or "")
        content = str(m.get("content") or "")
        meta = m.get("meta") if isinstance(m, dict) else None
        if role == "assistant" and isinstance(meta, dict):
            if isinstance(meta.get("appliedPractice"), dict) and meta["appliedPractice"].get("courseId"):
                ap = meta["appliedPractice"]
                note = (
                    f"[Применено в курс «{ap.get('courseTitle') or ''}» (course_id={ap.get('courseId')}), "
                    f"модуль «{ap.get('moduleTitle') or ''}» (module_id={ap.get('moduleId') or ''}), "
                    f"тема «{ap.get('topicTitle') or ''}» (topic_id={ap.get('topicId') or ''})]"
                )
                content = f"{content}\n{note}".strip()
            elif isinstance(meta.get("courseProposal"), dict) and str(meta["courseProposal"].get("kind") or "assignment") == "assignment":
                cp = meta["courseProposal"]
                rec_cid = str(cp.get("recommendedCourseId") or "").strip()
                rec_c = next(
                    (c for c in (cp.get("courses") or []) if isinstance(c, dict) and str(c.get("courseId") or "") == rec_cid),
                    None,
                )
                grp_s = str(cp.get("groupName") or "").strip()
                grp_note = f" для {grp_s}" if grp_s else ""
                note = (
                    f"[Подготовлен план практики по «{cp.get('topic') or ''}»{grp_note}, "
                    f"рекомендуемый курс «{(rec_c or {}).get('title') or ''}» (course_id={rec_cid}), ещё не добавлен в курс]"
                )
                content = f"{content}\n{note}".strip()
        if content:
            history.append({"role": role, "content": content})

    pending_publish_offer: dict[str, Any] | None = None
    pending_clarification: dict[str, Any] | None = None
    msgs_list = list(existing_msgs or [])
    for rev_idx in range(len(msgs_list) - 1, -1, -1):
        m = msgs_list[rev_idx]
        if not isinstance(m, dict) or str(m.get("role") or "") != "assistant":
            continue
        meta = m.get("meta")
        if isinstance(meta, dict) and isinstance(meta.get("publishProposal"), dict) and not isinstance(meta.get("publishedAssignment"), dict):
            pp = meta["publishProposal"]
            rec_cid = str(pp.get("recommendedCourseId") or "").strip()
            rec_course = next((c for c in (pp.get("courses") or []) if isinstance(c, dict) and c.get("courseId") == rec_cid), None)
            pending_publish_offer = {
                "groupName": str(pp.get("groupName") or ""),
                "courseId": rec_cid,
                "courseTitle": str((rec_course or {}).get("title") or ""),
                "totalHiddenCount": int(pp.get("totalHiddenCount") or 0),
            }
        if isinstance(meta, dict) and bool(meta.get("needsClarification")) and isinstance(meta.get("courseChoices"), list) and meta.get("courseChoices"):
            prev_user_txt = ""
            if rev_idx > 0 and isinstance(msgs_list[rev_idx - 1], dict) and str(msgs_list[rev_idx - 1].get("role") or "") == "user":
                prev_user_txt = str(msgs_list[rev_idx - 1].get("content") or "").strip()
            pending_clarification = {
                "origQuery": str(meta.get("origQuery") or prev_user_txt or "").strip(),
                "courseChoices": [dict(c) for c in meta["courseChoices"] if isinstance(c, dict)],
            }
        break

    memory: dict[str, Any] = {}
    if latest_applied:
        memory["appliedPractice"] = latest_applied
    if latest_proposed:
        memory["proposedPractice"] = latest_proposed
    if pending_publish_offer:
        memory["pendingPublishOffer"] = pending_publish_offer
    if pending_clarification:
        memory["pendingClarification"] = pending_clarification
    return history, (memory or None)


def register_session_routes(router: APIRouter, settings: Settings) -> None:
    """Регистрирует эндпоинты состояния стенда, речи, RAG, чат-сессий, проектов и трасс."""


    register_dsh_billing_routes(router, settings)
    register_proposal_routes(router, settings)
    register_projects_remote_routes(router, settings)

    @router.post("/chat")
    async def agent_chat(request: Request, body: ChatRequest) -> dict[str, Any]:
        store, _, orch, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        _check_ta_rate_limit(request, owner_id, bucket="chat")
        eff_chat_model, fallback_from, _ = _resolve_and_assert_turn_model(
            request, store, cfg, owner_id, body.model, force_local=body.forceLocal
        )
        try:
            norm_images = normalize_attachment_images(body.attachmentImages)
        except ValueError as exc:
            raise _translate_store_err(exc) from exc
        eff_mode = "chat" if str(body.mode or "").strip().lower() == "chat" else "work"
        release_slot = _acquire_ta_inflight(request, owner_id, bucket="chat")
        try:
            res = await orch.handle_message(
                message=body.message,
                owner_id=owner_id,
                history=body.history,
                active_draft_id=body.activeDraftId,
                selected_course=body.selectedCourse,
                attachment_text=body.attachmentText,
                attachment_filename=body.attachmentFilename,
                attachment_images=norm_images or None,
                force_local=body.forceLocal,
                agent_mode=eff_mode,
                perm_mode=body.permMode,
                model_id=eff_chat_model,
                reasoning_effort=body.reasoningEffort,
            )
        finally:
            release_slot()
        if fallback_from and isinstance(res, dict):
            res["effectiveModel"] = eff_chat_model or ""
            res["modelFallbackFrom"] = fallback_from
        if body.sessionId:
            try:
                if eff_mode == "chat":
                    store.add_chat_message(body.sessionId, owner_id=owner_id, role="user", content=body.message)
                    store.add_chat_message(
                        body.sessionId,
                        owner_id=owner_id,
                        role="assistant",
                        content=str(res.get("reply") or res.get("error") or "Готово."),
                        meta=_build_assistant_meta(res, body.message),
                    )
                else:
                    draft_id = (res.get("draft") or {}).get("id") or body.activeDraftId
                    next_status = "awaiting_approval" if (res.get("draft") or res.get("preview")) else None
                    store.add_work_message(body.sessionId, owner_id=owner_id, role="user", content=body.message)
                    store.add_work_message(
                        body.sessionId,
                        owner_id=owner_id,
                        role="assistant",
                        content=str(res.get("reply") or res.get("error") or "Готово."),
                        tools_called=res.get("toolsCalled") or [],
                        sources=res.get("sources") or [],
                        meta=_build_assistant_meta(res, body.message),
                        active_draft_id=draft_id,
                        status=next_status,
                    )
            except (LookupError, PermissionError, ValueError):
                pass
        return _sanitize_public_turn_result(res)

    async def _read_uploaded_attachment_text(file: UploadFile) -> str:
        fname = file.filename or "submission.sql"
        if is_binary_document_filename(fname):
            raw_bytes = await file.read(MAX_DOCUMENT_UPLOAD_BYTES + 1)
            if len(raw_bytes) > MAX_DOCUMENT_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="Файл слишком большой (максимум 20 МБ).")
            res = await asyncio.to_thread(
                extract_document_bytes,
                raw_bytes,
                fname,
                content_type=file.content_type,
            )
            if not res.get("ok"):
                raise HTTPException(
                    status_code=422,
                    detail=str(res.get("error") or "Не удалось извлечь текст из документа."),
                )
            return str(res.get("text") or "")
        raw_bytes = await file.read(262_145)
        if len(raw_bytes) > 262_144:
            raise HTTPException(status_code=413, detail="Файл слишком большой (максимум 256 КБ).")
        try:
            return raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            return raw_bytes.decode("cp1251", errors="replace")

    @router.post("/attachments/extract")
    async def extract_attachment_document(
        request: Request,
        file: UploadFile = File(...),
    ) -> dict[str, Any]:
        owner_id, _, _ = _resolve_context(request, settings)
        _check_ta_rate_limit(request, owner_id, bucket="chat")
        raw_bytes = await file.read(MAX_DOCUMENT_UPLOAD_BYTES + 1)
        if len(raw_bytes) > MAX_DOCUMENT_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Файл слишком большой (максимум 20 МБ).")
        fname = file.filename or "document"
        res = await asyncio.to_thread(
            extract_document_bytes,
            raw_bytes,
            fname,
            content_type=file.content_type,
        )
        if not res.get("ok"):
            raise HTTPException(
                status_code=422,
                detail=str(res.get("error") or "Не удалось извлечь текст из документа."),
            )
        return res

    @router.post("/chat/upload")
    async def agent_chat_upload(
        request: Request,
        message: str = Form(default="Проверь домашнюю работу"),
        selected_course: str = Form(default=""),
        active_draft_id: str = Form(default=""),
        mode: str = Form(default="work"),
        perm_mode: str = Form(default="turbo"),
        file: UploadFile = File(...),
    ) -> dict[str, Any]:
        store, _, orch, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        _check_ta_rate_limit(request, owner_id, bucket="chat")
        eff_upload_model, _, _ = _resolve_and_assert_turn_model(
            request, store, cfg, owner_id, None
        )
        text = await _read_uploaded_attachment_text(file)

        release_slot = _acquire_ta_inflight(request, owner_id, bucket="chat")
        try:
            res = await orch.handle_message(
                message=message,
                owner_id=owner_id,
                active_draft_id=active_draft_id.strip() or None,
                selected_course=selected_course.strip() or None,
                attachment_text=text,
                attachment_filename=file.filename or "submission.sql",
                agent_mode=mode,
                perm_mode=perm_mode,
                model_id=eff_upload_model,
            )
        finally:
            release_slot()
        return _sanitize_public_turn_result(res)

    @router.get("/chat-sessions")
    async def list_chat_sessions(request: Request) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        sessions = await asyncio.to_thread(store.list_chat_sessions, owner_id=owner_id)
        return {"ok": True, "sessions": sessions}

    @router.post("/chat-sessions")
    async def create_chat_session(request: Request, body: CreateChatSessionRequest) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        sess = store.create_chat_session(
            owner_id=owner_id,
            title=body.title or "Новый чат",
            model=body.model,
            course_id=body.courseId,
        )
        return {"ok": True, "session": sess}

    @router.post("/chat-sessions/reorder")
    async def reorder_chat_sessions_route(
        request: Request, body: ReorderItemsRequest
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        sessions = store.reorder_chat_sessions(body.orderedIds, owner_id=owner_id)
        return {"ok": True, "sessions": sessions}

    @router.get("/chat-sessions/{session_id}")
    async def get_chat_session(request: Request, session_id: str) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        def _load() -> tuple[dict[str, Any], list[dict[str, Any]]]:
            sess = store.get_chat_session(session_id, owner_id=owner_id)
            if not sess:
                raise LookupError(f"Чат «{session_id}» не найден.")
            msgs = store.list_chat_messages(session_id, owner_id=owner_id)
            return sess, msgs
        try:
            sess, msgs = await asyncio.to_thread(_load)
            return {"ok": True, "session": sess, "messages": msgs}
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

    @router.patch("/chat-sessions/{session_id}")
    async def patch_chat_session(
        request: Request, session_id: str, body: PatchChatSessionRequest
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            sess = store.update_chat_session(
                session_id,
                owner_id=owner_id,
                title=body.title,
                model=body.model,
                course_id=body.courseId,
                is_pinned=body.isPinned,
            )
            return {"ok": True, "session": sess}
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

    @router.delete("/chat-sessions/{session_id}")
    async def delete_chat_session(request: Request, session_id: str) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            store.delete_chat_session(session_id, owner_id=owner_id)
            _dsh_worker(request, settings).cleanup_session(owner_id=owner_id, session_id=f"chat-{session_id}")
            return {"ok": True, "deletedId": session_id}
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

    @router.post("/chat-sessions/{session_id}/compact")
    async def compact_chat_session_route(request: Request, session_id: str) -> dict[str, Any]:
        store, _, _, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        _check_ta_rate_limit(request, owner_id, bucket="compact")
        sess = store.get_chat_session(session_id, owner_id=owner_id)
        if not sess:
            raise HTTPException(status_code=404, detail=f"Чат «{session_id}» не найден.")
        worker = _dsh_worker(request, settings)
        dsh_sid = f"chat-{session_id}"
        res = await worker.compact_session(
            owner_id=owner_id,
            session_id=dsh_sid,
            agent_mode="chat",
            model_id=sess.get("model"),
            ta_cfg=cfg,
        )
        if isinstance(res, dict) and res.get("ok"):
            prev = store.get_session_context_usage(owner_id, dsh_sid)
            prev_tok = int(prev.get("usedTokens") or 0)
            if prev_tok > 0:
                compacted_tok = max(0, prev_tok // 4)
                store.record_usage_log(
                    owner_id=owner_id,
                    session_id=dsh_sid,
                    request_id=f"compact-{session_id[:12]}",
                    agent_mode="chat",
                    provider="",
                    model=str(sess.get("model") or prev.get("model") or ""),
                    usage={"steps": 0, "inputTokens": compacted_tok, "totalTokens": compacted_tok},
                    cost_usd=0.0,
                    cost_rub=0.0,
                    duration_ms=int(res.get("durationMs") or 0),
                )
        return _sanitize_public_turn_result(res)

    def _prepare_chat_turn(
        request: Request,
        store: Any,
        cfg: Any,
        owner_id: str,
        session_id: str,
        body: SessionMessageRequest,
    ) -> tuple[dict[str, Any], list[dict[str, str]], dict[str, Any] | None, str, list[dict[str, Any]], str | None, str | None]:
        eff_chat_model: str | None = None
        fallback_from: str | None = None
        if session_id == "new":
            eff_chat_model, fallback_from, _ = _resolve_and_assert_turn_model(
                request, store, cfg, owner_id, body.model, force_local=body.forceLocal
            )
        try:
            norm_images = normalize_attachment_images(body.attachmentImages, body.attachments)
            if session_id == "new":
                sess = store.create_chat_session(
                    owner_id=owner_id,
                    title="Новый чат",
                    model=eff_chat_model or body.model or "gigachat3",
                    course_id=body.selectedCourse,
                )
            else:
                sess = store.get_chat_session(session_id, owner_id=owner_id)
                if not sess:
                    raise LookupError(f"Чат «{session_id}» не найден.")
                req_m = str(body.model or sess.get("model") or "").strip()
                eff_chat_model, fallback_from, _ = _resolve_and_assert_turn_model(
                    request, store, cfg, owner_id, req_m or None, force_local=body.forceLocal
                )
            sid = sess["id"]
            existing = store.list_chat_messages(sid, owner_id=owner_id)
            history, session_mem = _build_session_history_and_memory(existing)
            user_text = str(body.message or "").strip() or (
                f"Файл: {body.attachmentFilename}"
                if body.attachmentFilename
                else (f"Фото: {', '.join(x['name'] for x in norm_images)}" if norm_images else "")
            )
            if not user_text:
                raise ValueError("Пустой запрос в чате.")
            store.add_chat_message(
                sid,
                owner_id=owner_id,
                role="user",
                content=user_text,
                model_label=body.modelLabel,
                meta={"attachments": _safe_att_list(body.attachments, normalized_images=norm_images)},
            )
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc
        return sess, history, session_mem, user_text, norm_images, eff_chat_model, fallback_from

    async def _run_chat_turn(
        orch: Any,
        owner_id: str,
        sess: dict[str, Any],
        history: list[dict[str, str]],
        session_mem: dict[str, Any] | None,
        user_text: str,
        body: SessionMessageRequest,
        eff_chat_model: str | None = None,
        fallback_from: str | None = None,
        norm_images: list[dict[str, Any]] | None = None,
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        sid = sess["id"]
        if str(eff_chat_model or body.model or "").strip() == "deepseek-harness" and not body.forceLocal:
            return {
                "ok": True,
                "mode": "dsh_worker",
                "readOnlyBlocked": True,
                "suggestedMode": "work",
                "reply": (
                    "Изолированный воркер **DeepSeek Harness · Sandbox** запускает код и работает только в режиме "
                    "«Работа» или «Проверка». Переключитесь в «Работа», чтобы выполнить задачу в песочнице."
                ),
                "toolsCalled": [],
                "sources": [],
            }
        res = await orch.handle_message(
            message=user_text,
            owner_id=owner_id,
            history=history,
            selected_course=body.selectedCourse or sess.get("courseId"),
            attachment_text=body.attachmentText,
            attachment_filename=body.attachmentFilename,
            attachment_images=norm_images or None,
            force_local=body.forceLocal,
            agent_mode="chat",
            work_tools=body.workTools,
            session_memory=session_mem,
            model_id=eff_chat_model,
            session_id=f"chat-{sid}",
            reasoning_effort=body.reasoningEffort,
            on_event=on_event,
        )
        if fallback_from and isinstance(res, dict):
            res["effectiveModel"] = eff_chat_model or ""
            res["modelFallbackFrom"] = fallback_from
        return res

    def _attach_publish_preview_version(store: Any, owner_id: str, session_id: str, res: dict[str, Any]) -> None:
        if not isinstance(res, dict) or not isinstance(res.get("publishProposal"), dict):
            return
        pp = res["publishProposal"]
        mt = pp.get("memoryTarget")
        if not isinstance(mt, dict) or not mt.get("courseId"):
            return
        key_part = str(mt.get("proposalMessageId") or mt.get("topicId") or mt.get("stepTitle") or "mem").strip()
        preview_key = f"{owner_id}:{session_id}:{mt.get('courseId')}:{key_part}"
        reg = store.register_chat_publish_preview(
            owner_id=owner_id,
            session_id=session_id,
            preview_key=preview_key,
            title=str(mt.get("topicTitle") or mt.get("stepTitle") or ""),
            content_md=str(mt.get("contentMd") or mt.get("stepTitle") or ""),
            deadline=str(mt.get("deadline") or pp.get("deadline") or ""),
        )
        pp["previewKey"] = reg["previewKey"]
        pp["previewToken"] = reg["previewToken"]
        pp["version"] = reg["version"]
        pp["previewStatus"] = reg["status"]
        if reg.get("contentMd") and not mt.get("contentMd"):
            mt["contentMd"] = reg["contentMd"]
        if reg.get("deadline") and not mt.get("deadline"):
            mt["deadline"] = reg["deadline"]

    def _finalize_chat_turn(
        store: Any,
        owner_id: str,
        sess: dict[str, Any],
        user_text: str,
        body: SessionMessageRequest,
        res: dict[str, Any],
    ) -> dict[str, Any]:
        sid = sess["id"]
        _attach_publish_preview_version(store, owner_id, sid, res)
        reply_text = str(res.get("reply") or res.get("error") or "Готово.")
        store.add_chat_message(
            sid,
            owner_id=owner_id,
            role="assistant",
            content=reply_text,
            model_label="Локально" if body.forceLocal else str(res.get("modelDisplayLabel") or body.modelLabel),
            meta=_build_assistant_meta(res, user_text, force_local=body.forceLocal),
        )
        save_model = str(res.get("effectiveModel") or body.model or "").strip()
        if save_model and save_model != sess.get("model"):
            store.update_chat_session(sid, owner_id=owner_id, model=save_model)
        updated_sess = store.get_chat_session(sid, owner_id=owner_id)
        msgs = store.list_chat_messages(sid, owner_id=owner_id)
        return {**_sanitize_public_turn_result(res), "session": updated_sess, "messages": msgs}

    @router.post("/chat-sessions/{session_id}/messages")
    async def post_chat_session_message(
        request: Request, session_id: str, body: SessionMessageRequest
    ) -> dict[str, Any]:
        store, _, orch, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        _check_ta_rate_limit(request, owner_id, bucket="chat")
        release_slot = _acquire_ta_inflight(request, owner_id, bucket="chat")
        try:
            sess, history, session_mem, user_text, norm_images, eff_chat_model, fallback_from = _prepare_chat_turn(
                request, store, cfg, owner_id, session_id, body
            )
            collector = TurnActivityCollector()
            res = await _run_chat_turn(
                orch,
                owner_id,
                sess,
                history,
                session_mem,
                user_text,
                body,
                eff_chat_model=eff_chat_model,
                fallback_from=fallback_from,
                norm_images=norm_images,
                on_event=collector.record_event,
            )
        finally:
            release_slot()
        if isinstance(res, dict) and not res.get("activityTrace"):
            trace = collector.finalize(ok=bool(res.get("ok", True)))
            if trace is not None:
                res["activityTrace"] = trace
        return _finalize_chat_turn(store, owner_id, sess, user_text, body, res)

    @router.post("/chat-sessions/{session_id}/messages/stream")
    async def post_chat_session_message_stream(
        request: Request, session_id: str, body: SessionMessageRequest
    ) -> StreamingResponse:
        store, _, orch, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        _check_ta_rate_limit(request, owner_id, bucket="chat")
        release_slot = _acquire_ta_inflight(request, owner_id, bucket="chat")
        try:
            sess, history, session_mem, user_text, norm_images, eff_chat_model, fallback_from = await asyncio.to_thread(
                _prepare_chat_turn, request, store, cfg, owner_id, session_id, body
            )
            return _build_sse_response(
                sid=sess["id"],
                run_turn=lambda push_ev: _run_chat_turn(
                    orch,
                    owner_id,
                    sess,
                    history,
                    session_mem,
                    user_text,
                    body,
                    eff_chat_model=eff_chat_model,
                    fallback_from=fallback_from,
                    norm_images=norm_images,
                    on_event=push_ev,
                ),
                finalize=lambda res: _finalize_chat_turn(store, owner_id, sess, user_text, body, res),
                on_finish=release_slot,
            )
        except BaseException:
            release_slot()
            raise

    @router.post("/chat-sessions/{session_id}/entries")
    async def append_chat_session_entry(
        request: Request, session_id: str, body: AppendSessionEntryRequest
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            if session_id == "new":
                sess = store.create_chat_session(
                    owner_id=owner_id,
                    title="Новый чат",
                    model=body.model or "gigachat3",
                    course_id=body.courseId,
                )
            else:
                sess = store.get_chat_session(session_id, owner_id=owner_id)
                if not sess:
                    raise LookupError(f"Чат «{session_id}» не найден.")
            sid = sess["id"]
            store.add_chat_message(
                sid,
                owner_id=owner_id,
                role="user",
                content=body.userContent,
                model_label=body.modelLabel,
                meta={"attachments": _safe_att_list(body.attachments)},
            )
            store.add_chat_message(
                sid,
                owner_id=owner_id,
                role="assistant",
                content=body.assistantContent,
                model_label=body.modelLabel,
                meta=dict(body.assistantMeta or {}),
            )
            return {
                "ok": True,
                "session": store.get_chat_session(sid, owner_id=owner_id),
                "messages": store.list_chat_messages(sid, owner_id=owner_id),
            }
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

    @router.post("/chat-sessions/{session_id}/rewind")
    async def rewind_chat_session_route(
        request: Request, session_id: str, body: RewindSessionRequest
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            out = store.rewind_chat_session(
                session_id,
                owner_id=owner_id,
                message_id=body.messageId,
                message_index=body.messageIndex,
            )
            _dsh_worker(request, settings).cleanup_session(owner_id=owner_id, session_id=f"chat-{session_id}")
            return {"ok": True, **out}
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc


    @router.get("/work-sessions")
    async def list_work_sessions(
        request: Request, project_id: str | None = Query(default=None)
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        sessions = await asyncio.to_thread(store.list_work_sessions, owner_id=owner_id, project_id=project_id)
        return {"ok": True, "sessions": sessions}

    @router.post("/work-sessions")
    async def create_work_session(request: Request, body: CreateWorkSessionRequest) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            sess = store.create_work_session(
                owner_id=owner_id,
                title=body.title or "Новая задача",
                perm_mode=body.permMode,
                model=body.model,
                course_id=body.courseId,
                project_id=body.projectId,
                is_pinned=body.isPinned,
            )
            return {"ok": True, "session": sess}
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

    def _attach_workspace_files(
        sess: dict[str, Any] | None,
        owner_id: str,
        worker: Any,
    ) -> dict[str, Any] | None:
        if sess is None or worker is None or not hasattr(worker, "list_session_workspace_files"):
            return sess
        try:
            sess["workspaceFiles"] = worker.list_session_workspace_files(owner_id, sess["id"])
        except Exception:
            sess["workspaceFiles"] = []
        return sess

    @router.post("/work-sessions/reorder")
    async def reorder_work_sessions_route(
        request: Request, body: ReorderWorkSessionsRequest
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            sessions = store.reorder_work_sessions(
                body.orderedIds,
                owner_id=owner_id,
                moved_id=body.movedId,
                project_id=body.projectId,
                clear_project=body.clearProject,
            )
            return {"ok": True, "sessions": sessions}
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

    @router.get("/work-sessions/{session_id}")
    async def get_work_session(request: Request, session_id: str) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        worker = _dsh_worker(request, settings)
        def _load() -> tuple[dict[str, Any], list[dict[str, Any]]]:
            sess = store.get_work_session(session_id, owner_id=owner_id)
            if not sess:
                raise LookupError(f"Рабочая задача «{session_id}» не найдена.")
            _attach_workspace_files(sess, owner_id, worker)
            msgs = store.list_work_messages(session_id, owner_id=owner_id)
            return sess, msgs
        try:
            sess, msgs = await asyncio.to_thread(_load)
            return {"ok": True, "session": sess, "messages": msgs}
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

    @router.patch("/work-sessions/{session_id}")
    async def patch_work_session(
        request: Request, session_id: str, body: PatchWorkSessionRequest
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            sess = store.update_work_session(
                session_id,
                owner_id=owner_id,
                title=body.title,
                status=body.status,
                perm_mode=body.permMode,
                model=body.model,
                course_id=body.courseId,
                active_draft_id=body.activeDraftId,
                project_id=body.projectId,
                clear_project=body.clearProject,
                is_pinned=body.isPinned,
            )
            _attach_workspace_files(sess, owner_id, _dsh_worker(request, settings))
            return {"ok": True, "session": sess}
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

    @router.delete("/work-sessions/{session_id}")
    async def delete_work_session(request: Request, session_id: str) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            store.delete_work_session(session_id, owner_id=owner_id)
            _dsh_worker(request, settings).cleanup_session(owner_id=owner_id, session_id=session_id)
            return {"ok": True, "deletedId": session_id}
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

    def _prepare_work_turn(
        request: Request,
        store: Any,
        cfg: Any,
        owner_id: str,
        session_id: str,
        body: SessionMessageRequest,
    ) -> tuple[dict[str, Any], str, dict[str, Any] | None, list[dict[str, str]], dict[str, Any] | None, str, str | None, str | None, list[dict[str, Any]]]:
        eff_model: str | None = None
        fallback_from: str | None = None
        if session_id == "new":
            eff_model, fallback_from, _ = _resolve_and_assert_turn_model(
                request, store, cfg, owner_id, body.model, force_local=body.forceLocal
            )
        try:
            norm_images = normalize_attachment_images(body.attachmentImages, body.attachments)
            req_proj_ctx = (
                store.get_work_project(body.projectId, owner_id=owner_id, include_file_contents=True)
                if body.projectId
                else None
            )
            if session_id == "new":
                eff_course = body.selectedCourse or (req_proj_ctx.get("courseId") if req_proj_ctx else None)
                sess = store.create_work_session(
                    owner_id=owner_id,
                    title="Новая задача",
                    perm_mode=body.permMode or "turbo",
                    model=eff_model or body.model or "gigachat3",
                    course_id=eff_course,
                    active_draft_id=body.activeDraftId,
                    project_id=body.projectId,
                )
                proj_ctx = req_proj_ctx
            else:
                sess = store.get_work_session(session_id, owner_id=owner_id)
                if not sess:
                    raise LookupError(f"Рабочая задача «{session_id}» не найдена.")
                req_m = str(body.model or sess.get("model") or "").strip()
                eff_model, fallback_from, _ = _resolve_and_assert_turn_model(
                    request, store, cfg, owner_id, req_m or None, force_local=body.forceLocal
                )
                eff_pid = sess.get("projectId") or body.projectId
                proj_ctx = (
                    store.get_work_project(eff_pid, owner_id=owner_id, include_file_contents=True)
                    if eff_pid
                    else None
                )
            sid = sess["id"]
            eff_perm = body.permMode or sess.get("permMode") or "turbo"
            existing = store.list_work_messages(sid, owner_id=owner_id)
            history, session_mem = _build_session_history_and_memory(existing)
            user_text = str(body.message or "").strip() or (
                f"Проверь работу {body.attachmentFilename}"
                if body.attachmentFilename
                else (f"Проанализируй фото: {', '.join(x['name'] for x in norm_images)}" if norm_images else "")
            )
            if not user_text and not body.attachmentText and not norm_images:
                raise ValueError("Пустой запрос рабочей задачи.")
            store.add_work_message(
                sid,
                owner_id=owner_id,
                role="user",
                content=user_text or "Проверь приложенную работу.",
                model_label=body.modelLabel,
                meta={"attachments": _safe_att_list(body.attachments, normalized_images=norm_images)},
            )
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc
        return sess, eff_perm, proj_ctx, history, session_mem, user_text, eff_model, fallback_from, norm_images

    async def _run_work_turn(
        request: Request,
        store: Any,
        orch: Any,
        owner_id: str,
        sess: dict[str, Any],
        eff_perm: str,
        proj_ctx: dict[str, Any] | None,
        history: list[dict[str, str]],
        session_mem: dict[str, Any] | None,
        user_text: str,
        eff_model: str | None,
        body: SessionMessageRequest,
        fallback_from: str | None = None,
        norm_images: list[dict[str, Any]] | None = None,
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        sid = sess["id"]
        if eff_model == "deepseek-harness" and not body.forceLocal:
            res = await _run_work_dsh_turn(
                _dsh_worker(request, settings),
                owner_id=owner_id,
                session_id=sid,
                prompt=user_text,
                attachment_text=body.attachmentText,
                attachment_filename=body.attachmentFilename,
                attachment_images=norm_images or None,
                perm_mode=eff_perm,
                project_context=proj_ctx,
                on_event=on_event,
            )
            dw = res.get("dshWorker") or {}
            if isinstance(res.get("usage"), dict) and int(res["usage"].get("totalTokens") or 0) > 0:
                store.record_usage_log(
                    owner_id=owner_id,
                    session_id=sid,
                    request_id=f"dsh-{sid[:12]}",
                    agent_mode="work",
                    provider=str(dw.get("provider") or ""),
                    model=str(dw.get("model") or "deepseek-harness"),
                    usage=res["usage"],
                    cost_usd=float(res.get("costUsd") or 0.0),
                    cost_rub=float(res.get("costRub") or 0.0),
                    duration_ms=int(dw.get("durationMs") or 0),
                )
            return res
        res = await orch.handle_message(
            message=user_text,
            owner_id=owner_id,
            history=history,
            active_draft_id=body.activeDraftId or sess.get("activeDraftId"),
            selected_course=body.selectedCourse or sess.get("courseId"),
            attachment_text=body.attachmentText,
            attachment_filename=body.attachmentFilename,
            attachment_images=norm_images or None,
            force_local=body.forceLocal,
            agent_mode="work",
            perm_mode=eff_perm,
            work_tools=body.workTools,
            project_context=proj_ctx,
            session_memory=session_mem,
            model_id=eff_model,
            session_id=sid,
            reasoning_effort=body.reasoningEffort,
            on_event=on_event,
        )
        if fallback_from and isinstance(res, dict):
            res["effectiveModel"] = eff_model or ""
            res["modelFallbackFrom"] = fallback_from
        return res

    def _finalize_work_turn(
        store: Any,
        owner_id: str,
        sess: dict[str, Any],
        user_text: str,
        body: SessionMessageRequest,
        res: dict[str, Any],
        *,
        worker: Any = None,
    ) -> dict[str, Any]:
        sid = sess["id"]
        _attach_publish_preview_version(store, owner_id, sid, res)
        reply_text = str(res.get("reply") or res.get("error") or "Готово.")
        draft_obj = res.get("draft")
        next_draft_id = draft_obj["id"] if isinstance(draft_obj, dict) and draft_obj.get("id") else None
        next_status = "awaiting_approval" if (res.get("draft") or res.get("preview")) else None
        store.add_work_message(
            sid,
            owner_id=owner_id,
            role="assistant",
            content=reply_text,
            model_label="Локально" if body.forceLocal else str(res.get("modelDisplayLabel") or body.modelLabel),
            tools_called=res.get("toolsCalled") or [],
            sources=res.get("sources") or [],
            meta=_build_assistant_meta(res, user_text, force_local=body.forceLocal),
            active_draft_id=next_draft_id,
            status=next_status,
        )
        eff_save_model = str(res.get("effectiveModel") or body.model or "").strip()
        if body.permMode or eff_save_model:
            store.update_work_session(
                sid,
                owner_id=owner_id,
                perm_mode=body.permMode if body.permMode else None,
                model=eff_save_model if eff_save_model else None,
            )
        updated_sess = _attach_workspace_files(store.get_work_session(sid, owner_id=owner_id), owner_id, worker)
        msgs = store.list_work_messages(sid, owner_id=owner_id)
        return {**_sanitize_public_turn_result(res), "session": updated_sess, "messages": msgs}

    @router.post("/work-sessions/{session_id}/messages")
    async def post_work_session_message(
        request: Request, session_id: str, body: SessionMessageRequest
    ) -> dict[str, Any]:
        store, _, orch, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        _check_ta_rate_limit(request, owner_id, bucket="chat")
        release_slot = _acquire_ta_inflight(request, owner_id, bucket="chat")
        try:
            sess, eff_perm, proj_ctx, history, session_mem, user_text, eff_model, fallback_from, norm_images = _prepare_work_turn(
                request, store, cfg, owner_id, session_id, body
            )
            collector = TurnActivityCollector()
            res = await _run_work_turn(
                request,
                store,
                orch,
                owner_id,
                sess,
                eff_perm,
                proj_ctx,
                history,
                session_mem,
                user_text,
                eff_model,
                body,
                fallback_from=fallback_from,
                norm_images=norm_images,
                on_event=collector.record_event,
            )
        finally:
            release_slot()
        if isinstance(res, dict) and not res.get("activityTrace"):
            trace = collector.finalize(ok=bool(res.get("ok", True)))
            if trace is not None:
                res["activityTrace"] = trace
        return _finalize_work_turn(
            store, owner_id, sess, user_text, body, res, worker=_dsh_worker(request, settings)
        )

    @router.post("/work-sessions/{session_id}/messages/stream")
    async def post_work_session_message_stream(
        request: Request, session_id: str, body: SessionMessageRequest
    ) -> StreamingResponse:
        store, _, orch, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        _check_ta_rate_limit(request, owner_id, bucket="chat")
        release_slot = _acquire_ta_inflight(request, owner_id, bucket="chat")
        try:
            sess, eff_perm, proj_ctx, history, session_mem, user_text, eff_model, fallback_from, norm_images = await asyncio.to_thread(
                _prepare_work_turn, request, store, cfg, owner_id, session_id, body
            )
            worker = _dsh_worker(request, settings)
            return _build_sse_response(
                sid=sess["id"],
                run_turn=lambda push_ev: _run_work_turn(
                    request,
                    store,
                    orch,
                    owner_id,
                    sess,
                    eff_perm,
                    proj_ctx,
                    history,
                    session_mem,
                    user_text,
                    eff_model,
                    body,
                    fallback_from=fallback_from,
                    norm_images=norm_images,
                    on_event=push_ev,
                ),
                finalize=lambda res: _finalize_work_turn(store, owner_id, sess, user_text, body, res, worker=worker),
                on_cancel=lambda: (
                    worker.cancel_session_approvals(owner_id=owner_id, session_id=sess["id"]),
                    worker.cancel_session_questions(owner_id=owner_id, session_id=sess["id"]),
                ),
                on_finish=release_slot,
            )
        except BaseException:
            release_slot()
            raise

    @router.post("/work-sessions/{session_id}/upload")
    async def upload_work_session_message(
        request: Request,
        session_id: str,
        message: str = Form(default="Проверь домашнюю работу"),
        selected_course: str = Form(default=""),
        active_draft_id: str = Form(default=""),
        perm_mode: str = Form(default="turbo"),
        model: str = Form(default="gigachat3"),
        model_label: str = Form(default=""),
        reasoning_effort: str = Form(default=""),
        project_id: str = Form(default=""),
        file: UploadFile = File(...),
    ) -> dict[str, Any]:
        store, _, orch, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        _check_ta_rate_limit(request, owner_id, bucket="chat")
        release_slot = _acquire_ta_inflight(request, owner_id, bucket="chat")
        try:
            eff_model, fallback_from, _ = _resolve_and_assert_turn_model(
                request, store, cfg, owner_id, model
            )
            text = await _read_uploaded_attachment_text(file)

            fname = file.filename or "submission.sql"
            try:
                clean_pid = project_id.strip() or None
                req_proj_ctx = (
                    store.get_work_project(clean_pid, owner_id=owner_id, include_file_contents=True)
                    if clean_pid
                    else None
                )
                if session_id == "new":
                    eff_course = selected_course.strip() or (req_proj_ctx.get("courseId") if req_proj_ctx else None)
                    sess = store.create_work_session(
                        owner_id=owner_id,
                        title="Новая задача",
                        perm_mode=perm_mode or "turbo",
                        model=model or "gigachat3",
                        course_id=eff_course,
                        active_draft_id=active_draft_id.strip() or None,
                        project_id=clean_pid,
                    )
                    proj_ctx = req_proj_ctx
                else:
                    sess = store.get_work_session(session_id, owner_id=owner_id)
                    if not sess:
                        raise LookupError(f"Рабочая задача «{session_id}» не найдена.")
                    eff_pid = sess.get("projectId") or clean_pid
                    proj_ctx = (
                        store.get_work_project(eff_pid, owner_id=owner_id, include_file_contents=True)
                        if eff_pid
                        else None
                    )
                sid = sess["id"]
                existing = store.list_work_messages(sid, owner_id=owner_id)
                history, session_mem = _build_session_history_and_memory(existing)
                store.add_work_message(
                    sid,
                    owner_id=owner_id,
                    role="user",
                    content=message,
                    model_label=model_label,
                    meta={"attachments": [{"name": fname[:120], "kind": "file"}]},
                )
            except (LookupError, PermissionError, ValueError) as exc:
                raise _translate_store_err(exc) from exc

            eff_upload_model = eff_model or ""
            if eff_upload_model == "deepseek-harness":
                res = await _run_work_dsh_turn(
                    _dsh_worker(request, settings),
                    owner_id=owner_id,
                    session_id=sid,
                    prompt=message,
                    attachment_text=text,
                    attachment_filename=fname,
                    project_context=proj_ctx,
                )
                dw = res.get("dshWorker") or {}
                if isinstance(res.get("usage"), dict) and int(res["usage"].get("totalTokens") or 0) > 0:
                    store.record_usage_log(
                        owner_id=owner_id,
                        session_id=sid,
                        request_id=f"dsh-{sid[:12]}",
                        agent_mode="work",
                        provider=str(dw.get("provider") or ""),
                        model=str(dw.get("model") or "deepseek-harness"),
                        usage=res["usage"],
                        cost_usd=float(res.get("costUsd") or 0.0),
                        cost_rub=float(res.get("costRub") or 0.0),
                        duration_ms=int(dw.get("durationMs") or 0),
                    )
            else:
                res = await orch.handle_message(
                    message=message,
                    owner_id=owner_id,
                    history=history,
                    active_draft_id=active_draft_id.strip() or sess.get("activeDraftId"),
                    selected_course=selected_course.strip() or sess.get("courseId"),
                    attachment_text=text,
                    attachment_filename=fname,
                    agent_mode="work",
                    perm_mode=perm_mode or sess.get("permMode") or "turbo",
                    project_context=proj_ctx,
                    session_memory=session_mem,
                    model_id=eff_model,
                    session_id=sid,
                    reasoning_effort=reasoning_effort.strip() or None,
                )
        finally:
            release_slot()
        if fallback_from and isinstance(res, dict):
            res["effectiveModel"] = eff_model or ""
            res["modelFallbackFrom"] = fallback_from
        reply_text = str(res.get("reply") or res.get("error") or "Готово.")
        draft_obj = res.get("draft")
        next_draft_id = draft_obj["id"] if isinstance(draft_obj, dict) and draft_obj.get("id") else None
        next_status = "awaiting_approval" if (res.get("draft") or res.get("preview")) else None
        store.add_work_message(
            sid,
            owner_id=owner_id,
            role="assistant",
            content=reply_text,
            model_label=model_label,
            tools_called=res.get("toolsCalled") or [],
            sources=res.get("sources") or [],
            meta=_build_assistant_meta(res, message),
            active_draft_id=next_draft_id,
            status=next_status,
        )
        return {
            **_sanitize_public_turn_result(res),
            "session": _attach_workspace_files(
                store.get_work_session(sid, owner_id=owner_id), owner_id, _dsh_worker(request, settings)
            ),
            "messages": store.list_work_messages(sid, owner_id=owner_id),
        }

    @router.post("/work-sessions/{session_id}/entries")
    async def append_work_session_entry(
        request: Request, session_id: str, body: AppendSessionEntryRequest
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            if session_id == "new":
                eff_course = body.courseId
                if not eff_course and body.projectId:
                    p_obj = store.get_work_project(body.projectId, owner_id=owner_id)
                    eff_course = p_obj.get("courseId") if p_obj else None
                sess = store.create_work_session(
                    owner_id=owner_id,
                    title="Новая задача",
                    perm_mode=body.permMode or "turbo",
                    model=body.model or "gigachat3",
                    course_id=eff_course,
                    project_id=body.projectId,
                )
            else:
                sess = store.get_work_session(session_id, owner_id=owner_id)
                if not sess:
                    raise LookupError(f"Рабочая задача «{session_id}» не найдена.")
            sid = sess["id"]
            store.add_work_message(
                sid,
                owner_id=owner_id,
                role="user",
                content=body.userContent,
                model_label=body.modelLabel,
                meta={"attachments": _safe_att_list(body.attachments)},
            )
            store.add_work_message(
                sid,
                owner_id=owner_id,
                role="assistant",
                content=body.assistantContent,
                model_label=body.modelLabel,
                meta=dict(body.assistantMeta or {}),
            )
            return {
                "ok": True,
                "session": _attach_workspace_files(
                    store.get_work_session(sid, owner_id=owner_id), owner_id, _dsh_worker(request, settings)
                ),
                "messages": store.list_work_messages(sid, owner_id=owner_id),
            }
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

    @router.post("/work-sessions/{session_id}/compact")
    async def compact_work_session_route(request: Request, session_id: str) -> dict[str, Any]:
        store, _, _, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        _check_ta_rate_limit(request, owner_id, bucket="compact")
        sess = store.get_work_session(session_id, owner_id=owner_id)
        if not sess:
            raise HTTPException(status_code=404, detail=f"Рабочая задача «{session_id}» не найдена.")
        worker = _dsh_worker(request, settings)
        res = await worker.compact_session(
            owner_id=owner_id,
            session_id=session_id,
            agent_mode="work",
            model_id=sess.get("model"),
            ta_cfg=cfg,
        )
        if isinstance(res, dict) and res.get("ok"):
            prev = store.get_session_context_usage(owner_id, session_id)
            prev_tok = int(prev.get("usedTokens") or 0)
            if prev_tok > 0:
                compacted_tok = max(0, prev_tok // 4)
                store.record_usage_log(
                    owner_id=owner_id,
                    session_id=session_id,
                    request_id=f"compact-{session_id[:12]}",
                    agent_mode="work",
                    provider="",
                    model=str(sess.get("model") or prev.get("model") or ""),
                    usage={"steps": 0, "inputTokens": compacted_tok, "totalTokens": compacted_tok},
                    cost_usd=0.0,
                    cost_rub=0.0,
                    duration_ms=int(res.get("durationMs") or 0),
                )
        return _sanitize_public_turn_result(res)

    @router.post("/work-sessions/{session_id}/rewind")
    async def rewind_work_session_route(
        request: Request, session_id: str, body: RewindSessionRequest
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            out = store.rewind_work_session(
                session_id,
                owner_id=owner_id,
                message_id=body.messageId,
                message_index=body.messageIndex,
            )
            _dsh_worker(request, settings).cleanup_session(owner_id=owner_id, session_id=session_id)
            return {"ok": True, **out}
        except (LookupError, PermissionError, ValueError) as exc:
            raise _translate_store_err(exc) from exc

    @router.get("/traces")
    async def list_traces(request: Request, limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        return {"ok": True, "traces": store.list_traces(limit=limit, owner_id=owner_id)}
