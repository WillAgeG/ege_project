"""Тесты 100% обязательного подтверждения номера телефона на бэкенде."""

import hashlib
import hmac
import json
from pathlib import Path
import time

from fastapi.testclient import TestClient
import httpx

from backend.config import AIConfig, GoogleOAuthConfig, OtpDeliveryConfig, Settings, TelegramAuthConfig
from backend.main import create_app
from tests.pg_test_utils import get_test_pg_url


def _make_settings(
    tmp_path: Path,
    *,
    require_phone_verification: bool = True,
    dev_demo_mode: bool = False,
    bot_token: str = "123456:TESTTOKEN",
    bot_username: str = "vektor_ege_bot",
    webhook_secret: str = "wh-secret-42",
    admin_token: str = "pm-adm-tok",
) -> Settings:
    return Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / "phone_mandatory"),
        env="production",
        dev_demo_mode=False,
        admin_api_token=admin_token,
        require_phone_verification=require_phone_verification,
        ai=AIConfig(None, None, None, None, None),
        google=GoogleOAuthConfig(None, None),
        otp=OtpDeliveryConfig(
            whatsapp_provider="webhook",
            whatsapp_webhook_url="https://otp.local/wa",
            whatsapp_webhook_token="wa-mock-tok",
        ),
        telegram=TelegramAuthConfig(
            bot_username=bot_username,
            bot_token=bot_token,
            webhook_secret=webhook_secret,
            admin_chat_id=None,
        ),
        public_base_url="https://vektor-ege.example.com",
    )


def _install_wa_otp_mock(app) -> list[str]:
    codes: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        try:
            body = json.loads(request.content.decode("utf-8") or "{}")
        except Exception:
            body = {}
        codes.append(str(body.get("code") or ""))
        return httpx.Response(200, json={"ok": True, "id": f"wa-{len(codes)}"})

    app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return codes


def _sign_login_widget(payload: dict, bot_token: str) -> dict:
    pairs = [f"{k}={payload[k]}" for k in sorted(payload.keys()) if payload[k] not in (None, "")]
    secret_key = hashlib.sha256(bot_token.encode("utf-8")).digest()
    sig = hmac.new(secret_key, "\n".join(pairs).encode("utf-8"), hashlib.sha256).hexdigest()
    return {**payload, "hash": sig}


def _install_mock_tg_http(app, recorded: list[tuple[str, dict]]) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit("/", 1)[-1]
        try:
            body = json.loads(request.content.decode("utf-8") or "{}")
        except Exception:
            body = {}
        recorded.append((method, body))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": len(recorded), "text": body.get("text", "")}})

    app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_mandatory_phone_blocks_local_register_and_allows_phone_otp(tmp_path: Path) -> None:
    app = create_app(_make_settings(tmp_path / "reg_otp"))
    with TestClient(app) as client:
        wa_codes = _install_wa_otp_mock(app)
        me = client.get("/api/me").json()
        assert me["phoneRequired"] is True
        assert me["providers"]["phone"] is True
        assert me["providers"]["local"] is False

        r_reg = client.post("/api/auth/register", json={"username": "no_phone_user", "password": "secret123"})
        assert r_reg.status_code == 403
        assert r_reg.json()["detail"]["code"] == "phone_verification_required"

        r_send = client.post(
            "/api/auth/phone/send",
            json={"phone": "+7 (914) 210-05-11", "country": "RU", "channel": "wa", "mode": "register"},
        )
        assert r_send.status_code == 200
        assert "demoCode" not in r_send.json()
        code = wa_codes[-1]

        r_verify = client.post(
            "/api/auth/phone/verify",
            json={
                "phone": "+7 (914) 210-05-11",
                "country": "RU",
                "channel": "wa",
                "code": code,
                "role": "student",
                "authProvider": "phone",
            },
        )
        assert r_verify.status_code == 200, r_verify.text
        user = r_verify.json()["user"]
        assert user["phoneVerified"] is True
        assert user["phone"] == "+7 (914) 210-05-11"

        r_put = client.put("/api/docs/profile", json={"displayName": "Айтал", "contactVerified": False, "phone": "+70000000000"})
        assert r_put.status_code == 200
        docs = client.get("/api/docs").json()["docs"]
        assert docs["profile"]["contactVerified"] is True
        assert docs["profile"]["phone"] == "+7 (914) 210-05-11"

        r_ta = client.get("/api/teacher-agent/state")
        assert r_ta.status_code == 200


