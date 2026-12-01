"""Тесты Admin API (/api/admin/*), PostgreSQL 17 и изоляции Headless API."""

from __future__ import annotations

from pathlib import Path
import uuid

from fastapi.testclient import TestClient
import pytest

from backend.api import create_api_app
from backend.config import AIConfig, GoogleOAuthConfig, OtpDeliveryConfig, Settings
import httpx
from backend.main import create_app
from databases.postgres.store import PostgresDatabase
from tests.pg_test_utils import get_test_pg_url


def _pg_settings(tmp_path: Path, name: str = "admin_test", *, admin_token: str = "") -> Settings:
    return Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / name, seed_demo=False),
        admin_api_token=admin_token,
        ai=AIConfig(None, None, None, None, None),
        google=GoogleOAuthConfig(None, None),
    )


def test_headless_api_app_isolation_and_cors(tmp_path: Path) -> None:
    secret = "headless-adm-tok"
    app = create_api_app(_pg_settings(tmp_path, "headless", admin_token=secret))
    with TestClient(app) as client:
        r_health = client.get("/api/health")
        assert r_health.status_code == 200
        assert r_health.json() == {
            "ok": True,
            "db": "ok",
            "ai": {"enabled": False, "provider": None},
        }

        assert client.get("/api/admin/overview").status_code == 401
        r_over = client.get(
            "/api/admin/overview",
            headers={"Origin": "http://127.0.0.1:8772", "X-Admin-Token": secret},
        )
        assert r_over.status_code == 200
        assert r_over.json()["ok"] is True
        assert r_over.headers.get("access-control-allow-origin") == "http://127.0.0.1:8772"

        assert client.get("/openapi.json").status_code == 200
        assert client.get("/docs").status_code == 200

        # HTML-оболочка и статика в headless-приложении полностью отсутствуют
        assert client.get("/").status_code == 404
        assert client.get("/brandbook").status_code == 404
        assert client.get("/admin").status_code == 404
        assert client.get("/terms").status_code == 404
        assert client.get("/refunds").status_code == 404
        assert client.get("/app.js").status_code == 404
        assert client.get("/ux-ui/styles/base.css").status_code == 404


