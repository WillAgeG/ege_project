"""Утилиты дат/рейтинга в топе и сериализаторы строк для админ-панели (PostgreSQL 17)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import re
from typing import Any

from databases.common import StorageError, normalize_user_roles

from .schema import _iso_utc, _utc_now


def _to_utc_dt(val: Any) -> datetime | None:
    if isinstance(val, datetime):
        return val.astimezone(timezone.utc) if val.tzinfo is not None else val.replace(tzinfo=timezone.utc)
    raw = str(val or "").strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _is_row_in_top(row: dict[str, Any], now_utc: datetime | None = None) -> tuple[bool, datetime | None]:
    now = now_utc or _utc_now()
    dt = _to_utc_dt(row.get("bumped_until"))
    if dt is not None:
        return (True, dt) if dt > now else (False, None)
    if bool(row.get("bumped_today", False)):
        return (True, None)
    return (False, None)


def _resolve_bump_until(
    *,
    bumped_until: str | None = None,
    bump_days: int | None = None,
    existing_until: Any = None,
    extend: bool = False,
) -> datetime:
    now = _utc_now()
    raw_until = str(bumped_until or "").strip()
    if raw_until:
        target_dt: datetime | None = None
        if len(raw_until) == 10 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_until):
            try:
                y, m, d = (int(x) for x in raw_until.split("-"))
                target_dt = datetime(y, m, d, 23, 59, 59, tzinfo=timezone(timedelta(hours=9))).astimezone(timezone.utc)
            except ValueError as exc:
                raise StorageError("invalid_bump_until", "Некорректная дата окончания поднятия в топ.", 400) from exc
        else:
            target_dt = _to_utc_dt(raw_until)
        if target_dt is None:
            raise StorageError("invalid_bump_until", "Некорректная дата окончания поднятия в топ.", 400)
        if target_dt <= now:
            raise StorageError("invalid_bump_until", "Укажите будущую дату окончания поднятия в топ.", 400)
        return target_dt

    days = max(1, min(int(bump_days or 7), 365))
    existing_dt = _to_utc_dt(existing_until)
    if extend and existing_dt is not None and existing_dt > now:
        base = existing_dt
    else:
        base = now
    return base + timedelta(days=days)


class PgAdminSerializersMixin:
    """Сериализаторы пользователей, преподавателей, заявок и выплат для админ-панели."""

    @staticmethod
    def _admin_user_row_to_dict(row: dict[str, Any]) -> dict[str, Any]:
        primary_role, ordered_roles = normalize_user_roles(
            row.get("roles"),
            fallback_role=str(row.get("role") or "student"),
        )
        return {
            "id": int(row["id"]),
            "username": str(row["username"]),
            "displayName": str(row.get("display_name") or row["username"]),
            "email": row.get("email"),
            "authProvider": str(row.get("auth_provider") or "local"),
            "role": primary_role,
            "roles": ordered_roles,
            "isAdmin": "admin" in ordered_roles,
            "createdAt": _iso_utc(row.get("created_at")),
        }

    @staticmethod
    def _admin_tutor_row_to_dict(row: dict[str, Any]) -> dict[str, Any]:
        in_top, eff_until = _is_row_in_top(row)
        return {
            "id": str(row["id"]),
            "userId": int(row["user_id"]) if row.get("user_id") is not None else None,
            "fullName": str(row["full_name"]),
            "subject": str(row["subject"]),
            "city": str(row["city"]),
            "timezone": str(row["timezone"]),
            "baseRateRub": int(row["base_rate_rub"]),
            "marketRateRub": int(row["market_rate_rub"]),
            "sourceChannel": str(row["source_channel"]),
            "tariffId": str(row["tariff_id"]),
            "whatsappPhone": str(row.get("whatsapp_phone") or ""),
            "telegramHandle": str(row.get("telegram_handle") or ""),
            "maxHandle": str(row.get("max_handle") or ""),
            "hasPhoto": bool(row.get("has_photo", True)),
            "verified": bool(row.get("verified", True)),
            "bumpedToday": in_top,
            "bumpedUntil": _iso_utc(eff_until) if eff_until is not None else None,
            "rating": float(row.get("rating") or 4.9),
            "reviewsCount": int(row.get("reviews_count") or 0),
            "lastBumpedAt": _iso_utc(row.get("last_bumped_at")),
            "updatedAt": _iso_utc(row.get("updated_at")),
        }

    @staticmethod
    def _normalize_pg_request_status(raw_status: str, escrow_status: str | None) -> str:
        raw = (raw_status or "").strip().lower()
        esc = (escrow_status or "").strip().lower()
        if esc == "refunded" or raw == "cancelled":
            return "refunded"
        if raw in ("offered", "countered"):
            return "pending"
        if raw in ("accepted", "completed"):
            return "accepted"
        if raw == "declined":
            return "declined"
        return raw or "pending"

    @classmethod
    def _admin_request_row_to_dict(cls, row: dict[str, Any]) -> dict[str, Any]:
        raw_status = str(row.get("status") or "offered")
        escrow_status = str(row.get("escrow_status") or "none")
        slot_date = row.get("slot_date")
        slot_date_str = slot_date.isoformat()[:10] if hasattr(slot_date, "isoformat") else str(slot_date or "")[:10]
        return {
            "id": str(row["id"]),
            "tutorId": str(row["tutor_id"]),
            "tutorName": str(row.get("tutor_name") or ""),
            "studentUserId": int(row["student_user_id"]) if row.get("student_user_id") is not None else None,
            "studentName": str(row["student_name"]),
            "subject": str(row["subject"]),
            "city": str(row["city"]),
            "timezone": str(row["timezone"]),
            "slotDate": slot_date_str,
            "hourSlot": str(row["hour_slot"]),
            "tariffId": str(row["tariff_id"]),
            "offerPriceRub": int(row["offer_price_rub"]),
            "counterPriceRub": int(row["counter_price_rub"]) if row.get("counter_price_rub") is not None else None,
            "finalPriceRub": int(row["final_price_rub"]) if row.get("final_price_rub") is not None else None,
            "status": cls._normalize_pg_request_status(raw_status, escrow_status),
            "rawStatus": raw_status,
            "escrowStatus": escrow_status,
            "messengerChannel": str(row.get("messenger_channel") or "whatsapp"),
            "createdAt": _iso_utc(row.get("created_at")),
            "updatedAt": _iso_utc(row.get("updated_at")),
        }

    @staticmethod
    def _normalize_pg_payout_status(raw_status: str) -> str:
        raw = (raw_status or "").strip().lower()
        if raw == "paid":
            return "succeeded"
        if raw == "failed":
            return "rejected"
        return raw or "processing"

    @classmethod
    def _admin_payout_row_to_dict(cls, row: dict[str, Any]) -> dict[str, Any]:
        raw_status = str(row.get("status") or "pending")
        npd_receipt = row.get("npd_receipt")
        npd_url = str(row.get("npd_receipt_url") or "")
        raw_npd_st = str(row.get("npd_status") or "none").strip().lower()
        if raw_npd_st in ("", "none") and npd_receipt:
            raw_npd_st = "registered" if npd_url.startswith("https://") else "demo"
        has_target = bool(
            str(row.get("sbp_phone") or "").strip()
            or str(row.get("payout_token") or "").strip()
        )
        npd_req = row.get("npd_requested")
        return {
            "id": str(row["id"]),
            "tutorId": str(row["tutor_id"]),
            "tutorName": str(row.get("tutor_name") or ""),
            "method": str(row["method"]),
            "amountRub": int(row["amount_rub"]),
            "npdReceipt": npd_receipt,
            "npdReceiptUrl": npd_url,
            "npdStatus": raw_npd_st,
            "npdRequested": True if npd_req is None else bool(npd_req),
            "bank": str(row.get("bank") or ""),
            "sbpBankId": str(row.get("sbp_bank_id") or ""),
            "destinationMasked": str(row.get("destination_masked") or ""),
            "provider": str(row.get("provider") or "manual"),
            "idempotencyKey": str(row.get("idempotency_key") or "") or None,
            "providerPayoutId": str(row.get("provider_payout_id") or "") or None,
            "providerStatus": str(row.get("provider_status") or ""),
            "tutorInn": str(row.get("tutor_inn") or ""),
            "antifraudHold": bool(row.get("antifraud_hold")),
            "antifraudReason": str(row.get("antifraud_reason") or ""),
            "errorMessage": str(row.get("error_message") or ""),
            "hasSavedDispatchTarget": has_target,
            "status": cls._normalize_pg_payout_status(raw_status),
            "rawStatus": raw_status,
            "createdAt": _iso_utc(row.get("created_at")),
            "updatedAt": _iso_utc(row.get("updated_at")) if row.get("updated_at") is not None else None,
            "paidAt": _iso_utc(row["paid_at"]) if row.get("paid_at") is not None else None,
        }
