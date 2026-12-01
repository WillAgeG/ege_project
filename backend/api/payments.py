"""Headless API роуты эквайринга (ЮKassa API v3): пополнение СБП/картой РФ, чеки 54-ФЗ и webhook."""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from ..config import Settings
from ..pally import PallyClient, normalize_pally_status, verify_pally_signature
from ..tbank import TBankClient, TBankError, is_tbank_webhook_ip, normalize_tbank_status, verify_tbank_token
from ..yookassa import YooKassaClient, YooKassaError, is_yookassa_webhook_ip
from .admin import _clamp_limit, _extract_admin_token, _require_admin
from .auth_docs import client_ip, current_user, public_base_url, require_user, sanitize_next_url
from .telegram import send_telegram_to_user


class PaymentsTopupPayload(BaseModel):
    amount: int = Field(..., ge=1, le=200_000)
    method: str = Field(default="sbp", max_length=16)
    cardId: str | None = Field(default=None, max_length=64)
    planId: str | None = Field(default=None, max_length=32)
    receiptEmail: str = Field(default="", max_length=254)
    returnPath: str = Field(default="", max_length=256)


class WalletRefundRequestPayload(BaseModel):
    amount: int | None = Field(default=None, ge=1, le=200_000)
    paymentIntentId: str | None = Field(default=None, max_length=64)
    reason: str = Field(default="", max_length=250)
    receiptEmail: str = Field(default="", max_length=254)


class AdminDirectRefundPayload(BaseModel):
    amount: int | None = Field(default=None, ge=1, le=200_000)
    reason: str = Field(default="", max_length=250)


class AdminReviewRefundPayload(BaseModel):
    reviewNote: str = Field(default="", max_length=400)


class TBankSandboxSimulatePayload(BaseModel):
    orderId: str = Field(..., min_length=1, max_length=64)
    status: str = Field(default="CONFIRMED", max_length=32)


def _yookassa_from(request: Request, settings: Settings) -> YooKassaClient:
    yk = getattr(request.app.state, "yookassa", None)
    if yk is None:
        yk = YooKassaClient(
            settings.payments,
            http_getter=lambda: getattr(request.app.state, "http", None),
        )
        request.app.state.yookassa = yk
    return yk


def _pally_from(request: Request, settings: Settings) -> PallyClient:
    pl = getattr(request.app.state, "pally", None)
    if pl is None:
        pl = PallyClient(
            settings.payments,
            payouts_cfg=settings.payouts,
            http_getter=lambda: getattr(request.app.state, "http", None),
        )
        request.app.state.pally = pl
    return pl


def _tbank_from(request: Request, settings: Settings) -> TBankClient:
    tb = getattr(request.app.state, "tbank", None)
    if tb is None:
        tb = TBankClient(
            settings.payments,
            http_getter=lambda: getattr(request.app.state, "http", None),
        )
        request.app.state.tbank = tb
    return tb


def _build_payment_return_url(request: Request, settings: Settings, intent_id: str, return_path: str) -> str:
    base = public_base_url(request, settings)
    safe_rel = sanitize_next_url(return_path, default_url="/")
    parts = urlsplit(safe_rel)
    q_items = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "payment_intent"]
    q_items.append(("payment_intent", str(intent_id)))
    rel_out = urlunsplit(("", "", parts.path or "/", urlencode(q_items), parts.fragment))
    return f"{base}{rel_out}"


async def _complete_and_notify_payment_succeeded(
    db: Any,
    intent_id: str,
    *,
    provider_payment_id: str,
    realtime: Any | None = None,
    telegram: Any | None = None,
) -> dict[str, Any]:
    res = db.complete_payment_intent_succeeded(intent_id, provider_payment_id=provider_payment_id)
    if res.get("creditedNow"):
        done_intent = res["intent"]
        wallet = res["wallet"]
        is_tutor_deposit = str(done_intent.get("planId") or "") == "tutor_deposit"
        eff_avail = 0
        if is_tutor_deposit:
            try:
                tut_summary = db.get_tutor_wallet_summary(int(done_intent["userId"]))
                eff_avail = int((tut_summary or {}).get("availableRub") or 0)
            except Exception:
                eff_avail = 0
        if realtime is not None:
            try:
                if is_tutor_deposit:
                    realtime.publish(
                        db,
                        channel="tutor",
                        event_type="payments.tutor_deposit.succeeded",
                        title="Счёт пополнен",
                        message=f"+{int(done_intent['amountRub'])} ₽ ({done_intent['method'].upper()})",
                        payload={
                            "intentId": done_intent["id"],
                            "userId": done_intent["userId"],
                            "planId": "tutor_deposit",
                            "amountRub": int(done_intent["amountRub"]),
                            "availableRub": eff_avail,
                        },
                    )
                else:
                    realtime.publish(
                        db,
                        channel="all",
                        event_type="payments.topup.succeeded",
                        title="Баланс пополнен",
                        message=f"+{int(done_intent['amountRub'])} ₽ ({done_intent['method'].upper()})",
                        payload={
                            "intentId": done_intent["id"],
                            "userId": done_intent["userId"],
                            "amountRub": int(done_intent["amountRub"]),
                            "balanceRub": int(wallet["balanceRub"]),
                        },
                    )
            except Exception:
                pass
        if telegram is not None:
            m_label = "СБП (0%)" if done_intent["method"] == "sbp" else "Карта РФ (+3%)"
            if is_tutor_deposit:
                tg_text = (
                    f"💳 <b>Счёт пополнен</b>\n"
                    f"Зачислено: <b>{int(done_intent['amountRub'])} ₽</b> ({m_label})\n"
                    f"Доступно на счёте: <b>{eff_avail} ₽</b>"
                )
            else:
                tg_text = (
                    f"💳 <b>Баланс пополнен</b>\n"
                    f"Зачислено: <b>{int(done_intent['amountRub'])} ₽</b> ({m_label})\n"
                    f"Текущий баланс: <b>{int(wallet['balanceRub'])} ₽</b>"
                )
            await send_telegram_to_user(db, telegram, int(done_intent["userId"]), tg_text)
    return res


