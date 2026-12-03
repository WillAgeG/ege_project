"""Тесты Telegram-бота, webhook-команд, OTP-доставки, Login Widget и пушей по заявкам."""

import hashlib
import hmac
import json
from pathlib import Path
import re
import time

from fastapi.testclient import TestClient
import httpx

from backend.config import AIConfig, GoogleOAuthConfig, Settings, TelegramAuthConfig
from backend.main import create_app
from tests.pg_test_utils import get_test_pg_url


def _make_tg_settings(
    tmp_path: Path,
    *,
    dev_demo_mode: bool = True,
    bot_username: str = "vektor_ege_bot",
    bot_token: str = "123456:TESTTOKEN",
    webhook_secret: str = "wh-secret-42",
    admin_chat_id: str = "",
) -> Settings:
    return Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / "tg_test"),
        env="production" if not dev_demo_mode else "development",
        dev_demo_mode=dev_demo_mode,
        ai=AIConfig(None, None, None, None, None),
        google=GoogleOAuthConfig(None, None),
        telegram=TelegramAuthConfig(
            bot_username=bot_username,
            bot_token=bot_token,
            webhook_secret=webhook_secret,
            admin_chat_id=admin_chat_id or None,
        ),
        public_base_url="https://vektor-ege.example.com",
    )


def _install_mock_tg_http(app, recorded: list[tuple[str, dict]]) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit("/", 1)[-1]
        try:
            body = json.loads(request.content.decode("utf-8") or "{}")
        except Exception:
            body = {}
        recorded.append((method, body))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": len(recorded), "text": body.get("text", "")}})

    old_http = app.state.http
    app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return old_http


def _sign_login_widget(payload: dict, bot_token: str) -> dict:
    pairs = [f"{k}={payload[k]}" for k in sorted(payload.keys()) if payload[k] not in (None, "")]
    secret_key = hashlib.sha256(bot_token.encode("utf-8")).digest()
    sig = hmac.new(secret_key, "\n".join(pairs).encode("utf-8"), hashlib.sha256).hexdigest()
    return {**payload, "hash": sig}


def test_telegram_link_token_and_webhook_commands(tmp_path: Path) -> None:
    app = create_app(_make_tg_settings(tmp_path / "commands"))
    sent_calls: list[tuple[str, dict]] = []
    with TestClient(app) as client:
        _install_mock_tg_http(app, sent_calls)

        # Регистрируем ученика и запрашиваем deep-link токен
        assert client.post(
            "/api/auth/register",
            json={"username": "tg_stu", "password": "secret123", "displayName": "Айана Т."},
        ).status_code == 200
        st0 = client.get("/api/telegram/status").json()
        assert st0["linked"] is False and st0["botUsername"] == "vektor_ege_bot"

        r_tok = client.post("/api/telegram/link-token")
        assert r_tok.status_code == 200
        tok_data = r_tok.json()
        token = tok_data["token"]
        assert tok_data["deepLink"] == f"https://t.me/vektor_ege_bot?start=link_{token}"

        # Неверный секрет webhook -> 403
        r_bad_sec = client.post(
            "/api/telegram/webhook",
            headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
            json={"update_id": 1, "message": {"chat": {"id": 5001}, "text": "/start"}},
        )
        assert r_bad_sec.status_code == 403

        hdr = {"X-Telegram-Bot-Api-Secret-Token": "wh-secret-42"}
        # Привязываем чат командой /start link_<token>
        r_start = client.post(
            "/api/telegram/webhook",
            headers=hdr,
            json={
                "update_id": 2,
                "message": {
                    "chat": {"id": 5001, "type": "private", "first_name": "Айана"},
                    "from": {"id": 5001, "username": "ayana_ege", "first_name": "Айана"},
                    "text": f"/start link_{token}",
                },
            },
        )
        assert r_start.status_code == 200
        assert r_start.json()["kind"] == "start_link_ok"

        st1 = client.get("/api/telegram/status").json()
        assert st1["linked"] is True
        assert st1["binding"]["chatId"] == "5001"
        assert st1["binding"]["telegramUsername"] == "ayana_ege"

        # Проверяем минимальное меню команд и 3 кнопки без устаревшего trial5k
        from backend.telegram_bot_client import BOT_COMMANDS, MAIN_REPLY_KEYBOARD

        assert [c["command"] for c in BOT_COMMANDS] == ["start", "notify", "site", "help"]
        kb_texts = [btn["text"] for row in MAIN_REPLY_KEYBOARD["keyboard"] for btn in row]
        assert kb_texts == ["🔔 Уведомления", "🌐 Сайт", "❓ Помощь"]

        for uid_num, cmd_text, exp_kind in (
            (3, "/site", "site"),
            (4, "🌐 Сайт", "site"),
            (5, "/notify", "notify"),
            (6, "🔔 Уведомления", "notify"),
            (7, "/help", "help"),
            (8, "❓ Помощь", "help"),
            (9, "/balance", "menu"),
            (10, "💳 Баланс", "menu"),
            (11, "/bookings", "menu"),
            (12, "/tutors", "menu"),
            (13, "🔎 Репетиторы", "menu"),
            (14, "📚 Мои заявки", "menu"),
        ):
            r_cmd = client.post(
                "/api/telegram/webhook",
                headers=hdr,
                json={"update_id": uid_num, "message": {"chat": {"id": 5001}, "from": {"id": 5001}, "text": cmd_text}},
            )
            assert r_cmd.status_code == 200
            assert r_cmd.json()["kind"] == exp_kind

        r_cb_off = client.post(
            "/api/telegram/webhook",
            headers=hdr,
            json={
                "update_id": 15,
                "callback_query": {
                    "id": "cb-off-1",
                    "from": {"id": 5001},
                    "message": {"message_id": 99, "chat": {"id": 5001}},
                    "data": "tg:notify:off",
                },
            },
        )
        assert r_cb_off.status_code == 200
        st_muted = client.get("/api/telegram/status").json()
        assert st_muted["binding"]["notificationsEnabled"] is False
        assert "notificationsMutedUntil" not in st_muted["binding"]

        r_unlink = client.post(
            "/api/telegram/webhook",
            headers=hdr,
            json={"update_id": 16, "message": {"chat": {"id": 5001}, "from": {"id": 5001}, "text": "/unlink"}},
        )
        assert r_unlink.status_code == 200 and r_unlink.json()["unlinked"] is True
        assert client.get("/api/telegram/status").json()["linked"] is False
        assert any(m == "sendMessage" and "Telegram привязан" in p["text"] for m, p in sent_calls)
        assert any(m == "sendMessage" and "@willagex" in p["text"] and "https://t.me/willagex" in p["text"] for m, p in sent_calls)
        assert any(m == "sendMessage" and "https://vektor-ege.example.com" in p["text"] for m, p in sent_calls)
        assert any(m == "editMessageText" and "выключены" in p["text"] for m, p in sent_calls)
        assert all("trial5k" not in str(p.get("text", "")).lower() for _, p in sent_calls)
        assert all("год" not in str(p.get("text", "")).lower() and "365" not in str(p.get("text", "")) for _, p in sent_calls)


