"""Миксин исходящих уведомлений Telegram-бота (OTP, заявки, уроки, чат, эскроу)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any


class TelegramBotNotificationsMixin:
    """Методы отправки пуш-уведомлений пользователям и администраторам."""

    def _student_notif_chat_id(self, student_user_id: int | None) -> str:
        if student_user_id is None:
            return ""
        binding = self.db.get_telegram_binding_by_user(int(student_user_id))
        if not binding or not binding.get("notificationsEnabled", True):
            return ""
        return str(binding.get("chatId") or "").strip()

    def resolve_user_notif_chat_id(self, user_id: int | None) -> str:
        """Возвращает Telegram chat_id пользователя, учитывая отключение уведомлений и fallback по подтверждённому телефону."""
        if user_id is None:
            return ""
        try:
            uid = int(user_id)
        except (TypeError, ValueError):
            return ""
        if uid <= 0:
            return ""
        binding = self.db.get_telegram_binding_by_user(uid)
        if binding is not None:
            if not binding.get("notificationsEnabled", True):
                return ""
            return str(binding.get("chatId") or "").strip()
        if hasattr(self.db, "get_user_by_id") and hasattr(self.db, "find_telegram_chat_by_phone"):
            user = self.db.get_user_by_id(uid)
            if user is not None and getattr(user, "phone", None) and bool(getattr(user, "contact_verified", False)):
                return str(self.db.find_telegram_chat_by_phone(user.phone, include_muted=False) or "").strip()
        return ""

    @staticmethod
    def _filter_https_inline_keyboard(rows: list[list[dict[str, str]]]) -> dict[str, Any] | None:
        clean_rows: list[list[dict[str, str]]] = []
        for row in rows:
            clean_row: list[dict[str, str]] = []
            for btn in row:
                url = btn.get("url")
                if url is not None and not str(url).strip().startswith("https://"):
                    continue
                clean_row.append(btn)
            if clean_row:
                clean_rows.append(clean_row)
        return {"inline_keyboard": clean_rows} if clean_rows else None

    async def send_otp_by_phone(self, phone_digits: str, code: str) -> bool:
        if not self.client.enabled:
            return False
        chat_id = self.db.find_telegram_chat_by_phone(phone_digits, include_muted=True)
        if not chat_id:
            return False
        text = (
            f"🔐 <b>Код подтверждения Вектор:</b> <code>{self._esc(code)}</code>\n\n"
            "Никому не передавайте этот код. Если вы не запрашивали вход — просто проигнорируйте сообщение."
        )
        return await self._safe_send(chat_id, text)

    async def send_admin_otp_by_phone(self, phone_digits: str, code: str) -> bool:
        if not self.client.enabled:
            return False
        chat_id = self.db.find_telegram_chat_by_phone(phone_digits, include_muted=True)
        if not chat_id:
            return False
        text = (
            f"🛡️ <b>Код входа в админ-панель Вектор:</b> <code>{self._esc(code)}</code>\n\n"
            "Никому не передавайте этот код. Если вы не запрашивали вход в админку — проигнорируйте сообщение."
        )
        return await self._safe_send(chat_id, text)

    async def notify_booking_created(self, booking: dict[str, Any]) -> bool:
        if not self.client.enabled:
            return False
        tutor_id = str(booking.get("tutorId") or "").strip()
        chat_id = self.db.find_telegram_chat_for_tutor(tutor_id)
        if not chat_id:
            return False
        bid = str(booking.get("id") or "")
        student = self._esc(booking.get("studentName") or "Ученик")
        subj = self._esc(booking.get("subjectName") or booking.get("subject") or "Занятие")
        exam = self._esc(booking.get("exam") or "ЕГЭ")
        fmt = self._esc(booking.get("format") or "Онлайн")
        day_lbl = self._esc(booking.get("dayLabel") or booking.get("dayIso") or "")
        hour = self._esc(booking.get("hour") or "16:00")
        offer = self._fmt_rub(booking.get("offerPrice") or 0)
        note = str(booking.get("note") or "").strip()
        lines = [
            "📩 <b>Новая ставка от ученика</b>",
            f"Ученик: <b>{student}</b>",
            f"Предмет: {subj} · {exam} · {fmt}",
            f"Время: <b>{day_lbl}, {hour}</b>",
            f"Ставка: <b>{offer}/ч</b>",
        ]
        if note:
            lines.append(f"Комментарий: <i>{self._esc(note)}</i>")
        kb = self._filter_https_inline_keyboard(
            [
                [
                    {"text": "✅ Подтвердить", "callback_data": f"bk:accept:{bid}"},
                    {"text": "❌ Отклонить", "callback_data": f"bk:decline:{bid}"},
                ],
                [{"text": "Открыть кабинет", "url": f"{self._site_url()}/tutor"}],
            ]
        )
        return await self._safe_send(chat_id, "\n".join(lines), reply_markup=kb)

    async def notify_booking_status(
        self,
        booking: dict[str, Any],
        status: str,
        *,
        counter_price: int | None = None,
    ) -> bool:
        if not self.client.enabled:
            return False
        chat_id = self._student_notif_chat_id(booking.get("studentUserId"))
        if not chat_id:
            return False
        tutor_name = self._esc(booking.get("tutorName") or "Преподаватель")
        subj = self._esc(booking.get("subjectName") or booking.get("subject") or "Занятие")
        day_lbl = self._esc(booking.get("dayLabel") or booking.get("dayIso") or "")
        hour = self._esc(booking.get("hour") or "16:00")
        st = (status or "").strip().lower()

        if st == "accepted":
            price = self._fmt_rub(booking.get("finalPrice") or booking.get("offerPrice") or 0)
            lines = [
                "✅ <b>Преподаватель подтвердил занятие!</b>",
                f"{tutor_name} · {subj}",
                f"Слот: <b>{day_lbl}, {hour}</b> · Ставка: <b>{price}/ч</b>",
            ]
            tm_url = str(booking.get("telemostUrl") or "").strip()
            if tm_url:
                lines.append(f"Видеокомната: {self._esc(tm_url)}")
            kb = self._filter_https_inline_keyboard(
                [[{"text": "Открыть «Учёбу»", "url": f"{self._site_url()}/student"}]]
            )
            return await self._safe_send(chat_id, "\n".join(lines), reply_markup=kb)

        if st == "countered":
            cp = self._fmt_rub(counter_price or booking.get("counterPrice") or 0)
            text = (
                f"💬 <b>Встречное предложение по цене</b>\n"
                f"{tutor_name} предложил(а) <b>{cp}/ч</b> за {subj} ({day_lbl}, {hour}).\n"
                f"Примите или измените ставку на сайте: {self._site_url()}/student"
            )
            return await self._safe_send(chat_id, text)

        if st in ("declined", "cancelled"):
            label = "Преподаватель отклонил заявку" if st == "declined" else "Заявка отменена"
            text = (
                f"ℹ️ <b>{label}</b>\n"
                f"{tutor_name} · {subj} ({day_lbl}, {hour}).\n"
                "Зарезервированные средства возвращены на баланс."
            )
            return await self._safe_send(chat_id, text)

        if st == "completed":
            text = (
                f"🎓 <b>Занятие завершено</b>\n"
                f"{tutor_name} · {subj}. Оплата с эскроу переведена преподавателю."
            )
            return await self._safe_send(chat_id, text)
        return False

    async def notify_admin_alert(self, title: str, body: str) -> bool:
        admin_chat = (self.settings.telegram.admin_chat_id or "").strip()
        if not self.client.enabled or not admin_chat:
            return False
        text = f"🛡 <b>{self._esc(title)}</b>\n{self._esc(body)}"
        return await self._safe_send(admin_chat, text)

    async def notify_lesson_reminder(
        self,
        booking: dict[str, Any],
        *,
        kind: str,
        recipient_role: str,
        chat_id: str | None = None,
    ) -> bool:
        if not self.client.enabled:
            return False
        is_tutor = (recipient_role or "").strip().lower() == "tutor"
        target_chat = str(chat_id or "").strip()
        if not target_chat:
            if is_tutor:
                target_chat = str(
                    self.db.find_telegram_chat_for_tutor(str(booking.get("tutorId") or "")) or ""
                ).strip()
            else:
                target_chat = self._student_notif_chat_id(booking.get("studentUserId"))
        if not target_chat:
            return False

        is_24h = (kind or "").strip() == "24h"
        hdr = (
            "⏰ <b>Напоминание о занятии (за 24 часа)</b>"
            if is_24h
            else "🔔 <b>Занятие начнётся через 1 час!</b>"
        )
        counterpart_label = "Ученик" if is_tutor else "Преподаватель"
        counterpart_name = (
            (booking.get("studentName") if is_tutor else booking.get("tutorName"))
            or counterpart_label
        )
        subj = self._esc(booking.get("subjectName") or booking.get("subject") or "Занятие")
        date_str = self._esc(booking.get("slotDate") or booking.get("dayIso") or booking.get("dayLabel") or "")
        hour = self._esc(booking.get("hour") or "16:00")
        tz = self._esc(booking.get("timezone") or "UTC+9")
        tm_url = str(booking.get("telemostUrl") or "").strip()

        lines = [
            hdr,
            f"{counterpart_label}: <b>{self._esc(counterpart_name)}</b>",
            f"Предмет: {subj}",
            f"Время: <b>{date_str}, {hour}</b> ({tz})",
        ]
        if tm_url:
            lines.append(f"Видеокомната: {self._esc(tm_url)}")
        buttons: list[list[dict[str, str]]] = [
            [
                {
                    "text": "Открыть кабинет" if is_tutor else "Открыть «Учёбу»",
                    "url": f"{self._site_url()}/{'tutor' if is_tutor else 'student'}",
                }
            ]
        ]
        if tm_url.startswith("https://"):
            tm_btn_text = "🎥 Войти в Телемост" if "telemost.yandex." in tm_url.lower() else "🎥 Войти на урок"
            buttons.append([{"text": tm_btn_text, "url": tm_url}])
        return await self._safe_send(
            target_chat,
            "\n".join(lines),
            reply_markup=self._filter_https_inline_keyboard(buttons),
        )

    async def notify_student_lesson_ping(
        self,
        *,
        tutor_id: str,
        student_name: str,
        subject_name: str,
        slot_label: str,
        message_text: str,
        telemost_url: str = "",
    ) -> bool:
        if not self.client.enabled:
            return False
        chat_id = str(self.db.find_telegram_chat_for_tutor(str(tutor_id or "").strip()) or "").strip()
        if not chat_id:
            return False
        stu = self._esc(student_name or "Ученик")
        subj = self._esc(subject_name or "Занятие")
        slot = self._esc(slot_label or "")
        msg_esc = self._esc(message_text or "")
        tm_url = str(telemost_url or "").strip()
        lines = [
            "🔔 <b>Уведомление от ученика через платформу Вектор</b>",
            f"Ученик: <b>{stu}</b>",
            f"Предмет: {subj}",
        ]
        if slot:
            lines.append(f"Ближайший урок: <b>{slot}</b>")
        if msg_esc:
            lines.append(f"Сообщение: <i>{msg_esc}</i>")
        if tm_url:
            lines.append(f"Видеокомната: {self._esc(tm_url)}")
        buttons: list[list[dict[str, str]]] = [
            [{"text": "Открыть кабинет", "url": f"{self._site_url()}/tutor"}]
        ]
        if tm_url.startswith("https://"):
            tm_btn_text = "🎥 Войти в Телемост" if "telemost.yandex." in tm_url.lower() else "🎥 Войти на урок"
            buttons.append([{"text": tm_btn_text, "url": tm_url}])
        return await self._safe_send(
            chat_id,
            "\n".join(lines),
            reply_markup=self._filter_https_inline_keyboard(buttons),
        )

    async def notify_tutor_lesson_ping(
        self,
        *,
        student_user_id: int,
        tutor_name: str,
        subject_name: str,
        slot_label: str,
        message_text: str,
        telemost_url: str = "",
    ) -> bool:
        if not self.client.enabled:
            return False
        chat_id = self._student_notif_chat_id(student_user_id)
        if not chat_id:
            return False
        tut = self._esc(tutor_name or "Преподаватель")
        subj = self._esc(subject_name or "Занятие")
        slot = self._esc(slot_label or "")
        msg_esc = self._esc(message_text or "")
        tm_url = str(telemost_url or "").strip()
        lines = [
            "🔔 <b>Напоминание от преподавателя через платформу Вектор</b>",
            f"Преподаватель: <b>{tut}</b>",
            f"Предмет: {subj}",
        ]
        if slot:
            lines.append(f"Ближайший урок: <b>{slot}</b>")
        if msg_esc:
            lines.append(f"Сообщение: <i>{msg_esc}</i>")
        if tm_url:
            lines.append(f"Видеокомната: {self._esc(tm_url)}")
        buttons: list[list[dict[str, str]]] = [
            [{"text": "Открыть кабинет", "url": f"{self._site_url()}/student"}]
        ]
        if tm_url.startswith("https://"):
            tm_btn_text = "🎥 Войти в Телемост" if "telemost.yandex." in tm_url.lower() else "🎥 Войти на урок"
            buttons.append([{"text": tm_btn_text, "url": tm_url}])
        return await self._safe_send(
            chat_id,
            "\n".join(lines),
            reply_markup=self._filter_https_inline_keyboard(buttons),
        )

    async def notify_video_link_updated(
        self,
        *,
        recipient_role: str,
        actor_name: str,
        subject_name: str,
        slot_label: str,
        telemost_url: str,
        provider_label: str = "Видеозвонок",
        join_button_label: str = "Войти на встречу",
        student_user_id: int | None = None,
        tutor_id: str = "",
    ) -> bool:
        if not self.client.enabled:
            return False
        tm_url = str(telemost_url or "").strip()
        if not tm_url.startswith(("http://", "https://")):
            return False
        is_tutor_recipient = str(recipient_role or "").strip().lower() == "tutor"
        chat_id = ""
        if is_tutor_recipient:
            if tutor_id:
                chat_id = str(self.db.find_telegram_chat_for_tutor(str(tutor_id).strip()) or "").strip()
        else:
            chat_id = self._student_notif_chat_id(student_user_id)
        if not chat_id:
            return False
        actor = self._esc(actor_name or ("Ученик" if is_tutor_recipient else "Преподаватель"))
        subj = self._esc(subject_name or "Занятие")
        slot = self._esc(slot_label or "")
        prov = self._esc(provider_label or "Видеозвонок")
        who_line = f"Ученик: <b>{actor}</b> обновил ссылку" if is_tutor_recipient else f"Преподаватель: <b>{actor}</b> обновил ссылку"
        lines = [
            "🎥 <b>Обновлена ссылка на видеовстречу — Вектор</b>",
            who_line,
            f"Предмет: {subj}",
        ]
        if slot:
            lines.append(f"Занятие: <b>{slot}</b>")
        lines.append(f"Сервис: {prov}")
        lines.append(f"Ссылка: {self._esc(tm_url)}")
        buttons: list[list[dict[str, str]]] = []
        if tm_url.startswith("https://"):
            buttons.append([{"text": f"🎥 {join_button_label}", "url": tm_url}])
        buttons.append([
            {
                "text": "Открыть кабинет" if is_tutor_recipient else "Открыть «Учёбу»",
                "url": f"{self._site_url()}/{'tutor' if is_tutor_recipient else 'student'}",
            }
        ])
        return await self._safe_send(
            chat_id,
            "\n".join(lines),
            reply_markup=self._filter_https_inline_keyboard(buttons),
        )

    async def notify_tutor_payment_reminder(
        self,
        *,
        student_user_id: int,
        tutor_name: str,
        subject_name: str,
        slot_label: str,
        amount_rub: int,
        message_text: str,
    ) -> bool:
        if not self.client.enabled:
            return False
        chat_id = self._student_notif_chat_id(student_user_id)
        if not chat_id:
            return False
        tut = self._esc(tutor_name or "Преподаватель")
        subj = self._esc(subject_name or "Занятие")
        slot = self._esc(slot_label or "")
        amt_txt = f"{int(amount_rub):,} ₽".replace(",", " ") if int(amount_rub or 0) > 0 else ""
        msg_esc = self._esc(message_text or "")
        lines = [
            "💳 <b>Напоминание об оплате урока в Вектор</b>",
            f"Преподаватель: <b>{tut}</b>",
            f"Предмет: {subj}",
        ]
        if slot:
            lines.append(f"Ближайший урок: <b>{slot}</b>")
        if amt_txt:
            lines.append(f"Сумма к оплате: <b>{self._esc(amt_txt)}</b>")
        if msg_esc:
            lines.append(f"Сообщение: <i>{msg_esc}</i>")
        buttons: list[list[dict[str, str]]] = [
            [{"text": "💳 Пополнить баланс", "url": f"{self._site_url()}/student"}]
        ]
        return await self._safe_send(
            chat_id,
            "\n".join(lines),
            reply_markup=self._filter_https_inline_keyboard(buttons),
        )

    async def notify_student_chat_message(
        self,
        *,
        tutor_id: str,
        tutor_user_id: int | None = None,
        student_name: str,
        subject_name: str = "",
        preview_text: str = "",
        thread_id: str = "",
    ) -> bool:
        if not self.client.enabled:
            return False
        chat_id = str(self.db.find_telegram_chat_for_tutor(str(tutor_id or "").strip()) or "").strip()
        if not chat_id and tutor_user_id is not None:
            chat_id = self._student_notif_chat_id(tutor_user_id)
        if not chat_id:
            return False
        stu = self._esc(student_name or "Ученик")
        subj = self._esc(subject_name or "")
        prev = self._esc(preview_text or "")
        lines = [
            "💬 <b>Новое сообщение от ученика</b>",
            f"Ученик: <b>{stu}</b>",
        ]
        if subj:
            lines.append(f"Предмет: {subj}")
        if prev:
            lines.append(f"Сообщение: <i>{prev}</i>")
        buttons: list[list[dict[str, str]]] = [
            [{"text": "💬 Ответить в «Общении»", "url": f"{self._site_url()}/tutor#tutor-comm"}]
        ]
        return await self._safe_send(
            chat_id,
            "\n".join(lines),
            reply_markup=self._filter_https_inline_keyboard(buttons),
        )

    async def notify_unanswered_chat_message(
        self,
        *,
        recipient_role: str,
        tutor_id: str = "",
        tutor_user_id: int | None = None,
        student_user_id: int | None = None,
        sender_name: str,
        subject_name: str = "",
        preview_text: str = "",
        unread_count: int = 1,
        wait_minutes: int = 1,
        thread_id: str = "",
    ) -> bool:
        if not self.client.enabled:
            return False
        role_norm = "tutor" if str(recipient_role or "").strip().lower() == "tutor" else "student"
        chat_id = ""
        if role_norm == "tutor":
            chat_id = str(self.db.find_telegram_chat_for_tutor(str(tutor_id or "").strip()) or "").strip()
            if not chat_id and tutor_user_id is not None:
                chat_id = self._student_notif_chat_id(tutor_user_id)
        else:
            chat_id = self._student_notif_chat_id(student_user_id)
        if not chat_id:
            return False

        is_tutor = role_norm == "tutor"
        default_sender = "Ученик" if is_tutor else "Преподаватель"
        sender_esc = self._esc(sender_name or default_sender)
        subj_esc = self._esc(subject_name or "")
        prev_esc = self._esc(preview_text or "")
        cnt = max(1, int(unread_count or 1))
        wait_m = max(1, int(wait_minutes or 1))

        lines = [
            (
                "⏰ <b>Ученик ждёт ответа в чате Вектор</b>"
                if is_tutor
                else "⏰ <b>Преподаватель ждёт ответа в чате Вектор</b>"
            ),
            f"{'Ученик' if is_tutor else 'Преподаватель'}: <b>{sender_esc}</b>",
        ]
        if subj_esc:
            lines.append(f"Предмет: {subj_esc}")
        if cnt > 1:
            lines.append(f"Непрочитанных сообщений: <b>{cnt}</b>")
        if prev_esc:
            prev_label = "Последнее сообщение" if cnt > 1 else "Сообщение"
            lines.append(f"{prev_label}: <i>{prev_esc}</i>")
        lines.append(f"Сообщение не прочитано более {wait_m} мин.")

        target_url = f"{self._site_url()}{'/tutor#tutor-comm' if is_tutor else '/student#home'}"
        buttons: list[list[dict[str, str]]] = [
            [{"text": "💬 Ответить в «Общении»", "url": target_url}]
        ]
        return await self._safe_send(
            chat_id,
            "\n".join(lines),
            reply_markup=self._filter_https_inline_keyboard(buttons),
        )

    async def notify_tutor_payout_captured(
        self,
        booking: dict[str, Any],
        *,
        payout_rub: int,
        fee_rub: int,
        sbp_fee_rub: int,
    ) -> bool:
        if not self.client.enabled:
            return False
        chat_id = self.db.find_telegram_chat_for_tutor(str(booking.get("tutorId") or ""))
        if not chat_id:
            return False
        student = self._esc(booking.get("studentName") or "Ученик")
        subj = self._esc(booking.get("subjectName") or booking.get("subject") or "Занятие")
        date_str = self._esc(booking.get("slotDate") or booking.get("dayIso") or "")
        hour = self._esc(booking.get("hour") or "16:00")
        text = (
            "💰 <b>Урок завершён — средства зачислены</b>\n"
            f"Ученик: <b>{student}</b> · {subj} ({date_str}, {hour})\n"
            f"На баланс (94%): <b>{self._fmt_rub(payout_rub)}</b>\n"
            f"Удержано: {self._fmt_rub(fee_rub)} (сервис 5%) + {self._fmt_rub(sbp_fee_rub)} (СБП 1%)"
        )
        kb = self._filter_https_inline_keyboard(
            [[{"text": "Открыть кабинет", "url": f"{self._site_url()}/tutor"}]]
        )
        return await self._safe_send(chat_id, text, reply_markup=kb)

    async def notify_booking_expired(
        self,
        booking: dict[str, Any],
        *,
        refunded_rub: int,
        reason: str = "expired",
    ) -> bool:
        if not self.client.enabled:
            return False
        chat_id = self._student_notif_chat_id(booking.get("studentUserId"))
        if not chat_id:
            return False
        tutor_name = self._esc(booking.get("tutorName") or "Преподаватель")
        subj = self._esc(booking.get("subjectName") or booking.get("subject") or "Занятие")
        date_str = self._esc(booking.get("slotDate") or booking.get("dayIso") or "")
        hour = self._esc(booking.get("hour") or "16:00")
        why = (
            "Время выбранного слота уже наступило."
            if reason == "slot_passed"
            else "Преподаватель не успел ответить в срок действия заявки."
        )
        lines = [
            "⌛ <b>Заявка автоматически отменена</b>",
            f"{tutor_name} · {subj} ({date_str}, {hour})",
            why,
        ]
        if int(refunded_rub or 0) > 0:
            lines.append(f"Зарезервированные <b>{self._fmt_rub(refunded_rub)}</b> (100%) возвращены на баланс.")
        kb = self._filter_https_inline_keyboard(
            [[{"text": "Подобрать другого репетитора", "url": f"{self._site_url()}/student#market"}]]
        )
        return await self._safe_send(chat_id, "\n".join(lines), reply_markup=kb)

    async def notify_subscription_expiry_reminder(
        self,
        *,
        user_id: int,
        plan_id: str,
        plan_name: str,
        price_rub: int,
        expires_at_iso: str,
        kind: str,
        chat_id: str | None = None,
        rule: dict[str, Any] | None = None,
    ) -> bool:
        """Отправляет в Telegram напоминание об окончании подписки «Вектор ИИ» (учитывая правила админки)."""
        if not self.client.enabled:
            return False
        target_chat = str(chat_id or "").strip() or self.resolve_user_notif_chat_id(user_id)
        if not target_chat:
            return False

        clean_plan = str(plan_id or "start").strip().lower()
        if clean_plan not in {"start", "pro", "ultra"}:
            clean_plan = "start"
        raw_plan_name = str(plan_name or clean_plan).strip() or clean_plan
        p_name = self._esc(raw_plan_name)
        price_raw = self._fmt_rub(price_rub)
        price_txt = self._esc(price_raw)

        exp_label = str(expires_at_iso or "").strip()
        if exp_label:
            norm_exp = exp_label[:-1] + "+00:00" if exp_label.endswith("Z") else exp_label
            try:
                exp_dt = datetime.fromisoformat(norm_exp)
                if exp_dt.tzinfo is None:
                    exp_dt = exp_dt.replace(tzinfo=timezone.utc)
                msk_dt = exp_dt.astimezone(timezone(timedelta(hours=3)))
                exp_label = msk_dt.strftime("%d.%m.%Y в %H:%M МСК")
            except ValueError:
                pass

        renew_url = f"{self._site_url()}/teacher-agent?sub_renew={clean_plan}"
        eff_kind = str(kind or "expired").strip().lower()

        if isinstance(rule, dict):
            from .teacher_agent.store_notifications import render_notification_template

            vars_map = {
                "plan": raw_plan_name,
                "price": price_raw,
                "expiresAt": exp_label,
                "renewUrl": renew_url,
                "site": self._site_url(),
            }
            rendered_title = render_notification_template(rule.get("titleTemplate") or "", vars_map).strip()
            rendered_body = render_notification_template(rule.get("bodyTemplate") or "", vars_map).strip()
            btn_text = render_notification_template(rule.get("buttonText") or "", vars_map).strip()
            btn_url_raw = str(rule.get("buttonUrl") or "").strip()
            btn_url = render_notification_template(btn_url_raw or renew_url, vars_map).strip()
            if btn_url.startswith("/"):
                btn_url = f"{self._site_url()}{btn_url}"

            lines: list[str] = []
            if rendered_title:
                lines.append(f"<b>{self._esc(rendered_title)}</b>")
            if rendered_body:
                lines.append(self._esc(rendered_body))
            reply_markup: dict[str, Any] | None = None
            if btn_text and btn_url:
                if btn_url.startswith("https://"):
                    reply_markup = self._filter_https_inline_keyboard([[{"text": btn_text, "url": btn_url}]])
                else:
                    lines.append(f"{self._esc(btn_text)}: {self._esc(btn_url)}")
            return await self._safe_send(target_chat, "\n".join(lines), reply_markup=reply_markup)

        if eff_kind == "3d":
            lines = [
                f"⏳ <b>Подписка «Вектор ИИ · {p_name}» истекает через 3 дня</b>",
                f"Действует до: <b>{self._esc(exp_label)}</b>",
                f"Продлите заранее ({price_txt}/мес) — новые 30 дней добавятся к текущему сроку без потери оставшихся дней.",
            ]
        elif eff_kind == "24h":
            lines = [
                f"⏰ <b>Осталось меньше суток до окончания подписки «Вектор ИИ · {p_name}»</b>",
                f"Действует до: <b>{self._esc(exp_label)}</b>",
                f"Продлите подписку ({price_txt}/мес), чтобы сохранить доступ ко всем ИИ-моделям без перерыва.",
            ]
        else:
            lines = [
                f"🔔 <b>Срок подписки «Вектор ИИ · {p_name}» закончился</b>",
                "Доступ переведён на тариф «Бесплатный» (GigaChat 3).",
                f"Продлите «{p_name}» ({price_txt}/мес) в 1 клик, чтобы сразу вернуть все модели и квоты.",
            ]

        reply_markup = None
        if renew_url.startswith("https://"):
            reply_markup = {
                "inline_keyboard": [[{"text": f"🔄 Продлить «{raw_plan_name}»", "url": renew_url}]]
            }
        else:
            lines.append(f"Продлить подписку: {self._esc(renew_url)}")
        return await self._safe_send(target_chat, "\n".join(lines), reply_markup=reply_markup)

    async def send_custom_notification(
        self,
        chat_id: str,
        *,
        title: str,
        body: str,
        button_text: str = "",
        button_url: str = "",
    ) -> bool:
        """Отправляет произвольное уведомление админа конкретному Telegram-чату."""
        if not self.client.enabled:
            return False
        target_chat = str(chat_id or "").strip()
        if not target_chat:
            return False
        clean_title = str(title or "").strip()
        clean_body = str(body or "").strip()
        lines: list[str] = []
        if clean_title:
            lines.append(f"<b>{self._esc(clean_title)}</b>")
        if clean_body:
            lines.append(self._esc(clean_body))
        if not lines:
            return False
        btn_txt = str(button_text or "").strip()[:64]
        raw_url = str(button_url or "").strip()[:500]
        if raw_url.startswith("/"):
            raw_url = f"{self._site_url()}{raw_url}"
        reply_markup: dict[str, Any] | None = None
        if btn_txt and raw_url:
            if raw_url.startswith("https://"):
                reply_markup = self._filter_https_inline_keyboard([[{"text": btn_txt, "url": raw_url}]])
            else:
                lines.append(f"{self._esc(btn_txt)}: {self._esc(raw_url)}")
        return await self._safe_send(target_chat, "\n\n".join(lines), reply_markup=reply_markup)