async def reconcile_payment_intent(
    db: Any,
    yookassa: YooKassaClient,
    intent_id: str,
    *,
    realtime: Any | None = None,
    telegram: Any | None = None,
) -> dict[str, Any]:
    """Сверяет статус платежа напрямую с API ЮKassa (GET /v3/payments/{id}) и идемпотентно зачисляет баланс."""
    intent = db.get_payment_intent(intent_id)
    if not intent:
        raise HTTPException(
            status_code=404,
            detail={"code": "payment_not_found", "message": "Платёжная сессия не найдена."},
        )
    if intent.get("credited") or not intent.get("providerPaymentId"):
        return {
            "intent": intent,
            "wallet": db.get_wallet(intent["userId"]),
            "creditedNow": False,
        }

    remote = await yookassa.get_payment(str(intent["providerPaymentId"]))
    remote_id = str(remote.get("id") or intent["providerPaymentId"]).strip()
    remote_status = str(remote.get("status") or "pending").strip().lower()
    remote_paid = bool(remote.get("paid"))
    amt_obj = remote.get("amount") if isinstance(remote.get("amount"), dict) else {}
    raw_val = amt_obj.get("value")
    currency = str(amt_obj.get("currency") or "RUB").upper()
    try:
        parsed_val = f"{float(raw_val):.2f}"
    except (TypeError, ValueError):
        parsed_val = ""
    expected_val = f"{int(intent['totalRub'])}.00"

    if currency != "RUB" or (parsed_val and parsed_val != expected_val):
        canceled = db.mark_payment_intent_canceled(intent["id"], reason="amount_mismatch")
        return {
            "intent": canceled,
            "wallet": db.get_wallet(intent["userId"]),
            "creditedNow": False,
        }

    if remote_status == "succeeded" and remote_paid:
        return await _complete_and_notify_payment_succeeded(
            db,
            intent["id"],
            provider_payment_id=remote_id,
            realtime=realtime,
            telegram=telegram,
        )

    if remote_status == "canceled":
        details = remote.get("cancellation_details") if isinstance(remote.get("cancellation_details"), dict) else {}
        reason = str(details.get("reason") or "canceled")
        canceled = db.mark_payment_intent_canceled(intent["id"], reason=reason)
        return {
            "intent": canceled,
            "wallet": db.get_wallet(intent["userId"]),
            "creditedNow": False,
        }

    return {
        "intent": intent,
        "wallet": db.get_wallet(intent["userId"]),
        "creditedNow": False,
    }


async def reconcile_pally_payment_intent(
    db: Any,
    pally: PallyClient,
    intent_id: str,
    *,
    realtime: Any | None = None,
    telegram: Any | None = None,
) -> dict[str, Any]:
    """Сверяет статус счёта напрямую с API Pally (GET /bill/status) и идемпотентно зачисляет баланс."""
    intent = db.get_payment_intent(intent_id)
    if not intent:
        raise HTTPException(
            status_code=404,
            detail={"code": "payment_not_found", "message": "Платёжная сессия не найдена."},
        )
    if intent.get("credited") or not intent.get("providerPaymentId"):
        return {
            "intent": intent,
            "wallet": db.get_wallet(intent["userId"]),
            "creditedNow": False,
        }

    remote = await pally.get_bill_status(str(intent["providerPaymentId"]))
    remote_id = str(remote.get("id") or intent["providerPaymentId"]).strip()
    remote_status = str(remote.get("status") or "pending").strip().lower()
    currency = str(remote.get("currency") or "RUB").upper()
    raw_amt = remote.get("amount")
    amt_ok = True
    if raw_amt not in (None, ""):
        try:
            amt_ok = (float(raw_amt) + 0.01) >= float(intent["totalRub"])
        except (TypeError, ValueError):
            amt_ok = True

    if currency != "RUB" or not amt_ok:
        canceled = db.mark_payment_intent_canceled(intent["id"], reason="amount_mismatch")
        return {
            "intent": canceled,
            "wallet": db.get_wallet(intent["userId"]),
            "creditedNow": False,
        }

    if remote_status == "succeeded":
        return await _complete_and_notify_payment_succeeded(
            db,
            intent["id"],
            provider_payment_id=remote_id,
            realtime=realtime,
            telegram=telegram,
        )

    if remote_status == "canceled":
        reason = str(remote.get("rawStatus") or "canceled").lower()
        canceled = db.mark_payment_intent_canceled(intent["id"], reason=reason)
        return {
            "intent": canceled,
            "wallet": db.get_wallet(intent["userId"]),
            "creditedNow": False,
        }

    return {
        "intent": intent,
        "wallet": db.get_wallet(intent["userId"]),
        "creditedNow": False,
    }


async def reconcile_tbank_payment_intent(
    db: Any,
    tbank: TBankClient,
    intent_id: str,
    *,
    realtime: Any | None = None,
    telegram: Any | None = None,
) -> dict[str, Any]:
    """Сверяет статус платежа с Т-Касса API (/v2/GetState) и идемпотентно зачисляет баланс."""
    intent = db.get_payment_intent(intent_id)
    if not intent:
        raise HTTPException(
            status_code=404,
            detail={"code": "payment_not_found", "message": "Платёжная сессия не найдена."},
        )
    if intent.get("credited") or not intent.get("providerPaymentId") or tbank.is_local_mock:
        return {
            "intent": intent,
            "wallet": db.get_wallet(intent["userId"]),
            "creditedNow": False,
        }

    remote = await tbank.get_state(str(intent["providerPaymentId"]))
    remote_id = str(remote.get("id") or intent["providerPaymentId"]).strip()
    remote_status = str(remote.get("status") or "pending").strip().lower()
    amt_kopecks = int(remote.get("amountKopecks") or 0)
    expected_kopecks = int(intent["totalRub"]) * 100

    if amt_kopecks > 0 and amt_kopecks != expected_kopecks:
        canceled = db.mark_payment_intent_canceled(intent["id"], reason="amount_mismatch")
        return {
            "intent": canceled,
            "wallet": db.get_wallet(intent["userId"]),
            "creditedNow": False,
        }

    if remote_status == "succeeded":
        return await _complete_and_notify_payment_succeeded(
            db,
            intent["id"],
            provider_payment_id=remote_id,
            realtime=realtime,
            telegram=telegram,
        )

    if remote_status == "canceled":
        reason = str(remote.get("rawStatus") or "canceled").lower()
        canceled = db.mark_payment_intent_canceled(intent["id"], reason=reason)
        return {
            "intent": canceled,
            "wallet": db.get_wallet(intent["userId"]),
            "creditedNow": False,
        }

    return {
        "intent": intent,
        "wallet": db.get_wallet(intent["userId"]),
        "creditedNow": False,
    }


