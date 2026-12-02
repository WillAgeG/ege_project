"""Роуты возвратов средств из кошелька ученика и админ-модерации возвратов."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request

from ..config import Settings
from .admin import _clamp_limit, _require_admin
from .auth_docs import require_user
from .payments_common import (
    AdminDirectRefundPayload,
    AdminReviewRefundPayload,
    WalletRefundRequestPayload,
    _notify_student_refund_tg,
    _publish_refund_rt,
    _tbank_from,
    _yookassa_from,
)
from .payments_reconcile import dispatch_payment_refund, reconcile_payment_refund


def register_refund_routes(router: APIRouter, settings: Settings) -> None:
    """Регистрирует пользовательские и админские роуты возвратов средств."""

    @router.get("/api/payments/refunds")
    async def payments_list_my_refunds(request: Request, limit: int = 30) -> dict[str, Any]:
        user = require_user(request, settings)
        db = request.app.state.db
        wallet = db.get_wallet(user.id)
        refunds = db.list_payment_refunds(user_id=user.id, limit=_clamp_limit(limit, default=30))
        refundable_intents = db.list_refundable_payment_intents(user.id)
        avail_yk = sum(int(p.get("refundableRub") or 0) for p in refundable_intents)
        refundable_rub = min(int(wallet["balanceRub"]), avail_yk)
        return {
            "ok": True,
            "refunds": refunds,
            "wallet": wallet,
            "refundablePayments": refundable_intents,
            "refundableRub": max(0, refundable_rub),
        }

    @router.post("/api/payments/refunds")
    async def payments_request_refund(payload: WalletRefundRequestPayload, request: Request) -> dict[str, Any]:
        user = require_user(request, settings)
        limiter = getattr(request.app.state, "limiter", None)
        if limiter is not None:
            limiter.check(f"pay_refund:{int(user.id)}", 10, 900)
        db = request.app.state.db
        clean_email = str(payload.receiptEmail or "").strip()[:254]
        if clean_email and "@" not in clean_email:
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_email", "message": "Укажите корректный email для чека возврата 54-ФЗ."},
            )
        wallet = db.get_wallet(user.id)
        target_amt = int(payload.amount) if payload.amount is not None else int(wallet.get("balanceRub") or 0)
        if target_amt <= 0:
            raise HTTPException(
                status_code=400,
                detail={"code": "insufficient_balance", "message": "На балансе кошелька нет доступного остатка для возврата."},
            )
        res = db.create_wallet_refund_request(
            user.id,
            amount_rub=target_amt,
            reason=payload.reason,
            payment_intent_id=payload.paymentIntentId,
            allow_demo_without_intent=False,
            receipt_email=clean_email,
        )
        rt = getattr(request.app.state, "realtime", None)
        for ref in res.get("refunds") or []:
            _publish_refund_rt(db, rt, event_type="payments.refund.requested", title="Запрос возврата остатка", refund=ref)
        tg = getattr(request.app.state, "telegram", None)
        if tg is not None:
            try:
                await tg.notify_admin_alert(
                    "Новый запрос на возврат остатка ЮKassa",
                    f"Пользователь: {user.display_name or user.username} (#{user.id})\n"
                    f"Сумма: {target_amt} ₽\nЗаявок: {len(res.get('refunds') or [])}\n"
                    f"Причина: {payload.reason or 'не указана'}",
                )
            except Exception:
                pass
        return {"ok": True, **res}

    @router.get("/api/admin/refunds")
    async def admin_list_refunds(
        request: Request,
        status: str = "all",
        limit: int = 200,
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        items = request.app.state.db.list_payment_refunds(
            status=None if status in ("", "all") else status,
            limit=_clamp_limit(limit, default=200),
        )
        return {"ok": True, "refunds": items}

    @router.post("/api/admin/payments/{intent_id}/refund")
    async def admin_refund_payment_intent(
        intent_id: str,
        payload: AdminDirectRefundPayload,
        request: Request,
    ) -> dict[str, Any]:
        reviewer = _require_admin(request, settings)
        db = request.app.state.db
        intent = db.get_payment_intent(intent_id)
        if not intent:
            raise HTTPException(
                status_code=404,
                detail={"code": "payment_not_found", "message": "Платёжная сессия не найдена."},
            )
        if intent.get("status") != "succeeded" or not intent.get("credited"):
            raise HTTPException(
                status_code=400,
                detail={"code": "payment_not_refundable", "message": "Возврат возможен только по оплаченному пополнению."},
            )
        avail_pi = int(intent.get("refundableRub") or 0)
        if avail_pi <= 0:
            raise HTTPException(
                status_code=400,
                detail={"code": "refund_exhausted", "message": "По этому платежу средства уже полностью возвращены."},
            )
        wallet = db.get_wallet(intent["userId"])
        max_avail = min(int(wallet.get("balanceRub") or 0), avail_pi)
        target_amt = int(payload.amount) if payload.amount is not None else max_avail
        if target_amt <= 0 or max_avail <= 0:
            raise HTTPException(
                status_code=400,
                detail={"code": "insufficient_balance", "message": "Недостаточно доступного остатка в кошельке ученика для возврата."},
            )
        req_res = db.create_wallet_refund_request(
            intent["userId"],
            amount_rub=target_amt,
            reason=payload.reason or f"Возврат администратором по платежу {intent_id}",
            payment_intent_id=intent_id,
            allow_demo_without_intent=False,
        )
        created_ref = req_res["refund"]
        yookassa = _yookassa_from(request, settings)
        tbank = _tbank_from(request, settings)
        disp_res = await dispatch_payment_refund(
            db,
            yookassa,
            settings,
            created_ref["id"],
            tbank=tbank,
            reviewed_by=reviewer,
            review_note=payload.reason or "Инициировано администратором",
            realtime=getattr(request.app.state, "realtime", None),
            telegram=getattr(request.app.state, "telegram", None),
        )
        return {"ok": True, **disp_res}

    @router.post("/api/admin/refunds/{refund_id}/dispatch")
    async def admin_dispatch_refund(
        refund_id: str,
        payload: AdminReviewRefundPayload,
        request: Request,
    ) -> dict[str, Any]:
        reviewer = _require_admin(request, settings)
        res = await dispatch_payment_refund(
            request.app.state.db,
            _yookassa_from(request, settings),
            settings,
            refund_id,
            tbank=_tbank_from(request, settings),
            reviewed_by=reviewer,
            review_note=payload.reviewNote,
            realtime=getattr(request.app.state, "realtime", None),
            telegram=getattr(request.app.state, "telegram", None),
        )
        return {"ok": True, **res}

    @router.post("/api/admin/refunds/{refund_id}/sync")
    async def admin_sync_refund(refund_id: str, request: Request) -> dict[str, Any]:
        _require_admin(request, settings)
        ref = request.app.state.db.get_payment_refund(refund_id)
        if not ref:
            raise HTTPException(
                status_code=404,
                detail={"code": "refund_not_found", "message": "Заявка на возврат не найдена."},
            )
        prov = str(ref.get("provider") or "")
        prov_ready = (
            (prov == "tbank" and settings.payments.tbank_configured)
            or (prov == "yookassa" and settings.payments.yookassa_configured)
        )
        if not prov_ready or not ref.get("providerRefundId"):
            return {
                "ok": True,
                "refund": ref,
                "wallet": request.app.state.db.get_wallet(ref["userId"]),
                "changed": False,
            }
        res = await reconcile_payment_refund(
            request.app.state.db,
            _yookassa_from(request, settings),
            refund_id,
            tbank=_tbank_from(request, settings),
            realtime=getattr(request.app.state, "realtime", None),
            telegram=getattr(request.app.state, "telegram", None),
        )
        return {"ok": True, **res}

    @router.post("/api/admin/refunds/{refund_id}/reject")
    async def admin_reject_refund(
        refund_id: str,
        payload: AdminReviewRefundPayload,
        request: Request,
    ) -> dict[str, Any]:
        reviewer = _require_admin(request, settings)
        db = request.app.state.db
        res = db.cancel_or_reject_payment_refund(
            refund_id,
            next_status="rejected",
            reason=payload.reviewNote or "Отклонено администратором",
            reviewed_by=reviewer,
        )
        rej_ref = res["refund"]
        if res.get("revertedNow"):
            _publish_refund_rt(
                db,
                getattr(request.app.state, "realtime", None),
                event_type="payments.refund.rejected",
                title="Заявка на возврат отклонена",
                refund=rej_ref,
            )
            await _notify_student_refund_tg(
                db,
                getattr(request.app.state, "telegram", None),
                rej_ref,
                status="rejected",
            )
        return {"ok": True, **res}
