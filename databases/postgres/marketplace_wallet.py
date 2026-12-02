"""Кошелёк ученика/преподавателя, карты, леджер и заявки на вывод средств (PostgreSQL 17)."""

from __future__ import annotations

import re
import secrets
from typing import Any
import uuid

import psycopg
from psycopg.types.json import Jsonb

from databases.common import StorageError, mask_payout_destination

from .schema import _iso_utc, _utc_now


class PgMarketplaceWalletMixin:
    """Кошельки, пополнение, сохранённые карты и выплаты преподавателям."""

    def _pg_lock_wallet_balance(self, conn: psycopg.Connection[Any], user_id: int) -> int:
        uid = int(user_id)
        conn.execute(
            """
            INSERT INTO oltp.wallets (user_id, balance_rub, initial_paid, plan_id, saved_cards)
            VALUES (%s, 0, FALSE, 'trial5k', '[]'::jsonb)
            ON CONFLICT (user_id) DO NOTHING
            """,
            (uid,),
        )
        row = conn.execute(
            "SELECT balance_rub FROM oltp.wallets WHERE user_id = %s FOR UPDATE",
            (uid,),
        ).fetchone()
        return int(row["balance_rub"]) if row else 0

    def _pg_wallet_snapshot(self, conn: psycopg.Connection[Any], user_id: int) -> dict[str, Any]:
        uid = int(user_id)
        conn.execute(
            """
            INSERT INTO oltp.wallets (user_id, balance_rub, initial_paid, plan_id, saved_cards)
            VALUES (%s, 0, FALSE, 'trial5k', '[]'::jsonb)
            ON CONFLICT (user_id) DO NOTHING
            """,
            (uid,),
        )
        w = conn.execute("SELECT * FROM oltp.wallets WHERE user_id = %s", (uid,)).fetchone()
        frozen_row = conn.execute(
            """
            SELECT COALESCE(SUM(reserved_rub), 0) AS frozen
            FROM oltp.lesson_requests
            WHERE student_user_id = %s AND reserved_rub > 0 AND status IN ('offered', 'countered', 'accepted')
            """,
            (uid,),
        ).fetchone()
        led_rows = conn.execute(
            """
            SELECT id, kind, amount_rub, balance_after_rub, fee_rub, method, ref_type, ref_id, note, created_at
            FROM oltp.wallet_ledger
            WHERE user_id = %s
            ORDER BY id DESC
            LIMIT 30
            """,
            (uid,),
        ).fetchall()
        cards = w["saved_cards"] if (w and isinstance(w.get("saved_cards"), list)) else []
        return {
            "balanceRub": int(w["balance_rub"]) if w else 0,
            "frozenRub": int(frozen_row["frozen"]) if frozen_row else 0,
            "initialPaid": bool(w["initial_paid"]) if w else False,
            "planId": str(w.get("plan_id") or "trial5k") if w else "trial5k",
            "savedCards": cards,
            "ledger": [
                {
                    "id": int(r["id"]),
                    "kind": str(r["kind"]),
                    "amountRub": int(r["amount_rub"]),
                    "balanceAfterRub": int(r["balance_after_rub"]),
                    "feeRub": int(r["fee_rub"]),
                    "method": str(r.get("method") or ""),
                    "refType": str(r.get("ref_type") or ""),
                    "refId": str(r.get("ref_id") or ""),
                    "note": str(r.get("note") or ""),
                    "createdAt": _iso_utc(r.get("created_at")),
                }
                for r in led_rows
            ],
        }

    def get_wallet(self, user_id: int) -> dict[str, Any]:
        with self._pool.connection() as conn:
            with conn.transaction():
                return self._pg_wallet_snapshot(conn, user_id)

    def topup_wallet(
        self,
        user_id: int,
        *,
        amount_rub: int,
        method: str = "sbp",
        card_id: str | None = None,
        plan_id: str | None = None,
    ) -> dict[str, Any]:
        uid = int(user_id)
        clean_method = "card" if (method or "").strip().lower() == "card" else "sbp"
        amt = int(amount_rub or 0)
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
                initial_paid = bool(w["initial_paid"])
                cur_plan = str(w.get("plan_id") or "trial5k")
                saved_cards = w["saved_cards"] if isinstance(w.get("saved_cards"), list) else []
                next_plan = (plan_id or "").strip() or cur_plan
                is_tutor_deposit = next_plan == "tutor_deposit"
                min_amt = 100 if is_tutor_deposit else (390 if (next_plan == "ai390" and not initial_paid) else (100 if initial_paid else 490))
                if amt < min_amt or amt > 200_000:
                    raise StorageError(
                        "invalid_amount",
                        f"Сумма пополнения должна быть от {min_amt} до 200 000 ₽.",
                        400,
                    )
                if clean_method == "card" and card_id:
                    if not any(str(c.get("id") or "") == str(card_id) for c in saved_cards if isinstance(c, dict)):
                        raise StorageError("card_not_found", "Указанная карта не найдена.", 404)
                fee_rub = ((amt * 3 + 50) // 100) if clean_method == "card" else 0
                if is_tutor_deposit:
                    new_bal = cur_bal + amt
                    conn.execute(
                        "UPDATE oltp.wallets SET balance_rub = %s, updated_at = NOW() WHERE user_id = %s",
                        (new_bal, uid),
                    )
                    conn.execute(
                        """
                        INSERT INTO oltp.wallet_ledger (
                            user_id, kind, amount_rub, balance_after_rub, fee_rub, method, ref_type, ref_id, note
                        ) VALUES (%s, 'tutor_deposit', %s, %s, %s, %s, 'tutor_deposit', 'tutor_deposit', %s)
                        """,
                        (
                            uid,
                            amt,
                            new_bal,
                            fee_rub,
                            clean_method,
                            f"Внесение на баланс ({'Карта +3%' if clean_method == 'card' else 'СБП'})",
                        ),
                    )
                    self._insert_outbox(
                        conn,
                        topic="vektor.payments.ledger.v1",
                        partition_key=str(uid),
                        event_type="wallet.tutor_deposit",
                        user_id=uid,
                        role="tutor",
                        view="cabinet",
                        payload={"amountRub": amt, "feeRub": fee_rub, "method": clean_method, "balanceAfterRub": new_bal},
                    )
                    return self._pg_wallet_snapshot(conn, uid)
                new_bal = cur_bal + amt
                new_initial = initial_paid or amt >= 490 or new_bal >= 490
                if not plan_id and new_bal >= 8900:
                    next_plan = "month10k"
                conn.execute(
                    """
                    UPDATE oltp.wallets
                    SET balance_rub = %s, initial_paid = %s, plan_id = %s, updated_at = NOW()
                    WHERE user_id = %s
                    """,
                    (new_bal, new_initial, next_plan, uid),
                )
                conn.execute(
                    """
                    INSERT INTO oltp.wallet_ledger (
                        user_id, kind, amount_rub, balance_after_rub, fee_rub, method, ref_type, ref_id, note
                    ) VALUES (%s, 'topup', %s, %s, %s, %s, 'plan', %s, %s)
                    """,
                    (
                        uid,
                        amt,
                        new_bal,
                        fee_rub,
                        clean_method,
                        next_plan,
                        f"Пополнение баланса ({'Карта +3%' if clean_method == 'card' else 'СБП'})",
                    ),
                )
                self._insert_outbox(
                    conn,
                    topic="vektor.payments.ledger.v1",
                    partition_key=str(uid),
                    event_type="wallet.topup",
                    user_id=uid,
                    role="student",
                    view="market",
                    payload={"amountRub": amt, "feeRub": fee_rub, "method": clean_method, "balanceAfterRub": new_bal},
                )
                return self._pg_wallet_snapshot(conn, uid)

    def add_saved_card(
        self,
        user_id: int,
        card: dict[str, Any],
        *,
        card_id: str | None = None,
    ) -> dict[str, Any]:
        uid = int(user_id)
        last4 = re.sub(r"\D+", "", str(card.get("last4") or ""))[-4:]
        exp = str(card.get("exp") or "").strip()[:5]
        if len(last4) != 4 or not re.fullmatch(r"(0[1-9]|1[0-2])/\d{2}", exp):
            raise StorageError("invalid_card", "Укажите 4 последние цифры и срок ММ/ГГ.", 400)
        clean_bin = re.sub(r"\D+", "", str(card.get("bin") or ""))[:6]
        brand = str(card.get("brand") or "МИР").strip()[:32] or "МИР"
        bank_name = str(card.get("bankName") or "").strip()[:48]
        bank_theme = str(card.get("bankTheme") or "default").strip()[:24] or "default"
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
                w = conn.execute("SELECT saved_cards FROM oltp.wallets WHERE user_id = %s FOR UPDATE", (uid,)).fetchone()
                cards = list(w["saved_cards"]) if (w and isinstance(w.get("saved_cards"), list)) else []
                existing = next((c for c in cards if isinstance(c, dict) and c.get("last4") == last4 and c.get("exp") == exp), None)
                if existing:
                    card_obj = existing
                else:
                    card_obj = {
                        "id": str(card_id or f"card-{last4}-{secrets.token_hex(4)}"),
                        "brand": brand,
                        "bankName": bank_name,
                        "bankTheme": bank_theme,
                        "bin": clean_bin,
                        "last4": last4,
                        "exp": exp,
                    }
                    cards.insert(0, card_obj)
                    conn.execute(
                        "UPDATE oltp.wallets SET saved_cards = %s, updated_at = NOW() WHERE user_id = %s",
                        (Jsonb(cards[:10]), uid),
                    )
                return {"card": card_obj, "wallet": self._pg_wallet_snapshot(conn, uid)}

    def delete_saved_card(self, user_id: int, card_id: str) -> dict[str, Any]:
        uid = int(user_id)
        cid = str(card_id or "").strip()
        with self._pool.connection() as conn:
            with conn.transaction():
                w = conn.execute("SELECT saved_cards FROM oltp.wallets WHERE user_id = %s FOR UPDATE", (uid,)).fetchone()
                cur_cards = list(w["saved_cards"]) if (w and isinstance(w.get("saved_cards"), list)) else []
                cards = [c for c in cur_cards if str(c.get("id") or "") != cid]
                removed = len(cards) != len(cur_cards)
                if removed:
                    conn.execute(
                        "UPDATE oltp.wallets SET saved_cards = %s, updated_at = NOW() WHERE user_id = %s",
                        (Jsonb(cards), uid),
                    )
                return {"ok": True, "removed": removed, "wallet": self._pg_wallet_snapshot(conn, uid)}

    def _pg_tutor_summary_on_conn(
        self, conn: psycopg.Connection[Any], user_id: int, tutor_id: str | None = None
    ) -> dict[str, Any]:
        uid = int(user_id)
        all_rows = conn.execute(
            """
            SELECT * FROM oltp.tutors
            WHERE user_id = %s
            ORDER BY COALESCE(is_published, TRUE) DESC, updated_at DESC, id ASC
            """,
            (uid,),
        ).fetchall()
        row = None
        if tutor_id:
            row = conn.execute("SELECT * FROM oltp.tutors WHERE id = %s", (tutor_id.strip(),)).fetchone()
        if row is None and all_rows:
            row = all_rows[0]
        if not row:
            w_snap = self._pg_wallet_snapshot(conn, uid)
            dep_row = conn.execute(
                "SELECT COALESCE(SUM(amount_rub), 0) AS deposited FROM oltp.wallet_ledger WHERE user_id = %s AND kind = 'tutor_deposit'",
                (uid,),
            ).fetchone()
            deposited = int(dep_row["deposited"]) if dep_row else 0
            wallet_bal = int(w_snap["balanceRub"])
            stu_frozen = int(w_snap["frozenRub"])
            return {
                "tutorId": None,
                "tutor": None,
                "profiles": [],
                "tutorInn": "",
                "npdVerified": False,
                "earnedNetRub": 0,
                "earned30dNetRub": 0,
                "frozenNetRub": stu_frozen,
                "studentFrozenRub": stu_frozen,
                "walletBalanceRub": wallet_bal,
                "depositedRub": deposited,
                "withdrawnRub": 0,
                "availableRub": max(0, wallet_bal),
                "completedLessonsCount": 0,
                "completedLessons30dCount": 0,
                "minPayoutRub": 500,
                "payouts": [],
                "ledger": w_snap["ledger"],
            }
        tid = str(row["id"])
        deposit_uid = int(row["user_id"]) if row.get("user_id") is not None else None
        target_ids = [tid] if tutor_id else ([str(r["id"]) for r in all_rows] if all_rows else [tid])
        profiles_list = (
            [self._pg_tutor_to_public_dict(r) for r in all_rows]
            if all_rows
            else [self._pg_tutor_to_public_dict(row)]
        )
        eff_inn = str(row.get("inn") or "")
        if not eff_inn:
            for r_own in all_rows:
                if str(r_own.get("inn") or "").strip():
                    eff_inn = str(r_own.get("inn") or "").strip()
                    break
        eff_npd_ver = bool(row.get("npd_verified")) or any(bool(r_own.get("npd_verified")) for r_own in all_rows)
        agg = conn.execute(
            """
            SELECT
                COALESCE(SUM(tutor_payout_rub) FILTER (WHERE status = 'captured'), 0) AS earned_net,
                COALESCE(SUM(tutor_payout_rub) FILTER (WHERE status = 'captured' AND COALESCE(settled_at, created_at) >= NOW() - INTERVAL '30 days'), 0) AS earned_30d_net,
                COALESCE(SUM(tutor_payout_rub) FILTER (WHERE status = 'frozen'), 0) AS frozen_net
            FROM oltp.escrow_holds
            WHERE tutor_id = ANY(%s)
            """,
            (target_ids,),
        ).fetchone()
        les_agg = conn.execute(
            """
            SELECT
                COUNT(*) FILTER (WHERE status = 'completed') AS completed_total,
                COUNT(*) FILTER (WHERE status = 'completed' AND COALESCE(updated_at, created_at) >= NOW() - INTERVAL '30 days') AS completed_30d
            FROM oltp.lesson_requests
            WHERE tutor_id = ANY(%s)
            """,
            (target_ids,),
        ).fetchone()
        wd = conn.execute(
            """
            SELECT COALESCE(SUM(amount_rub), 0) AS withdrawn
            FROM oltp.payout_requests
            WHERE tutor_id = ANY(%s) AND status NOT IN ('failed', 'rejected')
            """,
            (target_ids,),
        ).fetchone()
        p_rows = conn.execute(
            """
            SELECT p.*, COALESCE(t.full_name, '') AS tutor_name
            FROM oltp.payout_requests p
            LEFT JOIN oltp.tutors t ON t.id = p.tutor_id
            WHERE p.tutor_id = ANY(%s)
            ORDER BY p.created_at DESC, p.id DESC
            LIMIT 30
            """,
            (target_ids,),
        ).fetchall()
        dep_row = (
            conn.execute(
                "SELECT COALESCE(SUM(amount_rub), 0) AS deposited FROM oltp.wallet_ledger WHERE user_id = %s AND kind = 'tutor_deposit'",
                (deposit_uid,),
            ).fetchone()
            if deposit_uid is not None
            else None
        )
        deposited = int(dep_row["deposited"]) if dep_row else 0
        earned = int(agg["earned_net"]) if agg else 0
        earned_30d = int(agg["earned_30d_net"]) if agg else 0
        frozen = int(agg["frozen_net"]) if agg else 0
        withdrawn = int(wd["withdrawn"]) if wd else 0
        completed_total = int(les_agg["completed_total"]) if les_agg else 0
        completed_30d = int(les_agg["completed_30d"]) if les_agg else 0
        if deposit_uid is not None:
            w_snap = self._pg_wallet_snapshot(conn, deposit_uid)
            wallet_bal = int(w_snap["balanceRub"])
            stu_frozen = int(w_snap["frozenRub"])
            avail_rub = max(0, wallet_bal)
            ledger_rows = w_snap["ledger"]
        else:
            wallet_bal = 0
            stu_frozen = 0
            avail_rub = max(0, earned - withdrawn)
            ledger_rows = []
        return {
            "tutorId": tid,
            "tutor": self._pg_tutor_to_public_dict(row),
            "profiles": profiles_list,
            "tutorInn": eff_inn,
            "npdVerified": eff_npd_ver,
            "earnedNetRub": earned,
            "earned30dNetRub": earned_30d,
            "frozenNetRub": frozen,
            "studentFrozenRub": stu_frozen,
            "totalFrozenRub": frozen + stu_frozen,
            "walletBalanceRub": wallet_bal,
            "depositedRub": deposited,
            "withdrawnRub": withdrawn,
            "availableRub": avail_rub,
            "completedLessonsCount": completed_total,
            "completedLessons30dCount": completed_30d,
            "minPayoutRub": 500,
            "payouts": [self._admin_payout_row_to_dict(r) for r in p_rows],
            "ledger": ledger_rows,
        }

    def get_tutor_wallet_summary(self, user_id: int, tutor_id: str | None = None) -> dict[str, Any]:
        with self._pool.connection() as conn:
            with conn.transaction():
                return self._pg_tutor_summary_on_conn(conn, user_id, tutor_id=tutor_id)

    def create_tutor_payout(
        self,
        user_id: int,
        payload: dict[str, Any],
        *,
        actor_role: str = "student",
        payout_id: str | None = None,
    ) -> dict[str, Any]:
        uid = int(user_id)
        method = "card" if str(payload.get("method") or "sbp").strip().lower() == "card" else "sbp"
        amount = int(payload.get("amount") or payload.get("amountRub") or 0)
        if amount < 500 or amount > 500_000:
            raise StorageError("invalid_amount", "Сумма вывода от 500 до 500 000 ₽.", 400)
        dest_raw = str(payload.get("destination") or payload.get("phone") or payload.get("card") or "").strip()
        digits = re.sub(r"\D+", "", dest_raw)
        if method == "sbp" and len(digits) < 10:
            raise StorageError("invalid_destination", "Укажите корректный номер телефона для СБП.", 400)
        if method == "card" and len(digits) < 12:
            raise StorageError("invalid_destination", "Укажите корректный номер карты.", 400)
        bank = str(payload.get("bank") or ("Карта РФ (Мир)" if method == "card" else "СБП")).strip()[:48]
        sbp_bank_id = str(payload.get("sbpBankId") or "").strip()[:32]
        sbp_phone = str(payload.get("sbpPhone") or "").strip()[:32]
        payout_token = str(payload.get("payoutToken") or "").strip()[:255]
        tutor_inn = str(payload.get("tutorInn") or "").strip()[:16]
        provider = str(payload.get("provider") or "manual").strip()[:32] or "manual"
        idempotency_key = str(payload.get("idempotencyKey") or f"pout-{uuid.uuid4().hex[:16]}").strip()[:64]
        antifraud_hold = bool(payload.get("antifraudHold"))
        antifraud_reason = str(payload.get("antifraudReason") or "").strip()[:200]
        npd_mode = str(payload.get("npdMode") or "demo").strip().lower()
        masked = mask_payout_destination(method, dest_raw)
        npd_flag = payload.get("npdReceipt", True) is not False
        explicit_code = str(payload.get("npdReceiptCode") or "").strip()[:80]
        if not npd_flag:
            npd_receipt = None
            npd_status = "none"
        elif npd_mode == "live":
            npd_receipt = None
            npd_status = "pending"
        else:
            npd_receipt = explicit_code or f"NPD-{_utc_now().year}-{secrets.token_hex(4).upper()}"
            npd_status = "demo"
        pid = str(payout_id or f"pay-{secrets.token_hex(6)}").strip()[:64]
        req_tid = str(payload.get("tutorId") or "").strip() or None

        with self._pool.connection() as conn:
            with conn.transaction():
                existing_idem = conn.execute(
                    """
                    SELECT p.*, COALESCE(t.full_name, '') AS tutor_name
                    FROM oltp.payout_requests p
                    LEFT JOIN oltp.tutors t ON t.id = p.tutor_id
                    WHERE p.idempotency_key = %s
                    """,
                    (idempotency_key,),
                ).fetchone()
                if existing_idem:
                    tid_existing = str(existing_idem["tutor_id"])
                    return {
                        "payout": self._admin_payout_row_to_dict(existing_idem),
                        "summary": self._pg_tutor_summary_on_conn(conn, uid, tutor_id=tid_existing),
                    }

                row = None
                if req_tid:
                    row = conn.execute("SELECT * FROM oltp.tutors WHERE id = %s FOR UPDATE", (req_tid,)).fetchone()
                    if row and row.get("user_id") is not None and int(row["user_id"]) != uid and actor_role != "admin":
                        raise StorageError("forbidden", "Нет прав на вывод средств чужой анкеты.", 403)
                if row is None:
                    row = conn.execute(
                        """
                        SELECT * FROM oltp.tutors t
                        WHERE t.user_id = %s
                        ORDER BY
                            EXISTS(SELECT 1 FROM oltp.lesson_requests lr WHERE lr.tutor_id = t.id) DESC,
                            COALESCE(t.is_published, TRUE) DESC,
                            t.updated_at DESC,
                            t.id ASC
                        LIMIT 1 FOR UPDATE OF t
                        """,
                        (uid,),
                    ).fetchone()
                if not row:
                    raise StorageError("not_found", "Анкета преподавателя не найдена.", 404)
                tid = str(row["id"])
                eff_inn = tutor_inn or str(row.get("inn") or "").strip()[:16]
                owner_uid = int(row["user_id"]) if row.get("user_id") is not None else None
                sum_tid = None if (owner_uid is not None and owner_uid == uid) else tid
                summary = self._pg_tutor_summary_on_conn(conn, uid, tutor_id=sum_tid)
                if summary["availableRub"] < amount:
                    raise StorageError(
                        "insufficient_payout_balance",
                        f"Доступно к выводу {summary['availableRub']} ₽.",
                        400,
                    )
                if owner_uid is not None:
                    conn.execute(
                        """
                        INSERT INTO oltp.wallets (user_id, balance_rub, initial_paid, plan_id, saved_cards)
                        VALUES (%s, 0, FALSE, 'trial5k', '[]'::jsonb)
                        ON CONFLICT (user_id) DO NOTHING
                        """,
                        (owner_uid,),
                    )
                    w_out = conn.execute(
                        "SELECT balance_rub FROM oltp.wallets WHERE user_id = %s FOR UPDATE",
                        (owner_uid,),
                    ).fetchone()
                    cur_wbal = int(w_out["balance_rub"]) if w_out else 0
                    if cur_wbal < amount:
                        raise StorageError(
                            "insufficient_payout_balance",
                            f"Доступно к выводу {cur_wbal} ₽.",
                            400,
                        )
                    new_wbal = cur_wbal - amount
                    conn.execute(
                        "UPDATE oltp.wallets SET balance_rub = %s, updated_at = NOW() WHERE user_id = %s",
                        (new_wbal, owner_uid),
                    )
                    conn.execute(
                        """
                        INSERT INTO oltp.wallet_ledger (
                            user_id, kind, amount_rub, balance_after_rub, fee_rub, method, ref_type, ref_id, note
                        ) VALUES (%s, 'payout', %s, %s, 0, %s, 'payout', %s, %s)
                        """,
                        (owner_uid, -amount, new_wbal, method, pid, f"Вывод средств ({bank})"),
                    )
                conn.execute(
                    """
                    INSERT INTO oltp.payout_requests (
                        id, tutor_id, method, amount_rub, npd_receipt, bank, destination_masked, status,
                        idempotency_key, provider, sbp_bank_id, sbp_phone, payout_token,
                        tutor_inn, antifraud_hold, antifraud_reason, npd_requested, npd_status
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, 'processing', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        pid,
                        tid,
                        method,
                        amount,
                        npd_receipt,
                        bank,
                        masked,
                        idempotency_key,
                        provider,
                        sbp_bank_id,
                        sbp_phone,
                        payout_token,
                        eff_inn,
                        antifraud_hold,
                        antifraud_reason,
                        npd_flag,
                        npd_status,
                    ),
                )
                if npd_flag and npd_status == "demo" and npd_receipt:
                    rid = f"npd-{uuid.uuid4().hex[:12]}"
                    conn.execute(
                        """
                        INSERT INTO oltp.npd_receipts (
                            id, payout_id, tutor_id, tutor_inn, provider,
                            receipt_uuid, receipt_url, receipt_json_url, service_name,
                            amount_rub, status, error_message
                        ) VALUES (%s, %s, %s, %s, 'demo', %s, '', '', %s, %s, 'demo', '')
                        ON CONFLICT (payout_id) DO NOTHING
                        """,
                        (
                            rid,
                            pid,
                            tid,
                            eff_inn,
                            npd_receipt,
                            "Услуги репетитора «Вектор»",
                            amount,
                        ),
                    )
                self._insert_outbox(
                    conn,
                    topic="vektor.payments.ledger.v1",
                    partition_key=pid,
                    event_type="tutor.payout.requested",
                    user_id=uid,
                    role="tutor",
                    view="fees",
                    payload={
                        "payoutId": pid,
                        "tutorId": tid,
                        "amountRub": amount,
                        "method": method,
                        "provider": provider,
                        "antifraudHold": antifraud_hold,
                    },
                )
                p_row = conn.execute(
                    """
                    SELECT p.*, COALESCE(t.full_name, '') AS tutor_name
                    FROM oltp.payout_requests p
                    LEFT JOIN oltp.tutors t ON t.id = p.tutor_id
                    WHERE p.id = %s
                    """,
                    (pid,),
                ).fetchone()
                return {
                    "payout": self._admin_payout_row_to_dict(p_row),
                    "summary": self._pg_tutor_summary_on_conn(conn, uid, tutor_id=sum_tid),
                }
