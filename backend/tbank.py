"""Клиент Т-Банка (Т-Касса API v2): СБП QR, карты РФ, SHA-256 подпись, чеки 54-ФЗ и отмена/возврат."""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import re
from typing import Any, Callable
import uuid

import httpx

from .config import PaymentsConfig

DEFAULT_TBANK_API_URL = "https://securepay.tinkoff.ru/v2"
SANDBOX_TBANK_API_URL = "https://rest-api-test.tinkoff.ru/v2"

TBANK_WEBHOOK_CIDRS: tuple[str, ...] = (
    "91.194.226.0/23",
    "91.218.132.0/22",
    "212.233.80.0/22",
)

TBANK_WEBHOOK_NETWORKS = tuple(ipaddress.ip_network(cidr) for cidr in TBANK_WEBHOOK_CIDRS)


class TBankError(Exception):
    """Ошибка взаимодействия с API Т-Кассы или подготовки платёжных параметров."""

    def __init__(self, code: str, message: str, status: int = 502) -> None:
        self.code = code
        self.message = message
        self.status = status
        super().__init__(message)


def is_tbank_webhook_ip(raw_ip: str | None) -> bool:
    """Проверяет, что IP-адрес запроса принадлежит официальным подсетям Т-Банка."""
    candidate = str(raw_ip or "").split(",", 1)[0].strip()
    if not candidate:
        return False
    if "%" in candidate:
        candidate = candidate.split("%", 1)[0]
    try:
        ip_obj = ipaddress.ip_address(candidate)
    except ValueError:
        return False
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    return any(ip_obj in net for net in TBANK_WEBHOOK_NETWORKS)


def _mask_terminal_key(terminal_key: str | None) -> str | None:
    s = str(terminal_key or "").strip()
    if not s:
        return None
    if len(s) <= 4:
        return "*" * len(s)
    return f"{s[:3]}***{s[-3:]}"


def _normalize_phone_e164(raw_phone: str | None) -> str | None:
    digits = re.sub(r"\D+", "", str(raw_phone or ""))
    if len(digits) == 10:
        digits = "7" + digits
    elif len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    if 10 <= len(digits) <= 15:
        return f"+{digits}"
    return None


def compute_tbank_token(params: dict[str, Any], password: str) -> str:
    """Вычисляет SHA-256 подпись запроса/уведомления Т-Кассы API v2."""
    flat: dict[str, str] = {"Password": str(password)}
    for key, val in params.items():
        if key == "Token" or val is None:
            continue
        if isinstance(val, (dict, list, tuple, set)):
            continue
        if isinstance(val, bool):
            flat[str(key)] = "true" if val else "false"
        else:
            flat[str(key)] = str(val)
    concatenated = "".join(flat[k] for k in sorted(flat.keys()))
    return hashlib.sha256(concatenated.encode("utf-8")).hexdigest()


def verify_tbank_token(payload: dict[str, Any], password: str | None) -> bool:
    """Проверяет SHA-256 подпись Token входящего webhook Т-Кассы в constant-time."""
    if not isinstance(payload, dict):
        return False
    incoming = str(payload.get("Token") or "").strip().lower()
    secret = str(password or "").strip()
    if not incoming or not secret:
        return False
    expected = compute_tbank_token(payload, secret).lower()
    return hmac.compare_digest(expected, incoming)


def normalize_tbank_status(raw: str | None) -> str:
    """Приводит статус Т-Кассы к внутреннему статусу ('pending'|'waiting_for_capture'|'succeeded'|'canceled'|'refunded')."""
    up = str(raw or "").strip().upper()
    if up == "CONFIRMED":
        return "succeeded"
    if up in ("AUTHORIZED", "CONFIRMING"):
        return "waiting_for_capture"
    if up in (
        "REJECTED",
        "CANCELED",
        "CANCELLED",
        "REVERSED",
        "DEADLINE_EXPIRED",
        "AUTH_FAIL",
        "ATTEMPTS_EXPIRED",
    ):
        return "canceled"
    if up in ("REFUNDED", "PARTIAL_REFUNDED"):
        return "refunded"
    return "pending"


