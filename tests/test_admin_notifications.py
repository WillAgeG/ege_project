"""Тесты раздела «Уведомления» в админке: правила авто-напоминаний, ручные рассылки и realtime admin.notice."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from functools import partial
import json
from pathlib import Path

from fastapi.testclient import TestClient
import httpx

from backend.config import AIConfig, GoogleOAuthConfig, Settings, TelegramAuthConfig
from backend.main import create_app
from tests.pg_test_utils import get_test_pg_url


def _make_settings(
    tmp_path: Path,
    name: str,
    *,
    admin_token: str = "adm-ntf-secret",
    admin_phones: tuple[str, ...] = (),
) -> Settings:
    return Settings(
        data_dir=tmp_path / f"data_{name}",
        database_url=get_test_pg_url(tmp_path / name, seed_demo=False),
        dev_demo_mode=False,
        public_base_url="https://vektor-ege.example.com",
        admin_api_token=admin_token,
        admin_allowed_phones=admin_phones,
        ai=AIConfig(None, None, None, None, None),
        google=GoogleOAuthConfig(None, None),
        telegram=TelegramAuthConfig(
            bot_username="vektor_ege_bot",
            bot_token="123456:TESTTOKEN",
        ),
    )


def test_admin_notifications_auth_defaults_and_realtime_guard(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TEACHER_AGENT_IGNORE_DOTENV", "1")
    secret = "adm-ntf-auth-tok"
    app = create_app(_make_settings(tmp_path, "auth_defaults", admin_token=secret))

    with TestClient(app) as c_anon, TestClient(app) as c_stu:
        assert c_anon.get("/api/admin/notifications").status_code == 401

        assert c_stu.post("/api/auth/register", json={"username": "stu_ntf", "password": "secret123"}).status_code == 200
        assert c_stu.get("/api/admin/notifications").status_code == 403
        assert (
            c_stu.post(
                "/api/realtime/publish",
                json={"channel": "student", "eventType": "admin.notice", "title": "Spam", "message": "Fake"},
            ).status_code
            == 403
        )

        r_adm = c_anon.get("/api/admin/notifications", headers={"X-Admin-Token": secret})
        assert r_adm.status_code == 200
        body = r_adm.json()
        assert body["ok"] is True
        rule_ids = [r["id"] for r in body["rules"]]
        assert rule_ids == [
            "sub_expiry_24h_tg",
            "sub_expiry_24h_site",
            "sub_expiry_3d_tg",
            "sub_expired_tg",
        ]
        assert body["botConfigured"] is True
        assert body["botUsername"] == "vektor_ege_bot"
        assert "expiring24hCount" in body["summary"]
        assert "tgActiveCount" in body["summary"]


def test_admin_notification_rules_scheduler_and_site_config(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TEACHER_AGENT_IGNORE_DOTENV", "1")
    secret = "adm-ntf-rules-tok"
    hdr = {"X-Admin-Token": secret}
    app = create_app(_make_settings(tmp_path, "rules_sched", admin_token=secret))

    sent_tg: list[dict] = []

    def _mock_tg(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/sendMessage"):
            sent_tg.append(json.loads(request.content.decode("utf-8") or "{}"))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": len(sent_tg) + 1}})

    with TestClient(app) as c_adm, TestClient(app) as c_stu:
        db = app.state.db
        ta_store = app.state.teacher_agent_store
        assert c_stu.post("/api/auth/register", json={"username": "site_stu", "password": "secret123"}).status_code == 200

        # Кастомизируем 24h TG + отключаем 3d TG + кастомизируем 24h на сайте
        r_upd_24 = c_adm.post(
            "/api/admin/notifications/rules/sub_expiry_24h_tg",
            headers=hdr,
            json={
                "enabled": True,
                "leadHours": 30,
                "titleTemplate": "Срочно: тариф {plan} истекает",
                "bodyTemplate": "Цена продления {price}, дата {expiresAt}",
                "buttonText": "Продлить тариф",
                "buttonUrl": "{renewUrl}",
            },
        )
        assert r_upd_24.status_code == 200
        assert r_upd_24.json()["rule"]["customized"] is True
        assert r_upd_24.json()["rule"]["leadHours"] == 30.0

        r_dis_3d = c_adm.post(
            "/api/admin/notifications/rules/sub_expiry_3d_tg",
            headers=hdr,
            json={
                "enabled": False,
                "leadHours": 72,
                "titleTemplate": "3 дня {plan}",
                "bodyTemplate": "Тест отключения",
                "buttonText": "Продлить",
                "buttonUrl": "{renewUrl}",
            },
        )
        assert r_dis_3d.status_code == 200
        assert r_dis_3d.json()["rule"]["enabled"] is False

        r_upd_site = c_adm.post(
            "/api/admin/notifications/rules/sub_expiry_24h_site",
            headers=hdr,
            json={
                "enabled": False,
                "leadHours": 12,
                "titleTemplate": "Оплатите {plan}",
                "bodyTemplate": "Осталось 12 часов до {expiresAt}",
                "buttonText": "",
                "buttonUrl": "",
            },
        )
        assert r_upd_site.status_code == 200

        r_ta = c_stu.get("/api/teacher-agent/state")
        assert r_ta.status_code == 200
        exp_notice = r_ta.json()["config"]["expiryNotice"]
        assert exp_notice["enabled"] is False
        assert exp_notice["leadHours"] == 12.0
        assert exp_notice["titleTemplate"] == "Оплатите {plan}"
        assert exp_notice["bodyTemplate"] == "Осталось 12 часов до {expiresAt}"

        # Пользователи с разными сроками окончания подписки
        u_10h = db.create_user("ntf_10h", "secret123", display_name="User 10h")
        u_48h = db.create_user("ntf_48h", "secret123", display_name="User 48h")
        u_muted = db.create_user("ntf_muted", "secret123", display_name="User Muted")
        db.upsert_telegram_binding("chat-10h", user_id=u_10h.id, notifications_enabled=True)
        db.upsert_telegram_binding("chat-48h", user_id=u_48h.id, notifications_enabled=True)
        db.upsert_telegram_binding("chat-muted", user_id=u_muted.id, notifications_enabled=False)

        now_utc = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
        for uid, plan_id, hrs in [
            (u_10h.id, "pro", 10),
            (u_48h.id, "start", 48),
            (u_muted.id, "pro", 10),
        ]:
            oid = f"user-{uid}"
            ta_store.set_subscription(oid, plan_id, provider="tbank")
            with ta_store.transaction() as conn:
                conn.execute(
                    "UPDATE ta_subscriptions SET expires_at = %s WHERE owner_id = %s",
                    ((now_utc + timedelta(hours=hrs)).isoformat(), oid),
                )

        async def _mocked_tick(tick_now: datetime) -> dict:
            async with httpx.AsyncClient(transport=httpx.MockTransport(_mock_tg)) as http_cli:
                app.state.telegram.client._http_getter = lambda: http_cli
                return await app.state.scheduler.run_once(now=tick_now)

        res1 = c_adm.portal.call(partial(_mocked_tick, now_utc))
        assert res1["subscriptionRemindersCount"] == 1
        assert res1["subscriptionReminders"] == [
            {"ownerId": f"user-{u_10h.id}", "userId": u_10h.id, "planId": "pro", "kind": "24h"}
        ]
        assert len(sent_tg) == 1
        assert sent_tg[0]["chat_id"] == "chat-10h"
        assert "Срочно: тариф Про истекает" in sent_tg[0]["text"]
        assert "Цена продления 1 990 ₽" in sent_tg[0]["text"]
        kb = sent_tg[0]["reply_markup"]
        assert kb["inline_keyboard"][0][0]["text"] == "Продлить тариф"

        # При выключенном 24h и включённом 3d напоминание «через 3 дня» НЕ уходит, если осталось < 24h
        c_adm.post(
            "/api/admin/notifications/rules/sub_expiry_24h_tg",
            headers=hdr,
            json={
                "enabled": False,
                "leadHours": 24,
                "titleTemplate": "Выкл",
                "bodyTemplate": "Выкл",
                "buttonText": "",
                "buttonUrl": "",
            },
        )
        c_adm.post(
            "/api/admin/notifications/rules/sub_expiry_3d_tg",
            headers=hdr,
            json={
                "enabled": True,
                "leadHours": 72,
                "titleTemplate": "Через 3 дня",
                "bodyTemplate": "Тело 3 дня",
                "buttonText": "Продлить",
                "buttonUrl": "{renewUrl}",
            },
        )
        u_12h = db.create_user("ntf_12h", "secret123", display_name="User 12h")
        db.upsert_telegram_binding("chat-12h", user_id=u_12h.id, notifications_enabled=True)
        ta_store.set_subscription(f"user-{u_12h.id}", "pro", provider="tbank")
        with ta_store.transaction() as conn:
            conn.execute(
                "UPDATE ta_subscriptions SET expires_at = %s WHERE owner_id = %s",
                ((now_utc + timedelta(hours=12)).isoformat(), f"user-{u_12h.id}"),
            )

        res2 = c_adm.portal.call(partial(_mocked_tick, now_utc))
        rem_owners_2 = {r["ownerId"] for r in res2["subscriptionReminders"]}
        assert f"user-{u_12h.id}" not in rem_owners_2
        assert (f"user-{u_48h.id}", "3d") in {(r["ownerId"], r["kind"]) for r in res2["subscriptionReminders"]}

        # Сброс одного правила и сброс всех
        r_reset_one = c_adm.post(
            "/api/admin/notifications/rules/reset",
            headers=hdr,
            json={"ruleId": "sub_expiry_24h_tg"},
        )
        assert r_reset_one.status_code == 200
        by_id_one = {r["id"]: r for r in r_reset_one.json()["rules"]}
        assert by_id_one["sub_expiry_24h_tg"]["customized"] is False
        assert by_id_one["sub_expiry_24h_tg"]["leadHours"] == 24.0
        assert by_id_one["sub_expiry_24h_site"]["customized"] is True

        r_reset_all = c_adm.post(
            "/api/admin/notifications/rules/reset",
            headers=hdr,
            json={"ruleId": "all"},
        )
        assert r_reset_all.status_code == 200
        assert all(not r["customized"] for r in r_reset_all.json()["rules"])


def test_admin_notifications_manual_send_and_realtime_visibility(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TEACHER_AGENT_IGNORE_DOTENV", "1")
    secret = "adm-ntf-send-tok"
    hdr = {"X-Admin-Token": secret}
    app = create_app(
        _make_settings(
            tmp_path,
            "manual_send",
            admin_token=secret,
            admin_phones=("79140009988",),
        )
    )

    sent_tg: list[dict] = []

    def _mock_tg(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/sendMessage"):
            sent_tg.append(json.loads(request.content.decode("utf-8") or "{}"))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": len(sent_tg) + 1}})

    with TestClient(app) as c_adm, TestClient(app) as c_exp_ok, TestClient(app) as c_free:
        db = app.state.db
        ta_store = app.state.teacher_agent_store

        # Админ с выключенными уведомлениями в боте — тест себе должен игнорировать mute
        u_adm = db.create_user("ntf_admin_self", "secret123", display_name="Admin Self")
        db.admin_set_user_role(u_adm.id, "admin")
        with db._pool.connection() as conn, conn.transaction():
            conn.execute(
                "UPDATE oltp.users SET phone = %s, contact_verified = TRUE WHERE id = %s",
                ("+79140009988", u_adm.id),
            )
        db.upsert_telegram_binding(
            "chat-adm-self",
            user_id=u_adm.id,
            phone_digits="79140009988",
            notifications_enabled=False,
        )

        # Целевые ученики (expiring <= 24h active & muted + free)
        assert c_exp_ok.post("/api/auth/register", json={"username": "exp_ok_u", "password": "secret123"}).status_code == 200
        u_exp_ok_id = int(c_exp_ok.get("/api/me").json()["user"]["id"])
        db.upsert_telegram_binding("chat-exp-ok", user_id=u_exp_ok_id, notifications_enabled=True)

        u_exp_muted = db.create_user("exp_muted_u", "secret123", display_name="Exp Muted")
        db.upsert_telegram_binding("chat-exp-muted", user_id=u_exp_muted.id, notifications_enabled=False)

        assert c_free.post("/api/auth/register", json={"username": "free_u", "password": "secret123"}).status_code == 200
        u_free_id = int(c_free.get("/api/me").json()["user"]["id"])
        db.upsert_telegram_binding("chat-free-u", user_id=u_free_id, notifications_enabled=True)

        soon_iso = (datetime.now(timezone.utc) + timedelta(hours=10)).isoformat()
        for uid in (u_exp_ok_id, u_exp_muted.id):
            ta_store.set_subscription(f"user-{uid}", "pro", provider="tbank")
            with ta_store.transaction() as conn:
                conn.execute(
                    "UPDATE ta_subscriptions SET expires_at = %s WHERE owner_id = %s",
                    (soon_iso, f"user-{uid}"),
                )
        ta_store.set_subscription(f"user-{u_free_id}", "free", provider="free")

        mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_tg))
        app.state.telegram.client._http_getter = lambda: mock_http
        try:
            # 1. Тест себе игнорирует mute
            r_self = c_adm.post(
                "/api/admin/notifications/send",
                headers=hdr,
                json={
                    "channel": "telegram",
                    "audience": "self",
                    "title": "Тест себе",
                    "body": "Проверка админской отправки",
                    "buttonText": "Открыть",
                    "buttonUrl": "/admin",
                    "respectMute": True,
                },
            )
            assert r_self.status_code == 200
            d_self = r_self.json()
            assert d_self["sentTelegram"] == 1
            assert sent_tg[-1]["chat_id"] == "chat-adm-self"
            assert "Тест себе" in sent_tg[-1]["text"]

            # 2. Массовая рассылка expiring_24h на оба канала (telegram + site), уважая mute
            before_tg_len = len(sent_tg)
            r_mass = c_adm.post(
                "/api/admin/notifications/send",
                headers=hdr,
                json={
                    "channel": "both",
                    "audience": "expiring_24h",
                    "title": "Подписка истекает завтра",
                    "body": "Успейте продлить тариф без перерыва.",
                    "buttonText": "Продлить сейчас",
                    "buttonUrl": "/teacher-agent",
                    "respectMute": True,
                },
            )
            assert r_mass.status_code == 200
            d_mass = r_mass.json()
            assert d_mass["sentTelegram"] == 1
            assert d_mass["skippedTelegram"] == 1
            assert d_mass["sitePublished"] is True
            assert d_mass["recipientsTotal"] == 2
            new_msgs = sent_tg[before_tg_len:]
            assert len(new_msgs) == 1
            assert new_msgs[0]["chat_id"] == "chat-exp-ok"

            # Проверяем realtime видимость: получатель видит admin.notice, бесплатный ученик — нет
            ev_ok = c_exp_ok.get("/api/realtime/recent?channel=student").json()["events"]
            admin_notices_ok = [e for e in ev_ok if e.get("eventType") == "admin.notice"]
            assert len(admin_notices_ok) == 1
            assert admin_notices_ok[0]["title"] == "Подписка истекает завтра"
            assert set(admin_notices_ok[0]["payload"]["targetUserIds"]) == {u_exp_ok_id, u_exp_muted.id}

            ev_tutor = c_exp_ok.get("/api/realtime/recent?channel=tutor").json()["events"]
            admin_notices_tutor = [e for e in ev_tutor if e.get("eventType") == "admin.notice"]
            assert len(admin_notices_tutor) == 1
            assert admin_notices_tutor[0]["payload"]["campaignId"] == admin_notices_ok[0]["payload"]["campaignId"]

            ev_free = c_free.get("/api/realtime/recent?channel=student").json()["events"]
            assert [e for e in ev_free if e.get("eventType") == "admin.notice"] == []

            # 3. Точечная отправка по ID пользователя + история кампаний + сводка
            r_state = c_adm.get("/api/admin/notifications", headers=hdr)
            assert r_state.status_code == 200
            st = r_state.json()
            assert st["summary"]["expiring24hCount"] == 2
            assert st["summary"]["campaignsTotal"] == 2
            assert len(st["campaigns"]) == 2
            assert st["campaigns"][0]["audience"] == "expiring_24h"
        finally:
            c_adm.portal.call(mock_http.aclose)