def test_telegram_login_widget_requires_phone_verification_and_prevents_spoofing(tmp_path: Path) -> None:
    app = create_app(_make_settings(tmp_path / "tg_mandatory"))
    with TestClient(app) as client:
        wa_codes = _install_wa_otp_mock(app)
        payload = _sign_login_widget(
            {"id": 771122, "first_name": "Мария", "username": "maria_ege", "auth_date": int(time.time())},
            "123456:TESTTOKEN",
        )
        r_login = client.post("/api/auth/telegram/login", json=payload)
        assert r_login.status_code == 200, r_login.text
        u0 = r_login.json()["user"]
        assert u0["authProvider"] == "telegram"
        assert u0["phoneVerified"] is False
        assert u0["phone"] == ""

        me0 = client.get("/api/me").json()
        assert me0["phoneRequired"] is True
        assert me0["user"]["phoneVerified"] is False

        # До подтверждения телефона защищённые ручки возвращают 403 phone_verification_required
        r_put = client.put("/api/docs/profile", json={"contactVerified": True, "phone": "+79990001122"})
        assert r_put.status_code == 403
        assert r_put.json()["detail"]["code"] == "phone_verification_required"

        r_patch = client.patch("/api/docs/profile", json={"contactVerified": True})
        assert r_patch.status_code == 403
        assert r_patch.json()["detail"]["code"] == "phone_verification_required"

        r_ai = client.post("/api/ai", json={"mode": "text", "messages": "Привет"})
        assert r_ai.status_code == 403
        assert r_ai.json()["detail"]["code"] == "phone_verification_required"

        r_ta = client.get("/api/teacher-agent/state")
        assert r_ta.status_code == 403
        assert r_ta.json()["detail"]["code"] == "phone_verification_required"

        # На уровне БД patch_doc/replace_doc тоже не могут подделать contactVerified
        app.state.db.patch_doc(u0["id"], "profile", {"contactVerified": True, "phone": "+79990001122"}, 65536)
        spoofed_patch = app.state.db.get_docs(u0["id"]).get("profile", {})
        assert spoofed_patch["contactVerified"] is False
        app.state.db.replace_doc(u0["id"], "profile", {"contactVerified": True, "phone": "+79990001122"}, 65536)
        spoofed_rep = app.state.db.get_docs(u0["id"]).get("profile", {})
        assert spoofed_rep["contactVerified"] is False
        db_user = app.state.db.get_user_by_id(u0["id"])
        assert db_user is not None and db_user.contact_verified is False
        assert client.get("/api/me").json()["user"]["phoneVerified"] is False

        # Чтение своих документов и экспорт по 152-ФЗ доступны и до подтверждения телефона
        assert client.get("/api/docs").status_code == 200
        assert client.get("/api/me/export").status_code == 200

        # Привязываем телефон по OTP в той же сессии
        r_send = client.post(
            "/api/auth/phone/send",
            json={"phone": "+7 (914) 555-66-77", "country": "RU", "channel": "wa", "mode": "verify"},
        )
        assert r_send.status_code == 200
        assert "demoCode" not in r_send.json()
        code = wa_codes[-1]

        r_verify = client.post(
            "/api/auth/phone/verify",
            json={
                "phone": "+7 (914) 555-66-77",
                "country": "RU",
                "channel": "wa",
                "code": code,
                "role": "student",
                "authProvider": "telegram",
            },
        )
        assert r_verify.status_code == 200, r_verify.text
        vdata = r_verify.json()
        assert vdata["linked"] is True
        assert vdata["user"]["id"] == u0["id"]
        assert vdata["user"]["phoneVerified"] is True
        assert vdata["user"]["phone"] == "+7 (914) 555-66-77"

        # После подтверждения доступ открыт, но verified-телефон и статус нельзя перетереть документом profile
        r_put_ok = client.put(
            "/api/docs/profile",
            json={"displayName": "Мария Б.", "phone": "+70000000000", "contactVerified": False},
        )
        assert r_put_ok.status_code == 200
        prof = client.get("/api/docs").json()["docs"]["profile"]
        assert prof["displayName"] == "Мария Б."
        assert prof["phone"] == "+7 (914) 555-66-77"
        assert prof["contactVerified"] is True
        assert client.get("/api/teacher-agent/state").status_code == 200

    # Неподтверждённый пользователь может удалить собственный аккаунт (DELETE /api/me)
    with TestClient(app) as client2:
        p2 = _sign_login_widget(
            {"id": 771199, "first_name": "Уходящий", "username": "leave_me", "auth_date": int(time.time())},
            "123456:TESTTOKEN",
        )
        assert client2.post("/api/auth/telegram/login", json=p2).status_code == 200
        r_del = client2.delete("/api/me")
        assert r_del.status_code == 200


