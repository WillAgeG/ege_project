"""Каталог и профили преподавателей маркетплейса (PostgreSQL 17)."""

from __future__ import annotations

from datetime import datetime, timezone
import secrets
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from databases.common import (
    StorageError,
    clean_custom_badges,
    deep_merge,
    normalize_city_tz,
    normalize_tutor_profile_payload,
    validate_display_name,
)

from .admin import _is_row_in_top, _to_utc_dt
from .schema import _doc_outbox_meta, _iso_utc, _row_to_user, _utc_now


class PgMarketplaceTutorsMixin:
    """Публичный каталог репетиторов, профили поиска, аккаунт и поднятие в топ."""

    @staticmethod
    def _pg_tutor_to_public_dict(r: dict[str, Any]) -> dict[str, Any]:
        in_top, top_until = _is_row_in_top(r)
        return {
            "id": str(r["id"]),
            "userId": int(r["user_id"]) if r.get("user_id") is not None else None,
            "fullName": str(r["full_name"]),
            "name": str(r["full_name"]),
            "subject": str(r["subject"]),
            "subjects": r.get("subjects_json") if isinstance(r.get("subjects_json"), list) else [],
            "exams": r.get("exams_json") if isinstance(r.get("exams_json"), list) else ["ЕГЭ"],
            "formats": r.get("formats_json") if isinstance(r.get("formats_json"), list) else ["Онлайн"],
            "city": str(r["city"]),
            "timezone": str(r["timezone"]),
            "baseRateRub": int(r["base_rate_rub"]),
            "price": int(r["base_rate_rub"]),
            "marketRateRub": int(r["market_rate_rub"]),
            "marketPrice": int(r["market_rate_rub"]),
            "sourceChannel": str(r["source_channel"]),
            "tariffId": str(r["tariff_id"]),
            "whatsappPhone": str(r.get("whatsapp_phone") or ""),
            "telegramHandle": str(r.get("telegram_handle") or ""),
            "maxHandle": str(r.get("max_handle") or ""),
            "photoUrl": str(r.get("photo_url") or ""),
            "headline": str(r.get("headline") or ""),
            "bio": str(r.get("bio") or ""),
            "education": str(r.get("education") or ""),
            "expYears": int(r.get("exp_years") or 3),
            "avgScore": int(r.get("avg_score") or 85),
            "customSkills": str(r.get("custom_skills") or ""),
            "firstLessonGuarantee": bool(r.get("first_lesson_guarantee", True)),
            "hasPhoto": bool(r.get("has_photo", True)),
            "verified": bool(r.get("verified", True)),
            "bumpedToday": in_top,
            "bumpedUntil": _iso_utc(top_until) if top_until is not None else None,
            "published": bool(r.get("is_published", True)),
            "customBadges": clean_custom_badges(r.get("custom_badges_json")),
            "minFair": int(r["min_fair_rub"]) if int(r.get("min_fair_rub") or 0) > 0 else 0,
            "rating": float(r.get("rating") or 4.9),
            "reviewsCount": int(r.get("reviews_count") or 0),
            "slots": r.get("slots_json") if isinstance(r.get("slots_json"), dict) else {},
            "lastBumpedAt": _iso_utc(r.get("last_bumped_at")),
            "updatedAt": _iso_utc(r.get("updated_at")),
        }

    def list_tutors(
        self,
        *,
        subject: str | None = None,
        city: str | None = None,
        limit: int = 100,
        include_unpublished: bool = False,
    ) -> list[dict[str, Any]]:
        lim = max(1, min(int(limit or 100), 500))
        clauses: list[str] = []
        params: list[Any] = []
        if not include_unpublished:
            clauses.append("COALESCE(is_published, TRUE) = TRUE")
        if subject and subject.strip().lower() not in ("", "all"):
            s = subject.strip().lower()
            clauses.append("(LOWER(subject) LIKE %s OR LOWER(subjects_json::text) LIKE %s)")
            params.extend([f"%{s}%", f"%{s}%"])
        if city and city.strip().lower() not in ("", "all"):
            clauses.append("LOWER(city) = %s")
            params.append(city.strip().lower())
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._pool.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM oltp.tutors {where}
                ORDER BY (
                    CASE WHEN (bumped_until IS NOT NULL AND bumped_until > NOW())
                              OR (bumped_until IS NULL AND bumped_today = TRUE)
                         THEN 1 ELSE 0 END
                ) DESC, rating DESC, id ASC
                LIMIT %s
                """,
                (*params, lim),
            ).fetchall()
        return [self._pg_tutor_to_public_dict(r) for r in rows]

    def list_tutor_profiles(self, user_id: int) -> list[dict[str, Any]]:
        uid = int(user_id)
        with self._pool.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM oltp.tutors
                WHERE user_id = %s
                ORDER BY COALESCE(is_published, TRUE) DESC, updated_at DESC, id ASC
                """,
                (uid,),
            ).fetchall()
        return [self._pg_tutor_to_public_dict(r) for r in rows]

    def get_tutor(self, tutor_id: str) -> dict[str, Any] | None:
        tid = str(tutor_id or "").strip()
        if not tid:
            return None
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT * FROM oltp.tutors WHERE id = %s",
                (tid,),
            ).fetchone()
        return self._pg_tutor_to_public_dict(row) if row else None

    def _pg_ensure_tutor_exists(
        self,
        conn: psycopg.Connection[Any],
        tutor_id: str,
        *,
        tutor_name: str = "Преподаватель Вектор",
        subject: str = "Подготовка",
        city: str | None = None,
        timezone_str: str | None = None,
        base_rate_rub: int = 1200,
    ) -> dict[str, Any]:
        tid = tutor_id.strip()[:64]
        existing = conn.execute("SELECT * FROM oltp.tutors WHERE id = %s", (tid,)).fetchone()
        if existing:
            return existing
        norm_city, norm_tz = normalize_city_tz(city, timezone_str)
        rate = max(100, min(99999, int(base_rate_rub or 1200)))
        mkt_rate = max(rate, ((rate * 128 + 50) // 100))
        return conn.execute(
            """
            INSERT INTO oltp.tutors (
                id, user_id, full_name, subject, city, timezone, base_rate_rub, market_rate_rub,
                source_channel, tariff_id, has_photo, verified, bumped_today, rating, reviews_count
            ) VALUES (%s, NULL, %s, %s, %s, %s, %s, %s, 'platform', 'free', FALSE, TRUE, FALSE, 4.90, 12)
            ON CONFLICT (id) DO UPDATE SET updated_at = oltp.tutors.updated_at
            RETURNING *
            """,
            (
                tid,
                (tutor_name or "Преподаватель Вектор").strip()[:80],
                (subject or "Подготовка").strip()[:64],
                norm_city,
                norm_tz,
                rate,
                mkt_rate,
            ),
        ).fetchone()

    def upsert_tutor_profile(
        self,
        user_id: int,
        payload: dict[str, Any],
        *,
        tutor_id: str | None = None,
        create_new: bool = False,
        strict_tutor_id: bool = False,
    ) -> dict[str, Any]:
        uid = int(user_id)
        req_tid = str(tutor_id or payload.get("id") or payload.get("tutorId") or "").strip()[:64]
        with self._pool.connection() as conn:
            with conn.transaction():
                own = None
                sibling = conn.execute(
                    """
                    SELECT * FROM oltp.tutors
                    WHERE user_id = %s
                    ORDER BY COALESCE(is_published, TRUE) DESC, updated_at DESC, id ASC
                    LIMIT 1
                    """,
                    (uid,),
                ).fetchone()
                u_row = conn.execute(
                    "SELECT display_name, city, avatar_url, verified, bumped_until FROM oltp.users WHERE id = %s",
                    (uid,),
                ).fetchone()
                cnt_row = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM oltp.tutors WHERE user_id = %s",
                    (uid,),
                ).fetchone()
                profile_count = int(cnt_row["cnt"]) if cnt_row else 0

                if create_new:
                    if profile_count >= 10:
                        raise StorageError("too_many_profiles", "Можно создать не более 10 профилей для поиска.", 400)
                    tid = req_tid or f"tut-{secrets.token_hex(5)}"
                    clash = conn.execute("SELECT id FROM oltp.tutors WHERE id = %s", (tid,)).fetchone()
                    if clash:
                        raise StorageError("already_exists", "Анкета с таким ID уже существует.", 409)
                elif req_tid:
                    own = conn.execute("SELECT * FROM oltp.tutors WHERE id = %s FOR UPDATE", (req_tid,)).fetchone()
                    if own and own.get("user_id") is not None and int(own["user_id"]) != uid:
                        raise StorageError("forbidden", "Нет прав на редактирование чужой анкеты.", 403)
                    if not own:
                        if strict_tutor_id:
                            raise StorageError("not_found", "Профиль для поиска не найден.", 404)
                        if profile_count >= 10:
                            raise StorageError("too_many_profiles", "Можно создать не более 10 профилей для поиска.", 400)
                    tid = req_tid
                else:
                    own = sibling
                    tid = str(own["id"]) if own else f"tut-{secrets.token_hex(5)}"

                fallback_name = str(
                    (own.get("full_name") if own else "")
                    or (sibling.get("full_name") if sibling else "")
                    or (u_row.get("display_name") if u_row else "")
                ).strip()
                norm = normalize_tutor_profile_payload(payload, fallback_name=fallback_name)

                if payload.get("hasPhoto") is False:
                    photo_url = ""
                else:
                    photo_url = str(
                        payload.get("photo")
                        or payload.get("photoUrl")
                        or (own.get("photo_url") if own and "photo" not in payload and "photoUrl" not in payload else "")
                        or (sibling.get("photo_url") if not own and sibling and "photo" not in payload and "photoUrl" not in payload else "")
                        or ""
                    ).strip()[:220_000]
                has_photo = bool(photo_url)
                tariff_id = str(payload.get("tariffId") or (own["tariff_id"] if own else (sibling["tariff_id"] if sibling else "free")))
                if tariff_id not in ("free", "trial5k", "month10k"):
                    tariff_id = "free"
                u_bumped_dt = _to_utc_dt(u_row.get("bumped_until")) if u_row else None
                u_in_top = bool(u_bumped_dt is not None and u_bumped_dt > _utc_now())
                if own:
                    own_top, own_until = _is_row_in_top(own)
                    bumped_today = own_top or u_in_top
                    bumped_until = own_until or (u_bumped_dt if u_in_top else None)
                else:
                    bumped_today = u_in_top
                    bumped_until = u_bumped_dt if u_in_top else None
                u_verified = bool(u_row.get("verified", False)) if u_row else False
                verified = (
                    (bool(own.get("verified", False)) or u_verified)
                    if own
                    else ((bool(sibling.get("verified", False)) if sibling else False) or u_verified)
                )
                inn_val = str(own.get("inn") or "") if own else (str(sibling.get("inn") or "") if sibling else "")
                npd_ver = bool(own.get("npd_verified", False)) if own else (bool(sibling.get("npd_verified", False)) if sibling else False)
                npd_at = own.get("npd_checked_at") if own else (sibling.get("npd_checked_at") if sibling else None)

                is_published = (
                    norm["published"]
                    if norm["has_published"]
                    else (bool(own.get("is_published", True)) if own else True)
                )
                min_fair = (
                    norm["min_fair"]
                    if norm["min_fair"] is not None
                    else (int(own.get("min_fair_rub") or 0) if own else 0)
                )
                custom_badges = (
                    norm["custom_badges"]
                    if "customBadges" in payload
                    else (clean_custom_badges(own.get("custom_badges_json")) if own else [])
                )

                row = conn.execute(
                    """
                    INSERT INTO oltp.tutors (
                        id, user_id, full_name, subject, city, timezone, base_rate_rub, market_rate_rub,
                        source_channel, tariff_id, whatsapp_phone, telegram_handle, max_handle,
                        has_photo, verified, bumped_today, bumped_until, rating, reviews_count,
                        photo_url, headline, bio, education, exp_years, avg_score,
                        subjects_json, exams_json, formats_json, custom_skills, first_lesson_guarantee, slots_json,
                        inn, npd_verified, npd_checked_at,
                        is_published, custom_badges_json, min_fair_rub
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, 'platform', %s, %s, %s, %s,
                        %s, %s, %s, %s, 4.90, 12, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s
                    )
                    ON CONFLICT (id) DO UPDATE SET
                        user_id = EXCLUDED.user_id,
                        full_name = EXCLUDED.full_name,
                        subject = EXCLUDED.subject,
                        city = EXCLUDED.city,
                        timezone = EXCLUDED.timezone,
                        base_rate_rub = EXCLUDED.base_rate_rub,
                        market_rate_rub = EXCLUDED.market_rate_rub,
                        whatsapp_phone = EXCLUDED.whatsapp_phone,
                        telegram_handle = EXCLUDED.telegram_handle,
                        max_handle = EXCLUDED.max_handle,
                        has_photo = EXCLUDED.has_photo,
                        updated_at = NOW(),
                        photo_url = EXCLUDED.photo_url,
                        headline = EXCLUDED.headline,
                        bio = EXCLUDED.bio,
                        education = EXCLUDED.education,
                        exp_years = EXCLUDED.exp_years,
                        avg_score = EXCLUDED.avg_score,
                        subjects_json = EXCLUDED.subjects_json,
                        exams_json = EXCLUDED.exams_json,
                        formats_json = EXCLUDED.formats_json,
                        custom_skills = EXCLUDED.custom_skills,
                        first_lesson_guarantee = EXCLUDED.first_lesson_guarantee,
                        slots_json = EXCLUDED.slots_json,
                        is_published = EXCLUDED.is_published,
                        custom_badges_json = EXCLUDED.custom_badges_json,
                        min_fair_rub = EXCLUDED.min_fair_rub
                    RETURNING *
                    """,
                    (
                        tid,
                        uid,
                        norm["full_name"],
                        norm["subject_label"],
                        norm["norm_city"],
                        norm["norm_tz"],
                        norm["base_rate"],
                        norm["market_rate"],
                        tariff_id,
                        str(payload.get("whatsapp") or "").strip()[:32],
                        str(payload.get("telegram") or "").strip()[:64],
                        str(payload.get("maxHandle") or "").strip()[:64],
                        has_photo,
                        verified,
                        bumped_today,
                        bumped_until,
                        photo_url,
                        str(payload.get("headline") or "").strip()[:120],
                        str(payload.get("bio") or "").strip()[:600],
                        str(payload.get("education") or "").strip()[:120],
                        max(1, min(60, int(payload.get("expYears") or 3))),
                        max(40, min(100, int(payload.get("avgScore") or 85))),
                        Jsonb(norm["clean_subjects"]),
                        Jsonb(norm["exams"]),
                        Jsonb(norm["formats"]),
                        str(payload.get("customSkills") or "").strip()[:240],
                        bool(payload.get("firstLessonGuarantee", True)),
                        Jsonb(norm["clean_slots"]),
                        inn_val,
                        npd_ver,
                        npd_at,
                        is_published,
                        Jsonb(custom_badges),
                        min_fair,
                    ),
                ).fetchone()
                if norm["clean_slots"]:
                    conn.execute("DELETE FROM oltp.tutor_slots WHERE tutor_id = %s AND is_booked = FALSE", (tid,))
                    for dow_str, hrs in norm["clean_slots"].items():
                        for h in hrs:
                            conn.execute(
                                """
                                INSERT INTO oltp.tutor_slots (tutor_id, weekday, hour_slot, is_booked)
                                VALUES (%s, %s, %s, FALSE)
                                ON CONFLICT (tutor_id, weekday, hour_slot) DO NOTHING
                                """,
                                (tid, int(dow_str), h),
                            )
                conn.execute(
                    """
                    UPDATE oltp.users
                    SET role = CASE WHEN role = 'student' THEN 'tutor' ELSE role END,
                        roles = CASE
                            WHEN NOT ('tutor' = ANY(COALESCE(roles, ARRAY[role]::text[])))
                                THEN array_append(COALESCE(roles, ARRAY[role]::text[]), 'tutor')
                            ELSE COALESCE(roles, ARRAY[role]::text[])
                        END
                    WHERE id = %s
                    """,
                    (uid,),
                )
                self._insert_outbox(
                    conn,
                    topic="vektor.tutors.raw.v1",
                    partition_key=tid,
                    event_type="tutor.profile.updated",
                    user_id=uid,
                    role="tutor",
                    view="cabinet",
                    payload={"tutorId": tid, "city": norm["norm_city"], "price": norm["base_rate"], "published": is_published},
                )
                return {"tutor": self._pg_tutor_to_public_dict(row), "slots": norm["clean_slots"]}

    def set_tutor_profile_published(
        self,
        user_id: int,
        tutor_id: str,
        published: bool,
        *,
        actor_role: str = "student",
    ) -> dict[str, Any]:
        uid = int(user_id)
        tid = str(tutor_id or "").strip()[:64]
        if not tid:
            raise StorageError("not_found", "Профиль для поиска не найден.", 404)
        pub_bool = bool(published)
        with self._pool.connection() as conn:
            with conn.transaction():
                row = conn.execute("SELECT * FROM oltp.tutors WHERE id = %s FOR UPDATE", (tid,)).fetchone()
                if not row:
                    raise StorageError("not_found", "Профиль для поиска не найден.", 404)
                if row.get("user_id") is not None and int(row["user_id"]) != uid and actor_role != "admin":
                    raise StorageError("forbidden", "Нет прав на управление чужой анкетой.", 403)
                updated = conn.execute(
                    "UPDATE oltp.tutors SET is_published = %s, updated_at = NOW() WHERE id = %s RETURNING *",
                    (pub_bool, tid),
                ).fetchone()
                self._insert_outbox(
                    conn,
                    topic="vektor.tutors.raw.v1",
                    partition_key=tid,
                    event_type="tutor.profile.visibility",
                    user_id=uid,
                    role="tutor",
                    view="cabinet",
                    payload={"tutorId": tid, "published": pub_bool},
                )
                return {"tutor": self._pg_tutor_to_public_dict(updated)}

    def delete_tutor_profile(
        self,
        user_id: int,
        tutor_id: str,
        *,
        actor_role: str = "student",
    ) -> dict[str, Any]:
        uid = int(user_id)
        tid = str(tutor_id or "").strip()[:64]
        if not tid:
            raise StorageError("not_found", "Профиль для поиска не найден.", 404)
        with self._pool.connection() as conn:
            with conn.transaction():
                row = conn.execute("SELECT * FROM oltp.tutors WHERE id = %s FOR UPDATE", (tid,)).fetchone()
                if not row:
                    raise StorageError("not_found", "Профиль для поиска не найден.", 404)
                if row.get("user_id") is not None and int(row["user_id"]) != uid and actor_role != "admin":
                    raise StorageError("forbidden", "Нет прав на удаление чужой анкеты.", 403)
                has_deps = False
                for tbl in (
                    "oltp.lesson_requests",
                    "oltp.escrow_holds",
                    "oltp.payout_requests",
                    "oltp.tutor_reviews",
                    "oltp.npd_receipts",
                ):
                    cnt = conn.execute(f"SELECT COUNT(*) AS cnt FROM {tbl} WHERE tutor_id = %s", (tid,)).fetchone()
                    if cnt and int(cnt["cnt"]) > 0:
                        has_deps = True
                        break
                if has_deps:
                    updated = conn.execute(
                        "UPDATE oltp.tutors SET is_published = FALSE, updated_at = NOW() WHERE id = %s RETURNING *",
                        (tid,),
                    ).fetchone()
                    self._insert_outbox(
                        conn,
                        topic="vektor.tutors.raw.v1",
                        partition_key=tid,
                        event_type="tutor.profile.archived",
                        user_id=uid,
                        role="tutor",
                        view="cabinet",
                        payload={"tutorId": tid},
                    )
                    return {
                        "deleted": False,
                        "archived": True,
                        "tutorId": tid,
                        "tutor": self._pg_tutor_to_public_dict(updated),
                    }
                conn.execute("DELETE FROM oltp.tutor_contact_overrides WHERE tutor_id = %s", (tid,))
                conn.execute("DELETE FROM oltp.tutors WHERE id = %s", (tid,))
                self._insert_outbox(
                    conn,
                    topic="vektor.tutors.raw.v1",
                    partition_key=tid,
                    event_type="tutor.profile.deleted",
                    user_id=uid,
                    role="tutor",
                    view="cabinet",
                    payload={"tutorId": tid},
                )
                return {"deleted": True, "archived": False, "tutorId": tid}

    def update_tutor_account(self, user_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        uid = int(user_id)
        name_raw = str(payload.get("name") or payload.get("displayName") or "").strip()[:80]
        clean_name = validate_display_name(name_raw)
        if len(clean_name) < 2:
            raise StorageError("invalid_name", "Укажите имя и фамилию преподавателя (минимум 2 символа).", 400)
        norm_city, norm_tz = normalize_city_tz(payload.get("city"), payload.get("timezone"))
        has_photo = payload.get("hasPhoto") is not False and bool(
            str(payload.get("photo") or payload.get("photoUrl") or "").strip()
        )
        photo_url = (
            str(payload.get("photo") or payload.get("photoUrl") or "").strip()[:220_000]
            if has_photo
            else ""
        )
        whatsapp = str(payload.get("whatsapp") or payload.get("whatsappPhone") or "").strip()[:32]
        telegram = str(payload.get("telegram") or payload.get("telegramHandle") or "").strip()[:64]
        max_handle = str(payload.get("maxHandle") or "").strip()[:64]
        vk = str(payload.get("vk") or "").strip()[:120]
        doc_patch = {
            "name": clean_name,
            "city": norm_city,
            "timezone": norm_tz,
            "photo": photo_url,
            "hasPhoto": bool(has_photo),
            "whatsapp": whatsapp,
            "telegram": telegram,
            "maxHandle": max_handle,
            "vk": vk,
        }
        topic, _, _ = _doc_outbox_meta("profile")
        with self._pool.connection() as conn:
            with conn.transaction():
                u_row = conn.execute("SELECT * FROM oltp.users WHERE id = %s FOR UPDATE", (uid,)).fetchone()
                if not u_row:
                    raise StorageError("not_found", "Пользователь не найден.", 404)
                d_row = conn.execute(
                    "SELECT data FROM oltp.docs WHERE user_id = %s AND name = 'profile' FOR UPDATE",
                    (uid,),
                ).fetchone()
                current_doc = d_row["data"] if d_row and isinstance(d_row.get("data"), dict) else {}
                merged_doc = deep_merge(current_doc, doc_patch)
                conn.execute(
                    """
                    INSERT INTO oltp.docs (user_id, name, data, updated_at)
                    VALUES (%s, 'profile', %s, NOW())
                    ON CONFLICT (user_id, name) DO UPDATE SET
                        data = EXCLUDED.data,
                        updated_at = NOW()
                    """,
                    (uid, Jsonb(merged_doc)),
                )
                u_updated = conn.execute(
                    """
                    UPDATE oltp.users
                    SET display_name = %s,
                        city = %s,
                        avatar_url = %s,
                        role = CASE WHEN role = 'student' THEN 'tutor' ELSE role END
                    WHERE id = %s
                    RETURNING id, username, display_name, email, avatar_url, auth_provider, role, roles, phone, contact_verified
                    """,
                    (clean_name, norm_city, photo_url or None, uid),
                ).fetchone()
                conn.execute(
                    """
                    UPDATE oltp.tutors
                    SET full_name = %s,
                        city = %s,
                        timezone = %s,
                        whatsapp_phone = %s,
                        telegram_handle = %s,
                        max_handle = %s,
                        has_photo = %s,
                        photo_url = %s,
                        updated_at = NOW()
                    WHERE user_id = %s
                    """,
                    (
                        clean_name,
                        norm_city,
                        norm_tz,
                        whatsapp,
                        telegram,
                        max_handle,
                        bool(has_photo),
                        photo_url,
                        uid,
                    ),
                )
                self._insert_outbox(
                    conn,
                    topic=topic,
                    partition_key=str(uid),
                    event_type="tutor.account.updated",
                    user_id=uid,
                    role="tutor",
                    view="cabinet",
                    payload={"city": norm_city},
                )
                t_rows = conn.execute(
                    """
                    SELECT * FROM oltp.tutors
                    WHERE user_id = %s
                    ORDER BY COALESCE(is_published, TRUE) DESC, updated_at DESC, id ASC
                    """,
                    (uid,),
                ).fetchall()
                return {
                    "userObj": _row_to_user(u_updated),
                    "account": merged_doc,
                    "profiles": [self._pg_tutor_to_public_dict(r) for r in t_rows],
                }

    def bump_tutor(self, user_id: int, *, actor_role: str = "student", tutor_id: str | None = None) -> dict[str, Any]:
        uid = int(user_id)
        with self._pool.connection() as conn:
            with conn.transaction():
                row = None
                if tutor_id:
                    row = conn.execute("SELECT * FROM oltp.tutors WHERE id = %s FOR UPDATE", (tutor_id.strip(),)).fetchone()
                    if row and row.get("user_id") is not None and int(row["user_id"]) != uid and actor_role != "admin":
                        raise StorageError("forbidden", "Нет прав на поднятие чужой анкеты.", 403)
                if row is None:
                    row = conn.execute(
                        "SELECT * FROM oltp.tutors WHERE user_id = %s ORDER BY COALESCE(is_published, TRUE) DESC, updated_at DESC, id ASC LIMIT 1 FOR UPDATE",
                        (uid,),
                    ).fetchone()
                if not row:
                    raise StorageError("not_found", "Сначала сохраните анкету преподавателя.", 404)
                last_dt = row.get("last_bumped_at")
                if bool(row.get("bumped_today")) and isinstance(last_dt, datetime):
                    elapsed = (_utc_now() - last_dt.astimezone(timezone.utc)).total_seconds()
                    if 0 <= elapsed < 14400:
                        rem = int(14400 - elapsed)
                        mins = max(1, (rem + 59) // 60)
                        raise StorageError(
                            "bump_cooldown",
                            f"Поднятие анкеты доступно раз в 4 часа. Осталось ~{mins} мин.",
                            429,
                        )
                tid = str(row["id"])
                updated = conn.execute(
                    """
                    UPDATE oltp.tutors
                    SET bumped_today = TRUE,
                        bumped_until = GREATEST(COALESCE(bumped_until, NOW()), NOW() + INTERVAL '24 hours'),
                        last_bumped_at = NOW(),
                        updated_at = NOW()
                    WHERE id = %s
                    RETURNING *
                    """,
                    (tid,),
                ).fetchone()
                if row.get("user_id") is not None:
                    conn.execute(
                        """
                        UPDATE oltp.users
                        SET bumped_until = GREATEST(COALESCE(bumped_until, NOW()), %s)
                        WHERE id = %s
                        """,
                        (updated.get("bumped_until"), int(row["user_id"])),
                    )
                self._insert_outbox(
                    conn,
                    topic="vektor.market.bids.v1",
                    partition_key=tid,
                    event_type="tutor.bumped",
                    user_id=uid,
                    role="tutor",
                    view="cabinet",
                    payload={"tutorId": tid},
                )
                return self._pg_tutor_to_public_dict(updated)