def test_admin_api_postgres_full_flow(tmp_path: Path) -> None:
    secret = "adm-pg-full-tok"
    hdr = {"X-Admin-Token": secret}
    app = create_app(_pg_settings(tmp_path, admin_token=secret))
    with TestClient(app) as client, TestClient(app) as c_tut, TestClient(app) as c_stu:
        r_adm = client.get("/admin")
        assert r_adm.status_code == 200
        assert '"site":"admin"' in r_adm.text
        assert client.get("/views/admin.js").status_code == 200
        assert client.get("/api/admin/ping").status_code == 401
        assert client.get("/api/admin/ping", headers=hdr).json() == {"ok": True, "authMode": "token"}
        assert client.get("/api/health").json() == {
            "ok": True,
            "db": "ok",
            "ai": {"enabled": False, "provider": None},
        }

        # Создаём реального репетитора, две заявки (1 завершённую для GMV + 1 открытую для модерации) и заявку на выплату
        assert c_tut.post("/api/auth/register", json={"username": "adm_tut1", "password": "secret123", "role": "tutor"}).status_code == 200
        assert c_stu.post("/api/auth/register", json={"username": "adm_stu1", "password": "secret123"}).status_code == 200
        tut_uid = c_tut.get("/api/me").json()["user"]["id"]
        stu_uid = c_stu.get("/api/me").json()["user"]["id"]
        target_tid = c_tut.put(
            "/api/tutor/profile",
            json={"name": "Репетитор Админ", "subject": "bio", "subjects": ["bio"], "city": "Якутск", "timezone": "UTC+9", "price": 1200, "published": True, "slots": {"1": ["18:00", "19:00"]}},
        ).json()["tutor"]["id"]
        app.state.db.topup_wallet(stu_uid, amount_rub=3000, plan_id="wallet_topup")
        bk_done = c_stu.post("/api/bookings", json={"tutorId": target_tid, "offerPrice": 1200, "hour": "18:00"}).json()["booking"]["id"]
        assert c_tut.post(f"/api/bookings/{bk_done}/accept").status_code == 200
        assert c_tut.post(f"/api/bookings/{bk_done}/complete").status_code == 200
        bk_req = c_stu.post("/api/bookings", json={"tutorId": target_tid, "offerPrice": 1000, "hour": "19:00"}).json()["booking"]["id"]

        app.state.db.topup_wallet(tut_uid, amount_rub=2000, plan_id="tutor_deposit")
        r_po = c_tut.post(
            "/api/tutor/payouts",
            json={"tutorId": target_tid, "method": "sbp", "bank": "Сбербанк", "phone": "+7 (914) 210-01-99", "amount": 500, "npdReceipt": False},
        )
        assert r_po.status_code == 200
        target_pid = r_po.json()["payout"]["id"]

        r_arch = client.get("/api/admin/architecture", headers=hdr)
        assert r_arch.status_code == 200
        arch = r_arch.json()
        assert arch["ok"] is True
        layer_ids = {item["id"] for item in arch["layers"]}
        assert {"uiKit", "headlessApi", "spaShell", "postgres", "polars", "airflow", "grafana"} == layer_ids

        r_over = client.get("/api/admin/overview", headers=hdr)
        assert r_over.status_code == 200
        over = r_over.json()
        assert over["ok"] is True
        assert over["storage"]["mode"] == "postgres"
        assert over["storage"]["postgres"] == "ok"
        assert over["kpi"]["tutorsCount"] == 1
        assert over["kpi"]["requestsCount"] == 2
        assert over["kpi"]["payoutsCount"] == 1
        assert over["kpi"]["gmvRub"] > 0
        assert over["kpi"]["feeRub"] > 0
        assert over["kpi"]["payoutRub"] > 0
        assert len(over["channelShare"]) >= 1
        assert len(over["dailySeries"]) >= 1

        # Регистрируем пользователя и меняем его роль через Admin API
        r_reg = client.post(
            "/api/auth/register",
            json={"username": "adm_target", "password": "secret123", "displayName": "Тимур"},
        )
        assert r_reg.status_code == 200
        uid = r_reg.json()["user"]["id"]

        r_users = client.get("/api/admin/users", headers=hdr)
        assert r_users.status_code == 200
        assert any(u["id"] == uid and u["role"] == "student" for u in r_users.json()["users"])

        r_role = client.post(f"/api/admin/users/{uid}/role", json={"role": "admin"}, headers=hdr)
        assert r_role.status_code == 200
        assert r_role.json()["user"]["role"] == "admin"

        assert client.post(f"/api/admin/users/{uid}/role", json={"role": "superuser"}, headers=hdr).status_code == 400
        assert client.post("/api/admin/users/999999/role", json={"role": "tutor"}, headers=hdr).status_code == 404

        # Модерация преподавателя
        tutors = client.get("/api/admin/tutors", headers=hdr).json()["tutors"]
        assert len(tutors) == 1
        r_mod = client.post(
            f"/api/admin/tutors/{target_tid}/moderate",
            json={"verified": True, "bumped": True, "tariffId": "trial5k"},
            headers=hdr,
        )
        assert r_mod.status_code == 200
        mod_t = r_mod.json()["tutor"]
        assert mod_t["verified"] is True
        assert mod_t["bumpedToday"] is True
        assert mod_t["tariffId"] == "trial5k"
        assert client.post(
            f"/api/admin/tutors/{target_tid}/moderate",
            json={"tariffId": "vip999"},
            headers=hdr,
        ).status_code == 400
        assert client.post("/api/admin/tutors/missing-tutor/moderate", json={"verified": True}, headers=hdr).status_code == 404

        # Статусы заявок
        reqs = client.get("/api/admin/requests", headers=hdr).json()["requests"]
        assert len(reqs) == 2
        r_req_upd = client.post(f"/api/admin/requests/{bk_req}/status", json={"status": "accepted"}, headers=hdr)
        assert r_req_upd.status_code == 200
        assert r_req_upd.json()["request"]["status"] == "accepted"
        r_req_ref = client.post(f"/api/admin/requests/{bk_req}/status", json={"status": "refunded"}, headers=hdr)
        assert r_req_ref.status_code == 200
        assert r_req_ref.json()["request"]["status"] == "refunded"
        assert client.post(f"/api/admin/requests/{bk_req}/status", json={"status": "invalid"}, headers=hdr).status_code == 400
        assert client.post("/api/admin/requests/missing-req/status", json={"status": "accepted"}, headers=hdr).status_code == 404

        # Статусы выплат
        payouts = client.get("/api/admin/payouts", headers=hdr).json()["payouts"]
        assert len(payouts) == 1
        r_pay_ok = client.post(f"/api/admin/payouts/{target_pid}/status", json={"status": "succeeded"}, headers=hdr)
        assert r_pay_ok.status_code == 200
        assert r_pay_ok.json()["payout"]["status"] == "succeeded"
        assert r_pay_ok.json()["payout"]["paidAt"] is not None
        r_pay_rej = client.post(f"/api/admin/payouts/{target_pid}/status", json={"status": "rejected"}, headers=hdr)
        assert r_pay_rej.status_code == 200
        assert r_pay_rej.json()["payout"]["status"] == "rejected"
        assert client.post(f"/api/admin/payouts/{target_pid}/status", json={"status": "bad"}, headers=hdr).status_code == 400
        assert client.post("/api/admin/payouts/missing-pay/status", json={"status": "succeeded"}, headers=hdr).status_code == 404

        # Outbox
        outbox = client.get("/api/admin/outbox", headers=hdr).json()["events"]
        assert len(outbox) >= 6
        event_types = {ev["eventType"] for ev in outbox}
        assert "admin.user.role_updated" in event_types
        assert "admin.tutor.moderated" in event_types
        assert "admin.request.accepted" in event_types
        assert "admin.payout.succeeded" in event_types


