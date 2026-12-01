"""Админ-аналитика, модерация, заявки, выплаты НПД и Kafka Outbox (PostgreSQL 17)."""

from datetime import datetime, timedelta, timezone
import re
import secrets
from typing import Any
from urllib.parse import quote

from backend import fast_json as json

import psycopg
from psycopg.types.json import Jsonb

from databases.common import (
    StorageError,
    VALID_USER_ROLES,
    _extract_phone_digits_hint,
    _format_ru_phone,
    _norm_admin_whitelist_phone,
    _split_application_contact,
    calc_fee_split,
    calc_sbp_fee,
    normalize_user_roles,
)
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


class PgAdminMixin:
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

    def admin_overview(self) -> dict[str, Any]:
        with self._pool.connection() as conn:
            users_count = int(conn.execute("SELECT COUNT(*) AS cnt FROM oltp.users").fetchone()["cnt"])
            tutors_count = int(conn.execute("SELECT COUNT(*) AS cnt FROM oltp.tutors").fetchone()["cnt"])
            req_agg = conn.execute(
                """
                SELECT COUNT(*) AS total_cnt,
                       COUNT(*) FILTER (WHERE status IN ('offered', 'countered')) AS pending_cnt
                FROM oltp.lesson_requests
                """
            ).fetchone()
            requests_count = int(req_agg["total_cnt"] or 0)
            pending_requests_count = int(req_agg["pending_cnt"] or 0)
            payouts_count = int(conn.execute("SELECT COUNT(*) AS cnt FROM oltp.payout_requests").fetchone()["cnt"])
            open_disputes_count = int(
                conn.execute("SELECT COUNT(*) AS cnt FROM oltp.lesson_disputes WHERE status = 'open'").fetchone()["cnt"]
            )
            new_tutor_apps_count = int(
                conn.execute("SELECT COUNT(*) AS cnt FROM oltp.tutor_applications WHERE status = 'new'").fetchone()["cnt"]
            )
            new_feedback_count = int(
                conn.execute("SELECT COUNT(*) AS cnt FROM oltp.feedback_tickets WHERE status = 'new'").fetchone()["cnt"]
            )
            self._pg_sync_feedback_tickets_to_support(conn)
            open_support_count = int(
                conn.execute(
                    "SELECT COUNT(*) AS cnt FROM oltp.support_threads WHERE status IN ('open', 'in_progress') OR unread_for_admin > 0"
                ).fetchone()["cnt"]
            )
            pending_refunds_count = int(
                conn.execute(
                    "SELECT COUNT(*) AS cnt FROM oltp.payment_refunds WHERE status IN ('requested', 'pending')"
                ).fetchone()["cnt"]
            )
            outbox_pending = int(
                conn.execute("SELECT COUNT(*) AS cnt FROM outbox.kafka_outbox WHERE published_at IS NULL").fetchone()["cnt"]
            )

            esc = conn.execute(
                """
                SELECT COALESCE(SUM(gross_rub), 0) AS gmv_rub,
                       COALESCE(SUM(platform_fee_rub), 0) AS fee_rub,
                       COALESCE(SUM(tutor_payout_rub), 0) AS payout_rub
                FROM oltp.escrow_holds
                WHERE status <> 'refunded'
                """
            ).fetchone()
            gmv_rub = int(esc["gmv_rub"] or 0)
            fee_rub = int(esc["fee_rub"] or 0)
            payout_rub = int(esc["payout_rub"] or 0)
            sbp_fee_rub = max(0, gmv_rub - fee_rub - payout_rub)

            ch_rows = conn.execute(
                """
                SELECT source_channel AS channel, COUNT(*) AS cnt
                FROM oltp.tutors
                GROUP BY source_channel
                ORDER BY cnt DESC, source_channel ASC
                """
            ).fetchall()
            total_tutors = max(1, tutors_count)
            channel_share = [
                {
                    "channel": str(r["channel"]),
                    "count": int(r["cnt"]),
                    "sharePct": round(int(r["cnt"]) * 100.0 / total_tutors, 1),
                }
                for r in ch_rows
            ]

            has_gold = conn.execute("SELECT to_regclass('gold.daily_gmv_metrics') AS reg").fetchone()["reg"]
            daily_series: list[dict[str, Any]] = []
            if has_gold:
                g_rows = conn.execute(
                    """
                    SELECT metric_date,
                           COALESCE(SUM(gmv_rub), 0) AS gmv_rub,
                           COALESCE(SUM(platform_fee_rub), 0) AS fee_rub,
                           COALESCE(SUM(tutor_payout_rub), 0) AS payout_rub,
                           COALESCE(SUM(total_requests), 0) AS requests,
                           COALESCE(SUM(accepted_requests), 0) AS accepted
                    FROM gold.daily_gmv_metrics
                    GROUP BY metric_date
                    ORDER BY metric_date ASC
                    """
                ).fetchall()
                for r in g_rows:
                    d_val = r["metric_date"]
                    d_gmv = int(r["gmv_rub"] or 0)
                    d_fee = int(r["fee_rub"] or 0)
                    d_payout = int(r["payout_rub"] or 0)
                    daily_series.append(
                        {
                            "date": d_val.isoformat()[:10] if hasattr(d_val, "isoformat") else str(d_val)[:10],
                            "gmvRub": d_gmv,
                            "feeRub": d_fee,
                            "sbpFeeRub": max(0, d_gmv - d_fee - d_payout),
                            "payoutRub": d_payout,
                            "requests": int(r["requests"] or 0),
                            "accepted": int(r["accepted"] or 0),
                        }
                    )

            if not daily_series:
                r_rows = conn.execute(
                    """
                    SELECT slot_date,
                           status,
                           COALESCE(final_price_rub, counter_price_rub, offer_price_rub, 0) AS eff_price
                    FROM oltp.lesson_requests
                    ORDER BY slot_date ASC
                    """
                ).fetchall()
                by_day: dict[str, dict[str, Any]] = {}
                for r in r_rows:
                    sd = r["slot_date"]
                    day = sd.isoformat()[:10] if hasattr(sd, "isoformat") else str(sd or "")[:10]
                    slot = by_day.setdefault(
                        day,
                        {"date": day, "gmvRub": 0, "feeRub": 0, "sbpFeeRub": 0, "payoutRub": 0, "requests": 0, "accepted": 0},
                    )
                    slot["requests"] += 1
                    if str(r["status"]) in ("accepted", "completed"):
                        gross = int(r["eff_price"] or 0)
                        fee, net = calc_fee_split(gross)
                        sbp = calc_sbp_fee(gross)
                        slot["gmvRub"] += gross
                        slot["feeRub"] += fee
                        slot["sbpFeeRub"] += sbp
                        slot["payoutRub"] += net
                        slot["accepted"] += 1
                daily_series = [by_day[d] for d in sorted(by_day.keys())]

        storage = self.storage_health()
        return {
            "ok": True,
            "kpi": {
                "gmvRub": gmv_rub,
                "feeRub": fee_rub,
                "sbpFeeRub": sbp_fee_rub,
                "payoutRub": payout_rub,
                "usersCount": users_count,
                "tutorsCount": tutors_count,
                "requestsCount": requests_count,
                "pendingRequestsCount": pending_requests_count,
                "payoutsCount": payouts_count,
                "openDisputesCount": open_disputes_count,
                "newTutorApplicationsCount": new_tutor_apps_count,
                "newFeedbackCount": new_feedback_count,
                "openSupportCount": open_support_count,
                "pendingRefundsCount": pending_refunds_count,
                "outboxPending": outbox_pending,
            },
            "channelShare": channel_share,
            "dailySeries": daily_series,
            "storage": storage,
        }

    def _pg_enrich_admin_users(self, conn: psycopg.Connection[Any], rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not rows:
            return []
        uids = [int(r["id"]) for r in rows]
        id_rows = conn.execute(
            "SELECT user_id, provider, provider_subject, email FROM oltp.user_identities WHERE user_id = ANY(%s)",
            (uids,),
        ).fetchall()
        tg_rows = conn.execute(
            "SELECT user_id, chat_id, telegram_username, phone_digits FROM oltp.telegram_bindings WHERE user_id = ANY(%s)",
            (uids,),
        ).fetchall()
        bl_rows = conn.execute("SELECT * FROM oltp.user_blacklist").fetchall()
        wallet_rows = conn.execute(
            "SELECT user_id, balance_rub FROM oltp.wallets WHERE user_id = ANY(%s)",
            (uids,),
        ).fetchall()
        stu_frozen_rows = conn.execute(
            """
            SELECT student_user_id AS uid, COALESCE(SUM(reserved_rub), 0) AS frozen
            FROM oltp.lesson_requests
            WHERE student_user_id = ANY(%s)
              AND reserved_rub > 0
              AND status IN ('offered', 'countered', 'accepted')
            GROUP BY student_user_id
            """,
            (uids,),
        ).fetchall()
        tut_rows = conn.execute(
            """
            SELECT id, user_id, full_name, subject, verified, bumped_today, bumped_until, last_bumped_at, is_published, tariff_id
            FROM oltp.tutors
            WHERE user_id = ANY(%s)
            """,
            (uids,),
        ).fetchall()
        tut_frozen_rows = conn.execute(
            """
            SELECT t.user_id AS uid, COALESCE(SUM(eh.tutor_payout_rub), 0) AS frozen
            FROM oltp.escrow_holds eh
            JOIN oltp.tutors t ON t.id = eh.tutor_id
            WHERE t.user_id = ANY(%s)
              AND eh.status = 'frozen'
            GROUP BY t.user_id
            """,
            (uids,),
        ).fetchall()

        id_map: dict[int, list[dict[str, Any]]] = {}
        for ir in id_rows:
            id_map.setdefault(int(ir["user_id"]), []).append(ir)
        tg_map: dict[int, dict[str, Any]] = {}
        for tr in tg_rows:
            if tr.get("user_id") is not None:
                tg_map[int(tr["user_id"])] = tr
        wallet_map: dict[int, int] = {int(wr["user_id"]): int(wr["balance_rub"] or 0) for wr in wallet_rows}
        frozen_map: dict[int, int] = {}
        for fr in stu_frozen_rows:
            if fr.get("uid") is not None:
                uid_f = int(fr["uid"])
                frozen_map[uid_f] = frozen_map.get(uid_f, 0) + int(fr["frozen"] or 0)
        for fr in tut_frozen_rows:
            if fr.get("uid") is not None:
                uid_f = int(fr["uid"])
                frozen_map[uid_f] = frozen_map.get(uid_f, 0) + int(fr["frozen"] or 0)
        bl_by_uid: dict[int, dict[str, Any]] = {}
        bl_by_phone: dict[str, dict[str, Any]] = {}
        for br in bl_rows:
            if br.get("user_id") is not None:
                bl_by_uid[int(br["user_id"])] = br
            pdig = _norm_admin_whitelist_phone(br.get("phone_digits"))
            if pdig:
                bl_by_phone[pdig] = br

        tutors_by_uid: dict[int, list[dict[str, Any]]] = {}
        for tr_tut in tut_rows:
            if tr_tut.get("user_id") is not None:
                tutors_by_uid.setdefault(int(tr_tut["user_id"]), []).append(tr_tut)

        now_utc = _utc_now()
        out: list[dict[str, Any]] = []
        for r in rows:
            base = self._admin_user_row_to_dict(r)
            uid = base["id"]
            auth_prov = str(r.get("auth_provider") or "local").strip().lower()
            identities = id_map.get(uid, [])
            tg_bind = tg_map.get(uid)

            phone_digits = _norm_admin_whitelist_phone(r.get("phone") or "")
            if not (7 <= len(phone_digits) <= 15) and tg_bind:
                phone_digits = _norm_admin_whitelist_phone(tg_bind.get("phone_digits"))
            if not (7 <= len(phone_digits) <= 15):
                for ir in identities:
                    subj = str(ir.get("provider_subject") or "")
                    if subj.startswith("phone:"):
                        cand = _norm_admin_whitelist_phone(subj[len("phone:"):])
                        if 7 <= len(cand) <= 15:
                            phone_digits = cand
                            break
            if not (7 <= len(phone_digits) <= 15):
                phone_digits = _extract_phone_digits_hint(base["displayName"])
            if not (7 <= len(phone_digits) <= 15):
                phone_digits = ""

            resolved_email = str(r.get("email") or "").strip()
            google_info = {"connected": auth_prov == "google", "email": resolved_email if auth_prov == "google" else ""}
            github_info = {"connected": auth_prov == "github", "handle": "", "email": resolved_email if auth_prov == "github" else ""}
            tg_info = {"connected": auth_prov == "telegram" or bool(tg_bind), "username": "", "chatId": ""}

            if tg_bind:
                tg_uname = str(tg_bind.get("telegram_username") or "").strip().lstrip("@")
                tg_info["username"] = ("@" + tg_uname) if tg_uname else ""
                tg_info["chatId"] = str(tg_bind.get("chat_id") or "")

            for ir in identities:
                prov = str(ir.get("provider") or "").strip().lower()
                iem = str(ir.get("email") or "").strip()
                subj = str(ir.get("provider_subject") or "").strip()
                if not resolved_email and iem:
                    resolved_email = iem
                if prov == "google":
                    google_info["connected"] = True
                    if iem:
                        google_info["email"] = iem
                elif prov == "github":
                    github_info["connected"] = True
                    if iem:
                        github_info["email"] = iem
                    if subj and "@" not in subj and not github_info["handle"]:
                        github_info["handle"] = subj
                elif prov == "telegram":
                    tg_info["connected"] = True
                    if subj.isdigit() and not tg_info["chatId"]:
                        tg_info["chatId"] = subj

            bl_match = bl_by_uid.get(uid) or (bl_by_phone.get(phone_digits) if phone_digits else None)
            base["email"] = resolved_email or base.get("email") or ""
            base["phoneDigits"] = phone_digits
            base["phone"] = _format_ru_phone(phone_digits)
            base["linked"] = {
                "google": google_info,
                "github": github_info,
                "telegram": tg_info,
            }
            base["blacklisted"] = bool(bl_match)
            base["blacklistId"] = str(bl_match["id"]) if bl_match else None
            base["blacklistReason"] = str(bl_match.get("reason") or "") if bl_match else ""
            base["wallet"] = {
                "balanceRub": wallet_map.get(uid, 0),
                "frozenRub": frozen_map.get(uid, 0),
            }
            u_tutors = tutors_by_uid.get(uid, [])
            is_verified = bool(r.get("verified", False)) or any(bool(t.get("verified")) for t in u_tutors)
            future_untils: list[datetime] = []
            u_dt = _to_utc_dt(r.get("bumped_until"))
            if u_dt is not None and u_dt > now_utc:
                future_untils.append(u_dt)
            legacy_top = False
            for t_row in u_tutors:
                t_in_top, t_dt = _is_row_in_top(t_row, now_utc=now_utc)
                if t_dt is not None and t_dt > now_utc:
                    future_untils.append(t_dt)
                elif t_in_top:
                    legacy_top = True
            best_until = max(future_untils) if future_untils else None
            in_top = bool(best_until is not None or legacy_top)
            base["verified"] = is_verified
            base["bumped"] = in_top
            base["bumpedUntil"] = _iso_utc(best_until) if best_until is not None else None
            base["tutorsCount"] = len(u_tutors)
            base["tutorIds"] = [str(t["id"]) for t in u_tutors]
            out.append(base)
        return out

    def admin_list_users(self, limit: int = 100) -> list[dict[str, Any]]:
        lim = max(1, min(int(limit or 100), 500))
        with self._pool.connection() as conn:
            rows = conn.execute(
                """
                SELECT id, username, display_name, email, phone, auth_provider, role, roles, verified, bumped_until, created_at
                FROM oltp.users
                ORDER BY id DESC
                LIMIT %s
                """,
                (lim,),
            ).fetchall()
            return self._pg_enrich_admin_users(conn, rows)

    def admin_set_user_roles(self, user_id: int, roles: Any) -> dict[str, Any]:
        raw_items = (
            [roles]
            if isinstance(roles, str)
            else (list(roles) if isinstance(roles, (list, tuple, set)) else [])
        )
        cleaned: list[str] = []
        for item in raw_items:
            val = str(item or "").strip().lower()
            if val not in VALID_USER_ROLES:
                raise StorageError("invalid_role", "Допустимые роли: student, tutor, ai-user, admin.", 400)
            if val not in cleaned:
                cleaned.append(val)
        if not cleaned:
            raise StorageError("invalid_role", "Выберите хотя бы одну роль (student, tutor, ai-user, admin).", 400)
        primary_role, ordered_roles = normalize_user_roles(cleaned, fallback_role=cleaned[0])
        with self._pool.connection() as conn:
            with conn.transaction():
                row = conn.execute(
                    """
                    UPDATE oltp.users
                    SET role = %s,
                        roles = %s::text[]
                    WHERE id = %s
                    RETURNING id, username, display_name, email, phone, auth_provider, role, roles, verified, bumped_until, created_at
                    """,
                    (primary_role, ordered_roles, int(user_id)),
                ).fetchone()
                if not row:
                    raise StorageError("not_found", "Пользователь не найден.", 404)
                self._insert_outbox(
                    conn,
                    topic="vektor.user.clickstream.v1",
                    partition_key=str(user_id),
                    event_type="admin.user.role_updated",
                    user_id=int(user_id),
                    role=primary_role,
                    view="admin",
                    payload={
                        "userId": int(user_id),
                        "username": str(row["username"]),
                        "role": primary_role,
                        "roles": ordered_roles,
                    },
                )
                return self._pg_enrich_admin_users(conn, [row])[0]

    def admin_moderate_user(
        self,
        user_id: int,
        *,
        verified: bool | None = None,
        bumped: bool | None = None,
        bump_days: int | None = None,
        bumped_until: str | None = None,
        extend: bool = False,
    ) -> dict[str, Any]:
        uid = int(user_id)
        with self._pool.connection() as conn:
            with conn.transaction():
                existing = conn.execute(
                    """
                    SELECT id, username, display_name, email, phone, auth_provider, role, roles, verified, bumped_until, created_at
                    FROM oltp.users
                    WHERE id = %s
                    FOR UPDATE
                    """,
                    (uid,),
                ).fetchone()
                if not existing:
                    raise StorageError("not_found", "Пользователь не найден.", 404)

                next_verified = bool(verified) if verified is not None else bool(existing.get("verified", False))
                set_top: bool | None = None
                if bumped is False:
                    next_bumped_until: datetime | None = None
                    set_top = False
                elif bumped is True or bool(str(bumped_until or "").strip()) or bump_days is not None:
                    next_bumped_until = _resolve_bump_until(
                        bumped_until=bumped_until,
                        bump_days=bump_days,
                        existing_until=existing.get("bumped_until"),
                        extend=extend,
                    )
                    set_top = True
                else:
                    next_bumped_until = existing.get("bumped_until")

                updated_user = conn.execute(
                    """
                    UPDATE oltp.users
                    SET verified = %s,
                        bumped_until = %s
                    WHERE id = %s
                    RETURNING id, username, display_name, email, phone, auth_provider, role, roles, verified, bumped_until, created_at
                    """,
                    (next_verified, next_bumped_until, uid),
                ).fetchone()

                if verified is not None:
                    conn.execute(
                        "UPDATE oltp.tutors SET verified = %s, updated_at = NOW() WHERE user_id = %s",
                        (next_verified, uid),
                    )
                if set_top is True:
                    conn.execute(
                        """
                        UPDATE oltp.tutors
                        SET bumped_today = TRUE,
                            bumped_until = %s,
                            last_bumped_at = NOW(),
                            updated_at = NOW()
                        WHERE user_id = %s
                        """,
                        (next_bumped_until, uid),
                    )
                elif set_top is False:
                    conn.execute(
                        """
                        UPDATE oltp.tutors
                        SET bumped_today = FALSE,
                            bumped_until = NULL,
                            updated_at = NOW()
                        WHERE user_id = %s
                        """,
                        (uid,),
                    )

                eff_top = (
                    set_top
                    if set_top is not None
                    else bool(_to_utc_dt(next_bumped_until) and _to_utc_dt(next_bumped_until) > _utc_now())
                )
                self._insert_outbox(
                    conn,
                    topic="vektor.user.clickstream.v1",
                    partition_key=str(uid),
                    event_type="admin.user.moderated",
                    user_id=uid,
                    role="admin",
                    view="admin",
                    payload={
                        "userId": uid,
                        "verified": next_verified,
                        "bumped": eff_top,
                        "bumpedUntil": _iso_utc(next_bumped_until) if next_bumped_until is not None else None,
                    },
                )
                return self._pg_enrich_admin_users(conn, [updated_user])[0]

    def admin_set_user_role(self, user_id: int, role: str) -> dict[str, Any]:
        clean_role = (role or "").strip().lower()
        if clean_role not in VALID_USER_ROLES:
            raise StorageError("invalid_role", "Допустимые роли: student, tutor, ai-user, admin.", 400)
        return self.admin_set_user_roles(user_id, [clean_role])

    def admin_delete_user(self, user_id: int) -> dict[str, Any]:
        uid = int(user_id)
        with self._pool.connection() as conn:
            with conn.transaction():
                row = conn.execute(
                    "SELECT id, username, display_name FROM oltp.users WHERE id = %s FOR UPDATE",
                    (uid,),
                ).fetchone()
                if not row:
                    raise StorageError("not_found", "Пользователь не найден.", 404)
                conn.execute("DELETE FROM oltp.sessions WHERE user_id = %s", (uid,))
                conn.execute("DELETE FROM oltp.users WHERE id = %s", (uid,))
                self._insert_outbox(
                    conn,
                    topic="vektor.user.clickstream.v1",
                    partition_key=str(uid),
                    event_type="admin.user.deleted",
                    user_id=uid,
                    role="admin",
                    view="admin",
                    payload={"userId": uid, "username": str(row["username"])},
                )
        return {
            "deleted": True,
            "userId": uid,
            "username": str(row["username"]),
            "displayName": str(row.get("display_name") or row["username"]),
        }

    def has_any_admin_user(self) -> bool:
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT 1 FROM oltp.users WHERE 'admin' = ANY(COALESCE(roles, ARRAY[]::text[])) OR LOWER(COALESCE(role, '')) = 'admin' LIMIT 1"
            ).fetchone()
        return bool(row)

    def ensure_admin_role(self, user_id: int) -> Any | None:
        uid = int(user_id)
        with self._pool.connection() as conn:
            with conn.transaction():
                row = conn.execute("SELECT role, roles FROM oltp.users WHERE id = %s FOR UPDATE", (uid,)).fetchone()
                if not row:
                    return None
                _, cur_roles = normalize_user_roles(row.get("roles"), fallback_role=str(row.get("role") or "student"))
                if "admin" not in cur_roles or str(row.get("role") or "").strip().lower() != "admin":
                    primary_role, next_roles = normalize_user_roles([*cur_roles, "admin"], fallback_role="admin")
                    conn.execute(
                        "UPDATE oltp.users SET role = %s, roles = %s::text[] WHERE id = %s",
                        (primary_role, next_roles, uid),
                    )
        return self.get_user_by_id(uid)

    @staticmethod
    def _admin_whitelist_row_to_dict(row: dict[str, Any]) -> dict[str, Any]:
        digits = str(row["phone_digits"])
        return {
            "phoneDigits": digits,
            "phone": f"+{digits}" if digits else "",
            "label": str(row.get("label") or ""),
            "addedBy": str(row.get("added_by") or "system"),
            "active": bool(row.get("active", True)),
            "createdAt": _iso_utc(row.get("created_at")),
            "updatedAt": _iso_utc(row.get("updated_at")),
        }

    def admin_list_phone_whitelist(self) -> list[dict[str, Any]]:
        with self._pool.connection() as conn:
            rows = conn.execute(
                """
                SELECT phone_digits, label, added_by, active, created_at, updated_at
                FROM oltp.admin_phone_whitelist
                WHERE active = TRUE
                ORDER BY created_at ASC, phone_digits ASC
                """
            ).fetchall()
        return [self._admin_whitelist_row_to_dict(r) for r in rows]

    def is_admin_phone_whitelisted(self, phone_digits: str) -> bool:
        clean = _norm_admin_whitelist_phone(phone_digits)
        if not (7 <= len(clean) <= 15):
            return False
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT 1 FROM oltp.admin_phone_whitelist WHERE phone_digits = %s AND active = TRUE LIMIT 1",
                (clean,),
            ).fetchone()
        return bool(row)

    def admin_add_phone_whitelist(
        self,
        phone_digits: str,
        *,
        label: str = "",
        added_by: str = "admin",
    ) -> dict[str, Any]:
        clean = _norm_admin_whitelist_phone(phone_digits)
        if not (7 <= len(clean) <= 15):
            raise StorageError("invalid_phone", "Введите корректный номер телефона (7–15 цифр).", 400)
        clean_label = re.sub(r"\s+", " ", str(label or "")).strip()[:80]
        clean_actor = str(added_by or "admin").strip()[:64] or "admin"
        with self._pool.connection() as conn:
            with conn.transaction():
                row = conn.execute(
                    """
                    INSERT INTO oltp.admin_phone_whitelist (
                        phone_digits, label, added_by, active, created_at, updated_at
                    ) VALUES (%s, %s, %s, TRUE, NOW(), NOW())
                    ON CONFLICT (phone_digits) DO UPDATE SET
                        label = CASE WHEN EXCLUDED.label <> '' THEN EXCLUDED.label ELSE oltp.admin_phone_whitelist.label END,
                        added_by = EXCLUDED.added_by,
                        active = TRUE,
                        updated_at = NOW()
                    RETURNING phone_digits, label, added_by, active, created_at, updated_at
                    """,
                    (clean, clean_label, clean_actor),
                ).fetchone()
                self._insert_outbox(
                    conn,
                    topic="vektor.user.clickstream.v1",
                    partition_key=clean,
                    event_type="admin.whitelist.added",
                    role="admin",
                    view="admin",
                    payload={"phoneDigits": clean, "label": clean_label, "addedBy": clean_actor},
                )
        return self._admin_whitelist_row_to_dict(row)

    def admin_remove_phone_whitelist(self, phone_digits: str) -> bool:
        clean = _norm_admin_whitelist_phone(phone_digits)
        if not clean:
            return False
        with self._pool.connection() as conn:
            with conn.transaction():
                cur = conn.execute(
                    "DELETE FROM oltp.admin_phone_whitelist WHERE phone_digits = %s",
                    (clean,),
                )
                removed = int(cur.rowcount or 0) > 0
                if removed:
                    self._insert_outbox(
                        conn,
                        topic="vektor.user.clickstream.v1",
                        partition_key=clean,
                        event_type="admin.whitelist.removed",
                        role="admin",
                        view="admin",
                        payload={"phoneDigits": clean},
                    )
        return removed

    @staticmethod
    def _pg_admin_blacklist_row_to_dict(row: dict[str, Any]) -> dict[str, Any]:
        pdig = _norm_admin_whitelist_phone(row.get("phone_digits"))
        u_name = str(row.get("u_display_name") or row.get("u_username") or "").strip()
        uname = str(row.get("u_username") or "").strip()
        return {
            "id": str(row["id"]),
            "userId": int(row["user_id"]) if row.get("user_id") is not None else None,
            "phoneDigits": pdig,
            "phone": _format_ru_phone(pdig),
            "displayName": str(row.get("display_name") or u_name or (f"Пользователь #{row['user_id']}" if row.get("user_id") is not None else "")),
            "username": uname,
            "reason": str(row.get("reason") or ""),
            "addedBy": str(row.get("added_by") or "admin"),
            "createdAt": _iso_utc(row.get("created_at")),
        }

    def _pg_revoke_sessions_for_blacklist(
        self,
        conn: psycopg.Connection[Any],
        *,
        user_id: int | None = None,
        phone_digits: str = "",
    ) -> None:
        uids: set[int] = set()
        if user_id is not None:
            uids.add(int(user_id))
        clean_phone = _norm_admin_whitelist_phone(phone_digits)
        if 7 <= len(clean_phone) <= 15:
            for r in conn.execute("SELECT user_id FROM oltp.user_identities WHERE provider_subject = %s", (f"phone:{clean_phone}",)).fetchall():
                uids.add(int(r["user_id"]))
            for r in conn.execute("SELECT user_id FROM oltp.telegram_bindings WHERE phone_digits = %s AND user_id IS NOT NULL", (clean_phone,)).fetchall():
                uids.add(int(r["user_id"]))
            for r in conn.execute("SELECT id, phone FROM oltp.users WHERE phone <> ''").fetchall():
                if _norm_admin_whitelist_phone(r.get("phone")) == clean_phone:
                    uids.add(int(r["id"]))
        if uids:
            conn.execute("DELETE FROM oltp.sessions WHERE user_id = ANY(%s)", (list(uids),))

    def admin_list_blacklist(self, limit: int = 200) -> list[dict[str, Any]]:
        lim = max(1, min(int(limit or 200), 500))
        with self._pool.connection() as conn:
            rows = conn.execute(
                """
                SELECT bl.*, u.username AS u_username, u.display_name AS u_display_name
                FROM oltp.user_blacklist bl
                LEFT JOIN oltp.users u ON u.id = bl.user_id
                ORDER BY bl.created_at DESC, bl.id DESC
                LIMIT %s
                """,
                (lim,),
            ).fetchall()
        return [self._pg_admin_blacklist_row_to_dict(r) for r in rows]

    def is_user_blacklisted(self, *, user_id: int | None = None, phone_digits: str = "") -> bool:
        clean_phone = _norm_admin_whitelist_phone(phone_digits)
        uid = int(user_id) if user_id is not None else None
        if uid is None and not (7 <= len(clean_phone) <= 15):
            return False
        with self._pool.connection() as conn:
            if uid is not None and 7 <= len(clean_phone) <= 15:
                row = conn.execute(
                    "SELECT 1 FROM oltp.user_blacklist WHERE user_id = %s OR phone_digits = %s LIMIT 1",
                    (uid, clean_phone),
                ).fetchone()
                return bool(row)
            if uid is not None:
                row = conn.execute("SELECT 1 FROM oltp.user_blacklist WHERE user_id = %s LIMIT 1", (uid,)).fetchone()
                if row:
                    return True
                trow = conn.execute(
                    "SELECT phone_digits FROM oltp.telegram_bindings WHERE user_id = %s AND phone_digits <> '' LIMIT 1",
                    (uid,),
                ).fetchone()
                if trow:
                    p_tg = _norm_admin_whitelist_phone(trow["phone_digits"])
                    if p_tg and conn.execute("SELECT 1 FROM oltp.user_blacklist WHERE phone_digits = %s LIMIT 1", (p_tg,)).fetchone():
                        return True
                irow = conn.execute(
                    "SELECT provider_subject FROM oltp.user_identities WHERE user_id = %s AND provider_subject LIKE 'phone:%%' LIMIT 1",
                    (uid,),
                ).fetchone()
                if irow:
                    p_id = _norm_admin_whitelist_phone(str(irow["provider_subject"])[len("phone:"):])
                    if p_id and conn.execute("SELECT 1 FROM oltp.user_blacklist WHERE phone_digits = %s LIMIT 1", (p_id,)).fetchone():
                        return True
                return False
            row = conn.execute("SELECT 1 FROM oltp.user_blacklist WHERE phone_digits = %s LIMIT 1", (clean_phone,)).fetchone()
            return bool(row)

    def admin_add_blacklist(
        self,
        *,
        phone_digits: str = "",
        user_id: int | None = None,
        display_name: str = "",
        reason: str = "",
        added_by: str = "admin",
        entry_id: str | None = None,
    ) -> dict[str, Any]:
        clean_phone = _norm_admin_whitelist_phone(phone_digits)
        if clean_phone and not (7 <= len(clean_phone) <= 15):
            raise StorageError("invalid_phone", "Введите корректный номер телефона (7–15 цифр).", 400)
        eff_uid = int(user_id) if user_id is not None else None
        clean_name = re.sub(r"\s+", " ", str(display_name or "")).strip()[:120]
        clean_reason = str(reason or "").strip()[:300]
        clean_actor = str(added_by or "admin").strip()[:64] or "admin"

        with self._pool.connection() as conn:
            with conn.transaction():
                if eff_uid is not None:
                    urow = conn.execute(
                        "SELECT id, username, display_name, email, phone, auth_provider, role, created_at FROM oltp.users WHERE id = %s",
                        (eff_uid,),
                    ).fetchone()
                    if not urow:
                        raise StorageError("not_found", "Пользователь не найден.", 404)
                    if not clean_name:
                        clean_name = str(urow.get("display_name") or urow["username"] or "").strip()[:120]
                    if not clean_phone:
                        enriched = self._pg_enrich_admin_users(conn, [urow])
                        if enriched:
                            clean_phone = enriched[0].get("phoneDigits") or ""
                elif clean_phone:
                    found_user = self.find_user_by_phone(clean_phone) if hasattr(self, "find_user_by_phone") else None
                    if found_user:
                        eff_uid = int(found_user.id)
                        if not clean_name:
                            clean_name = str(found_user.display_name or found_user.username or "").strip()[:120]

                if eff_uid is None and not clean_phone:
                    raise StorageError("invalid_blacklist_target", "Укажите номер телефона или пользователя для блокировки.", 400)

                existing = None
                if eff_uid is not None:
                    existing = conn.execute("SELECT * FROM oltp.user_blacklist WHERE user_id = %s", (eff_uid,)).fetchone()
                if not existing and clean_phone:
                    existing = conn.execute("SELECT * FROM oltp.user_blacklist WHERE phone_digits = %s", (clean_phone,)).fetchone()

                if existing:
                    eid = str(existing["id"])
                    conn.execute(
                        """
                        UPDATE oltp.user_blacklist
                        SET user_id = COALESCE(user_id, %s),
                            phone_digits = CASE WHEN %s <> '' THEN %s ELSE phone_digits END,
                            display_name = CASE WHEN %s <> '' THEN %s ELSE display_name END,
                            reason = CASE WHEN %s <> '' THEN %s ELSE reason END,
                            added_by = %s
                        WHERE id = %s
                        """,
                        (eff_uid, clean_phone, clean_phone, clean_name, clean_name, clean_reason, clean_reason, clean_actor, eid),
                    )
                else:
                    eid = str(entry_id or f"bl-{secrets.token_hex(6)}").strip()[:64]
                    conn.execute(
                        """
                        INSERT INTO oltp.user_blacklist (id, user_id, phone_digits, display_name, reason, added_by, created_at)
                        VALUES (%s, %s, %s, %s, %s, %s, NOW())
                        """,
                        (eid, eff_uid, clean_phone, clean_name, clean_reason, clean_actor),
                    )
                self._pg_revoke_sessions_for_blacklist(conn, user_id=eff_uid, phone_digits=clean_phone)
                self._insert_outbox(
                    conn,
                    topic="vektor.user.clickstream.v1",
                    partition_key=eid,
                    event_type="admin.blacklist.added",
                    role="admin",
                    view="admin",
                    payload={"id": eid, "userId": eff_uid, "phoneDigits": clean_phone, "reason": clean_reason},
                )
                row = conn.execute(
                    """
                    SELECT bl.*, u.username AS u_username, u.display_name AS u_display_name
                    FROM oltp.user_blacklist bl
                    LEFT JOIN oltp.users u ON u.id = bl.user_id
                    WHERE bl.id = %s
                    """,
                    (eid,),
                ).fetchone()
        return self._pg_admin_blacklist_row_to_dict(row)

    def admin_remove_blacklist(self, entry_id: str) -> bool:
        clean_id = str(entry_id or "").strip()
        if not clean_id:
            return False
        clean_phone = _norm_admin_whitelist_phone(clean_id)
        with self._pool.connection() as conn:
            with conn.transaction():
                row = conn.execute(
                    "SELECT id FROM oltp.user_blacklist WHERE id = %s OR (phone_digits <> '' AND phone_digits = %s) LIMIT 1",
                    (clean_id, clean_phone),
                ).fetchone()
                if not row:
                    return False
                eid = str(row["id"])
                conn.execute("DELETE FROM oltp.user_blacklist WHERE id = %s", (eid,))
                self._insert_outbox(
                    conn,
                    topic="vektor.user.clickstream.v1",
                    partition_key=eid,
                    event_type="admin.blacklist.removed",
                    role="admin",
                    view="admin",
                    payload={"id": eid},
                )
        return True

    def admin_list_tutors(self, limit: int = 100) -> list[dict[str, Any]]:
        lim = max(1, min(int(limit or 100), 500))
        with self._pool.connection() as conn:
            rows = conn.execute(
                """
                SELECT *
                FROM oltp.tutors
                ORDER BY (
                    CASE WHEN (bumped_until IS NOT NULL AND bumped_until > NOW())
                              OR (bumped_until IS NULL AND bumped_today = TRUE)
                         THEN 1 ELSE 0 END
                ) DESC, rating DESC, id ASC
                LIMIT %s
                """,
                (lim,),
            ).fetchall()
        return [self._admin_tutor_row_to_dict(r) for r in rows]

    def admin_moderate_tutor(
        self,
        tutor_id: Any,
        *,
        verified: bool | None = None,
        bumped: bool | None = None,
        tariff_id: str | None = None,
        bump_days: int | None = None,
        bumped_until: str | None = None,
    ) -> dict[str, Any]:
        tid = str(tutor_id or "").strip()
        if tariff_id is not None and tariff_id not in ("free", "trial5k", "month10k"):
            raise StorageError("invalid_tariff", "Допустимые тарифы: free, trial5k, month10k.", 400)
        with self._pool.connection() as conn:
            with conn.transaction():
                existing = conn.execute("SELECT * FROM oltp.tutors WHERE id = %s FOR UPDATE", (tid,)).fetchone()
                if not existing:
                    raise StorageError("not_found", "Преподаватель не найден.", 404)
                next_verified = bool(verified) if verified is not None else bool(existing.get("verified", True))
                set_top: bool | None = None
                if bumped is False:
                    next_bumped = False
                    next_bumped_until: datetime | None = None
                    set_top = False
                elif bumped is True or bool(str(bumped_until or "").strip()) or bump_days is not None:
                    next_bumped = True
                    next_bumped_until = _resolve_bump_until(
                        bumped_until=bumped_until,
                        bump_days=bump_days,
                        existing_until=existing.get("bumped_until"),
                    )
                    set_top = True
                else:
                    next_bumped = bool(existing.get("bumped_today", False))
                    next_bumped_until = existing.get("bumped_until")
                next_tariff = tariff_id if tariff_id is not None else str(existing["tariff_id"])
                row = conn.execute(
                    """
                    UPDATE oltp.tutors
                    SET verified = %s,
                        bumped_today = %s,
                        bumped_until = %s,
                        tariff_id = %s,
                        last_bumped_at = CASE WHEN %s THEN NOW() ELSE last_bumped_at END,
                        updated_at = NOW()
                    WHERE id = %s
                    RETURNING *
                    """,
                    (next_verified, next_bumped, next_bumped_until, next_tariff, bool(set_top is True), tid),
                ).fetchone()
                uid_link = int(existing["user_id"]) if existing.get("user_id") is not None else None
                if uid_link is not None:
                    if verified is not None:
                        conn.execute("UPDATE oltp.users SET verified = %s WHERE id = %s", (next_verified, uid_link))
                    if set_top is True:
                        conn.execute("UPDATE oltp.users SET bumped_until = %s WHERE id = %s", (next_bumped_until, uid_link))
                    elif set_top is False:
                        conn.execute("UPDATE oltp.users SET bumped_until = NULL WHERE id = %s", (uid_link,))
                self._insert_outbox(
                    conn,
                    topic="vektor.market.bids.v1",
                    partition_key=tid,
                    event_type="admin.tutor.moderated",
                    user_id=uid_link,
                    role="admin",
                    view="admin",
                    payload={
                        "tutorId": tid,
                        "verified": next_verified,
                        "bumpedToday": next_bumped,
                        "bumpedUntil": _iso_utc(next_bumped_until) if next_bumped_until is not None else None,
                        "tariffId": next_tariff,
                    },
                )
        return self._admin_tutor_row_to_dict(row)

    def admin_list_requests(self, limit: int = 100) -> list[dict[str, Any]]:
        lim = max(1, min(int(limit or 100), 500))
        with self._pool.connection() as conn:
            rows = conn.execute(
                """
                SELECT lr.*,
                       COALESCE(t.full_name, '') AS tutor_name,
                       COALESCE(eh.status, 'none') AS escrow_status
                FROM oltp.lesson_requests lr
                LEFT JOIN oltp.tutors t ON t.id = lr.tutor_id
                LEFT JOIN oltp.escrow_holds eh ON eh.request_id = lr.id
                ORDER BY lr.slot_date DESC, lr.hour_slot DESC, lr.id ASC
                LIMIT %s
                """,
                (lim,),
            ).fetchall()
        return [self._admin_request_row_to_dict(r) for r in rows]

    def admin_set_request_status(self, req_id: Any, status: str) -> dict[str, Any]:
        rid = str(req_id or "").strip()
        clean_status = (status or "").strip().lower()
        if clean_status not in ("accepted", "pending", "declined", "refunded"):
            raise StorageError(
                "invalid_status",
                "Допустимые статусы заявки: accepted, pending, declined, refunded.",
                400,
            )
        pg_status_map = {
            "accepted": "accepted",
            "pending": "offered",
            "declined": "declined",
            "refunded": "cancelled",
        }
        target_pg_status = pg_status_map[clean_status]
        with self._pool.connection() as conn:
            with conn.transaction():
                existing = conn.execute(
                    "SELECT * FROM oltp.lesson_requests WHERE id = %s FOR UPDATE",
                    (rid,),
                ).fetchone()
                if not existing:
                    raise StorageError("not_found", "Заявка не найдена.", 404)
                if clean_status == "accepted":
                    eff_final = int(
                        existing.get("final_price_rub")
                        or existing.get("counter_price_rub")
                        or existing.get("offer_price_rub")
                        or 0
                    )
                    conn.execute(
                        """
                        UPDATE oltp.lesson_requests
                        SET status = %s,
                            final_price_rub = COALESCE(final_price_rub, counter_price_rub, offer_price_rub),
                            updated_at = NOW()
                        WHERE id = %s
                        """,
                        (target_pg_status, rid),
                    )
                    if eff_final > 0:
                        fee_esc, payout_esc = calc_fee_split(eff_final)
                        esc_row = conn.execute(
                            "SELECT id, status FROM oltp.escrow_holds WHERE request_id = %s FOR UPDATE",
                            (rid,),
                        ).fetchone()
                        prev_esc_status = str(esc_row.get("status") or "").lower() if esc_row else ""
                        if esc_row:
                            conn.execute(
                                """
                                UPDATE oltp.escrow_holds
                                SET gross_rub = %s,
                                    platform_fee_rub = %s,
                                    tutor_payout_rub = %s,
                                    status = 'captured',
                                    settled_at = NOW()
                                WHERE id = %s
                                """,
                                (eff_final, fee_esc, payout_esc, esc_row["id"]),
                            )
                        else:
                            conn.execute(
                                """
                                INSERT INTO oltp.escrow_holds (
                                    id, request_id, tutor_id, student_user_id, gross_rub,
                                    platform_fee_rub, tutor_payout_rub, status, settled_at
                                ) VALUES (%s, %s, %s, %s, %s, %s, %s, 'captured', NOW())
                                """,
                                (
                                    f"esc-{rid}",
                                    rid,
                                    str(existing["tutor_id"]),
                                    existing.get("student_user_id"),
                                    eff_final,
                                    fee_esc,
                                    payout_esc,
                                ),
                            )
                        if prev_esc_status != "captured" and hasattr(self, "_pg_credit_tutor_wallet_for_capture"):
                            self._pg_credit_tutor_wallet_for_capture(
                                conn,
                                tutor_id=str(existing["tutor_id"]),
                                booking_id=rid,
                                payout_rub=payout_esc,
                            )
                elif clean_status == "pending":
                    conn.execute(
                        "UPDATE oltp.lesson_requests SET status = %s, updated_at = NOW() WHERE id = %s",
                        (target_pg_status, rid),
                    )
                    conn.execute(
                        """
                        UPDATE oltp.escrow_holds
                        SET status = 'frozen', settled_at = NULL
                        WHERE request_id = %s
                        """,
                        (rid,),
                    )
                else:
                    student_uid = existing.get("student_user_id")
                    reserved_rub = int(existing.get("reserved_rub") or 0)
                    if student_uid is not None and reserved_rub > 0:
                        w_row = conn.execute(
                            """
                            INSERT INTO oltp.wallets (user_id, balance_rub, initial_paid, plan_id)
                            VALUES (%s, %s, TRUE, 'trial5k')
                            ON CONFLICT (user_id) DO UPDATE SET
                                balance_rub = oltp.wallets.balance_rub + EXCLUDED.balance_rub,
                                updated_at = NOW()
                            RETURNING balance_rub
                            """,
                            (int(student_uid), reserved_rub),
                        ).fetchone()
                        bal_after = int(w_row["balance_rub"]) if w_row else reserved_rub
                        conn.execute(
                            """
                            INSERT INTO oltp.wallet_ledger (
                                user_id, kind, amount_rub, balance_after_rub, fee_rub, method, ref_type, ref_id, note
                            ) VALUES (%s, 'escrow_refund', %s, %s, 0, 'escrow', 'booking', %s, %s)
                            """,
                            (
                                int(student_uid),
                                reserved_rub,
                                bal_after,
                                rid,
                                f"Возврат средств администратором по заявке {rid}",
                            ),
                        )
                    conn.execute(
                        "UPDATE oltp.lesson_requests SET status = %s, reserved_rub = 0, updated_at = NOW() WHERE id = %s",
                        (target_pg_status, rid),
                    )
                    conn.execute(
                        """
                        UPDATE oltp.escrow_holds
                        SET status = 'refunded', settled_at = NOW()
                        WHERE request_id = %s
                        """,
                        (rid,),
                    )
                topic = "vektor.payments.ledger.v1" if clean_status == "refunded" else "vektor.market.bids.v1"
                self._insert_outbox(
                    conn,
                    topic=topic,
                    partition_key=rid,
                    event_type=f"admin.request.{clean_status}",
                    user_id=int(existing["student_user_id"]) if existing.get("student_user_id") is not None else None,
                    role="admin",
                    view="admin",
                    payload={"requestId": rid, "status": clean_status, "pgStatus": target_pg_status},
                )
                row = conn.execute(
                    """
                    SELECT lr.*,
                           COALESCE(t.full_name, '') AS tutor_name,
                           COALESCE(eh.status, 'none') AS escrow_status
                    FROM oltp.lesson_requests lr
                    LEFT JOIN oltp.tutors t ON t.id = lr.tutor_id
                    LEFT JOIN oltp.escrow_holds eh ON eh.request_id = lr.id
                    WHERE lr.id = %s
                    """,
                    (rid,),
                ).fetchone()
        return self._admin_request_row_to_dict(row)

    def admin_list_payouts(self, limit: int = 100) -> list[dict[str, Any]]:
        lim = max(1, min(int(limit or 100), 500))
        with self._pool.connection() as conn:
            rows = conn.execute(
                """
                SELECT p.*, COALESCE(t.full_name, '') AS tutor_name
                FROM oltp.payout_requests p
                LEFT JOIN oltp.tutors t ON t.id = p.tutor_id
                ORDER BY p.created_at DESC, p.id ASC
                LIMIT %s
                """,
                (lim,),
            ).fetchall()
        return [self._admin_payout_row_to_dict(r) for r in rows]

    def admin_set_payout_status(self, payout_id: Any, status: str) -> dict[str, Any]:
        pid = str(payout_id or "").strip()
        clean_status = (status or "").strip().lower()
        if clean_status not in ("succeeded", "processing", "rejected"):
            raise StorageError(
                "invalid_status",
                "Допустимые статусы выплаты: succeeded, processing, rejected.",
                400,
            )
        pg_status_map = {
            "succeeded": "paid",
            "processing": "processing",
            "rejected": "failed",
        }
        target_pg_status = pg_status_map[clean_status]
        with self._pool.connection() as conn:
            with conn.transaction():
                existing = conn.execute(
                    "SELECT * FROM oltp.payout_requests WHERE id = %s FOR UPDATE",
                    (pid,),
                ).fetchone()
                if not existing:
                    raise StorageError("not_found", "Выплата не найдена.", 404)
                prev_pg_status = str(existing.get("status") or "").lower()
                conn.execute(
                    """
                    UPDATE oltp.payout_requests
                    SET status = %s,
                        paid_at = CASE WHEN %s = 'paid' THEN COALESCE(paid_at, NOW()) ELSE NULL END,
                        sbp_phone = CASE WHEN %s IN ('paid', 'failed') THEN '' ELSE sbp_phone END,
                        payout_token = CASE WHEN %s IN ('paid', 'failed') THEN '' ELSE payout_token END,
                        updated_at = NOW()
                    WHERE id = %s
                    """,
                    (target_pg_status, target_pg_status, target_pg_status, target_pg_status, pid),
                )
                if target_pg_status == "failed" and prev_pg_status != "failed":
                    tut_row = conn.execute(
                        "SELECT user_id FROM oltp.tutors WHERE id = %s",
                        (str(existing["tutor_id"]),),
                    ).fetchone()
                    owner_uid = int(tut_row["user_id"]) if (tut_row and tut_row.get("user_id") is not None) else None
                    amt_ret = int(existing["amount_rub"] or 0)
                    if owner_uid is not None and amt_ret > 0:
                        conn.execute(
                            """
                            INSERT INTO oltp.wallets (user_id, balance_rub, initial_paid, plan_id, saved_cards)
                            VALUES (%s, 0, FALSE, 'trial5k', '[]'::jsonb)
                            ON CONFLICT (user_id) DO NOTHING
                            """,
                            (owner_uid,),
                        )
                        w_ret = conn.execute(
                            "SELECT balance_rub FROM oltp.wallets WHERE user_id = %s FOR UPDATE",
                            (owner_uid,),
                        ).fetchone()
                        new_bal = (int(w_ret["balance_rub"]) if w_ret else 0) + amt_ret
                        conn.execute(
                            "UPDATE oltp.wallets SET balance_rub = %s, updated_at = NOW() WHERE user_id = %s",
                            (new_bal, owner_uid),
                        )
                        conn.execute(
                            """
                            INSERT INTO oltp.wallet_ledger (
                                user_id, kind, amount_rub, balance_after_rub, fee_rub, method, ref_type, ref_id, note
                            ) VALUES (%s, 'payout_revert', %s, %s, 0, %s, 'payout', %s, %s)
                            """,
                            (
                                owner_uid,
                                amt_ret,
                                new_bal,
                                str(existing.get("method") or "sbp"),
                                pid,
                                f"Возврат на баланс: заявка на вывод {pid} отклонена",
                            ),
                        )
                self._insert_outbox(
                    conn,
                    topic="vektor.payments.ledger.v1",
                    partition_key=pid,
                    event_type=f"admin.payout.{clean_status}",
                    role="admin",
                    view="admin",
                    payload={
                        "payoutId": pid,
                        "status": clean_status,
                        "pgStatus": target_pg_status,
                        "amountRub": int(existing["amount_rub"]),
                    },
                )
                row = conn.execute(
                    """
                    SELECT p.*, COALESCE(t.full_name, '') AS tutor_name
                    FROM oltp.payout_requests p
                    LEFT JOIN oltp.tutors t ON t.id = p.tutor_id
                    WHERE p.id = %s
                    """,
                    (pid,),
                ).fetchone()
        return self._admin_payout_row_to_dict(row)

    def admin_list_outbox(self, limit: int = 50) -> list[dict[str, Any]]:
        lim = max(1, min(int(limit or 50), 200))
        with self._pool.connection() as conn:
            rows = conn.execute(
                """
                SELECT id, topic, partition_key, payload, created_at, published_at
                FROM outbox.kafka_outbox
                ORDER BY id DESC
                LIMIT %s
                """,
                (lim,),
            ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            payload = r["payload"] if isinstance(r["payload"], dict) else {}
            out.append(
                {
                    "id": int(r["id"]),
                    "topic": str(r["topic"]),
                    "partitionKey": str(r["partition_key"]),
                    "eventType": str(payload.get("event_type") or ""),
                    "payload": payload,
                    "createdAt": _iso_utc(r["created_at"]),
                    "publishedAt": _iso_utc(r["published_at"]) if r["published_at"] is not None else None,
                    "status": "published" if r["published_at"] is not None else "pending",
                }
            )
        return out

    @staticmethod
    def _tutor_application_row_to_dict(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": str(row["id"]),
            "userId": int(row["user_id"]) if row.get("user_id") is not None else None,
            "name": str(row.get("full_name") or ""),
            "subject": str(row.get("subject_id") or "eng"),
            "subjectName": str(row.get("subject_name") or ""),
            "rate": int(row.get("desired_rate_rub") or 0),
            "contact": str(row.get("contact") or ""),
            "source": str(row.get("source") or "landing"),
            "status": str(row.get("status") or "new"),
            "reviewNote": str(row.get("review_note") or ""),
            "createdTutorId": str(row.get("created_tutor_id") or ""),
            "createdAt": _iso_utc(row.get("created_at")) or "",
            "updatedAt": _iso_utc(row.get("updated_at")) or "",
            "reviewedAt": _iso_utc(row["reviewed_at"]) if row.get("reviewed_at") is not None else None,
        }

    def create_tutor_application(
        self,
        payload: dict[str, Any],
        *,
        user_id: int | None = None,
        application_id: str | None = None,
    ) -> dict[str, Any]:
        full_name = str(payload.get("name") or "").strip()[:80]
        if len(full_name) < 2:
            raise StorageError("invalid_name", "Укажите имя и фамилию преподавателя (минимум 2 символа).", 400)
        contact = str(payload.get("contact") or "").strip()[:160]
        if len(contact) < 3:
            raise StorageError("invalid_contact", "Укажите ссылку (Ykt / Telegram / MAX) или телефон.", 400)
        subj_id = str(payload.get("subject") or "eng").strip()[:64] or "eng"
        subj_name = str(payload.get("subjectName") or subj_id).strip()[:80]
        try:
            rate = int(payload.get("rate") if payload.get("rate") is not None else 1100)
        except (TypeError, ValueError):
            rate = 1100
        rate = max(0, min(99_999, rate))
        source = str(payload.get("source") or "landing").strip()[:32] or "landing"
        aid = str(application_id or f"tapp-{secrets.token_hex(6)}").strip()[:64]
        uid = int(user_id) if user_id is not None else None

        with self._pool.connection() as conn:
            with conn.transaction():
                row = conn.execute(
                    """
                    INSERT INTO oltp.tutor_applications (
                        id, user_id, full_name, subject_id, subject_name, desired_rate_rub,
                        contact, source, status, review_note, created_tutor_id
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'new', '', '')
                    RETURNING *
                    """,
                    (aid, uid, full_name, subj_id, subj_name, rate, contact, source),
                ).fetchone()
                self._insert_outbox(
                    conn,
                    topic="vektor.tutors.raw.v1",
                    partition_key=aid,
                    event_type="tutors.application.submitted",
                    user_id=uid,
                    role="guest" if uid is None else "tutor",
                    view="landing",
                    payload={
                        "applicationId": aid,
                        "userId": uid,
                        "name": full_name,
                        "subject": subj_id,
                        "subjectName": subj_name,
                        "rate": rate,
                        "source": source,
                    },
                )
        return self._tutor_application_row_to_dict(row)

    def admin_list_tutor_applications(
        self,
        *,
        status: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        lim = max(1, min(int(limit or 200), 500))
        clean_st = str(status or "").strip().lower()
        with self._pool.connection() as conn:
            if clean_st and clean_st != "all":
                rows = conn.execute(
                    """
                    SELECT * FROM oltp.tutor_applications
                    WHERE status = %s
                    ORDER BY created_at DESC, id DESC
                    LIMIT %s
                    """,
                    (clean_st, lim),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM oltp.tutor_applications
                    ORDER BY created_at DESC, id DESC
                    LIMIT %s
                    """,
                    (lim,),
                ).fetchall()
        return [self._tutor_application_row_to_dict(r) for r in rows]

    def admin_review_tutor_application(
        self,
        app_id: Any,
        *,
        status: str,
        review_note: str = "",
        publish_to_catalog: bool = False,
    ) -> dict[str, Any]:
        aid = str(app_id or "").strip()
        clean_status = str(status or "").strip().lower()
        if clean_status not in ("new", "contacted", "approved", "rejected"):
            raise StorageError(
                "invalid_status",
                "Допустимые статусы заявки: new, contacted, approved, rejected.",
                400,
            )
        clean_note = str(review_note or "").strip()[:400]
        created_tutor: dict[str, Any] | None = None

        with self._pool.connection() as conn:
            with conn.transaction():
                row = conn.execute(
                    "SELECT * FROM oltp.tutor_applications WHERE id = %s FOR UPDATE",
                    (aid,),
                ).fetchone()
                if not row:
                    raise StorageError("not_found", "Заявка преподавателя не найдена.", 404)

                created_tutor_id = str(row.get("created_tutor_id") or "")
                if clean_status == "approved" and publish_to_catalog and not created_tutor_id:
                    suffix = aid.split("-", 1)[-1][-10:]
                    created_tutor_id = f"tut-app-{suffix}"
                    base_rate = max(100, int(row.get("desired_rate_rub") or 1100))
                    market_rate = max(1200, int(round(base_rate * 1.25)))
                    wa_phone, tg_handle = _split_application_contact(str(row.get("contact") or ""))
                    subj_label = str(row.get("subject_name") or row.get("subject_id") or "ЕГЭ").strip()[:64]
                    conn.execute(
                        """
                        INSERT INTO oltp.tutors (
                            id, user_id, full_name, subject, city, timezone, base_rate_rub, market_rate_rub,
                            source_channel, tariff_id, whatsapp_phone, telegram_handle, max_handle,
                            has_photo, verified, bumped_today, rating, reviews_count, subjects_json
                        ) VALUES (%s, %s, %s, %s, 'Якутск', 'UTC+9', %s, %s, 'platform', 'free', %s, %s, '', FALSE, FALSE, FALSE, 4.90, 0, %s)
                        ON CONFLICT (id) DO NOTHING
                        """,
                        (
                            created_tutor_id,
                            row.get("user_id"),
                            str(row["full_name"]),
                            subj_label,
                            base_rate,
                            market_rate,
                            wa_phone,
                            tg_handle,
                            Jsonb([str(row.get("subject_id") or "eng")]),
                        ),
                    )
                    t_row = conn.execute("SELECT * FROM oltp.tutors WHERE id = %s", (created_tutor_id,)).fetchone()
                    if t_row:
                        created_tutor = self._admin_tutor_row_to_dict(t_row)

                updated = conn.execute(
                    """
                    UPDATE oltp.tutor_applications
                    SET status = %s,
                        review_note = %s,
                        created_tutor_id = %s,
                        updated_at = NOW(),
                        reviewed_at = CASE WHEN %s = 'new' THEN NULL ELSE COALESCE(reviewed_at, NOW()) END
                    WHERE id = %s
                    RETURNING *
                    """,
                    (clean_status, clean_note, created_tutor_id, clean_status, aid),
                ).fetchone()
                self._insert_outbox(
                    conn,
                    topic="vektor.tutors.raw.v1",
                    partition_key=aid,
                    event_type=f"admin.tutor_application.{clean_status}",
                    role="admin",
                    view="admin",
                    payload={
                        "applicationId": aid,
                        "status": clean_status,
                        "publishToCatalog": bool(publish_to_catalog),
                        "createdTutorId": created_tutor_id,
                    },
                )
                if created_tutor is None and created_tutor_id:
                    t_row = conn.execute("SELECT * FROM oltp.tutors WHERE id = %s", (created_tutor_id,)).fetchone()
                    if t_row:
                        created_tutor = self._admin_tutor_row_to_dict(t_row)

        return {"application": self._tutor_application_row_to_dict(updated), "tutor": created_tutor}

    @staticmethod
    def _feedback_attachment_row_to_dict(row: dict[str, Any]) -> dict[str, Any]:
        tid = str(row["ticket_id"])
        aid = str(row["asset_id"])
        return {
            "id": str(row["id"]),
            "ticketId": tid,
            "assetId": aid,
            "originalFilename": str(row.get("original_filename") or f"{aid}.bin"),
            "contentType": str(row.get("content_type") or "application/octet-stream"),
            "sizeBytes": int(row.get("size_bytes") or 0),
            "fileUrl": f"/api/admin/feedback/{tid}/files/{aid}",
            "createdAt": _iso_utc(row.get("created_at")),
        }

    @staticmethod
    def _feedback_ticket_row_to_dict(
        row: dict[str, Any],
        attachments: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        raw_ctx = row.get("context_json")
        if isinstance(raw_ctx, dict):
            ctx = raw_ctx
        elif isinstance(raw_ctx, str):
            try:
                parsed = json.loads(raw_ctx)
                ctx = parsed if isinstance(parsed, dict) else {}
            except Exception:
                ctx = {}
        else:
            ctx = {}
        atts = list(attachments or [])
        return {
            "id": str(row["id"]),
            "kind": str(row.get("kind") or "bug"),
            "userId": int(row["user_id"]) if row.get("user_id") is not None else None,
            "authorName": str(row.get("author_name") or ""),
            "contact": str(row.get("contact") or ""),
            "subject": str(row.get("subject") or ""),
            "message": str(row.get("message") or ""),
            "pageUrl": str(row.get("page_url") or ""),
            "context": ctx,
            "status": str(row.get("status") or "new"),
            "reviewNote": str(row.get("review_note") or ""),
            "reviewedBy": str(row.get("reviewed_by") or ""),
            "attachments": atts,
            "attachmentsCount": len(atts),
            "createdAt": _iso_utc(row.get("created_at")),
            "updatedAt": _iso_utc(row.get("updated_at")),
            "reviewedAt": _iso_utc(row["reviewed_at"]) if row.get("reviewed_at") is not None else None,
        }

    def _pg_load_feedback_attachments_map(
        self,
        conn: psycopg.Connection[Any],
        ticket_ids: list[str],
    ) -> dict[str, list[dict[str, Any]]]:
        clean_ids = [str(tid).strip() for tid in ticket_ids if str(tid).strip()]
        if not clean_ids:
            return {}
        rows = conn.execute(
            """
            SELECT fa.id, fa.ticket_id, fa.asset_id, fa.created_at,
                   m.original_filename, m.content_type, m.size_bytes
            FROM oltp.feedback_attachments fa
            JOIN oltp.media_assets m ON m.id = fa.asset_id
            WHERE fa.ticket_id = ANY(%s)
            ORDER BY fa.created_at ASC, fa.id ASC
            """,
            (clean_ids,),
        ).fetchall()
        out: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            item = self._feedback_attachment_row_to_dict(r)
            out.setdefault(item["ticketId"], []).append(item)
        return out

    def create_feedback_ticket(
        self,
        payload: dict[str, Any],
        *,
        user_id: int | None = None,
        asset_ids: list[str] | None = None,
        ticket_id: str | None = None,
    ) -> dict[str, Any]:
        kind = str(payload.get("kind") or "bug").strip().lower()
        if kind not in ("bug", "cooperation"):
            raise StorageError("invalid_kind", "Допустимые типы обращения: bug, cooperation.", 400)
        message = str(payload.get("message") or "").strip()[:4000]
        if len(message) < 3:
            raise StorageError("invalid_message", "Опишите обращение подробнее (минимум 3 символа).", 400)
        contact = str(payload.get("contact") or "").strip()[:160]
        if kind == "cooperation" and len(contact) < 3:
            raise StorageError("invalid_contact", "Укажите Telegram, телефон или email для обратной связи.", 400)
        subject = str(payload.get("subject") or "").strip()[:200]
        author_name = str(payload.get("authorName") or payload.get("author_name") or "").strip()[:120]
        page_url = str(payload.get("pageUrl") or payload.get("page_url") or "").strip()[:500]
        raw_ctx = payload.get("context")
        ctx = raw_ctx if isinstance(raw_ctx, dict) else {}
        clean_assets = [str(aid).strip() for aid in (asset_ids or []) if str(aid).strip()]
        tid = str(ticket_id or f"fb-{secrets.token_hex(5)}").strip()[:64]
        uid = int(user_id) if user_id is not None else None

        with self._pool.connection() as conn:
            with conn.transaction():
                row = conn.execute(
                    """
                    INSERT INTO oltp.feedback_tickets (
                        id, kind, user_id, author_name, contact, subject, message,
                        page_url, context_json, status, review_note, reviewed_by
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'new', '', '')
                    RETURNING *
                    """,
                    (tid, kind, uid, author_name, contact, subject, message, page_url, Jsonb(ctx)),
                ).fetchone()
                for idx, aid in enumerate(clean_assets, start=1):
                    att_id = f"fbat-{idx:02d}-{secrets.token_hex(4)}"
                    conn.execute(
                        """
                        INSERT INTO oltp.feedback_attachments (id, ticket_id, asset_id)
                        VALUES (%s, %s, %s)
                        """,
                        (att_id, tid, aid),
                    )
                self._insert_outbox(
                    conn,
                    topic="vektor.support.raw.v1",
                    partition_key=tid,
                    event_type="feedback.ticket.submitted",
                    user_id=uid,
                    role="guest" if uid is None else "student",
                    view="feedback",
                    payload={
                        "ticketId": tid,
                        "kind": kind,
                        "userId": uid,
                        "subject": subject,
                        "contact": contact,
                        "attachmentsCount": len(clean_assets),
                    },
                )
                att_map = self._pg_load_feedback_attachments_map(conn, [tid])
        return self._feedback_ticket_row_to_dict(row, att_map.get(tid, []))

    def get_feedback_ticket(self, ticket_id: str) -> dict[str, Any] | None:
        tid = str(ticket_id or "").strip()
        if not tid:
            return None
        with self._pool.connection() as conn:
            row = conn.execute("SELECT * FROM oltp.feedback_tickets WHERE id = %s", (tid,)).fetchone()
            if not row:
                return None
            att_map = self._pg_load_feedback_attachments_map(conn, [tid])
        return self._feedback_ticket_row_to_dict(row, att_map.get(tid, []))

    def get_feedback_attachment_asset(self, ticket_id: str, asset_id: str) -> dict[str, Any] | None:
        tid = str(ticket_id or "").strip()
        aid = str(asset_id or "").strip()
        if not tid or not aid:
            return None
        with self._pool.connection() as conn:
            row = conn.execute(
                """
                SELECT m.id, m.user_id, m.kind, m.storage_driver, m.bucket, m.object_key,
                       m.content_type, m.size_bytes, m.sha256, m.original_filename, m.public_url, m.created_at
                FROM oltp.feedback_attachments fa
                JOIN oltp.media_assets m ON m.id = fa.asset_id
                WHERE fa.ticket_id = %s AND fa.asset_id = %s
                """,
                (tid, aid),
            ).fetchone()
        if not row:
            return None
        return {
            "id": str(row["id"]),
            "userId": int(row["user_id"]) if row.get("user_id") is not None else None,
            "kind": str(row["kind"]),
            "storageDriver": str(row["storage_driver"]),
            "bucket": str(row["bucket"]),
            "objectKey": str(row["object_key"]),
            "contentType": str(row["content_type"]),
            "sizeBytes": int(row["size_bytes"] or 0),
            "sha256": str(row.get("sha256") or ""),
            "originalFilename": str(row.get("original_filename") or ""),
            "publicUrl": row.get("public_url"),
            "createdAt": _iso_utc(row.get("created_at")),
        }

    def admin_list_feedback_tickets(
        self,
        *,
        kind: str | None = None,
        status: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        lim = max(1, min(int(limit or 200), 500))
        clean_kind = str(kind or "").strip().lower()
        clean_status = str(status or "").strip().lower()
        clauses: list[str] = []
        params: list[Any] = []
        if clean_kind in ("bug", "cooperation"):
            clauses.append("kind = %s")
            params.append(clean_kind)
        if clean_status in ("new", "in_progress", "resolved", "closed"):
            clauses.append("status = %s")
            params.append(clean_status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(lim)
        with self._pool.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM oltp.feedback_tickets
                {where}
                ORDER BY created_at DESC, id DESC
                LIMIT %s
                """,
                tuple(params),
            ).fetchall()
            att_map = self._pg_load_feedback_attachments_map(conn, [str(r["id"]) for r in rows])
        return [self._feedback_ticket_row_to_dict(r, att_map.get(str(r["id"]), [])) for r in rows]

    def admin_review_feedback_ticket(
        self,
        ticket_id: Any,
        *,
        status: str,
        review_note: str = "",
        reviewed_by: str = "",
    ) -> dict[str, Any]:
        tid = str(ticket_id or "").strip()
        clean_status = str(status or "").strip().lower()
        if clean_status not in ("new", "in_progress", "resolved", "closed"):
            raise StorageError(
                "invalid_status",
                "Допустимые статусы обращения: new, in_progress, resolved, closed.",
                400,
            )
        clean_note = str(review_note or "").strip()[:1000]
        clean_reviewer = str(reviewed_by or "").strip()[:120]
        with self._pool.connection() as conn:
            with conn.transaction():
                row = conn.execute(
                    "SELECT * FROM oltp.feedback_tickets WHERE id = %s FOR UPDATE",
                    (tid,),
                ).fetchone()
                if not row:
                    raise StorageError("not_found", "Обращение не найдено.", 404)
                updated = conn.execute(
                    """
                    UPDATE oltp.feedback_tickets
                    SET status = %s,
                        review_note = %s,
                        reviewed_by = %s,
                        updated_at = NOW(),
                        reviewed_at = CASE WHEN %s = 'new' THEN NULL ELSE COALESCE(reviewed_at, NOW()) END
                    WHERE id = %s
                    RETURNING *
                    """,
                    (clean_status, clean_note, clean_reviewer, clean_status, tid),
                ).fetchone()
                self._insert_outbox(
                    conn,
                    topic="vektor.support.raw.v1",
                    partition_key=tid,
                    event_type=f"admin.feedback.{clean_status}",
                    role="admin",
                    view="admin",
                    payload={"ticketId": tid, "status": clean_status, "reviewedBy": clean_reviewer},
                )
                att_map = self._pg_load_feedback_attachments_map(conn, [tid])
        return self._feedback_ticket_row_to_dict(updated, att_map.get(tid, []))

    @staticmethod
    def _support_ticket_to_thread_status(status: str) -> str:
        s = str(status or "").strip().lower()
        return s if s in ("in_progress", "resolved", "closed") else "open"

    @staticmethod
    def _support_thread_to_ticket_status(status: str) -> str:
        s = str(status or "").strip().lower()
        return s if s in ("in_progress", "resolved", "closed") else "new"

    def _pg_allocate_support_code(
        self,
        conn: psycopg.Connection[Any],
        thread_id: str,
        *,
        user_id: int | None = None,
        ticket_id: str = "",
    ) -> str:
        existing = conn.execute(
            "SELECT code FROM oltp.support_threads WHERE thread_id = %s",
            (thread_id,),
        ).fetchone()
        if existing and str(existing["code"] or "").strip():
            return str(existing["code"]).strip()

        candidates: list[str] = []
        if user_id is not None:
            candidates.append(f"SUP-{int(user_id):04d}")
        if ticket_id:
            raw = re.sub(r"[^A-Za-z0-9]", "", str(ticket_id).replace("fb-", "")).upper()
            if len(raw) >= 4:
                candidates.append(f"FB-{raw[:4]}")
            if len(raw) >= 6:
                candidates.append(f"FB-{raw[:6]}")
            if raw:
                candidates.append(f"FB-{raw[:8]}")
        for cand in candidates:
            hit = conn.execute(
                "SELECT thread_id FROM oltp.support_threads WHERE code = %s",
                (cand,),
            ).fetchone()
            if not hit:
                return cand
        base = candidates[0] if candidates else f"SUP-{secrets.token_hex(2).upper()}"
        for idx in range(2, 100):
            cand = f"{base}-{idx}"
            hit = conn.execute(
                "SELECT thread_id FROM oltp.support_threads WHERE code = %s",
                (cand,),
            ).fetchone()
            if not hit:
                return cand
        return f"SUP-{secrets.token_hex(3).upper()}"

    @staticmethod
    def _serialize_support_attachment(
        row: dict[str, Any],
        thread_id: str,
        *,
        viewer: str = "admin",
    ) -> dict[str, Any]:
        aid = str(row["id"])
        ctype = str(row["content_type"] or "application/octet-stream")
        fname = str(row["original_filename"] or f"{aid}.bin")
        url = (
            f"/api/admin/support/threads/{quote(thread_id, safe='')}/files/{quote(aid, safe='')}"
            if viewer == "admin"
            else f"/api/support/files/{quote(aid, safe='')}"
        )
        return {
            "id": aid,
            "filename": fname,
            "contentType": ctype,
            "sizeBytes": int(row["size_bytes"] or 0),
            "isImage": ctype.startswith("image/"),
            "url": url,
        }

    def _pg_support_attachments_map(
        self,
        conn: psycopg.Connection[Any],
        thread_id: str,
        message_ids: list[str],
        *,
        viewer: str = "admin",
    ) -> dict[str, list[dict[str, Any]]]:
        if not message_ids:
            return {}
        rows = conn.execute(
            """
            SELECT sma.message_id, ma.id, ma.content_type, ma.size_bytes, ma.original_filename
            FROM oltp.support_message_attachments sma
            JOIN oltp.media_assets ma ON ma.id = sma.asset_id
            WHERE sma.message_id = ANY(%s)
            ORDER BY sma.created_at ASC, sma.id ASC
            """,
            (message_ids,),
        ).fetchall()
        out: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            mid = str(r["message_id"])
            out.setdefault(mid, []).append(
                self._serialize_support_attachment(r, thread_id, viewer=viewer)
            )
        return out

    def _pg_support_thread_row_to_dict(
        self,
        row: dict[str, Any],
        *,
        viewer: str = "admin",
        message_count: int = 0,
    ) -> dict[str, Any]:
        uid = int(row["user_id"]) if row.get("user_id") is not None else None
        unread = int(row.get("unread_for_admin") or 0) if viewer == "admin" else int(row.get("unread_for_user") or 0)
        return {
            "threadId": str(row["thread_id"]),
            "code": str(row["code"]),
            "userId": uid,
            "userName": str(row.get("user_name") or (f"Пользователь #{uid}" if uid else "Гость")),
            "userRole": str(row.get("user_role") or ("student" if uid else "guest")),
            "contact": str(row.get("contact") or ""),
            "status": str(row.get("status") or "open"),
            "unreadCount": unread,
            "unreadForAdmin": int(row.get("unread_for_admin") or 0),
            "unreadForUser": int(row.get("unread_for_user") or 0),
            "lastMessage": str(row.get("last_message") or ""),
            "lastSenderRole": str(row.get("last_sender_role") or "user"),
            "lastMessageAt": _iso_utc(row.get("last_message_at")),
            "createdAt": _iso_utc(row.get("created_at")),
            "updatedAt": _iso_utc(row.get("updated_at")),
            "messageCount": int(message_count),
        }

    @staticmethod
    def _pg_support_msg_row_to_dict(
        row: dict[str, Any],
        attachments: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        return {
            "id": str(row["id"]),
            "threadId": str(row["thread_id"]),
            "senderUserId": int(row["sender_user_id"]) if row.get("sender_user_id") is not None else None,
            "senderRole": str(row.get("sender_role") or "user"),
            "senderName": str(row.get("sender_name") or ""),
            "body": str(row.get("body") or ""),
            "feedbackTicketId": str(row["feedback_ticket_id"]) if row.get("feedback_ticket_id") else None,
            "attachments": list(attachments or []),
            "createdAt": _iso_utc(row.get("created_at")),
        }

    def _pg_sync_feedback_tickets_to_support(self, conn: psycopg.Connection[Any]) -> None:
        rows = conn.execute(
            """
            SELECT ft.*,
                   u.username AS u_username,
                   u.display_name AS u_display_name,
                   u.role AS u_role,
                   u.email AS u_email
            FROM oltp.feedback_tickets ft
            LEFT JOIN oltp.users u ON u.id = ft.user_id
            WHERE NOT EXISTS (
                SELECT 1 FROM oltp.support_messages sm WHERE sm.feedback_ticket_id = ft.id
            )
            ORDER BY ft.created_at ASC, ft.id ASC
            """
        ).fetchall()
        if not rows:
            return
        for ft in rows:
            ticket_id = str(ft["id"])
            uid = int(ft["user_id"]) if ft.get("user_id") is not None else None
            raw_ctx = ft.get("context_json")
            if isinstance(raw_ctx, str):
                try:
                    raw_ctx = json.loads(raw_ctx)
                except Exception:
                    raw_ctx = {}
            ctx = raw_ctx if isinstance(raw_ctx, dict) else {}

            if uid is not None:
                thread_id = f"support:u:{uid}"
                user_name = str(
                    ft.get("u_display_name")
                    or ft.get("author_name")
                    or ft.get("u_username")
                    or f"Пользователь #{uid}"
                ).strip()[:120]
                user_role = str(ft.get("u_role") or ctx.get("role") or "student").strip()[:32]
                contact = str(ft.get("contact") or ft.get("u_email") or "").strip()[:160]
            else:
                thread_id = f"support:ticket:{ticket_id}"
                user_name = str(ft.get("author_name") or ctx.get("authorName") or "Гость").strip()[:120]
                user_role = str(ctx.get("role") or "guest").strip()[:32]
                contact = str(ft.get("contact") or "").strip()[:160]

            mapped_status = self._support_ticket_to_thread_status(str(ft.get("status") or "new"))
            created_at = ft.get("created_at")
            updated_at = ft.get("updated_at") or created_at
            msg_text = str(ft.get("message") or "").strip()
            subj = str(ft.get("subject") or "").strip()
            if subj and subj not in ("Техподдержка (чат)", "Баг на сайте Вектор") and msg_text:
                full_body = f"[{subj}] {msg_text}"
            else:
                full_body = msg_text or subj or "Обращение в техподдержку"
            full_body = full_body[:2000]

            existing_th = conn.execute(
                "SELECT * FROM oltp.support_threads WHERE thread_id = %s FOR UPDATE",
                (thread_id,),
            ).fetchone()
            if not existing_th:
                code = self._pg_allocate_support_code(
                    conn,
                    thread_id,
                    user_id=uid,
                    ticket_id="" if uid is not None else ticket_id,
                )
                conn.execute(
                    """
                    INSERT INTO oltp.support_threads (
                        thread_id, code, user_id, user_name, user_role, contact,
                        status, unread_for_admin, unread_for_user,
                        last_message, last_sender_role, last_message_at,
                        created_at, updated_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 0, %s, 'user', %s, %s, %s)
                    ON CONFLICT (thread_id) DO NOTHING
                    """,
                    (
                        thread_id,
                        code,
                        uid,
                        user_name,
                        user_role,
                        contact,
                        mapped_status,
                        1 if str(ft.get("status") or "new") == "new" else 0,
                        full_body[:200],
                        created_at,
                        created_at,
                        updated_at,
                    ),
                )

            msg_id = f"supm-{secrets.token_hex(8)}"
            conn.execute(
                """
                INSERT INTO oltp.support_messages (
                    id, thread_id, sender_user_id, sender_role, sender_name,
                    body, feedback_ticket_id, created_at
                ) VALUES (%s, %s, %s, 'user', %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (msg_id, thread_id, uid, user_name, full_body, ticket_id, created_at),
            )
            fa_rows = conn.execute(
                "SELECT asset_id FROM oltp.feedback_attachments WHERE ticket_id = %s ORDER BY created_at ASC, id ASC",
                (ticket_id,),
            ).fetchall()
            for fa in fa_rows:
                conn.execute(
                    """
                    INSERT INTO oltp.support_message_attachments (id, message_id, asset_id, created_at)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT DO NOTHING
                    """,
                    (f"supa-{secrets.token_hex(6)}", msg_id, str(fa["asset_id"]), created_at),
                )

            last_body = full_body
            last_role = "user"
            last_at = created_at
            review_note = str(ft.get("review_note") or "").strip()
            if review_note:
                rep_at = ft.get("reviewed_at") or updated_at or created_at
                rep_id = f"supm-{secrets.token_hex(8)}"
                conn.execute(
                    """
                    INSERT INTO oltp.support_messages (
                        id, thread_id, sender_user_id, sender_role, sender_name,
                        body, feedback_ticket_id, created_at
                    ) VALUES (%s, %s, NULL, 'admin', %s, %s, NULL, %s)
                    """,
                    (
                        rep_id,
                        thread_id,
                        str(ft.get("reviewed_by") or "Техподдержка Вектор")[:120],
                        review_note[:2000],
                        rep_at,
                    ),
                )
                last_body = review_note
                last_role = "admin"
                last_at = rep_at

            if existing_th:
                add_unread = 1 if str(ft.get("status") or "new") == "new" and not review_note else 0
                conn.execute(
                    """
                    UPDATE oltp.support_threads
                    SET last_message = CASE WHEN last_message_at IS NULL OR %s >= last_message_at THEN %s ELSE last_message END,
                        last_sender_role = CASE WHEN last_message_at IS NULL OR %s >= last_message_at THEN %s ELSE last_sender_role END,
                        last_message_at = GREATEST(last_message_at, %s),
                        unread_for_admin = unread_for_admin + %s,
                        updated_at = NOW()
                    WHERE thread_id = %s
                    """,
                    (last_at, last_body[:200], last_at, last_role, last_at, add_unread, thread_id),
                )

    def _pg_build_virtual_user_support_thread(self, conn: psycopg.Connection[Any], uid: int) -> dict[str, Any]:
        urow = conn.execute(
            "SELECT id, username, display_name, role, email FROM oltp.users WHERE id = %s",
            (int(uid),),
        ).fetchone()
        uname = str(
            (urow.get("display_name") if urow else "")
            or (urow.get("username") if urow else "")
            or f"Пользователь #{uid}"
        ).strip()
        urole = str((urow.get("role") if urow else "") or "student")
        ucontact = str((urow.get("email") if urow else "") or "").strip()
        return {
            "threadId": f"support:u:{int(uid)}",
            "code": f"SUP-{int(uid):04d}",
            "userId": int(uid),
            "userName": uname,
            "userRole": urole,
            "contact": ucontact,
            "status": "open",
            "unreadCount": 0,
            "unreadForAdmin": 0,
            "unreadForUser": 0,
            "lastMessage": "",
            "lastSenderRole": "user",
            "lastMessageAt": "",
            "createdAt": "",
            "updatedAt": "",
            "messageCount": 0,
        }

    def list_admin_support_threads(
        self,
        *,
        status: str = "all",
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        lim = max(1, min(int(limit or 200), 500))
        clean_status = str(status or "all").strip().lower()
        where = ""
        params: list[Any] = []
        if clean_status in ("open", "in_progress", "resolved", "closed"):
            where = "WHERE st.status = %s"
            params.append(clean_status)
        params.append(lim)
        with self._pool.connection() as conn:
            with conn.transaction():
                self._pg_sync_feedback_tickets_to_support(conn)
                rows = conn.execute(
                    f"""
                    SELECT st.*,
                           (SELECT COUNT(*) FROM oltp.support_messages sm WHERE sm.thread_id = st.thread_id) AS msg_cnt
                    FROM oltp.support_threads st
                    {where}
                    ORDER BY
                        CASE WHEN st.unread_for_admin > 0 THEN 0 ELSE 1 END ASC,
                        CASE st.status WHEN 'open' THEN 0 WHEN 'in_progress' THEN 1 ELSE 2 END ASC,
                        st.last_message_at DESC,
                        st.thread_id DESC
                    LIMIT %s
                    """,
                    tuple(params),
                ).fetchall()
        return [
            self._pg_support_thread_row_to_dict(
                r, viewer="admin", message_count=int(r.get("msg_cnt") or 0)
            )
            for r in rows
        ]

    def list_support_messages(
        self,
        thread_id: str,
        *,
        viewer: str = "admin",
        user_id: int | None = None,
        mark_read: bool = True,
        limit: int = 200,
    ) -> dict[str, Any]:
        clean_tid = str(thread_id or "").strip()
        clean_viewer = "user" if str(viewer or "").strip().lower() == "user" else "admin"
        lim = max(1, min(int(limit or 200), 500))
        if clean_viewer == "user":
            if user_id is None:
                raise StorageError("unauthorized", "Требуется авторизация.", 401)
            expected_tid = f"support:u:{int(user_id)}"
            clean_tid = clean_tid or expected_tid
            if clean_tid != expected_tid:
                raise StorageError("forbidden", "Нет доступа к чужому обращению.", 403)
        elif not clean_tid or not clean_tid.startswith("support:"):
            raise StorageError("not_found", "Диалог техподдержки не найден.", 404)

        with self._pool.connection() as conn:
            with conn.transaction():
                self._pg_sync_feedback_tickets_to_support(conn)
                th_row = conn.execute(
                    "SELECT * FROM oltp.support_threads WHERE thread_id = %s FOR UPDATE",
                    (clean_tid,),
                ).fetchone()
                if not th_row:
                    if clean_viewer == "user" and user_id is not None:
                        return {
                            "thread": self._pg_build_virtual_user_support_thread(conn, int(user_id)),
                            "messages": [],
                        }
                    raise StorageError("not_found", "Диалог техподдержки не найден.", 404)

                if mark_read:
                    if clean_viewer == "admin" and int(th_row.get("unread_for_admin") or 0) > 0:
                        th_row = conn.execute(
                            "UPDATE oltp.support_threads SET unread_for_admin = 0 WHERE thread_id = %s RETURNING *",
                            (clean_tid,),
                        ).fetchone()
                    elif clean_viewer == "user" and int(th_row.get("unread_for_user") or 0) > 0:
                        th_row = conn.execute(
                            "UPDATE oltp.support_threads SET unread_for_user = 0 WHERE thread_id = %s RETURNING *",
                            (clean_tid,),
                        ).fetchone()

                msg_rows = conn.execute(
                    """
                    SELECT * FROM oltp.support_messages
                    WHERE thread_id = %s
                    ORDER BY created_at ASC, id ASC
                    LIMIT %s
                    """,
                    (clean_tid, lim),
                ).fetchall()
                att_map = self._pg_support_attachments_map(
                    conn, clean_tid, [str(r["id"]) for r in msg_rows], viewer=clean_viewer
                )
        return {
            "thread": self._pg_support_thread_row_to_dict(
                th_row, viewer=clean_viewer, message_count=len(msg_rows)
            ),
            "messages": [
                self._pg_support_msg_row_to_dict(r, att_map.get(str(r["id"]), []))
                for r in msg_rows
            ],
        }

    def mark_support_read(
        self,
        thread_id: str,
        *,
        viewer: str = "user",
        user_id: int | None = None,
    ) -> dict[str, Any]:
        clean_viewer = "user" if str(viewer or "").strip().lower() == "user" else "admin"
        clean_tid = str(thread_id or "").strip()
        if clean_viewer == "user":
            if user_id is None:
                raise StorageError("unauthorized", "Требуется авторизация.", 401)
            clean_tid = f"support:u:{int(user_id)}"
        col = "unread_for_user" if clean_viewer == "user" else "unread_for_admin"
        with self._pool.connection() as conn:
            with conn.transaction():
                conn.execute(
                    f"UPDATE oltp.support_threads SET {col} = 0 WHERE thread_id = %s",
                    (clean_tid,),
                )
        return {"ok": True, "threadId": clean_tid}

    def create_support_message(
        self,
        thread_id: str,
        *,
        sender_user_id: int | None,
        sender_role: str,
        sender_name: str,
        body: str,
        user_id: int | None = None,
        user_name: str = "",
        user_role: str = "student",
        contact: str = "",
        asset_ids: list[str] | None = None,
        feedback_ticket_id: str | None = None,
        viewer_for_urls: str = "user",
    ) -> dict[str, Any]:
        clean_tid = str(thread_id or "").strip()
        if not clean_tid or not clean_tid.startswith("support:"):
            raise StorageError("invalid_thread", "Некорректный ID треда техподдержки.", 400)
        clean_role = str(sender_role or "user").strip().lower()
        if clean_role not in ("user", "admin", "system"):
            clean_role = "user"
        clean_body = str(body or "").strip()[:2000]
        clean_assets = [str(aid).strip() for aid in (asset_ids or []) if str(aid).strip()]
        if not clean_body and not clean_assets:
            raise StorageError("empty_message", "Введите сообщение или прикрепите файл.", 400)

        clean_sender = str(sender_name or "").strip()[:120]
        clean_uname = str(user_name or clean_sender or "").strip()[:120]
        clean_urole = str(user_role or "student").strip()[:32]
        clean_contact = str(contact or "").strip()[:160]
        preview = clean_body or (f"📎 Вложение ({len(clean_assets)})" if clean_assets else "")
        preview = preview[:200]

        with self._pool.connection() as conn:
            with conn.transaction():
                self._pg_sync_feedback_tickets_to_support(conn)
                if feedback_ticket_id:
                    dup = conn.execute(
                        "SELECT id FROM oltp.support_messages WHERE feedback_ticket_id = %s",
                        (str(feedback_ticket_id),),
                    ).fetchone()
                    if dup:
                        th_row = conn.execute(
                            "SELECT * FROM oltp.support_threads WHERE thread_id = %s",
                            (clean_tid,),
                        ).fetchone()
                        msg_row = conn.execute(
                            "SELECT * FROM oltp.support_messages WHERE id = %s",
                            (str(dup["id"]),),
                        ).fetchone()
                        att_map = self._pg_support_attachments_map(
                            conn, clean_tid, [str(dup["id"])], viewer=viewer_for_urls
                        )
                        return {
                            "thread": self._pg_support_thread_row_to_dict(th_row, viewer=viewer_for_urls),
                            "message": self._pg_support_msg_row_to_dict(
                                msg_row, att_map.get(str(dup["id"]), [])
                            ),
                        }

                th_row = conn.execute(
                    "SELECT * FROM oltp.support_threads WHERE thread_id = %s FOR UPDATE",
                    (clean_tid,),
                ).fetchone()
                if not th_row:
                    if clean_role != "user":
                        raise StorageError("not_found", "Диалог техподдержки не найден.", 404)
                    eff_uid = int(user_id) if user_id is not None else (int(sender_user_id) if sender_user_id is not None else None)
                    if eff_uid is not None:
                        urow = conn.execute(
                            "SELECT username, display_name, role, email FROM oltp.users WHERE id = %s",
                            (eff_uid,),
                        ).fetchone()
                        if urow:
                            clean_uname = str(urow.get("display_name") or clean_uname or urow.get("username") or f"Пользователь #{eff_uid}").strip()[:120]
                            clean_urole = str(urow.get("role") or clean_urole or "student").strip()[:32]
                            if not clean_contact:
                                clean_contact = str(urow.get("email") or "").strip()[:160]
                    code = self._pg_allocate_support_code(
                        conn,
                        clean_tid,
                        user_id=eff_uid,
                        ticket_id=str(feedback_ticket_id or "") if eff_uid is None else "",
                    )
                    th_row = conn.execute(
                        """
                        INSERT INTO oltp.support_threads (
                            thread_id, code, user_id, user_name, user_role, contact,
                            status, unread_for_admin, unread_for_user,
                            last_message, last_sender_role, last_message_at,
                            created_at, updated_at
                        ) VALUES (%s, %s, %s, %s, %s, %s, 'open', %s, %s, %s, %s, NOW(), NOW(), NOW())
                        RETURNING *
                        """,
                        (
                            clean_tid,
                            code,
                            eff_uid,
                            clean_uname or (f"Пользователь #{eff_uid}" if eff_uid else "Гость"),
                            clean_urole or "student",
                            clean_contact,
                            1 if clean_role == "user" else 0,
                            1 if clean_role == "admin" else 0,
                            preview,
                            clean_role,
                        ),
                    ).fetchone()
                else:
                    cur_status = str(th_row.get("status") or "open")
                    next_status = cur_status
                    if clean_role == "user" and cur_status in ("resolved", "closed"):
                        next_status = "open"
                    elif clean_role == "admin" and cur_status == "open":
                        next_status = "in_progress"
                    if clean_role == "user":
                        th_row = conn.execute(
                            """
                            UPDATE oltp.support_threads
                            SET user_name = CASE WHEN %s <> '' THEN %s ELSE user_name END,
                                user_role = CASE WHEN %s <> '' THEN %s ELSE user_role END,
                                contact = CASE WHEN %s <> '' THEN %s ELSE contact END,
                                status = %s,
                                unread_for_admin = unread_for_admin + 1,
                                unread_for_user = 0,
                                last_message = %s,
                                last_sender_role = 'user',
                                last_message_at = NOW(),
                                updated_at = NOW()
                            WHERE thread_id = %s
                            RETURNING *
                            """,
                            (clean_uname, clean_uname, clean_urole, clean_urole, clean_contact, clean_contact, next_status, preview, clean_tid),
                        ).fetchone()
                    else:
                        th_row = conn.execute(
                            """
                            UPDATE oltp.support_threads
                            SET status = %s,
                                unread_for_admin = 0,
                                unread_for_user = unread_for_user + 1,
                                last_message = %s,
                                last_sender_role = 'admin',
                                last_message_at = NOW(),
                                updated_at = NOW()
                            WHERE thread_id = %s
                            RETURNING *
                            """,
                            (next_status, preview, clean_tid),
                        ).fetchone()

                msg_id = f"supm-{secrets.token_hex(8)}"
                msg_row = conn.execute(
                    """
                    INSERT INTO oltp.support_messages (
                        id, thread_id, sender_user_id, sender_role, sender_name,
                        body, feedback_ticket_id, created_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())
                    RETURNING *
                    """,
                    (
                        msg_id,
                        clean_tid,
                        int(sender_user_id) if sender_user_id is not None else None,
                        clean_role,
                        clean_sender or ("Техподдержка Вектор" if clean_role == "admin" else clean_uname or "Пользователь"),
                        clean_body,
                        str(feedback_ticket_id) if feedback_ticket_id else None,
                    ),
                ).fetchone()
                for aid in clean_assets:
                    conn.execute(
                        """
                        INSERT INTO oltp.support_message_attachments (id, message_id, asset_id, created_at)
                        VALUES (%s, %s, %s, NOW())
                        """,
                        (f"supa-{secrets.token_hex(6)}", msg_id, aid),
                    )
                msg_cnt = int(
                    conn.execute(
                        "SELECT COUNT(*) AS cnt FROM oltp.support_messages WHERE thread_id = %s",
                        (clean_tid,),
                    ).fetchone()["cnt"]
                )
                att_map = self._pg_support_attachments_map(
                    conn, clean_tid, [msg_id], viewer=viewer_for_urls
                )
        return {
            "thread": self._pg_support_thread_row_to_dict(
                th_row, viewer=viewer_for_urls, message_count=msg_cnt
            ),
            "message": self._pg_support_msg_row_to_dict(msg_row, att_map.get(msg_id, [])),
        }

    def admin_update_support_status(
        self,
        thread_id: str,
        *,
        status: str,
        reviewed_by: str = "",
    ) -> dict[str, Any]:
        clean_tid = str(thread_id or "").strip()
        clean_status = str(status or "").strip().lower()
        if clean_status not in ("open", "in_progress", "resolved", "closed"):
            raise StorageError(
                "invalid_status",
                "Допустимые статусы: open, in_progress, resolved, closed.",
                400,
            )
        clean_rev = str(reviewed_by or "").strip()[:120]
        ticket_status = self._support_thread_to_ticket_status(clean_status)
        with self._pool.connection() as conn:
            with conn.transaction():
                self._pg_sync_feedback_tickets_to_support(conn)
                th_row = conn.execute(
                    """
                    UPDATE oltp.support_threads
                    SET status = %s,
                        unread_for_admin = CASE WHEN %s IN ('resolved', 'closed') THEN 0 ELSE unread_for_admin END,
                        updated_at = NOW()
                    WHERE thread_id = %s
                    RETURNING *
                    """,
                    (clean_status, clean_status, clean_tid),
                ).fetchone()
                if not th_row:
                    raise StorageError("not_found", "Диалог техподдержки не найден.", 404)
                conn.execute(
                    """
                    UPDATE oltp.feedback_tickets
                    SET status = %s,
                        reviewed_by = CASE WHEN %s <> '' THEN %s ELSE reviewed_by END,
                        updated_at = NOW(),
                        reviewed_at = CASE WHEN %s = 'new' THEN NULL ELSE COALESCE(reviewed_at, NOW()) END
                    WHERE id IN (
                        SELECT feedback_ticket_id FROM oltp.support_messages
                        WHERE thread_id = %s AND feedback_ticket_id IS NOT NULL
                    )
                    """,
                    (ticket_status, clean_rev, clean_rev, ticket_status, clean_tid),
                )
                msg_cnt = int(
                    conn.execute(
                        "SELECT COUNT(*) AS cnt FROM oltp.support_messages WHERE thread_id = %s",
                        (clean_tid,),
                    ).fetchone()["cnt"]
                )
        return self._pg_support_thread_row_to_dict(th_row, viewer="admin", message_count=msg_cnt)

    def get_support_attachment_asset(
        self,
        thread_id: str,
        asset_id: str,
        *,
        viewer: str = "admin",
        user_id: int | None = None,
    ) -> dict[str, Any] | None:
        clean_tid = str(thread_id or "").strip()
        aid = str(asset_id or "").strip()
        clean_viewer = "user" if str(viewer or "").strip().lower() == "user" else "admin"
        if clean_viewer == "user":
            if user_id is None:
                return None
            expected = f"support:u:{int(user_id)}"
            clean_tid = clean_tid or expected
            if clean_tid != expected:
                return None
        if not clean_tid or not aid:
            return None
        with self._pool.connection() as conn:
            row = conn.execute(
                """
                SELECT m.id, m.user_id, m.kind, m.storage_driver, m.bucket, m.object_key,
                       m.content_type, m.size_bytes, m.sha256, m.original_filename, m.public_url, m.created_at
                FROM oltp.support_message_attachments sma
                JOIN oltp.support_messages sm ON sm.id = sma.message_id
                JOIN oltp.media_assets m ON m.id = sma.asset_id
                WHERE sm.thread_id = %s AND sma.asset_id = %s
                LIMIT 1
                """,
                (clean_tid, aid),
            ).fetchone()
        if not row:
            return None
        return {
            "id": str(row["id"]),
            "userId": int(row["user_id"]) if row.get("user_id") is not None else None,
            "kind": str(row["kind"]),
            "storageDriver": str(row["storage_driver"]),
            "bucket": str(row["bucket"]),
            "objectKey": str(row["object_key"]),
            "contentType": str(row["content_type"]),
            "sizeBytes": int(row["size_bytes"] or 0),
            "sha256": str(row.get("sha256") or ""),
            "originalFilename": str(row.get("original_filename") or ""),
            "publicUrl": row.get("public_url"),
            "createdAt": _iso_utc(row.get("created_at")),
        }
