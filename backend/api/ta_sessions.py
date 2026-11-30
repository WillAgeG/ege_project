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
    seed_demo_stand,
    send_announcement_to_group_chat,
    set_pdf_conflict,
    set_prompt_injection,
    set_schedule_outage,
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
    ChatRequest,
    CreateChatSessionRequest,
    CreateWorkProjectRequest,
    CreateWorkSessionRequest,
    DemoTogglesRequest,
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


async def _run_work_dsh_turn(
    worker: Any,
    *,
    owner_id: str,
    session_id: str,
    prompt: str,
    attachment_text: str | None = None,
    attachment_filename: str | None = None,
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
        system_hint="\n".join(hint_parts),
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
    if n <= 45:
        group = 1
        delay = 0.024
    elif n <= 160:
        group = 2
        delay = 0.020
    else:
        group = max(2, min(8, n // 90))
        delay = 0.016
    if os.environ.get("PYTEST_CURRENT_TEST") or "pytest" in sys.modules:
        delay = 0.0
    chunks = ["".join(tokens[i : i + group]) for i in range(0, n, group)]
    return chunks, delay


def _build_sse_response(
    *,
    sid: str,
    run_turn: Callable[[Callable[[dict[str, Any]], None]], Any],
    finalize: Callable[[dict[str, Any]], dict[str, Any]],
) -> StreamingResponse:
    async def event_stream():
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        loop = asyncio.get_running_loop()
        collector = TurnActivityCollector()

        def push_ev(ev: dict[str, Any]) -> None:
            if not isinstance(ev, dict):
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

        yield _format_sse("status", {"sessionId": sid, "stage": "thinking", "label": "Думаю…"})
        turn_task = asyncio.create_task(run_turn(push_ev))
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
                ev_type = str(ev.get("type") or "")
                if ev_type in {"status", "step", "checklist"}:
                    yield _format_sse(ev_type, {**ev, "sessionId": sid})
            while not q.empty():
                ev = q.get_nowait()
                ev_type = str(ev.get("type") or "")
                if ev_type in {"status", "step", "checklist"}:
                    yield _format_sse(ev_type, {**ev, "sessionId": sid})
            res = await turn_task
            if isinstance(res, dict) and not res.get("activityTrace"):
                trace = collector.finalize(ok=bool(res.get("ok", True)))
                if trace is not None:
                    res["activityTrace"] = trace
            payload = finalize(res)
            reply_text = str(payload.get("reply") or payload.get("error") or "")
            chunks, delay = _iter_word_chunks(reply_text)
            for chunk in chunks:
                yield _format_sse("delta", {"text": chunk})
                if delay > 0:
                    await asyncio.sleep(delay)
            yield _format_sse("done", payload)
        except Exception as exc:
            if not turn_task.done():
                turn_task.cancel()
            detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
            yield _format_sse("error", {"error": str(detail or "Ошибка потоковой генерации.")})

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
    """Собирает краткую текстовую историю и структурированную память о применённой практике чата."""
    latest_applied: dict[str, Any] | None = None
    for m in reversed(existing_msgs or []):
        meta = m.get("meta") if isinstance(m, dict) else None
        if isinstance(meta, dict) and isinstance(meta.get("appliedPractice"), dict):
            ap = meta["appliedPractice"]
            if ap.get("courseId"):
                latest_applied = ap
                break

    history: list[dict[str, str]] = []
    for m in (existing_msgs or [])[-8:]:
        role = str(m.get("role") or "")
        content = str(m.get("content") or "")
        meta = m.get("meta") if isinstance(m, dict) else None
        if role == "assistant" and isinstance(meta, dict) and isinstance(meta.get("appliedPractice"), dict):
            ap = meta["appliedPractice"]
            if ap.get("courseId"):
                note = (
                    f"[Применено в курс «{ap.get('courseTitle') or ''}» (course_id={ap.get('courseId')}), "
                    f"модуль «{ap.get('moduleTitle') or ''}» (module_id={ap.get('moduleId') or ''}), "
                    f"тема «{ap.get('topicTitle') or ''}» (topic_id={ap.get('topicId') or ''})]"
                )
                content = f"{content}\n{note}".strip()
        if content:
            history.append({"role": role, "content": content})

    pending_publish_offer: dict[str, Any] | None = None
    for m in reversed(existing_msgs or []):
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
        break

    memory: dict[str, Any] = {}
    if latest_applied:
        memory["appliedPractice"] = latest_applied
    if pending_publish_offer:
        memory["pendingPublishOffer"] = pending_publish_offer
    return history, (memory or None)


def register_session_routes(router: APIRouter, settings: Settings) -> None:
    """Регистрирует эндпоинты состояния стенда, речи, RAG, чат-сессий, проектов и трасс."""

    @router.get("/state")
    async def get_state(request: Request) -> dict[str, Any]:
        store, _, _, cfg = _components(request)
        owner_id, scope, user_info = _resolve_context(request, settings)
        return _build_state_payload(
            store,
            cfg,
            owner_id,
            scope,
            user_info,
            dsh_worker=_dsh_worker(request, settings),
            settings=settings,
        )

    @router.get("/dsh-worker/status")
    async def get_dsh_worker_status(request: Request) -> dict[str, Any]:
        _components(request)
        _resolve_context(request, settings)
        worker = _dsh_worker(request, settings)
        return {"ok": True, **worker.status()}

    @router.post("/dsh-worker/run")
    async def run_dsh_worker_turn(request: Request, body: DshWorkerRunRequest) -> dict[str, Any]:
        _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        worker = _dsh_worker(request, settings)
        st = worker.status()
        if not st.get("enabled") or not st.get("ready"):
            raise HTTPException(
                status_code=503,
                detail="Изолированный воркер DeepSeek Harness недоступен (проверьте DSH_WORKER_ENABLED и API-ключ).",
            )
        sid = str(body.sessionId or f"dsh-{uuid.uuid4().hex[:8]}").strip()
        res = await worker.run_session_turn(
            owner_id=owner_id,
            session_id=sid,
            prompt=body.prompt,
            files=body.files or None,
            timeout_sec=body.timeoutSec,
        )
        return res

    @router.post("/dsh-worker/sessions/{session_id}/compact")
    async def compact_dsh_worker_session(request: Request, session_id: str) -> dict[str, Any]:
        store, _, _, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        sess = store.get_work_session(session_id, owner_id=owner_id)
        if not sess:
            raise HTTPException(status_code=404, detail=f"Рабочая задача «{session_id}» не найдена.")
        worker = _dsh_worker(request, settings)
        return await worker.compact_session(
            owner_id=owner_id,
            session_id=session_id,
            agent_mode="work",
            model_id=sess.get("model"),
            ta_cfg=cfg,
        )

    @router.get("/dsh-worker/usage")
    async def get_dsh_worker_usage(request: Request) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        return {
            "ok": True,
            "window5h": store.summarize_usage(owner_id, window_hours=5.0),
            "window7d": store.summarize_usage(owner_id, window_hours=168.0),
            "total": store.summarize_usage(owner_id),
            "recent": store.list_usage_logs(owner_id, limit=20),
        }

    @router.get("/usage")
    async def get_usage(
        request: Request,
        sessionId: str | None = Query(default=None),
        mode: str = Query(default="chat"),
        model: str | None = Query(default=None),
    ) -> dict[str, Any]:
        store, _, orch, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        base_usage = await orch.check_usage()
        w5 = store.summarize_usage(owner_id, window_hours=5.0)
        w7 = store.summarize_usage(owner_id, window_hours=168.0)
        tot = store.summarize_usage(owner_id)
        sub = store.get_subscription(owner_id)
        quota = build_quota_summary(sub["planId"], w5, w7)
        spec = cfg.resolve_model_spec(model)
        ctx_win = int(getattr(spec, "context_window", 128_000) or 128_000) if spec is not None else 128_000
        clean_sid = str(sessionId or "").strip()
        is_work_mode = str(mode or "").strip().lower() == "work"
        eff_sid = ""
        if clean_sid:
            eff_sid = f"chat-{clean_sid}" if not is_work_mode and not clean_sid.startswith("chat-") else clean_sid
        ctx_usage = store.get_session_context_usage(owner_id, eff_sid) if eff_sid else {"usedTokens": 0}
        used_tokens = int(ctx_usage.get("usedTokens") or 0)
        if used_tokens <= 0 and clean_sid:
            msgs = (
                store.list_work_messages(clean_sid, owner_id=owner_id)
                if is_work_mode
                else store.list_chat_messages(clean_sid, owner_id=owner_id)
            )
            if msgs:
                total_chars = sum(len(str(m.get("content") or "")) for m in msgs)
                used_tokens = max(1200, total_chars // 3 + 1200)
        used_pct = min(100, int(round((used_tokens / ctx_win) * 100))) if (used_tokens > 0 and ctx_win > 0) else 0
        if used_tokens > 0 and used_pct == 0:
            used_pct = 1
        base_usage["dshUsage"] = {
            "window5h": w5,
            "window7d": w7,
            "total": tot,
        }
        base_usage["subscription"] = sub
        base_usage["quota"] = quota
        base_usage["context"] = {
            "modelId": str(model or ""),
            "usedTokens": used_tokens,
            "contextWindow": ctx_win,
            "usedPct": used_pct,
            "remainingPct": max(0, 100 - used_pct),
        }
        return base_usage

    def _subscription_snapshot(request: Request, store: Any, cfg: Any, owner_id: str) -> dict[str, Any]:
        worker = _dsh_worker(request, settings)
        dsh_ready = bool((worker.status() or {}).get("ready"))
        sub = store.get_subscription(owner_id)
        w5 = store.summarize_usage(owner_id, window_hours=5.0)
        w7 = store.summarize_usage(owner_id, window_hours=168.0)
        quota = build_quota_summary(sub["planId"], w5, w7)
        avail = decorate_available_models(cfg.available_models_public(dsh_ready=dsh_ready), sub["planId"])
        plans = list_paid_plans_public(sub["planId"], avail)
        return {
            "subscription": {**sub, "quota": quota},
            "quota": quota,
            "plans": plans,
            "availableModels": avail,
            "defaultModelId": cfg.default_model_id,
        }

    @router.get("/subscription")
    async def get_subscription_route(request: Request) -> dict[str, Any]:
        store, _, _, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        snap = _subscription_snapshot(request, store, cfg, owner_id)
        pay_cfg = getattr(settings, "payments", None)
        return {
            "ok": True,
            **snap,
            "paymentProvider": getattr(pay_cfg, "active_provider", "demo"),
            "demoActivationAllowed": _is_subscription_demo_allowed(settings),
        }

    @router.post("/subscription/checkout")
    async def checkout_subscription_route(
        request: Request,
        body: SubscriptionCheckoutRequest,
    ) -> dict[str, Any]:
        store, _, _, cfg = _components(request)
        owner_id, _, user_info = _resolve_context(request, settings)
        raw_plan = str(body.planId or "").strip().lower()
        if raw_plan not in SUBSCRIPTION_PLANS:
            raise HTTPException(status_code=400, detail="Неизвестный тариф подписки.")
        plan = get_plan(raw_plan)
        demo_allowed = _is_subscription_demo_allowed(settings)

        if raw_plan == "free":
            if not demo_allowed:
                raise HTTPException(
                    status_code=400,
                    detail="Сброс подписки на бесплатный план доступен только в демо-режиме.",
                )
            store.set_subscription(owner_id, "free", price_rub=0, provider="free")
            snap = _subscription_snapshot(request, store, cfg, owner_id)
            return {"ok": True, "activated": True, "mode": "demo", **snap}

        pay_cfg = getattr(settings, "payments", None)
        if not demo_allowed and pay_cfg is not None and pay_cfg.active_provider == "pally":
            pally = getattr(request.app.state, "pally", None)
            if pally is None:
                pally = PallyClient(
                    pay_cfg,
                    payouts_cfg=getattr(settings, "payouts", None),
                    http_getter=lambda: getattr(request.app.state, "http", None),
                )
                request.app.state.pally = pally
            method = "card" if str(body.method or "").strip().lower() == "card" else "sbp"
            uid_num = int((user_info or {}).get("id") or 0)
            intent_id = f"sub-{uuid.uuid4().hex[:10]}"
            try:
                pl_res = await pally.create_bill(
                    intent_id=intent_id,
                    user_id=uid_num,
                    amount_rub=int(plan["priceRub"]),
                    total_rub=int(plan["priceRub"]),
                    method=method,
                    custom_payload=f"sub:{owner_id}:{raw_plan}",
                    description=f"Подписка «Вектор ИИ · {plan['name']}» на 30 дней",
                    name=f"Подписка «{plan['name']}»",
                )
            except PallyError as exc:
                raise HTTPException(
                    status_code=exc.status,
                    detail={"code": exc.code, "message": exc.message},
                ) from exc
            return {
                "ok": True,
                "activated": False,
                "mode": "pally",
                "provider": "pally",
                "paymentId": pl_res.get("providerPaymentId"),
                "confirmationUrl": pl_res.get("confirmationUrl"),
                "plan": plan,
            }

        if not demo_allowed and pay_cfg is not None and pay_cfg.active_provider == "yookassa":
            yk = getattr(request.app.state, "yookassa", None)
            if yk is None:
                yk = YooKassaClient(
                    pay_cfg,
                    http_getter=lambda: getattr(request.app.state, "http", None),
                )
                request.app.state.yookassa = yk
            method = "card" if str(body.method or "").strip().lower() == "card" else "sbp"
            uid_num = int((user_info or {}).get("id") or 0)
            intent_id = f"sub-{uuid.uuid4().hex[:10]}"
            idem_key = f"sub-{owner_id}-{raw_plan}-{uuid.uuid4().hex[:12]}"
            base_url = public_base_url(request, settings)
            ret_rel = sanitize_next_url(body.returnPath, default_url="/teacher")
            try:
                yk_res = await yk.create_payment(
                    intent_id=intent_id,
                    user_id=uid_num,
                    amount_rub=int(plan["priceRub"]),
                    fee_rub=0,
                    total_rub=int(plan["priceRub"]),
                    method=method,
                    idempotency_key=idem_key,
                    return_url=f"{base_url}{ret_rel}",
                    customer_email=str(body.receiptEmail or "").strip() or None,
                    description=f"Подписка «Вектор ИИ · {plan['name']}» на 30 дней",
                )
            except YooKassaError as exc:
                raise HTTPException(
                    status_code=exc.status_code,
                    detail={"code": exc.code, "message": exc.message},
                ) from exc
            return {
                "ok": True,
                "activated": False,
                "mode": "yookassa",
                "provider": "yookassa",
                "paymentId": yk_res.get("providerPaymentId"),
                "confirmationUrl": yk_res.get("confirmationUrl"),
                "plan": plan,
            }

        if not demo_allowed:
            raise HTTPException(
                status_code=503,
                detail="Платёжный шлюз для оформления подписок не настроен.",
            )

        store.set_subscription(
            owner_id,
            plan["id"],
            price_rub=int(plan["priceRub"]),
            provider="demo",
            duration_days=30,
        )
        snap = _subscription_snapshot(request, store, cfg, owner_id)
        return {"ok": True, "activated": True, "mode": "demo", **snap}

    @router.get("/models")
    async def get_models(request: Request) -> dict[str, Any]:
        _, _, orch, _ = _components(request)
        return await orch.list_models()

    def _guard_ta_ai_media(req: Request, bucket: str) -> None:
        user = current_user(req, settings)
        if user is None and not settings.dev_demo_mode:
            raise HTTPException(status_code=401, detail="Требуется авторизация.")
        limiter = getattr(req.app.state, "limiter", None)
        if limiter is None:
            limiter = RateLimiter(db_getter=lambda: getattr(req.app.state, "db", None))
            req.app.state.limiter = limiter
        actor = f"u:{user.id}" if user is not None else f"ip:{client_ip(req)}"
        limiter.check(f"ta:{bucket}:{actor}", limit=30, window_sec=60)

    @router.post("/audio/transcriptions")
    async def transcribe_audio_route(
        request: Request,
        file: UploadFile = File(...),
        model: str | None = Form(default=None),
    ) -> dict[str, Any]:
        _guard_ta_ai_media(request, "asr")
        _, _, orch, _ = _components(request)
        audio_bytes = await file.read()
        if not audio_bytes:
            raise HTTPException(status_code=400, detail="Пустой аудиофайл.")
        if len(audio_bytes) > 15 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Аудиофайл превышает лимит 15 МБ.")
        return await orch.transcribe_audio(
            audio_bytes=audio_bytes,
            filename=file.filename or "speech.wav",
            content_type=file.content_type or "audio/wav",
            model=model,
        )

    @router.post("/audio/speech")
    async def synthesize_speech_route(request: Request, payload: SpeechRequest) -> Response:
        _guard_ta_ai_media(request, "tts")
        _, _, orch, _ = _components(request)
        res = await orch.synthesize_speech(
            text=payload.input,
            voice=payload.voice,
            response_format=payload.response_format,
            model=payload.model,
        )
        if not res.get("ok"):
            status_code = 503 if not res.get("configured", True) else 502
            raise HTTPException(status_code=status_code, detail=res.get("error") or "Ошибка синтеза речи.")
        return Response(
            content=res["audio"],
            media_type=res["contentType"],
            headers={
                "Cache-Control": "no-store",
                "X-Speech-Model": str(res.get("model") or "GigaChat/SaluteSpeech"),
            },
        )

    @router.post("/embeddings")
    async def create_embeddings_route(request: Request, payload: EmbeddingsRequest) -> dict[str, Any]:
        _guard_ta_ai_media(request, "emb")
        _, _, orch, _ = _components(request)
        return await orch.create_embeddings(inputs=payload.input, model=payload.model)

    @router.post("/rag-search")
    async def system_rag_search_route(request: Request, payload: RagSearchRequest) -> dict[str, Any]:
        store, _, orch, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        return await run_system_rag_search(
            store=store,
            orchestrator=orch,
            owner_id=owner_id,
            query=payload.query,
            main_db_path=settings.db_path,
            limit=payload.limit,
            scope=payload.scope,
            include_proposal=payload.includeProposal,
        )

    @router.post("/task-proposal")
    async def task_proposal_route(request: Request, payload: TaskProposalRequest) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        return build_assignment_proposal(
            store=store,
            owner_id=owner_id,
            query=payload.query,
            course_query=payload.courseQuery,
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
                    "stepTitle": res.get("stepTitle") or body.stepTitle,
                    "groupName": res.get("groupName") or body.groupName,
                    "tab": res.get("tab") or "program",
                    "summary": res.get("summary") or "",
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

    @router.post("/publish-assignment/apply")
    async def apply_publish_assignment_route(request: Request, body: ApplyPublishAssignmentRequest) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            res = apply_publish_assignment(
                store=store,
                owner_id=owner_id,
                payload=body.model_dump(),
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
        return _build_state_payload(store, cfg, owner_id, scope, user_info, dsh_worker=_dsh_worker(request, settings), settings=settings)

    @router.post("/demo/reset")
    async def demo_reset(request: Request) -> dict[str, Any]:
        store, _, _, cfg = _components(request)
        owner_id, scope, user_info = _resolve_context(request, settings)
        if scope != "demo":
            raise HTTPException(
                status_code=400,
                detail="Сброс и тумблеры стенда доступны только в режиме «Демо-стенд Кейса №3».",
            )
        summary = seed_demo_stand(
            store,
            reset=True,
            stand_now_iso=cfg.stand_now_iso,
            presentations_dir=cfg.presentations_dir,
        )
        payload = _build_state_payload(store, cfg, owner_id, scope, user_info, dsh_worker=_dsh_worker(request, settings), settings=settings)
        payload["resetSummary"] = summary
        return payload

    @router.post("/demo/toggles")
    async def demo_toggles(request: Request, body: DemoTogglesRequest) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, scope, _ = _resolve_context(request, settings)
        if scope != "demo":
            raise HTTPException(
                status_code=400,
                detail="Сброс и тумблеры стенда доступны только в режиме «Демо-стенд Кейса №3».",
            )
        if body.pdfConflict is not None:
            set_pdf_conflict(store, bool(body.pdfConflict))
        if body.promptInjection is not None:
            set_prompt_injection(store, bool(body.promptInjection))
        if body.scheduleOutage is not None:
            set_schedule_outage(store, bool(body.scheduleOutage))
        return {
            "ok": True,
            "standState": store.get_stand_state(),
            "materials": store.list_materials(owner_id=owner_id),
        }

    @router.post("/chat")
    async def agent_chat(request: Request, body: ChatRequest) -> dict[str, Any]:
        store, _, orch, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        if not body.forceLocal:
            _assert_model_subscription_allowed(store, cfg, owner_id, body.model)
        try:
            norm_images = normalize_attachment_images(body.attachmentImages)
        except ValueError as exc:
            raise _translate_store_err(exc) from exc
        eff_mode = "chat" if str(body.mode or "").strip().lower() == "chat" else "work"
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
            model_id=body.model,
            reasoning_effort=body.reasoningEffort,
        )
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
        _, _, orch, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        raw_bytes = await file.read(262_145)
        if len(raw_bytes) > 262_144:
            raise HTTPException(status_code=413, detail="Файл слишком большой (максимум 256 КБ).")
        try:
            text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            text = raw_bytes.decode("cp1251", errors="replace")

        return await orch.handle_message(
            message=message,
            owner_id=owner_id,
            active_draft_id=active_draft_id.strip() or None,
            selected_course=selected_course.strip() or None,
            attachment_text=text,
            attachment_filename=file.filename or "submission.sql",
            agent_mode=mode,
            perm_mode=perm_mode,
        )

    @router.get("/chat-sessions")
    async def list_chat_sessions(request: Request) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        return {"ok": True, "sessions": store.list_chat_sessions(owner_id=owner_id)}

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
        try:
            sess = store.get_chat_session(session_id, owner_id=owner_id)
            if not sess:
                raise LookupError(f"Чат «{session_id}» не найден.")
            msgs = store.list_chat_messages(session_id, owner_id=owner_id)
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
        return res

    def _prepare_chat_turn(
        store: Any,
        cfg: Any,
        owner_id: str,
        session_id: str,
        body: SessionMessageRequest,
    ) -> tuple[dict[str, Any], list[dict[str, str]], dict[str, Any] | None, str, list[dict[str, Any]]]:
        if not body.forceLocal:
            _assert_model_subscription_allowed(store, cfg, owner_id, body.model)
        try:
            norm_images = normalize_attachment_images(body.attachmentImages, body.attachments)
            if session_id == "new":
                sess = store.create_chat_session(
                    owner_id=owner_id,
                    title="Новый чат",
                    model=body.model or "gigachat3",
                    course_id=body.selectedCourse,
                )
            else:
                sess = store.get_chat_session(session_id, owner_id=owner_id)
                if not sess:
                    raise LookupError(f"Чат «{session_id}» не найден.")
            sid = sess["id"]
            if not body.forceLocal:
                _assert_model_subscription_allowed(store, cfg, owner_id, body.model or sess.get("model"))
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
        return sess, history, session_mem, user_text, norm_images

    async def _run_chat_turn(
        orch: Any,
        owner_id: str,
        sess: dict[str, Any],
        history: list[dict[str, str]],
        session_mem: dict[str, Any] | None,
        user_text: str,
        body: SessionMessageRequest,
        norm_images: list[dict[str, Any]] | None = None,
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        sid = sess["id"]
        if str(body.model or "").strip() == "deepseek-harness" and not body.forceLocal:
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
        eff_chat_model = str(body.model or sess.get("model") or "").strip() or None
        return await orch.handle_message(
            message=user_text,
            owner_id=owner_id,
            history=history,
            selected_course=body.selectedCourse or sess.get("courseId"),
            attachment_text=body.attachmentText,
            attachment_filename=body.attachmentFilename,
            attachment_images=norm_images or None,
            force_local=body.forceLocal,
            agent_mode="chat",
            session_memory=session_mem,
            model_id=eff_chat_model,
            session_id=f"chat-{sid}",
            reasoning_effort=body.reasoningEffort,
            on_event=on_event,
        )

    def _finalize_chat_turn(
        store: Any,
        owner_id: str,
        sess: dict[str, Any],
        user_text: str,
        body: SessionMessageRequest,
        res: dict[str, Any],
    ) -> dict[str, Any]:
        sid = sess["id"]
        reply_text = str(res.get("reply") or res.get("error") or "Готово.")
        store.add_chat_message(
            sid,
            owner_id=owner_id,
            role="assistant",
            content=reply_text,
            model_label="Локально" if body.forceLocal else body.modelLabel,
            meta=_build_assistant_meta(res, user_text, force_local=body.forceLocal),
        )
        if body.model and body.model != sess.get("model"):
            store.update_chat_session(sid, owner_id=owner_id, model=body.model)
        updated_sess = store.get_chat_session(sid, owner_id=owner_id)
        msgs = store.list_chat_messages(sid, owner_id=owner_id)
        return {**res, "session": updated_sess, "messages": msgs}

    @router.post("/chat-sessions/{session_id}/messages")
    async def post_chat_session_message(
        request: Request, session_id: str, body: SessionMessageRequest
    ) -> dict[str, Any]:
        store, _, orch, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        sess, history, session_mem, user_text, norm_images = _prepare_chat_turn(
            store, cfg, owner_id, session_id, body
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
            norm_images=norm_images,
            on_event=collector.record_event,
        )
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
        sess, history, session_mem, user_text, norm_images = _prepare_chat_turn(
            store, cfg, owner_id, session_id, body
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
                norm_images=norm_images,
                on_event=push_ev,
            ),
            finalize=lambda res: _finalize_chat_turn(store, owner_id, sess, user_text, body, res),
        )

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

    @router.get("/work-sessions")
    async def list_work_sessions(
        request: Request, project_id: str | None = Query(default=None)
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        return {"ok": True, "sessions": store.list_work_sessions(owner_id=owner_id, project_id=project_id)}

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
        try:
            sess = store.get_work_session(session_id, owner_id=owner_id)
            if not sess:
                raise LookupError(f"Рабочая задача «{session_id}» не найдена.")
            _attach_workspace_files(sess, owner_id, _dsh_worker(request, settings))
            msgs = store.list_work_messages(session_id, owner_id=owner_id)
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
        store: Any,
        cfg: Any,
        owner_id: str,
        session_id: str,
        body: SessionMessageRequest,
    ) -> tuple[dict[str, Any], str, dict[str, Any] | None, list[dict[str, str]], dict[str, Any] | None, str, str, list[dict[str, Any]]]:
        if not body.forceLocal:
            _assert_model_subscription_allowed(store, cfg, owner_id, body.model)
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
                    model=body.model or "gigachat3",
                    course_id=eff_course,
                    active_draft_id=body.activeDraftId,
                    project_id=body.projectId,
                )
                proj_ctx = req_proj_ctx
            else:
                sess = store.get_work_session(session_id, owner_id=owner_id)
                if not sess:
                    raise LookupError(f"Рабочая задача «{session_id}» не найдена.")
                eff_pid = sess.get("projectId") or body.projectId
                proj_ctx = (
                    store.get_work_project(eff_pid, owner_id=owner_id, include_file_contents=True)
                    if eff_pid
                    else None
                )
            sid = sess["id"]
            if not body.forceLocal:
                _assert_model_subscription_allowed(store, cfg, owner_id, body.model or sess.get("model"))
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
        eff_model = str(body.model or sess.get("model") or "gigachat3").strip()
        return sess, eff_perm, proj_ctx, history, session_mem, user_text, eff_model, norm_images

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
        eff_model: str,
        body: SessionMessageRequest,
        norm_images: list[dict[str, Any]] | None = None,
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        sid = sess["id"]
        if eff_model == "deepseek-harness" and not body.forceLocal and not norm_images:
            res = await _run_work_dsh_turn(
                _dsh_worker(request, settings),
                owner_id=owner_id,
                session_id=sid,
                prompt=user_text,
                attachment_text=body.attachmentText,
                attachment_filename=body.attachmentFilename,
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
        return await orch.handle_message(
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
            project_context=proj_ctx,
            session_memory=session_mem,
            model_id=eff_model,
            session_id=sid,
            reasoning_effort=body.reasoningEffort,
            on_event=on_event,
        )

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
        reply_text = str(res.get("reply") or res.get("error") or "Готово.")
        draft_obj = res.get("draft")
        next_draft_id = draft_obj["id"] if isinstance(draft_obj, dict) and draft_obj.get("id") else None
        next_status = "awaiting_approval" if (res.get("draft") or res.get("preview")) else None
        store.add_work_message(
            sid,
            owner_id=owner_id,
            role="assistant",
            content=reply_text,
            model_label="Локально" if body.forceLocal else body.modelLabel,
            tools_called=res.get("toolsCalled") or [],
            sources=res.get("sources") or [],
            meta=_build_assistant_meta(res, user_text, force_local=body.forceLocal),
            active_draft_id=next_draft_id,
            status=next_status,
        )
        if body.permMode or body.model:
            store.update_work_session(
                sid,
                owner_id=owner_id,
                perm_mode=body.permMode if body.permMode else None,
                model=body.model if body.model else None,
            )
        updated_sess = _attach_workspace_files(store.get_work_session(sid, owner_id=owner_id), owner_id, worker)
        msgs = store.list_work_messages(sid, owner_id=owner_id)
        return {**res, "session": updated_sess, "messages": msgs}

    @router.post("/work-sessions/{session_id}/messages")
    async def post_work_session_message(
        request: Request, session_id: str, body: SessionMessageRequest
    ) -> dict[str, Any]:
        store, _, orch, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        sess, eff_perm, proj_ctx, history, session_mem, user_text, eff_model, norm_images = _prepare_work_turn(
            store, cfg, owner_id, session_id, body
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
            norm_images=norm_images,
            on_event=collector.record_event,
        )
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
        sess, eff_perm, proj_ctx, history, session_mem, user_text, eff_model, norm_images = _prepare_work_turn(
            store, cfg, owner_id, session_id, body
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
                norm_images=norm_images,
                on_event=push_ev,
            ),
            finalize=lambda res: _finalize_work_turn(store, owner_id, sess, user_text, body, res, worker=worker),
        )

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
        _assert_model_subscription_allowed(store, cfg, owner_id, model)
        raw_bytes = await file.read(262_145)
        if len(raw_bytes) > 262_144:
            raise HTTPException(status_code=413, detail="Файл слишком большой (максимум 256 КБ).")
        try:
            text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            text = raw_bytes.decode("cp1251", errors="replace")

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

        eff_model = str(model or sess.get("model") or "gigachat3").strip()
        if eff_model == "deepseek-harness":
            res = await _run_work_dsh_turn(
                _dsh_worker(request, settings),
                owner_id=owner_id,
                session_id=sid,
                prompt=message,
                attachment_text=text,
                attachment_filename=fname,
                project_context=proj_ctx,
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
            **res,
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
        return res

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