def build_tbank_receipt(
    *,
    total_rub: int,
    method: str,
    customer_email: str | None,
    customer_phone: str | None,
    cfg: PaymentsConfig,
    description: str = "",
    is_refund: bool = False,
) -> dict[str, Any] | None:
    """Формирует объект Receipt по 54-ФЗ для Т-Кассы API v2 (ФФД 1.05 / 1.2)."""
    if not cfg.tbank_receipt_enabled:
        return None

    clean_email = str(customer_email or "").strip()[:254] or None
    if clean_email and "@" not in clean_email:
        clean_email = None
    clean_phone = _normalize_phone_e164(customer_phone)
    if not clean_email and not clean_phone:
        fallback_email = str(cfg.tbank_fallback_receipt_email or "").strip()[:254] or None
        clean_email = fallback_email if (fallback_email and "@" in fallback_email) else None

    if not clean_email and not clean_phone:
        raise TBankError(
            "receipt_contact_required",
            "Для отправки чека по 54-ФЗ укажите email или подтвердите номер телефона.",
            400,
        )

    amount_kopecks = max(1, int(total_rub)) * 100
    clean_desc = (
        str(description or "").strip()
        or (
            "Возврат неиспользованного остатка баланса «Вектор»"
            if is_refund
            else (
                "Пополнение баланса «Вектор» (СБП, аванс)"
                if method == "sbp"
                else "Пополнение баланса «Вектор» (карта РФ +3%, аванс)"
            )
        )
    )[:128]

    item: dict[str, Any] = {
        "Name": clean_desc,
        "Price": amount_kopecks,
        "Quantity": 1.0,
        "Amount": amount_kopecks,
        "Tax": str(cfg.tbank_tax or "none"),
        "PaymentMethod": str(cfg.tbank_payment_method or "advance"),
        "PaymentObject": str(cfg.tbank_payment_object or "payment"),
    }
    ffd_ver = str(cfg.tbank_ffd_version or "1.05").strip()
    if ffd_ver == "1.2":
        item["MeasurementUnit"] = "шт"

    receipt: dict[str, Any] = {
        "Taxation": str(cfg.tbank_taxation or "usn_income"),
        "Items": [item],
    }
    if ffd_ver == "1.2":
        receipt["FfdVersion"] = "1.2"
    if clean_email:
        receipt["Email"] = clean_email
    if clean_phone:
        receipt["Phone"] = clean_phone
    return receipt


def encode_svg_data_uri(svg_raw: str | None) -> str:
    """Кодирует безопасный SVG в data:image/svg+xml;base64,... для рендеринга через <img src>."""
    txt = str(svg_raw or "").strip()
    if not txt:
        return ""
    if txt.startswith("<?xml"):
        end_decl = txt.find("?>")
        if end_decl != -1:
            txt = txt[end_decl + 2 :].strip()
    if not txt.lower().startswith("<svg"):
        return ""
    b64 = base64.b64encode(txt.encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{b64}"


def _build_sandbox_qr_svg(order_id: str, amount_rub: int) -> str:
    """Генерирует детерминированный SVG-плейсхолдер QR-кода для локального Sandbox."""
    seed = hashlib.sha256(f"{order_id}:{amount_rub}".encode("utf-8")).digest()
    cells: list[str] = []
    size = 21
    cell_px = 8
    pad = 16
    for r in range(size):
        for c in range(size):
            in_tl = r < 7 and c < 7
            in_tr = r < 7 and c >= size - 7
            in_bl = r >= size - 7 and c < 7
            if in_tl or in_tr or in_bl:
                lr = r if r < 7 else r - (size - 7)
                lc = c if c < 7 else c - (size - 7)
                filled = lr in (0, 6) or lc in (0, 6) or (2 <= lr <= 4 and 2 <= lc <= 4)
            else:
                idx = (r * size + c) % len(seed)
                bit = (seed[idx] >> ((r + c) % 8)) & 1
                filled = bool(bit)
            if filled:
                x = pad + c * cell_px
                y = pad + r * cell_px
                cells.append(f'<rect x="{x}" y="{y}" width="{cell_px}" height="{cell_px}" fill="#111622"/>')
    total = pad * 2 + size * cell_px
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {total}" '
        f'width="{total}" height="{total}" role="img" aria-label="Sandbox QR СБП">'
        f'<rect width="{total}" height="{total}" rx="12" fill="#ffffff"/>'
        f"{''.join(cells)}"
        "</svg>"
    )


