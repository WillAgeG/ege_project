"""Фоновые операции маркетплейса: авто-закрытие эскроу, истечение заявок и напоминания (PostgreSQL 17)."""

from __future__ import annotations

from typing import Any

from databases.common import calc_fee_split, calc_sbp_fee

from .marketplace_bookings import _PG_TO_MKT_STATUS


class PgMarketplaceSchedulerMixin:
    """Методы планировщика для заявок, эскроу и лога отправленных напоминаний."""

    def list_scheduler_bookings(
        self,
        *,
        statuses: tuple[str, ...] = ("pending", "countered", "accepted"),
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        norm: list[str] = []
        for s in statuses:
            val = str(s or "").strip().lower()
            if val == "pending":
                norm.extend(("offered", "pending"))
            elif val:
                norm.append(val)
        unique_statuses = list(dict.fromkeys(norm))
        if not unique_statuses:
            return []
        lim = max(1, min(int(limit or 500), 2000))
        with self._pool.connection() as conn:
            rows = conn.execute(
                """
                SELECT lr.*,
                       COALESCE(t.full_name, '') AS tutor_name,
                       COALESCE(eh.status, 'none') AS escrow_status,
                       EXISTS (
                           SELECT 1 FROM oltp.lesson_disputes d
                           WHERE d.booking_id = lr.id AND d.status IN ('open', 'refunded')
                       ) AS has_blocking_dispute
                FROM oltp.lesson_requests lr
                LEFT JOIN oltp.tutors t ON t.id = lr.tutor_id
                LEFT JOIN LATERAL (
                    SELECT status FROM oltp.escrow_holds WHERE request_id = lr.id ORDER BY created_at DESC LIMIT 1
                ) eh ON TRUE
                WHERE lr.status = ANY(%s)
                ORDER BY lr.slot_date ASC, lr.hour_slot ASC, lr.created_at ASC
                LIMIT %s
                """,
                (unique_statuses, lim),
            ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            item = self._pg_booking_row_to_dict(r)
            item["hasBlockingDispute"] = bool(r.get("has_blocking_dispute"))
            out.append(item)
        return out

    def auto_capture_booking(
        self,
        booking_id: str,
        *,
        reason: str = "slot_finished",
    ) -> dict[str, Any] | None:
        bid = str(booking_id or "").strip()
        if not bid:
            return None
        with self._pool.connection() as conn:
            with conn.transaction():
                row = conn.execute(
                    "SELECT * FROM oltp.lesson_requests WHERE id = %s FOR UPDATE",
                    (bid,),
                ).fetchone()
                if not row:
                    return None
                cur_norm = _PG_TO_MKT_STATUS.get(str(row.get("status") or ""), str(row.get("status") or ""))
                if cur_norm != "accepted":
                    return None
                dispute_row = conn.execute(
                    """
                    SELECT 1 FROM oltp.lesson_disputes
                    WHERE booking_id = %s AND status IN ('open', 'refunded')
                    LIMIT 1
                    """,
                    (bid,),
                ).fetchone()
                if dispute_row:
                    return None
                esc_row = conn.execute(
                    "SELECT status FROM oltp.escrow_holds WHERE request_id = %s ORDER BY created_at DESC LIMIT 1 FOR UPDATE",
                    (bid,),
                ).fetchone()
                if not esc_row or str(esc_row.get("status") or "") != "frozen":
                    return None

                eff_price = int(row.get("final_price_rub") or row.get("counter_price_rub") or row.get("offer_price_rub") or 0)
                student_uid = int(row["student_user_id"]) if row.get("student_user_id") is not None else None
                tutor_id = str(row["tutor_id"])
                cur_reserved = int(row.get("reserved_rub") or 0)
                fee, payout = calc_fee_split(eff_price)
                sbp_fee = calc_sbp_fee(eff_price)

                if eff_price > 0:
                    self._pg_upsert_escrow(
                        conn, booking_id=bid, tutor_id=tutor_id, student_uid=student_uid, gross_rub=eff_price, status="captured"
                    )
                    if student_uid is not None and cur_reserved > 0:
                        cur_bal = self._pg_lock_wallet_balance(conn, student_uid)
                        conn.execute(
                            """
                            INSERT INTO oltp.wallet_ledger (
                                user_id, kind, amount_rub, balance_after_rub, fee_rub, method, ref_type, ref_id, note
                            ) VALUES (%s, 'escrow_capture', 0, %s, %s, 'escrow', 'booking', %s, %s)
                            """,
                            (student_uid, cur_bal, fee, bid, f"Автозавершение урока {bid}: списано {eff_price} ₽"),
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
                    event_type="payments.escrow.auto_captured",
                    user_id=student_uid,
                    role="system",
                    view="backend",
                    payload={
                        "bookingId": bid,
                        "tutorId": tutor_id,
                        "grossRub": eff_price,
                        "feeRub": fee,
                        "sbpFeeRub": sbp_fee,
                        "payoutRub": payout,
                        "reason": reason,
                    },
                )
                updated = self._pg_fetch_booking_row(conn, bid)
                return {
                    "booking": self._pg_booking_row_to_dict(updated),
                    "grossRub": eff_price,
                    "feeRub": fee,
                    "sbpFeeRub": sbp_fee,
                    "payoutRub": payout,
                    "reason": reason,
                }

    def auto_expire_pending_booking(
        self,
        booking_id: str,
        *,
        reason: str = "expired",
    ) -> dict[str, Any] | None:
        bid = str(booking_id or "").strip()
        if not bid:
            return None
        with self._pool.connection() as conn:
            with conn.transaction():
                row = conn.execute(
                    "SELECT * FROM oltp.lesson_requests WHERE id = %s FOR UPDATE",
                    (bid,),
                ).fetchone()
                if not row:
                    return None
                cur_norm = _PG_TO_MKT_STATUS.get(str(row.get("status") or ""), str(row.get("status") or ""))
                if cur_norm not in ("pending", "countered"):
                    return None
                student_uid = int(row["student_user_id"]) if row.get("student_user_id") is not None else None
                cur_reserved = int(row.get("reserved_rub") or 0)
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
                        (student_uid, cur_reserved, new_bal, bid, f"Автоотмена просроченной заявки {bid}"),
                    )
                conn.execute(
                    "UPDATE oltp.escrow_holds SET status = 'refunded', settled_at = NOW() WHERE request_id = %s",
                    (bid,),
                )
                conn.execute(
                    "UPDATE oltp.lesson_requests SET status = 'cancelled', reserved_rub = 0, updated_at = NOW() WHERE id = %s",
                    (bid,),
                )
                self._insert_outbox(
                    conn,
                    topic="vektor.payments.ledger.v1",
                    partition_key=bid,
                    event_type="market.bid.auto_expired",
                    user_id=student_uid,
                    role="system",
                    view="backend",
                    payload={"bookingId": bid, "refundedRub": cur_reserved, "reason": reason},
                )
                updated = self._pg_fetch_booking_row(conn, bid)
                return {
                    "booking": self._pg_booking_row_to_dict(updated),
                    "refundedRub": cur_reserved,
                    "reason": reason,
                }

    def has_lesson_reminder_sent(self, booking_id: str, kind: str, recipient_role: str) -> bool:
        bid = str(booking_id or "").strip()
        k = "24h" if str(kind or "").strip() == "24h" else "1h"
        role_norm = "tutor" if str(recipient_role or "").strip() == "tutor" else "student"
        if not bid:
            return False
        with self._pool.connection() as conn:
            row = conn.execute(
                """
                SELECT 1 FROM oltp.lesson_reminders_sent
                WHERE booking_id = %s AND kind = %s AND recipient_role = %s
                LIMIT 1
                """,
                (bid, k, role_norm),
            ).fetchone()
        return row is not None

    def mark_lesson_reminder_sent(
        self,
        booking_id: str,
        kind: str,
        recipient_role: str,
        chat_id: str = "",
    ) -> bool:
        bid = str(booking_id or "").strip()
        k = "24h" if str(kind or "").strip() == "24h" else "1h"
        role_norm = "tutor" if str(recipient_role or "").strip() == "tutor" else "student"
        if not bid:
            return False
        with self._pool.connection() as conn:
            with conn.transaction():
                row = conn.execute(
                    """
                    INSERT INTO oltp.lesson_reminders_sent (booking_id, kind, recipient_role, chat_id)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (booking_id, kind, recipient_role) DO NOTHING
                    RETURNING booking_id
                    """,
                    (bid, k, role_norm, str(chat_id or "")),
                ).fetchone()
        return row is not None
