"""Тесты динамического каталога моделей ИИ: инференс, PostgreSQL/Admin API, подписки и фолбэк."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from backend.config import AIConfig, GoogleOAuthConfig, Settings
from backend.main import create_app
from backend.teacher_agent.model_catalog import (
    infer_model_metadata,
    normalize_provider_key,
    resolve_live_model_catalog,
)
from tests.pg_test_utils import get_test_pg_url


def test_infer_model_metadata_across_providers() -> None:
    c1 = infer_model_metadata("claude-opus-4-6")
    assert c1["provider"] == "anthropic"
    assert c1["tone"] == "amber"
    assert c1["required_plan"] == "pro"
    assert c1["context_window"] == 200_000
    assert "XHigh" in c1["thinking_levels"]
    assert "Claude Opus 4.6" in c1["name"]

    c2 = infer_model_metadata("anthropic/claude-sonnet-4.6")
    assert c2["provider"] == "anthropic"
    assert "Claude Sonnet" in c2["name"]

    g1 = infer_model_metadata("gemini-2.5-pro")
    assert g1["provider"] == "gemini"
    assert g1["tone"] == "violet"
    assert g1["context_window"] == 1_000_000
    assert "High" in g1["thinking_levels"]

    o1 = infer_model_metadata("gpt-5")
    assert o1["provider"] == "openai"
    assert o1["tone"] == "blue"
    assert o1["context_window"] == 400_000

    o2 = infer_model_metadata("o3-pro")
    assert o2["provider"] == "openai"
    assert o2["required_plan"] == "pro"

    d1 = infer_model_metadata("deepseek-r1")
    assert d1["provider"] == "deepseek"
    assert "High" in d1["thinking_levels"]

    gc = infer_model_metadata("gigachat3")
    assert gc["provider"] == "gigachat"
    assert gc["required_plan"] == "free"
    assert gc["thinking_levels"] == ()

    or_free = infer_model_metadata("meta-llama/llama-4-maverick:free")
    assert or_free["required_plan"] == "free"
    assert or_free["badge"] == "Бесплатно"

    custom = infer_model_metadata("my-internal-solver-v2")
    assert custom["provider"] == "custom"
    assert custom["tone"] == "slate"
    assert custom["name"]
    assert normalize_provider_key("ChatGPT", "custom-slug") == "openai"


def test_admin_ai_models_crud_partial_update_sync_and_delete(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CONTEST_GIGACHAT_API_KEY", "test-giga-builtin-key")
    adm_secret = "adm-dyn-models-secret"
    hdr = {"X-Admin-Token": adm_secret}
    settings = Settings(
        data_dir=tmp_path / "app_data",
        database_url=get_test_pg_url(tmp_path / "dyn_admin", seed_demo=False),
        admin_api_token=adm_secret,
        admin_require_auth=True,
        dev_demo_mode=False,
        ai=AIConfig("openai", "sk-test-env-key", "gpt-5", None, "https://api.openai.com/v1"),
        google=GoogleOAuthConfig(None, None),
    )
    app = create_app(settings)

    class _FakeMonitor:
        def __init__(self) -> None:
            self.configured = True
            self._last_summary = {
                "models": {
                    "claude-opus-4-6": {"enabled": 1, "total": 1},
                    "gpt-5": {"enabled": 1, "total": 1},
                }
            }

        async def fetch_summary(self, client=None):
            return self._last_summary

        def status(self):
            return {"configured": True, "healthy": True, "summary": self._last_summary}

    class _FakeVault:
        def list_active_keys(self, pool=None):
            return [
                {
                    "id": "vk-ds-1",
                    "pool": "paid",
                    "provider": "deepseek",
                    "baseUrl": "https://api.deepseek.com/v1",
                    "apiKey": "sk-deepseek-test-123456",
                    "models": ["deepseek-r1"],
                }
            ]

    with TestClient(app) as client:
        assert client.get("/api/admin/ai-models").status_code == 401

        r_list0 = client.get("/api/admin/ai-models", headers=hdr)
        assert r_list0.status_code == 200
        d0 = r_list0.json()
        assert d0["ok"] is True
        assert isinstance(d0["items"], list) and len(d0["items"]) >= 1
        assert "anthropic" in d0["providerMeta"]

        r_prev = client.post(
            "/api/admin/ai-models/preview",
            headers=hdr,
            json={"modelId": "anthropic/claude-sonnet-4.6"},
        )
        assert r_prev.status_code == 200
        assert r_prev.json()["preview"]["provider"] == "anthropic"

        # Создание новой кастомной модели со слэшем и ценой
        r_add = client.post(
            "/api/admin/ai-models",
            headers=hdr,
            json={
                "modelId": "anthropic/claude-sonnet-4.6",
                "name": "Claude 4.6 Custom",
                "requiredPlan": "pro",
                "baseUrl": "https://openrouter.ai/api/v1",
                "enabled": True,
                "recommended": True,
                "inputRub": 280.0,
                "cacheReadRub": 28.0,
                "outputRub": 1400.0,
            },
        )
        assert r_add.status_code == 200, r_add.text
        added_item = r_add.json()["item"]
        assert added_item["name"] == "Claude 4.6 Custom"
        assert added_item["requiredPlan"] == "pro"
        assert added_item["baseUrl"] == "https://openrouter.ai/api/v1"
        assert added_item["enabled"] is True

        # Частичное обновление тарифа не должно затирать name, baseUrl и enabled
        r_patch = client.post(
            "/api/admin/ai-models",
            headers=hdr,
            json={
                "modelId": "anthropic/claude-sonnet-4.6",
                "requiredPlan": "start",
            },
        )
        assert r_patch.status_code == 200, r_patch.text
        patched = r_patch.json()["item"]
        assert patched["requiredPlan"] == "start"
        assert patched["name"] == "Claude 4.6 Custom"
        assert patched["baseUrl"] == "https://openrouter.ai/api/v1"
        assert patched["enabled"] is True

        # Переключение вкл/выкл
        r_off = client.post(
            "/api/admin/ai-models/toggle",
            headers=hdr,
            json={"modelId": "anthropic/claude-sonnet-4.6", "enabled": False},
        )
        assert r_off.status_code == 200
        off_row = next(x for x in r_off.json()["items"] if x["id"] == "anthropic/claude-sonnet-4.6")
        assert off_row["enabled"] is False

        r_on = client.post(
            "/api/admin/ai-models/toggle",
            headers=hdr,
            json={"modelId": "anthropic/claude-sonnet-4.6", "enabled": True},
        )
        assert r_on.status_code == 200
        on_row = next(x for x in r_on.json()["items"] if x["id"] == "anthropic/claude-sonnet-4.6")
        assert on_row["enabled"] is True

        # Синхронизация с New-API и AiKeyVault
        app.state.new_api_monitor = _FakeMonitor()
        app.state.ai_key_vault = _FakeVault()
        r_sync = client.post(
            "/api/admin/ai-models/sync",
            headers=hdr,
            json={"disableMissing": False},
        )
        assert r_sync.status_code == 200, r_sync.text
        sync_data = r_sync.json()
        added_low = {m.lower() for m in sync_data["added"]}
        assert "claude-opus-4-6" in added_low
        assert "deepseek-r1" in added_low

        # Частичное обновление синхронизированной new_api модели сохраняет source="new_api" и валидный tone
        r_sync_patch = client.post(
            "/api/admin/ai-models",
            headers=hdr,
            json={
                "modelId": "claude-opus-4-6",
                "requiredPlan": "ultra",
                "tone": "amber",
            },
        )
        assert r_sync_patch.status_code == 200, r_sync_patch.text
        synced_patched = r_sync_patch.json()["item"]
        assert synced_patched["source"] == "new_api"
        assert synced_patched["requiredPlan"] == "ultra"
        assert synced_patched["tone"] == "amber"

        # Удаление кастомной модели со слэшем в path -> deleted
        r_del_custom = client.delete(
            "/api/admin/ai-models/anthropic/claude-sonnet-4.6",
            headers=hdr,
        )
        assert r_del_custom.status_code == 200, r_del_custom.text
        assert r_del_custom.json()["mode"] == "deleted"
        assert all(x["id"] != "anthropic/claude-sonnet-4.6" for x in r_del_custom.json()["items"])

        # Удаление встроенной .env модели -> аккуратно скрывает (disabled), не падает
        r_del_builtin = client.delete(
            "/api/admin/ai-models/gigachat3",
            headers=hdr,
        )
        assert r_del_builtin.status_code == 200, r_del_builtin.text
        assert r_del_builtin.json()["mode"] == "disabled"
        giga_after = next(x for x in r_del_builtin.json()["items"] if x["id"] == "gigachat3")
        assert giga_after["enabled"] is False


def test_user_models_endpoint_state_plans_fallback_and_zero_models(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TA_ENFORCE_SUBSCRIPTION", "1")
    monkeypatch.setenv("CONTEST_GIGACHAT_API_KEY", "test-giga-user-key")
    adm_secret = "adm-user-dyn-secret"
    hdr = {"X-Admin-Token": adm_secret}
    settings = Settings(
        data_dir=tmp_path / "app_data",
        database_url=get_test_pg_url(tmp_path / "dyn_user", seed_demo=False),
        admin_api_token=adm_secret,
        admin_require_auth=True,
        dev_demo_mode=False,
        google=GoogleOAuthConfig(None, None),
    )
    app = create_app(settings)

    with TestClient(app) as client:
        reg = client.post(
            "/api/auth/register",
            json={
                "username": "dyn_teacher_1",
                "password": "Password123!",
                "displayName": "Динамический Учитель",
                "role": "tutor",
            },
        )
        assert reg.status_code == 200, reg.text

        # Добавляем новую модель Claude Opus 4.6 на тариф Pro и задаём gigachat3 по умолчанию
        assert client.post(
            "/api/admin/ai-models",
            headers=hdr,
            json={
                "modelId": "claude-opus-4-6",
                "name": "Claude Opus 4.6",
                "requiredPlan": "pro",
                "enabled": True,
                "recommended": True,
            },
        ).status_code == 200
        assert client.post(
            "/api/admin/ai-models",
            headers=hdr,
            json={
                "modelId": "gigachat3",
                "isDefault": True,
                "enabled": True,
            },
        ).status_code == 200

        r_models = client.get("/api/teacher-agent/models")
        assert r_models.status_code == 200
        m_data = r_models.json()
        assert m_data["ok"] is True
        assert m_data["modelsCatalogManaged"] is True
        assert m_data["defaultModelId"] == "gigachat3"
        avail_map = {m["id"]: m for m in m_data["availableModels"]}
        assert "claude-opus-4-6" in avail_map
        assert avail_map["claude-opus-4-6"]["locked"] is True
        assert avail_map["gigachat3"]["locked"] is False

        r_state = client.get("/api/teacher-agent/state")
        assert r_state.status_code == 200
        st_cfg = r_state.json()["config"]
        assert st_cfg["modelsCatalogManaged"] is True
        assert any(m["id"] == "claude-opus-4-6" for m in st_cfg["availableModels"])

        # 1. Активная платная модель без подписки -> HTTP 402
        r_locked = client.post(
            "/api/teacher-agent/chat-sessions/new/messages",
            json={"message": "Привет", "model": "claude-opus-4-6"},
        )
        assert r_locked.status_code == 402
        assert r_locked.json()["detail"]["code"] == "subscription_required"

        # 2. Удалённая/несуществующая модель -> авто-фолбэк на активную gigachat3 (HTTP 200 + мета фолбэка)
        r_fb = client.post(
            "/api/teacher-agent/chat-sessions/new/messages",
            json={"message": "Что у меня сегодня?", "model": "removed-legacy-model-xyz"},
        )
        assert r_fb.status_code == 200, r_fb.text
        fb_json = r_fb.json()
        assert fb_json["effectiveModel"] == "gigachat3"
        assert fb_json["modelFallbackFrom"] == "removed-legacy-model-xyz"

        # 3. Админ скрывает платную модель claude-opus-4-6 -> при запросе к ней чат не падает 402/500, а уходит в фолбэк
        assert client.post(
            "/api/admin/ai-models/toggle",
            headers=hdr,
            json={"modelId": "claude-opus-4-6", "enabled": False},
        ).status_code == 200
        r_disabled_fb = client.post(
            "/api/teacher-agent/chat-sessions/new/messages",
            json={"message": "Что у меня сегодня?", "model": "claude-opus-4-6"},
        )
        assert r_disabled_fb.status_code == 200, r_disabled_fb.text
        assert r_disabled_fb.json()["effectiveModel"] == "gigachat3"
        assert r_disabled_fb.json()["modelFallbackFrom"] == "claude-opus-4-6"

        # 4. Отключаем ВСЕ активные модели в каталоге -> UI/state не падают, чат возвращает чистый 503 no_active_models
        cur_items = client.get("/api/admin/ai-models", headers=hdr).json()["items"]
        for it in cur_items:
            if it.get("enabled", True):
                assert client.post(
                    "/api/admin/ai-models/toggle",
                    headers=hdr,
                    json={"modelId": it["id"], "enabled": False},
                ).status_code == 200

        r_empty_models = client.get("/api/teacher-agent/models")
        assert r_empty_models.status_code == 200
        assert r_empty_models.json()["availableModels"] == []
        assert r_empty_models.json()["defaultModelId"] == ""
        assert r_empty_models.json()["modelsCatalogManaged"] is True

        r_empty_state = client.get("/api/teacher-agent/state")
        assert r_empty_state.status_code == 200
        assert r_empty_state.json()["config"]["availableModels"] == []

        r_empty_chat = client.post(
            "/api/teacher-agent/chat-sessions/new/messages",
            json={"message": "Привет", "model": "gigachat3"},
        )
        assert r_empty_chat.status_code == 503
        assert r_empty_chat.json()["detail"]["code"] == "no_active_models"

        # Также проверяем resolve_live_model_catalog при 0 активных моделей без крэша
        live_empty = resolve_live_model_catalog(
            app.state.teacher_agent_config,
            app.state.teacher_agent_store,
            include_disabled=False,
        )
        assert live_empty.specs == ()
        eff_spec, fb_from, locked = live_empty.resolve_for_user("gigachat3", "free")
        assert eff_spec is None and fb_from == "gigachat3" and locked is False
