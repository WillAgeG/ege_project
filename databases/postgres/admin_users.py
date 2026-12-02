"""Админ-обзор KPI и управление пользователями и ролями (PostgreSQL 17)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import psycopg

from databases.common import (
    StorageError,
    VALID_USER_ROLES,
    _extract_phone_digits_hint,
    _format_ru_phone,
    _norm_admin_whitelist_phone,
    calc_fee_split,
    calc_sbp_fee,
    normalize_user_roles,
)

from .admin_helpers import _is_row_in_top, _resolve_bump_until, _to_utc_dt
from .schema import _iso_utc, _utc_now


class PgAdminUsersMixin:
    """Аналитика KPI/GMV, список, роли и модерация пользователей."""

    def admin_overview(self) -> dict[str, Any]:
        with self._pool.connection() as conn:
            with conn.transaction():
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
                conn.execute("DELETE FROM oltp.oauth_states WHERE link_user_id = %s", (uid,))
                conn.execute("DELETE FROM oltp.calendar_sync_tokens WHERE user_id = %s", (uid,))
                conn.execute("DELETE FROM oltp.student_leads WHERE student_user_id = %s", (uid,))
                conn.execute(
                    """
                    UPDATE oltp.tutors
                    SET user_id = NULL,
                        full_name = 'Удалённый преподаватель',
                        whatsapp_phone = '',
                        telegram_handle = '',
                        max_handle = '',
                        photo_url = '',
                        has_photo = FALSE,
                        bio = '',
                        education = '',
                        verified = FALSE,
                        is_published = FALSE,
                        bumped_today = FALSE,
                        bumped_until = NULL,
                        updated_at = NOW()
                    WHERE user_id = %s
                    """,
                    (uid,),
                )
                conn.execute(
                    """
                    UPDATE oltp.lesson_requests
                    SET student_user_id = NULL,
                        student_name = 'Удалённый пользователь',
                        note = '',
                        updated_at = NOW()
                    WHERE student_user_id = %s
                    """,
                    (uid,),
                )
                conn.execute(
                    """
                    UPDATE oltp.tutor_reviews
                    SET student_user_id = NULL, student_name = 'Удалённый пользователь'
                    WHERE student_user_id = %s
                    """,
                    (uid,),
                )
                conn.execute(
                    """
                    UPDATE oltp.lesson_disputes
                    SET student_user_id = NULL, student_name = 'Удалённый пользователь'
                    WHERE student_user_id = %s
                    """,
                    (uid,),
                )
                conn.execute("DELETE FROM oltp.users WHERE id = %s", (uid,))
                self._insert_outbox(
                    conn,
                    topic="vektor.user.clickstream.v1",
                    partition_key=str(uid),
                    event_type="admin.user.deleted",
                    user_id=None,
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