def test_admin_api_pg17_outbox_contract(tmp_path: Path, pg_url: str) -> None:
    suffix = uuid.uuid4().hex[:8]
    uname = f"adm_pg_{suffix}"
    secret = "adm-pg17-tok"
    hdr = {"X-Admin-Token": secret}

    PostgresDatabase(pg_url, seed_demo=False, min_size=1, max_size=2).close()
    settings = Settings(
        data_dir=tmp_path,
        database_url=pg_url,
        admin_api_token=secret,
        ai=AIConfig(None, None, None, None, None),
        google=GoogleOAuthConfig(None, None),
    )
    app = create_api_app(settings)
    with TestClient(app) as client, TestClient(app) as c_tut, TestClient(app) as c_stu:
        assert client.get("/api/admin/overview").status_code == 401

        # Создаём реального репетитора, заявку и выплату (без seed_demo)
        assert c_tut.post("/api/auth/register", json={"username": f"pg_tut_{suffix}", "password": "secret123", "role": "tutor"}).status_code == 200
        assert c_stu.post("/api/auth/register", json={"username": f"pg_stu_{suffix}", "password": "secret123"}).status_code == 200
        tut_uid = c_tut.get("/api/me").json()["user"]["id"]
        stu_uid = c_stu.get("/api/me").json()["user"]["id"]
        tid = c_tut.put(
            "/api/tutor/profile",
            json={"name": "ПГ Репетитор", "subject": "bio", "subjects": ["bio"], "city": "Якутск", "timezone": "UTC+9", "price": 1100, "published": True, "slots": {"1": ["18:00"]}},
        ).json()["tutor"]["id"]
        app.state.db.topup_wallet(stu_uid, amount_rub=2000, plan_id="wallet_topup")
        req_id = c_stu.post("/api/bookings", json={"tutorId": tid, "offerPrice": 1100, "hour": "18:00"}).json()["booking"]["id"]
        app.state.db.topup_wallet(tut_uid, amount_rub=2000, plan_id="tutor_deposit")
        pay_id = c_tut.post(
            "/api/tutor/payouts",
            json={"tutorId": tid, "method": "sbp", "bank": "Сбербанк", "phone": "+7 (914) 210-01-99", "amount": 500, "npdReceipt": False},
        ).json()["payout"]["id"]

        r_over = client.get("/api/admin/overview", headers=hdr)
        assert r_over.status_code == 200
        over = r_over.json()
        assert over["storage"]["mode"] == "postgres"
        assert over["storage"]["postgres"] == "ok"
        assert over["kpi"]["tutorsCount"] >= 1
        assert over["kpi"]["requestsCount"] >= 1
        assert over["kpi"]["payoutsCount"] >= 1

        # Регистрируем временного пользователя и меняем ему роль в PG
        r_reg = client.post("/api/auth/register", json={"username": uname, "password": "secret123"})
        assert r_reg.status_code == 200

        users = client.get("/api/admin/users", headers=hdr).json()["users"]
        pg_user = next(u for u in users if u["username"] == uname)
        r_role = client.post(f"/api/admin/users/{pg_user['id']}/role", json={"role": "tutor"}, headers=hdr)
        assert r_role.status_code == 200
        assert r_role.json()["user"]["role"] == "tutor"

        # Модерация репетитора, заявки и выплаты в PG17 + outbox
        r_mod = client.post(
            f"/api/admin/tutors/{tid}/moderate",
            json={"verified": True, "bumped": True, "tariffId": "trial5k"},
            headers=hdr,
        )
        assert r_mod.status_code == 200
        assert r_mod.json()["tutor"]["verified"] is True
        assert r_mod.json()["tutor"]["bumpedToday"] is True

        r_req = client.post(f"/api/admin/requests/{req_id}/status", json={"status": "accepted"}, headers=hdr)
        assert r_req.status_code == 200
        assert r_req.json()["request"]["status"] == "accepted"

        r_pay = client.post(f"/api/admin/payouts/{pay_id}/status", json={"status": "succeeded"}, headers=hdr)
        assert r_pay.status_code == 200
        assert r_pay.json()["payout"]["status"] == "succeeded"

        outbox = client.get("/api/admin/outbox", params={"limit": 20}, headers=hdr).json()["events"]
        ev_types = {e["eventType"] for e in outbox}
        assert "admin.user.role_updated" in ev_types
        assert "admin.tutor.moderated" in ev_types
        assert "admin.request.accepted" in ev_types
        assert "admin.payout.succeeded" in ev_types


