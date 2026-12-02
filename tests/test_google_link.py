"""Тесты конфигурации OAuth из .env и сохранения linkedProviders в аккаунте преподавателя."""

from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
import httpx

import backend.config as config_mod
from backend.config import (
    AIConfig,
    GitHubOAuthConfig,
    GoogleOAuthConfig,
    OtpDeliveryConfig,
    ROOT_DIR,
    Settings,
    TelegramAuthConfig,
    env_or_dotenv,
    load_ai_config,
    load_github_oauth_config,
    load_google_oauth_config,
    load_settings,
)
from backend.main import create_app
from backend.shell import (
    _compute_dev_asset_revs,
    _is_dev_live_reload_enabled,
    render_index_html,
)
from tests.pg_test_utils import get_test_pg_url


def _make_settings(
    tmp_path: Path,
    *,
    google: GoogleOAuthConfig | None = None,
    github: GitHubOAuthConfig | None = None,
    public_base_url: str = "",
) -> Settings:
    return Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / "test_google_link"),
        env="development",
        dev_demo_mode=False,
        ai=AIConfig(None, None, None, None, None),
        google=google or GoogleOAuthConfig(None, None),
        github=github or GitHubOAuthConfig(None, None),
        telegram=TelegramAuthConfig(),
        otp=OtpDeliveryConfig(),
        public_base_url=public_base_url,
    )


def _mock_transport(handler):
    return httpx.MockTransport(handler)


def test_oauth_config_reads_dotenv_with_env_override(monkeypatch) -> None:
    monkeypatch.setattr(
        config_mod,
        "_read_local_dotenv",
        lambda: {
            "GOOGLE_CLIENT_ID": "dot-gid",
            "GOOGLE_CLIENT_SECRET": "dot-gsec",
            "GITHUB_CLIENT_ID": "dot-ghid",
            "GITHUB_CLIENT_SECRET": "dot-ghsec",
        },
    )
    for key in (
        "GOOGLE_CLIENT_ID",
        "GOOGLE_CLIENT_SECRET",
        "GITHUB_CLIENT_ID",
        "GITHUB_CLIENT_SECRET",
    ):
        monkeypatch.delenv(key, raising=False)

    g_cfg = load_google_oauth_config()
    gh_cfg = load_github_oauth_config()
    assert g_cfg == GoogleOAuthConfig(client_id="dot-gid", client_secret="dot-gsec")
    assert g_cfg.enabled is True
    assert gh_cfg == GitHubOAuthConfig(client_id="dot-ghid", client_secret="dot-ghsec")
    assert gh_cfg.enabled is True

    monkeypatch.setenv("GOOGLE_CLIENT_ID", "env-gid")
    monkeypatch.setenv("GITHUB_CLIENT_SECRET", "env-ghsec")
    g_override = load_google_oauth_config()
    gh_override = load_github_oauth_config()
    assert g_override == GoogleOAuthConfig(client_id="env-gid", client_secret="dot-gsec")
    assert gh_override == GitHubOAuthConfig(client_id="dot-ghid", client_secret="env-ghsec")


