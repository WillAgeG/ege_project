"""Клиент Pally (pally.info / pal24.pro) API v1: создание счетов, Postback MD5-подпись и выплаты."""

from __future__ import annotations

import hashlib
import hmac
import time
from typing import Any, Callable

import httpx

from .config import PaymentsConfig, PayoutsConfig
from .payouts import DEFAULT_SBP_BANKS, normalize_card_number, normalize_sbp_phone, resolve_sbp_bank_id

DEFAULT_PALLY_API_URL = "https://pal24.pro/api/v1"


class PallyError(Exception):
    """Ошибка взаимодействия с API или подписью Pally."""

    def __init__(self, code: str, message: str, status: int = 502) -> None:
        self.code = code
        self.message = message
        self.status = status
        super().__init__(message)


def _mask_shop_id(shop_id: str | None) -> str | None:
    s = str(shop_id or "").strip()
    if not s:
        return None
    if len(s) <= 4:
        return "*" * len(s)
    return f"{s[:2]}***{s[-2:]}"


def compute_pally_signature(out_sum: str, inv_id: str, api_token: str) -> str:
    """Вычисляет подпись Postback Pally: UPPER(MD5(OutSum:InvId:apiToken))."""
    raw = f"{out_sum}:{inv_id}:{api_token}"
    return hashlib.md5(raw.encode("utf-8")).hexdigest().upper()


def verify_pally_signature(
    out_sum: str | None,
    inv_id: str | None,
    signature_value: str | None,
    api_token: str | None,
) -> bool:
    """Проверяет MD5-подпись Postback-уведомления Pally в constant-time."""
    s_sum = str(out_sum or "").strip()
    s_inv = str(inv_id or "").strip()
    s_sig = str(signature_value or "").strip().upper()
    s_tok = str(api_token or "").strip()
    if not s_sum or not s_inv or not s_sig or not s_tok:
        return False
    expected = compute_pally_signature(s_sum, s_inv, s_tok)
    return hmac.compare_digest(expected, s_sig)


def normalize_pally_status(raw: str | None) -> str:
    """Приводит статус Pally к внутреннему статусу ('pending' | 'succeeded' | 'canceled')."""
    up = str(raw or "").strip().upper()
    if up in {"SUCCESS", "PAID", "OVERPAID", "SUCCEEDED", "DONE"}:
        return "succeeded"
    if up in {"FAIL", "FAILED", "CANCELED", "CANCELLED", "EXPIRED", "REJECTED", "ERROR"}:
        return "canceled"
    return "pending"