def test_telegram_contact_share_and_real_otp_delivery(tmp_path: Path) -> None:
    app = create_app(_make_tg_settings(tmp_path / "otp_bot", dev_demo_mode=False))
    sent_calls: list[tuple[str, dict]] = []
    with TestClient(app) as client:
        _install_mock_tg_http(app, sent_calls)
        hdr = {"X-Telegram-Bot-Api-Secret-Token": "wh-secret-42"}

        # Пользователь делится контактом в Telegram
        r_contact = client.post(
            "/api/telegram/webhook",
            headers=hdr,
            json={
                "update_id": 10,
                "message": {
                    "chat": {"id": 7701, "type": "private", "first_name": "Тимур"},
                    "from": {"id": 7701, "username": "timur_ege", "first_name": "Тимур"},
                    "contact": {"phone_number": "8 (914) 210-05-88", "user_id": 7701},
                },
            },
        )
        assert r_contact.status_code == 200
        assert r_contact.json()["binding"]["phoneDigits"] == "79142100588"

        # Запрашиваем OTP по телефону через канал Telegram в prod-режиме (без demoCode в HTTP-ответе)
        r_send = client.post(
            "/api/auth/phone/send",
            json={"phone": "+7 (914) 210-05-88", "country": "RU", "channel": "tg", "mode": "login"},
        )
        assert r_send.status_code == 200
        send_json = r_send.json()
        assert send_json["deliveredViaBot"] is True
        assert "demoCode" not in send_json

        otp_msgs = [p["text"] for m, p in sent_calls if m == "sendMessage" and str(p["chat_id"]) == "7701" and "Код подтверждения" in p["text"]]
        assert len(otp_msgs) == 1
        match = re.search(r"<code>(\d{4})</code>", otp_msgs[0])
        assert match is not None
        delivered_code = match.group(1)
        assert delivered_code not in ("4829", "7391")

        # Вводим код, пришедший в бота -> успешный вход
        r_ver = client.post(
            "/api/auth/phone/verify",
            json={
                "phone": "+7 (914) 210-05-88",
                "country": "RU",
                "channel": "tg",
                "code": delivered_code,
                "authProvider": "telegram",
            },
        )
        assert r_ver.status_code == 200
        assert "pvm_session" in client.cookies