def test_tutor_account_update_preserves_linked_providers(tmp_path: Path) -> None:
    def google_handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "oauth2.googleapis.com" and request.url.path == "/token":
            return httpx.Response(200, json={"access_token": "tok-tut-1"})
        if request.url.host == "openidconnect.googleapis.com" and request.url.path == "/v1/userinfo":
            return httpx.Response(
                200,
                json={
                    "sub": "google-tutor-sub-42",
                    "email": "tutor.linked@gmail.com",
                    "email_verified": True,
                    "name": "Анна Преподаватель",
                    "picture": "https://example.com/ava.png",
                },
            )
        return httpx.Response(404)

    app = create_app(
        _make_settings(
            tmp_path,
            google=GoogleOAuthConfig(client_id="gid-tut", client_secret="gsec-tut"),
            public_base_url="https://ege.example.com",
        )
    )
    with TestClient(app) as client:
        client.app.state.http = httpx.AsyncClient(transport=_mock_transport(google_handler))

        r_reg = client.post(
            "/api/auth/register",
            json={
                "username": "tutor_link_case",
                "password": "secret123",
                "displayName": "Анна Смирнова",
                "role": "tutor",
            },
        )
        assert r_reg.status_code == 200

        r_start = client.get(
            "/api/auth/google/start?mode=link&role=tutor&next=/tutor%23tutor-profile",
            follow_redirects=False,
        )
        assert r_start.status_code == 302
        state = parse_qs(urlparse(r_start.headers["location"]).query)["state"][0]
        r_cb = client.get(f"/api/auth/google/callback?code=ok&state={state}", follow_redirects=False)
        assert r_cb.status_code == 302
        assert r_cb.headers["location"] == "/tutor?linked=google#tutor-profile"

        r_acc = client.put(
            "/api/tutor/account",
            json={
                "name": "Анна Смирнова",
                "city": "Москва",
                "timezone": "UTC+3",
                "photo": "",
                "hasPhoto": False,
                "whatsapp": "",
                "telegram": "@anna_tutor",
                "maxHandle": "",
                "vk": "",
            },
        )
        assert r_acc.status_code == 200
        body = r_acc.json()
        assert body["ok"] is True
        assert body["user"]["linkedProviders"]["google"] == {
            "connected": True,
            "email": "tutor.linked@gmail.com",
        }


def test_load_ai_config_and_admin_token_read_dotenv(monkeypatch) -> None:
    monkeypatch.setattr(
        config_mod,
        "_read_local_dotenv",
        lambda: {
            "GEMINI_API_KEY": "dot-gemini-key",
            "ADMIN_API_TOKEN": "dot-admin-tok",
            "METRICS_TOKEN": "dot-metrics-tok",
            "AI_KEY_VAULT_SECRET": "dot-vault-sec",
        },
    )
    for key in (
        "GEMINI_API_KEY",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "OPENROUTER_API_KEY",
        "AI_PROVIDER",
        "AI_API_KEY",
        "AI_MODEL",
        "AI_MODEL_COMPLEX",
        "AI_BASE_URL",
        "NEW_API_BASE_URL",
        "NEW_API_API_KEY",
        "NEW_API_KEY",
        "ADMIN_API_TOKEN",
        "VEKTOR_ADMIN_TOKEN",
        "METRICS_TOKEN",
        "AI_KEY_VAULT_SECRET",
    ):
        monkeypatch.delenv(key, raising=False)

    ai_cfg = load_ai_config()
    assert ai_cfg.enabled is True
    assert ai_cfg.provider == "gemini"
    assert ai_cfg.api_key == "dot-gemini-key"

    st = load_settings()
    assert st.admin_api_token == "dot-admin-tok"
    assert st.monitoring.metrics_token == "dot-metrics-tok"
    assert env_or_dotenv("AI_KEY_VAULT_SECRET") == "dot-vault-sec"

    monkeypatch.setenv("GEMINI_API_KEY", "env-gemini-override")
    monkeypatch.setenv("ADMIN_API_TOKEN", "env-admin-override")
    assert load_ai_config().api_key == "env-gemini-override"
    assert load_settings().admin_api_token == "env-admin-override"


def test_dev_live_reload_shell_disabled_in_prod_and_pytest() -> None:
    prod_html = render_index_html(dev_live_reload=False)
    dev_html = render_index_html(dev_live_reload=True)
    assert "/__dev__/live-reload.js" not in prod_html
    assert '<script src="/__dev__/live-reload.js" defer></script>' in dev_html
    assert _is_dev_live_reload_enabled(SimpleNamespace(env="production")) is False
    assert _is_dev_live_reload_enabled(SimpleNamespace(env="development")) is False

    css_rev, app_rev = _compute_dev_asset_revs(ROOT_DIR)
    assert len(css_rev) == 12 and all(c in "0123456789abcdef" for c in css_rev)
    assert len(app_rev) == 12 and all(c in "0123456789abcdef" for c in app_rev)