def test_phone_cannot_bind_to_two_accounts_and_bot_auth_links_existing_user(tmp_path: Path) -> None:
    app = create_app(_make_settings(tmp_path / "uniq_bot"))

    # 1. Аккаунт А подтверждает номер +7 (914) 333-44-55
    with TestClient(app) as c_a:
        wa_codes = _install_wa_otp_mock(app)
        c_send = c_a.post(
            "/api/auth/phone/send",
            json={"phone": "+7 (914) 333-44-55", "country": "RU", "channel": "wa", "mode": "register"},
        )
        assert c_send.status_code == 200
        assert "demoCode" not in c_send.json()
        r_a = c_a.post(
            "/api/auth/phone/verify",
            json={
                "phone": "+7 (914) 333-44-55",
                "country": "RU",
                "channel": "wa",
                "code": wa_codes[-1],
                "role": "student",
                "authProvider": "phone",
            },
        )
        assert r_a.status_code == 200
        user_a_id = r_a.json()["user"]["id"]

    # 2. Аккаунт Б (через Telegram Login Widget без телефона) пытается занять тот же номер -> 409 phone_already_linked
    with TestClient(app) as c_b:
        wa_codes = _install_wa_otp_mock(app)
        p_b = _sign_login_widget(
            {"id": 882211, "first_name": "Второй", "username": "second_u", "auth_date": int(time.time())},
            "123456:TESTTOKEN",
        )
        r_b_login = c_b.post("/api/auth/telegram/login", json=p_b)
        assert r_b_login.status_code == 200
        user_b_id = r_b_login.json()["user"]["id"]
        assert user_b_id != user_a_id

        s_dup = c_b.post(
            "/api/auth/phone/send",
            json={"phone": "+7 (914) 333-44-55", "country": "RU", "channel": "wa", "mode": "verify"},
        )
        assert s_dup.status_code == 200
        assert "demoCode" not in s_dup.json()
        r_dup = c_b.post(
            "/api/auth/phone/verify",
            json={
                "phone": "+7 (914) 333-44-55",
                "country": "RU",
                "channel": "wa",
                "code": wa_codes[-1],
                "role": "student",
                "authProvider": "telegram",
            },
        )
        assert r_dup.status_code == 409
        dup_err = r_dup.json()
        assert (dup_err.get("code") or dup_err.get("detail", {}).get("code")) == "phone_already_linked"
        db_b = app.state.db.get_user_by_id(user_b_id)
        assert db_b is not None and db_b.contact_verified is False and db_b.phone == ""

    # 3. Привязка свободного номера через Telegram Bot request_contact к уже залогиненному аккаунту
    app_prod = create_app(_make_settings(tmp_path / "bot_link_prod", dev_demo_mode=False))
    recorded: list[tuple[str, dict]] = []
    wh_headers = {"X-Telegram-Bot-Api-Secret-Token": "wh-secret-42"}
    with TestClient(app_prod) as c_bot:
        _install_mock_tg_http(app_prod, recorded)
        p_c = _sign_login_widget(
            {"id": 993300, "first_name": "Третий", "username": "third_u", "auth_date": int(time.time())},
            "123456:TESTTOKEN",
        )
        r_c = c_bot.post("/api/auth/telegram/login", json=p_c)
        assert r_c.status_code == 200
        user_c_id = r_c.json()["user"]["id"]
        assert r_c.json()["user"]["phoneVerified"] is False

        r_start_tok = c_bot.post(
            "/api/auth/phone/send",
            json={"phone": "+7 (914) 444-55-66", "country": "RU", "channel": "tg", "mode": "verify"},
        )
        assert r_start_tok.status_code == 200
        tok = r_start_tok.json()["botAuthToken"]

        c_bot.post(
            "/api/telegram/webhook",
            headers=wh_headers,
            json={
                "update_id": 101,
                "message": {
                    "message_id": 1,
                    "chat": {"id": 993300, "first_name": "Третий"},
                    "from": {"id": 993300, "username": "third_u", "first_name": "Третий"},
                    "text": f"/start auth_{tok}",
                },
            },
        )
        c_bot.post(
            "/api/telegram/webhook",
            headers=wh_headers,
            json={
                "update_id": 102,
                "message": {
                    "message_id": 2,
                    "chat": {"id": 993300},
                    "from": {"id": 993300, "username": "third_u", "first_name": "Третий"},
                    "contact": {"phone_number": "+79144445566", "user_id": 993300},
                },
            },
        )
        r_comp = c_bot.post(f"/api/auth/telegram/bot-session/{tok}/complete", json={})
        assert r_comp.status_code == 200, r_comp.text
        comp_user = r_comp.json()["user"]
        assert comp_user["id"] == user_c_id
        assert comp_user["phoneVerified"] is True
        assert comp_user["phone"] == "+79144445566"
        assert c_bot.get("/api/teacher-agent/state").status_code == 200


