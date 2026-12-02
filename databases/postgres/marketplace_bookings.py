"""Заявки на занятия, эскроу-резерв, расписание и видеоссылки (PostgreSQL 17)."""

from __future__ import annotations

from datetime import datetime
import secrets
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from databases.common import (
    StorageError,
    _normalize_dow,
    _normalize_tz,
    calc_fee_split,
    calc_sbp_fee,
    format_days_short,
    generate_telemost_url,
    sort_dows,
    validate_hour_slot,
    validate_schedule_plan,
    validate_telemost_url,
)

from .schema import _iso_utc, _utc_now

_PG_TO_MKT_STATUS = {
    "offered": "pending",
    "pending": "pending",
    "countered": "countered",
    "accepted": "accepted",
    "completed": "completed",
    "declined": "declined",
    "cancelled": "cancelled",
    "refunded": "cancelled",
}


class PgMarketplaceBookingsMixin:
    """Создание, переходы статусов, эскроу и расписание заявок на занятия."""

    @staticmethod
    def _pg_booking_row_to_dict(r: dict[str, Any]) -> dict[str, Any]:
        raw_status = str(r.get("status") or "offered")
        eff_price = int(r.get("final_price_rub") or r.get("counter_price_rub") or r.get("offer_price_rub") or 0)
        fee, payout = calc_fee_split(eff_price)
        sbp_fee = calc_sbp_fee(eff_price)
        sd = r.get("slot_date")
        slot_date = sd.isoformat()[:10] if hasattr(sd, "isoformat") else str(sd or "")[:10]
        dows = sort_dows(r.get("dows") if isinstance(r.get("dows"), list) else [])
        schedule_plan = r.get("schedule_plan") if isinstance(r.get("schedule_plan"), dict) else None
        return {
            "id": str(r["id"]),
            "tutorId": str(r["tutor_id"]),
            "tutorName": str(r.get("tutor_name") or ""),
            "studentUserId": int(r["student_user_id"]) if r.get("student_user_id") is not None else None,
            "studentName": str(r.get("student_name") or "Ученик"),
            "subject": str(r.get("subject") or "Подготовка"),
            "subjectName": str(r.get("subject") or "Подготовка"),
            "exam": str(r.get("exam") or "ЕГЭ"),
            "format": str(r.get("format") or "Онлайн"),
            "city": str(r.get("city") or "Якутск"),
            "timezone": _normalize_tz(r.get("timezone")),
            "dayIso": slot_date,
            "slotDate": slot_date,
            "dow": dows[0] if dows else _normalize_dow(None, slot_date),
            "dows": dows,
            "dayLabel": str(r.get("day_label") or "") or (format_days_short(dows) if dows else slot_date),
            "hour": str(r.get("hour_slot") or "16:00"),
            "tariffId": str(r.get("tariff_id") or "trial5k"),
            "offerPrice": int(r.get("offer_price_rub") or 0),
            "counterPrice": int(r["counter_price_rub"]) if r.get("counter_price_rub") is not None else None,
            "finalPrice": int(r["final_price_rub"]) if r.get("final_price_rub") is not None else None,
            "tutorPrice": int(r["tutor_price_rub"]) if r.get("tutor_price_rub") is not None else int(r.get("offer_price_rub") or 0),
            "reserved": int(r.get("reserved_rub") or 0),
            "firstLessonGuarantee": bool(r.get("first_lesson_guarantee", True)),
            "fee": fee,
            "sbpFee": sbp_fee,
            "payout": payout,
            "note": str(r.get("note") or ""),
            "telemostUrl": str(r.get("telemost_url") or ""),
            "schedulePlan": schedule_plan,
            "status": _PG_TO_MKT_STATUS.get(raw_status, raw_status),
            "rawStatus": raw_status,
            "escrowStatus": str(r.get("escrow_status") or "none"),
            "messengerChannel": str(r.get("messenger_channel") or "whatsapp"),
            "createdAt": _iso_utc(r.get("created_at")),
            "updatedAt": _iso_utc(r.get("updated_at")),
        }

    @staticmethod
    def _pg_fetch_booking_row(conn: psycopg.Connection[Any], booking_id: str) -> dict[str, Any] | None:
        return conn.execute(
            """
            SELECT lr.*, COALESCE(t.full_name, '') AS tutor_name, COALESCE(eh.status, 'none') AS escrow_status
            FROM oltp.lesson_requests lr
            LEFT JOIN oltp.tutors t ON t.id = lr.tutor_id
            LEFT JOIN LATERAL (
                SELECT status FROM oltp.escrow_holds WHERE request_id = lr.id ORDER BY created_at DESC LIMIT 1
            ) eh ON TRUE
            WHERE lr.id = %s
            """,
            (booking_id,),
        ).fetchone()

    def list_bookings(
        self,
        user_id: int,
        *,
        scope: str = "student",
        tutor_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        uid = int(user_id)
        lim = max(1, min(int(limit or 100), 300))
        with self._pool.connection() as conn:
            if scope == "tutor":
                tid = (tutor_id or "").strip()
                if tid:
                    rows = conn.execute(
                        """
                        SELECT lr.*, COALESCE(t.full_name, '') AS tutor_name, COALESCE(eh.status, 'none') AS escrow_status
                        FROM oltp.lesson_requests lr
                        JOIN oltp.tutors t ON t.id = lr.tutor_id
                        LEFT JOIN LATERAL (
                            SELECT status FROM oltp.escrow_holds WHERE request_id = lr.id ORDER BY created_at DESC LIMIT 1
                        ) eh ON TRUE
                        WHERE lr.tutor_id = %s AND (t.user_id = %s OR t.user_id IS NULL)
                        ORDER BY lr.updated_at DESC, lr.id DESC LIMIT %s
                        """,
                        (tid, uid, lim),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """
                        SELECT lr.*, COALESCE(t.full_name, '') AS tutor_name, COALESCE(eh.status, 'none') AS escrow_status
                        FROM oltp.lesson_requests lr
                        JOIN oltp.tutors t ON t.id = lr.tutor_id
                        LEFT JOIN LATERAL (
                            SELECT status FROM oltp.escrow_holds WHERE request_id = lr.id ORDER BY created_at DESC LIMIT 1
                        ) eh ON TRUE
                        WHERE t.user_id = %s
                        ORDER BY lr.updated_at DESC, lr.id DESC LIMIT %s
                        """,
                        (uid, lim),
                    ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT lr.*, COALESCE(t.full_name, '') AS tutor_name, COALESCE(eh.status, 'none') AS escrow_status
                    FROM oltp.lesson_requests lr
                    LEFT JOIN oltp.tutors t ON t.id = lr.tutor_id
                    LEFT JOIN LATERAL (
                        SELECT status FROM oltp.escrow_holds WHERE request_id = lr.id ORDER BY created_at DESC LIMIT 1
                    ) eh ON TRUE
                    WHERE lr.student_user_id = %s
                    ORDER BY lr.updated_at DESC, lr.id DESC LIMIT %s
                    """,
                    (uid, lim),
                ).fetchall()
        return [self._pg_booking_row_to_dict(r) for r in rows]

    def create_booking(
        self,
        user_id: int,
        payload: dict[str, Any],
        *,
        booking_id: str | None = None,
    ) -> dict[str, Any]:
        uid = int(user_id)
        tutor_id = str(payload.get("tutorId") or "").strip()[:64]
        if not tutor_id:
            raise StorageError("invalid_tutor", "Не указан преподаватель (tutorId).", 400)
        offer_price = int(payload.get("offerPrice") if payload.get("offerPrice") is not None else 0)
        if offer_price < 0 or offer_price > 99999:
            raise StorageError("invalid_price", "Ставка должна быть от 0 до 99 999 ₽.", 400)
        hour_slot = validate_hour_slot(str(payload.get("hour") or "16:00"))
        raw_date = str(payload.get("dayIso") or payload.get("slotDate") or "").strip()[:10]
        if not raw_date:
            raw_date = _utc_now().strftime("%Y-%m-%d")
        try:
            datetime.strptime(raw_date, "%Y-%m-%d")
        except ValueError as exc:
            raise StorageError("invalid_date", "Ожидалась дата в формате ГГГГ-ММ-ДД.", 400) from exc

        bid = str(booking_id or f"bk-{secrets.token_hex(6)}").strip()[:64]
        with self._pool.connection() as conn:
            with conn.transaction():
                conn.execute(
                    """
                    INSERT INTO oltp.wallets (user_id, balance_rub, initial_paid, plan_id, saved_cards)
                    VALUES (%s, 0, FALSE, 'trial5k', '[]'::jsonb)
                    ON CONFLICT (user_id) DO NOTHING
                    """,
                    (uid,),
                )
                w = conn.execute("SELECT * FROM oltp.wallets WHERE user_id = %s FOR UPDATE", (uid,)).fetchone()
                cur_bal = int(w["balance_rub"])
                if offer_price > 0 and cur_bal < offer_price:
                    raise StorageError(
                        "insufficient_balance",
                        f"Недостаточно средств на балансе: нужно {offer_price} ₽, доступно {cur_bal} ₽.",
                        402,
                    )
                u_row = conn.execute(
                    "SELECT username, display_name, city FROM oltp.users WHERE id = %s",
                    (uid,),
                ).fetchone()
                student_name = str(
                    payload.get("studentName")
                    or (u_row["display_name"] if u_row else "")
                    or (u_row["username"] if u_row else "")
                    or "Ученик"
                ).strip()[:64]
                tutor_row = self._pg_ensure_tutor_exists(
                    conn,
                    tutor_id,
                    tutor_name=str(payload.get("tutorName") or "Преподаватель Вектор"),
                    subject=str(payload.get("subjectName") or payload.get("subject") or "Подготовка"),
                    city=payload.get("city") or (u_row.get("city") if u_row else None),
                    timezone_str=payload.get("timezone"),
                    base_rate_rub=int(payload.get("tutorPrice") or offer_price or 1200),
                )
                tutor_name = str(tutor_row["full_name"])
                city = str(payload.get("city") or tutor_row["city"] or "Якутск").strip()[:48] or "Якутск"
                tz = _normalize_tz(payload.get("timezone") or tutor_row["timezone"])
                subj = str(payload.get("subjectName") or payload.get("subject") or tutor_row["subject"] or "Подготовка").strip()[:64]
                exam = str(payload.get("exam") or "ЕГЭ").strip()[:32]
                fmt = str(payload.get("format") or "Онлайн").strip()[:32]
                day_label = str(payload.get("dayLabel") or raw_date).strip()[:32]
                note = str(payload.get("note") or "").strip()[:500]
                tutor_price = int(payload.get("tutorPrice") or tutor_row["base_rate_rub"] or offer_price)
                tariff_id = str(payload.get("tariffId") or w.get("plan_id") or "trial5k")
                if tariff_id not in ("free", "trial5k", "month10k"):
                    tariff_id = "trial5k"
                dow = _normalize_dow(payload.get("dow"), raw_date)

                raw_tm = str(payload.get("telemostUrl") or "").strip()
                if raw_tm:
                    telemost_url = validate_telemost_url(raw_tm)
                else:
                    existing_tm = conn.execute(
                        """
                        SELECT telemost_url FROM oltp.lesson_requests
                        WHERE student_user_id = %s AND telemost_url <> ''
                        ORDER BY updated_at DESC, id DESC
                        LIMIT 1
                        """,
                        (uid,),
                    ).fetchone()
                    telemost_url = (
                        str(existing_tm["telemost_url"])
                        if existing_tm and str(existing_tm.get("telemost_url") or "").strip()
                        else generate_telemost_url()
                    )

                reserved = offer_price if offer_price > 0 else 0
                if reserved > 0:
                    new_bal = cur_bal - reserved
                    conn.execute(
                        "UPDATE oltp.wallets SET balance_rub = %s, updated_at = NOW() WHERE user_id = %s",
                        (new_bal, uid),
                    )
                    conn.execute(
                        """
                        INSERT INTO oltp.wallet_ledger (
                            user_id, kind, amount_rub, balance_after_rub, fee_rub, method, ref_type, ref_id, note
                        ) VALUES (%s, 'escrow_freeze', %s, %s, 0, 'escrow', 'booking', %s, %s)
                        """,
                        (uid, -reserved, new_bal, bid, f"Заморозка по заявке к {tutor_name}"),
                    )

                conn.execute(
                    """
                    INSERT INTO oltp.lesson_requests (
                        id, tutor_id, student_user_id, student_name, subject, city, timezone,
                        slot_date, hour_slot, tariff_id, offer_price_rub, status, messenger_channel,
                        exam, format, note, telemost_url, dows, day_label, tutor_price_rub,
                        first_lesson_guarantee, reserved_rub
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'offered', 'whatsapp', %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        bid,
                        tutor_id,
                        uid,
                        student_name,
                        subj,
                        city,
                        tz,
                        raw_date,
                        hour_slot,
                        tariff_id,
                        offer_price,
                        exam,
                        fmt,
                        note,
                        telemost_url,
                        Jsonb([dow]),
                        day_label,
                        tutor_price,
                        bool(payload.get("firstLessonGuarantee", True)),
                        reserved,
                    ),
                )
                if reserved > 0:
                    fee, payout = calc_fee_split(reserved)
                    conn.execute(
                        """
                        INSERT INTO oltp.escrow_holds (
                            id, request_id, tutor_id, student_user_id, gross_rub,
                            platform_fee_rub, tutor_payout_rub, status
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, 'frozen')
                        """,
                        (f"esc-{bid}", bid, tutor_id, uid, reserved, fee, payout),
                    )
                self._insert_outbox(
                    conn,
                    topic="vektor.market.bids.v1",
                    partition_key=bid,
                    event_type="market.bid.created",
                    user_id=uid,
                    role="student",
                    view="market",
                    payload={"bookingId": bid, "tutorId": tutor_id, "offerPrice": offer_price, "reserved": reserved},
                )
                row = self._pg_fetch_booking_row(conn, bid)
                return {"booking": self._pg_booking_row_to_dict(row), "wallet": self._pg_wallet_snapshot(conn, uid)}

    def _pg_load_authorized_booking(
        self,
        conn: psycopg.Connection[Any],
        booking_id: str,
        *,
        actor_user_id: int,
        actor_role: str,
    ) -> tuple[dict[str, Any], bool, bool]:
        bid = str(booking_id or "").strip()
        row = conn.execute(
            """
            SELECT lr.*, t.user_id AS tutor_owner_uid, COALESCE(t.full_name, '') AS tutor_name
            FROM oltp.lesson_requests lr
            LEFT JOIN oltp.tutors t ON t.id = lr.tutor_id
            WHERE lr.id = %s
            FOR UPDATE OF lr
            """,
            (bid,),
        ).fetchone()
        if not row:
            raise StorageError("not_found", "Заявка не найдена.", 404)
        uid = int(actor_user_id)
        is_admin = (actor_role or "").strip().lower() == "admin"
        is_student = row.get("student_user_id") is not None and int(row["student_user_id"]) == uid
        is_tutor = row.get("tutor_owner_uid") is not None and int(row["tutor_owner_uid"]) == uid
        if not (is_admin or is_student or is_tutor):
            raise StorageError("forbidden", "Нет доступа к этой заявке.", 403)
        return row, is_student, is_tutor

    def _pg_credit_tutor_wallet_for_capture(
        self,
        conn: psycopg.Connection[Any],
        *,
        tutor_id: str,
        booking_id: str,
        payout_rub: int,
    ) -> None:
        if int(payout_rub or 0) <= 0:
            return
        trow = conn.execute(
            "SELECT user_id FROM oltp.tutors WHERE id = %s",
            (str(tutor_id),),
        ).fetchone()
        tutor_uid = int(trow["user_id"]) if (trow and trow.get("user_id") is not None) else None
        if tutor_uid is None:
            return
        amt = int(payout_rub)
        conn.execute(
            """
            INSERT INTO oltp.wallets (user_id, balance_rub, initial_paid, plan_id, saved_cards)
            VALUES (%s, 0, FALSE, 'trial5k', '[]'::jsonb)
            ON CONFLICT (user_id) DO NOTHING
            """,
            (tutor_uid,),
        )
        w = conn.execute(
            "SELECT balance_rub FROM oltp.wallets WHERE user_id = %s FOR UPDATE",
            (tutor_uid,),
        ).fetchone()
        new_bal = (int(w["balance_rub"]) if w else 0) + amt
        conn.execute(
            "UPDATE oltp.wallets SET balance_rub = %s, updated_at = NOW() WHERE user_id = %s",
            (new_bal, tutor_uid),
        )
        conn.execute(
            """
            INSERT INTO oltp.wallet_ledger (
                user_id, kind, amount_rub, balance_after_rub, fee_rub, method, ref_type, ref_id, note
            ) VALUES (%s, 'lesson_earning', %s, %s, 0, 'escrow', 'booking', %s, %s)
            """,
            (tutor_uid, amt, new_bal, str(booking_id), f"Начисление за урок {booking_id} (+{amt} ₽)"),
        )

    def _pg_upsert_escrow(
        self,
        conn: psycopg.Connection[Any],
        *,
        booking_id: str,
        tutor_id: str,
        student_uid: int | None,
        gross_rub: int,
        status: str,
    ) -> None:
        if gross_rub <= 0:
            return
        fee, payout = calc_fee_split(gross_rub)
        existing = conn.execute(
            "SELECT id, status FROM oltp.escrow_holds WHERE request_id = %s LIMIT 1 FOR UPDATE",
            (booking_id,),
        ).fetchone()
        prev_status = str(existing.get("status") or "").lower() if existing else ""
        settled_expr = "NOW()" if status in ("captured", "refunded") else "NULL"
        if existing:
            conn.execute(
                f"""
                UPDATE oltp.escrow_holds
                SET gross_rub = %s,
                    platform_fee_rub = %s,
                    tutor_payout_rub = %s,
                    status = %s,
                    settled_at = {settled_expr}
                WHERE id = %s
                """,
                (gross_rub, fee, payout, status, existing["id"]),
            )
        else:
            conn.execute(
                f"""
                INSERT INTO oltp.escrow_holds (
                    id, request_id, tutor_id, student_user_id, gross_rub,
                    platform_fee_rub, tutor_payout_rub, status, settled_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, {settled_expr})
                """,
                (f"esc-{booking_id}", booking_id, tutor_id, student_uid, gross_rub, fee, payout, status),
            )
        if status == "captured" and prev_status != "captured":
            self._pg_credit_tutor_wallet_for_capture(
                conn,
                tutor_id=tutor_id,
                booking_id=booking_id,
                payout_rub=payout,
            )

    def transition_booking(
        self,
        booking_id: str,
        *,
        actor_user_id: int,
        actor_role: str,
        action: str,
        counter_price_rub: int | None = None,
        allow_student_demo_accept: bool = True,
    ) -> dict[str, Any]:
        act = (action or "").strip().lower()
        if act not in ("accept", "counter", "cancel", "decline", "complete"):
            raise StorageError("invalid_action", "Недопустимое действие над заявкой.", 400)
        with self._pool.connection() as conn:
            with conn.transaction():
                row, is_student, is_tutor = self._pg_load_authorized_booking(
                    conn, booking_id, actor_user_id=actor_user_id, actor_role=actor_role
                )
                bid = str(row["id"])
                is_admin = (actor_role or "").strip().lower() == "admin"
                cur_raw = str(row.get("status") or "offered")
                cur_norm = _PG_TO_MKT_STATUS.get(cur_raw, cur_raw)
                if cur_norm in ("cancelled", "declined", "refunded", "completed"):
                    raise StorageError("invalid_transition", f"Заявка уже в финальном статусе ({cur_norm}).", 409)
                tutor_owned = row.get("tutor_owner_uid") is not None
                if act in ("counter", "decline") and tutor_owned and not (is_tutor or is_admin):
                    raise StorageError("forbidden", "Только преподаватель может изменить или отклонить ставку.", 403)
                if act == "accept" and cur_norm == "pending" and (tutor_owned or not allow_student_demo_accept) and not (is_tutor or is_admin):
                    raise StorageError("forbidden", "Подтвердить новую ставку должен преподаватель.", 403)

                student_uid = int(row["student_user_id"]) if row.get("student_user_id") is not None else None
                cur_reserved = int(row.get("reserved_rub") or 0)
                tutor_id = str(row["tutor_id"])

                if act == "counter":
                    if cur_norm not in ("pending", "countered"):
                        raise StorageError("invalid_transition", "Нельзя предложить контр-цену для текущей заявки.", 409)
                    cp = int(counter_price_rub or 0)
                    if cp <= 0 or cp > 99999:
                        raise StorageError("invalid_price", "Укажите корректную контр-цену от 1 до 99 999 ₽.", 400)
                    conn.execute(
                        "UPDATE oltp.lesson_requests SET status = 'countered', counter_price_rub = %s, updated_at = NOW() WHERE id = %s",
                        (cp, bid),
                    )
                    self._insert_outbox(
                        conn,
                        topic="vektor.market.bids.v1",
                        partition_key=bid,
                        event_type="market.bid.countered",
                        user_id=int(actor_user_id),
                        role="tutor" if is_tutor else "student",
                        view="cabinet",
                        payload={"bookingId": bid, "counterPrice": cp},
                    )

                elif act == "accept":
                    if cur_norm not in ("pending", "countered"):
                        raise StorageError("invalid_transition", "Заявка уже подтверждена.", 409)
                    eff_price = int(counter_price_rub or row.get("counter_price_rub") or row.get("offer_price_rub") or 0)
                    new_reserved = cur_reserved
                    if student_uid is not None and eff_price >= 0:
                        delta = eff_price - cur_reserved
                        bal = self._pg_lock_wallet_balance(conn, student_uid)
                        if delta > 0:
                            if bal < delta:
                                raise StorageError(
                                    "insufficient_balance",
                                    f"Недостаточно средств для доплаты ({delta} ₽).",
                                    402,
                                )
                            new_bal = bal - delta
                            conn.execute(
                                "UPDATE oltp.wallets SET balance_rub = %s, updated_at = NOW() WHERE user_id = %s",
                                (new_bal, student_uid),
                            )
                            conn.execute(
                                """
                                INSERT INTO oltp.wallet_ledger (
                                    user_id, kind, amount_rub, balance_after_rub, fee_rub, method, ref_type, ref_id, note
                                ) VALUES (%s, 'escrow_freeze', %s, %s, 0, 'escrow', 'booking', %s, %s)
                                """,
                                (student_uid, -delta, new_bal, bid, f"Корректировка резерва по {bid}"),
                            )
                        elif delta < 0:
                            refund = -delta
                            new_bal = bal + refund
                            conn.execute(
                                "UPDATE oltp.wallets SET balance_rub = %s, updated_at = NOW() WHERE user_id = %s",
                                (new_bal, student_uid),
                            )
                            conn.execute(
                                """
                                INSERT INTO oltp.wallet_ledger (
                                    user_id, kind, amount_rub, balance_after_rub, fee_rub, method, ref_type, ref_id, note
                                ) VALUES (%s, 'escrow_refund', %s, %s, 0, 'escrow', 'booking', %s, %s)
                                """,
                                (student_uid, refund, new_bal, bid, f"Частичный возврат резерва по {bid}"),
                            )
                        new_reserved = eff_price

                    if eff_price > 0:
                        self._pg_upsert_escrow(
                            conn, booking_id=bid, tutor_id=tutor_id, student_uid=student_uid, gross_rub=eff_price, status="frozen"
                        )
                    conn.execute(
                        """
                        UPDATE oltp.lesson_requests
                        SET status = 'accepted',
                            counter_price_rub = COALESCE(%s, counter_price_rub),
                            final_price_rub = %s,
                            reserved_rub = %s,
                            updated_at = NOW()
                        WHERE id = %s
                        """,
                        (eff_price if counter_price_rub else None, eff_price if eff_price > 0 else None, new_reserved, bid),
                    )
                    self._insert_outbox(
                        conn,
                        topic="vektor.market.bids.v1",
                        partition_key=bid,
                        event_type="market.bid.accepted",
                        user_id=int(actor_user_id),
                        role="tutor" if is_tutor else "student",
                        view="cabinet",
                        payload={"bookingId": bid, "finalPriceRub": eff_price},
                    )

                elif act in ("cancel", "decline"):
                    if student_uid is not None and cur_reserved > 0:
                        cur_bal = self._pg_lock_wallet_balance(conn, student_uid)
                        new_bal = cur_bal + cur_reserved
                        conn.execute(
                            "UPDATE oltp.wallets SET balance_rub = %s, updated_at = NOW() WHERE user_id = %s",
                            (new_bal, student_uid),
                        )
                        conn.execute(
                            """
                            INSERT INTO oltp.wallet_ledger (
                                user_id, kind, amount_rub, balance_after_rub, fee_rub, method, ref_type, ref_id, note
                            ) VALUES (%s, 'escrow_refund', %s, %s, 0, 'escrow', 'booking', %s, %s)
                            """,
                            (student_uid, cur_reserved, new_bal, bid, f"Возврат при отмене заявки {bid}"),
                        )
                    conn.execute(
                        "UPDATE oltp.escrow_holds SET status = 'refunded', settled_at = NOW() WHERE request_id = %s",
                        (bid,),
                    )
                    next_status = "declined" if act == "decline" else "cancelled"
                    conn.execute(
                        "UPDATE oltp.lesson_requests SET status = %s, reserved_rub = 0, updated_at = NOW() WHERE id = %s",
                        (next_status, bid),
                    )
                    self._insert_outbox(
                        conn,
                        topic="vektor.payments.ledger.v1",
                        partition_key=bid,
                        event_type=f"market.bid.{next_status}",
                        user_id=int(actor_user_id),
                        role="tutor" if is_tutor else "student",
                        view="market",
                        payload={"bookingId": bid, "refundedRub": cur_reserved},
                    )

                elif act == "complete":
                    if cur_norm != "accepted":
                        raise StorageError("invalid_transition", "Завершить можно только подтверждённое занятие.", 409)
                    eff_price = int(row.get("final_price_rub") or row.get("counter_price_rub") or row.get("offer_price_rub") or 0)
                    if eff_price > 0:
                        self._pg_upsert_escrow(
                            conn, booking_id=bid, tutor_id=tutor_id, student_uid=student_uid, gross_rub=eff_price, status="captured"
                        )
                        if student_uid is not None and cur_reserved > 0:
                            fee, _ = calc_fee_split(eff_price)
                            cur_bal = self._pg_lock_wallet_balance(conn, student_uid)
                            conn.execute(
                                """
                                INSERT INTO oltp.wallet_ledger (
                                    user_id, kind, amount_rub, balance_after_rub, fee_rub, method, ref_type, ref_id, note
                                ) VALUES (%s, 'escrow_capture', 0, %s, %s, 'escrow', 'booking', %s, %s)
                                """,
                                (student_uid, cur_bal, fee, bid, f"Урок проведён: списано {eff_price} ₽"),
                            )
                    conn.execute(
                        """
                        UPDATE oltp.lesson_requests
                        SET status = 'completed',
                            final_price_rub = COALESCE(final_price_rub, %s),
                            reserved_rub = 0,
                            updated_at = NOW()
                        WHERE id = %s
                        """,
                        (eff_price if eff_price > 0 else None, bid),
                    )
                    self._insert_outbox(
                        conn,
                        topic="vektor.payments.ledger.v1",
                        partition_key=bid,
                        event_type="market.lesson.completed",
                        user_id=int(actor_user_id),
                        role="tutor" if is_tutor else "student",
                        view="study",
                        payload={"bookingId": bid, "grossRub": eff_price},
                    )

                updated = self._pg_fetch_booking_row(conn, bid)
                wallet_uid = student_uid if student_uid is not None else int(actor_user_id)
                return {"booking": self._pg_booking_row_to_dict(updated), "wallet": self._pg_wallet_snapshot(conn, wallet_uid)}

    def update_booking_schedule(
        self,
        booking_id: str,
        *,
        actor_user_id: int,
        actor_role: str,
        schedule_plan: dict[str, Any],
    ) -> dict[str, Any]:
        clean_plan = validate_schedule_plan(schedule_plan)
        assert clean_plan is not None
        with self._pool.connection() as conn:
            with conn.transaction():
                row, is_student, is_tutor = self._pg_load_authorized_booking(
                    conn, booking_id, actor_user_id=actor_user_id, actor_role=actor_role
                )
                cur_norm = _PG_TO_MKT_STATUS.get(str(row.get("status") or "offered"), "pending")
                if cur_norm in ("cancelled", "declined", "refunded"):
                    raise StorageError("invalid_transition", "Нельзя изменить график отменённой заявки.", 409)
                bid = str(row["id"])
                dows = clean_plan["dows"]
                hour = clean_plan["hour"]
                day_label = format_days_short(dows)
                conn.execute(
                    """
                    UPDATE oltp.lesson_requests
                    SET schedule_plan = %s, dows = %s, hour_slot = %s, day_label = %s, updated_at = NOW()
                    WHERE id = %s
                    """,
                    (Jsonb(clean_plan), Jsonb(dows), hour, day_label, bid),
                )
                self._insert_outbox(
                    conn,
                    topic="vektor.market.bids.v1",
                    partition_key=bid,
                    event_type="market.schedule.updated",
                    user_id=int(actor_user_id),
                    role="tutor" if is_tutor else "student",
                    view="study",
                    payload={"bookingId": bid, "schedulePlan": clean_plan},
                )
                updated = self._pg_fetch_booking_row(conn, bid)
                return self._pg_booking_row_to_dict(updated)

    def update_booking_telemost(
        self,
        booking_id: str,
        *,
        actor_user_id: int,
        actor_role: str,
        telemost_url: str,
    ) -> dict[str, Any]:
        clean_url = validate_telemost_url(telemost_url)
        with self._pool.connection() as conn:
            with conn.transaction():
                row, is_student, _ = self._pg_load_authorized_booking(
                    conn, booking_id, actor_user_id=actor_user_id, actor_role=actor_role
                )
                bid = str(row["id"])
                stu_id = row.get("student_user_id")
                if is_student and clean_url and stu_id is not None:
                    conn.execute(
                        "UPDATE oltp.lesson_requests SET telemost_url = %s, updated_at = NOW() WHERE student_user_id = %s OR id = %s",
                        (clean_url, int(stu_id), bid),
                    )
                else:
                    conn.execute(
                        "UPDATE oltp.lesson_requests SET telemost_url = %s, updated_at = NOW() WHERE id = %s",
                        (clean_url, bid),
                    )
                updated = self._pg_fetch_booking_row(conn, bid)
                return self._pg_booking_row_to_dict(updated)
