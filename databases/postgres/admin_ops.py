"""Админ-модерация репетиторов, заявок, выплат, Kafka Outbox и заявок кандидатов (PostgreSQL 17)."""

from __future__ import annotations

from datetime import datetime
import secrets
from typing import Any

from psycopg.types.json import Jsonb

from databases.common import StorageError, _split_application_contact, calc_fee_split

from .admin_helpers import _resolve_bump_until
from .schema import _iso_utc


class PgAdminOpsMixin:
    """Операционное управление репетиторами, заявками, выплатами и анкетами кандидатов."""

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
                LEFT JOIN LATERAL (
                    SELECT status FROM oltp.escrow_holds WHERE request_id = lr.id ORDER BY created_at DESC LIMIT 1
                ) eh ON TRUE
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
                    LEFT JOIN LATERAL (
                        SELECT status FROM oltp.escrow_holds WHERE request_id = lr.id ORDER BY created_at DESC LIMIT 1
                    ) eh ON TRUE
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