def test_admin_api_token_auth_and_limit_clamp(tmp_path: Path) -> None:
    secret = "streamlit-secret-token-2027"
    settings = _pg_settings(tmp_path, "admin_token", admin_token=secret)
    app = create_api_app(settings)
    with TestClient(app) as c_anon, TestClient(app) as c_stu, TestClient(app) as c_adm:
        assert c_anon.get("/api/admin/ping").status_code == 401
        assert c_anon.get("/api/admin/overview").status_code == 401
        assert c_anon.get("/api/admin/ping", headers={"X-Admin-Token": "wrong"}).status_code == 403

        r_tok = c_anon.get("/api/admin/ping", headers={"X-Admin-Token": secret})
        assert r_tok.status_code == 200 and r_tok.json() == {"ok": True, "authMode": "token"}

        r_bearer = c_anon.get("/api/admin/overview", headers={"Authorization": f"Bearer {secret}"})
        assert r_bearer.status_code == 200 and r_bearer.json()["ok"] is True

        r_users = c_anon.get("/api/admin/users?limit=99999", headers={"X-Admin-Token": secret})
        assert r_users.status_code == 200 and r_users.json()["ok"] is True

        assert c_stu.post("/api/auth/register", json={"username": "stu_tok", "password": "secret123"}).status_code == 200
        assert c_stu.get("/api/admin/overview").status_code == 403

        assert c_adm.post("/api/auth/register", json={"username": "adm_tok", "password": "secret123"}).status_code == 200
        adm_uid = c_adm.get("/api/me").json()["user"]["id"]
        app.state.db.admin_set_user_role(adm_uid, "admin")
        r_sess = c_adm.get("/api/admin/ping")
        assert r_sess.status_code == 200 and r_sess.json() == {"ok": True, "authMode": "session"}