def test_telegram_booking_push_and_inline_accept(tmp_path: Path) -> None:
    app = create_app(_make_tg_settings(tmp_path / "booking_push", dev_demo_mode=False))
    sent_calls: list[tuple[str, dict]] = []
    hdr = {"X-Telegram-Bot-Api-Secret-Token": "wh-secret-42"}

    with TestClient(app) as client:
        _install_mock_tg_http(app, sent_calls)

        # 1. Преподаватель регистрируется, создаёт анкету и привязывает чат 9001
        assert client.post(
            "/api/auth/register",
            json={"username": "tut_tg_owner", "password": "secret123", "displayName": "Анна С.", "role": "tutor"},
        ).status_code == 200
        tut_session = client.cookies.get("pvm_session")
        r_prof = client.put(
            "/api/tutor/profile",
            json={
                "name": "Анна Соколова (ТГ)",
                "subject": "eng",
                "subjectName": "Английский язык",
                "city": "Якутск",
                "timezone": "UTC+9",
                "price": 1200,
                "telegram": "@anna_sokolova_ege",
            },
        )
        assert r_prof.status_code == 200
        tutor_id = r_prof.json()["tutor"]["id"]

        tut_tok = client.post("/api/telegram/link-token").json()["token"]
        assert client.post(
            "/api/telegram/webhook",
            headers=hdr,
            json={
                "update_id": 20,
                "message": {
                    "chat": {"id": 9001},
                    "from": {"id": 9001, "username": "anna_sokolova_ege", "first_name": "Анна"},
                    "text": f"/start link_{tut_tok}",
                },
            },
        ).status_code == 200

        # 2. Переключаемся на сессию ученика: регистрируемся, привязываем чат 9002 и предлагаем ставку
        client.cookies.clear()
        assert client.post(
            "/api/auth/register",
            json={"username": "stu_tg_bid", "password": "secret123", "displayName": "Миша П."},
        ).status_code == 200
        stu_session = client.cookies.get("pvm_session")
        stu_tok = client.post("/api/telegram/link-token").json()["token"]
        assert client.post(
            "/api/telegram/webhook",
            headers=hdr,
            json={
                "update_id": 21,
                "message": {
                    "chat": {"id": 9002},
                    "from": {"id": 9002, "username": "misha_ege", "first_name": "Миша"},
                    "text": f"/start link_{stu_tok}",
                },
            },
        ).status_code == 200

        stu_uid = client.get("/api/me").json()["user"]["id"]
        app.state.db.topup_wallet(stu_uid, amount_rub=5000, method="sbp")
        r_bk = client.post(
            "/api/bookings",
            json={
                "tutorId": tutor_id,
                "tutorName": "Анна Соколова (ТГ)",
                "subject": "eng",
                "subjectName": "Английский язык",
                "dayIso": "2026-11-28",
                "hour": "18:00",
                "offerPrice": 1200,
                "note": "Нужен разбор эссе",
            },
        )
        assert r_bk.status_code == 200
        booking_id = r_bk.json()["booking"]["id"]

        # Преподаватель получил пуш с inline-кнопками
        tut_pushes = [p for m, p in sent_calls if m == "sendMessage" and str(p["chat_id"]) == "9001" and "Новая ставка от ученика" in p["text"]]
        assert len(tut_pushes) == 1
        assert tut_pushes[0]["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == f"bk:accept:{booking_id}"

        # 3. Преподаватель нажимает «Подтвердить» прямо в боте (webhook без куки)
        client.cookies.clear()
        r_accept_cb = client.post(
            "/api/telegram/webhook",
            headers=hdr,
            json={
                "update_id": 22,
                "callback_query": {
                    "id": "cb-acc-1",
                    "from": {"id": 9001},
                    "message": {"message_id": 333, "chat": {"id": 9001}},
                    "data": f"bk:accept:{booking_id}",
                },
            },
        )
        assert r_accept_cb.status_code == 200 and r_accept_cb.json()["kind"] == "cb_accept"

        # Заявка стала accepted в БД, а ученик получил пуш со ссылкой Телемост
        client.cookies.set("pvm_session", stu_session)
        bookings = client.get("/api/bookings").json()["bookings"]
        assert any(b["id"] == booking_id and b["status"] == "accepted" for b in bookings)
        client.cookies.set("pvm_session", tut_session)
        assert any(b["id"] == booking_id and b["status"] == "accepted" for b in client.get("/api/bookings?scope=tutor").json()["bookings"])
        stu_pushes = [p for m, p in sent_calls if m == "sendMessage" and str(p["chat_id"]) == "9002" and "подтвердил занятие" in p["text"]]
        assert len(stu_pushes) == 1 and "telemost.yandex" in stu_pushes[0]["text"]


def test_telegram_login_widget_hmac_and_152fz(tmp_path: Path) -> None:
    app = create_app(_make_tg_settings(tmp_path / "login_widget", bot_token="123456:TESTTOKEN"))
    with TestClient(app) as client:
        valid_payload = _sign_login_widget(
            {
                "id": 884422,
                "first_name": "Айтал",
                "username": "aytal_tg",
                "auth_date": int(time.time()),
            },
            "123456:TESTTOKEN",
        )
        r_bad = client.post("/api/auth/telegram/login", json={**valid_payload, "hash": "0" * 64})
        assert r_bad.status_code == 403

        r_old = client.post(
            "/api/auth/telegram/login",
            json=_sign_login_widget({"id": 884422, "first_name": "Айтал", "auth_date": int(time.time()) - 200000}, "123456:TESTTOKEN"),
        )
        assert r_old.status_code == 400

        r_ok = client.post("/api/auth/telegram/login", json=valid_payload)
        assert r_ok.status_code == 200
        assert r_ok.json()["user"]["authProvider"] == "telegram"
        assert "pvm_session" in client.cookies

        # 152-ФЗ экспорт включает telegramBinding, а удаление удаляет привязку
        exp = client.get("/api/me/export").json()
        assert exp["telegramBinding"] is not None
        assert exp["telegramBinding"]["telegramUsername"] == "aytal_tg"

        assert client.delete("/api/me").status_code == 200
        assert app.state.db.get_telegram_binding_by_chat("884422") is None


def test_telegram_login_callback_redirect_and_role(tmp_path: Path) -> None:
    app = create_app(_make_tg_settings(tmp_path / "tg_callback", bot_token="123456:TESTTOKEN"))
    with TestClient(app) as client:
        signed_tutor = _sign_login_widget(
            {
                "id": 995511,
                "first_name": "Марина",
                "username": "marina_ege",
                "auth_date": int(time.time()),
            },
            "123456:TESTTOKEN",
        )
        # 1. Валидный GET callback с role=tutor & next=/tutor#tutor-profile
        r_ok = client.get(
            "/api/auth/telegram/callback",
            params={**signed_tutor, "role": "tutor", "next": "/tutor#tutor-profile"},
            follow_redirects=False,
        )
        assert r_ok.status_code == 302
        assert r_ok.headers["location"] == "/tutor#tutor-profile"
        assert "pvm_session" in client.cookies
        me_u = client.get("/api/me").json()["user"]
        assert me_u["role"] == "tutor"
        assert me_u["authProvider"] == "telegram"
        assert client.get("/api/telegram/status").json()["linked"] is True

        # 2. Открытый редирект сбрасывается на /tutor (для tutor) и неверная подпись / просрочка редиректят с auth_error
        r_open = client.get(
            "/api/auth/telegram/callback",
            params={**signed_tutor, "role": "tutor", "next": "https://evil.com/steal"},
            follow_redirects=False,
        )
        assert r_open.status_code == 302
        assert r_open.headers["location"] == "/tutor"

        r_bad = client.get(
            "/api/auth/telegram/callback",
            params={**signed_tutor, "hash": "0" * 64, "role": "tutor", "next": "/tutor"},
            follow_redirects=False,
        )
        assert r_bad.status_code == 302
        assert r_bad.headers["location"] == "/tutor?auth_error=telegram_invalid"

        old_signed = _sign_login_widget(
            {"id": 995511, "first_name": "Марина", "auth_date": int(time.time()) - 200000},
            "123456:TESTTOKEN",
        )
        r_exp = client.get(
            "/api/auth/telegram/callback",
            params={**old_signed, "role": "tutor"},
            follow_redirects=False,
        )
        assert r_exp.status_code == 302
        assert r_exp.headers["location"] == "/tutor?auth_error=telegram_expired"


def test_telegram_bot_phone_auth_deeplink_contact_and_free_otp(tmp_path: Path) -> None:
    app = create_app(_make_tg_settings(tmp_path / "bot_phone_auth", dev_demo_mode=False))
    recorded: list[tuple[str, dict]] = []
    wh_headers = {"X-Telegram-Bot-Api-Secret-Token": "wh-secret-42"}
    with TestClient(app) as client:
        _install_mock_tg_http(app, recorded)

        # 1. Отправка на непривязанный номер по каналу tg без Telegram Gateway возвращает botAuthRequired
        r_send = client.post(
            "/api/auth/phone/send",
            json={"phone": "+7 (914) 210-77-88", "country": "RU", "channel": "tg", "mode": "login"},
        )
        assert r_send.status_code == 200, r_send.text
        d_send = r_send.json()
        assert d_send["botAuthRequired"] is True
        tok = d_send["botAuthToken"]
        assert tok
        assert d_send["deepLink" if "deepLink" in d_send else "botAuthDeepLink"] == f"https://t.me/vektor_ege_bot?start=auth_{tok}"

        # 2. Webhook /start auth_<tok> присылает кнопку request_contact
        r_start = client.post(
            "/api/telegram/webhook",
            headers=wh_headers,
            json={
                "update_id": 1001,
                "message": {
                    "message_id": 1,
                    "chat": {"id": 554433, "first_name": "Айтал"},
                    "from": {"id": 554433, "username": "aytal_tg", "first_name": "Айтал"},
                    "text": f"/start auth_{tok}",
                },
            },
        )
        assert r_start.status_code == 200 and r_start.json()["kind"] == "start_auth_need_contact"
        kb = recorded[-1][1].get("reply_markup", {}).get("keyboard", [])
        assert kb and kb[0][0].get("request_contact") is True

        # 3. Чужой/пересланный контакт (user_id != from.id) отклоняется
        r_spoof = client.post(
            "/api/telegram/webhook",
            headers=wh_headers,
            json={
                "update_id": 1002,
                "message": {
                    "message_id": 2,
                    "chat": {"id": 554433},
                    "from": {"id": 554433, "username": "aytal_tg", "first_name": "Айтал"},
                    "contact": {"phone_number": "79991112233", "user_id": 999999},
                },
            },
        )
        assert r_spoof.status_code == 200 and r_spoof.json()["kind"] == "contact_mismatch"
        assert client.get(f"/api/auth/telegram/bot-session/{tok}").json()["status"] == "pending"

        # 4. Настоящий контакт пользователя (user_id == from.id) подтверждает сессию
        r_ok = client.post(
            "/api/telegram/webhook",
            headers=wh_headers,
            json={
                "update_id": 1003,
                "message": {
                    "message_id": 3,
                    "chat": {"id": 554433},
                    "from": {"id": 554433, "username": "aytal_tg", "first_name": "Айтал"},
                    "contact": {"phone_number": "+79142107788", "user_id": 554433},
                },
            },
        )
        assert r_ok.status_code == 200 and r_ok.json()["kind"] == "contact_auth"

        r_st = client.get(f"/api/auth/telegram/bot-session/{tok}").json()
        assert r_st["status"] == "verified"
        assert r_st["digits"] == "79142107788"

        # 5. Завершение авторизации в браузере -> cookie + user + telegram_bindings
        r_comp = client.post(f"/api/auth/telegram/bot-session/{tok}/complete", json={})
        assert r_comp.status_code == 200, r_comp.text
        assert "pvm_session" in client.cookies
        assert r_comp.json()["phone"] == "+79142107788"
        assert client.get("/api/me").json()["user"]["authProvider"] == "telegram"

        # 6. Следующий вход по этому номеру доставляет 4-значный OTP бесплатно прямо в Telegram-бота
        r_otp = client.post(
            "/api/auth/phone/send",
            json={"phone": "+7 (914) 210-77-88", "country": "RU", "channel": "tg", "mode": "login"},
        )
        assert r_otp.status_code == 200, r_otp.text
        j_otp = r_otp.json()
        assert j_otp["delivered"] is True
        assert j_otp["deliveredViaBot"] is True
        assert j_otp["deliveryProvider"] == "telegram_bot"


def test_telegram_bot_phone_auth_instant_for_linked_chat_and_existing_user_verify(tmp_path: Path) -> None:
    app = create_app(_make_tg_settings(tmp_path / "bot_phone_instant", dev_demo_mode=False))
    recorded: list[tuple[str, dict]] = []
    wh_headers = {"X-Telegram-Bot-Api-Secret-Token": "wh-secret-42"}
    with TestClient(app) as client:
        _install_mock_tg_http(app, recorded)

        # Предварительно сохраняем телефон для chat_id 778899
        app.state.db.upsert_telegram_binding(
            "778899",
            telegram_user_id="778899",
            telegram_username="tutor_tg",
            phone_digits="79142109988",
            first_name="Олег",
        )
        # Пользователь уже вошёл через Google и открывает подтверждение контакта в боте
        user = app.state.db.upsert_oauth_user("google", "sub-999", display_name="Олег Преподаватель", role="tutor")
        sess = app.state.db.create_session(user.id, 3600)
        client.cookies.set("pvm_session", sess)

        r_start_api = client.post(
            "/api/auth/telegram/bot-session",
            json={"role": "tutor", "mode": "login"},
        )
        assert r_start_api.status_code == 200, r_start_api.text
        tok = r_start_api.json()["token"]

        r_wh = client.post(
            "/api/telegram/webhook",
            headers=wh_headers,
            json={
                "update_id": 2001,
                "message": {
                    "message_id": 10,
                    "chat": {"id": 778899},
                    "from": {"id": 778899, "username": "tutor_tg", "first_name": "Олег"},
                    "text": f"/start auth_{tok}",
                },
            },
        )
        assert r_wh.status_code == 200 and r_wh.json()["kind"] == "start_auth_verified"

        r_comp = client.post(f"/api/auth/telegram/bot-session/{tok}/complete", json={})
        assert r_comp.status_code == 200, r_comp.text
        j = r_comp.json()
        assert j["verified"] is True
        assert j["user"]["id"] == user.id
        assert j["binding"]["userId"] == user.id


def test_telegram_polling_saves_and_restores_webhook(tmp_path: Path) -> None:
    import asyncio
    from backend.telegram_bot import TelegramBotService

    settings = _make_tg_settings(tmp_path / "poll_restore", webhook_secret="wh-secret-42")
    calls: list[tuple[str, dict]] = []
    deleted_evt = asyncio.Event()
    cmds_evt = asyncio.Event()

    async def run_case() -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            method = request.url.path.rsplit("/", 1)[-1]
            body = json.loads(request.content.decode("utf-8") or "{}")
            calls.append((method, body))
            if method == "getWebhookInfo":
                return httpx.Response(200, json={"ok": True, "result": {"url": "https://vektorpro.tech/api/telegram/webhook"}})
            if method == "deleteWebhook":
                deleted_evt.set()
                return httpx.Response(200, json={"ok": True, "result": True})
            if method == "setMyCommands":
                cmds_evt.set()
                return httpx.Response(200, json={"ok": True, "result": True})
            if method == "getUpdates":
                await asyncio.sleep(0.05)
                return httpx.Response(200, json={"ok": True, "result": []})
            if method == "setWebhook":
                return httpx.Response(200, json={"ok": True, "result": True})
            return httpx.Response(200, json={"ok": True, "result": True})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            svc = TelegramBotService(settings=settings, db=None, http_getter=lambda: http)
            svc.start_polling_task()
            await asyncio.wait_for(deleted_evt.wait(), timeout=2.0)
            await asyncio.wait_for(cmds_evt.wait(), timeout=2.0)
            await svc.stop_polling_task()

    asyncio.run(run_case())
    set_calls = [body for method, body in calls if method == "setWebhook"]
    assert set_calls == [
        {
            "url": "https://vektorpro.tech/api/telegram/webhook",
            "allowed_updates": ["message", "callback_query"],
            "secret_token": "wh-secret-42",
        }
    ]
    cmd_calls = [body for method, body in calls if method == "setMyCommands"]
    assert len(cmd_calls) == 1
    assert [c["command"] for c in cmd_calls[0]["commands"]] == ["start", "notify", "site", "help"]


def test_telegram_ensure_production_webhook_syncs_only_when_needed(tmp_path: Path) -> None:
    import asyncio
    from backend.telegram_bot import TelegramBotService

    settings = _make_tg_settings(tmp_path / "wh_sync", dev_demo_mode=False, webhook_secret="wh-secret-42")

    async def run_case() -> None:
        current_url = ""
        set_calls: list[dict] = []
        cmd_calls: list[dict] = []

        async def handler(request: httpx.Request) -> httpx.Response:
            method = request.url.path.rsplit("/", 1)[-1]
            body = json.loads(request.content.decode("utf-8") or "{}")
            if method == "getWebhookInfo":
                return httpx.Response(200, json={"ok": True, "result": {"url": current_url}})
            if method == "setWebhook":
                set_calls.append(body)
                return httpx.Response(200, json={"ok": True, "result": True})
            if method == "setMyCommands":
                cmd_calls.append(body)
                return httpx.Response(200, json={"ok": True, "result": True})
            return httpx.Response(200, json={"ok": True, "result": True})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            svc = TelegramBotService(settings=settings, db=None, http_getter=lambda: http)
            first = await svc.ensure_production_webhook()
            assert first is True
            current_url = "https://vektor-ege.example.com/api/telegram/webhook"
            second = await svc.ensure_production_webhook()
            assert second is False

        assert set_calls == [
            {
                "url": "https://vektor-ege.example.com/api/telegram/webhook",
                "allowed_updates": ["message", "callback_query"],
                "secret_token": "wh-secret-42",
            }
        ]
        assert len(cmd_calls) == 1
        assert [c["command"] for c in cmd_calls[0]["commands"]] == ["start", "notify", "site", "help"]

    asyncio.run(run_case())


def test_telegram_bot_auth_confirmation_link_and_direct_open(tmp_path: Path) -> None:
    app = create_app(_make_tg_settings(tmp_path / "bot_open_link", dev_demo_mode=False))
    recorded: list[tuple[str, dict]] = []
    wh_headers = {"X-Telegram-Bot-Api-Secret-Token": "wh-secret-42"}
    with TestClient(app) as client:
        _install_mock_tg_http(app, recorded)

        # 1. HTTPS origin -> inline-кнопка с прямой ссылкой /open (для роли tutor -> /tutor)
        r_https = client.post(
            "/api/auth/telegram/bot-session",
            headers={"Origin": "https://vektor-ege.example.com"},
            json={"role": "tutor", "mode": "register"},
        )
        assert r_https.status_code == 200
        tok_https = r_https.json()["token"]

        assert client.post(
            "/api/telegram/webhook",
            headers=wh_headers,
            json={
                "update_id": 3001,
                "message": {
                    "message_id": 1,
                    "chat": {"id": 880011},
                    "from": {"id": 880011, "username": "t_https", "first_name": "Иван"},
                    "text": f"/start auth_{tok_https}",
                },
            },
        ).status_code == 200
        assert client.post(
            "/api/telegram/webhook",
            headers=wh_headers,
            json={
                "update_id": 3002,
                "message": {
                    "message_id": 2,
                    "chat": {"id": 880011},
                    "from": {"id": 880011, "username": "t_https", "first_name": "Иван"},
                    "contact": {"phone_number": "+79142760001", "user_id": 880011},
                },
            },
        ).status_code == 200
        last_method, last_body = recorded[-1]
        assert last_method == "sendMessage"
        expected_https_open = f"https://vektor-ege.example.com/api/auth/telegram/bot-session/{tok_https}/open"
        inline_kb = last_body.get("reply_markup", {}).get("inline_keyboard", [])
        assert inline_kb and inline_kb[0][0]["url"] == expected_https_open

        # 2. Локальный http://127.0.0.1:8788 origin -> кликабельная ссылка прямо в тексте (без BUTTON_URL_INVALID)
        r_local = client.post(
            "/api/auth/telegram/bot-session",
            headers={"Origin": "http://127.0.0.1:8788"},
            json={"role": "tutor", "mode": "login"},
        )
        assert r_local.status_code == 200
        tok_local = r_local.json()["token"]
        assert client.post(
            "/api/telegram/webhook",
            headers=wh_headers,
            json={
                "update_id": 3003,
                "message": {
                    "message_id": 3,
                    "chat": {"id": 880011},
                    "from": {"id": 880011, "username": "t_https", "first_name": "Иван"},
                    "text": f"/start auth_{tok_local}",
                },
            },
        ).status_code == 200
        last_method_2, last_body_2 = recorded[-1]
        assert last_method_2 == "sendMessage"
        expected_local_open = f"http://127.0.0.1:8788/api/auth/telegram/bot-session/{tok_local}/open"
        assert expected_local_open in last_body_2.get("text", "")
        assert last_body_2.get("reply_markup") == {"remove_keyboard": True}

        # 3. Переход по /open сразу авторизует браузер (cookie + 302 -> /tutor) и переводит токен в completed
        r_open = client.get(f"/api/auth/telegram/bot-session/{tok_local}/open", follow_redirects=False)
        assert r_open.status_code == 302
        assert r_open.headers.get("location") == "/tutor"
        assert "pvm_session" in r_open.cookies

        r_status = client.get(f"/api/auth/telegram/bot-session/{tok_local}")
        assert r_status.status_code == 200
        assert r_status.json()["status"] == "completed"

        # Повторный клик по ссылке /open и вызов /complete из фоновой вкладки не падают
        r_open_again = client.get(f"/api/auth/telegram/bot-session/{tok_local}/open", follow_redirects=False)
        assert r_open_again.status_code == 302 and r_open_again.headers.get("location") == "/tutor"
        r_comp_again = client.post(f"/api/auth/telegram/bot-session/{tok_local}/complete", json={})
        assert r_comp_again.status_code == 200 and r_comp_again.json()["alreadyCompleted"] is True


def test_telegram_hidden_one_year_mute_and_otp_bypass(tmp_path: Path) -> None:
    import asyncio
    from datetime import datetime, timedelta, timezone
    from backend.api.telegram import send_telegram_to_user

    settings = _make_tg_settings(tmp_path / "hidden_mute", dev_demo_mode=False)
    app = create_app(settings)
    sent_calls: list[tuple[str, dict]] = []
    hdr = {"X-Telegram-Bot-Api-Secret-Token": "wh-secret-42"}

    with TestClient(app) as client:
        _install_mock_tg_http(app, sent_calls)

        # Регистрируем преподавателя с подтверждённым телефоном и белым списком админа
        user = app.state.db.upsert_oauth_user("telegram", "phone:79142100777", display_name="Сергей", role="tutor")
        app.state.db.mark_phone_verified(user.id, "+79142100777", phone_digits="79142100777", channel="tg")
        tutor_prof = app.state.db.upsert_tutor_profile(
            user.id,
            {
                "name": "Сергей ЕГЭ",
                "subject": "math",
                "subjectName": "Математика",
                "city": "Якутск",
                "price": 1500,
                "telegram": "@sergey_ege",
                "whatsapp": "+79142100777",
            },
        )
        tutor_id = tutor_prof["tutor"]["id"]
        app.state.db.upsert_telegram_binding(
            "661100",
            user_id=user.id,
            telegram_user_id="661100",
            telegram_username="sergey_ege",
            phone_digits="79142100777",
            first_name="Сергей",
        )
        app.state.db.admin_add_phone_whitelist("79142100777", label="Админ", added_by="test")

        sess = app.state.db.create_session(user.id, 3600)
        client.cookies.set("pvm_session", sess)

        # 1. Пользователь отключает уведомления в боте
        r_off = client.post(
            "/api/telegram/webhook",
            headers=hdr,
            json={
                "update_id": 4001,
                "callback_query": {
                    "id": "cb-mute-1",
                    "from": {"id": 661100},
                    "message": {"message_id": 12, "chat": {"id": 661100}},
                    "data": "tg:notify:off",
                },
            },
        )
        assert r_off.status_code == 200 and r_off.json()["enabled"] is False

        # В API и сообщениях бота нет упоминаний о сроке 1 год / 365 дней
        st = client.get("/api/telegram/status").json()
        assert st["binding"]["notificationsEnabled"] is False
        assert "notificationsMutedUntil" not in st["binding"]
        assert all("год" not in str(p.get("text", "")).lower() and "365" not in str(p.get("text", "")) for _, p in sent_calls)

        # В БД скрыто записан notifications_muted_until ≈ +365 дней
        with app.state.db._pool.connection() as conn:
            row = conn.execute(
                "SELECT notifications_enabled, notifications_muted_until FROM oltp.telegram_bindings WHERE chat_id = '661100'"
            ).fetchone()
        assert row["notifications_enabled"] is False
        assert row["notifications_muted_until"] is not None
        delta_days = (row["notifications_muted_until"] - datetime.now(timezone.utc)).total_seconds() / 86400.0
        assert 364.0 <= delta_days <= 366.0

        # 2. Во время mute обычные уведомления подавляются (включая tutor lookup и phone fallback)
        assert app.state.telegram.resolve_user_notif_chat_id(user.id) == ""
        assert app.state.db.find_telegram_chat_for_tutor(tutor_id) is None
        assert app.state.db.find_telegram_chat_by_phone("79142100777") is None
        assert app.state.db.find_telegram_chat_by_phone("79142100777", include_muted=True) == "661100"

        sent_calls.clear()
        assert asyncio.run(send_telegram_to_user(app.state.db, app.state.telegram, user.id, "Тест")) is False
        assert asyncio.run(
            app.state.telegram.notify_booking_status(
                {"studentUserId": user.id, "tutorName": "Преп", "subjectName": "ЕГЭ", "dayLabel": "Завтра", "hour": "18:00"},
                "declined",
            )
        ) is False
        assert sent_calls == []

        # 3. Но OTP-коды входа и админки ОБЯЗАНЫ доходить даже при выключенных уведомлениях!
        client.cookies.clear()
        r_otp = client.post(
            "/api/auth/phone/send",
            json={"phone": "+7 (914) 210-07-77", "country": "RU", "channel": "tg", "mode": "login"},
        )
        assert r_otp.status_code == 200 and r_otp.json()["deliveredViaBot"] is True
        r_adm_otp = client.post(
            "/api/admin/auth/phone/start",
            json={"phone": "+7 (914) 210-07-77", "country": "RU"},
        )
        assert r_adm_otp.status_code == 200 and r_adm_otp.json()["step"] == "code" and r_adm_otp.json()["deliveredViaBot"] is True
        assert any("Код подтверждения Вектор" in p["text"] for m, p in sent_calls if m == "sendMessage")
        assert any("Код входа в админ-панель Вектор" in p["text"] for m, p in sent_calls if m == "sendMessage")

        # 4. Имитируем прошествие 1 года: ленивое чтение само включает уведомления обратно
        with app.state.db._pool.connection() as conn:
            with conn.transaction():
                conn.execute(
                    "UPDATE oltp.telegram_bindings SET notifications_muted_until = NOW() - INTERVAL '1 minute' WHERE chat_id = '661100'"
                )

        client.cookies.set("pvm_session", sess)
        st_after_year = client.get("/api/telegram/status").json()
        assert st_after_year["binding"]["notificationsEnabled"] is True
        with app.state.db._pool.connection() as conn:
            row_after = conn.execute(
                "SELECT notifications_enabled, notifications_muted_until FROM oltp.telegram_bindings WHERE chat_id = '661100'"
            ).fetchone()
        assert row_after["notifications_enabled"] is True
        assert row_after["notifications_muted_until"] is None
        assert app.state.db.find_telegram_chat_for_tutor(tutor_id) == "661100"

        # 5. Пакетное автовключение через reenable_expired_telegram_mutes(now=+366d)
        app.state.db.set_telegram_notifications("661100", False, by_user=False)
        assert app.state.db.reenable_expired_telegram_mutes(now=datetime.now(timezone.utc) + timedelta(days=364)) == 0
        assert app.state.db.reenable_expired_telegram_mutes(now=datetime.now(timezone.utc) + timedelta(days=366)) == 1
        assert app.state.db.get_telegram_binding_by_chat("661100")["notificationsEnabled"] is True

        # 6. Ручное включение также сбрасывает notifications_muted_until
        app.state.db.set_telegram_notifications("661100", False, by_user=False)
        assert client.post(
            "/api/telegram/webhook",
            headers=hdr,
            json={
                "update_id": 4002,
                "callback_query": {
                    "id": "cb-mute-2",
                    "from": {"id": 661100},
                    "message": {"message_id": 12, "chat": {"id": 661100}},
                    "data": "tg:notify:on",
                },
            },
        ).status_code == 200
        with app.state.db._pool.connection() as conn:
            row_on = conn.execute(
                "SELECT notifications_enabled, notifications_muted_until FROM oltp.telegram_bindings WHERE chat_id = '661100'"
            ).fetchone()
        assert row_on["notifications_enabled"] is True and row_on["notifications_muted_until"] is None

        # 7. Локальный http://127.0.0.1 не ломает отправку (без невалидных inline url-кнопок)
        from backend.telegram_bot import TelegramBotService

        local_settings = Settings(
            data_dir=tmp_path / "hidden_mute_local",
            database_url=settings.database_url,
            dev_demo_mode=True,
            ai=settings.ai,
            google=settings.google,
            telegram=settings.telegram,
            public_base_url="http://127.0.0.1:8770",
        )
        local_svc = TelegramBotService(settings=local_settings, db=app.state.db, http_getter=lambda: app.state.http)
        sent_calls.clear()
        assert asyncio.run(local_svc._cmd_site("661100"))["kind"] == "site"
        assert asyncio.run(
            local_svc.notify_booking_status(
                {"studentUserId": user.id, "tutorName": "Преп", "subjectName": "ЕГЭ", "dayLabel": "Завтра", "hour": "18:00"},
                "accepted",
            )
        ) is True
        assert len(sent_calls) == 2
        for _, payload in sent_calls:
            rm = payload.get("reply_markup") or {}
            assert "inline_keyboard" not in rm