def _is_truthy_success(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val != 0
    return str(val or "").strip().lower() in {"true", "1", "yes", "ok"}


class PallyClient:
    """Асинхронный клиент Pally API v1 поверх httpx.AsyncClient."""

    provider_name = "pally"

    def __init__(
        self,
        cfg: PaymentsConfig,
        *,
        payouts_cfg: PayoutsConfig | None = None,
        http_getter: Callable[[], httpx.AsyncClient | None] | None = None,
    ) -> None:
        self.cfg = cfg
        self.payouts_cfg = payouts_cfg
        self._http_getter = http_getter
        self._sbp_banks_cache: tuple[float, list[dict[str, str]]] | None = None

    def status(self) -> dict[str, Any]:
        return {
            "provider": self.cfg.active_provider,
            "configuredProvider": self.cfg.provider,
            "pallyConfigured": self.cfg.pally_configured,
            "pallyShopIdMasked": _mask_shop_id(self.cfg.pally_shop_id),
            "pallyApiUrl": self.cfg.pally_api_url,
            "pallyPayerPaysCommission": bool(self.cfg.pally_payer_pays_commission),
            "yookassaConfigured": self.cfg.yookassa_configured,
        }

    def payout_status(self) -> dict[str, Any]:
        p_cfg = self.payouts_cfg
        return {
            "provider": p_cfg.active_provider if p_cfg is not None else "manual",
            "configuredProvider": p_cfg.provider if p_cfg is not None else "manual",
            "pallyConfigured": bool(p_cfg and p_cfg.pally_payouts_configured),
            "yookassaConfigured": bool(p_cfg and p_cfg.yookassa_payouts_configured),
            "apiUrl": (p_cfg.pally_api_url if p_cfg is not None else self.cfg.pally_api_url),
            "autoDispatch": bool(p_cfg.auto_dispatch) if p_cfg is not None else False,
            "autoMaxRub": int(p_cfg.auto_max_rub) if p_cfg is not None else 15_000,
            "antifraudMinLessons": int(p_cfg.antifraud_min_lessons) if p_cfg is not None else 1,
        }

    def _require_payment_credentials(self) -> tuple[str, str]:
        if not self.cfg.pally_configured:
            raise PallyError(
                "payments_not_configured",
                "Платёжный провайдер Pally (PALLY_SHOP_ID / PALLY_API_TOKEN) не настроен на сервере.",
                503,
            )
        return str(self.cfg.pally_shop_id), str(self.cfg.pally_api_token)

    def _require_payout_token(self) -> tuple[str, str]:
        tok = (self.payouts_cfg.pally_api_token if self.payouts_cfg is not None else None) or None
        base_url = (
            self.payouts_cfg.pally_api_url
            if self.payouts_cfg is not None
            else self.cfg.pally_api_url
        )
        if not tok:
            raise PallyError(
                "payouts_not_configured",
                "Шлюз выплат Pally (PALLY_PAYOUT_API_TOKEN) не настроен на сервере.",
                503,
            )
        return str(tok), str(base_url or DEFAULT_PALLY_API_URL).rstrip("/")

    async def _request(
        self,
        method: str,
        path: str,
        *,
        token: str,
        base_url: str,
        form_data: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = f"{base_url.rstrip('/')}/{path.lstrip('/')}"
        headers = {
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
        }
        client = self._http_getter() if self._http_getter else None
        owns = False
        if client is None:
            client = httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=10.0))
            owns = True

        try:
            resp = await client.request(
                method,
                url,
                data=form_data,
                params=params,
                headers=headers,
            )
        except httpx.HTTPError as exc:
            raise PallyError("pally_network_error", f"Ошибка подключения к Pally: {exc}", 502) from exc
        finally:
            if owns:
                await client.aclose()

        try:
            data = resp.json()
        except ValueError:
            data = {}

        if resp.status_code >= 400:
            desc = ""
            err_code = "pally_api_error"
            if isinstance(data, dict):
                desc = str(data.get("message") or data.get("error") or "").strip()
                if data.get("code"):
                    err_code = str(data["code"])
            out_status = 400 if resp.status_code == 400 else 502
            raise PallyError(
                err_code,
                desc or f"Pally вернула HTTP {resp.status_code}",
                out_status,
            )

        if not isinstance(data, dict):
            raise PallyError("pally_invalid_response", "Некорректный ответ Pally API.", 502)
        if "success" in data and not _is_truthy_success(data.get("success")):
            msg = str(data.get("message") or data.get("error") or "Pally отклонила запрос.").strip()
            raise PallyError("pally_api_error", msg, 502)
        return data

    async def create_bill(
        self,
        *,
        intent_id: str,
        user_id: int,
        amount_rub: int,
        total_rub: int,
        method: str = "sbp",
        description: str = "",
        custom_payload: str = "",
        payer_pays_commission: bool | None = None,
        name: str = "Пополнение счёта «Вектор»",
    ) -> dict[str, Any]:
        shop_id, token = self._require_payment_credentials()
        eff_payer_fee = (
            self.cfg.pally_payer_pays_commission
            if payer_pays_commission is None
            else bool(payer_pays_commission)
        )
        clean_desc = (
            str(description or "").strip()
            or f"Пополнение счёта «Вектор» ({int(amount_rub)} ₽)"
        )[:128]
        form = {
            "amount": str(int(total_rub)),
            "shop_id": shop_id,
            "order_id": str(intent_id),
            "description": clean_desc,
            "type": "normal",
            "currency_in": "RUB",
            "custom": str(custom_payload or f"uid:{int(user_id)};m:{method}")[:128],
            "payer_pays_commission": "1" if eff_payer_fee else "0",
            "name": str(name or "Пополнение счёта «Вектор»")[:128],
        }
        data = await self._request(
            "POST",
            "/bill/create",
            token=token,
            base_url=self.cfg.pally_api_url,
            form_data=form,
        )
        bill_id = str(data.get("bill_id") or data.get("id") or "").strip()
        confirm_url = str(data.get("link_page_url") or data.get("link_url") or "").strip()
        if not bill_id or not confirm_url:
            raise PallyError(
                "pally_invalid_response",
                "Pally не вернула ссылку или идентификатор счёта (bill_id / link_page_url).",
                502,
            )
        return {
            "providerPaymentId": bill_id,
            "confirmationUrl": confirm_url,
            "status": "pending",
            "raw": data,
        }

    async def get_bill_status(self, bill_id: str) -> dict[str, Any]:
        _, token = self._require_payment_credentials()
        clean_id = str(bill_id or "").strip()
        if not clean_id:
            raise PallyError("invalid_bill_id", "Пустой идентификатор счёта Pally.", 400)
        data = await self._request(
            "GET",
            "/bill/status",
            token=token,
            base_url=self.cfg.pally_api_url,
            params={"id": clean_id},
        )
        inner = data.get("data") if isinstance(data.get("data"), dict) else data
        if isinstance(inner.get("bill"), dict):
            inner = inner["bill"]
        raw_status = str(inner.get("status") or data.get("status") or "NEW")
        raw_amount = inner.get("amount") if inner.get("amount") is not None else inner.get("out_sum")
        currency = str(inner.get("currency_in") or inner.get("currency") or "RUB").strip().upper() or "RUB"
        return {
            "id": str(inner.get("id") or inner.get("bill_id") or clean_id),
            "orderId": str(inner.get("order_id") or inner.get("inv_id") or "").strip(),
            "status": normalize_pally_status(raw_status),
            "rawStatus": raw_status,
            "amount": raw_amount,
            "currency": currency,
            "raw": data,
        }

    async def list_sbp_banks(self) -> list[dict[str, str]]:
        now = time.monotonic()
        if self._sbp_banks_cache is not None:
            ts, cached = self._sbp_banks_cache
            if now - ts < 3600:
                return list(cached)

        has_token = bool(self.payouts_cfg and self.payouts_cfg.pally_payouts_configured)
        if not has_token:
            return [dict(b) for b in DEFAULT_SBP_BANKS]

        token, base_url = self._require_payout_token()
        try:
            data = await self._request(
                "GET",
                "/payout/dictionaries/sbp_banks",
                token=token,
                base_url=base_url,
            )
            items = data.get("items") or data.get("banks") or data.get("data") or []
            parsed: list[dict[str, str]] = []
            if isinstance(items, list):
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    bid = str(item.get("bank_id") or item.get("id") or "").strip()
                    name = str(item.get("name") or item.get("title") or "").strip()
                    if bid and name:
                        parsed.append({"bank_id": bid, "id": bid, "name": name})
            if parsed:
                self._sbp_banks_cache = (now, parsed)
                return list(parsed)
        except PallyError:
            pass
        return [dict(b) for b in DEFAULT_SBP_BANKS]

    async def create_payout(
        self,
        *,
        payout_id: str,
        tutor_id: str,
        amount_rub: int,
        method: str,
        idempotency_key: str,
        sbp_phone: str | None = None,
        sbp_bank_id: str | None = None,
        sbp_bank_name: str | None = None,
        card_number: str | None = None,
        payout_token: str | None = None,
        description: str = "",
    ) -> dict[str, Any]:
        del tutor_id, idempotency_key, payout_token
        token, base_url = self._require_payout_token()
        clean_method = "card" if str(method or "").strip().lower() == "card" else "sbp"
        desc = (str(description or "").strip() or f"Выплата «Вектор» ({payout_id})")[:140]
        form: dict[str, Any] = {
            "amount": str(int(amount_rub)),
            "order_id": str(payout_id),
            "currency": "RUB",
            "description": desc,
        }
        if clean_method == "sbp":
            phone_digits = normalize_sbp_phone(sbp_phone)
            if not phone_digits:
                raise PallyError(
                    "invalid_sbp_phone",
                    "Укажите корректный номер телефона для выплаты по СБП (+7XXXXXXXXXX).",
                    400,
                )
            bank_id = resolve_sbp_bank_id(sbp_bank_name, explicit_bank_id=sbp_bank_id)
            form["account_type"] = "sbp"
            form["account_identifier"] = phone_digits
            form["account_bank"] = bank_id
        else:
            clean_card = normalize_card_number(card_number)
            if not clean_card:
                raise PallyError(
                    "invalid_card_number",
                    "Укажите корректный номер банковской карты (16–19 цифр).",
                    400,
                )
            form["account_type"] = "card"
            form["account_identifier"] = clean_card

        data = await self._request(
            "POST",
            "/payout/regular/create",
            token=token,
            base_url=base_url,
            form_data=form,
        )
        inner = data.get("data") if isinstance(data.get("data"), dict) else data
        pid = str(inner.get("id") or inner.get("payout_id") or inner.get("trs_id") or "").strip()
        if not pid:
            raise PallyError("pally_invalid_response", "Pally не вернула идентификатор выплаты.", 502)
        raw_status = str(inner.get("status") or data.get("status") or "PENDING")
        reason = str(inner.get("reason") or inner.get("error") or "").strip()
        return {
            "providerPayoutId": pid,
            "status": normalize_pally_status(raw_status),
            "cancellationReason": reason,
            "raw": data,
        }

    async def get_payout(self, provider_payout_id: str) -> dict[str, Any]:
        token, base_url = self._require_payout_token()
        clean_id = str(provider_payout_id or "").strip()
        if not clean_id:
            raise PallyError("invalid_payout_id", "Пустой идентификатор выплаты Pally.", 400)
        data = await self._request(
            "GET",
            "/payout/status",
            token=token,
            base_url=base_url,
            params={"id": clean_id},
        )
        inner = data.get("data") if isinstance(data.get("data"), dict) else data
        if isinstance(inner.get("payout"), dict):
            inner = inner["payout"]
        raw_status = str(inner.get("status") or data.get("status") or "PENDING")
        raw_amount = inner.get("amount")
        cur = str(inner.get("currency") or "RUB").strip().upper() or "RUB"
        val_str = ""
        if raw_amount is not None:
            try:
                val_str = f"{float(raw_amount):.2f}"
            except (TypeError, ValueError):
                val_str = ""
        return {
            "id": str(inner.get("id") or inner.get("payout_id") or clean_id),
            "status": normalize_pally_status(raw_status),
            "rawStatus": raw_status,
            "amount": {"value": val_str, "currency": cur} if val_str else {},
            "raw": data,
        }


__all__ = [
    "DEFAULT_PALLY_API_URL",
    "PallyClient",
    "PallyError",
    "compute_pally_signature",
    "normalize_pally_status",
    "verify_pally_signature",
]