def test_phone_save_without_telegram_unlocks_account_and_claims_pregrant(tmp_path: Path) -> None:
    app = create_app(_make_settings(tmp_path / "phone_save"))
    with TestClient(app) as adm_cli, TestClient(app) as c1, TestClient(app) as c2:
        # 1. Анонимный POST /api/auth/phone/save -> 401
        r_anon = c1.post("/api/auth/phone/save", json={"phone": "+7 (914) 888-99-00", "country": "RU"})
        assert r_anon.status_code == 401

        # 2. Админ заранее выдаёт подписку pro на номер +7 (914) 888-99-00
        assert adm_cli.post("/api/auth/register", json={"username": "adm_psave", "password": "secret123"}).status_code == 403
        p_adm = _sign_login_widget(
            {"id": 550011, "first_name": "Админ", "username": "adm_save", "auth_date": int(time.time())},
            "123456:TESTTOKEN",
        )
        assert adm_cli.post("/api/auth/telegram/login", json=p_adm).status_code == 200
        adm_uid = adm_cli.get("/api/me").json()["user"]["id"]
        app.state.db.ensure_admin_role(adm_uid)
        r_pre = adm_cli.post(
            "/api/admin/phone-subscriptions",
            json={"phone": "+7 (914) 888-99-00", "planId": "pro", "durationDays": 30},
            headers={"X-Admin-Token": app.state.settings.admin_api_token or ""},
        )
        # Если admin_require_auth=True без токена в Settings, пустит по session admin (adm_uid)
        if r_pre.status_code == 401:
            r_pre = adm_cli.post(
                "/api/admin/phone-subscriptions",
                json={"phone": "+7 (914) 888-99-00", "planId": "pro", "durationDays": 30},
            )
        assert r_pre.status_code == 200, r_pre.text
        assert r_pre.json()["item"]["status"] == "pending"

        # 3. Новый пользователь входит через Telegram Login Widget без телефона -> 403 до сохранения
        p1 = _sign_login_widget(
            {"id": 660011, "first_name": "Игорь", "username": "igor_save", "auth_date": int(time.time())},
            "123456:TESTTOKEN",
        )
        r_l1 = c1.post("/api/auth/telegram/login", json=p1)
        assert r_l1.status_code == 200
        assert r_l1.json()["user"]["phoneVerified"] is False
        assert c1.get("/api/teacher-agent/state").status_code == 403

        # 4. Сохраняет телефон в 1 клик через POST /api/auth/phone/save без OTP и без Telegram-бота
        r_save1 = c1.post("/api/auth/phone/save", json={"phone": "+7 (914) 888-99-00", "country": "RU"})
        assert r_save1.status_code == 200, r_save1.text
        sdata = r_save1.json()
        assert sdata["ok"] is True
        assert sdata["user"]["phoneVerified"] is True
        assert sdata["user"]["phone"] == "+7 (914) 888-99-00"
        assert sdata["subscription"]["planId"] == "pro"

        # Доступ открыт и подписка pro активирована
        ta_st = c1.get("/api/teacher-agent/state")
        assert ta_st.status_code == 200
        assert ta_st.json()["subscription"]["planId"] == "pro"
        assert c1.put("/api/docs/profile", json={"displayName": "Игорь П."}).status_code == 200

        # 5. Второй пользователь не может занять уже сохранённый номер (+409 phone_already_linked)
        p2 = _sign_login_widget(
            {"id": 660022, "first_name": "Олег", "username": "oleg_save", "auth_date": int(time.time())},
            "123456:TESTTOKEN",
        )
        assert c2.post("/api/auth/telegram/login", json=p2).status_code == 200
        r_dup = c2.post("/api/auth/phone/save", json={"phone": "89148889900", "country": "RU"})
        assert r_dup.status_code == 409
        dup_err = r_dup.json()
        assert (dup_err.get("code") or dup_err.get("detail", {}).get("code")) == "phone_already_linked"

        # 6. Первый пользователь меняет свой номер -> старый номер освобождается для второго
        r_change = c1.post("/api/auth/phone/save", json={"phone": "+7 (914) 888-99-01", "country": "RU"})
        assert r_change.status_code == 200
        assert r_change.json()["user"]["phone"] == "+7 (914) 888-99-01"

        r_take = c2.post("/api/auth/phone/save", json={"phone": "+7 (914) 888-99-00", "country": "RU"})
        assert r_take.status_code == 200
        assert r_take.json()["user"]["phoneVerified"] is True