def test_admin_multirole_subscription_balance_and_strict_payments(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TEACHER_AGENT_IGNORE_DOTENV", "1")
    monkeypatch.delenv("TBANK_TERMINAL_KEY", raising=False)
    monkeypatch.delenv("TBANK_PASSWORD", raising=False)
    monkeypatch.delenv("YOOKASSA_SHOP_ID", raising=False)
    monkeypatch.delenv("YOOKASSA_SECRET_KEY", raising=False)
    monkeypatch.delenv("PALLY_SHOP_ID", raising=False)
    monkeypatch.delenv("PALLY_API_TOKEN", raising=False)

    app = create_api_app(
        Settings(
            data_dir=tmp_path,
            database_url=get_test_pg_url(tmp_path / "pg_admin_multi"),
            dev_demo_mode=True,
            allow_demo_payments=False,
            admin_require_auth=True,
        )
    )
    with TestClient(app) as client, TestClient(app) as c_user:
        # Обычный пользователь проверяет статус платежей и блокировку бесплатной активации / пополнения
        assert c_user.post("/api/auth/register", json={"username": "u_sub_test", "password": "secret123", "displayName": "Тест ИИ"}).status_code == 200
        me_u = c_user.get("/api/me").json()
        assert me_u["payments"]["demoPaymentsAllowed"] is False
        assert me_u["payments"]["enabled"] is False
        assert me_u["payments"]["provider"] == "none"

        # Покупка тарифа без эквайринга должна возвращать 503 и НЕ активировать подписку
        r_buy = c_user.post("/api/teacher-agent/subscription/checkout", json={"planId": "pro", "method": "sbp"})
        assert r_buy.status_code == 503
        assert r_buy.json()["detail"]["code"] == "payments_not_configured"
        ta_st = c_user.get("/api/teacher-agent/state").json()
        assert ta_st["subscription"]["planId"] == "free"

        # Пополнение без эквайринга (demo_payments_allowed=False) запрещено на обоих эндпоинтах
        r_top1 = c_user.post("/api/wallet/topup", json={"amount": 1000, "method": "sbp"})
        assert r_top1.status_code == 503
        assert r_top1.json()["detail"]["code"] == "payments_not_configured"
        r_top2 = c_user.post("/api/payments/topup", json={"amount": 1000, "method": "sbp"})
        assert r_top2.status_code == 503
        assert r_top2.json()["detail"]["code"] == "payments_not_configured"
        assert c_user.get("/api/wallet").json()["wallet"]["balanceRub"] == 0

        # Администратор назначает себе одновременно admin + ai-user
        assert client.post("/api/auth/register", json={"username": "adm_multi", "password": "secret123", "displayName": "Алексей"}).status_code == 200
        adm_uid = client.get("/api/me").json()["user"]["id"]
        app.state.db.admin_set_user_roles(adm_uid, ["ai-user", "admin"])
        adm_me = client.get("/api/me").json()["user"]
        assert adm_me["role"] == "admin"
        assert set(adm_me["roles"]) == {"admin", "ai-user"}
        assert adm_me["isAdmin"] is True

        # ensure_admin_role не затирает ai-user
        ensured = app.state.db.ensure_admin_role(adm_uid)
        assert ensured is not None and ensured.is_admin and ensured.has_role("ai-user")

        # Самоснятие admin запрещено
        r_demote = client.post(f"/api/admin/users/{adm_uid}/role", json={"roles": ["ai-user"]})
        assert r_demote.status_code == 400
        assert r_demote.json()["detail"]["code"] == "cannot_demote_self"

        # Администратор назначает мульти-роли, тариф ИИ и корректирует реальный баланс пользователю u_sub_test
        uid = me_u["user"]["id"]
        r_roles = client.post(f"/api/admin/users/{uid}/role", json={"roles": ["tutor", "ai-user"]})
        assert r_roles.status_code == 200
        assert set(r_roles.json()["user"]["roles"]) == {"tutor", "ai-user"}

        r_sub = client.post(f"/api/admin/users/{uid}/subscription", json={"planId": "pro"})
        assert r_sub.status_code == 200
        assert r_sub.json()["subscription"]["planId"] == "pro"
        assert r_sub.json()["user"]["subscription"]["planId"] == "pro"
        assert c_user.get("/api/teacher-agent/state").json()["subscription"]["planId"] == "pro"

        from datetime import datetime, timedelta, timezone

        first_started = r_sub.json()["subscription"]["startedAt"]
        first_exp_iso = r_sub.json()["subscription"]["expiresAt"]
        assert first_exp_iso is not None
        first_exp_dt = datetime.fromisoformat(first_exp_iso)
        now_utc = datetime.now(timezone.utc)
        assert timedelta(days=29) < (first_exp_dt - now_utc) < timedelta(days=31)

        # Продление на 1 месяц добавляет ровно +30 дней поверх текущего срока и сохраняет startedAt
        r_ext = client.post(f"/api/admin/users/{uid}/subscription", json={"planId": "pro", "durationDays": 30, "extend": True})
        assert r_ext.status_code == 200
        ext_sub = r_ext.json()["subscription"]
        assert ext_sub["planId"] == "pro"
        assert ext_sub["startedAt"] == first_started
        ext_exp_dt = datetime.fromisoformat(ext_sub["expiresAt"])
        assert timedelta(days=29, hours=23) < (ext_exp_dt - first_exp_dt) < timedelta(days=30, minutes=5)
        assert timedelta(days=59) < (ext_exp_dt - now_utc) < timedelta(days=61)

        # Нельзя продлить бесплатный тариф без выбора платного
        r_ext_free = client.post(f"/api/admin/users/{uid}/subscription", json={"planId": "free", "durationDays": 30, "extend": True})
        assert r_ext_free.status_code == 400
        assert r_ext_free.json()["detail"]["code"] == "cannot_extend_free"

        # Сброс на free обнуляет expiresAt; повторное «Продлить на месяц» с выбором платного подключает на 1 месяц
        r_reset_free = client.post(f"/api/admin/users/{uid}/subscription", json={"planId": "free"})
        assert r_reset_free.status_code == 200
        assert r_reset_free.json()["subscription"]["expiresAt"] is None
        r_first_start = client.post(f"/api/admin/users/{uid}/subscription", json={"planId": "start", "durationDays": 30, "extend": True})
        assert r_first_start.status_code == 200
        start_exp_dt = datetime.fromisoformat(r_first_start.json()["subscription"]["expiresAt"])
        assert timedelta(days=29) < (start_exp_dt - datetime.now(timezone.utc)) < timedelta(days=31)

        # Возвращаем pro для дальнейших проверок списка пользователей и тестируем просрочку в списке админки
        expired_iso = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
        with app.state.teacher_agent_store.transaction() as conn:
            conn.execute(
                "UPDATE ta_subscriptions SET expires_at = %s WHERE owner_id = %s",
                (expired_iso, f"user-{uid}"),
            )
        expired_in_list = next(x for x in client.get("/api/admin/users").json()["users"] if x["id"] == uid)
        assert expired_in_list["subscription"]["planId"] == "free"
        assert expired_in_list["subscription"]["status"] == "expired"
        assert expired_in_list["subscription"]["expiresAt"] == expired_iso

        assert client.post(f"/api/admin/users/{uid}/subscription", json={"planId": "pro"}).status_code == 200

        r_bal_add = client.post(f"/api/admin/users/{uid}/balance", json={"deltaRub": 1500, "reason": "Ручное зачисление"})
        assert r_bal_add.status_code == 200
        assert r_bal_add.json()["wallet"]["balanceRub"] == 1500
        assert r_bal_add.json()["user"]["wallet"]["balanceRub"] == 1500
        assert c_user.get("/api/wallet").json()["wallet"]["balanceRub"] == 1500
        assert c_user.get("/api/tutor/summary").json()["availableRub"] == 1500

        r_bal_sub = client.post(f"/api/admin/users/{uid}/balance", json={"deltaRub": -500, "reason": "Корректировка"})
        assert r_bal_sub.status_code == 200
        assert r_bal_sub.json()["wallet"]["balanceRub"] == 1000
        assert c_user.get("/api/wallet").json()["wallet"]["ledger"][0]["kind"] == "admin_debit"

        r_bal_over = client.post(f"/api/admin/users/{uid}/balance", json={"deltaRub": -5000})
        assert r_bal_over.status_code == 400
        assert r_bal_over.json()["code"] == "insufficient_balance"

        users_list = client.get("/api/admin/users").json()["users"]
        target_u = next(x for x in users_list if x["id"] == uid)
        assert target_u["subscription"]["planId"] == "pro"
        assert target_u["wallet"]["balanceRub"] == 1000


def test_admin_pregrant_phone_subscription_auto_activates_on_registration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEV_DEMO_MODE", "1")
    app = create_app(
        Settings(
            data_dir=tmp_path,
            database_url=get_test_pg_url(tmp_path / "pg_pregrant"),
            admin_require_auth=True,
            otp=OtpDeliveryConfig(
                whatsapp_provider="webhook",
                whatsapp_webhook_url="https://otp.local/wa",
                whatsapp_webhook_token="wa-tok",
            ),
        )
    )
    wa_codes: list[str] = []
    with TestClient(app) as adm_cli, TestClient(app) as stu_cli:
        import json

        def _wa_handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode("utf-8"))
            wa_codes.append(str(body.get("code") or ""))
            return httpx.Response(200, json={"ok": True, "id": f"wa-{len(wa_codes)}"})

        app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(_wa_handler))
        assert adm_cli.post("/api/auth/register", json={"username": "adm_pre", "password": "secret123"}).status_code == 200
        adm_uid = adm_cli.get("/api/me").json()["user"]["id"]
        app.state.db.ensure_admin_role(adm_uid)

        # 1. Предвыдача по номеру телефона (формат 8..., еще не зарегистрирован)
        r_bad_plan = adm_cli.post(
            "/api/admin/phone-subscriptions",
            json={"phone": "+7 (914) 555-66-77", "planId": "free", "durationDays": 30},
        )
        assert r_bad_plan.status_code == 400
        assert r_bad_plan.json()["detail"]["code"] == "invalid_plan"

        r_add = adm_cli.post(
            "/api/admin/phone-subscriptions",
            json={"phone": "8 (914) 555-66-77", "planId": "pro", "durationDays": 30, "note": "Преподаватель СВФУ"},
        )
        assert r_add.status_code == 200, r_add.text
        d_add = r_add.json()
        assert d_add["appliedImmediately"] is False
        assert d_add["item"]["phoneDigits"] == "79145556677"
        assert d_add["item"]["planId"] == "pro"
        assert d_add["item"]["durationDays"] == 30
        assert d_add["item"]["status"] == "pending"

        # 2. Продление ожидающей записи ещё на 1 месяц -> 60 дней
        r_ext = adm_cli.post(
            "/api/admin/phone-subscriptions",
            json={"phone": "79145556677", "planId": "pro", "durationDays": 30, "extend": True},
        )
        assert r_ext.status_code == 200
        assert r_ext.json()["item"]["durationDays"] == 60
        assert r_ext.json()["item"]["note"] == "Преподаватель СВФУ"

        # 3. Пользователь регистрируется через телефон (OTP send + verify)
        r_send = stu_cli.post(
            "/api/auth/phone/send",
            json={"phone": "+7 914 555-66-77", "country": "RU", "channel": "wa", "mode": "register"},
        )
        assert r_send.status_code == 200, r_send.text
        assert "demoCode" not in r_send.json()
        code = wa_codes[-1]
        r_ver = stu_cli.post(
            "/api/auth/phone/verify",
            json={"phone": "+7 914 555-66-77", "country": "RU", "channel": "wa", "code": code, "displayName": "Мария СВФУ"},
        )
        assert r_ver.status_code == 200, r_ver.text
        new_uid = r_ver.json()["user"]["id"]

        # Подписка pro уже активна на ~60 дней сразу после регистрации
        from datetime import datetime, timedelta, timezone

        ta_st = stu_cli.get("/api/teacher-agent/state").json()
        assert ta_st["subscription"]["planId"] == "pro"
        assert ta_st["subscription"]["provider"] == "admin"
        exp_dt = datetime.fromisoformat(ta_st["subscription"]["expiresAt"])
        now_utc = datetime.now(timezone.utc)
        assert timedelta(days=59) < (exp_dt - now_utc) < timedelta(days=61)

        # Запись в предвыданных помечена claimed с привязкой к new_uid
        pre_items = adm_cli.get("/api/admin/phone-subscriptions").json()["items"]
        claimed_rec = next(x for x in pre_items if x["phoneDigits"] == "79145556677")
        assert claimed_rec["status"] == "claimed"
        assert claimed_rec["claimedByUserId"] == new_uid

        # 4. Повторная выдача через ту же форму на уже зарегистрированный номер -> применяется сразу (+30 дней)
        r_again = adm_cli.post(
            "/api/admin/phone-subscriptions",
            json={"phone": "+7 (914) 555-66-77", "planId": "pro", "durationDays": 30},
        )
        assert r_again.status_code == 200
        d_again = r_again.json()
        assert d_again["appliedImmediately"] is True
        assert d_again["userId"] == new_uid
        exp_after = datetime.fromisoformat(d_again["subscription"]["expiresAt"])
        assert timedelta(days=89) < (exp_after - now_utc) < timedelta(days=91)

        # 5. Добавление и удаление ещё одной ожидающей записи
        r_tmp = adm_cli.post(
            "/api/admin/phone-subscriptions",
            json={"phone": "+7 999 111-22-33", "planId": "start", "durationDays": 30},
        )
        assert r_tmp.status_code == 200
        r_del = adm_cli.delete("/api/admin/phone-subscriptions/79991112233")
        assert r_del.status_code == 200
        assert r_del.json()["removed"] is True
        assert all(x["phoneDigits"] != "79991112233" for x in r_del.json()["items"])


