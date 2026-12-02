"""Роуты пополнения кошелька и просмотра/синхронизации платёжных сессий."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request

from ..config import Settings
from ..tbank import TBankError
from ..yookassa import YooKassaError
from .admin import _clamp_limit, _require_admin
from .auth_docs import public_base_url, require_user
from .payments_common import (
    PaymentsTopupPayload,
    _build_payment_return_url,
    _pally_from,
    _tbank_from,
    _yookassa_from,
)
from .payments_reconcile import (
    reconcile_pally_payment_intent,
    reconcile_payment_intent,
    reconcile_tbank_payment_intent,
)


async def execute_wallet_topup(
    request: Request,
    settings: Settings,
    user: Any,
    *,
    amount_rub: int,
    method: str = "sbp",
    card_id: str | None = None,
    plan_id: str | None = None,
    receipt_email: str = "",
    return_path: str = "",
) -> dict[str, Any]:
    """Инициирует платёж через подключённый эквайринг (Т-Касса / Pally / ЮKassa)."""
    limiter = getattr(request.app.state, "limiter", None)
    if limiter is not None:
        limiter.check(f"pay_topup:{int(user.id)}", 20, 600)
    clean_receipt_email = str(receipt_email or "").strip()[:254]
    if clean_receipt_email and "@" not in clean_receipt_email:
        raise HTTPException(
            status_code=400,
            detail={"code": "invalid_email", "message": "Укажите корректный email для фискального чека 54-ФЗ."},
        )

    provider = settings.payments.active_provider
    if provider == "tbank":
        tbank = _tbank_from(request, settings)
        intent = request.app.state.db.create_payment_intent(
            user.id,
            amount_rub=amount_rub,
            method=method,
            plan_id=plan_id,
            provider="tbank",
            receipt_email=clean_receipt_email,
            return_url="",
        )
        return_url = _build_payment_return_url(request, settings, intent["id"], return_path)
        fail_url = f"{return_url}{'&' if '?' in return_url else '?'}pay_status=fail"
        notification_url = f"{public_base_url(request, settings)}/api/payments/tbank/webhook"
        try:
            tb_res = await tbank.create_payment(
                order_id=intent["id"],
                amount_rub=int(intent["totalRub"]),
                method=intent["method"],
                description=f"Пополнение счёта «Вектор» ({int(intent['amountRub'])} ₽)",
                notification_url=notification_url,
                success_url=return_url,
                fail_url=fail_url,
                customer_email=intent.get("receiptEmail") or user.email,
                customer_phone=intent.get("receiptPhone") or None,
                data={
                    "intent_id": intent["id"],
                    "user_id": str(user.id),
                    "method": intent["method"],
                    "plan_id": str(intent.get("planId") or ""),
                },
            )
        except TBankError as exc:
            request.app.state.db.mark_payment_intent_canceled(intent["id"], reason=exc.code)
            raise

        updated = request.app.state.db.attach_provider_payment(
            intent["id"],
            provider_payment_id=tb_res["providerPaymentId"],
            confirmation_url=tb_res["confirmationUrl"],
            status=tb_res["status"],
        )
        has_qr = intent["method"] == "sbp" and bool(tb_res.get("sbpPayload") or tb_res.get("sbpQrDataUri"))
        return {
            "ok": True,
            "mode": "qr" if has_qr else "redirect",
            "provider": "tbank",
            "sandbox": bool(tb_res.get("sandbox")),
            "localMock": bool(tb_res.get("localMock")),
            "intent": updated or intent,
            "confirmationUrl": tb_res["confirmationUrl"],
            "paymentUrl": tb_res.get("paymentUrl") or "",
            "sbpPayload": tb_res.get("sbpPayload") or "",
            "sbpQrDataUri": tb_res.get("sbpQrDataUri") or "",
            "returnUrl": return_url,
        }

    if provider == "pally":
        from ..pally import PallyError

        pally = _pally_from(request, settings)
        intent = request.app.state.db.create_payment_intent(
            user.id,
            amount_rub=amount_rub,
            method=method,
            plan_id=plan_id,
            provider="pally",
            receipt_email=clean_receipt_email,
            return_url="",
        )
        return_url = _build_payment_return_url(request, settings, intent["id"], return_path)
        try:
            pl_res = await pally.create_bill(
                intent_id=intent["id"],
                user_id=user.id,
                amount_rub=intent["amountRub"],
                total_rub=intent["totalRub"],
                method=intent["method"],
                description=f"Пополнение счёта «Вектор» ({int(intent['amountRub'])} ₽)",
                custom_payload=f"uid:{int(user.id)};m:{intent['method']};plan:{intent.get('planId') or ''}",
            )
        except PallyError as exc:
            request.app.state.db.mark_payment_intent_canceled(intent["id"], reason=exc.code)
            raise

        updated = request.app.state.db.attach_provider_payment(
            intent["id"],
            provider_payment_id=pl_res["providerPaymentId"],
            confirmation_url=pl_res["confirmationUrl"],
            status=pl_res["status"],
        )
        return {
            "ok": True,
            "mode": "redirect",
            "provider": "pally",
            "intent": updated or intent,
            "confirmationUrl": pl_res["confirmationUrl"],
            "returnUrl": return_url,
        }

    if provider == "yookassa":
        yookassa = _yookassa_from(request, settings)
        intent = request.app.state.db.create_payment_intent(
            user.id,
            amount_rub=amount_rub,
            method=method,
            plan_id=plan_id,
            provider="yookassa",
            receipt_email=clean_receipt_email,
            return_url="",
        )
        return_url = _build_payment_return_url(request, settings, intent["id"], return_path)
        try:
            yk_res = await yookassa.create_payment(
                intent_id=intent["id"],
                user_id=user.id,
                amount_rub=intent["amountRub"],
                fee_rub=intent["feeRub"],
                total_rub=intent["totalRub"],
                method=intent["method"],
                idempotency_key=intent["idempotencyKey"],
                return_url=return_url,
                customer_email=intent.get("receiptEmail") or user.email,
                customer_phone=intent.get("receiptPhone") or None,
            )
        except YooKassaError as exc:
            request.app.state.db.mark_payment_intent_canceled(intent["id"], reason=exc.code)
            raise

        updated = request.app.state.db.attach_provider_payment(
            intent["id"],
            provider_payment_id=yk_res["providerPaymentId"],
            confirmation_url=yk_res["confirmationUrl"],
            status=yk_res["status"],
        )
        return {
            "ok": True,
            "mode": "redirect",
            "provider": "yookassa",
            "intent": updated or intent,
            "confirmationUrl": yk_res["confirmationUrl"],
        }

    raise HTTPException(
        status_code=503,
        detail={
            "code": "payments_not_configured",
            "message": "Онлайн-пополнение временно недоступно: платёжный шлюз (СБП / карта РФ) ещё не подключён.",
        },
    )


async def _reconcile_intent_by_provider(
    request: Request,
    settings: Settings,
    intent: dict[str, Any],
    *,
    require_pending_status: bool = False,
) -> dict[str, Any] | None:
    db = request.app.state.db
    rt = getattr(request.app.state, "realtime", None)
    tg = getattr(request.app.state, "telegram", None)
    prov = intent.get("provider")
    st = intent.get("status")
    has_pid = bool(intent.get("providerPaymentId"))

    if prov == "tbank" and settings.payments.tbank_configured and (st in ("pending", "waiting_for_capture") if require_pending_status else has_pid):
        return await reconcile_tbank_payment_intent(db, _tbank_from(request, settings), intent["id"], realtime=rt, telegram=tg)
    if prov == "pally" and settings.payments.pally_configured and (st == "pending" if require_pending_status else has_pid):
        return await reconcile_pally_payment_intent(db, _pally_from(request, settings), intent["id"], realtime=rt, telegram=tg)
    if prov == "yookassa" and settings.payments.yookassa_configured and (st in ("pending", "waiting_for_capture") if require_pending_status else has_pid):
        return await reconcile_payment_intent(db, _yookassa_from(request, settings), intent["id"], realtime=rt, telegram=tg)
    if not require_pending_status and prov not in ("tbank", "pally") and settings.payments.yookassa_configured and has_pid:
        return await reconcile_payment_intent(db, _yookassa_from(request, settings), intent["id"], realtime=rt, telegram=tg)
    return None


def register_topup_routes(router: APIRouter, settings: Settings) -> None:
    """Регистрирует роуты пополнения баланса и проверки платёжных сессий."""

    @router.post("/api/payments/topup")
    async def payments_topup(payload: PaymentsTopupPayload, request: Request) -> dict[str, Any]:
        user = require_user(request, settings)
        return await execute_wallet_topup(
            request,
            settings,
            user,
            amount_rub=payload.amount,
            method=payload.method,
            card_id=payload.cardId,
            plan_id=payload.planId,
            receipt_email=payload.receiptEmail,
            return_path=payload.returnPath,
        )

    @router.get("/api/payments/intents")
    async def payments_list_mine(request: Request, limit: int = 30) -> dict[str, Any]:
        user = require_user(request, settings)
        items = request.app.state.db.list_payment_intents(
            user_id=user.id,
            limit=_clamp_limit(limit, default=30),
        )
        return {"ok": True, "intents": items}

    @router.get("/api/payments/intents/{intent_id}")
    async def payments_get_intent(intent_id: str, request: Request) -> dict[str, Any]:
        user = require_user(request, settings)
        intent = request.app.state.db.get_payment_intent(intent_id)
        if not intent:
            raise HTTPException(
                status_code=404,
                detail={"code": "payment_not_found", "message": "Платёжная сессия не найдена."},
            )
        is_admin = bool(getattr(user, "is_admin", False) or str(getattr(user, "role", "") or "").lower() == "admin")
        if int(intent["userId"]) != int(user.id) and not is_admin:
            raise HTTPException(
                status_code=403,
                detail={"code": "forbidden", "message": "Нет доступа к чужой платёжной сессии."},
            )

        res = await _reconcile_intent_by_provider(request, settings, intent, require_pending_status=True)
        if res is not None:
            if (intent.get("planId") or "") == "tutor_deposit":
                res["tutorSummary"] = request.app.state.db.get_tutor_wallet_summary(int(intent["userId"]))
            return {"ok": True, **res}

        out_intent: dict[str, Any] = {
            "ok": True,
            "intent": intent,
            "wallet": request.app.state.db.get_wallet(intent["userId"]),
            "creditedNow": False,
        }
        if (intent.get("planId") or "") == "tutor_deposit":
            out_intent["tutorSummary"] = request.app.state.db.get_tutor_wallet_summary(int(intent["userId"]))
        return out_intent

    @router.get("/api/admin/payments")
    async def admin_list_payments(
        request: Request,
        status: str = "all",
        limit: int = 100,
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        items = request.app.state.db.list_payment_intents(
            status=None if status in ("", "all") else status,
            limit=_clamp_limit(limit, default=100),
        )
        pay_cfg = settings.payments
        active_prov = str(pay_cfg.active_provider or "none")
        configured = active_prov in ("tbank", "pally", "yookassa")
        return {
            "ok": True,
            "payments": items,
            "paymentsGateway": {
                "provider": active_prov if configured else "none",
                "configured": configured,
                "demoPaymentsAllowed": False,
            },
        }

    @router.post("/api/admin/payments/{intent_id}/sync")
    async def admin_sync_payment(intent_id: str, request: Request) -> dict[str, Any]:
        _require_admin(request, settings)
        intent = request.app.state.db.get_payment_intent(intent_id)
        if not intent:
            raise HTTPException(
                status_code=404,
                detail={"code": "payment_not_found", "message": "Платёжная сессия не найдена."},
            )
        res = await _reconcile_intent_by_provider(request, settings, intent, require_pending_status=False)
        if res is not None:
            return {"ok": True, **res}
        return {
            "ok": True,
            "intent": intent,
            "wallet": request.app.state.db.get_wallet(intent["userId"]),
            "creditedNow": False,
        }
