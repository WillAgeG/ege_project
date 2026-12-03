"""Тесты изолированного админ-сервиса (`backend.admin_app`) и редиректа `/admin`."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.admin_app import create_admin_app
from backend.config import AIConfig, GoogleOAuthConfig, Settings, TelegramAuthConfig
from backend.main import create_app
from tests.pg_test_utils import get_test_pg_url


def test_standalone_admin_app_routes_isolation_and_bot_origin(tmp_path: Path) -> None:
    secret = "adm-standalone-secret"
    hdr = {"X-Admin-Token": secret}
    settings = Settings(
        data_dir=tmp_path / "adm_data",
        database_url=get_test_pg_url(tmp_path / "adm_standalone", seed_demo=False),
        admin_api_token=secret,
        admin_allowed_phones=("79142764960",),
        public_base_url="https://vektorpro.tech",
        admin_public_url="https://admin.vektorpro.tech",
        telegram=TelegramAuthConfig(
            bot_token="123456:test-token",
            bot_username="vektor_ege_bot",
        ),
        ai=AIConfig(None, None, None, None, None),
        google=GoogleOAuthConfig(None, None),
    )
    app = create_admin_app(settings)
    with TestClient(app) as client:
        # 1. Изолированный админ-сервис не поднимает фоновые демоны и воркеры
        assert app.state.scheduler.status()["running"] is False
        assert getattr(app.state.telegram, "_polling_task", None) is None
        assert getattr(app.state.telegram, "_webhook_sync_task", None) is None
        assert getattr(app.state, "teacher_agent", None) is None
        assert getattr(app.state, "dsh_worker", None) is None

        # 2. Shell, SEO disallow, health, /api/me и базовые админские эндпоинты работают
        r_root = client.get("/")
        assert r_root.status_code == 200
        assert "/views/admin.js" in r_root.text
        assert "/styles/admin.css" in r_root.text
        assert '"site":"admin"' in r_root.text

        r_adm_path = client.get("/admin")
        assert r_adm_path.status_code == 200
        assert '"site":"admin"' in r_adm_path.text

        r_robots = client.get("/robots.txt")
        assert r_robots.status_code == 200
        assert "Disallow: /" in r_robots.text

        r_health = client.get("/api/health")
        assert r_health.status_code == 200
        j_health = r_health.json()
        assert j_health["ok"] is True
        assert j_health["service"] == "vektor-admin"
        assert j_health["db"] == "ok"

        r_me = client.get("/api/me")
        assert r_me.status_code == 200
        assert "user" in r_me.json()
        assert "providers" in r_me.json()

        for path in (
            "/api/admin/overview",
            "/api/admin/plan-limits",
            "/api/admin/ai-analytics?window=24h&model=all",
            "/api/admin/notifications",
        ):
            res = client.get(path, headers=hdr)
            assert res.status_code == 200, f"{path} failed: {res.status_code} {res.text}"

        # Пользовательский сайт в уведомлениях по-прежнему указывает на https://vektorpro.tech
        ntf_body = client.get("/api/admin/notifications", headers=hdr).json()
        assert ntf_body["siteUrl"] == "https://vektorpro.tech"

        # 3. Пользовательские и внешние webhook/product роуты отсутствуют (404)
        for blocked_path, method in (
            ("/student", "GET"),
            ("/tutor", "GET"),
            ("/api/teacher-agent/state", "GET"),
            ("/api/telegram/webhook", "POST"),
            ("/api/payments/yookassa/webhook", "POST"),
        ):
            res = client.request(method, blocked_path)
            assert res.status_code == 404, f"expected 404 for {method} {blocked_path}, got {res.status_code}"

        # 4. CSRF и resolve_bot_auth_origin доверяют admin_public_url, не ломая ссылки на основной сайт
        r_start = client.post(
            "/api/admin/auth/phone/start",
            json={"phone": "+79142764960"},
            headers={"Origin": "https://admin.vektorpro.tech"},
            cookies={"pvm_admin_session": "dummy-cookie-for-csrf-check"},
        )
        assert r_start.status_code == 200, r_start.text
        tok = r_start.json()["botAuthToken"]
        assert tok
        rec = app.state.db.get_oauth_state_data(tok, "admin_telegram_bot_auth")
        assert rec is not None
        meta = json.loads(rec["codeVerifier"])
        assert meta["returnOrigin"] == "https://admin.vektorpro.tech"


def test_main_app_admin_redirect_when_configured_and_local_fallback(tmp_path: Path) -> None:
    s_redir = Settings(
        data_dir=tmp_path / "main_redir",
        database_url=get_test_pg_url(tmp_path / "main_redir", seed_demo=False),
        admin_redirect_url="https://vektor-admin.example.app/",
        ai=AIConfig(None, None, None, None, None),
        google=GoogleOAuthConfig(None, None),
    )
    app_redir = create_app(s_redir)
    with TestClient(app_redir) as client:
        r1 = client.get("/admin?admin_auth_error=test", follow_redirects=False)
        assert r1.status_code == 302
        assert r1.headers["location"] == "https://vektor-admin.example.app/admin?admin_auth_error=test"

        r2 = client.get("/admin/", follow_redirects=False)
        assert r2.status_code == 302
        assert r2.headers["location"] == "https://vektor-admin.example.app/admin"

    s_local = Settings(
        data_dir=tmp_path / "main_local",
        database_url=get_test_pg_url(tmp_path / "main_local", seed_demo=False),
        admin_redirect_url=None,
        ai=AIConfig(None, None, None, None, None),
        google=GoogleOAuthConfig(None, None),
    )
    app_local = create_app(s_local)
    with TestClient(app_local) as client:
        r3 = client.get("/admin", follow_redirects=False)
        assert r3.status_code == 200
        assert '"site":"admin"' in r3.text
