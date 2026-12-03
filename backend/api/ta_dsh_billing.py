"""Роуты состояния, DSH Worker (approvals/questions/usage), квот, подписок, речи и эмбеддингов."""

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
from ..tbank import TBankClient, TBankError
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
    public_quota_summary,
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
from .telegram import send_telegram_to_user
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
    _is_payments_configured,
    _is_subscription_demo_allowed,
    _resolve_and_assert_turn_model,
    _resolve_context,
    _resolve_live_catalog,
    _safe_att_list,
    _translate_store_err,
    normalize_attachment_images,
)



def _extract_user_id_from_owner(owner_id: str | None) -> int | None:
    raw = str(owner_id or "").strip()
    if not raw.startswith("user-"):
        return None
    try:
        uid = int(raw[5:])
    except ValueError:
        return None
    return uid if uid > 0 else None


async def reconcile_subscription_order(
    ta_store: Any,
    order_id: str,
    *,
    payments_cfg: Any | None = None,
    tbank: TBankClient | None = None,
    yookassa: YooKassaClient | None = None,
    pally: PallyClient | None = None,
    db: Any | None = None,
    realtime: Any | None = None,
    telegram: Any | None = None,
) -> dict[str, Any]:
    """Сверяет статус заказа подписки ИИ с платёжным провайдером и идемпотентно активирует подписку."""
    order = ta_store.get_subscription_order(order_id)
    if not order:
        return {"order": None, "subscription": None, "activatedNow": False, "changed": False}
    if order.get("status") != "pending" or not order.get("providerPaymentId"):
        return {"order": order, "subscription": None, "activatedNow": False, "changed": False}

    prov = str(order.get("provider") or "").strip().lower()
    sub: dict[str, Any] | None = None
    activated_now = False
    changed = False

    if (
        prov == "tbank"
        and tbank is not None
        and not getattr(tbank, "is_local_mock", False)
        and (payments_cfg is None or bool(getattr(payments_cfg, "tbank_configured", False)))
    ):
        remote = await tbank.get_state(str(order["providerPaymentId"]))
        amt_kopecks = int(remote.get("amountKopecks") or 0)
        remote_status = str(remote.get("status") or "pending").strip().lower()
        expected_kopecks = int(order["amountRub"]) * 100
        if (amt_kopecks > 0 and amt_kopecks < expected_kopecks) or (
            remote_status == "succeeded" and expected_kopecks > 0 and amt_kopecks <= 0
        ):
            order = ta_store.mark_subscription_order_canceled(order["orderId"], reason="amount_mismatch") or order
            changed = True
        elif remote_status == "succeeded":
            done = ta_store.complete_subscription_order_succeeded(
                order["orderId"],
                provider_payment_id=str(remote.get("id") or order["providerPaymentId"]),
            )
            order = done.get("order") or order
            sub = done.get("subscription")
            activated_now = bool(done.get("activatedNow"))
            changed = activated_now
        elif remote_status == "canceled":
            order = (
                ta_store.mark_subscription_order_canceled(
                    order["orderId"],
                    reason=str(remote.get("rawStatus") or "canceled").lower(),
                )
                or order
            )
            changed = True

    elif (
        prov == "yookassa"
        and yookassa is not None
        and (payments_cfg is None or bool(getattr(payments_cfg, "yookassa_configured", False)))
    ):
        remote = await yookassa.get_payment(str(order["providerPaymentId"]))
        remote_status = str(remote.get("status") or "pending").strip().lower()
        remote_paid = bool(remote.get("paid"))
        amt_obj = remote.get("amount") if isinstance(remote.get("amount"), dict) else {}
        try:
            parsed_amt = float(amt_obj.get("value") or 0)
        except (TypeError, ValueError):
            parsed_amt = 0.0
        currency = str(amt_obj.get("currency") or "RUB").upper()
        if (
            currency != "RUB"
            or (parsed_amt > 0 and parsed_amt + 0.01 < float(order["amountRub"]))
            or (remote_status == "succeeded" and remote_paid and float(order["amountRub"]) > 0 and parsed_amt <= 0)
        ):
            order = ta_store.mark_subscription_order_canceled(order["orderId"], reason="amount_mismatch") or order
            changed = True
        elif remote_status == "succeeded" and remote_paid:
            done = ta_store.complete_subscription_order_succeeded(
                order["orderId"],
                provider_payment_id=str(remote.get("id") or order["providerPaymentId"]),
            )
            order = done.get("order") or order
            sub = done.get("subscription")
            activated_now = bool(done.get("activatedNow"))
            changed = activated_now
        elif remote_status == "canceled":
            order = ta_store.mark_subscription_order_canceled(order["orderId"], reason="canceled") or order
            changed = True

    elif (
        prov == "pally"
        and pally is not None
        and (payments_cfg is None or bool(getattr(payments_cfg, "pally_configured", False)))
    ):
        remote = await pally.get_bill_status(str(order["providerPaymentId"]))
        remote_status = str(remote.get("status") or "pending").strip().lower()
        currency = str(remote.get("currency") or "RUB").upper()
        try:
            parsed_amt = float(remote.get("amount") or 0)
        except (TypeError, ValueError):
            parsed_amt = 0.0
        if (
            currency != "RUB"
            or (parsed_amt > 0 and parsed_amt + 0.01 < float(order["amountRub"]))
            or (remote_status == "succeeded" and float(order["amountRub"]) > 0 and parsed_amt <= 0)
        ):
            order = ta_store.mark_subscription_order_canceled(order["orderId"], reason="amount_mismatch") or order
            changed = True
        elif remote_status == "succeeded":
            done = ta_store.complete_subscription_order_succeeded(
                order["orderId"],
                provider_payment_id=str(remote.get("id") or order["providerPaymentId"]),
            )
            order = done.get("order") or order
            sub = done.get("subscription")
            activated_now = bool(done.get("activatedNow"))
            changed = activated_now
        elif remote_status == "canceled":
            order = (
                ta_store.mark_subscription_order_canceled(
                    order["orderId"],
                    reason=str(remote.get("rawStatus") or "canceled").lower(),
                )
                or order
            )
            changed = True

    if activated_now:
        uid = _extract_user_id_from_owner(order.get("ownerId"))
        plan_obj = get_plan(str(order.get("planId") or "start"))
        plan_name = str(plan_obj.get("name") or order.get("planId") or "Подписка")
        if realtime is not None and db is not None and uid:
            try:
                realtime.publish(
                    db,
                    channel="all",
                    event_type="payments.subscription.succeeded",
                    title="Подписка ИИ активирована",
                    message=f"«{plan_name}» · {int(order.get('amountRub') or 0)} ₽",
                    payload={
                        "userId": uid,
                        "orderId": order["orderId"],
                        "planId": order["planId"],
                        "amountRub": int(order.get("amountRub") or 0),
                    },
                )
            except Exception:
                pass
        if telegram is not None and db is not None and uid:
            try:
                tg_text = (
                    f"✨ <b>Подписка «Вектор ИИ · {plan_name}» активирована</b>\n"
                    f"Сумма: <b>{int(order.get('amountRub') or 0)} ₽</b>"
                )
                await send_telegram_to_user(db, telegram, uid, tg_text)
            except Exception:
                pass

    return {
        "order": order,
        "subscription": sub,
        "activatedNow": activated_now,
        "changed": changed,
    }


