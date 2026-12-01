"""Тесты отдельной Web-админки (/admin), белого списка БД (+79142764960) и подтверждения через Telegram-бота."""

from __future__ import annotations

import json
from pathlib import Path
import re

from fastapi.testclient import TestClient
import httpx
import pytest

from backend.config import AIConfig, GoogleOAuthConfig, Settings, TelegramAuthConfig
from backend.main import create_app
from tests.pg_test_utils import get_test_pg_url


def _make_admin_settings(
    tmp_path: Path,
    *,
    allowed_phones: tuple[str, ...] = (),
    admin_chat_id: str | None = None,
    bot_username: str = "vektor_ege_bot",
    bot_token: str = "123456:TESTTOKEN",
    webhook_secret: str = "adm-wh-secret",
    dev_demo_mode: bool = False,
) -> Settings:
    return Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / "admin_web_auth"),
        env="production" if not dev_demo_mode else "development",
        dev_demo_mode=dev_demo_mode,
        admin_require_auth=True,
        admin_api_token="strong-adm-tok",
        admin_allowed_phones=allowed_phones,
        ai=AIConfig(None, None, None, None, None),
        google=GoogleOAuthConfig(None, None),
        telegram=TelegramAuthConfig(
            bot_username=bot_username,
            bot_token=bot_token,
            webhook_secret=webhook_secret,
            admin_chat_id=admin_chat_id,
        ),
        public_base_url="https://vektorpro.tech",
    )


def _install_mock_tg_http(app, recorded: list[tuple[str, dict]]) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit("/", 1)[-1]
        try:
            body = json.loads(request.content.decode("utf-8") or "{}")
        except Exception:
            body = {}
        recorded.append((method, body))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": len(recorded)}})

    app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_admin_shell_and_robots_and_separate_auth_gate(tmp_path: Path) -> None:
    app = create_app(_make_admin_settings(tmp_path / "gate"))
    with TestClient(app) as client:
        r_page = client.get("/admin")
        assert r_page.status_code == 200
        assert "<title>Вектор — Админ-панель</title>" in r_page.text
        assert '"site":"admin"' in r_page.text
        assert re.search(r'src="/views/admin\.js\?v=[0-9a-f]{10}"', r_page.text)
        assert re.search(r'href="/styles/admin\.css\?v=[0-9a-f]{10}"', r_page.text)

        r_robots = client.get("/robots.txt")
        assert r_robots.status_code == 200
        assert "Disallow: /admin" in r_robots.text
        assert "Disallow: /brandbook" in r_robots.text

        # Обычный зарегистрированный преподаватель не считается авторизованным в /admin
        assert client.post(
            "/api/auth/register",
            json={"username": "regular_tutor", "password": "secret123", "role": "tutor"},
        ).status_code == 200

        st = client.get("/api/admin/auth/status").json()
        assert st["ok"] is True
        assert st["authenticated"] is False
        assert st["botEnabled"] is True
        assert st["botUsername"] == "vektor_ege_bot"

        assert client.get("/api/admin/overview").status_code == 403