def test_admin_moderate_user_verified_and_timed_top_boost(tmp_path: Path) -> None:
    from datetime import datetime, timedelta, timezone

    secret = "adm-mod-tok"
    hdr = {"X-Admin-Token": secret}
    app = create_api_app(_pg_settings(tmp_path, "admin_user_mod", admin_token=secret))
    with TestClient(app) as client:
        # 1. Создаём пользователя-репетитора и сохраняем его анкету в каталоге
        uname = f"mod_tut_{uuid.uuid4().hex[:6]}"
        r_reg = client.post("/api/auth/register", json={"username": uname, "password": "secret123", "displayName": "Ольга Модерация", "role": "tutor"})
        assert r_reg.status_code == 200
        uid = int(r_reg.json()["user"]["id"])
        assert client.post(f"/api/admin/users/{uid}/role", json={"roles": ["tutor"]}, headers=hdr).status_code == 200

        r_prof = client.put(
            "/api/tutor/profile",
            json={
                "name": "Ольга Модерация",
                "subject": "Математика",
                "city": "Якутск",
                "rate": 1800,
                "subjects": ["math"],
                "slots": {"1": ["10:00"]},
                "published": True,
            },
        )
        assert r_prof.status_code == 200, r_prof.text
        tutors_before = client.get("/api/tutors").json()["tutors"]
        own_tut_before = next(t for t in tutors_before if t["name"] == "Ольга Модерация")
        assert own_tut_before["verified"] is False
        assert own_tut_before["bumpedToday"] is False

        # 2. Выдаём галочку и поднимаем в топ по конкретной дате (bumpedUntil = сегодня + 7 дней)
        target_ymd = (datetime.now(timezone.utc) + timedelta(days=7)).date().isoformat()
        r_mod1 = client.post(
            f"/api/admin/users/{uid}/moderate",
            json={"verified": True, "bumped": True, "bumpedUntil": target_ymd},
            headers=hdr,
        )
        assert r_mod1.status_code == 200, r_mod1.text
        u1 = r_mod1.json()["user"]
        assert u1["verified"] is True
        assert u1["bumped"] is True
        assert str(u1["bumpedUntil"]).startswith(target_ymd)
        assert u1["tutorsCount"] >= 1

        # Из списка пользователей и в каталоге /api/tutors видно галочку и активный топ со сроком
        u_listed = next(x for x in client.get("/api/admin/users", headers=hdr).json()["users"] if x["id"] == uid)
        assert u_listed["verified"] is True
        assert u_listed["bumped"] is True
        assert str(u_listed["bumpedUntil"]).startswith(target_ymd)

        tutors_after = client.get("/api/tutors").json()["tutors"]
        own_tut_after = next(t for t in tutors_after if t["id"] == own_tut_before["id"])
        assert own_tut_after["verified"] is True
        assert own_tut_after["bumpedToday"] is True
        assert str(own_tut_after["bumpedUntil"]).startswith(target_ymd)

        # Прошедшая дата отклоняется с 400
        past_ymd = (datetime.now(timezone.utc) - timedelta(days=2)).date().isoformat()
        assert client.post(
            f"/api/admin/users/{uid}/moderate",
            json={"bumped": True, "bumpedUntil": past_ymd},
            headers=hdr,
        ).status_code == 400

        # 3. Если срок bumped_until истёк в БД, топ автоматически выключается
        past_dt = datetime.now(timezone.utc) - timedelta(hours=1)
        with app.state.db._pool.connection() as conn:
            with conn.transaction():
                conn.execute("UPDATE oltp.users SET bumped_until = %s WHERE id = %s", (past_dt, uid))
                conn.execute("UPDATE oltp.tutors SET bumped_until = %s WHERE user_id = %s", (past_dt, uid))

        u_expired = next(x for x in client.get("/api/admin/users", headers=hdr).json()["users"] if x["id"] == uid)
        assert u_expired["bumped"] is False
        assert u_expired["bumpedUntil"] is None
        tut_expired = next(t for t in client.get("/api/tutors").json()["tutors"] if t["id"] == own_tut_before["id"])
        assert tut_expired["bumpedToday"] is False

        # 4. Продление на bumpDays=10, затем снятие галочки и снятие с топа
        r_days = client.post(
            f"/api/admin/users/{uid}/moderate",
            json={"bumped": True, "bumpDays": 10},
            headers=hdr,
        )
        assert r_days.status_code == 200
        assert r_days.json()["user"]["bumped"] is True

        r_clear = client.post(
            f"/api/admin/users/{uid}/moderate",
            json={"verified": False, "bumped": False},
            headers=hdr,
        )
        assert r_clear.status_code == 200
        u_clr = r_clear.json()["user"]
        assert u_clr["verified"] is False
        assert u_clr["bumped"] is False
        assert u_clr["bumpedUntil"] is None

        tut_clr = next(t for t in client.get("/api/tutors").json()["tutors"] if t["id"] == own_tut_before["id"])
        assert tut_clr["verified"] is False
        assert tut_clr["bumpedToday"] is False

