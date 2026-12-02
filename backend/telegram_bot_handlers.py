"""Миксин входящих обновлений Telegram-бота: команды, контакт, deeplink и callback_query."""

from __future__ import annotations

from typing import Any

from databases.common import StorageError

from .telegram_bot_client import CONTACT_REQUEST_KEYBOARD, MAIN_REPLY_KEYBOARD


class TelegramBotHandlersMixin:
    """Обработчики входящих сообщений, контактов и inline-кнопок."""

    async def handle_update(self, update: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(update, dict):
            return {"handled": False, "kind": "invalid"}
        if isinstance(update.get("callback_query"), dict):
            return await self._handle_callback_query(update["callback_query"])
        msg = update.get("message") or update.get("edited_message")
        if isinstance(msg, dict):
            return await self._handle_message(msg)
        return {"handled": False, "kind": "ignored"}

    async def _handle_contact_message(
        self,
        contact: dict[str, Any],
        *,
        chat_id: str,
        tg_uid: str,
        tg_username: str,
        first_name: str,
    ) -> dict[str, Any]:
        contact_uid = str(contact.get("user_id") or "").strip()
        if contact_uid and tg_uid and contact_uid != tg_uid:
            await self._safe_send(
                chat_id,
                "⚠️ Отправьте, пожалуйста, именно <b>свой</b> контакт через кнопку «📱 Поделиться телефоном».",
            )
            return {"handled": True, "kind": "contact_mismatch"}
        raw_phone = str(contact.get("phone_number") or "")
        binding = self.db.upsert_telegram_binding(
            chat_id,
            telegram_user_id=tg_uid,
            telegram_username=tg_username,
            phone_digits=raw_phone,
            first_name=first_name,
        )
        adm_ptr = (
            self.db.consume_oauth_state_data(f"admtgchat:{chat_id}", "admin_telegram_bot_chat")
            if hasattr(self.db, "consume_oauth_state_data")
            else None
        )
        if adm_ptr:
            adm_tok = str(adm_ptr.get("codeVerifier") or "")
            ok_adm, reason_adm = self._mark_admin_bot_auth_verified(
                adm_tok,
                phone_digits=str(binding.get("phoneDigits") or ""),
                chat_id=chat_id,
                tg_uid=tg_uid,
                tg_username=tg_username,
                first_name=first_name,
            )
            if ok_adm:
                auth_rec = self.db.get_oauth_state_data(adm_tok, "admin_telegram_bot_auth")
                meta = self._parse_json_meta((auth_rec or {}).get("codeVerifier"))
                open_url = self._admin_bot_auth_open_url(adm_tok, meta)
                await self._send_admin_auth_confirmed(chat_id, str(binding.get("phoneDigits") or ""), open_url)
                return {"handled": True, "kind": "contact_admin_auth", "binding": binding}
            if reason_adm == "phone_mismatch":
                await self._safe_send(
                    chat_id,
                    "⚠️ Номер телефона этого Telegram-аккаунта не совпадает с номером, указанным для входа в админ-панель.",
                    reply_markup=MAIN_REPLY_KEYBOARD,
                )
                return {"handled": True, "kind": "contact_admin_mismatch", "binding": binding}
        chat_ptr = (
            self.db.consume_oauth_state_data(f"tgchat:{chat_id}", "telegram_bot_chat")
            if hasattr(self.db, "consume_oauth_state_data")
            else None
        )
        if chat_ptr and self._mark_bot_auth_verified(
            str(chat_ptr.get("codeVerifier") or ""),
            phone_digits=str(binding.get("phoneDigits") or ""),
            chat_id=chat_id,
            tg_uid=tg_uid,
            tg_username=tg_username,
            first_name=first_name,
        ):
            auth_tok = str(chat_ptr.get("codeVerifier") or "")
            auth_rec = self.db.get_oauth_state_data(auth_tok, "telegram_bot_auth")
            meta = self._parse_json_meta((auth_rec or {}).get("codeVerifier"))
            open_url = self._bot_auth_open_url(auth_tok, meta)
            await self._send_auth_confirmed(chat_id, str(binding.get("phoneDigits") or ""), open_url)
            return {"handled": True, "kind": "contact_auth", "binding": binding}
        linked_note = (
            "Аккаунт привязан автоматически! Теперь сюда будут приходить 4-значные коды входа и уведомления о занятиях."
            if binding.get("userId")
            else "Номер сохранён. Теперь при входе на сайте через Telegram по этому номеру код подтверждения придёт прямо в этот чат."
        )
        await self._safe_send(
            chat_id,
            f"📱 <b>Телефон +{self._esc(binding['phoneDigits'])} сохранён.</b>\n{linked_note}",
            reply_markup=MAIN_REPLY_KEYBOARD,
        )
        return {"handled": True, "kind": "contact", "binding": binding}

    def _remember_chat_auth_pointer(self, key: str, purpose: str, auth_tok: str) -> None:
        if hasattr(self.db, "upsert_oauth_state_by_key"):
            self.db.upsert_oauth_state_by_key(key, purpose, auth_tok, "", ttl_sec=600)

    async def _handle_start_admin_auth(
        self,
        auth_tok: str,
        *,
        chat_id: str,
        tg_uid: str,
        tg_username: str,
        first_name: str,
    ) -> dict[str, Any]:
        auth_rec = (
            self.db.get_oauth_state_data(auth_tok, "admin_telegram_bot_auth")
            if hasattr(self.db, "get_oauth_state_data")
            else None
        )
        if not auth_rec:
            await self._safe_send(
                chat_id,
                "⚠️ Ссылка для входа в админ-панель устарела. Вернитесь на сайт Вектор и запросите подтверждение ещё раз.",
                reply_markup=MAIN_REPLY_KEYBOARD,
            )
            return {"handled": True, "kind": "start_admin_auth_expired"}
        binding = self.db.get_telegram_binding_by_chat(chat_id)
        if binding and binding.get("phoneDigits"):
            ok_adm, reason_adm = self._mark_admin_bot_auth_verified(
                auth_tok,
                phone_digits=str(binding["phoneDigits"]),
                chat_id=chat_id,
                tg_uid=tg_uid,
                tg_username=tg_username,
                first_name=first_name,
            )
            if ok_adm:
                meta = self._parse_json_meta(auth_rec.get("codeVerifier"))
                open_url = self._admin_bot_auth_open_url(auth_tok, meta)
                await self._send_admin_auth_confirmed(chat_id, str(binding["phoneDigits"]), open_url)
                return {"handled": True, "kind": "start_admin_auth_verified", "binding": binding}
            if reason_adm == "phone_mismatch":
                self._remember_chat_auth_pointer(f"admtgchat:{chat_id}", "admin_telegram_bot_chat", auth_tok)
                await self._safe_send(
                    chat_id,
                    "⚠️ Привязанный к этому чату номер не совпадает с номером для входа в админ-панель. Нажмите «📱 Поделиться телефоном», чтобы обновить номер.",
                    reply_markup=CONTACT_REQUEST_KEYBOARD,
                )
                return {"handled": True, "kind": "start_admin_auth_mismatch", "binding": binding}
        self._remember_chat_auth_pointer(f"admtgchat:{chat_id}", "admin_telegram_bot_chat", auth_tok)
        await self._safe_send(
            chat_id,
            (
                "🛡️ <b>Вход в админ-панель Вектор</b>\n\n"
                "Нажмите кнопку <b>«📱 Поделиться телефоном»</b> ниже для подтверждения номера и доступа к админке."
            ),
            reply_markup=CONTACT_REQUEST_KEYBOARD,
        )
        return {"handled": True, "kind": "start_admin_auth_need_contact"}

    async def _handle_start_user_auth(
        self,
        auth_tok: str,
        *,
        chat_id: str,
        tg_uid: str,
        tg_username: str,
        first_name: str,
    ) -> dict[str, Any]:
        auth_rec = (
            self.db.get_oauth_state_data(auth_tok, "telegram_bot_auth")
            if hasattr(self.db, "get_oauth_state_data")
            else None
        )
        if not auth_rec:
            await self._safe_send(
                chat_id,
                "⚠️ Ссылка для входа устарела. Вернитесь на сайт Вектор и нажмите «Открыть в Telegram» ещё раз.",
                reply_markup=MAIN_REPLY_KEYBOARD,
            )
            return {"handled": True, "kind": "start_auth_expired"}
        binding = self.db.get_telegram_binding_by_chat(chat_id)
        if binding and binding.get("phoneDigits"):
            self._mark_bot_auth_verified(
                auth_tok,
                phone_digits=str(binding["phoneDigits"]),
                chat_id=chat_id,
                tg_uid=tg_uid,
                tg_username=tg_username,
                first_name=first_name,
            )
            meta = self._parse_json_meta(auth_rec.get("codeVerifier"))
            open_url = self._bot_auth_open_url(auth_tok, meta)
            await self._send_auth_confirmed(chat_id, str(binding["phoneDigits"]), open_url)
            return {"handled": True, "kind": "start_auth_verified", "binding": binding}
        self._remember_chat_auth_pointer(f"tgchat:{chat_id}", "telegram_bot_chat", auth_tok)
        await self._safe_send(
            chat_id,
            (
                "👋 <b>Вход в Вектор</b>\n\n"
                "Нажмите кнопку <b>«📱 Поделиться телефоном»</b> ниже — после этого бот сразу пришлёт ссылку обратно на сайт."
            ),
            reply_markup=CONTACT_REQUEST_KEYBOARD,
        )
        return {"handled": True, "kind": "start_auth_need_contact"}

    async def _handle_start_link(
        self,
        token: str,
        *,
        chat_id: str,
        tg_uid: str,
        tg_username: str,
        first_name: str,
    ) -> dict[str, Any]:
        uid = self.db.consume_telegram_link_token(token)
        if uid is None:
            await self._safe_send(
                chat_id,
                "⚠️ Ссылка привязки устарела или уже была использована. Запросите новую в профиле на сайте.",
                reply_markup=MAIN_REPLY_KEYBOARD,
            )
            return {"handled": True, "kind": "start_link_expired"}
        user = self.db.get_user_by_id(uid)
        binding = self.db.upsert_telegram_binding(
            chat_id,
            user_id=uid,
            telegram_user_id=tg_uid,
            telegram_username=tg_username,
            first_name=first_name,
        )
        if tg_uid and hasattr(self.db, "link_oauth_identity"):
            try:
                self.db.link_oauth_identity(uid, "telegram", f"tg:{tg_uid}")
            except Exception:
                pass
        uname = self._esc((user.display_name or user.username) if user else f"#{uid}")
        await self._safe_send(
            chat_id,
            (
                f"🎉 <b>Telegram привязан к аккаунту «{uname}»!</b>\n\n"
                "Теперь вы будете получать:\n"
                "• мгновенные уведомления о новых ставках и подтверждениях;\n"
                "• кнопки подтверждения уроков прямо здесь;\n"
                "• коды входа без СМС."
            ),
            reply_markup=MAIN_REPLY_KEYBOARD,
        )
        return {"handled": True, "kind": "start_link_ok", "userId": uid, "binding": binding}

    async def _handle_start_command(
        self,
        raw_text: str,
        *,
        chat_id: str,
        tg_uid: str,
        tg_username: str,
        first_name: str,
    ) -> dict[str, Any]:
        parts = raw_text.split(maxsplit=1)
        arg = parts[1].strip() if len(parts) > 1 else ""
        if arg.startswith("admauth_"):
            return await self._handle_start_admin_auth(
                arg[8:].strip(),
                chat_id=chat_id,
                tg_uid=tg_uid,
                tg_username=tg_username,
                first_name=first_name,
            )
        if arg.startswith("auth_"):
            return await self._handle_start_user_auth(
                arg[5:].strip(),
                chat_id=chat_id,
                tg_uid=tg_uid,
                tg_username=tg_username,
                first_name=first_name,
            )
        if arg.startswith("link_"):
            return await self._handle_start_link(
                arg[5:].strip(),
                chat_id=chat_id,
                tg_uid=tg_uid,
                tg_username=tg_username,
                first_name=first_name,
            )

        binding = self.db.get_telegram_binding_by_chat(chat_id)
        if binding and binding.get("userId"):
            user = self.db.get_user_by_id(int(binding["userId"]))
            uname = self._esc((user.display_name or user.username) if user else "")
            await self._safe_send(
                chat_id,
                f"👋 С возвращением, <b>{uname or self._esc(first_name)}</b>!\nВаш аккаунт Вектор подключён. Выберите действие в меню ниже.",
                reply_markup=MAIN_REPLY_KEYBOARD,
            )
        else:
            kb = {
                "keyboard": [
                    [{"text": "📱 Поделиться телефоном", "request_contact": True}],
                    [{"text": "🔎 Репетиторы"}, {"text": "❓ Помощь"}],
                ],
                "resize_keyboard": True,
            }
            await self._safe_send(
                chat_id,
                (
                    "👋 Привет! Это официальный бот <b>Вектор</b>.\n\n"
                    "Чтобы получать коды входа и пуши по занятиям:\n"
                    "1. Нажмите <b>«📱 Поделиться телефоном»</b> ниже, или\n"
                    f"2. Откройте <a href=\"{self._esc(self._site_url())}/student\">профиль на сайте</a> → «Привязать Telegram»."
                ),
                reply_markup=kb,
            )
        return {"handled": True, "kind": "start"}

    async def _handle_message(self, msg: dict[str, Any]) -> dict[str, Any]:
        chat = msg.get("chat") or {}
        chat_id = str(chat.get("id") or "").strip()
        if not chat_id:
            return {"handled": False, "kind": "no_chat"}

        from_user = msg.get("from") or {}
        tg_uid = str(from_user.get("id") or "")
        tg_username = str(from_user.get("username") or "").lstrip("@")
        first_name = str(from_user.get("first_name") or chat.get("first_name") or "")

        if isinstance(msg.get("contact"), dict):
            return await self._handle_contact_message(
                msg["contact"],
                chat_id=chat_id,
                tg_uid=tg_uid,
                tg_username=tg_username,
                first_name=first_name,
            )

        raw_text = str(msg.get("text") or "").strip()
        if not raw_text:
            return {"handled": False, "kind": "non_text"}

        # Обновляем метаданные существующей привязки (не затирая userId/phone)
        if self.db.get_telegram_binding_by_chat(chat_id):
            self.db.upsert_telegram_binding(
                chat_id,
                telegram_user_id=tg_uid,
                telegram_username=tg_username,
                first_name=first_name,
            )

        lower = raw_text.lower()
        cmd = lower.split()[0].split("@")[0] if raw_text.startswith("/") else ""

        if cmd == "/start":
            return await self._handle_start_command(
                raw_text,
                chat_id=chat_id,
                tg_uid=tg_uid,
                tg_username=tg_username,
                first_name=first_name,
            )

        if cmd == "/bookings" or raw_text == "📚 Мои заявки":
            return await self._cmd_bookings(chat_id)

        if cmd == "/tutors" or raw_text == "🔎 Репетиторы":
            query = raw_text[len(raw_text.split()[0]):].strip() if cmd == "/tutors" else ""
            return await self._cmd_tutors(chat_id, query)

        if cmd == "/balance" or raw_text == "💳 Баланс":
            return await self._cmd_balance(chat_id)

        if cmd == "/notify" or raw_text == "🔔 Уведомления":
            return await self._cmd_notify(chat_id)

        if cmd == "/unlink":
            removed = self.db.unlink_telegram_chat(chat_id)
            msg_out = (
                "🔓 Telegram отвязан от аккаунта Вектор."
                if removed
                else "ℹ️ Этот чат не привязан ни к одному аккаунту."
            )
            await self._safe_send(chat_id, msg_out, reply_markup={"remove_keyboard": True})
            return {"handled": True, "kind": "unlink", "unlinked": removed}

        await self._cmd_help(chat_id)
        return {"handled": True, "kind": "help"}

    async def _require_bound_user(self, chat_id: str) -> tuple[dict[str, Any], Any] | tuple[None, None]:
        binding = self.db.get_telegram_binding_by_chat(chat_id)
        if not binding or binding.get("userId") is None:
            await self._safe_send(
                chat_id,
                (
                    "🔗 Аккаунт ещё не привязан.\n"
                    f"Откройте <a href=\"{self._esc(self._site_url())}/student\">Настройки профиля</a> → «Подключить бота», "
                    "или поделитесь номером телефона через /start."
                ),
            )
            return None, None
        user = self.db.get_user_by_id(int(binding["userId"]))
        if not user:
            await self._safe_send(chat_id, "⚠️ Привязанный пользователь не найден. Подключите Telegram заново в профиле.")
            return None, None
        return binding, user

    async def _cmd_bookings(self, chat_id: str) -> dict[str, Any]:
        binding, user = await self._require_bound_user(chat_id)
        if not binding or not user:
            return {"handled": True, "kind": "bookings_unlinked"}

        stu_list = self.db.list_bookings(user.id, scope="student", limit=5)
        tut_list = self.db.list_bookings(user.id, scope="tutor", limit=5)

        if not stu_list and not tut_list:
            kb = {"inline_keyboard": [[{"text": "Подобрать репетитора", "url": f"{self._site_url()}/student#market"}]]}
            await self._safe_send(chat_id, "📭 У вас пока нет активных заявок на занятия.", reply_markup=kb)
            return {"handled": True, "kind": "bookings_empty"}

        status_ru = {
            "pending": "⏳ На рассмотрении",
            "countered": "💬 Встречная ставка",
            "accepted": "✅ Подтверждено",
            "completed": "🎓 Завершено",
            "declined": "❌ Отклонено",
            "cancelled": "🚫 Отменено",
            "refunded": "↩️ Возврат",
        }

        if tut_list:
            for bk in tut_list[:5]:
                st = str(bk.get("status") or "pending")
                bid = str(bk["id"])
                line = (
                    f"📥 <b>Заявка от ученика {self._esc(bk.get('studentName'))}</b>\n"
                    f"{self._esc(bk.get('subjectName'))} · {self._esc(bk.get('dayLabel'))}, {self._esc(bk.get('hour'))}\n"
                    f"Ставка: <b>{self._fmt_rub(bk.get('offerPrice'))}/ч</b> · {status_ru.get(st, st)}"
                )
                kb = None
                if st in ("pending", "countered"):
                    kb = {
                        "inline_keyboard": [
                            [
                                {"text": "✅ Подтвердить", "callback_data": f"bk:accept:{bid}"},
                                {"text": "❌ Отклонить", "callback_data": f"bk:decline:{bid}"},
                            ]
                        ]
                    }
                await self._safe_send(chat_id, line, reply_markup=kb)

        if stu_list:
            lines = ["📚 <b>Ваши отклики репетиторам:</b>"]
            for bk in stu_list[:5]:
                st = str(bk.get("status") or "pending")
                price = self._fmt_rub(bk.get("finalPrice") or bk.get("counterPrice") or bk.get("offerPrice") or 0)
                lines.append(
                    f"• <b>{self._esc(bk.get('tutorName'))}</b> ({self._esc(bk.get('subjectName'))}) — "
                    f"{self._esc(bk.get('dayLabel'))}, {self._esc(bk.get('hour'))} · {price} · {status_ru.get(st, st)}"
                )
            kb = {"inline_keyboard": [[{"text": "Открыть на сайте", "url": f"{self._site_url()}/student"}]]}
            await self._safe_send(chat_id, "\n".join(lines), reply_markup=kb)

        return {"handled": True, "kind": "bookings"}

    async def _cmd_tutors(self, chat_id: str, query: str) -> dict[str, Any]:
        tutors = self.db.list_tutors(subject=query or None, limit=5)
        if not tutors and query:
            # Мягкий фильтр по всем загруженным карточкам
            all_tutors = self.db.list_tutors(limit=50)
            ql = query.lower()
            tutors = [
                t for t in all_tutors
                if ql in str(t.get("subject") or "").lower()
                or ql in str(t.get("name") or "").lower()
                or ql in str(t.get("city") or "").lower()
            ][:5]
        if not tutors:
            await self._safe_send(chat_id, f"🔎 По запросу «{self._esc(query)}» репетиторов не найдено.")
            return {"handled": True, "kind": "tutors_empty"}

        lines = [f"🎓 <b>Репетиторы Вектор{f' · {self._esc(query)}' if query else ''}:</b>"]
        for t in tutors:
            name = self._esc(t.get("name") or t.get("fullName"))
            subj = self._esc(t.get("subjectName") or t.get("subject"))
            city = self._esc(t.get("city") or "Якутск")
            rate = self._fmt_rub(t.get("price") or t.get("baseRateRub") or 0)
            rating = t.get("rating", 4.9)
            lines.append(f"• <b>{name}</b> — {subj} ({city})\n  ★ {rating} · от {rate}/ч")
        kb = {"inline_keyboard": [[{"text": "Предложить свою ставку", "url": f"{self._site_url()}/student#market"}]]}
        await self._safe_send(chat_id, "\n".join(lines), reply_markup=kb)
        return {"handled": True, "kind": "tutors", "count": len(tutors)}

    async def _cmd_balance(self, chat_id: str) -> dict[str, Any]:
        binding, user = await self._require_bound_user(chat_id)
        if not binding or not user:
            return {"handled": True, "kind": "balance_unlinked"}

        wallet = self.db.get_wallet(user.id)
        lines = [
            "💳 <b>Кошелёк Вектор</b>",
            f"Доступный баланс: <b>{self._fmt_rub(wallet.get('balanceRub'))}</b>",
            f"Тариф: <code>{self._esc(wallet.get('planId') or 'trial5k')}</code>",
        ]
        try:
            tut = self.db.get_tutor_wallet_summary(user.id)
            if tut and (tut.get("availableRub") or tut.get("escrowFrozenRub") or tut.get("grossEarnedRub")):
                lines.extend(
                    [
                        "",
                        "🧑‍🏫 <b>Кабинет преподавателя:</b>",
                        f"К выводу (94%): <b>{self._fmt_rub(tut.get('availableRub'))}</b>",
                        f"В эскроу: <b>{self._fmt_rub(tut.get('escrowFrozenRub'))}</b>",
                    ]
                )
        except Exception:
            pass
        kb = {"inline_keyboard": [[{"text": "Управлять балансом", "url": f"{self._site_url()}/student"}]]}
        await self._safe_send(chat_id, "\n".join(lines), reply_markup=kb)
        return {"handled": True, "kind": "balance"}

    async def _cmd_notify(self, chat_id: str) -> dict[str, Any]:
        binding = self.db.get_telegram_binding_by_chat(chat_id)
        if not binding:
            binding = self.db.upsert_telegram_binding(chat_id)
        enabled = bool(binding.get("notificationsEnabled", True))
        state_txt = "🔔 <b>включены</b>" if enabled else "🔕 <b>выключены</b>"
        btn = (
            {"text": "🔕 Выключить уведомления", "callback_data": "tg:notify:off"}
            if enabled
            else {"text": "🔔 Включить уведомления", "callback_data": "tg:notify:on"}
        )
        await self._safe_send(
            chat_id,
            f"Уведомления о заявках и уроках сейчас {state_txt}.",
            reply_markup={"inline_keyboard": [[btn]]},
        )
        return {"handled": True, "kind": "notify"}

    async def _cmd_help(self, chat_id: str) -> None:
        text = (
            "🤖 <b>Команды бота Вектор</b>\n\n"
            "/start — привязать аккаунт или телефон\n"
            "/bookings — мои заявки и входящие ставки\n"
            "/tutors [предмет] — каталог репетиторов\n"
            "/balance — баланс кошелька и эскроу\n"
            "/notify — вкл/выкл пуш-уведомлений\n"
            "/unlink — отвязать Telegram от аккаунта\n"
            "/help — эта справка"
        )
        await self._safe_send(chat_id, text, reply_markup=MAIN_REPLY_KEYBOARD)

    async def _answer_cb_safe(self, cb_id: str, text: str = "", *, show_alert: bool = False) -> None:
        if self.client.enabled and cb_id:
            try:
                await self.client.answer_callback_query(cb_id, text=text, show_alert=show_alert)
            except Exception:
                pass

    async def _handle_callback_query(self, cb: dict[str, Any]) -> dict[str, Any]:
        cb_id = str(cb.get("id") or "")
        data = str(cb.get("data") or "").strip()
        msg = cb.get("message") or {}
        chat_id = str((msg.get("chat") or {}).get("id") or (cb.get("from") or {}).get("id") or "")
        message_id = msg.get("message_id")

        if data in ("tg:notify:on", "tg:notify:off"):
            enabled = data.endswith(":on")
            self.db.set_telegram_notifications(chat_id, enabled, by_user=False)
            state_txt = "🔔 <b>включены</b>" if enabled else "🔕 <b>выключены</b>"
            next_btn = (
                {"text": "🔕 Выключить уведомления", "callback_data": "tg:notify:off"}
                if enabled
                else {"text": "🔔 Включить уведомления", "callback_data": "tg:notify:on"}
            )
            if self.client.enabled:
                await self._answer_cb_safe(cb_id, "Уведомления включены" if enabled else "Уведомления выключены")
                if chat_id and message_id:
                    try:
                        await self.client.edit_message_text(
                            chat_id,
                            int(message_id),
                            f"Уведомления о заявках и уроках сейчас {state_txt}.",
                            reply_markup={"inline_keyboard": [[next_btn]]},
                        )
                    except Exception:
                        pass
            return {"handled": True, "kind": "cb_notify", "enabled": enabled}

        if data.startswith(("bk:accept:", "bk:decline:")):
            _, act, booking_id = data.split(":", 2)
            binding = self.db.get_telegram_binding_by_chat(chat_id)
            user = (
                self.db.get_user_by_id(int(binding["userId"]))
                if binding and binding.get("userId") is not None
                else None
            )
            if not user:
                await self._answer_cb_safe(cb_id, "Сначала привяжите аккаунт на сайте.", show_alert=True)
                return {"handled": True, "kind": "cb_unlinked"}

            try:
                res = self.db.transition_booking(
                    booking_id,
                    actor_user_id=user.id,
                    actor_role=user.role,
                    action=act,
                    allow_student_demo_accept=False,
                )
            except StorageError as exc:
                await self._answer_cb_safe(cb_id, exc.message, show_alert=True)
                return {"handled": True, "kind": "cb_error", "error": exc.code}

            bk = res["booking"]
            status_label = "✅ Занятие подтверждено!" if act == "accept" else "❌ Заявка отклонена"
            if act == "accept":
                self._publish_rt(
                    channel="student",
                    event_type="market.bid.accepted",
                    title="Преподаватель подтвердил занятие",
                    message=f"{bk['tutorName']} · {bk['dayLabel']}, {bk['hour']} ({bk['finalPrice']} ₽/ч)",
                    tutor_slug=str(bk["tutorId"]),
                    payload={"booking": bk, "bookingId": bk["id"]},
                )
            else:
                self._publish_rt(
                    channel="all",
                    event_type="market.bid.cancelled",
                    title="Преподаватель отклонил заявку",
                    message=f"{bk['tutorName']} · слот {bk['dayLabel']} {bk['hour']}",
                    tutor_slug=str(bk["tutorId"]),
                    payload={"booking": bk, "bookingId": bk["id"]},
                )

            if self.client.enabled:
                await self._answer_cb_safe(cb_id, status_label)
                if chat_id and message_id:
                    edited = (
                        f"{status_label}\n"
                        f"Ученик: <b>{self._esc(bk.get('studentName'))}</b>\n"
                        f"{self._esc(bk.get('subjectName'))} · {self._esc(bk.get('dayLabel'))}, {self._esc(bk.get('hour'))} · "
                        f"<b>{self._fmt_rub(bk.get('finalPrice') or bk.get('offerPrice'))}</b>"
                    )
                    try:
                        await self.client.edit_message_text(chat_id, int(message_id), edited)
                    except Exception:
                        pass

            await self.notify_booking_status(bk, str(bk.get("status") or ("accepted" if act == "accept" else "declined")))
            return {"handled": True, "kind": f"cb_{act}", "bookingId": booking_id}

        await self._answer_cb_safe(cb_id)
        return {"handled": False, "kind": "cb_unknown"}
