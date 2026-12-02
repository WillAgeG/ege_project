"""Webhook-обработчики эквайринга (ЮKassa, Pally, Т-Касса) и sandbox-симуляция Т-Кассы."""

from __future__ import annotations

import hmac
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse

from ..config import Settings
from ..pally import normalize_pally_status, verify_pally_signature
from ..tbank import is_tbank_webhook_ip, normalize_tbank_status, verify_tbank_token
from ..yookassa import is_yookassa_webhook_ip
from .admin import _extract_admin_token
from .auth_docs import client_ip, current_user
from .payments_common import (
    TBankSandboxSimulatePayload,
    _complete_and_notify_payment_succeeded,
    _notify_student_refund_tg,
    _publish_refund_rt,
    _yookassa_from,
)
from .payments_reconcile import reconcile_payment_intent, reconcile_payment_refund


def register_webhook_routes(router: APIRouter, settings: Settings) -> None:
    """Регистрирует webhook-эндпоинты ЮKassa, Pally и Т-Касса."""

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

        expected_admin = str(getattr(settings, "admin_api_token", "") or "").strip()
        cand_admin = _extract_admin_token(request)
        has_admin_tok = bool(expected_admin and cand_admin and hmac.compare_digest(cand_admin, expected_admin))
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