def register_dsh_billing_routes(router: APIRouter, settings: Settings) -> None:
    """Регистрирует эндпоинты состояния, DSH Worker, подписок, аудио и моделей."""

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
            request=request,
        )

    @router.get("/dsh-worker/status")
    async def get_dsh_worker_status(request: Request) -> dict[str, Any]:
        _components(request)
        _resolve_context(request, settings)
        worker = _dsh_worker(request, settings)
        return {"ok": True, **worker.status()}

    @router.post("/dsh-worker/run")
    async def run_dsh_worker_turn(request: Request, body: DshWorkerRunRequest) -> dict[str, Any]:
        store, _, _, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        _check_ta_rate_limit(request, owner_id, bucket="dsh")
        worker = _dsh_worker(request, settings)
        st = worker.status()
        if not st.get("enabled") or not st.get("ready"):
            raise HTTPException(
                status_code=503,
                detail="Изолированный воркер DeepSeek Harness недоступен (проверьте DSH_WORKER_ENABLED и API-ключ).",
            )
        _resolve_and_assert_turn_model(request, store, cfg, owner_id, "deepseek-harness")
        sid = str(body.sessionId or f"dsh-{uuid.uuid4().hex[:8]}").strip()
        release_slot = _acquire_ta_inflight(request, owner_id, bucket="dsh")
        try:
            res = await worker.run_session_turn(
                owner_id=owner_id,
                session_id=sid,
                prompt=body.prompt,
                files=body.files or None,
                timeout_sec=body.timeoutSec,
            )
        finally:
            release_slot()
        if isinstance(res, dict) and isinstance(res.get("usage"), dict) and int(res["usage"].get("totalTokens") or 0) > 0:
            try:
                store.record_usage_log(
                    owner_id=owner_id,
                    session_id=sid,
                    request_id=f"dsh-{sid[:12]}",
                    agent_mode="work",
                    provider=str(res.get("provider") or ""),
                    model=str(res.get("model") or "deepseek-harness"),
                    usage=res["usage"],
                    cost_usd=float(res.get("costUsd") or 0.0),
                    cost_rub=float(res.get("costRub") or 0.0),
                    duration_ms=int(res.get("durationMs") or 0),
                )
            except Exception:
                pass
        return res

    @router.post("/dsh-worker/sessions/{session_id}/compact")
    async def compact_dsh_worker_session(request: Request, session_id: str) -> dict[str, Any]:
        store, _, _, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        _check_ta_rate_limit(request, owner_id, bucket="compact")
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

    @router.get("/dsh-worker/approvals")
    async def list_dsh_worker_approvals(
        request: Request,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        worker = _dsh_worker(request, settings)
        return {
            "ok": True,
            "approvals": worker.list_pending_approvals(owner_id=owner_id, session_id=session_id),
        }

    @router.post("/dsh-worker/approvals/{approval_id}/resolve")
    async def resolve_dsh_worker_approval(
        request: Request,
        approval_id: str,
        body: DshApprovalResolveRequest,
    ) -> dict[str, Any]:
        _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        worker = _dsh_worker(request, settings)
        try:
            resolved = worker.resolve_approval(
                approval_id=approval_id,
                owner_id=owner_id,
                decision=body.decision,
            )
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True, "approval": resolved}

    @router.get("/dsh-worker/questions")
    async def list_dsh_worker_questions(
        request: Request,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        worker = _dsh_worker(request, settings)
        return {
            "ok": True,
            "questions": worker.list_pending_questions(owner_id=owner_id, session_id=session_id),
        }

    @router.post("/dsh-worker/questions/{question_id}/answer")
    async def answer_dsh_worker_question(
        request: Request,
        question_id: str,
        body: DshQuestionAnswerRequest,
    ) -> dict[str, Any]:
        _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        worker = _dsh_worker(request, settings)
        try:
            answered = worker.answer_user_question(
                question_id=question_id,
                owner_id=owner_id,
                answers=body.answers,
                cancelled=body.cancelled,
            )
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True, "question": answered}

    @router.get("/dsh-worker/usage")
    async def get_dsh_worker_usage(request: Request) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        user_ov = store.get_user_quota_override(owner_id) if hasattr(store, "get_user_quota_override") else None
        since_iso = str(user_ov.get("quotaResetAt") or "").strip() or None if isinstance(user_ov, dict) else None
        return {
            "ok": True,
            "window5h": store.summarize_usage(owner_id, window_hours=5.0, since_iso=since_iso),
            "window7d": store.summarize_usage(owner_id, window_hours=168.0, since_iso=since_iso),
            "total": store.summarize_usage(owner_id),
            "recent": store.list_usage_logs(owner_id, limit=20),
        }

    def _strip_usage_costs(summary: dict[str, Any] | None) -> dict[str, Any]:
        if not isinstance(summary, dict):
            return {}
        out = {k: v for k, v in summary.items() if k not in {"costUsd", "costRub"}}
        raw_by_model = out.get("byModel")
        if isinstance(raw_by_model, list):
            out["byModel"] = [
                {mk: mv for mk, mv in row.items() if mk not in {"costUsd", "costRub"}}
                for row in raw_by_model
                if isinstance(row, dict)
            ]
        return out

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
        user_ov = store.get_user_quota_override(owner_id) if hasattr(store, "get_user_quota_override") else None
        since_iso = str(user_ov.get("quotaResetAt") or "").strip() or None if isinstance(user_ov, dict) else None
        w5 = store.summarize_usage(owner_id, window_hours=5.0, since_iso=since_iso)
        w7 = store.summarize_usage(owner_id, window_hours=168.0, since_iso=since_iso)
        tot = store.summarize_usage(owner_id)
        sub = store.get_subscription(owner_id)
        overrides = store.get_plan_limits_overrides() if hasattr(store, "get_plan_limits_overrides") else None
        model_prices = store.get_model_prices_overrides() if hasattr(store, "get_model_prices_overrides") else None
        pricing_settings = store.get_pricing_settings() if hasattr(store, "get_pricing_settings") else None
        if hasattr(store, "get_owner_quota_summary"):
            quota_raw = store.get_owner_quota_summary(
                owner_id,
                sub=sub,
                overrides=overrides,
                model_prices=model_prices,
                pricing_settings=pricing_settings,
            )
        else:
            quota_raw = build_quota_summary(
                sub["planId"],
                w5,
                w7,
                overrides=overrides,
                model_prices=model_prices,
                pricing_settings=pricing_settings,
            )
        quota = public_quota_summary(quota_raw)
        live_cat = _resolve_live_catalog(request, store, cfg, include_disabled=False)
        spec = live_cat.resolve_spec(model)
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
            "window5h": _strip_usage_costs(w5),
            "window7d": _strip_usage_costs(w7),
            "total": _strip_usage_costs(tot),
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
        sub = store.get_subscription(owner_id)
        overrides = store.get_plan_limits_overrides() if hasattr(store, "get_plan_limits_overrides") else None
        model_prices = store.get_model_prices_overrides() if hasattr(store, "get_model_prices_overrides") else None
        pricing_settings = store.get_pricing_settings() if hasattr(store, "get_pricing_settings") else None
        if hasattr(store, "get_owner_quota_summary"):
            quota_raw = store.get_owner_quota_summary(
                owner_id,
                sub=sub,
                overrides=overrides,
                model_prices=model_prices,
                pricing_settings=pricing_settings,
            )
        else:
            w5 = store.summarize_usage(owner_id, window_hours=5.0)
            w7 = store.summarize_usage(owner_id, window_hours=168.0)
            quota_raw = build_quota_summary(
                sub["planId"],
                w5,
                w7,
                overrides=overrides,
                model_prices=model_prices,
                pricing_settings=pricing_settings,
            )
        quota = public_quota_summary(quota_raw)
        live_cat = _resolve_live_catalog(request, store, cfg, include_disabled=False)
        avail = decorate_available_models(
            live_cat.public_models(),
            sub["planId"],
            plan_overrides=live_cat.required_plans,
        )
        plans = list_paid_plans_public(
            sub["planId"],
            avail,
            overrides=overrides,
            plan_overrides=live_cat.required_plans,
        )
        return {
            "subscription": {**sub, "quota": quota},
            "quota": quota,
            "plans": plans,
            "availableModels": avail,
            "defaultModelId": live_cat.default_model_id,
            "modelsCatalogManaged": True,
        }

    @router.get("/subscription")
    async def get_subscription_route(request: Request) -> dict[str, Any]:
        store, _, _, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        snap = _subscription_snapshot(request, store, cfg, owner_id)
        pay_cfg = getattr(settings, "payments", None)
        payments_configured, active_prov = _is_payments_configured(pay_cfg)
        return {
            "ok": True,
            **snap,
            "paymentsConfigured": payments_configured,
            "paymentProvider": active_prov,
            "supportTelegram": "willagex",
            "demoActivationAllowed": False,
        }

    @router.post("/subscription/checkout")
    async def checkout_subscription_route(
        request: Request,
        body: SubscriptionCheckoutRequest,
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, user_info = _resolve_context(request, settings)
        raw_plan = str(body.planId or "").strip().lower()
        if raw_plan not in SUBSCRIPTION_PLANS:
            raise HTTPException(status_code=400, detail="Неизвестный тариф подписки.")
        plan = get_plan(raw_plan)

        if raw_plan == "free":
            raise HTTPException(
                status_code=400,
                detail="Переход на тариф «Бесплатный» происходит автоматически после окончания оплаченного периода.",
            )

        pay_cfg = getattr(settings, "payments", None)
        if pay_cfg is not None and pay_cfg.active_provider == "tbank" and bool(getattr(pay_cfg, "tbank_configured", False)):
            tbank = getattr(request.app.state, "tbank", None)
            if tbank is None:
                tbank = TBankClient(
                    pay_cfg,
                    http_getter=lambda: getattr(request.app.state, "http", None),
                )
                request.app.state.tbank = tbank
            method = "card" if str(body.method or "").strip().lower() == "card" else "sbp"
            uid_num = int((user_info or {}).get("id") or 0)
            order_id = f"sub-{uuid.uuid4().hex[:10]}"
            base_url = public_base_url(request, settings)
            ret_rel = sanitize_next_url(body.returnPath, default_url="/teacher")
            sep = "&" if "?" in ret_rel else "?"
            return_url = f"{base_url}{ret_rel}{sep}sub_order={order_id}"
            fail_url = f"{return_url}&pay_status=fail"
            notification_url = f"{base_url}/api/payments/tbank/webhook"
            try:
                tb_res = await tbank.create_payment(
                    order_id=order_id,
                    amount_rub=int(plan["priceRub"]),
                    method=method,
                    description=f"Подписка «Вектор ИИ · {plan['name']}» на 30 дней",
                    notification_url=notification_url,
                    success_url=return_url,
                    fail_url=fail_url,
                    customer_email=str(body.receiptEmail or "").strip() or None,
                    data={
                        "order_id": order_id,
                        "owner_id": owner_id,
                        "plan_id": raw_plan,
                        "user_id": str(uid_num),
                    },
                )
            except TBankError as exc:
                raise HTTPException(
                    status_code=exc.status,
                    detail={"code": exc.code, "message": exc.message},
                ) from exc

            store.create_subscription_order(
                order_id=order_id,
                owner_id=owner_id,
                plan_id=raw_plan,
                provider="tbank",
                provider_payment_id=tb_res.get("providerPaymentId"),
                method=method,
                amount_rub=int(plan["priceRub"]),
                confirmation_url=tb_res.get("confirmationUrl") or "",
                sbp_payload=tb_res.get("sbpPayload") or "",
                status=tb_res.get("status") or "pending",
            )
            return {
                "ok": True,
                "activated": False,
                "mode": "tbank",
                "provider": "tbank",
                "sandbox": bool(tb_res.get("sandbox")),
                "localMock": bool(tb_res.get("localMock")),
                "orderId": order_id,
                "paymentId": tb_res.get("providerPaymentId"),
                "confirmationUrl": tb_res.get("confirmationUrl"),
                "paymentUrl": tb_res.get("paymentUrl") or "",
                "sbpPayload": tb_res.get("sbpPayload") or "",
                "sbpQrDataUri": tb_res.get("sbpQrDataUri") or "",
                "plan": plan,
            }

        if pay_cfg is not None and pay_cfg.active_provider == "pally" and bool(getattr(pay_cfg, "pally_configured", False)):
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
            store.create_subscription_order(
                order_id=intent_id,
                owner_id=owner_id,
                plan_id=raw_plan,
                provider="pally",
                provider_payment_id=pl_res.get("providerPaymentId"),
                method=method,
                amount_rub=int(plan["priceRub"]),
                confirmation_url=pl_res.get("confirmationUrl") or "",
                status=pl_res.get("status") or "pending",
            )
            return {
                "ok": True,
                "activated": False,
                "mode": "pally",
                "provider": "pally",
                "orderId": intent_id,
                "paymentId": pl_res.get("providerPaymentId"),
                "confirmationUrl": pl_res.get("confirmationUrl"),
                "plan": plan,
            }

        if pay_cfg is not None and pay_cfg.active_provider == "yookassa" and bool(getattr(pay_cfg, "yookassa_configured", False)):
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
            sep = "&" if "?" in ret_rel else "?"
            try:
                yk_res = await yk.create_payment(
                    intent_id=intent_id,
                    user_id=uid_num,
                    amount_rub=int(plan["priceRub"]),
                    fee_rub=0,
                    total_rub=int(plan["priceRub"]),
                    method=method,
                    idempotency_key=idem_key,
                    return_url=f"{base_url}{ret_rel}{sep}sub_order={intent_id}",
                    customer_email=str(body.receiptEmail or "").strip() or None,
                    description=f"Подписка «Вектор ИИ · {plan['name']}» на 30 дней",
                )
            except YooKassaError as exc:
                raise HTTPException(
                    status_code=exc.status_code,
                    detail={"code": exc.code, "message": exc.message},
                ) from exc
            store.create_subscription_order(
                order_id=intent_id,
                owner_id=owner_id,
                plan_id=raw_plan,
                provider="yookassa",
                provider_payment_id=yk_res.get("providerPaymentId"),
                method=method,
                amount_rub=int(plan["priceRub"]),
                confirmation_url=yk_res.get("confirmationUrl") or "",
                status=yk_res.get("status") or "pending",
            )
            return {
                "ok": True,
                "activated": False,
                "mode": "yookassa",
                "provider": "yookassa",
                "orderId": intent_id,
                "paymentId": yk_res.get("providerPaymentId"),
                "confirmationUrl": yk_res.get("confirmationUrl"),
                "plan": plan,
            }

        raise HTTPException(
            status_code=503,
            detail={
                "code": "payments_not_configured",
                "message": "Онлайн-оплата временно недоступна: напишите в Telegram @willagex, и мы подключим подписку вручную.",
            },
        )

    @router.get("/subscription/orders/{order_id}")
    async def get_subscription_order_route(request: Request, order_id: str) -> dict[str, Any]:
        store, _, _, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        order = store.get_subscription_order(order_id)
        if not order:
            raise HTTPException(status_code=404, detail="Заказ подписки не найден.")
        if order["ownerId"] != owner_id:
            raise HTTPException(status_code=403, detail="Нет доступа к чужому заказу подписки.")

        activated_now = False
        pay_cfg = getattr(settings, "payments", None)
        if order.get("status") == "pending" and order.get("providerPaymentId") and pay_cfg is not None:
            prov = str(order.get("provider") or "").strip().lower()
            tbank_cli = getattr(request.app.state, "tbank", None)
            yk_cli = getattr(request.app.state, "yookassa", None)
            pl_cli = getattr(request.app.state, "pally", None)
            if prov == "tbank" and bool(getattr(pay_cfg, "tbank_configured", False)) and tbank_cli is None:
                tbank_cli = TBankClient(
                    pay_cfg,
                    http_getter=lambda: getattr(request.app.state, "http", None),
                )
                request.app.state.tbank = tbank_cli
            elif prov == "yookassa" and bool(getattr(pay_cfg, "yookassa_configured", False)) and yk_cli is None:
                yk_cli = YooKassaClient(
                    pay_cfg,
                    http_getter=lambda: getattr(request.app.state, "http", None),
                )
                request.app.state.yookassa = yk_cli
            elif prov == "pally" and bool(getattr(pay_cfg, "pally_configured", False)) and pl_cli is None:
                pl_cli = PallyClient(
                    pay_cfg,
                    payouts_cfg=getattr(settings, "payouts", None),
                    http_getter=lambda: getattr(request.app.state, "http", None),
                )
                request.app.state.pally = pl_cli

            rec = await reconcile_subscription_order(
                store,
                order["orderId"],
                payments_cfg=pay_cfg,
                tbank=tbank_cli,
                yookassa=yk_cli,
                pally=pl_cli,
                db=getattr(request.app.state, "db", None),
                realtime=getattr(request.app.state, "realtime", None),
                telegram=getattr(request.app.state, "telegram", None),
            )
            order = rec.get("order") or order
            activated_now = bool(rec.get("activatedNow"))

        snap = _subscription_snapshot(request, store, cfg, owner_id)
        return {
            "ok": True,
            "order": order,
            "activatedNow": activated_now,
            **snap,
        }

    @router.get("/models")
    async def get_models(request: Request) -> dict[str, Any]:
        store, _, orch, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        snap = _subscription_snapshot(request, store, cfg, owner_id)
        try:
            remote = await orch.list_models()
        except Exception:
            remote = {"configured": False, "models": []}
        merged: dict[str, Any] = dict(remote) if isinstance(remote, dict) else {}
        merged.update(
            {
                "ok": True,
                "availableModels": snap["availableModels"],
                "defaultModelId": snap["defaultModelId"],
                "modelsCatalogManaged": True,
                "plans": snap["plans"],
            }
        )
        return merged

    def _guard_ta_ai_media(req: Request, bucket: str) -> None:
        user = current_user(req, settings)
        if user is None:
            raise HTTPException(status_code=401, detail="Требуется авторизация.")
        if bool(getattr(settings, "phone_verification_required", False)) and not bool(getattr(user, "contact_verified", False)):
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "phone_verification_required",
                    "message": "Укажите номер телефона, чтобы пользоваться ИИ-сервисами.",
                },
            )
        _check_ta_rate_limit(req, f"u:{user.id}", bucket=bucket, limit=30, window_sec=60)

    @router.post("/audio/transcriptions")
    async def transcribe_audio_route(
        request: Request,
        file: UploadFile = File(...),
        model: str | None = Form(default=None),
    ) -> dict[str, Any]:
        _guard_ta_ai_media(request, "asr")
        store, _, orch, _ = _components(request)
        audio_bytes = await file.read()
        if not audio_bytes:
            raise HTTPException(status_code=400, detail="Пустой аудиофайл.")
        if len(audio_bytes) > 15 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Аудиофайл превышает лимит 15 МБ.")
        res = await orch.transcribe_audio(
            audio_bytes=audio_bytes,
            filename=file.filename or "speech.wav",
            content_type=file.content_type or "audio/wav",
            model=model,
        )
        media_usage = res.pop("_usage", None) if isinstance(res, dict) else None
        if (
            isinstance(res, dict)
            and res.get("ok")
            and res.get("provider") == "gemini"
            and isinstance(media_usage, dict)
            and int(media_usage.get("totalTokens") or 0) > 0
        ):
            try:
                owner_id, _, _ = _resolve_context(request, settings)
                store.record_usage_log(
                    owner_id=owner_id,
                    session_id="",
                    request_id=f"asr-{uuid.uuid4().hex[:8]}",
                    agent_mode="asr",
                    provider="gemini",
                    model=str(res.get("model") or "gemini-3.5-transcribe"),
                    usage=media_usage,
                    status="ok",
                )
            except Exception:
                pass
        return res

    @router.post("/audio/speech")
    async def synthesize_speech_route(request: Request, payload: SpeechRequest) -> Response:
        _guard_ta_ai_media(request, "tts")
        store, _, orch, _ = _components(request)
        res = await orch.synthesize_speech(
            text=payload.input,
            voice=payload.voice,
            response_format=payload.response_format,
            model=payload.model,
        )
        media_usage = res.pop("_usage", None) if isinstance(res, dict) else None
        if not res.get("ok"):
            status_code = 503 if not res.get("configured", True) else 502
            raise HTTPException(status_code=status_code, detail=res.get("error") or "Ошибка синтеза речи.")
        if (
            res.get("provider") == "gemini"
            and isinstance(media_usage, dict)
            and int(media_usage.get("totalTokens") or 0) > 0
        ):
            try:
                owner_id, _, _ = _resolve_context(request, settings)
                store.record_usage_log(
                    owner_id=owner_id,
                    session_id="",
                    request_id=f"tts-{uuid.uuid4().hex[:8]}",
                    agent_mode="tts",
                    provider="gemini",
                    model=str(res.get("model") or "gemini-3.8-flash-tts"),
                    usage=media_usage,
                    status="ok",
                )
            except Exception:
                pass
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