class TBankClient:
    """Асинхронный клиент Т-Кассы API v2 поверх httpx.AsyncClient."""

    provider_name = "tbank"

    def __init__(
        self,
        cfg: PaymentsConfig,
        *,
        http_getter: Callable[[], httpx.AsyncClient | None] | None = None,
    ) -> None:
        self.cfg = cfg
        self._http_getter = http_getter

    @property
    def is_sandbox(self) -> bool:
        return self.cfg.tbank_is_sandbox

    @property
    def is_local_mock(self) -> bool:
        return bool(
            self.cfg.tbank_sandbox
            and self.cfg.tbank_local_mock
            and not (self.cfg.tbank_terminal_key and self.cfg.tbank_password)
        )

    def status(self) -> dict[str, Any]:
        return {
            "provider": self.cfg.active_provider,
            "configuredProvider": self.cfg.provider,
            "tbankConfigured": self.cfg.tbank_configured,
            "tbankTerminalKeyMasked": _mask_terminal_key(self.cfg.tbank_terminal_key),
            "tbankApiUrl": self.cfg.tbank_api_url,
            "tbankSandbox": self.is_sandbox,
            "tbankLocalMock": self.is_local_mock,
            "tbankSbpQrEnabled": bool(self.cfg.tbank_sbp_qr_enabled),
            "tbankReceiptEnabled": bool(self.cfg.tbank_receipt_enabled),
            "tbankTaxation": self.cfg.tbank_taxation,
            "tbankTax": self.cfg.tbank_tax,
            "tbankCheckWebhookIp": bool(self.cfg.tbank_check_webhook_ip),
        }

    def _require_credentials(self) -> tuple[str, str]:
        if not (self.cfg.tbank_terminal_key and self.cfg.tbank_password):
            raise TBankError(
                "payments_not_configured",
                "Платёжный провайдер Т-Касса (TBANK_TERMINAL_KEY / TBANK_PASSWORD) не настроен.",
                503,
            )
        return str(self.cfg.tbank_terminal_key), str(self.cfg.tbank_password)

    async def _post(self, method: str, payload: dict[str, Any]) -> dict[str, Any]:
        terminal_key, password = self._require_credentials()
        body = {**payload, "TerminalKey": terminal_key}
        body["Token"] = compute_tbank_token(body, password)
        base_url = (self.cfg.tbank_api_url or DEFAULT_TBANK_API_URL).rstrip("/")
        url = f"{base_url}/{method.lstrip('/')}"

        client = self._http_getter() if self._http_getter else None
        owns = False
        if client is None:
            client = httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=10.0))
            owns = True

        try:
            resp = await client.post(
                url,
                json=body,
                headers={"Content-Type": "application/json", "Accept": "application/json"},
            )
        except httpx.HTTPError as exc:
            raise TBankError("tbank_network_error", f"Ошибка подключения к Т-Кассе: {exc}", 502) from exc
        finally:
            if owns:
                await client.aclose()

        try:
            data = resp.json()
        except ValueError:
            data = {}

        if resp.status_code >= 400:
            msg = ""
            if isinstance(data, dict):
                msg = str(data.get("Message") or data.get("Details") or "").strip()
            raise TBankError(
                "tbank_api_error",
                msg or f"Т-Касса вернула HTTP {resp.status_code}",
                400 if resp.status_code == 400 else 502,
            )

        if not isinstance(data, dict):
            raise TBankError("tbank_invalid_response", "Некорректный ответ Т-Кассы.", 502)

        err_code = str(data.get("ErrorCode") or "0").strip()
        if data.get("Success") is False or (err_code not in ("", "0")):
            msg = str(data.get("Message") or data.get("Details") or f"Ошибка Т-Кассы (код {err_code})").strip()
            out_status = 400 if err_code in ("101", "103", "104", "301", "302", "321") else 502
            raise TBankError(f"tbank_err_{err_code or 'unknown'}", msg, out_status)

        return data

    async def init_payment(
        self,
        *,
        order_id: str,
        amount_rub: int,
        method: str = "sbp",
        description: str = "",
        notification_url: str = "",
        success_url: str = "",
        fail_url: str = "",
        customer_email: str | None = None,
        customer_phone: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        clean_method = "card" if str(method or "").strip().lower() == "card" else "sbp"
        amt_rub = int(amount_rub or 0)
        if amt_rub <= 0:
            raise TBankError("invalid_amount", "Сумма платежа должна быть положительной.", 400)
        if clean_method == "sbp" and amt_rub < 10:
            raise TBankError("invalid_amount", "Минимальная сумма оплаты по СБП в Т-Кассе — 10 ₽.", 400)

        amount_kopecks = amt_rub * 100
        clean_desc = (str(description or "").strip() or f"Оплата «Вектор» ({amt_rub} ₽)")[:140]

        if self.is_local_mock:
            pid = f"tb-sbx-{uuid.uuid4().hex[:12]}"
            pay_url = success_url or f"/?pay_status=sandbox&payment_intent={order_id}"
            return {
                "providerPaymentId": pid,
                "status": "pending",
                "rawStatus": "NEW",
                "paymentUrl": pay_url,
                "amountKopecks": amount_kopecks,
            }

        payload: dict[str, Any] = {
            "Amount": amount_kopecks,
            "OrderId": str(order_id),
            "Description": clean_desc,
            "PayType": "O",
        }
        if notification_url:
            payload["NotificationURL"] = str(notification_url)
        if success_url:
            payload["SuccessURL"] = str(success_url)
        if fail_url:
            payload["FailURL"] = str(fail_url)

        extra_data: dict[str, str] = {}
        if data:
            for k, v in data.items():
                if v is not None and str(v).strip() != "":
                    extra_data[str(k)] = str(v)
        if clean_method == "sbp":
            extra_data.setdefault("QR", "true")
        if extra_data:
            payload["DATA"] = extra_data

        receipt = build_tbank_receipt(
            total_rub=amt_rub,
            method=clean_method,
            customer_email=customer_email,
            customer_phone=customer_phone,
            cfg=self.cfg,
            description=clean_desc,
        )
        if receipt is not None:
            payload["Receipt"] = receipt

        raw = await self._post("/Init", payload)
        pid = str(raw.get("PaymentId") or "").strip()
        payment_url = str(raw.get("PaymentURL") or "").strip()
        if not pid:
            raise TBankError("tbank_invalid_response", "Т-Касса не вернула PaymentId.", 502)
        return {
            "providerPaymentId": pid,
            "status": normalize_tbank_status(raw.get("Status")),
            "rawStatus": str(raw.get("Status") or "NEW"),
            "paymentUrl": payment_url,
            "amountKopecks": int(raw.get("Amount") or amount_kopecks),
        }

    async def get_qr(self, provider_payment_id: str, *, data_type: str = "PAYLOAD") -> dict[str, Any]:
        pid = str(provider_payment_id or "").strip()
        if not pid:
            raise TBankError("invalid_payment_id", "Пустой PaymentId Т-Кассы.", 400)
        dt = "IMAGE" if str(data_type or "").strip().upper() == "IMAGE" else "PAYLOAD"
        raw = await self._post(
            "/GetQr",
            {
                "PaymentId": pid,
                "DataType": dt,
            },
        )
        return {
            "providerPaymentId": str(raw.get("PaymentId") or pid),
            "orderId": str(raw.get("OrderId") or ""),
            "dataType": dt,
            "data": str(raw.get("Data") or "").strip(),
        }

    async def create_payment(
        self,
        *,
        order_id: str,
        amount_rub: int,
        method: str = "sbp",
        description: str = "",
        notification_url: str = "",
        success_url: str = "",
        fail_url: str = "",
        customer_email: str | None = None,
        customer_phone: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        clean_method = "card" if str(method or "").strip().lower() == "card" else "sbp"
        init_res = await self.init_payment(
            order_id=order_id,
            amount_rub=amount_rub,
            method=clean_method,
            description=description,
            notification_url=notification_url,
            success_url=success_url,
            fail_url=fail_url,
            customer_email=customer_email,
            customer_phone=customer_phone,
            data=data,
        )
        pid = init_res["providerPaymentId"]
        payment_url = init_res.get("paymentUrl") or ""
        sbp_payload = ""
        sbp_qr_data_uri = ""

        if clean_method == "sbp" and self.cfg.tbank_sbp_qr_enabled:
            if self.is_local_mock:
                sbp_payload = f"https://qr.nspk.ru/SANDBOX-{order_id}"
                sbp_qr_data_uri = encode_svg_data_uri(_build_sandbox_qr_svg(order_id, int(amount_rub)))
            else:
                try:
                    qr_payload_res = await self.get_qr(pid, data_type="PAYLOAD")
                    sbp_payload = qr_payload_res.get("data") or ""
                except TBankError:
                    sbp_payload = ""
                try:
                    qr_img_res = await self.get_qr(pid, data_type="IMAGE")
                    sbp_qr_data_uri = encode_svg_data_uri(qr_img_res.get("data"))
                except TBankError:
                    sbp_qr_data_uri = ""

        confirmation_url = (sbp_payload or payment_url) if clean_method == "sbp" else payment_url
        if not confirmation_url:
            raise TBankError(
                "tbank_invalid_response",
                "Т-Касса не вернула ссылку или QR-код для оплаты.",
                502,
            )

        return {
            "providerPaymentId": pid,
            "status": init_res["status"],
            "rawStatus": init_res["rawStatus"],
            "confirmationUrl": confirmation_url,
            "paymentUrl": payment_url,
            "sbpPayload": sbp_payload,
            "sbpQrDataUri": sbp_qr_data_uri,
            "amountKopecks": init_res["amountKopecks"],
            "sandbox": self.is_sandbox,
            "localMock": self.is_local_mock,
        }

    async def get_state(self, provider_payment_id: str) -> dict[str, Any]:
        pid = str(provider_payment_id or "").strip()
        if not pid:
            raise TBankError("invalid_payment_id", "Пустой PaymentId Т-Кассы.", 400)
        raw = await self._post("/GetState", {"PaymentId": pid})
        raw_status = str(raw.get("Status") or "NEW")
        return {
            "id": str(raw.get("PaymentId") or pid),
            "orderId": str(raw.get("OrderId") or ""),
            "status": normalize_tbank_status(raw_status),
            "rawStatus": raw_status,
            "amountKopecks": int(raw.get("Amount") or 0),
            "errorCode": str(raw.get("ErrorCode") or "0"),
            "message": str(raw.get("Message") or ""),
        }

    async def cancel_payment(
        self,
        *,
        provider_payment_id: str,
        amount_rub: int | None = None,
        method: str = "sbp",
        description: str = "",
        customer_email: str | None = None,
        customer_phone: str | None = None,
    ) -> dict[str, Any]:
        pid = str(provider_payment_id or "").strip()
        if not pid:
            raise TBankError("invalid_payment_id", "Отсутствует PaymentId Т-Кассы для возврата.", 400)

        if self.is_local_mock:
            return {
                "providerRefundId": f"tb-sbx-ref-{pid}",
                "status": "succeeded",
                "rawStatus": "REFUNDED",
                "amountKopecks": (int(amount_rub) * 100) if amount_rub is not None else 0,
                "cancellationReason": "",
            }

        payload: dict[str, Any] = {"PaymentId": pid}
        if amount_rub is not None:
            amt = int(amount_rub)
            if amt <= 0:
                raise TBankError("invalid_amount", "Сумма возврата должна быть положительной.", 400)
            payload["Amount"] = amt * 100
            receipt = build_tbank_receipt(
                total_rub=amt,
                method=method,
                customer_email=customer_email,
                customer_phone=customer_phone,
                cfg=self.cfg,
                description=description or f"Возврат «Вектор» ({amt} ₽)",
                is_refund=True,
            )
            if receipt is not None:
                payload["Receipt"] = receipt

        raw = await self._post("/Cancel", payload)
        raw_status = str(raw.get("Status") or "REFUNDED").strip().upper()
        if raw_status in ("REFUNDED", "PARTIAL_REFUNDED", "REVERSED", "CANCELED", "CANCELLED"):
            norm_st = "succeeded"
        elif raw_status in ("REFUNDING", "REVERSING"):
            norm_st = "pending"
        elif raw_status == "REJECTED":
            norm_st = "canceled"
        else:
            norm_st = "pending"

        return {
            "providerRefundId": str(raw.get("PaymentId") or pid),
            "status": norm_st,
            "rawStatus": raw_status,
            "amountKopecks": int(raw.get("NewAmount") or raw.get("OriginalAmount") or 0),
            "cancellationReason": str(raw.get("Message") or ""),
        }


__all__ = [
    "DEFAULT_TBANK_API_URL",
    "SANDBOX_TBANK_API_URL",
    "TBANK_WEBHOOK_CIDRS",
    "TBankClient",
    "TBankError",
    "build_tbank_receipt",
    "compute_tbank_token",
    "encode_svg_data_uri",
    "is_tbank_webhook_ip",
    "normalize_tbank_status",
    "verify_tbank_token",
]