async def _notify_student_refund_tg(
    db: Any,
    telegram: Any | None,
    refund: dict[str, Any],
    *,
    status: str,
) -> None:
    if telegram is None:
        return
    amt = int(refund.get("amountRub") or 0)
    method_lbl = "СБП" if refund.get("method") == "sbp" else "Карта РФ"
    if status == "succeeded":
        tg_text = (
            f"↩️ <b>Банковский возврат выполнен</b>\n"
            f"Сумма: <b>{amt} ₽</b> ({method_lbl})\n"
            f"Сроки зачисления: 1–3 раб. дня по СБП или 3–10 банковских дней на карту."
        )
    else:
        note = str(refund.get("reviewNote") or refund.get("errorMessage") or "отменён").strip()
        tg_text = (
            f"⚠️ <b>Возврат {amt} ₽ не выполнен ({status})</b>\n"
            f"Причина: {note}\n"
            f"Средства возвращены на баланс вашего кошелька."
        )
    await send_telegram_to_user(db, telegram, int(refund["userId"]), tg_text)


def _publish_refund_rt(
    db: Any,
    realtime: Any | None,
    *,
    event_type: str,
    title: str,
    refund: dict[str, Any],
) -> None:
    if realtime is None:
        return
    try:
        realtime.publish(
            db,
            channel="all",
            event_type=event_type,
            title=title,
            message=f"{refund['id']} · {int(refund.get('amountRub') or 0)} ₽ ({refund.get('status')})",
            payload={
                "refundId": refund["id"],
                "paymentIntentId": refund.get("paymentIntentId"),
                "userId": refund["userId"],
                "amountRub": int(refund.get("amountRub") or 0),
                "status": refund.get("status"),
            },
        )
    except Exception:
        pass


async def reconcile_payment_refund(
    db: Any,
    yookassa: YooKassaClient,
    refund_id: str,
    *,
    tbank: TBankClient | None = None,
    realtime: Any | None = None,
    telegram: Any | None = None,
) -> dict[str, Any]:
    """Сверяет статус возврата с ЮKassa API или Т-Кассой и обновляет баланс/леджер."""
    refund = db.get_payment_refund(refund_id)
    if not refund:
        raise HTTPException(
            status_code=404,
            detail={"code": "refund_not_found", "message": "Заявка на возврат не найдена."},
        )
    if refund.get("status") in ("succeeded", "canceled", "rejected") or not refund.get("providerRefundId"):
        return {
            "refund": refund,
            "wallet": db.get_wallet(refund["userId"]),
            "changed": False,
        }

    if refund.get("provider") == "tbank":
        if tbank is None or tbank.is_local_mock:
            return {
                "refund": refund,
                "wallet": db.get_wallet(refund["userId"]),
                "changed": False,
            }
        remote_tb = await tbank.get_state(str(refund["providerRefundId"]))
        tb_raw = str(remote_tb.get("rawStatus") or "").strip().upper()
        if tb_raw in ("REFUNDED", "PARTIAL_REFUNDED", "REVERSED", "CANCELED", "CANCELLED"):
            remote_status = "succeeded"
            reason = ""
        elif tb_raw == "REJECTED":
            remote_status = "canceled"
            reason = str(remote_tb.get("message") or "rejected_by_tbank")
        else:
            remote_status = "pending"
            reason = ""
        remote_id = str(remote_tb.get("id") or refund["providerRefundId"]).strip()
    else:
        remote = await yookassa.get_refund(str(refund["providerRefundId"]))
        remote_id = str(remote.get("id") or refund["providerRefundId"]).strip()
        remote_status = str(remote.get("status") or "pending").strip().lower()
        details = remote.get("cancellation_details") if isinstance(remote.get("cancellation_details"), dict) else {}
        reason = str(details.get("reason") or "canceled_by_provider")

    if remote_status == "succeeded":
        res = db.complete_payment_refund_succeeded(refund["id"], provider_refund_id=remote_id)
        done_ref = res["refund"]
        if res.get("changed"):
            _publish_refund_rt(db, realtime, event_type="payments.refund.succeeded", title="Банковский возврат выполнен", refund=done_ref)
            await _notify_student_refund_tg(db, telegram, done_ref, status="succeeded")
        return {
            "refund": done_ref,
            "wallet": db.get_wallet(refund["userId"]),
            "changed": bool(res.get("changed")),
        }

    if remote_status == "canceled":
        res = db.cancel_or_reject_payment_refund(refund["id"], next_status="canceled", reason=reason)
        canc_ref = res["refund"]
        if res.get("revertedNow"):
            _publish_refund_rt(db, realtime, event_type="payments.refund.canceled", title="Возврат отменён банком", refund=canc_ref)
            await _notify_student_refund_tg(db, telegram, canc_ref, status="canceled")
        return {
            "refund": canc_ref,
            "wallet": res["wallet"],
            "changed": bool(res.get("revertedNow")),
        }

    return {
        "refund": refund,
        "wallet": db.get_wallet(refund["userId"]),
        "changed": False,
    }


