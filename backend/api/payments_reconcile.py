"""Сверка статусов платежей и проведение возвратов (ЮKassa / Pally / Т-Касса)."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from ..config import Settings
from ..pally import PallyClient
from ..tbank import TBankClient, TBankError
from ..yookassa import YooKassaClient, YooKassaError
from .payments_common import (
    _complete_and_notify_payment_succeeded,
    _notify_student_refund_tg,
    _publish_refund_rt,
)


def _load_intent_for_reconcile(db: Any, intent_id: str, *, skip_check: bool = False) -> tuple[dict[str, Any], dict[str, Any] | None]:
    intent = db.get_payment_intent(intent_id)
    if not intent:
        raise HTTPException(
            status_code=404,
            detail={"code": "payment_not_found", "message": "Платёжная сессия не найдена."},
        )
    if skip_check or intent.get("credited") or not intent.get("providerPaymentId"):
        return intent, {
            "intent": intent,
            "wallet": db.get_wallet(intent["userId"]),
            "creditedNow": False,
        }
    return intent, None


async def _apply_remote_intent_outcome(
    db: Any,
    intent: dict[str, Any],
    *,
    amount_ok: bool,
    remote_status: str,
    remote_id: str,
    cancel_reason: str,
    realtime: Any | None = None,
    telegram: Any | None = None,
) -> dict[str, Any]:
    if not amount_ok:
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
        canceled = db.mark_payment_intent_canceled(intent["id"], reason=cancel_reason)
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


async def reconcile_payment_intent(
    db: Any,
    yookassa: YooKassaClient,
    intent_id: str,
    *,
    realtime: Any | None = None,
    telegram: Any | None = None,
) -> dict[str, Any]:
    """Сверяет статус платежа напрямую с API ЮKassa (GET /v3/payments/{id}) и идемпотентно зачисляет баланс."""
    intent, early = _load_intent_for_reconcile(db, intent_id)
    if early is not None:
        return early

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
    amount_ok = currency == "RUB" and (not parsed_val or parsed_val == expected_val)

    details = remote.get("cancellation_details") if isinstance(remote.get("cancellation_details"), dict) else {}
    eff_status = "succeeded" if (remote_status == "succeeded" and remote_paid) else ("canceled" if remote_status == "canceled" else "pending")
    return await _apply_remote_intent_outcome(
        db,
        intent,
        amount_ok=amount_ok,
        remote_status=eff_status,
        remote_id=remote_id,
        cancel_reason=str(details.get("reason") or "canceled"),
        realtime=realtime,
        telegram=telegram,
    )


async def reconcile_pally_payment_intent(
    db: Any,
    pally: PallyClient,
    intent_id: str,
    *,
    realtime: Any | None = None,
    telegram: Any | None = None,
) -> dict[str, Any]:
    """Сверяет статус счёта напрямую с API Pally (GET /bill/status) и идемпотентно зачисляет баланс."""
    intent, early = _load_intent_for_reconcile(db, intent_id)
    if early is not None:
        return early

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

    return await _apply_remote_intent_outcome(
        db,
        intent,
        amount_ok=currency == "RUB" and amt_ok,
        remote_status=remote_status,
        remote_id=remote_id,
        cancel_reason=str(remote.get("rawStatus") or "canceled").lower(),
        realtime=realtime,
        telegram=telegram,
    )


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
    amount_ok = not (amt_kopecks > 0 and amt_kopecks != expected_kopecks)

    return await _apply_remote_intent_outcome(
        db,
        intent,
        amount_ok=amount_ok,
        remote_status=remote_status,
        remote_id=remote_id,
        cancel_reason=str(remote.get("rawStatus") or "canceled").lower(),
        realtime=realtime,
        telegram=telegram,
    )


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


async def _finalize_refund_dispatch_result(
    db: Any,
    refund: dict[str, Any],
    provider_res: dict[str, Any],
    *,
    mode: str,
    provider_label: str,
    sent_title: str,
    reviewed_by: str,
    review_note: str,
    realtime: Any | None,
    telegram: Any | None,
) -> dict[str, Any]:
    prov_status = str(provider_res.get("status") or "pending").lower()
    prid = str(provider_res.get("providerRefundId") or "")
    if prov_status == "succeeded":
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
        return {"refund": done_ref, "wallet": db.get_wallet(refund["userId"]), "changed": bool(res.get("changed")), "mode": mode}

    if prov_status == "canceled":
        rev_res = db.cancel_or_reject_payment_refund(
            refund["id"],
            next_status="canceled",
            reason=str(provider_res.get("cancellationReason") or "canceled_by_provider"),
            reviewed_by=reviewed_by,
        )
        db.attach_provider_refund(refund["id"], provider_refund_id=prid, status="canceled")
        _publish_refund_rt(db, realtime, event_type="payments.refund.canceled", title=f"Возврат отменён {provider_label}", refund=rev_res["refund"])
        await _notify_student_refund_tg(db, telegram, rev_res["refund"], status="canceled")
        return {"refund": db.get_payment_refund(refund["id"]), "wallet": rev_res["wallet"], "changed": bool(rev_res.get("revertedNow")), "mode": mode}

    pending_ref = db.attach_provider_refund(
        refund["id"],
        provider_refund_id=prid,
        status="pending",
        reviewed_by=reviewed_by,
        review_note=review_note,
        error_message="",
    )
    _publish_refund_rt(db, realtime, event_type="payments.refund.pending", title=sent_title, refund=pending_ref)
    return {"refund": pending_ref, "wallet": db.get_wallet(refund["userId"]), "changed": True, "mode": mode}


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

        return await _finalize_refund_dispatch_result(
            db,
            refund,
            tb_res,
            mode="tbank",
            provider_label="Т-Кассой",
            sent_title="Возврат отправлен в Т-Кассу",
            reviewed_by=reviewed_by,
            review_note=review_note,
            realtime=realtime,
            telegram=telegram,
        )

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

    return await _finalize_refund_dispatch_result(
        db,
        refund,
        yk_res,
        mode="yookassa",
        provider_label="ЮKassa",
        sent_title="Возврат отправлен в ЮKassa",
        reviewed_by=reviewed_by,
        review_note=review_note,
        realtime=realtime,
        telegram=telegram,
    )
