"""Лиды учеников, контакты преподавателей, направления, отзывы и споры (PostgreSQL 17)."""

from __future__ import annotations

import secrets
from typing import Any

from backend import fast_json as json

import psycopg
from psycopg.types.json import Jsonb

from databases.common import (
    StorageError,
    clean_direction_label,
    normalize_direction_payload,
    normalize_dispute_payload,
    normalize_review_payload,
)

from .marketplace_bookings import _PG_TO_MKT_STATUS
from .schema import _iso_utc


class PgMarketplaceCommunityMixin:
    """Доска заявок учеников, контакты, направления маркета, отзывы и споры."""

    @staticmethod
    def _pg_lead_to_dict(r: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": str(r["id"]),
            "studentUserId": int(r["student_user_id"]) if r.get("student_user_id") is not None else None,
            "studentName": str(r["student_name"]),
            "subjects": r.get("subjects") if isinstance(r.get("subjects"), list) else ["bio"],
            "exam": str(r["exam"]),
            "format": str(r["format"]),
            "targetPrice": int(r["target_price_rub"]),
            "whatsapp": str(r.get("whatsapp") or ""),
            "whatsappCountry": str(r.get("whatsapp_country") or "RU"),
            "comment": str(r.get("comment") or ""),
            "status": str(r["status"]),
            "createdAt": _iso_utc(r.get("created_at")),
            "updatedAt": _iso_utc(r.get("updated_at")),
        }

    def list_student_leads(
        self,
        *,
        subject: str | None = None,
        student_user_id: int | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        lim = max(1, min(int(limit or 100), 300))
        clauses = ["status <> 'closed'"]
        params: list[Any] = []
        if student_user_id is not None:
            clauses.append("student_user_id = %s")
            params.append(int(student_user_id))
        if subject and subject.strip().lower() not in ("", "all"):
            clauses.append("LOWER(subjects::text) LIKE %s")
            params.append(f"%{subject.strip().lower()}%")
        where = "WHERE " + " AND ".join(clauses)
        with self._pool.connection() as conn:
            rows = conn.execute(
                f"SELECT * FROM oltp.student_leads {where} ORDER BY created_at DESC, id DESC LIMIT %s",
                (*params, lim),
            ).fetchall()
        return [self._pg_lead_to_dict(r) for r in rows]

    def create_student_lead(
        self,
        student_user_id: int | None,
        payload: dict[str, Any],
        *,
        lead_id: str | None = None,
    ) -> dict[str, Any]:
        raw_subjs = payload.get("subjects")
        subjects = [str(s).strip()[:32] for s in raw_subjs if str(s).strip()][:8] if isinstance(raw_subjs, list) else []
        if not subjects:
            subjects = ["chem"]
        target_price = max(0, min(99999, int(payload.get("targetPrice") if payload.get("targetPrice") is not None else 1000)))
        lid = str(lead_id or f"lead-{secrets.token_hex(6)}").strip()[:64]
        with self._pool.connection() as conn:
            with conn.transaction():
                student_name = str(payload.get("studentName") or "").strip()[:64]
                if not student_name and student_user_id is not None:
                    u_row = conn.execute(
                        "SELECT display_name, username FROM oltp.users WHERE id = %s",
                        (int(student_user_id),),
                    ).fetchone()
                    if u_row:
                        student_name = str(u_row.get("display_name") or u_row["username"] or "")
                if not student_name:
                    student_name = "Ученик"
                row = conn.execute(
                    """
                    INSERT INTO oltp.student_leads (
                        id, student_user_id, student_name, subjects, exam, format,
                        target_price_rub, whatsapp, whatsapp_country, comment, status
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'open')
                    RETURNING *
                    """,
                    (
                        lid,
                        int(student_user_id) if student_user_id is not None else None,
                        student_name,
                        Jsonb(subjects),
                        str(payload.get("exam") or "ЕГЭ").strip()[:32],
                        str(payload.get("format") or "Онлайн").strip()[:32],
                        target_price,
                        str(payload.get("whatsapp") or "").strip()[:32],
                        str(payload.get("whatsappCountry") or "RU").strip().upper()[:12] or "RU",
                        str(payload.get("comment") or "").strip()[:500],
                    ),
                ).fetchone()
                self._insert_outbox(
                    conn,
                    topic="vektor.market.bids.v1",
                    partition_key=lid,
                    event_type="market.lead.created",
                    user_id=int(student_user_id) if student_user_id is not None else None,
                    role="student",
                    view="market",
                    payload={"leadId": lid, "subjects": subjects, "targetPrice": target_price},
                )
                return self._pg_lead_to_dict(row)

    def close_student_lead(
        self,
        lead_id: str,
        *,
        actor_user_id: int,
        actor_role: str = "student",
    ) -> dict[str, Any]:
        lid = str(lead_id or "").strip()
        with self._pool.connection() as conn:
            with conn.transaction():
                row = conn.execute("SELECT * FROM oltp.student_leads WHERE id = %s FOR UPDATE", (lid,)).fetchone()
                if not row:
                    raise StorageError("not_found", "Запрос не найден.", 404)
                is_admin = (actor_role or "").strip().lower() == "admin"
                is_owner = row.get("student_user_id") is not None and int(row["student_user_id"]) == int(actor_user_id)
                if not (is_admin or is_owner):
                    raise StorageError("forbidden", "Нет прав на закрытие этого запроса.", 403)
                updated = conn.execute(
                    "UPDATE oltp.student_leads SET status = 'closed', updated_at = NOW() WHERE id = %s RETURNING *",
                    (lid,),
                ).fetchone()
                return self._pg_lead_to_dict(updated)

    def list_tutor_contacts(self, user_id: int) -> dict[str, dict[str, str]]:
        uid = int(user_id)
        with self._pool.connection() as conn:
            rows = conn.execute(
                "SELECT tutor_id, whatsapp, telegram, max_handle FROM oltp.tutor_contact_overrides WHERE user_id = %s",
                (uid,),
            ).fetchall()
        return {
            str(r["tutor_id"]): {
                "whatsapp": str(r.get("whatsapp") or ""),
                "telegram": str(r.get("telegram") or ""),
                "maxHandle": str(r.get("max_handle") or ""),
            }
            for r in rows
        }

    def upsert_tutor_contact(
        self,
        user_id: int,
        tutor_id: str,
        *,
        whatsapp: str | None = None,
        telegram: str | None = None,
        max_handle: str | None = None,
    ) -> dict[str, str]:
        uid = int(user_id)
        tid = str(tutor_id or "").strip()[:64]
        if not tid:
            raise StorageError("invalid_tutor", "Не указан tutorId.", 400)
        with self._pool.connection() as conn:
            with conn.transaction():
                prev = conn.execute(
                    "SELECT whatsapp, telegram, max_handle FROM oltp.tutor_contact_overrides WHERE user_id = %s AND tutor_id = %s FOR UPDATE",
                    (uid, tid),
                ).fetchone()
                next_wa = str(whatsapp).strip()[:32] if whatsapp is not None else (str(prev["whatsapp"]) if prev else "")
                next_tg = str(telegram).strip()[:64] if telegram is not None else (str(prev["telegram"]) if prev else "")
                next_max = str(max_handle).strip()[:64] if max_handle is not None else (str(prev["max_handle"]) if prev else "")
                conn.execute(
                    """
                    INSERT INTO oltp.tutor_contact_overrides (user_id, tutor_id, whatsapp, telegram, max_handle)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (user_id, tutor_id) DO UPDATE SET
                        whatsapp = EXCLUDED.whatsapp,
                        telegram = EXCLUDED.telegram,
                        max_handle = EXCLUDED.max_handle,
                        updated_at = NOW()
                    """,
                    (uid, tid, next_wa, next_tg, next_max),
                )
                return {"whatsapp": next_wa, "telegram": next_tg, "maxHandle": next_max}

    @staticmethod
    def _direction_row_to_dict(row: dict[str, Any]) -> dict[str, Any]:
        kw_raw = row.get("keywords")
        if isinstance(kw_raw, str):
            try:
                kw_raw = json.loads(kw_raw)
            except Exception:
                kw_raw = []
        keywords = [str(k) for k in (kw_raw or []) if str(k).strip()] if isinstance(kw_raw, list) else []
        return {
            "id": str(row["id"]),
            "name": str(row["name"]),
            "short": str(row["short"]),
            "category": str(row.get("category") or "Добавлено оркестратором"),
            "isExam": bool(row.get("is_exam")),
            "source": str(row.get("source") or "orchestrator"),
            "keywords": keywords,
            "demandCount": int(row.get("demand_count") or 1),
            "tutorCount": int(row.get("tutor_count") or 0),
            "autoAdded": True,
            "addedAt": _iso_utc(row.get("created_at")),
        }

    def list_market_directions(self, *, limit: int = 200) -> list[dict[str, Any]]:
        lim = max(1, min(500, int(limit or 200)))
        with self._pool.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM oltp.market_directions
                ORDER BY demand_count DESC, updated_at DESC, id ASC
                LIMIT %s
                """,
                (lim,),
            ).fetchall()
        return [self._direction_row_to_dict(r) for r in rows]

    def upsert_market_direction(
        self,
        payload: dict[str, Any],
        *,
        direction_id: str | None = None,
    ) -> dict[str, Any]:
        norm = normalize_direction_payload(payload)
        if direction_id:
            norm["id"] = str(direction_id).strip()[:36]
        with self._pool.connection() as conn:
            with conn.transaction():
                existing = conn.execute(
                    """
                    SELECT * FROM oltp.market_directions
                    WHERE id = %s OR LOWER(short) = LOWER(%s) OR LOWER(name) = LOWER(%s)
                    LIMIT 1
                    FOR UPDATE
                    """,
                    (norm["id"], norm["short"], norm["name"]),
                ).fetchone()
                if existing is not None:
                    eid = str(existing["id"])
                    prev_kw = existing.get("keywords") or []
                    if isinstance(prev_kw, str):
                        try:
                            prev_kw = json.loads(prev_kw)
                        except Exception:
                            prev_kw = []
                    merged_kw = list(dict.fromkeys([*(str(k) for k in prev_kw if str(k).strip()), *norm["keywords"]]))[:12]
                    next_demand = int(existing.get("demand_count") or 1) + 1
                    next_tutor_count = max(int(existing.get("tutor_count") or 0), norm["tutor_count"])
                    next_source = "orchestrator" if norm["source"] == "orchestrator" else str(existing.get("source") or "orchestrator")
                    updated = conn.execute(
                        """
                        UPDATE oltp.market_directions
                        SET keywords = %s, demand_count = %s, tutor_count = %s, source = %s, updated_at = NOW()
                        WHERE id = %s
                        RETURNING *
                        """,
                        (Jsonb(merged_kw), next_demand, next_tutor_count, next_source, eid),
                    ).fetchone()
                    return {"direction": self._direction_row_to_dict(updated), "created": False}

                created_row = conn.execute(
                    """
                    INSERT INTO oltp.market_directions (
                        id, name, short, category, is_exam, source, keywords, demand_count, tutor_count
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, 1, %s)
                    RETURNING *
                    """,
                    (
                        norm["id"],
                        norm["name"],
                        norm["short"],
                        norm["category"],
                        norm["is_exam"],
                        norm["source"],
                        Jsonb(norm["keywords"]),
                        norm["tutor_count"],
                    ),
                ).fetchone()
                return {"direction": self._direction_row_to_dict(created_row), "created": True}

    @staticmethod
    def _review_row_to_dict(row: dict[str, Any]) -> dict[str, Any]:
        tags_raw = row.get("tags")
        if isinstance(tags_raw, str):
            try:
                tags_raw = json.loads(tags_raw)
            except Exception:
                tags_raw = []
        tags = [str(t) for t in (tags_raw or []) if str(t).strip()] if isinstance(tags_raw, list) else []
        return {
            "id": str(row["id"]),
            "tutorId": str(row["tutor_id"]),
            "bookingId": row.get("booking_id"),
            "studentUserId": int(row["student_user_id"]) if row.get("student_user_id") is not None else None,
            "studentName": str(row.get("student_name") or "Ученик"),
            "rating": int(row["rating"]),
            "comment": str(row.get("comment") or ""),
            "tags": tags,
            "verifiedLesson": bool(row.get("verified_lesson")),
            "createdAt": _iso_utc(row.get("created_at")),
        }

    def _pg_tutor_review_agg(self, conn: psycopg.Connection[Any], tutor_id: str) -> tuple[float, int]:
        agg = conn.execute(
            "SELECT COUNT(*) AS cnt, AVG(rating) AS avg_r FROM oltp.tutor_reviews WHERE tutor_id = %s",
            (tutor_id,),
        ).fetchone()
        cnt = int(agg["cnt"] or 0) if agg else 0
        if cnt > 0 and agg and agg.get("avg_r") is not None:
            return round(float(agg["avg_r"]), 1), cnt
        t_row = conn.execute("SELECT rating, reviews_count FROM oltp.tutors WHERE id = %s", (tutor_id,)).fetchone()
        if t_row:
            return round(float(t_row["rating"] or 4.9), 1), int(t_row["reviews_count"] or 0)
        return 5.0, 0

    def list_tutor_reviews(self, tutor_id: str, *, limit: int = 50) -> dict[str, Any]:
        tid = clean_direction_label(tutor_id, max_len=64)
        if not tid:
            raise StorageError("invalid_tutor", "Не указан преподаватель.", 400)
        lim = max(1, min(200, int(limit or 50)))
        with self._pool.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM oltp.tutor_reviews
                WHERE tutor_id = %s
                ORDER BY created_at DESC, id DESC
                LIMIT %s
                """,
                (tid, lim),
            ).fetchall()
            rating, cnt = self._pg_tutor_review_agg(conn, tid)
        return {
            "tutorId": tid,
            "rating": rating,
            "reviewsCount": cnt,
            "reviews": [self._review_row_to_dict(r) for r in rows],
        }

    def list_tutor_review_summaries(self) -> dict[str, dict[str, Any]]:
        with self._pool.connection() as conn:
            rows = conn.execute(
                """
                SELECT tutor_id, COUNT(*) AS cnt, ROUND(AVG(rating)::numeric, 1) AS avg_r
                FROM oltp.tutor_reviews
                GROUP BY tutor_id
                """
            ).fetchall()
        return {
            str(r["tutor_id"]): {
                "rating": round(float(r["avg_r"] or 5.0), 1),
                "reviewsCount": int(r["cnt"] or 0),
            }
            for r in rows
            if int(r["cnt"] or 0) > 0
        }

    def create_tutor_review(
        self,
        student_user_id: int | None,
        tutor_id: str,
        payload: dict[str, Any],
        *,
        review_id: str | None = None,
    ) -> dict[str, Any]:
        tid = clean_direction_label(tutor_id, max_len=64)
        if not tid:
            raise StorageError("invalid_tutor", "Не указан преподаватель.", 400)
        norm = normalize_review_payload(payload)
        rid = str(review_id or f"rev-{secrets.token_hex(6)}").strip()[:64]
        uid = int(student_user_id) if student_user_id is not None else None
        bid = norm["booking_id"]

        with self._pool.connection() as conn:
            with conn.transaction():
                if bid:
                    dup = conn.execute("SELECT id FROM oltp.tutor_reviews WHERE booking_id = %s", (bid,)).fetchone()
                    if dup is not None:
                        raise StorageError("review_exists", "Отзыв по этому занятию уже оставлен.", 409)
                    bk = conn.execute("SELECT * FROM oltp.lesson_requests WHERE id = %s", (bid,)).fetchone()
                    if bk is not None:
                        if str(bk["tutor_id"]) != tid:
                            raise StorageError("invalid_booking", "Заявка относится к другому преподавателю.", 400)
                        if uid is not None and bk.get("student_user_id") is not None and int(bk["student_user_id"]) != uid:
                            raise StorageError("forbidden", "Нет прав на оценку чужого занятия.", 403)
                        if not norm["student_name"]:
                            norm["student_name"] = str(bk.get("student_name") or "")
                if not norm["student_name"] and uid is not None:
                    u_row = conn.execute("SELECT display_name, username FROM oltp.users WHERE id = %s", (uid,)).fetchone()
                    if u_row:
                        norm["student_name"] = str(u_row.get("display_name") or u_row["username"] or "Ученик")[:64]
                if not norm["student_name"]:
                    norm["student_name"] = "Ученик"

                row = conn.execute(
                    """
                    INSERT INTO oltp.tutor_reviews (
                        id, tutor_id, booking_id, student_user_id, student_name,
                        rating, comment, tags, verified_lesson
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING *
                    """,
                    (
                        rid,
                        tid,
                        bid,
                        uid,
                        norm["student_name"],
                        norm["rating"],
                        norm["comment"],
                        Jsonb(norm["tags"]),
                        bool(bid),
                    ),
                ).fetchone()
                rating, cnt = self._pg_tutor_review_agg(conn, tid)
                conn.execute(
                    "UPDATE oltp.tutors SET rating = %s, reviews_count = %s, updated_at = NOW() WHERE id = %s",
                    (rating, cnt, tid),
                )
                self._insert_outbox(
                    conn,
                    topic="vektor.market.bids.v1",
                    partition_key=tid,
                    event_type="market.review.created",
                    user_id=uid,
                    role="student",
                    view="market",
                    payload={"reviewId": rid, "tutorId": tid, "bookingId": bid, "rating": norm["rating"], "reviewsCount": cnt},
                )
                return {
                    "review": self._review_row_to_dict(row),
                    "rating": rating,
                    "reviewsCount": cnt,
                }

    @staticmethod
    def _dispute_row_to_dict(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": str(row["id"]),
            "bookingId": str(row["booking_id"]),
            "tutorId": str(row["tutor_id"]),
            "tutorName": str(row.get("tutor_name") or row["tutor_id"]),
            "studentUserId": int(row["student_user_id"]) if row.get("student_user_id") is not None else None,
            "studentName": str(row.get("student_name") or "Ученик"),
            "reason": str(row.get("reason") or "first_lesson_guarantee"),
            "comment": str(row.get("comment") or ""),
            "amountRub": int(row.get("amount_rub") or 0),
            "firstLessonGuarantee": bool(row.get("first_lesson_guarantee")),
            "status": str(row.get("status") or "open"),
            "resolutionNote": str(row.get("resolution_note") or ""),
            "createdAt": _iso_utc(row.get("created_at")),
            "resolvedAt": _iso_utc(row.get("resolved_at")) if row.get("resolved_at") else None,
        }

    def list_disputes(
        self,
        *,
        student_user_id: int | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        lim = max(1, min(500, int(limit or 100)))
        with self._pool.connection() as conn:
            if student_user_id is not None:
                rows = conn.execute(
                    """
                    SELECT * FROM oltp.lesson_disputes
                    WHERE student_user_id = %s
                    ORDER BY CASE WHEN status = 'open' THEN 0 ELSE 1 END, created_at DESC, id DESC
                    LIMIT %s
                    """,
                    (int(student_user_id), lim),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM oltp.lesson_disputes
                    ORDER BY CASE WHEN status = 'open' THEN 0 ELSE 1 END, created_at DESC, id DESC
                    LIMIT %s
                    """,
                    (lim,),
                ).fetchall()
        return [self._dispute_row_to_dict(r) for r in rows]

    def open_dispute(
        self,
        actor_user_id: int,
        booking_id: str,
        payload: dict[str, Any],
        *,
        actor_role: str = "student",
        dispute_id: str | None = None,
    ) -> dict[str, Any]:
        uid = int(actor_user_id)
        bid = clean_direction_label(booking_id, max_len=64)
        if not bid:
            raise StorageError("invalid_booking", "Не указана заявка.", 400)
        norm = normalize_dispute_payload(payload)
        did = str(dispute_id or f"dsp-{secrets.token_hex(6)}").strip()[:64]

        with self._pool.connection() as conn:
            with conn.transaction():
                row = conn.execute(
                    """
                    SELECT lr.*, COALESCE(t.full_name, '') AS tutor_name
                    FROM oltp.lesson_requests lr
                    LEFT JOIN oltp.tutors t ON t.id = lr.tutor_id
                    WHERE lr.id = %s
                    FOR UPDATE OF lr
                    """,
                    (bid,),
                ).fetchone()
                if not row:
                    raise StorageError("not_found", "Заявка не найдена.", 404)
                is_owner = row.get("student_user_id") is not None and int(row["student_user_id"]) == uid
                if not is_owner and actor_role != "admin":
                    raise StorageError("forbidden", "Нет прав на открытие спора по этой заявке.", 403)
                cur_status = _PG_TO_MKT_STATUS.get(str(row["status"]), str(row["status"]))
                if cur_status not in ("accepted", "completed"):
                    raise StorageError("invalid_transition", "Спор можно открыть только по подтверждённому или проведённому занятию.", 409)
                existing = conn.execute("SELECT id FROM oltp.lesson_disputes WHERE booking_id = %s", (bid,)).fetchone()
                if existing is not None:
                    raise StorageError("dispute_exists", "Спор по этому занятию уже открыт.", 409)

                amount = int(row.get("final_price_rub") or row.get("counter_price_rub") or row.get("offer_price_rub") or row.get("reserved_rub") or 0)
                student_uid = int(row["student_user_id"]) if row.get("student_user_id") is not None else uid
                d_row = conn.execute(
                    """
                    INSERT INTO oltp.lesson_disputes (
                        id, booking_id, tutor_id, tutor_name, student_user_id, student_name,
                        reason, comment, amount_rub, first_lesson_guarantee, status, resolution_note
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'open', '')
                    RETURNING *
                    """,
                    (
                        did,
                        bid,
                        str(row["tutor_id"]),
                        str(row.get("tutor_name") or row["tutor_id"]),
                        student_uid,
                        str(row.get("student_name") or "Ученик"),
                        norm["reason"],
                        norm["comment"],
                        amount,
                        bool(row.get("first_lesson_guarantee", True) and norm["first_lesson_guarantee"]),
                    ),
                ).fetchone()
                self._insert_outbox(
                    conn,
                    topic="vektor.payments.ledger.v1",
                    partition_key=did,
                    event_type="market.dispute.opened",
                    user_id=student_uid,
                    role="student",
                    view="study",
                    payload={"disputeId": did, "bookingId": bid, "tutorId": str(row["tutor_id"]), "reason": norm["reason"], "amountRub": amount},
                )
                return {"dispute": self._dispute_row_to_dict(d_row)}

    def resolve_dispute(
        self,
        dispute_id: str,
        action: str,
        *,
        resolution_note: str = "",
    ) -> dict[str, Any]:
        did = clean_direction_label(dispute_id, max_len=64)
        act = str(action or "").strip().lower()
        if act not in ("refund", "reject"):
            raise StorageError("invalid_action", "Допустимые решения: refund или reject.", 400)
        note = clean_direction_label(resolution_note or "", max_len=300)

        with self._pool.connection() as conn:
            with conn.transaction():
                d_row = conn.execute("SELECT * FROM oltp.lesson_disputes WHERE id = %s FOR UPDATE", (did,)).fetchone()
                if not d_row:
                    raise StorageError("not_found", "Спор не найден.", 404)
                if str(d_row["status"]) != "open":
                    raise StorageError("dispute_closed", "Спор уже закрыт.", 409)

                bid = str(d_row["booking_id"])
                amount = max(0, int(d_row.get("amount_rub") or 0))
                student_uid = int(d_row["student_user_id"]) if d_row.get("student_user_id") is not None else None
                refunded_rub = 0
                wallet_snap = None

                if act == "refund":
                    next_status = "refunded"
                    refunded_rub = amount
                    if student_uid is not None and refunded_rub > 0:
                        cur_bal = self._pg_lock_wallet_balance(conn, student_uid)
                        new_bal = cur_bal + refunded_rub
                        conn.execute(
                            "UPDATE oltp.wallets SET balance_rub = %s, updated_at = NOW() WHERE user_id = %s",
                            (new_bal, student_uid),
                        )
                        conn.execute(
                            """
                            INSERT INTO oltp.wallet_ledger (
                                user_id, kind, amount_rub, balance_after_rub, fee_rub, method, ref_type, ref_id, note
                            ) VALUES (%s, 'dispute_refund', %s, %s, 0, 'escrow', 'dispute', %s, %s)
                            """,
                            (student_uid, refunded_rub, new_bal, did, f"Возврат по спору {did} (гарантия 1-го урока)"),
                        )
                        wallet_snap = self._pg_wallet_snapshot(conn, student_uid)
                    conn.execute(
                        "UPDATE oltp.escrow_holds SET status = 'refunded', settled_at = NOW() WHERE request_id = %s",
                        (bid,),
                    )
                    conn.execute(
                        "UPDATE oltp.lesson_requests SET status = 'cancelled', reserved_rub = 0, updated_at = NOW() WHERE id = %s",
                        (bid,),
                    )
                else:
                    next_status = "rejected"

                updated = conn.execute(
                    """
                    UPDATE oltp.lesson_disputes
                    SET status = %s, resolution_note = %s, resolved_at = NOW()
                    WHERE id = %s
                    RETURNING *
                    """,
                    (next_status, note, did),
                ).fetchone()
                self._insert_outbox(
                    conn,
                    topic="vektor.payments.ledger.v1",
                    partition_key=did,
                    event_type=f"payments.dispute.{next_status}",
                    user_id=student_uid,
                    role="admin",
                    view="admin",
                    payload={"disputeId": did, "bookingId": bid, "refundedRub": refunded_rub},
                )
                out: dict[str, Any] = {
                    "dispute": self._dispute_row_to_dict(updated),
                    "refundedRub": refunded_rub,
                }
                if wallet_snap is not None:
                    out["wallet"] = wallet_snap
                return out