async def dispatch_payment_refund(
    db: Any,
    yookassa: YooKassaClient,
    settings: Settings,
    refund_id: str,
    *,
    tbank: TBankClient | None = None,
    reviewed_by: str = "",
    review_note: str = "",
    realtime: Any | None = None,
    telegram: Any | None = None,
) -> dict[str, Any]:
    """Проводит банковский возврат через ЮKassa или Т-Кассу с идемпотентностью."""
    refund = db.get_payment_refund(refund_id)
    if not refund:
        raise HTTPException(
            status_code=404,
            detail={"code": "refund_not_found", "message": "Заявка на возврат не найдена."},
        )

    cur_st = str(refund.get("status") or "requested")
    if cur_st in ("canceled", "rejected"):
        raise HTTPException(
            status_code=409,
            detail={"code": "refund_closed", "message": "Возврат уже отклонён или отменён."},
        )
    if cur_st == "succeeded":
        return {"refund": refund, "wallet": db.get_wallet(refund["userId"]), "changed": False, "mode": refund.get("provider")}

    if refund.get("providerRefundId"):
        return await reconcile_payment_refund(db, yookassa, refund["id"], tbank=tbank, realtime=realtime, telegram=telegram)

    if refund.get("provider") == "tbank":
        if not settings.payments.tbank_configured:
            raise HTTPException(
                status_code=503,
                detail={"code": "payments_not_configured", "message": "Платёжный провайдер Т-Касса не настроен на сервере."},
            )
        tb_client = tbank or TBankClient(settings.payments)
        try:
            tb_res = await tb_client.cancel_payment(
                provider_payment_id=str(refund.get("providerPaymentId") or ""),
                amount_rub=int(refund["amountRub"]),
                method=str(refund.get("method") or "sbp"),
                description=str(refund.get("reason") or ""),
                customer_email=refund.get("receiptEmail") or None,
                customer_phone=refund.get("receiptPhone") or None,
            )
        except TBankError as exc:
            if exc.status == 400 and exc.code != "receipt_contact_required":
                rev_res = db.cancel_or_reject_payment_refund(
                    refund["id"],
                    next_status="canceled",
                    reason=exc.message,
                    reviewed_by=reviewed_by,
                )
                _publish_refund_rt(db, realtime, event_type="payments.refund.canceled", title="Возврат отклонён Т-Кассой", refund=rev_res["refund"])
                await _notify_student_refund_tg(db, telegram, rev_res["refund"], status="canceled")
                raise
            db.attach_provider_refund(
                refund["id"],
                provider_refund_id=None,
                status="requested",
                reviewed_by=reviewed_by,
                review_note=review_note,
                error_message=exc.message,
            )
            raise

        tb_status = str(tb_res.get("status") or "pending").lower()
        prid = str(tb_res.get("providerRefundId") or "")
        if tb_status == "succeeded":
            res = db.complete_payment_refund_succeeded(
                refund["id"],
                provider_refund_id=prid,
                reviewed_by=reviewed_by,
                review_note=review_note,
            )
            done_ref = res["refund"]
            if res.get("changed"):
                _publish_refund_rt(db, realtime, event_type="payments.refund.succeeded", title="Банковский возврат выполнен", refund=done_ref)
                await _notify_student_refund_tg(db, telegram, done_ref, status="succeeded")
            return {"refund": done_ref, "wallet": db.get_wallet(refund["userId"]), "changed": bool(res.get("changed")), "mode": "tbank"}

        if tb_status == "canceled":
            rev_res = db.cancel_or_reject_payment_refund(
                refund["id"],
                next_status="canceled",
                reason=str(tb_res.get("cancellationReason") or "canceled_by_provider"),
                reviewed_by=reviewed_by,
            )
            db.attach_provider_refund(refund["id"], provider_refund_id=prid, status="canceled")
            _publish_refund_rt(db, realtime, event_type="payments.refund.canceled", title="Возврат отменён Т-Кассой", refund=rev_res["refund"])
            await _notify_student_refund_tg(db, telegram, rev_res["refund"], status="canceled")
            return {"refund": db.get_payment_refund(refund["id"]), "wallet": rev_res["wallet"], "changed": bool(rev_res.get("revertedNow")), "mode": "tbank"}

        pending_ref = db.attach_provider_refund(
            refund["id"],
            provider_refund_id=prid,
            status="pending",
            reviewed_by=reviewed_by,
            review_note=review_note,
            error_message="",
        )
        _publish_refund_rt(db, realtime, event_type="payments.refund.pending", title="Возврат отправлен в Т-Кассу", refund=pending_ref)
        return {"refund": pending_ref, "wallet": db.get_wallet(refund["userId"]), "changed": True, "mode": "tbank"}

    if not settings.payments.yookassa_configured:
        raise HTTPException(
            status_code=503,
            detail={"code": "payments_not_configured", "message": "Платёжный провайдер ЮKassa не настроен на сервере."},
        )

    try:
        yk_res = await yookassa.create_refund(
            refund_id=refund["id"],
            provider_payment_id=str(refund.get("providerPaymentId") or ""),
            amount_rub=int(refund["amountRub"]),
            idempotency_key=refund["idempotencyKey"],
            method=str(refund.get("method") or "sbp"),
            description=str(refund.get("reason") or ""),
            customer_email=refund.get("receiptEmail") or None,
            customer_phone=refund.get("receiptPhone") or None,
        )
    except YooKassaError as exc:
        if exc.status == 400 and exc.code != "receipt_contact_required":
            rev_res = db.cancel_or_reject_payment_refund(
                refund["id"],
                next_status="canceled",
                reason=exc.message,
                reviewed_by=reviewed_by,
            )
            _publish_refund_rt(db, realtime, event_type="payments.refund.canceled", title="Возврат отклонён ЮKassa", refund=rev_res["refund"])
            await _notify_student_refund_tg(db, telegram, rev_res["refund"], status="canceled")
            raise
        db.attach_provider_refund(
            refund["id"],
            provider_refund_id=None,
            status="requested",
            reviewed_by=reviewed_by,
            review_note=review_note,
            error_message=exc.message,
        )
        raise

    yk_status = str(yk_res.get("status") or "pending").lower()
    prid = str(yk_res.get("providerRefundId") or "")
    if yk_status == "succeeded":
        res = db.complete_payment_refund_succeeded(
            refund["id"],
            provider_refund_id=prid,
            reviewed_by=reviewed_by,
            review_note=review_note,
        )
        done_ref = res["refund"]
        if res.get("changed"):
            _publish_refund_rt(db, realtime, event_type="payments.refund.succeeded", title="Банковский возврат выполнен", refund=done_ref)
            await _notify_student_refund_tg(db, telegram, done_ref, status="succeeded")
        return {"refund": done_ref, "wallet": db.get_wallet(refund["userId"]), "changed": bool(res.get("changed")), "mode": "yookassa"}

    if yk_status == "canceled":
        rev_res = db.cancel_or_reject_payment_refund(
            refund["id"],
            next_status="canceled",
            reason=str(yk_res.get("cancellationReason") or "canceled_by_provider"),
            reviewed_by=reviewed_by,
        )
        db.attach_provider_refund(refund["id"], provider_refund_id=prid, status="canceled")
        _publish_refund_rt(db, realtime, event_type="payments.refund.canceled", title="Возврат отменён ЮKassa", refund=rev_res["refund"])
        await _notify_student_refund_tg(db, telegram, rev_res["refund"], status="canceled")
        return {"refund": db.get_payment_refund(refund["id"]), "wallet": rev_res["wallet"], "changed": bool(rev_res.get("revertedNow")), "mode": "yookassa"}

    pending_ref = db.attach_provider_refund(
        refund["id"],
        provider_refund_id=prid,
        status="pending",
        reviewed_by=reviewed_by,
        review_note=review_note,
        error_message="",
    )
    _publish_refund_rt(db, realtime, event_type="payments.refund.pending", title="Возврат отправлен в ЮKassa", refund=pending_ref)
    return {"refund": pending_ref, "wallet": db.get_wallet(refund["userId"]), "changed": True, "mode": "yookassa"}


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


