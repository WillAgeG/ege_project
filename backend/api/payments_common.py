"""Общие DTO, клиенты эквайринга и нотификации для API платежей и возвратов."""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import Request
from pydantic import BaseModel, Field

from ..config import Settings
from ..pally import PallyClient
from ..tbank import TBankClient
from ..yookassa import YooKassaClient
from .auth_docs import public_base_url, sanitize_next_url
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
