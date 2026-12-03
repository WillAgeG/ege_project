"""Тесты аналитики вызовов оркестратора, дневных трат и умной оценки доступности API-ключей."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from backend.ai_analytics import build_ai_analytics_payload, estimate_smart_key_capacity
from backend.api import create_api_app
from backend.config import AIConfig, GoogleOAuthConfig, Settings
from backend.teacher_agent.config import ModelEndpointSpec
from tests.pg_test_utils import get_test_pg_url


def test_smart_key_capacity_handles_exact_empirical_unknown_and_dedup() -> None:
    # 1. Один прямой GEMINI_API_KEY, разделённый между несколькими моделями -> должен считаться 1 ключом, а не 2.
    specs = (
        ModelEndpointSpec(
            id="gemini-3.6-flash",
            name="Gemini 3.6",
            sub="Google",
            badge="",
            provider="gemini",
            api_model="gemini-3.6-flash",
            base_url="https://generativelanguage.googleapis.com/v1beta/openai",
            api_key="AIzaDirectSecretKey9999",
            via_gateway=False,
        ),
        ModelEndpointSpec(
            id="gemini-3.5-flash",
            name="Gemini 3.5",
            sub="Google",
            badge="",
            provider="gemini",
            api_model="gemini-3.5-flash",
            base_url="https://generativelanguage.googleapis.com/v1beta/openai",
            api_key="AIzaDirectSecretKey9999",
            via_gateway=False,
        ),
    )
    ta_cfg = SimpleNamespace(
        model_specs=specs,
        gemini_decision_model="gemini-3.1-flash-lite",
        effective_gemini_keys=("gk-1111", "gk-2222", "gk-3333"),
        new_api_base_url="http://127.0.0.1:3000/v1",
        new_api_api_key="sk-gateway-master",
        api_key=None,
        base_url=None,
        model=None,
    )
    ai_cfg = AIConfig(
        provider="openai",
        api_key="sk-ai-proxy-8888",
        model="gpt-6-luna",
        model_complex=None,
        base_url="https://api.openai.com/v1",
    )

    channels_summary = {
        "configured": True,
        "ok": True,
        "channels": [
            # Канал с точным остатком баланса
            {"id": 1, "name": "openai-exact", "type": 1, "status": 1, "models": ["gpt-6-astra"], "balance": 12.0, "usedQuota": 1_000_000, "responseTimeMs": 900},
            # Живой канал со скрытым балансом (balance=0), но той же модели с исчерпанными аналогами
            {"id": 2, "name": "gem-hidden-live", "type": 24, "status": 1, "models": ["gemini-3.6-flash"], "balance": 0, "usedQuota": 500_000, "responseTimeMs": 1200},
            # Исчерпанные аналоги по gemini-3.6-flash: usedQuota = $4.00 и $6.00 -> медиана $5.00 -> остаток ~$4.00
            {"id": 3, "name": "gem-dead-1", "type": 24, "status": 3, "models": ["gemini-3.6-flash"], "balance": 0, "usedQuota": 2_000_000, "responseTimeMs": 0},
            {"id": 4, "name": "gem-dead-2", "type": 24, "status": 3, "models": ["gemini-3.6-flash"], "balance": 0, "usedQuota": 3_000_000, "responseTimeMs": 0},
            # Живой канал без аналогов исчерпания -> должен остаться unknown (без выдуманного остатка)
            {"id": 5, "name": "claude-no-sibling", "type": 14, "status": 1, "models": ["claude-sonnet-5-5"], "balance": None, "usedQuota": 0, "responseTimeMs": 1100},
        ],
    }

    decision_pool_status = {
        "totalKeys": 3,
        "availableKeys": 1,
        "cooledDownKeys": 2,
        "slots": [
            {"keySuffix": "...1111", "available": True, "cooldownRemainingSec": 0, "requests": 40, "rateLimited": 0, "lastError": ""},
            {"keySuffix": "...2222", "available": False, "cooldownRemainingSec": 45, "requests": 18, "rateLimited": 3, "lastError": "http_429"},
            {"keySuffix": "...3333", "available": False, "cooldownRemainingSec": 0, "requests": 2, "rateLimited": 0, "lastError": "http_401"},
        ],
    }

    res = estimate_smart_key_capacity(
        channels_summary=channels_summary,
        decision_pool_status=decision_pool_status,
        ta_cfg=ta_cfg,
        ai_cfg=ai_cfg,
        daily_burn_usd=4.0,
        model_usage_24h={
            "claude-sonnet-5-5": {"calls": 100, "rateLimitedCalls": 0, "avgLatencySec": 1.1},
        },
        quota_per_usd=500_000.0,
    )

    # 5 каналов New-API + 3 DecisionKeyPool + 2 прямых дедуплицированных (Gemini + AI Proxy) = 10 всего
    assert res["totalKeys"] == 10
    # Доступны: 3 активных New-API + 1 живой Decision + 2 прямых = 6
    assert res["availableKeys"] == 6
    assert res["cooldownKeys"] == 1
    assert res["exhaustedKeys"] == 2
    assert res["invalidKeys"] == 1
    assert res["knownQuotaKeysCount"] == 1
    assert res["estimatedQuotaKeysCount"] == 1
    assert res["unknownQuotaKeysCount"] == 4
    assert res["knownRemainingUsd"] == 12.0
    # Медиана по dead-1 ($4.00) и dead-2 ($6.00) = $5.00; живой израсходовал $1.00 -> остаток ~$4.00
    assert res["estimatedUnknownRemainingUsd"] == 4.0
    assert res["totalEstimatedRemainingUsd"] == 16.0
    assert res["knownRunwayDays"] == 3.0
    assert res["estimatedTotalRunwayDays"] == 4.0
    assert res["runwayConfidence"] == "hybrid"

    # Секретные ключи никогда не утекают
    dumped = str(res)
    assert "AIzaDirectSecretKey9999" not in dumped
    assert "sk-ai-proxy-8888" not in dumped
    assert "...9999" in dumped


def test_smart_key_capacity_health_only_without_exhausted_siblings() -> None:
    res = estimate_smart_key_capacity(
        channels_summary={
            "configured": True,
            "ok": True,
            "channels": [
                {"id": 1, "name": "relay-only", "type": 1, "status": 1, "models": ["claude-sonnet-5-5"], "balance": 0, "usedQuota": 0},
            ],
        },
        decision_pool_status={"slots": []},
        daily_burn_usd=2.0,
        model_usage_24h={
            "claude-sonnet-5-5": {"calls": 20, "rateLimitedCalls": 10, "avgLatencySec": 22.0},
        },
    )
    assert res["totalKeys"] == 1
    assert res["knownQuotaKeysCount"] == 0
    assert res["estimatedQuotaKeysCount"] == 0
    assert res["unknownQuotaKeysCount"] == 1
    assert res["estimatedTotalRunwayDays"] is None
    assert res["runwayConfidence"] == "health_only"
    assert res["slots"][0]["quotaMode"] == "unknown"
    # Из-за частых 429 и высокой задержки 22с weight должен заметно снизиться
    assert res["slots"][0]["effectiveWeight"] < 0.65
    assert res["slots"][0]["state"] == "degraded"


def test_admin_ai_analytics_endpoint_and_daily_burn(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / "ai_analytics_api"),
        admin_api_token="adm-secret-ai",
        admin_require_auth=True,
        ai=AIConfig("openai", "sk-env-direct-7777", "gpt-6-luna", None, "https://api.openai.com/v1"),
        google=GoogleOAuthConfig(None, None),
    )
    app = create_api_app(settings)
    with TestClient(app) as client:
        assert client.get("/api/admin/ai-analytics").status_code == 401

        store = app.state.teacher_agent_store
        db = app.state.db
        user = db.create_user(
            "ai_teacher_1",
            "Password123!",
            role="tutor",
            display_name="Мария ИИ",
        )
        db.admin_set_user_roles(user.id, ["tutor", "ai-user"])
        ws_owner = f"user-{user.id}"
        store.set_subscription(ws_owner, plan_id="pro", provider="tbank", duration_days=30)

        now = datetime.now(timezone.utc)
        two_days_ago = (now - timedelta(days=2)).isoformat()
        now_iso = now.isoformat()

        r1 = store.record_usage_log(
            owner_id=ws_owner,
            session_id="s-1",
            request_id="req-1",
            agent_mode="work",
            provider="anthropic",
            model="claude-sonnet-5-5",
            usage={"steps": 2, "inputTokens": 50_000, "cacheReadTokens": 100_000, "outputTokens": 10_000, "totalTokens": 160_000},
            duration_ms=4000,
            status="ok",
        )
        r2 = store.record_usage_log(
            owner_id=ws_owner,
            session_id="s-2",
            request_id="req-2",
            agent_mode="chat",
            provider="gemini",
            model="gemini-3.6-flash",
            usage={"steps": 1, "inputTokens": 20_000, "outputTokens": 5_000, "totalTokens": 25_000},
            cost_usd=0.5,
            cost_rub=47.5,
            duration_ms=2500,
            status="ok",
        )
        r3 = store.record_usage_log(
            owner_id="demo-teacher",
            session_id="s-3",
            request_id="req-3",
            agent_mode="work",
            provider="gemini",
            model="gemini-3.6-flash",
            usage={"steps": 1, "totalTokens": 0},
            duration_ms=500,
            status="rate_limited",
            error_code="http_429",
        )
        # Переносим r1 на 2 дня назад, чтобы проверить календарный и EWMA средний дневной расход
        with store.transaction() as conn:
            conn.execute("UPDATE ta_usage_logs SET created_at = %s WHERE id = %s", (two_days_ago, r1["id"]))
            conn.execute("UPDATE ta_usage_logs SET created_at = %s WHERE id = %s", (now_iso, r2["id"]))
            conn.execute("UPDATE ta_usage_logs SET created_at = %s WHERE id = %s", (now_iso, r3["id"]))

        resp = client.get(
            "/api/admin/ai-analytics?window=7d&model=all",
            headers={"X-Admin-Token": "adm-secret-ai"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert data["window"] == "7d"

        s = data["summary"]
        assert s["totalCalls"] == 3
        assert s["successCalls"] == 2
        assert s["rateLimitedCalls"] == 1
        assert s["successRatePct"] == 66.67
        assert s["totalTokens"] == 185_000
        assert s["totalCostUsd"] > 0.5
        assert s["totalCostRub"] > 47.5

        burn = data["dailyBurn"]
        assert burn["spanDays"] == 3
        assert burn["avgDailyCostUsd"] > 0
        assert burn["ewmaDailyCostUsd"] > 0
        assert burn["projectedMonthlyUsd"] > 0

        assert len(data["timeSeries"]["buckets"]) == 7
        assert len(data["performanceByModel"]) == 2
        assert data["smartKeyCapacity"]["totalKeys"] >= 1
        assert "sk-env-direct-7777" not in resp.text

        u_rows = {u["ownerId"]: u for u in data["userAnalytics"]}
        assert ws_owner in u_rows
        assert u_rows[ws_owner]["planId"] == "pro"
        assert u_rows[ws_owner]["displayName"] == "Мария ИИ"
        assert u_rows[ws_owner]["marginRub"] == round(1990 - u_rows[ws_owner]["costRub"], 2)

        # Фильтр по одной модели
        resp_m = client.get(
            "/api/admin/ai-analytics?window=7d&model=claude-sonnet-5-5",
            headers={"X-Admin-Token": "adm-secret-ai"},
        )
        assert resp_m.status_code == 200
        assert resp_m.json()["summary"]["totalCalls"] == 1

        # Пустой срез (несуществующая модель)
        resp_empty = client.get(
            "/api/admin/ai-analytics?window=24h&model=no-such-model",
            headers={"X-Admin-Token": "adm-secret-ai"},
        )
        assert resp_empty.status_code == 200
        assert resp_empty.json()["summary"]["totalCalls"] == 0
        assert resp_empty.json()["summary"]["successRatePct"] is None


def test_ai_analytics_catalog_redundancy_cancelled_sla_and_exact_cache_savings(tmp_path: Path) -> None:
    from backend.teacher_agent.store import TeacherAgentStore

    # 1. active_catalog_entries ограничивает redundancy только активными моделями каталога
    vault_keys = [
        {
            "id": "vk-1",
            "pool": "paid",
            "label": "Teamo",
            "provider": "teamorouter",
            "models": ["claude-sonnet-5-5", "deprecated-model-x"],
            "keyMasked": "sk-t...1111",
            "status": "active",
            "requests": 5,
            "successCount": 5,
            "rateLimitedCount": 0,
        },
        {
            "id": "vk-2",
            "pool": "paid",
            "label": "OneKey",
            "provider": "onekey",
            "models": ["anthropic/claude-sonnet-5-5"],
            "keyMasked": "sk-o...2222",
            "status": "active",
            "requests": 5,
            "successCount": 5,
            "rateLimitedCount": 0,
        },
    ]
    channels_summary = {
        "configured": True,
        "ok": True,
        "channels": [
            {"id": 99, "name": "dead-newapi", "type": 1, "status": 3, "models": [f"unused-m-{i}" for i in range(40)], "balance": 0, "usedQuota": 0},
        ],
    }
    catalog_entries = [
        {"id": "claude-sonnet-5-5", "apiModel": "anthropic/claude-sonnet-5-5", "enabled": True},
        {"id": "gpt-6-astra", "apiModel": "gpt-6-astra", "enabled": True},
        {"id": "hidden-model", "apiModel": "hidden-model", "enabled": False},
    ]
    cap = estimate_smart_key_capacity(
        channels_summary=channels_summary,
        decision_pool_status={"slots": []},
        vault_keys=vault_keys,
        active_catalog_entries=catalog_entries,
    )
    red = cap["redundancy"]
    assert red["scope"] == "catalog"
    assert red["modelsTotal"] == 2
    assert red["redundantModels"] == 1
    assert red["singleRouteModels"] == 0
    assert red["zeroRouteModels"] == 1
    assert red["redundantPct"] == 50.0

    # 2. cancelled-вызовы НЕ портят SLA/ошибки, но учитываются в токенах и стоимости;
    #    cacheSavedRub/Usd считается точно по прайсу каждой модели ((inputRub - cacheReadRub) * cacheReadTokens / 1M).
    store = TeacherAgentStore(get_test_pg_url(tmp_path / "ai_analytics_exact_cache"), data_dir=tmp_path)
    try:
        # GigaChat (0 ₽): кэш не должен давать фейковую рублёвую экономию
        store.record_usage_log(
            owner_id="u-1",
            model="gigachat3",
            usage={"steps": 1, "inputTokens": 100_000, "cacheReadTokens": 500_000, "outputTokens": 20_000, "totalTokens": 620_000},
            status="ok",
        )
        # Claude Sonnet 5.5 (190 ₽ вход / 9.5 ₽ кэш / 950 ₽ выход):
        # 1_000_000 cacheReadTokens -> экономия ровно (190 - 9.5) * 1.0 = 180.5 ₽
        store.record_usage_log(
            owner_id="u-1",
            model="claude-sonnet-5-5",
            usage={"steps": 1, "inputTokens": 10_000, "cacheReadTokens": 1_000_000, "outputTokens": 1_000, "totalTokens": 1_011_000},
            status="ok",
        )
        # Отмена пользователем: 20_000 токенов списаны в стоимость, но НЕ считаются ошибкой SLA
        store.record_usage_log(
            owner_id="u-1",
            model="claude-sonnet-5-5",
            usage={"steps": 1, "inputTokens": 10_000, "cacheReadTokens": 0, "outputTokens": 10_000, "totalTokens": 20_000},
            status="cancelled",
            error_code="client_cancelled",
        )

        import asyncio
        payload = asyncio.run(
            build_ai_analytics_payload(
                ta_store=store,
                window="24h",
                active_catalog_entries=catalog_entries,
            )
        )
        s = payload["summary"]
        assert s["totalCalls"] == 3
        assert s["successCalls"] == 2
        assert s["cancelledCalls"] == 1
        assert s["errorCalls"] == 0
        assert s["successRatePct"] == 100.0
        assert payload["dailyBurn"]["cacheSavedRub"] == 180.5
        assert payload["dailyBurn"]["cacheSavedUsd"] == round(180.5 / payload["usdRubRate"], 4)

        perf_by_id = {row["model"]: row for row in payload["performanceByModel"]}
        assert perf_by_id["claude-sonnet-5-5"]["cancelledCalls"] == 1
        assert perf_by_id["claude-sonnet-5-5"]["errorCalls"] == 0
        assert perf_by_id["claude-sonnet-5-5"]["successRatePct"] == 100.0
    finally:
        store.close()
