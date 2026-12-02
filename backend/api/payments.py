"""Фасад headless API роутов эквайринга (ЮKassa / Pally / Т-Касса): пополнение СБП/картой РФ, возвраты и webhook."""

from __future__ import annotations

from fastapi import APIRouter

from ..config import Settings
from .payments_common import (
    AdminDirectRefundPayload,
    AdminReviewRefundPayload,
    PaymentsTopupPayload,
    TBankSandboxSimulatePayload,
    WalletRefundRequestPayload,
    _build_payment_return_url,
    _complete_and_notify_payment_succeeded,
    _notify_student_refund_tg,
    _pally_from,
    _publish_refund_rt,
    _tbank_from,
    _yookassa_from,
)
from .payments_reconcile import (
    dispatch_payment_refund,
    reconcile_pally_payment_intent,
    reconcile_payment_intent,
    reconcile_payment_refund,
    reconcile_tbank_payment_intent,
)
from .payments_refunds import register_refund_routes
from .payments_topup import execute_wallet_topup, register_topup_routes
from .payments_webhooks import register_webhook_routes


def create_payments_router(settings: Settings) -> APIRouter:
    """Собирает роутер эквайринга из модулей пополнения, webhook-обработчиков и возвратов."""
    router = APIRouter()
    register_topup_routes(router, settings)
    register_webhook_routes(router, settings)
    register_refund_routes(router, settings)
    return router


__all__ = [
    "AdminDirectRefundPayload",
    "AdminReviewRefundPayload",
    "PaymentsTopupPayload",
    "TBankSandboxSimulatePayload",
    "WalletRefundRequestPayload",
    "_build_payment_return_url",
    "_complete_and_notify_payment_succeeded",
    "_notify_student_refund_tg",
    "_pally_from",
    "_publish_refund_rt",
    "_tbank_from",
    "_yookassa_from",
    "create_payments_router",
    "dispatch_payment_refund",
    "execute_wallet_topup",
    "reconcile_pally_payment_intent",
    "reconcile_payment_intent",
    "reconcile_payment_refund",
    "reconcile_tbank_payment_intent",
]