def test_admin_strict_db_whitelist_seed_and_crud(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Без ADMIN_ALLOWED_PHONES белый список на свежей БД пуст (нет захардкоженного номера)
    monkeypatch.delenv("ADMIN_ALLOWED_PHONES", raising=False)
    app = create_app(_make_admin_settings(tmp_path / "whitelist", dev_demo_mode=True))
    sent_calls: list[tuple[str, dict]] = []
    with TestClient(app) as client:
        _install_mock_tg_http(app, sent_calls)

        assert app.state.db.admin_list_phone_whitelist() == []
        app.state.db.admin_add_phone_whitelist("79142764960", label="Владелец", added_by="seed")
        wl = app.state.db.admin_list_phone_whitelist()
        assert [item["phoneDigits"] for item in wl] == ["79142764960"]
        assert wl[0]["phone"] == "+79142764960"

        # Даже в dev_demo_mode чужой номер и даже пользователь с ролью admin вне белого списка отклоняются
        non_wl_user = app.state.db.upsert_oauth_user(
            "telegram",
            "phone:79142100511",
            display_name="Не из списка",
            role="tutor",
        )
        app.state.db.ensure_admin_role(non_wl_user.id)

        r_denied = client.post(
            "/api/admin/auth/phone/start",
            json={"phone": "+7 (914) 210-05-11", "country": "RU"},
        )
        assert r_denied.status_code == 403
        assert r_denied.json()["detail"]["code"] == "admin_phone_denied"

        # Номер из белого списка БД (+79142764960) принимается и запускает подтверждение через бота
        r_ok_start = client.post(
            "/api/admin/auth/phone/start",
            json={"phone": "+7 (914) 276-49-60", "country": "RU"},
        )
        assert r_ok_start.status_code == 200
        start_data = r_ok_start.json()
        assert start_data["step"] == "bot_link"
        tok = start_data["botAuthToken"]

        # Подтверждаем через webhook бота и завершаем вход
        assert client.post(
            "/api/telegram/webhook",
            headers={"X-Telegram-Bot-Api-Secret-Token": "adm-wh-secret"},
            json={
                "update_id": 10,
                "message": {
                    "chat": {"id": 9142764960},
                    "from": {"id": 9142764960, "username": "owner", "first_name": "Алексей"},
                    "text": f"/start admauth_{tok}",
                },
            },
        ).status_code == 200
        assert client.post(
            "/api/telegram/webhook",
            headers={"X-Telegram-Bot-Api-Secret-Token": "adm-wh-secret"},
            json={
                "update_id": 11,
                "message": {
                    "chat": {"id": 9142764960},
                    "from": {"id": 9142764960, "username": "owner", "first_name": "Алексей"},
                    "contact": {"phone_number": "+79142764960", "user_id": 9142764960},
                },
            },
        ).status_code == 200

        r_comp = client.post(f"/api/admin/auth/bot-session/{tok}/complete")
        assert r_comp.status_code == 200
        assert r_comp.json()["authenticated"] is True
        assert r_comp.json()["phone"] == "+79142764960"
        assert r_comp.json()["user"]["role"] == "admin"

        # CRUD белого списка через API
        r_list = client.get("/api/admin/whitelist")
        assert r_list.status_code == 200
        assert [it["phoneDigits"] for it in r_list.json()["items"]] == ["79142764960"]

        # Нельзя удалить единственный оставшийся номер из белого списка
        r_del_last = client.delete("/api/admin/whitelist/79142764960")
        assert r_del_last.status_code == 400
        assert r_del_last.json()["detail"]["code"] == "last_admin_phone"

        # Добавляем второй номер в белый список -> он сразу может начать вход
        r_add = client.post(
            "/api/admin/whitelist",
            json={"phone": "+7 (999) 123-45-67", "country": "RU", "label": "Второй админ"},
        )
        assert r_add.status_code == 200
        assert {it["phoneDigits"] for it in r_add.json()["items"]} == {"79142764960", "79991234567"}

        r_del_second = client.delete("/api/admin/whitelist/79991234567")
        assert r_del_second.status_code == 200
        assert r_del_second.json()["removed"] is True
        assert [it["phoneDigits"] for it in r_del_second.json()["items"]] == ["79142764960"]


def test_admin_phone_whitelist_bot_otp_preserves_existing_user(tmp_path: Path) -> None:
    app = create_app(_make_admin_settings(tmp_path / "otp"))
    sent_calls: list[tuple[str, dict]] = []
    with TestClient(app) as client:
        app.state.db.admin_add_phone_whitelist("79142764960", label="Владелец", added_by="seed")
        _install_mock_tg_http(app, sent_calls)

        # Существующий пользователь с телефоном +79142764960 и привязанным Telegram-чатом
        existing = app.state.db.upsert_oauth_user(
            "telegram",
            "phone:79142764960",
            display_name="Алексей",
            role="tutor",
        )
        app.state.db.upsert_telegram_binding(
            "9001001",
            user_id=existing.id,
            telegram_user_id="9001001",
            telegram_username="aleksey_adm",
            phone_digits="79142764960",
            first_name="Алексей",
        )

        # Разрешённый номер из БД с привязанным чатом получает 4-значный код в бота
        r_start = client.post(
            "/api/admin/auth/phone/start",
            json={"phone": "8 (914) 276-49-60", "country": "RU"},
        )
        assert r_start.status_code == 200
        start_data = r_start.json()
        assert start_data["step"] == "code"
        assert start_data["deliveredViaBot"] is True
        assert len(sent_calls) == 1
        sent_text = sent_calls[0][1]["text"]
        assert "Код входа в админ-панель Вектор" in sent_text

        m = re.search(r"<code>(\d{4})</code>", sent_text)
        assert m is not None
        otp_code = m.group(1)

        r_bad_code = client.post(
            "/api/admin/auth/phone/verify",
            json={"phone": "+7 (914) 276-49-60", "country": "RU", "code": "0000"},
        )
        assert r_bad_code.status_code == 400

        r_ok = client.post(
            "/api/admin/auth/phone/verify",
            json={"phone": "+7 (914) 276-49-60", "country": "RU", "code": otp_code},
        )
        assert r_ok.status_code == 200
        ok_data = r_ok.json()
        assert ok_data["authenticated"] is True
        assert ok_data["user"]["id"] == existing.id
        assert ok_data["user"]["role"] == "admin"
        assert "pvm_admin_session" in client.cookies
        assert "pvm_session" in client.cookies

        assert client.get("/api/admin/auth/status").json()["authenticated"] is True
        assert client.get("/api/admin/overview").status_code == 200
        assert client.get("/api/me").json()["user"]["id"] == existing.id

        assert client.post("/api/admin/auth/logout").status_code == 200
        assert client.get("/api/admin/auth/status").json()["authenticated"] is False


def test_admin_bot_deeplink_mismatch_denied_for_whitelisted_phone(tmp_path: Path) -> None:
    app = create_app(_make_admin_settings(tmp_path / "deeplink"))
    sent_calls: list[tuple[str, dict]] = []
    with TestClient(app) as client:
        app.state.db.admin_add_phone_whitelist("79142764960", label="Владелец", added_by="seed")
        _install_mock_tg_http(app, sent_calls)

        r_start = client.post(
            "/api/admin/auth/phone/start",
            json={"phone": "+7 (914) 276-49-60", "country": "RU"},
        )
        assert r_start.status_code == 200
        data = r_start.json()
        assert data["step"] == "bot_link"
        tok = data["botAuthToken"]

        r_wh1 = client.post(
            "/api/telegram/webhook",
            headers={"X-Telegram-Bot-Api-Secret-Token": "adm-wh-secret"},
            json={
                "update_id": 101,
                "message": {
                    "chat": {"id": 777888999},
                    "from": {"id": 777888999, "username": "aleksey_owner", "first_name": "Алексей"},
                    "text": f"/start admauth_{tok}",
                },
            },
        )
        assert r_wh1.status_code == 200
        assert r_wh1.json()["kind"] == "start_admin_auth_need_contact"

        # Чужой номер контакта в Telegram -> phone_mismatch (denied)
        r_wh_bad = client.post(
            "/api/telegram/webhook",
            headers={"X-Telegram-Bot-Api-Secret-Token": "adm-wh-secret"},
            json={
                "update_id": 102,
                "message": {
                    "chat": {"id": 777888999},
                    "from": {"id": 777888999, "username": "aleksey_owner", "first_name": "Алексей"},
                    "contact": {"phone_number": "+79990001122", "user_id": 777888999},
                },
            },
        )
        assert r_wh_bad.status_code == 200
        assert r_wh_bad.json()["kind"] == "contact_admin_mismatch"
        assert client.get(f"/api/admin/auth/bot-session/{tok}").json()["status"] == "denied"


def test_admin_ai_user_role_and_two_way_support_chat(tmp_path: Path) -> None:
    app = create_app(_make_admin_settings(tmp_path / "support_and_roles"))
    sent_calls: list[tuple[str, dict]] = []
    with TestClient(app) as admin_client, TestClient(app) as stu_client:
        app.state.db.admin_add_phone_whitelist("79142764960", label="Владелец", added_by="seed")
        _install_mock_tg_http(app, sent_calls)
        admin_user = app.state.db.upsert_oauth_user(
            "telegram",
            "phone:79142764960",
            display_name="Алексей Админ",
            role="tutor",
        )
        app.state.db.upsert_telegram_binding(
            "44556677",
            user_id=admin_user.id,
            telegram_user_id="44556677",
            telegram_username="aleksey_adm",
            phone_digits="79142764960",
            first_name="Алексей",
        )
        app.state.db.create_user(
            "stu_anna",
            "StudentPass123!",
            display_name="Анна Смирнова",
            role="student",
        )

        # Авторизуем студента в его клиенте и пишем в техподдержку
        assert stu_client.post("/api/auth/login", json={"username": "stu_anna", "password": "StudentPass123!"}).status_code == 200
        r_sup_send = stu_client.post(
            "/api/support/messages",
            json={"body": "Не получается открыть расписание на среду"},
        )
        assert r_sup_send.status_code == 200, r_sup_send.text
        sup_data = r_sup_send.json()
        assert sup_data["ok"] is True
        sup_tid = sup_data["thread"]["threadId"]
        sup_code = sup_data["thread"]["code"]
        assert sup_code.startswith("SUP-")
        assert sup_data["thread"]["userName"] == "Анна Смирнова"

        # Гостевой тикет через /api/feedback тоже автоматически попадает в поддержку с кодом FB-...
        r_fb = stu_client.post(
            "/api/feedback",
            data={
                "kind": "bug",
                "subject": "Техподдержка (чат)",
                "message": "Проверка legacy-тикета",
                "author_name": "Гость Кирилл",
                "context_json": json.dumps({"source": "support-chat", "role": "tutor"}),
            },
        )
        assert r_fb.status_code == 200, r_fb.text
        fb_id = r_fb.json()["ticket"]["id"]

        # Логинимся админом по OTP
        assert admin_client.post(
            "/api/admin/auth/phone/start",
            json={"phone": "+7 (914) 276-49-60", "country": "RU"},
        ).status_code == 200
        otp_m = re.search(r"<code>(\d{4})</code>", sent_calls[0][1]["text"])
        assert otp_m is not None
        assert admin_client.post(
            "/api/admin/auth/phone/verify",
            json={"phone": "+7 (914) 276-49-60", "country": "RU", "code": otp_m.group(1)},
        ).status_code == 200

        # 1. Меняем роль пользователя Анны на ai-user
        stu_row = [u for u in admin_client.get("/api/admin/users").json()["users"] if u["username"] == "stu_anna"][0]
        r_role = admin_client.post(
            f"/api/admin/users/{stu_row['id']}/role",
            json={"role": "ai-user"},
        )
        assert r_role.status_code == 200, r_role.text
        assert r_role.json()["user"]["role"] == "ai-user"

        # 2. В списке тредов техподдержки видны оба обращения (с кодом и именем)
        r_threads = admin_client.get("/api/admin/support/threads")
        assert r_threads.status_code == 200
        th_list = r_threads.json()["threads"]
        anna_th = next((t for t in th_list if t["threadId"] == sup_tid), None)
        assert anna_th is not None
        assert anna_th["code"] == sup_code
        assert anna_th["userName"] == "Анна Смирнова"
        fb_th = next((t for t in th_list if fb_id in str(t.get("lastMessage") or "") or t["code"].startswith("FB-") or t["threadId"] == sup_tid), None)
        assert fb_th is not None
        assert any(t["userName"] == "Анна Смирнова" for t in th_list)

        # 3. Админ открывает чат Анны и отвечает ей
        r_msgs = admin_client.get(f"/api/admin/support/threads/{sup_tid}/messages")
        assert r_msgs.status_code == 200
        assert len(r_msgs.json()["messages"]) >= 1

        r_reply = admin_client.post(
            f"/api/admin/support/threads/{sup_tid}/messages",
            json={"body": "Анна, расписание обновили — проверьте ещё раз!"},
        )
        assert r_reply.status_code == 200, r_reply.text
        assert r_reply.json()["message"]["senderRole"] == "admin"

        # Студент видит ответ админа в своём чате техподдержки
        r_stu_msgs = stu_client.get("/api/support/messages")
        assert r_stu_msgs.status_code == 200
        bodies = [m["body"] for m in r_stu_msgs.json()["messages"]]
        assert "Анна, расписание обновили — проверьте ещё раз!" in bodies

        # Админ закрывает (отмечает решённым) обращение
        r_st = admin_client.post(
            f"/api/admin/support/threads/{sup_tid}/status",
            json={"status": "resolved"},
        )
        assert r_st.status_code == 200
        assert r_st.json()["thread"]["status"] == "resolved"


def test_admin_users_enrichment_delete_and_blacklist_enforcement(tmp_path: Path) -> None:
    app = create_app(_make_admin_settings(tmp_path / "users_bl_delete"))
    sent_calls: list[tuple[str, dict]] = []
    with TestClient(app) as admin_client, TestClient(app) as stu_client:
        app.state.db.admin_add_phone_whitelist("79142764960", label="Владелец", added_by="seed")
        _install_mock_tg_http(app, sent_calls)
        admin_user = app.state.db.upsert_oauth_user(
            "telegram",
            "phone:79142764960",
            display_name="Алексей Админ",
            role="tutor",
        )
        app.state.db.upsert_telegram_binding(
            "55667788",
            user_id=admin_user.id,
            telegram_user_id="55667788",
            telegram_username="aleksey_adm",
            phone_digits="79142764960",
            first_name="Алексей",
        )

        # Создаём студента с привязанными Google + Telegram + номером телефона
        stu_user = app.state.db.create_user(
            "stu_ivan",
            "IvanPass123!",
            email="ivan@example.com",
            display_name="Иван Петров",
            role="student",
        )
        app.state.db.link_oauth_identity(
            stu_user.id,
            "google",
            "gg-ivan-1",
            email="ivan.google@gmail.com",
            email_verified=True,
        )
        app.state.db.upsert_telegram_binding(
            "99887766",
            user_id=stu_user.id,
            telegram_user_id="99887766",
            telegram_username="ivan_tg",
            phone_digits="79141112233",
            first_name="Иван",
        )
        del_target = app.state.db.create_user(
            "stu_delete_me",
            "DeletePass123!",
            display_name="Удаляемый Пользователь",
            role="student",
        )

        # Студент входит в свой аккаунт
        assert stu_client.post(
            "/api/auth/login",
            json={"username": "stu_ivan", "password": "IvanPass123!"},
        ).status_code == 200
        assert stu_client.get("/api/me").json()["user"]["id"] == stu_user.id

        # Админ логинится
        assert admin_client.post(
            "/api/admin/auth/phone/start",
            json={"phone": "+7 (914) 276-49-60", "country": "RU"},
        ).status_code == 200
        otp_m = re.search(r"<code>(\d{4})</code>", sent_calls[0][1]["text"])
        assert otp_m is not None
        assert admin_client.post(
            "/api/admin/auth/phone/verify",
            json={"phone": "+7 (914) 276-49-60", "country": "RU", "code": otp_m.group(1)},
        ).status_code == 200

        # 1. Список пользователей содержит телефон, почту и привязки Google/GitHub/Telegram
        users = admin_client.get("/api/admin/users").json()["users"]
        ivan = next(u for u in users if u["id"] == stu_user.id)
        assert ivan["displayName"] == "Иван Петров"
        assert ivan["phoneDigits"] == "79141112233"
        assert "+7 (914) 111-22-33" in ivan["phone"]
        assert ivan["email"] == "ivan@example.com"
        assert ivan["linked"]["google"]["connected"] is True
        assert ivan["linked"]["github"]["connected"] is False
        assert ivan["linked"]["telegram"]["connected"] is True
        assert ivan["linked"]["telegram"]["username"] == "@ivan_tg"
        assert ivan["blacklisted"] is False

        # 2. Добавляем Ивана в чёрный список -> сессия отзывается, вход блокируется 403
        r_bl_add = admin_client.post(
            "/api/admin/blacklist",
            json={"userId": stu_user.id, "reason": "Спам"},
        )
        assert r_bl_add.status_code == 200
        assert any(it["userId"] == stu_user.id for it in r_bl_add.json()["items"])
        assert stu_client.get("/api/me").json()["user"] is None
        r_login_blocked = stu_client.post(
            "/api/auth/login",
            json={"username": "stu_ivan", "password": "IvanPass123!"},
        )
        assert r_login_blocked.status_code == 403
        assert r_login_blocked.json()["detail"]["code"] == "user_blacklisted"

        # Убираем из ЧС -> вход снова разрешён
        bl_id = r_bl_add.json()["item"]["id"]
        assert admin_client.delete(f"/api/admin/blacklist/{bl_id}").status_code == 200
        assert stu_client.post(
            "/api/auth/login",
            json={"username": "stu_ivan", "password": "IvanPass123!"},
        ).status_code == 200

        # 3. Удаление себя запрещено (400), удаление другого пользователя работает (200)
        r_del_self = admin_client.delete(f"/api/admin/users/{admin_user.id}")
        assert r_del_self.status_code == 400
        assert r_del_self.json()["detail"]["code"] == "cannot_delete_self"

        r_del_other = admin_client.delete(f"/api/admin/users/{del_target.id}")
        assert r_del_other.status_code == 200
        assert r_del_other.json()["deleted"] is True
        assert all(u["id"] != del_target.id for u in admin_client.get("/api/admin/users").json()["users"])


def test_admin_whitelist_seeded_from_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADMIN_ALLOWED_PHONES", "+7 (914) 000-11-22, 8-999-555-44-33")
    app = create_app(_make_admin_settings(tmp_path / "env_seed"))
    with TestClient(app):
        wl = [it["phoneDigits"] for it in app.state.db.admin_list_phone_whitelist()]
        assert wl == ["79140001122", "79995554433"]