def create_payments_router(settings: Settings) -> APIRouter:
    router = APIRouter()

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

        if intent.get("provider") == "tbank" and intent.get("status") in ("pending", "waiting_for_capture") and settings.payments.tbank_configured:
            tbank = _tbank_from(request, settings)
            res = await reconcile_tbank_payment_intent(
                request.app.state.db,
                tbank,
                intent["id"],
                realtime=getattr(request.app.state, "realtime", None),
                telegram=getattr(request.app.state, "telegram", None),
            )
            if (intent.get("planId") or "") == "tutor_deposit":
                res["tutorSummary"] = request.app.state.db.get_tutor_wallet_summary(int(intent["userId"]))
            return {"ok": True, **res}

        if intent.get("provider") == "pally" and intent.get("status") == "pending" and settings.payments.pally_configured:
            pally = _pally_from(request, settings)
            res = await reconcile_pally_payment_intent(
                request.app.state.db,
                pally,
                intent["id"],
                realtime=getattr(request.app.state, "realtime", None),
                telegram=getattr(request.app.state, "telegram", None),
            )
            if (intent.get("planId") or "") == "tutor_deposit":
                res["tutorSummary"] = request.app.state.db.get_tutor_wallet_summary(int(intent["userId"]))
            return {"ok": True, **res}

        if intent.get("provider") == "yookassa" and intent.get("status") in ("pending", "waiting_for_capture") and settings.payments.yookassa_configured:
            yookassa = _yookassa_from(request, settings)
            res = await reconcile_payment_intent(
                request.app.state.db,
                yookassa,
                intent["id"],
                realtime=getattr(request.app.state, "realtime", None),
                telegram=getattr(request.app.state, "telegram", None),
            )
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

    @router.post("/api/payments/yookassa/webhook")
    async def yookassa_webhook(request: Request) -> dict[str, Any]:
        if settings.payments.yookassa_check_webhook_ip:
            remote_ip = client_ip(request)
            if not is_yookassa_webhook_ip(remote_ip):
                raise HTTPException(
                    status_code=403,
                    detail={"code": "webhook_ip_forbidden", "message": "IP-адрес не входит в allowlist ЮKassa."},
                )

        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail={"code": "invalid_json", "message": "Invalid JSON"}) from exc

        if not isinstance(body, dict):
            return {"ok": True, "ignored": True}

        event_name = str(body.get("event") or "").strip().lower()
        obj = body.get("object") if isinstance(body.get("object"), dict) else {}
        db = request.app.state.db

        if event_name.startswith("payout."):
            from .payouts import _npd_client_from, _payout_gateway_from, reconcile_payout_status

            provider_payout_id = str(obj.get("id") or "").strip()
            meta = obj.get("metadata") if isinstance(obj.get("metadata"), dict) else {}
            meta_payout_id = str(meta.get("payout_id") or "").strip()
            payout = db.get_payout_by_provider_id(provider_payout_id) if provider_payout_id else None
            if payout is None and meta_payout_id:
                payout = db.get_payout(meta_payout_id)
            if payout is None:
                return {"ok": True, "ignored": True}
            if provider_payout_id and not payout.get("providerPayoutId"):
                payout = db.attach_provider_payout(
                    payout["id"],
                    provider="yookassa",
                    provider_payout_id=provider_payout_id,
                    provider_status=payout.get("providerStatus") or "pending",
                ) or payout
            if not settings.payouts.yookassa_payouts_configured:
                return {"ok": True, "ignored": True, "status": payout.get("status")}
            p_res = await reconcile_payout_status(
                db,
                _payout_gateway_from(request, settings),
                _npd_client_from(request, settings),
                payout["id"],
                realtime=getattr(request.app.state, "realtime", None),
                telegram=getattr(request.app.state, "telegram", None),
            )
            return {
                "ok": True,
                "status": (p_res.get("payout") or {}).get("status"),
                "changed": bool(p_res.get("changed")),
            }

        provider_payment_id = str(obj.get("id") or "").strip()
        if event_name.startswith("refund."):
            provider_refund_id = str(obj.get("id") or "").strip()
            refund = db.get_payment_refund_by_provider_id(provider_refund_id) if provider_refund_id else None
            if refund is None:
                meta = obj.get("metadata") if isinstance(obj.get("metadata"), dict) else {}
                meta_ref_id = str(meta.get("refund_id") or "").strip()
                if meta_ref_id:
                    refund = db.get_payment_refund(meta_ref_id)
            if refund is None:
                pay_id = str(obj.get("payment_id") or "").strip()
                if pay_id:
                    cands = [
                        r for r in db.list_payment_refunds(limit=50)
                        if r.get("providerPaymentId") == pay_id and r.get("status") in ("requested", "pending")
                    ]
                    if len(cands) == 1:
                        refund = cands[0]
            if refund is None:
                return {"ok": True, "ignored": True}
            if provider_refund_id and not refund.get("providerRefundId"):
                refund = db.attach_provider_refund(
                    refund["id"],
                    provider_refund_id=provider_refund_id,
                    status=refund.get("status") or "pending",
                ) or refund
            if not settings.payments.yookassa_configured:
                return {"ok": True, "ignored": True, "status": refund.get("status")}
            r_res = await reconcile_payment_refund(
                db,
                _yookassa_from(request, settings),
                refund["id"],
                realtime=getattr(request.app.state, "realtime", None),
                telegram=getattr(request.app.state, "telegram", None),
            )
            return {
                "ok": True,
                "status": (r_res.get("refund") or {}).get("status"),
                "changed": bool(r_res.get("changed")),
            }

        meta = obj.get("metadata") if isinstance(obj.get("metadata"), dict) else {}
        meta_intent_id = str(meta.get("intent_id") or "").strip()

        ta_store = getattr(request.app.state, "teacher_agent_store", None)
        sub_order = None
        if ta_store is not None:
            if meta_intent_id.startswith("sub-") and hasattr(ta_store, "get_subscription_order"):
                sub_order = ta_store.get_subscription_order(meta_intent_id)
            if sub_order is None and provider_payment_id and hasattr(ta_store, "get_subscription_order_by_provider_id"):
                sub_order = ta_store.get_subscription_order_by_provider_id(provider_payment_id)
        if sub_order is not None:
            if not settings.payments.yookassa_configured:
                return {"ok": True, "ignored": True, "status": sub_order.get("status")}
            yookassa = _yookassa_from(request, settings)
            remote_sub = await yookassa.get_payment(str(provider_payment_id or sub_order.get("providerPaymentId") or ""))
            remote_status = str(remote_sub.get("status") or "pending").strip().lower()
            amt_obj = remote_sub.get("amount") if isinstance(remote_sub.get("amount"), dict) else {}
            try:
                parsed_amt = float(amt_obj.get("value") or 0)
            except (TypeError, ValueError):
                parsed_amt = 0.0
            currency = str(amt_obj.get("currency") or "RUB").upper()
            if (
                currency != "RUB"
                or (parsed_amt > 0 and parsed_amt + 0.01 < float(sub_order["amountRub"]))
                or (remote_status == "succeeded" and float(sub_order["amountRub"]) > 0 and parsed_amt <= 0)
            ):
                ta_store.mark_subscription_order_canceled(sub_order["orderId"], reason="amount_mismatch")
                return {"ok": True, "status": "canceled", "activatedNow": False}
            if remote_status == "succeeded" and bool(remote_sub.get("paid")):
                done_sub = ta_store.complete_subscription_order_succeeded(
                    sub_order["orderId"],
                    provider_payment_id=str(remote_sub.get("id") or provider_payment_id or ""),
                )
                return {
                    "ok": True,
                    "status": "succeeded",
                    "subscriptionPlan": (done_sub.get("subscription") or {}).get("planId"),
                    "activatedNow": bool(done_sub.get("activatedNow")),
                }
            if remote_status == "canceled":
                ta_store.mark_subscription_order_canceled(sub_order["orderId"], reason="canceled")
                return {"ok": True, "status": "canceled", "activatedNow": False}
            return {"ok": True, "status": sub_order.get("status") or "pending", "activatedNow": False}

        intent = db.get_payment_intent_by_provider_id(provider_payment_id) if provider_payment_id else None
        if intent is None and meta_intent_id:
            intent = db.get_payment_intent(meta_intent_id)
        if intent is None:
            return {"ok": True, "ignored": True}

        if provider_payment_id and not intent.get("providerPaymentId"):
            intent = db.attach_provider_payment(
                intent["id"],
                provider_payment_id=provider_payment_id,
                confirmation_url=intent.get("confirmationUrl") or "",
                status=intent.get("status") or "pending",
            ) or intent

        if not settings.payments.yookassa_configured:
            return {"ok": True, "ignored": True, "status": intent.get("status")}

        yookassa = _yookassa_from(request, settings)
        res = await reconcile_payment_intent(
            db,
            yookassa,
            intent["id"],
            realtime=getattr(request.app.state, "realtime", None),
            telegram=getattr(request.app.state, "telegram", None),
        )
        return {
            "ok": True,
            "status": (res.get("intent") or {}).get("status"),
            "creditedNow": bool(res.get("creditedNow")),
        }

    @router.post("/api/payments/pally/webhook")
    async def pally_webhook(request: Request) -> dict[str, Any]:
        if not settings.payments.pally_configured:
            raise HTTPException(
                status_code=503,
                detail={"code": "payments_not_configured", "message": "Провайдер Pally не настроен на сервере."},
            )

        ct = str(request.headers.get("content-type") or "").lower()
        body: dict[str, Any] = {}
        if "application/json" in ct:
            try:
                raw_json = await request.json()
                if isinstance(raw_json, dict):
                    body = raw_json
            except Exception as exc:
                raise HTTPException(status_code=400, detail={"code": "invalid_json", "message": "Invalid JSON"}) from exc
        else:
            try:
                form = await request.form()
                body = {str(k): v for k, v in form.items()}
            except Exception:
                try:
                    raw_json = await request.json()
                    if isinstance(raw_json, dict):
                        body = raw_json
                except Exception:
                    body = {}

        inv_id = str(body.get("InvId") or body.get("order_id") or "").strip()
        trs_id = str(body.get("TrsId") or body.get("bill_id") or "").strip()
        out_sum = str(body.get("OutSum") or body.get("out_sum") or "").strip()
        currency_in = str(body.get("CurrencyIn") or body.get("currency_in") or "RUB").strip().upper()
        raw_status = str(body.get("Status") or body.get("status") or "").strip()
        custom_val = str(body.get("custom") or "").strip()
        sig_val = str(body.get("SignatureValue") or body.get("signature_value") or "").strip()

        if not verify_pally_signature(out_sum, inv_id, sig_val, settings.payments.pally_api_token):
            raise HTTPException(
                status_code=403,
                detail={"code": "invalid_signature", "message": "Некорректная подпись Postback Pally."},
            )

        norm_status = normalize_pally_status(raw_status)
        if inv_id.startswith("sub-"):
            ta_store = getattr(request.app.state, "teacher_agent_store", None)
            if ta_store is None:
                return {"ok": True, "ignored": True}
            order = ta_store.get_subscription_order(inv_id) if hasattr(ta_store, "get_subscription_order") else None
            if order is None and trs_id and hasattr(ta_store, "get_subscription_order_by_provider_id"):
                order = ta_store.get_subscription_order_by_provider_id(trs_id)
            if order is not None:
                try:
                    paid_amt = float(out_sum)
                except (TypeError, ValueError):
                    paid_amt = 0.0
                if currency_in != "RUB" or (paid_amt + 0.01) < float(order["amountRub"]):
                    ta_store.mark_subscription_order_canceled(order["orderId"], reason="amount_mismatch")
                    return {"ok": True, "ignored": True, "reason": "amount_mismatch"}
                if norm_status == "succeeded":
                    done = ta_store.complete_subscription_order_succeeded(
                        order["orderId"],
                        provider_payment_id=trs_id or str(order.get("providerPaymentId") or ""),
                    )
                    return {
                        "ok": True,
                        "status": "succeeded",
                        "subscriptionPlan": (done.get("subscription") or {}).get("planId"),
                        "activatedNow": bool(done.get("activatedNow")),
                    }
                if norm_status == "canceled":
                    ta_store.mark_subscription_order_canceled(order["orderId"], reason=raw_status.lower() or "canceled")
                return {"ok": True, "ignored": True, "status": norm_status}

            if norm_status != "succeeded":
                return {"ok": True, "ignored": True, "status": norm_status}
            parts = custom_val.split(":")
            if len(parts) < 3 or parts[0] != "sub":
                return {"ok": True, "ignored": True}
            plan_id = parts[-1].strip().lower()
            owner_id = ":".join(parts[1:-1]).strip()
            if not owner_id:
                return {"ok": True, "ignored": True}
            from ..teacher_agent import get_plan

            plan = get_plan(plan_id)
            if plan is None:
                return {"ok": True, "ignored": True}
            try:
                paid_amt = float(out_sum)
            except (TypeError, ValueError):
                paid_amt = 0.0
            if currency_in != "RUB" or (paid_amt + 0.01) < float(plan["priceRub"]):
                return {"ok": True, "ignored": True, "reason": "amount_mismatch"}
            fallback_oid = inv_id or f"sub-pally-{trs_id}"
            ta_store.create_subscription_order(
                order_id=fallback_oid,
                owner_id=owner_id,
                plan_id=plan["id"],
                provider="pally",
                provider_payment_id=trs_id or None,
                method="sbp",
                amount_rub=int(plan["priceRub"]),
                status="pending",
                ignore_conflict=True,
            )
            done = ta_store.complete_subscription_order_succeeded(
                fallback_oid,
                provider_payment_id=trs_id,
            )
            return {
                "ok": True,
                "status": "succeeded",
                "subscriptionPlan": (done.get("subscription") or {}).get("planId") or plan["id"],
                "activatedNow": bool(done.get("activatedNow")),
            }

        db = request.app.state.db
        intent = db.get_payment_intent(inv_id) if inv_id else None
        if intent is None and trs_id:
            intent = db.get_payment_intent_by_provider_id(trs_id)
        if intent is None:
            return {"ok": True, "ignored": True}

        if trs_id and not intent.get("providerPaymentId"):
            intent = db.attach_provider_payment(
                intent["id"],
                provider_payment_id=trs_id,
                confirmation_url=intent.get("confirmationUrl") or "",
                status=intent.get("status") or "pending",
            ) or intent

        try:
            paid_amt = float(out_sum)
        except (TypeError, ValueError):
            paid_amt = 0.0
        if currency_in != "RUB" or (paid_amt + 0.01) < float(intent["totalRub"]):
            canceled = db.mark_payment_intent_canceled(intent["id"], reason="amount_mismatch")
            return {"ok": True, "status": (canceled or {}).get("status") or "canceled", "creditedNow": False}

        if norm_status == "succeeded":
            res = await _complete_and_notify_payment_succeeded(
                db,
                intent["id"],
                provider_payment_id=trs_id or str(intent.get("providerPaymentId") or inv_id),
                realtime=getattr(request.app.state, "realtime", None),
                telegram=getattr(request.app.state, "telegram", None),
            )
            return {
                "ok": True,
                "status": (res.get("intent") or {}).get("status") or "succeeded",
                "creditedNow": bool(res.get("creditedNow")),
            }

        if norm_status == "canceled":
            canceled = db.mark_payment_intent_canceled(intent["id"], reason=raw_status.lower() or "canceled")
            return {"ok": True, "status": (canceled or {}).get("status") or "canceled", "creditedNow": False}

        return {"ok": True, "status": intent.get("status") or "pending", "creditedNow": False}

    @router.post("/api/payments/tbank/webhook")
    async def tbank_webhook(request: Request) -> PlainTextResponse:
        if settings.payments.tbank_check_webhook_ip:
            remote_ip = client_ip(request)
            if not is_tbank_webhook_ip(remote_ip):
                raise HTTPException(
                    status_code=403,
                    detail={"code": "webhook_ip_forbidden", "message": "IP-адрес не входит в allowlist Т-Банка."},
                )

        if not settings.payments.tbank_configured:
            raise HTTPException(
                status_code=503,
                detail={"code": "payments_not_configured", "message": "Провайдер Т-Касса не настроен на сервере."},
            )

        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail={"code": "invalid_json", "message": "Invalid JSON"}) from exc

        if not isinstance(body, dict):
            return PlainTextResponse("OK", status_code=200, media_type="text/plain")

        expected_term = str(settings.payments.tbank_terminal_key or "").strip()
        incoming_term = str(body.get("TerminalKey") or "").strip()
        if expected_term and incoming_term != expected_term:
            raise HTTPException(
                status_code=403,
                detail={"code": "invalid_terminal", "message": "Некорректный TerminalKey Т-Кассы."},
            )

        if not verify_tbank_token(body, settings.payments.tbank_password):
            raise HTTPException(
                status_code=403,
                detail={"code": "invalid_signature", "message": "Некорректная подпись webhook Т-Кассы."},
            )

        order_id = str(body.get("OrderId") or "").strip()
        payment_id = str(body.get("PaymentId") or "").strip()
        raw_status = str(body.get("Status") or "").strip().upper()
        success_flag = bool(body.get("Success"))
        try:
            amount_kopecks = int(body.get("Amount") or 0)
        except (TypeError, ValueError):
            amount_kopecks = 0

        norm_status = normalize_tbank_status(raw_status)
        if order_id.startswith("sub-"):
            ta_store = getattr(request.app.state, "teacher_agent_store", None)
            if ta_store is None:
                return PlainTextResponse("OK", status_code=200, media_type="text/plain")
            order = ta_store.get_subscription_order(order_id)
            if order is None and payment_id:
                order = ta_store.get_subscription_order_by_provider_id(payment_id)
            if order is None:
                return PlainTextResponse("OK", status_code=200, media_type="text/plain")
            if norm_status == "succeeded" and success_flag:
                if (int(order["amountRub"]) > 0 and amount_kopecks <= 0) or (
                    amount_kopecks > 0 and amount_kopecks < int(order["amountRub"]) * 100
                ):
                    ta_store.mark_subscription_order_canceled(order["orderId"], reason="amount_mismatch")
                else:
                    ta_store.complete_subscription_order_succeeded(
                        order["orderId"],
                        provider_payment_id=payment_id,
                    )
            elif norm_status == "canceled":
                ta_store.mark_subscription_order_canceled(order["orderId"], reason=raw_status.lower() or "canceled")
            return PlainTextResponse("OK", status_code=200, media_type="text/plain")

        db = request.app.state.db
        intent = db.get_payment_intent(order_id) if order_id else None
        if intent is None and payment_id:
            intent = db.get_payment_intent_by_provider_id(payment_id)
        if intent is None:
            return PlainTextResponse("OK", status_code=200, media_type="text/plain")

        if payment_id and not intent.get("providerPaymentId"):
            intent = db.attach_provider_payment(
                intent["id"],
                provider_payment_id=payment_id,
                confirmation_url=intent.get("confirmationUrl") or "",
                status=intent.get("status") or "pending",
            ) or intent

        if norm_status == "refunded":
            rt = getattr(request.app.state, "realtime", None)
            tg = getattr(request.app.state, "telegram", None)
            for ref in db.list_payment_refunds(limit=100):
                if ref.get("status") not in ("requested", "pending"):
                    continue
                if ref.get("paymentIntentId") == intent["id"] or (
                    payment_id and ref.get("providerPaymentId") == payment_id
                ):
                    res = db.complete_payment_refund_succeeded(
                        ref["id"],
                        provider_refund_id=payment_id or str(ref.get("providerRefundId") or intent["id"]),
                    )
                    done_ref = res["refund"]
                    if res.get("changed"):
                        _publish_refund_rt(
                            db,
                            rt,
                            event_type="payments.refund.succeeded",
                            title="Банковский возврат выполнен",
                            refund=done_ref,
                        )
                        await _notify_student_refund_tg(db, tg, done_ref, status="succeeded")
            return PlainTextResponse("OK", status_code=200, media_type="text/plain")

        expected_kopecks = int(intent["totalRub"]) * 100
        if (amount_kopecks > 0 and amount_kopecks != expected_kopecks) or (
            norm_status == "succeeded" and success_flag and expected_kopecks > 0 and amount_kopecks <= 0
        ):
            db.mark_payment_intent_canceled(intent["id"], reason="amount_mismatch")
            return PlainTextResponse("OK", status_code=200, media_type="text/plain")

        if norm_status == "succeeded" and success_flag:
            await _complete_and_notify_payment_succeeded(
                db,
                intent["id"],
                provider_payment_id=payment_id or str(intent.get("providerPaymentId") or intent["id"]),
                realtime=getattr(request.app.state, "realtime", None),
                telegram=getattr(request.app.state, "telegram", None),
            )
        elif norm_status == "canceled":
            db.mark_payment_intent_canceled(intent["id"], reason=raw_status.lower() or "canceled")

        return PlainTextResponse("OK", status_code=200, media_type="text/plain")

    @router.post("/api/payments/tbank/sandbox/simulate")
    async def tbank_sandbox_simulate(
        payload: TBankSandboxSimulatePayload,
        request: Request,
    ) -> dict[str, Any]:
        env_name = str(getattr(settings, "env", "development") or "development").strip().lower()
        if env_name == "production" or not settings.payments.tbank_is_sandbox:
            raise HTTPException(
                status_code=403,
                detail={"code": "sandbox_only", "message": "Симуляция доступна только в режиме Sandbox."},
            )

        import hmac as _hmac

        expected_admin = str(getattr(settings, "admin_api_token", "") or "").strip()
        cand_admin = _extract_admin_token(request)
        has_admin_tok = bool(expected_admin and cand_admin and _hmac.compare_digest(cand_admin, expected_admin))
        user = current_user(request, settings)
        is_admin_user = has_admin_tok or bool(user is not None and (getattr(user, "is_admin", False) or str(getattr(user, "role", "")).lower() == "admin"))
        if not is_admin_user and user is None:
            raise HTTPException(status_code=401, detail={"code": "unauthorized", "message": "Требуется авторизация."})

        raw_status = str(payload.status or "CONFIRMED").strip().upper()
        if raw_status not in ("CONFIRMED", "REJECTED", "DEADLINE_EXPIRED"):
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_status", "message": "Допустимые статусы: CONFIRMED, REJECTED, DEADLINE_EXPIRED."},
            )

        order_id = str(payload.orderId or "").strip()
        if order_id.startswith("sub-"):
            ta_store = getattr(request.app.state, "teacher_agent_store", None)
            if ta_store is None:
                raise HTTPException(status_code=404, detail={"code": "order_not_found", "message": "Заказ не найден."})
            order = ta_store.get_subscription_order(order_id)
            if not order:
                raise HTTPException(status_code=404, detail={"code": "order_not_found", "message": "Заказ подписки не найден."})
            if not is_admin_user:
                allowed_owners = set()
                if user is not None:
                    allowed_owners.add(f"user-{user.id}")
                if order["ownerId"] not in allowed_owners:
                    raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "Нет доступа к чужому заказу."})
            if raw_status == "CONFIRMED":
                done = ta_store.complete_subscription_order_succeeded(
                    order["orderId"],
                    provider_payment_id=str(order.get("providerPaymentId") or f"tb-sbx-{order['orderId']}"),
                )
                return {"ok": True, "status": "succeeded", **done}
            canceled = ta_store.mark_subscription_order_canceled(order["orderId"], reason=raw_status.lower())
            return {"ok": True, "status": "canceled", "order": canceled, "activatedNow": False}

        db = request.app.state.db
        intent = db.get_payment_intent(order_id)
        if not intent:
            raise HTTPException(status_code=404, detail={"code": "payment_not_found", "message": "Платёжная сессия не найдена."})
        if not is_admin_user:
            if user is None or int(intent["userId"]) != int(user.id):
                raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "Нет доступа к чужой платёжной сессии."})

        if raw_status == "CONFIRMED":
            res = await _complete_and_notify_payment_succeeded(
                db,
                intent["id"],
                provider_payment_id=str(intent.get("providerPaymentId") or f"tb-sbx-{intent['id']}"),
                realtime=getattr(request.app.state, "realtime", None),
                telegram=getattr(request.app.state, "telegram", None),
            )
            out: dict[str, Any] = {"ok": True, "status": "succeeded", **res}
            if (intent.get("planId") or "") == "tutor_deposit":
                out["tutorSummary"] = db.get_tutor_wallet_summary(int(intent["userId"]))
            return out

        canceled = db.mark_payment_intent_canceled(intent["id"], reason=raw_status.lower())
        return {
            "ok": True,
            "status": (canceled or {}).get("status") or "canceled",
            "intent": canceled,
            "wallet": db.get_wallet(intent["userId"]),
            "creditedNow": False,
        }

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
        if intent.get("provider") == "tbank" and settings.payments.tbank_configured and intent.get("providerPaymentId"):
            tbank = _tbank_from(request, settings)
            res = await reconcile_tbank_payment_intent(
                request.app.state.db,
                tbank,
                intent["id"],
                realtime=getattr(request.app.state, "realtime", None),
                telegram=getattr(request.app.state, "telegram", None),
            )
            return {"ok": True, **res}

        if intent.get("provider") == "pally" and settings.payments.pally_configured and intent.get("providerPaymentId"):
            pally = _pally_from(request, settings)
            res = await reconcile_pally_payment_intent(
                request.app.state.db,
                pally,
                intent["id"],
                realtime=getattr(request.app.state, "realtime", None),
                telegram=getattr(request.app.state, "telegram", None),
            )
            return {"ok": True, **res}

        if not settings.payments.yookassa_configured or not intent.get("providerPaymentId"):
            return {
                "ok": True,
                "intent": intent,
                "wallet": request.app.state.db.get_wallet(intent["userId"]),
                "creditedNow": False,
            }
        yookassa = _yookassa_from(request, settings)
        res = await reconcile_payment_intent(
            request.app.state.db,
            yookassa,
            intent["id"],
            realtime=getattr(request.app.state, "realtime", None),
            telegram=getattr(request.app.state, "telegram", None),
        )
        return {"ok": True, **res}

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

    return router


__all__ = [
    "create_payments_router",
    "dispatch_payment_refund",
    "execute_wallet_topup",
    "reconcile_payment_intent",
    "reconcile_payment_refund",
    "reconcile_tbank_payment_intent",
]
