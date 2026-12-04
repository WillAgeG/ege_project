"""Тесты виртуального бюджета тарифов (₽), единого прайса моделей, приватности квот и Admin API."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest

from backend.api.ta_common import (
    _assert_model_subscription_allowed,
    _build_assistant_meta,
    _is_payments_configured,
    _sanitize_public_turn_result,
)
from backend.config import AIConfig, GoogleOAuthConfig, PaymentsConfig, Settings
from backend.main import create_app
from backend.teacher_agent import TeacherAgentStore
from backend.teacher_agent.dsh_events import estimate_usage_cost, get_model_price_rub, parse_raw_llm_usage
from backend.teacher_agent.subscriptions import (
    ALL_PLAN_ORDER,
    MODEL_PRICE_CATALOG,
    SUBSCRIPTION_PLANS,
    build_quota_summary,
    format_reset_countdown_ru,
    get_plan,
    is_model_free_quota,
    is_model_unlocked,
    public_quota_summary,
    spent_rub_from_usage,
)
from tests.pg_test_utils import get_test_pg_url


def test_default_plan_rub_budgets_and_copy_invariants() -> None:
    assert ALL_PLAN_ORDER == ("free", "start", "pro", "ultra")
    assert SUBSCRIPTION_PLANS["free"]["has5hLimit"] is False
    assert SUBSCRIPTION_PLANS["free"]["limit5hRub"] == pytest.approx(0.0)
    assert SUBSCRIPTION_PLANS["free"]["limit7dRub"] == pytest.approx(0.0)
    assert SUBSCRIPTION_PLANS["free"]["weeklyUsagePct"] == pytest.approx(0.0)
    assert SUBSCRIPTION_PLANS["free"]["window5hPct"] == pytest.approx(0.0)
    assert SUBSCRIPTION_PLANS["start"]["has5hLimit"] is True
    assert SUBSCRIPTION_PLANS["start"]["limit5hRub"] == pytest.approx(24.5)
    assert SUBSCRIPTION_PLANS["start"]["limit7dRub"] == pytest.approx(122.5)
    assert SUBSCRIPTION_PLANS["start"]["weeklyUsagePct"] == pytest.approx(100.0)
    assert SUBSCRIPTION_PLANS["start"]["window5hPct"] == pytest.approx(20.0)
    assert SUBSCRIPTION_PLANS["start"]["limit7dRub"] == pytest.approx(round(490.0 / 4.0, 2))
    assert SUBSCRIPTION_PLANS["pro"]["has5hLimit"] is True
    assert SUBSCRIPTION_PLANS["pro"]["limit5hRub"] == pytest.approx(99.5)
    assert SUBSCRIPTION_PLANS["pro"]["limit7dRub"] == pytest.approx(497.5)
    assert SUBSCRIPTION_PLANS["pro"]["weeklyUsagePct"] == pytest.approx(100.0)
    assert SUBSCRIPTION_PLANS["pro"]["window5hPct"] == pytest.approx(20.0)
    assert SUBSCRIPTION_PLANS["pro"]["limit7dRub"] == pytest.approx(round(1990.0 / 4.0, 2))
    assert SUBSCRIPTION_PLANS["ultra"]["has5hLimit"] is False
    assert SUBSCRIPTION_PLANS["ultra"]["limit5hRub"] == pytest.approx(0.0)
    assert SUBSCRIPTION_PLANS["ultra"]["limit7dRub"] == pytest.approx(2475.0)
    assert SUBSCRIPTION_PLANS["ultra"]["weeklyUsagePct"] == pytest.approx(100.0)
    assert SUBSCRIPTION_PLANS["ultra"]["window5hPct"] == pytest.approx(0.0)
    assert SUBSCRIPTION_PLANS["ultra"]["limit7dRub"] == pytest.approx(round(9900.0 / 4.0, 2))

    # На бесплатном тарифе открыт только GigaChat 3
    assert is_model_unlocked("gigachat3", "free") is True
    assert is_model_unlocked("ai-sage/gigachat3-10b-a1.8b", "free") is True
    assert is_model_unlocked("deepseek-harness", "free") is False
    assert is_model_unlocked("claude-sonnet-5-5", "free") is False
    assert is_model_unlocked("some-new-paid-model", "free") is False
    assert is_model_unlocked("deepseek-harness", "start") is True

    for plan in SUBSCRIPTION_PLANS.values():
        haystack = " ".join(
            [str(plan.get("tagline") or ""), str(plan.get("limitsHighlight") or ""), *plan.get("features", ())]
        ).lower()
        assert "без vpn" not in haystack
        assert "chatgpt" not in haystack
        assert "оригинальной подписк" not in haystack
        assert "виртуальн" not in haystack
        assert "баланс" not in haystack


def test_spent_rub_and_budget_quota_summary() -> None:
    # На Claude Opus 5.5 (380 / 19 / 1900 ₽ за 1M, cache_write ×1.25 для Anthropic):
    # 100k*380 + 50k*(380*1.25) + 1M*19 + 20k*1900 = (38 + 23.75 + 19 + 38) = 118.75 ₽
    usage_opus = {
        "model": "claude-opus-5-5",
        "inputTokens": 100_000,
        "cacheWriteTokens": 50_000,
        "cacheReadTokens": 1_000_000,
        "outputTokens": 20_000,
        "totalTokens": 1_170_000,
    }
    spent, raw = spent_rub_from_usage(usage_opus)
    assert spent == pytest.approx(118.75)
    assert raw == 1_170_000

    # Fallback по totalTokens с моделью (Sonnet 5.5 = 190 ₽/1M вход)
    spent_tot, raw_tot = spent_rub_from_usage({"model": "claude-sonnet-5-5", "totalTokens": 42_000})
    assert spent_tot == pytest.approx(7.98)
    assert raw_tot == 42_000

    # GigaChat 3 -> 0 ₽ и 0 платных сырых токенов
    spent_giga, raw_giga = spent_rub_from_usage({"model": "gigachat3", "inputTokens": 500_000, "outputTokens": 100_000})
    assert (spent_giga, raw_giga) == (0.0, 0)

    # Бесплатный тариф: 0 ₽ бюджет -> безлимит
    q_free = build_quota_summary("free", usage_opus, usage_opus)
    assert q_free["has5hLimit"] is False
    assert q_free["remaining5hPct"] == 100
    assert q_free["remaining7dPct"] == 100
    assert q_free["exceeded"] is False

    # Для Старт (24.5 ₽ / 5ч, 122.5 ₽ / 7д): 6.125 ₽ дают ровно 75% остатка
    q = build_quota_summary("start", {"costRub": 6.125, "inputTokens": 50_000}, {"costRub": 6.125, "inputTokens": 50_000})
    assert q["used5hRub"] == pytest.approx(6.125)
    assert q["used5hTokens"] == 50_000
    assert q["remaining5hPct"] == 75
    assert q["exceeded"] is False

    # Порог 99.75%: remaining не округляется до 0 и не блокирует раньше достижения 24.5 ₽
    q_near = build_quota_summary("start", {"costRub": 24.44}, {"costRub": 24.44})
    assert q_near["remaining5hPct"] == 1
    assert q_near["exceeded"] is False

    # Достижение 24.5 ₽ блокирует 5ч квоту
    q_over = build_quota_summary("start", {"costRub": 24.5}, {"costRub": 24.5})
    assert q_over["remaining5hPct"] == 0
    assert q_over["exceeded"] is True
    assert q_over["exceededWindow"] == "5h"

    # Для Максимум has5hLimit=False -> 5ч окно не блокируется
    q_ultra = build_quota_summary("ultra", {"costRub": 2000.0}, {"costRub": 2000.0})
    assert q_ultra["has5hLimit"] is False
    assert q_ultra["remaining5hPct"] == 100
    assert q_ultra["exceeded"] is False

    # Legacy token-only override в БД (limit_5h_tokens > 0, limit_5h_rub == 0) не должен отключать лимиты!
    legacy_ov = {
        "start": {
            "has5hLimit": True,
            "limit5hTokens": 200_000,
            "limit7dTokens": 1_200_000,
            "limit5hRub": 0.0,
            "limit7dRub": 0.0,
        }
    }
    safe_start = get_plan("start", overrides=legacy_ov)
    assert safe_start["isCustom"] is False
    assert safe_start["limit5hRub"] == pytest.approx(24.5)
    assert safe_start["limit7dRub"] == pytest.approx(122.5)

    # public_quota_summary вырезает все внутренние поля
    pub = public_quota_summary(q)
    for hidden_k in (
        "used5hRub",
        "used7dRub",
        "limit5hRub",
        "limit7dRub",
        "remaining5hRubPct",
        "remaining7dRubPct",
        "limit5hTokens",
        "limit7dTokens",
        "discountPct",
        "discountMultiplier",
        "usdRubRate",
        "baseWeeklyNormRub",
        "discountedWeeklyNormRub",
        "weeklyUsagePct",
        "window5hPct",
        "limit5hUsd",
        "limit7dUsd",
        "used5hUsd",
        "used7dUsd",
        "remaining5hUsd",
        "remaining7dUsd",
    ):
        assert hidden_k not in pub
    assert pub["remaining5hPct"] == 75
    assert pub["used5hTokens"] == 50_000


def test_store_plan_limits_persistence_and_enforcement(tmp_path: Path) -> None:
    store = TeacherAgentStore(get_test_pg_url(tmp_path / "ta_limits"), data_dir=tmp_path)
    try:
        initial = store.list_plan_limits()
        assert [it["planId"] for it in initial] == ["free", "start", "pro", "ultra"]
        assert all(it["isCustom"] is False for it in initial)
        assert initial[1]["limit5hRub"] == pytest.approx(24.5)
        assert initial[2]["limit7dRub"] == pytest.approx(497.5)

        updated = store.upsert_plan_limit(
            "pro",
            has_5h_limit=True,
            limit_5h_rub=500.0,
            limit_7d_rub=2500.0,
            updated_by="+79990001122",
        )
        assert updated["planId"] == "pro"
        assert updated["isCustom"] is True
        assert updated["limit5hRub"] == pytest.approx(500.0)
        assert updated["limit7dRub"] == pytest.approx(2500.0)
        assert updated["updatedBy"] == "+79990001122"

        overrides = store.get_plan_limits_overrides()
        assert "pro" in overrides
        plan_pro = get_plan("pro", overrides=overrides)
        assert plan_pro["limit5hRub"] == pytest.approx(500.0)
        assert plan_pro["limit7dRub"] == pytest.approx(2500.0)

        # Runtime enforcement 429 на Start (24.5 ₽ / 5ч) при вызове claude-sonnet-5-5 (190 / 9.5 / 950):
        # 260k*190 + 1M*9.5 + 30k*950 = 49.4 + 9.5 + 28.5 = 87.4 ₽ > 24.5 ₽
        owner_id = "user-501"
        store.set_subscription(owner_id, "start", price_rub=490, provider="admin", duration_days=30)
        store.record_usage_log(
            owner_id=owner_id,
            model="claude-sonnet-5-5",
            usage={
                "inputTokens": 260_000,
                "cacheReadTokens": 1_000_000,
                "cacheWriteTokens": 0,
                "outputTokens": 30_000,
            },
        )
        cfg_enforced = SimpleNamespace(enforce_subscriptions=True)
        with pytest.raises(HTTPException) as exc_info:
            _assert_model_subscription_allowed(store, cfg_enforced, owner_id, "claude-sonnet-5-5")
        assert exc_info.value.status_code == 429
        detail = exc_info.value.detail
        assert detail["code"] == "quota_exceeded"
        assert detail["window"] == "5h"
        assert detail["quota"]["remaining5hPct"] == 0
        assert "used5hRub" not in detail["quota"]
        assert "limit5hRub" not in detail["quota"]

        # Если админ поднимет бюджет Старт до 100 ₽ — следующий запрос проходит
        store.upsert_plan_limit("start", limit_5h_rub=100.0, limit_7d_rub=500.0)
        _assert_model_subscription_allowed(store, cfg_enforced, owner_id, "claude-sonnet-5-5")

        # Служебная запись /compact (steps=0, status="ok") не должна тратить квоту!
        store.record_usage_log(
            owner_id=owner_id,
            model="claude-opus-5-5",
            usage={"steps": 0, "inputTokens": 5_000_000, "totalTokens": 5_000_000},
            status="ok",
        )
        u5_after_compact = store.summarize_usage(owner_id, window_hours=5.0)
        assert u5_after_compact["costRub"] == pytest.approx(87.4)
        _assert_model_subscription_allowed(store, cfg_enforced, owner_id, "claude-sonnet-5-5")

        # Сброс одного и всех тарифов
        after_one = store.reset_plan_limit("start")
        start_row = next(it for it in after_one if it["planId"] == "start")
        pro_row = next(it for it in after_one if it["planId"] == "pro")
        assert start_row["isCustom"] is False
        assert pro_row["isCustom"] is True

        after_all = store.reset_plan_limit(None)
        assert all(it["isCustom"] is False for it in after_all)
    finally:
        store.close()


def test_admin_plan_limits_api_roundtrip(tmp_path: Path) -> None:
    secret = "adm-limits-tok"
    hdr = {"X-Admin-Token": secret}
    settings = Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / "admin_limits", seed_demo=False),
        admin_api_token=secret,
        ai=AIConfig(None, None, None, None, None),
        google=GoogleOAuthConfig(None, None),
    )
    app = create_app(settings)
    with TestClient(app) as client, TestClient(app) as c_user:
        assert client.get("/api/admin/plan-limits").status_code == 401

        r_list = client.get("/api/admin/plan-limits", headers=hdr)
        assert r_list.status_code == 200
        body = r_list.json()
        assert body["ok"] is True
        assert [it["planId"] for it in body["items"]] == ["free", "start", "pro", "ultra"]
        assert "modelPrices" in body and len(body["modelPrices"]) == 19

        # ai-analytics также включает planLimits и modelPrices
        r_ai = client.get("/api/admin/ai-analytics", headers=hdr)
        assert r_ai.status_code == 200
        assert [it["planId"] for it in r_ai.json()["planLimits"]] == ["free", "start", "pro", "ultra"]
        assert len(r_ai.json()["modelPrices"]) == 19

        # Неизвестный тариф -> 400
        assert (
            client.post("/api/admin/plan-limits/unknown", headers=hdr, json={"limit5hRub": 100.0}).status_code
            == 400
        )

        # Обновляем бюджеты pro и ultra
        r_upd = client.post(
            "/api/admin/plan-limits/pro",
            headers=hdr,
            json={"has5hLimit": True, "limit5hRub": 600.0, "limit7dRub": 3000.0},
        )
        assert r_upd.status_code == 200
        upd_item = r_upd.json()["item"]
        assert upd_item["limit5hRub"] == pytest.approx(600.0)
        assert upd_item["limit7dRub"] == pytest.approx(3000.0)
        assert upd_item["isCustom"] is True

        r_ultra = client.post(
            "/api/admin/plan-limits/ultra",
            headers=hdr,
            json={"has5hLimit": True, "limit5hRub": 2000.0},
        )
        assert r_ultra.status_code == 200
        assert r_ultra.json()["item"]["has5hLimit"] is True
        assert r_ultra.json()["item"]["limit5hRub"] == pytest.approx(2000.0)

        # Авторизованный пользователь на «Про»: бюджеты скрыты от него, но реально управляют % квоты
        assert c_user.post("/api/auth/register", json={"username": "lim_u1", "password": "secret123"}).status_code == 200
        uid = c_user.get("/api/me").json()["user"]["id"]
        assert (
            client.post(f"/api/admin/users/{uid}/subscription", headers=hdr, json={"planId": "pro"}).status_code
            == 200
        )
        store: TeacherAgentStore = app.state.teacher_agent_store
        # 500 ₽ трат на Про (при текущем кастомном лимите 600 ₽ -> остаток 17%)
        store.record_usage_log(
            owner_id=f"user-{uid}",
            model="claude-opus-5-5",
            usage={"inputTokens": 0, "outputTokens": 263_158},  # ~500 ₽ при 1900 ₽/1M
            status="ok",
        )

        r_usage = c_user.get("/api/teacher-agent/usage")
        assert r_usage.status_code == 200
        j_usage = r_usage.json()
        assert j_usage["quota"]["remaining5hPct"] == 17
        for hidden_k in ("limit5hRub", "limit7dRub", "used5hRub", "used7dRub", "limit5hTokens", "limit7dTokens"):
            assert hidden_k not in j_usage["quota"]
        assert "costRub" not in j_usage["dshUsage"]["window5h"]
        assert "costUsd" not in j_usage["dshUsage"]["window5h"]

        r_sub = c_user.get("/api/teacher-agent/subscription")
        assert r_sub.status_code == 200
        assert "limit5hRub" not in r_sub.json()["quota"]
        pro_pub = next(p for p in r_sub.json()["plans"] if p["id"] == "pro")
        assert "limit5hRub" not in pro_pub and "limit7dRub" not in pro_pub

        # Сброс pro к дефолтному 99.5 ₽ -> 500 ₽ >= 99.5 ₽, поэтому остаток сразу 0% (exceeded=True)
        r_reset_one = client.post("/api/admin/plan-limits/reset", headers=hdr, json={"planId": "pro"})
        assert r_reset_one.status_code == 200
        items_after_one = {it["planId"]: it for it in r_reset_one.json()["items"]}
        assert items_after_one["pro"]["isCustom"] is False
        assert items_after_one["ultra"]["isCustom"] is True

        q_after_reset = c_user.get("/api/teacher-agent/usage").json()["quota"]
        assert q_after_reset["remaining5hPct"] == 0
        assert q_after_reset["exceeded"] is True

        # Полный сброс
        r_reset_all = client.post("/api/admin/plan-limits/reset", headers=hdr, json={"planId": "all"})
        assert r_reset_all.status_code == 200
        assert all(it["isCustom"] is False for it in r_reset_all.json()["items"])


def test_payments_auto_detection_and_telegram_fallback(tmp_path: Path) -> None:
    assert _is_payments_configured(PaymentsConfig(provider="none")) == (False, "none")
    assert _is_payments_configured(PaymentsConfig(provider="tbank")) == (False, "none")
    assert _is_payments_configured(
        PaymentsConfig(provider="tbank", tbank_terminal_key="TBankTest", tbank_password="secret")
    ) == (True, "tbank")

    settings = Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / "pay_detect", seed_demo=False),
        payments=PaymentsConfig(provider="tbank"),
        ai=AIConfig(None, None, None, None, None),
        google=GoogleOAuthConfig(None, None),
    )
    app = create_app(settings)
    with TestClient(app) as client:
        assert client.post("/api/auth/register", json={"username": "pay_chk1", "password": "secret123"}).status_code == 200
        r_sub = client.get("/api/teacher-agent/subscription")
        assert r_sub.status_code == 200
        sub_json = r_sub.json()
        assert sub_json["paymentsConfigured"] is False
        assert sub_json["paymentProvider"] == "none"
        assert sub_json["supportTelegram"] == "willagex"

        r_chk = client.post("/api/teacher-agent/subscription/checkout", json={"planId": "pro", "method": "sbp"})
        assert r_chk.status_code == 503
        assert "@willagex" in r_chk.json()["detail"]["message"]


def test_quota_reset_countdown_and_summary_windows() -> None:
    assert format_reset_countdown_ru(None) == ""
    assert format_reset_countdown_ru(0) == ""
    assert format_reset_countdown_ru(-10) == ""
    assert format_reset_countdown_ru(45) == "1 мин"
    assert format_reset_countdown_ru(15 * 60) == "15 мин"
    assert format_reset_countdown_ru(2 * 3600 + 14 * 60) == "2 ч 14 мин"
    assert format_reset_countdown_ru(2 * 3600 + 13 * 60 + 25) == "2 ч 14 мин"
    assert format_reset_countdown_ru(3 * 3600) == "3 ч"
    assert format_reset_countdown_ru(2 * 86400 + 5 * 3600) == "2 д 5 ч"

    now_dt = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
    oldest_5h = (now_dt - timedelta(hours=2, minutes=46)).isoformat()
    oldest_7d = (now_dt - timedelta(days=5, hours=3)).isoformat()

    q_active = build_quota_summary(
        "start",
        {"model": "claude-opus-5-5", "inputTokens": 50_000, "oldestCreatedAt": oldest_5h},
        {"model": "claude-opus-5-5", "inputTokens": 50_000, "oldestCreatedAt": oldest_7d},
        now_utc=now_dt,
    )
    assert q_active["exceeded"] is False
    assert q_active["resetAt5h"] == "2026-12-02T14:14:00Z"
    assert q_active["resetIn5hSec"] == 2 * 3600 + 14 * 60
    assert q_active["resetAt7d"] == "2026-12-04T09:00:00Z"
    assert q_active["resetIn7dSec"] == 45 * 3600
    assert q_active["resetAt"] is None
    assert q_active["resetInSec"] is None

    q_exceeded_5h = build_quota_summary(
        "start",
        {"model": "claude-opus-5-5", "inputTokens": 250_000, "oldestCreatedAt": oldest_5h},
        {"model": "claude-opus-5-5", "inputTokens": 250_000, "oldestCreatedAt": oldest_7d},
        now_utc=now_dt,
    )
    assert q_exceeded_5h["exceeded"] is True
    assert q_exceeded_5h["exceededWindow"] == "5h"
    assert q_exceeded_5h["resetAt"] == "2026-12-02T14:14:00Z"
    assert q_exceeded_5h["resetInSec"] == 2 * 3600 + 14 * 60

    q_ultra = build_quota_summary(
        "ultra",
        {"model": "claude-opus-5-5", "inputTokens": 5_000_000, "oldestCreatedAt": oldest_5h},
        {"model": "claude-opus-5-5", "inputTokens": 5_000_000, "oldestCreatedAt": oldest_7d},
        now_utc=now_dt,
    )
    assert q_ultra["resetAt5h"] is None
    assert q_ultra["resetIn5hSec"] is None
    assert q_ultra["resetAt7d"] == "2026-12-04T09:00:00Z"

    q_free = build_quota_summary("free", {"costRub": 50.0, "oldestCreatedAt": oldest_5h}, {"costRub": 50.0}, now_utc=now_dt)
    assert q_free["resetAt5h"] is None and q_free["resetAt7d"] is None
    q_zero = build_quota_summary("start", {"inputTokens": 0, "oldestCreatedAt": oldest_5h}, {"inputTokens": 0}, now_utc=now_dt)
    assert q_zero["resetAt5h"] is None and q_zero["resetAt7d"] is None
    q_stale = build_quota_summary(
        "start",
        {"costRub": 10.0, "oldestCreatedAt": (now_dt - timedelta(hours=6)).isoformat()},
        {"costRub": 10.0},
        now_utc=now_dt,
    )
    assert q_stale["resetAt5h"] is None and q_stale["resetIn5hSec"] is None


def test_quota_exceeded_429_includes_reset_timestamps_and_retry_after(tmp_path: Path) -> None:
    db_url = get_test_pg_url(tmp_path / "quota_reset", seed_demo=False)
    app = create_app(
        Settings(
            data_dir=tmp_path / "app_data",
            database_url=db_url,
            dev_demo_mode=False,
            ai=AIConfig(None, None, None, None, None),
            google=GoogleOAuthConfig(None, None),
        )
    )
    with TestClient(app) as client:
        assert client.post("/api/auth/register", json={"username": "reset_u1", "password": "secret123"}).status_code == 200
        uid = int(client.get("/api/me").json()["user"]["id"])
        owner_id = f"user-{uid}"
        store: TeacherAgentStore = app.state.teacher_agent_store
        store.set_subscription(owner_id, "start", price_rub=490, provider="admin", duration_days=30)

        now_dt = datetime.now(timezone.utc)
        zero_ts = (now_dt - timedelta(hours=3, minutes=30)).isoformat()
        tok_ts = (now_dt - timedelta(hours=2, minutes=46)).isoformat()

        # Вставляем 0-токенную ошибку раньше реального запроса: она НЕ должна сдвигать таймер
        l_zero = store.record_usage_log(
            owner_id=owner_id,
            model="claude-sonnet-5-5",
            usage={"inputTokens": 0, "outputTokens": 0},
            status="error",
        )
        # 450k*190 + 10k*950 = 85.5 + 9.5 = 95.0 ₽ > 80.0 ₽
        l_real = store.record_usage_log(
            owner_id=owner_id,
            model="claude-sonnet-5-5",
            usage={"inputTokens": 450_000, "outputTokens": 10_000},
            status="ok",
        )
        with store.transaction() as conn:
            conn.execute("UPDATE ta_usage_logs SET created_at = %s WHERE id = %s", (zero_ts, l_zero["id"]))
            conn.execute("UPDATE ta_usage_logs SET created_at = %s WHERE id = %s", (tok_ts, l_real["id"]))

        summary_5h = store.summarize_usage(owner_id, window_hours=5.0)
        assert summary_5h["oldestCreatedAt"] is not None
        assert abs(datetime.fromisoformat(summary_5h["oldestCreatedAt"]) - datetime.fromisoformat(tok_ts)).total_seconds() < 1.0

        cfg_enforced = SimpleNamespace(enforce_subscriptions=True)
        with pytest.raises(HTTPException) as exc_info:
            _assert_model_subscription_allowed(store, cfg_enforced, owner_id, "claude-sonnet-5-5")
        assert exc_info.value.status_code == 429
        detail = exc_info.value.detail
        assert detail["code"] == "quota_exceeded"
        assert detail["window"] == "5h"
        assert detail["resetAt5h"] and detail["resetAt"] == detail["resetAt5h"]
        assert detail["resetAt7d"] is not None
        assert 7980 <= int(detail["resetInSec"]) <= 8045
        assert "обновится через 2 ч 14 мин" in detail["message"]
        assert "used5hRub" not in detail["quota"]
        assert "limit5hRub" not in detail["quota"]
        assert exc_info.value.headers is not None
        assert int(exc_info.value.headers["Retry-After"]) >= 7980

        # Эндпоинты /usage и /state также отдают таймеры без внутренних рублей
        r_usage = client.get("/api/teacher-agent/usage")
        assert r_usage.status_code == 200
        q_usage = r_usage.json()["quota"]
        assert q_usage["exceeded"] is True
        assert q_usage["resetAt5h"] is not None and q_usage["resetAt7d"] is not None
        assert "limit5hRub" not in q_usage

        r_state = client.get("/api/teacher-agent/state")
        assert r_state.status_code == 200
        q_state = r_state.json()["subscription"]["quota"]
        assert q_state["resetAt5h"] is not None and q_state["resetAt7d"] is not None
        assert "limit5hRub" not in q_state


def test_model_prices_proportional_burn_and_free_gigachat(tmp_path: Path) -> None:
    assert len(MODEL_PRICE_CATALOG) == 19
    assert is_model_free_quota("gigachat3") is True
    assert is_model_free_quota("ai-sage/gigachat3-10b-a1.8b") is True
    assert is_model_free_quota("claude-opus-5-5") is False
    assert get_model_price_rub("claude-opus-5-5") == pytest.approx((380.0, 19.0, 1900.0))
    assert get_model_price_rub("claude-sonnet-5-5") == pytest.approx((190.0, 9.5, 950.0))
    assert get_model_price_rub("claude-fable-5-2") == pytest.approx((760.0, 19.0, 3800.0))
    assert get_model_price_rub("gpt-6-astra") == pytest.approx((950.0, 95.0, 4750.0))
    assert get_model_price_rub("deepseek-v4-pro") == pytest.approx((94.05, 3.14, 282.15))
    assert get_model_price_rub("gemini-3.6-flash") == pytest.approx((71.25, 7.13, 356.25))
    assert get_model_price_rub("claude-haiku-5-5") == pytest.approx((9.5, 0.95, 47.5))

    # На тарифе Про (99.5 ₽ / 5ч, 497.5 ₽ / 7д):
    # - 25K output на Opus 5.5 (1900 ₽/1M) = 47.5 ₽ -> остаток 52%
    q_opus_out = build_quota_summary("pro", {"byModel": [{"model": "claude-opus-5-5", "outputTokens": 25_000}]}, None)
    assert q_opus_out["used5hRub"] == pytest.approx(47.5)
    assert q_opus_out["remaining5hPct"] == 52

    # - 25K output на Fable 5.2 (3800 ₽/1M) = 95 ₽ (5% остатка), 50K = 190 ₽ (0%, exceeded)
    q_fable_100 = build_quota_summary("pro", {"byModel": [{"model": "claude-fable-5-2", "outputTokens": 25_000}]}, None)
    assert q_fable_100["used5hRub"] == pytest.approx(95.0)
    assert q_fable_100["remaining5hPct"] == 5
    q_fable_200 = build_quota_summary("pro", {"byModel": [{"model": "claude-fable-5-2", "outputTokens": 50_000}]}, None)
    assert q_fable_200["remaining5hPct"] == 0
    assert q_fable_200["exceeded"] is True

    # - 10M на GigaChat 3 (0 ₽) = 0 ₽ (100% остаток)
    q_giga = build_quota_summary("pro", {"byModel": [{"model": "gigachat3", "inputTokens": 10_000_000}]}, None)
    assert q_giga["used5hRub"] == pytest.approx(0.0)
    assert q_giga["remaining5hPct"] == 100
    assert q_giga["exceeded"] is False

    # В БД: ранний GigaChat 3 не сдвигает таймер сброса и остаётся доступным даже при исчерпанном бюджете
    store = TeacherAgentStore(get_test_pg_url(tmp_path / "ta_prices"), data_dir=tmp_path)
    try:
        owner_id = "user-w1"
        store.set_subscription(owner_id, "start", price_rub=490, provider="admin", duration_days=30)
        now_dt = datetime.now(timezone.utc)
        old_giga_ts = (now_dt - timedelta(hours=4)).isoformat()
        paid_ts = (now_dt - timedelta(hours=2, minutes=46)).isoformat()

        l_giga = store.record_usage_log(
            owner_id=owner_id,
            model="gigachat3",
            usage={"inputTokens": 9_000_000, "outputTokens": 1_000_000},
            status="ok",
        )
        # 250k input Opus 5.5 = 95.0 ₽ > 80.0 ₽
        l_paid = store.record_usage_log(
            owner_id=owner_id,
            model="claude-opus-5-5",
            usage={"inputTokens": 250_000, "outputTokens": 0},
            status="ok",
        )
        with store.transaction() as conn:
            conn.execute("UPDATE ta_usage_logs SET created_at = %s WHERE id = %s", (old_giga_ts, l_giga["id"]))
            conn.execute("UPDATE ta_usage_logs SET created_at = %s WHERE id = %s", (paid_ts, l_paid["id"]))

        u5 = store.summarize_usage(owner_id, window_hours=5.0)
        u7 = store.summarize_usage(owner_id, window_hours=168.0)
        q_mix = build_quota_summary("start", u5, u7, now_utc=now_dt)
        assert q_mix["used5hRub"] == pytest.approx(95.0)
        assert q_mix["exceeded"] is True
        assert 7980 <= int(q_mix["resetIn5hSec"]) <= 8045

        cfg_enforced = SimpleNamespace(enforce_subscriptions=True)
        with pytest.raises(HTTPException) as exc_info:
            _assert_model_subscription_allowed(store, cfg_enforced, owner_id, "claude-opus-5-5")
        assert exc_info.value.status_code == 429

        # Бесплатный GigaChat 3 проходит без 429 даже при исчерпанной квоте платных моделей
        _assert_model_subscription_allowed(store, cfg_enforced, owner_id, "gigachat3")
    finally:
        store.close()


def test_admin_model_prices_persistence_api_convergence_and_user_opacity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("NEW_API_BASE_URL", "https://newapi.example/v1")
    monkeypatch.setenv("NEW_API_API_KEY", "sk-test-newapi")
    monkeypatch.setenv("GIGACHAT_API_KEY", "test-giga-key")
    secret = "adm-prices-tok"
    hdr = {"X-Admin-Token": secret}
    settings = Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / "admin_prices", seed_demo=False),
        admin_api_token=secret,
        ai=AIConfig(None, None, None, None, None),
        google=GoogleOAuthConfig(None, None),
    )
    app = create_app(settings)
    with TestClient(app) as client, TestClient(app) as c_user:
        assert client.get("/api/admin/model-prices").status_code == 401

        r_list = client.get("/api/admin/model-prices", headers=hdr)
        assert r_list.status_code == 200
        items = r_list.json()["items"]
        assert len(items) == 19
        assert [it["modelId"] for it in items[:4]] == [
            "gigachat3",
            "gigachat3-pro",
            "gigachat3.5-432b",
            "gigachat4-37b",
        ]
        for it in items[:4]:
            assert it["inputRub"] == pytest.approx(0.0)
            assert it["outputRub"] == pytest.approx(0.0)
        assert items[-1]["modelId"] == "gpt-6-astra" and items[-1]["outputRub"] == pytest.approx(4750.0)
        assert all(it["isCustom"] is False for it in items)

        # Отрицательные цены запрещены
        assert (
            client.post(
                "/api/admin/model-prices/claude-fable-5-2",
                headers=hdr,
                json={"inputRub": -1.0, "cacheReadRub": 19.0, "outputRub": 3800.0},
            ).status_code
            == 422
        )

        # Админ меняет прайс claude-fable-5-2 -> 1000 / 50 / 5000 ₽ за 1M
        r_upd = client.post(
            "/api/admin/model-prices/claude-fable-5-2",
            headers=hdr,
            json={"inputRub": 1000.0, "cacheReadRub": 50.0, "outputRub": 5000.0},
        )
        assert r_upd.status_code == 200
        upd = r_upd.json()["item"]
        assert upd["modelId"] == "claude-fable-5-2"
        assert upd["inputRub"] == pytest.approx(1000.0)
        assert upd["cacheReadRub"] == pytest.approx(50.0)
        assert upd["outputRub"] == pytest.approx(5000.0)
        assert upd["isCustom"] is True

        # plan-limits тоже включает актуальный modelPrices
        r_pl = client.get("/api/admin/plan-limits", headers=hdr)
        assert r_pl.status_code == 200
        mp_pl = {it["modelId"]: it for it in r_pl.json()["modelPrices"]}
        assert mp_pl["claude-fable-5-2"]["inputRub"] == pytest.approx(1000.0)

        # Регистрируем пользователя с тарифом Про (99.5 ₽ / 5ч) и записываем 50K input Fable 5.2 (= 50 ₽ -> 50%)
        assert c_user.post("/api/auth/register", json={"username": "mp_u1", "password": "secret123"}).status_code == 200
        uid = c_user.get("/api/me").json()["user"]["id"]
        owner_id = f"user-{uid}"
        assert client.post(f"/api/admin/users/{uid}/subscription", headers=hdr, json={"planId": "pro"}).status_code == 200

        store: TeacherAgentStore = app.state.teacher_agent_store
        store.record_usage_log(
            owner_id=owner_id,
            model="claude-fable-5-2",
            usage={"inputTokens": 50_000, "outputTokens": 0},
            status="ok",
        )

        # Пользователь видит только 50% остатка и чистые модели без весов и без рублей
        r_state = c_user.get("/api/teacher-agent/state")
        assert r_state.status_code == 200
        models_state = {m["id"]: m for m in r_state.json()["config"]["availableModels"]}
        assert "quotaWeight" not in models_state["claude-fable-5-2"]
        assert "quotaWeightLabel" not in models_state["claude-fable-5-2"]
        q_state = r_state.json()["subscription"]["quota"]
        assert q_state["remaining5hPct"] == 50
        assert "used5hRub" not in q_state and "limit5hRub" not in q_state

        r_usage = c_user.get("/api/teacher-agent/usage")
        assert r_usage.status_code == 200
        assert r_usage.json()["quota"]["remaining5hPct"] == 50
        assert "costRub" not in r_usage.json()["dshUsage"]["window5h"]

        # В /api/admin/ai-analytics расход и маржа этого пользователя сходятся 1-в-1 (50 ₽)
        r_ai1 = client.get("/api/admin/ai-analytics?window=24h", headers=hdr)
        assert r_ai1.status_code == 200
        mp_ai = {it["modelId"]: it for it in r_ai1.json()["modelPrices"]}
        assert mp_ai["claude-fable-5-2"]["inputRub"] == pytest.approx(1000.0)
        u_row1 = next(u for u in r_ai1.json()["userAnalytics"] if u["ownerId"] == owner_id)
        assert u_row1["costRub"] == pytest.approx(50.0)
        assert u_row1["marginRub"] == pytest.approx(1940.0)

        # Админ поднимает цену входа Fable 5.2 до 2000 ₽/1M -> 50K = 100 ₽ (0% квоты и costRub=100 ₽)
        assert (
            client.post(
                "/api/admin/model-prices/claude-fable-5-2",
                headers=hdr,
                json={"inputRub": 2000.0, "cacheReadRub": 50.0, "outputRub": 5000.0},
            ).status_code
            == 200
        )
        q_after_raise = c_user.get("/api/teacher-agent/usage").json()["quota"]
        assert q_after_raise["remaining5hPct"] == 0
        assert q_after_raise["exceeded"] is True

        r_ai2 = client.get("/api/admin/ai-analytics?window=24h", headers=hdr)
        u_row2 = next(u for u in r_ai2.json()["userAnalytics"] if u["ownerId"] == owner_id)
        assert u_row2["costRub"] == pytest.approx(100.0)
        assert u_row2["marginRub"] == pytest.approx(1890.0)

        # Сброс прайса claude-fable-5-2 возвращает 760 ₽/1M -> 50K = 38 ₽ (остаток 62%, exceeded=False)
        r_res_one = client.post("/api/admin/model-prices/reset", headers=hdr, json={"modelId": "claude-fable-5-2"})
        assert r_res_one.status_code == 200
        mp_res = {it["modelId"]: it for it in r_res_one.json()["items"]}
        assert mp_res["claude-fable-5-2"]["isCustom"] is False
        assert mp_res["claude-fable-5-2"]["inputRub"] == pytest.approx(760.0)

        q_after_reset = c_user.get("/api/teacher-agent/usage").json()["quota"]
        assert q_after_reset["remaining5hPct"] == 62
        assert q_after_reset["exceeded"] is False

        r_ai3 = client.get("/api/admin/ai-analytics?window=24h", headers=hdr)
        u_row3 = next(u for u in r_ai3.json()["userAnalytics"] if u["ownerId"] == owner_id)
        assert u_row3["costRub"] == pytest.approx(38.0)

        # Полный сброс
        assert (
            client.post(
                "/api/admin/model-prices/gpt-6-astra",
                headers=hdr,
                json={"inputRub": 1200.0, "cacheReadRub": 120.0, "outputRub": 6000.0},
            ).status_code
            == 200
        )
        r_res_all = client.post("/api/admin/model-prices/reset", headers=hdr, json={"modelId": "all"})
        assert r_res_all.status_code == 200
        assert all(it["isCustom"] is False for it in r_res_all.json()["items"])

        # В userAnalytics для каждого пользователя также отдаётся живой баланс (5ч / 7д), сходящийся с его квотой
        r_ai_q = client.get("/api/admin/ai-analytics?window=24h", headers=hdr)
        assert r_ai_q.status_code == 200
        u_q_row = next(u for u in r_ai_q.json()["userAnalytics"] if u["ownerId"] == owner_id)
        assert u_q_row["quota"]["has5hLimit"] is True
        assert u_q_row["quota"]["used5hRub"] == pytest.approx(38.0)
        assert u_q_row["quota"]["limit5hRub"] == pytest.approx(99.5)
        assert u_q_row["quota"]["remaining5hPct"] == 62
        assert u_q_row["quota"]["used7dRub"] == pytest.approx(38.0)
        assert u_q_row["quota"]["limit7dRub"] == pytest.approx(497.5)
        assert u_q_row["quota"]["remaining7dPct"] == 92


def test_custom_usd_rub_rate_and_public_turn_sanitization(monkeypatch: pytest.MonkeyPatch) -> None:
    # 1. При кастомном USD_RUB_RATE без оверрайдов в БД get_model_price_rub, estimate_usage_cost и spent_rub_from_usage сходятся 1-в-1
    monkeypatch.setenv("USD_RUB_RATE", "100.0")
    assert get_model_price_rub("claude-opus-5-5") == pytest.approx((400.0, 20.0, 2000.0))
    c_usd, c_rub = estimate_usage_cost("claude-opus-5-5", {"inputTokens": 100_000, "outputTokens": 0})
    assert c_rub == pytest.approx(40.0)
    assert c_usd == pytest.approx(0.4)
    q_spent, q_raw = spent_rub_from_usage({"model": "claude-opus-5-5", "inputTokens": 100_000, "outputTokens": 0})
    assert q_spent == pytest.approx(40.0)
    assert q_raw == 100_000

    # Явный рублёвый оверрайд из ta_model_prices остаётся фиксированным независимо от USD_RUB_RATE
    ov = {"claude-opus-5-5": {"inputRub": 500.0, "cacheReadRub": 25.0, "outputRub": 2500.0}}
    assert get_model_price_rub("claude-opus-5-5", price_overrides=ov) == pytest.approx((500.0, 25.0, 2500.0))
    _, ov_rub = estimate_usage_cost("claude-opus-5-5", {"inputTokens": 100_000}, price_overrides=ov)
    assert ov_rub == pytest.approx(50.0)

    # 2. В ответах ходов и метаданных сообщений costUsd/costRub полностью вырезаны (включая вложенный dshWorker)
    raw_turn = {
        "ok": True,
        "reply": "Готово",
        "costUsd": 0.42,
        "costRub": 42.0,
        "dshWorker": {
            "model": "claude-opus-5-5",
            "usage": {"totalTokens": 1200},
            "costUsd": 0.42,
            "costRub": 42.0,
        },
    }
    clean_turn = _sanitize_public_turn_result(raw_turn)
    assert "costUsd" not in clean_turn and "costRub" not in clean_turn
    assert "costUsd" not in clean_turn["dshWorker"] and "costRub" not in clean_turn["dshWorker"]
    assert clean_turn["dshWorker"]["model"] == "claude-opus-5-5"

    meta = _build_assistant_meta(raw_turn, "Привет")
    assert "costUsd" not in meta["dshWorker"] and "costRub" not in meta["dshWorker"]


def test_homework_autocheck_enforces_subscription_and_quota(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TA_ENFORCE_SUBSCRIPTION", "1")
    secret = "adm-hw-quota-tok"
    hdr = {"X-Admin-Token": secret}
    settings = Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / "hw_quota", seed_demo=False),
        admin_api_token=secret,
        ai=AIConfig(None, None, None, None, None),
        google=GoogleOAuthConfig(None, None),
    )
    app = create_app(settings)
    with TestClient(app) as admin_c, TestClient(app) as user_c:
        assert user_c.post("/api/auth/register", json={"username": "hw_q1", "password": "secret123"}).status_code == 200
        uid = int(user_c.get("/api/me").json()["user"]["id"])
        owner_id = f"user-{uid}"
        r_sub = user_c.post(
            "/api/teacher-agent/homework/submissions",
            json={"assignmentTitle": "Лаба 1", "studentName": "Иван Петров", "submissionText": "SELECT 1;"},
        )
        assert r_sub.status_code == 200
        sub_id = r_sub.json()["submission"]["id"]

        # Бесплатный пользователь при проверке ДЗ платной моделью получает 402 subscription_required
        r_402 = user_c.post(
            f"/api/teacher-agent/homework/submissions/{sub_id}/auto-check",
            json={"modelId": "claude-opus-5-5", "instructions": "Проверь"},
        )
        assert r_402.status_code == 402
        assert r_402.json()["detail"]["code"] == "subscription_required"

        # Пользователь на «Старт» (80 ₽ / 5ч) с исчерпанным бюджетом получает 429 quota_exceeded без утечки рублей
        assert (
            admin_c.post(f"/api/admin/users/{uid}/subscription", headers=hdr, json={"planId": "start"}).status_code
            == 200
        )
        store: TeacherAgentStore = app.state.teacher_agent_store
        store.record_usage_log(
            owner_id=owner_id,
            model="claude-opus-5-5",
            usage={"inputTokens": 250_000, "outputTokens": 0},  # 95 ₽ > 80 ₽
            status="ok",
        )
        r_429 = user_c.post(
            f"/api/teacher-agent/homework/submissions/{sub_id}/auto-check",
            json={"modelId": "claude-sonnet-5-5", "instructions": "Проверь"},
        )
        assert r_429.status_code == 429
        detail = r_429.json()["detail"]
        assert detail["code"] == "quota_exceeded"
        assert "used5hRub" not in detail["quota"] and "limit5hRub" not in detail["quota"]


def test_parse_raw_llm_usage_free_pricing_and_total_tokens_parity() -> None:
    # 1. OpenAI/New-API cache_write-only без cache_read не должен списываться дважды
    u_cw_only = parse_raw_llm_usage(
        {
            "prompt_tokens": 1000,
            "cache_creation_input_tokens": 400,
            "cache_read_input_tokens": 0,
            "completion_tokens": 120,
        }
    )
    assert u_cw_only == {
        "inputTokens": 600,
        "cacheReadTokens": 0,
        "cacheWriteTokens": 400,
        "outputTokens": 120,
        "totalTokens": 1120,
    }

    # 2. prompt_tokens_details с cached_tokens + cache_creation_tokens
    u_det = parse_raw_llm_usage(
        {
            "prompt_tokens": 1000,
            "prompt_tokens_details": {"cached_tokens": 600, "cache_creation_tokens": 200},
            "completion_tokens": 50,
            "total_tokens": 1050,
        }
    )
    assert u_det == {
        "inputTokens": 200,
        "cacheReadTokens": 600,
        "cacheWriteTokens": 200,
        "outputTokens": 50,
        "totalTokens": 1050,
    }

    # 3. Нативный Anthropic (`input_tokens` без `prompt_tokens`) уже исключает cache_read/cache_write
    u_anth = parse_raw_llm_usage(
        {
            "input_tokens": 500,
            "cache_creation_input_tokens": 200,
            "cache_read_input_tokens": 1000,
            "output_tokens": 50,
        }
    )
    assert u_anth == {
        "inputTokens": 500,
        "cacheReadTokens": 1000,
        "cacheWriteTokens": 200,
        "outputTokens": 50,
        "totalTokens": 1750,
    }

    # 4. OpenRouter `:free` модель -> 0 ₽ без оверрайда; unprefixed core -> штатный прайс
    assert get_model_price_rub("qwen/qwen3-coder:free") == pytest.approx((0.0, 0.0, 0.0))
    assert is_model_free_quota("qwen/qwen3-coder:free") is True
    assert get_model_price_rub(
        "qwen/qwen3-coder:free",
        price_overrides={"qwen/qwen3-coder:free": {"inputRub": 10.0, "cacheReadRub": 1.0, "outputRub": 20.0}},
    ) == pytest.approx((10.0, 1.0, 20.0))
    assert get_model_price_rub("anthropic/claude-opus-5-5") == pytest.approx((380.0, 19.0, 1900.0))

    # 5. estimate_usage_cost и spent_rub_from_usage сходятся на totalTokens-only
    c_usd, c_rub = estimate_usage_cost("claude-sonnet-5-5", {"totalTokens": 100_000})
    s_rub, s_raw = spent_rub_from_usage({"model": "claude-sonnet-5-5", "totalTokens": 100_000})
    assert c_rub == pytest.approx(19.0)
    assert c_usd > 0.0
    assert s_rub == pytest.approx(c_rub)
    assert s_raw == 100_000


def test_orchestrator_loop_exhaustion_empty_usage_and_canonical_model_id(
    tmp_path: Path,
) -> None:
    import asyncio
    import json as py_json
    import httpx
    from backend.teacher_agent.config import ModelEndpointSpec, TeacherAgentConfig
    from backend.teacher_agent.orchestrator import TeacherAgentOrchestrator
    from backend.teacher_agent.tools import TeacherAgentTools

    store = TeacherAgentStore(get_test_pg_url(tmp_path / "orch_billing"), data_dir=tmp_path)
    try:
        spec = ModelEndpointSpec(
            id="claude-sonnet-5-5",
            name="Claude Sonnet 5.5",
            sub="Anthropic",
            badge="",
            provider="anthropic",
            api_model="anthropic/claude-sonnet-4-5-custom",
            base_url="https://mock.llm/v1",
            api_key="sk-test",
            tone="amber",
            via_gateway=True,
        )
        cfg = TeacherAgentConfig(
            api_key="sk-test",
            base_url="https://mock.llm/v1",
            model=spec.api_model,
            timeout_sec=10.0,
            stand_now_iso="2026-12-03T10:00:00+00:00",
            tz_name="UTC",
            database_url=store.database_url,
            data_dir=tmp_path,
            presentations_dir=tmp_path / "pres",
            model_specs=(spec,),
            default_model_id="claude-sonnet-5-5",
            gemini_decision_enabled=False,
        )
        tools = TeacherAgentTools(store, cfg)

        def loop_handler(req: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "index": 0,
                            "message": {
                                "role": "assistant",
                                "content": "",
                                "tool_calls": [
                                    {
                                        "id": "call-1",
                                        "type": "function",
                                        "function": {
                                            "name": "list_courses",
                                            "arguments": py_json.dumps({}),
                                        },
                                    }
                                ],
                            },
                        }
                    ],
                    "usage": {"prompt_tokens": 1000, "completion_tokens": 50, "total_tokens": 1050},
                },
            )

        orch = TeacherAgentOrchestrator(tools, cfg, http_transport=httpx.MockTransport(loop_handler))
        orch._enable_mock_stream = False
        res = asyncio.run(
            orch.handle_message(
                message="Покажи мои курсы и проверь детали",
                owner_id="user-701",
                session_id="sess-loop-1",
                agent_mode="work",
                model_id="claude-sonnet-5-5",
            )
        )
        assert res["ok"] is True
        logs = store.list_usage_logs("user-701", limit=10)
        assert len(logs) == 1
        assert logs[0]["model"] == "claude-sonnet-5-5"
        assert logs[0]["steps"] == 8
        assert logs[0]["totalTokens"] == 8400
        assert logs[0]["costRub"] > 0.0

        # HTTP 200 без поля `usage` оценивает токены и списывает бюджет
        def no_usage_handler(req: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "index": 0,
                            "message": {
                                "role": "assistant",
                                "content": "Это развёрнутый ответ без поля usage от upstream-шлюза.",
                            },
                        }
                    ]
                },
            )

        orch2 = TeacherAgentOrchestrator(tools, cfg, http_transport=httpx.MockTransport(no_usage_handler))
        orch2._enable_mock_stream = False
        res2 = asyncio.run(
            orch2.handle_message(
                message="Привет!",
                owner_id="user-702",
                session_id="sess-nousg-1",
                agent_mode="chat",
                model_id="claude-sonnet-5-5",
            )
        )
        assert res2["ok"] is True
        logs2 = store.list_usage_logs("user-702", limit=10)
        assert len(logs2) == 1
        assert logs2[0]["model"] == "claude-sonnet-5-5"
        assert logs2[0]["totalTokens"] > 0
        assert logs2[0]["costRub"] > 0.0
    finally:
        store.close()


def test_assignment_generator_and_automation_runner_billing(tmp_path: Path) -> None:
    import asyncio
    import json as py_json
    import httpx
    from backend.teacher_agent.assignment_generator import generate_adaptive_assignment_bundle
    from backend.teacher_agent.automation_runner import TeacherAgentAutomationRunner
    from backend.teacher_agent.config import ModelEndpointSpec, TeacherAgentConfig

    store = TeacherAgentStore(get_test_pg_url(tmp_path / "ag_auto_billing"), data_dir=tmp_path)
    try:
        spec = ModelEndpointSpec(
            id="claude-sonnet-5-5",
            name="Claude Sonnet 5.5",
            sub="Anthropic",
            badge="",
            provider="anthropic",
            api_model="anthropic/claude-sonnet-custom",
            base_url="https://mock.ag/v1",
            api_key="sk-ag",
            tone="amber",
            via_gateway=True,
        )
        cfg = TeacherAgentConfig(
            api_key="sk-ag",
            base_url="https://mock.ag/v1",
            model=spec.api_model,
            timeout_sec=10.0,
            stand_now_iso="2026-12-03T10:00:00+00:00",
            tz_name="UTC",
            database_url=store.database_url,
            data_dir=tmp_path,
            presentations_dir=tmp_path / "pres",
            model_specs=(spec,),
            default_model_id="claude-sonnet-5-5",
            enforce_subscriptions=True,
            gemini_decision_enabled=False,
        )

        def ag_handler(req: httpx.Request) -> httpx.Response:
            body = py_json.loads(req.content.decode("utf-8"))
            prompt_txt = str((body.get("messages") or [{}])[0].get("content") or "")
            if "массивом topics" in prompt_txt:
                content_obj = {
                    "topics": [
                        {"title": "Тема 1", "minutes": 45, "focus": "JOIN", "learning_goal": "Освоить JOIN"},
                        {"title": "Тема 2", "minutes": 45, "focus": "GROUP BY", "learning_goal": "Освоить GROUP BY"},
                    ]
                }
            elif "ЧЕРНОВИК ДОМАШНЕГО ЗАДАНИЯ" in prompt_txt:
                content_obj = {
                    "title": "ДЗ по SQL",
                    "content_md": "Подробное домашнее задание по JOIN и агрегации таблиц студентов с пояснениями и критериями оценки " * 2,
                    "deliverable_format": "SQL-скрипт",
                    "rubric_text": "10 баллов",
                    "deadline": "",
                }
            else:
                content_obj = {
                    "summary": "Подробное занятие по SQL с примерами и практикой.",
                    "steps": [{"kind": "theory", "badge": "Теория", "title": "Разбор", "content_md": "SELECT * FROM t;"}],
                }
            return httpx.Response(
                200,
                json={
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": py_json.dumps(content_obj, ensure_ascii=False)}}],
                    "usage": {"prompt_tokens": 1000, "completion_tokens": 500, "total_tokens": 1500},
                },
            )

        bundle = asyncio.run(
            generate_adaptive_assignment_bundle(
                store=store,
                config=cfg,
                owner_id="user-801",
                query="Подготовь практику по SQL JOIN",
                duration_min=90,
                model_id="claude-sonnet-5-5",
                canonical_model_id="claude-sonnet-5-5",
                provider="anthropic",
                http_transport=httpx.MockTransport(ag_handler),
            )
        )
        assert len(bundle["topics"]) >= 2
        ag_logs = store.list_usage_logs("user-801", limit=10)
        assert len(ag_logs) == 1
        assert ag_logs[0]["agentMode"] == "assignment_gen"
        assert ag_logs[0]["model"] == "claude-sonnet-5-5"
        assert ag_logs[0]["steps"] >= 3
        assert ag_logs[0]["costRub"] > 0.0

        # Фоновая задача в automation_runner должна блокироваться при исчерпании квоты без вызова LLM
        store.set_subscription("user-802", "start", price_rub=490, provider="admin", duration_days=30)
        store.record_usage_log(
            owner_id="user-802",
            model="claude-opus-5-5",
            usage={"inputTokens": 250_000, "outputTokens": 0},  # 95 ₽ > 80 ₽
            status="ok",
        )
        called = {"count": 0}

        class _StubOrch:
            def __init__(self, c):
                self.config = c

            async def handle_message(self, **kwargs):
                called["count"] += 1
                return {"ok": True, "reply": "should not run"}

        runner = TeacherAgentAutomationRunner(store, _StubOrch(cfg), cfg)
        job = runner._prepare_job_record(
            "user-802",
            title="Сводка",
            prompt="Сделай сводку",
            model_id="claude-sonnet-5-5",
        )
        res_job = asyncio.run(runner.run_job_by_id(job["id"], force_local=False))
        assert called["count"] == 0
        assert res_job["status"] == "failed"
        assert "лимит" in res_job["errorText"].lower()
    finally:
        store.close()


def test_admin_users_ai_quota_endpoints_and_privacy(tmp_path: Path) -> None:
    secret = "adm-user-quota-tok"
    hdr = {"X-Admin-Token": secret}
    settings = Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / "admin_user_quota", seed_demo=False),
        admin_api_token=secret,
        ai=AIConfig(None, None, None, None, None),
        google=GoogleOAuthConfig(None, None),
    )
    app = create_app(settings)
    with TestClient(app) as admin_c, TestClient(app) as user_c:
        assert user_c.post("/api/auth/register", json={"username": "uq_u1", "password": "secret123"}).status_code == 200
        uid = int(user_c.get("/api/me").json()["user"]["id"])
        owner_id = f"user-{uid}"
        assert (
            admin_c.post(f"/api/admin/users/{uid}/subscription", headers=hdr, json={"planId": "start"}).status_code
            == 200
        )

        # Тратим ровно 9.5 ₽ на Start (24.5 ₽ / 5ч, 122.5 ₽ / 7д): 50k input на claude-sonnet-5-5 (190 ₽ / 1M).
        # Остаётся 15.0 ₽ (61%) и 122.5 - 9.5 = 113.0 ₽ (92%).
        store: TeacherAgentStore = app.state.teacher_agent_store
        store.record_usage_log(
            owner_id=owner_id,
            model="claude-sonnet-5-5",
            usage={"inputTokens": 50_000, "outputTokens": 0},  # ровно 9.5 ₽
            status="ok",
        )

        # 1. GET /api/admin/users содержит живые aiQuota для каждого пользователя
        r_list = admin_c.get("/api/admin/users?limit=50", headers=hdr)
        assert r_list.status_code == 200
        u_entry = next(u for u in r_list.json()["users"] if int(u["id"]) == uid)
        aq = u_entry["aiQuota"]
        assert aq["has5hLimit"] is True
        assert aq["limit5hRub"] == pytest.approx(24.5)
        assert aq["used5hRub"] == pytest.approx(9.5)
        assert aq["remaining5hRub"] == pytest.approx(15.0)
        assert aq["remaining5hPct"] == 61
        assert aq["limit7dRub"] == pytest.approx(122.5)
        assert aq["remaining7dRub"] == pytest.approx(113.0)
        assert aq["remaining7dPct"] == 92
        assert aq["isCustomQuota"] is False
        assert (aq["resetIn5hSec"] or 0) > 0

        # 2. Админ задаёт индивидуальный лимит 200 ₽ / 5ч и 1000 ₽ / 7д
        r_set = admin_c.post(
            f"/api/admin/users/{uid}/ai-quota",
            headers=hdr,
            json={"has5hLimit": True, "limit5hRub": 200.0, "limit7dRub": 1000.0},
        )
        assert r_set.status_code == 200
        q_set = r_set.json()["aiQuota"]
        assert q_set["isCustomQuota"] is True
        assert q_set["limit5hRub"] == pytest.approx(200.0)
        assert q_set["remaining5hRub"] == pytest.approx(190.5)
        assert q_set["remaining5hPct"] == 95
        assert q_set["limit7dRub"] == pytest.approx(1000.0)
        assert q_set["remaining7dRub"] == pytest.approx(990.5)

        # Пользователь видит обновлённые %, но ни одной рублёвой/внутренней метрики!
        r_u_usage = user_c.get("/api/teacher-agent/usage")
        assert r_u_usage.status_code == 200
        u_q = r_u_usage.json()["quota"]
        assert u_q["remaining5hPct"] == 95
        for hidden_k in (
            "limit5hRub",
            "limit7dRub",
            "used5hRub",
            "used7dRub",
            "remaining5hRub",
            "remaining7dRub",
            "defaultLimit5hRub",
            "defaultLimit7dRub",
            "isCustomQuota",
            "quotaResetAt",
        ):
            assert hidden_k not in u_q

        # 3. Мгновенный сброс расхода сейчас: квота снова 100%, но история в ai-analytics сохранена (costRub == 9.5 ₽)
        r_rst = admin_c.post(
            f"/api/admin/users/{uid}/ai-quota",
            headers=hdr,
            json={"resetUsageNow": True},
        )
        assert r_rst.status_code == 200
        q_rst = r_rst.json()["aiQuota"]
        assert q_rst["used5hRub"] == pytest.approx(0.0)
        assert q_rst["remaining5hRub"] == pytest.approx(200.0)
        assert q_rst["remaining5hPct"] == 100
        assert q_rst["used7dRub"] == pytest.approx(0.0)
        assert q_rst["remaining7dPct"] == 100
        assert q_rst["quotaResetAt"]

        r_an = admin_c.get("/api/admin/ai-analytics?window=24h", headers=hdr)
        assert r_an.status_code == 200
        an_row = next(u for u in r_an.json()["userAnalytics"] if u["ownerId"] == owner_id)
        assert an_row["userId"] == uid
        assert an_row["costRub"] == pytest.approx(9.5)
        assert an_row["quota"]["remaining5hPct"] == 100
        assert an_row["quota"]["remaining5hRub"] == pytest.approx(200.0)
        assert an_row["quota"]["isCustomQuota"] is True

        # 4. Сброс индивидуальных лимитов -> возврат к тарифам Старт (24.5 / 122.5) и полное окно (остаток 15 ₽)
        r_clr = admin_c.post(
            f"/api/admin/users/{uid}/ai-quota",
            headers=hdr,
            json={"clearOverride": True},
        )
        assert r_clr.status_code == 200
        q_clr = r_clr.json()["aiQuota"]
        assert q_clr["isCustomQuota"] is False
        assert q_clr["limit5hRub"] == pytest.approx(24.5)
        assert q_clr["remaining5hRub"] == pytest.approx(15.0)
        assert q_clr["remaining5hPct"] == 61
        assert not q_clr["quotaResetAt"]

        # 5. Пропорциональное доначисление лимита без сгорания остатка (addBudgetRub / addBudgetWindow)
        #    Пользователь на Старт (24.5 / 122.5, потрачено 9.5 ₽, остаток 15 / 113). Добавляем +100 ₽ к 7д без сброса расхода:
        #    5ч растёт пропорционально (+100 / 5.0 = +20 ₽ -> потолок 44.5, остаток 35 ₽), 7д -> потолок 222.5, остаток 213 ₽.
        r_grant = admin_c.post(
            f"/api/admin/users/{uid}/ai-quota",
            headers=hdr,
            json={"addBudgetRub": 100.0, "addBudgetWindow": "7d", "resetUsageNow": False},
        )
        assert r_grant.status_code == 200
        j_grant = r_grant.json()
        assert j_grant["granted"] == {"delta5hRub": pytest.approx(20.0), "delta7dRub": pytest.approx(100.0)}
        q_grant = j_grant["aiQuota"]
        assert q_grant["limit5hRub"] == pytest.approx(44.5)
        assert q_grant["used5hRub"] == pytest.approx(9.5)
        assert q_grant["remaining5hRub"] == pytest.approx(35.0)
        assert q_grant["limit7dRub"] == pytest.approx(222.5)
        assert q_grant["used7dRub"] == pytest.approx(9.5)
        assert q_grant["remaining7dRub"] == pytest.approx(213.0)

        # 6. Пакет +1x тариф с одновременным обнулением расхода и таймеров (5ч и 7д -> 100%)
        r_pack = admin_c.post(
            f"/api/admin/users/{uid}/ai-quota",
            headers=hdr,
            json={"addBudgetRub": 1.0, "addBudgetWindow": "pack", "resetUsageNow": True},
        )
        assert r_pack.status_code == 200
        j_pack = r_pack.json()
        assert j_pack["granted"] == {"delta5hRub": pytest.approx(24.5), "delta7dRub": pytest.approx(122.5)}
        q_pack = j_pack["aiQuota"]
        assert q_pack["limit5hRub"] == pytest.approx(69.0)
        assert q_pack["limit7dRub"] == pytest.approx(345.0)
        assert q_pack["used5hRub"] == pytest.approx(0.0)
        assert q_pack["used7dRub"] == pytest.approx(0.0)
        assert q_pack["remaining5hRub"] == pytest.approx(69.0)
        assert q_pack["remaining7dRub"] == pytest.approx(345.0)
        assert q_pack["remaining5hPct"] == 100
        assert q_pack["remaining7dPct"] == 100
        assert q_pack["resetIn5hSec"] is None
        assert q_pack["resetIn7dSec"] is None

        # Пользователь по-прежнему видит только %, без внутренних сумм ₽
        r_u_after = user_c.get("/api/teacher-agent/usage")
        assert r_u_after.status_code == 200
        u_after_q = r_u_after.json()["quota"]
        assert u_after_q["remaining5hPct"] == 100
        assert u_after_q["remaining7dPct"] == 100
        assert "limit5hRub" not in u_after_q and "remaining7dRub" not in u_after_q

        # Проверка pure-helper для тарифа без 5ч лимита (ultra): 5ч остаётся отключённым
        from backend.teacher_agent.subscriptions import compute_proportional_quota_grant

        u_ultra_grant = compute_proportional_quota_grant(
            {"has5hLimit": False, "limit5hRub": 0.0, "limit7dRub": 2475.0, "defaultHas5hLimit": False, "defaultLimit5hRub": 0.0, "defaultLimit7dRub": 2475.0},
            add_budget_rub=1000.0,
            window="7d",
        )
        assert u_ultra_grant["has5hLimit"] is False
        assert u_ultra_grant["limit5hRub"] == pytest.approx(0.0)
        assert u_ultra_grant["delta5hRub"] == pytest.approx(0.0)
        assert u_ultra_grant["delta7dRub"] == pytest.approx(1000.0)
        assert u_ultra_grant["limit7dRub"] == pytest.approx(3475.0)


def test_anthropic_cache_write_multiplier_and_sync(tmp_path: Path) -> None:
    from backend.teacher_agent.dsh_events import get_cache_write_multiplier

    assert get_cache_write_multiplier("claude-opus-5-5") == pytest.approx(1.25)
    assert get_cache_write_multiplier("anthropic/claude-sonnet-5-5") == pytest.approx(1.25)
    assert get_cache_write_multiplier("anthropic/custom-model") == pytest.approx(1.25)
    assert get_cache_write_multiplier("deepseek-v4-pro") == pytest.approx(1.0)
    assert get_cache_write_multiplier("gpt-6.1-sol") == pytest.approx(1.0)
    assert get_cache_write_multiplier("gemini-3.6-flash") == pytest.approx(1.0)
    assert get_cache_write_multiplier(None) == pytest.approx(1.0)

    # Обе модели стоят 190 / 9.5 / 950 ₽, но для Claude cache_write считается с коэффициентом 1.25×
    sample_usage = {
        "inputTokens": 100_000,
        "cacheWriteTokens": 40_000,
        "cacheReadTokens": 0,
        "outputTokens": 0,
        "totalTokens": 140_000,
    }
    _, rub_claude = estimate_usage_cost("claude-sonnet-5-5", sample_usage)
    spent_claude, _ = spent_rub_from_usage({"model": "claude-sonnet-5-5", **sample_usage})
    assert rub_claude == pytest.approx(28.5)
    assert spent_claude == pytest.approx(28.5)

    _, rub_gpt = estimate_usage_cost("gpt-6.1-sol", sample_usage)
    spent_gpt, _ = spent_rub_from_usage({"model": "gpt-6.1-sol", **sample_usage})
    assert rub_gpt == pytest.approx(26.6)
    assert spent_gpt == pytest.approx(26.6)

    store = TeacherAgentStore(get_test_pg_url(tmp_path / "cw_sync"), data_dir=tmp_path)
    try:
        store.record_usage_log(owner_id="u-cw", model="claude-sonnet-5-5", usage=sample_usage, status="ok")
        store.record_usage_log(owner_id="u-cw", model="gpt-6.1-sol", usage=sample_usage, status="ok")
        store.upsert_model_price(
            "claude-sonnet-5-5",
            input_rub=200.0,
            cache_read_rub=10.0,
            output_rub=1000.0,
        )
        store.upsert_model_price(
            "gpt-6.1-sol",
            input_rub=200.0,
            cache_read_rub=10.0,
            output_rub=1000.0,
        )
        by_model = {row["model"]: row for row in store.list_usage_logs("u-cw", limit=10)}
        # Claude: (100k + 40k * 1.25) * 200 / 1M = 30.0 ₽
        assert by_model["claude-sonnet-5-5"]["costRub"] == pytest.approx(30.0)
        # GPT: (100k + 40k * 1.0) * 200 / 1M = 28.0 ₽
        assert by_model["gpt-6.1-sol"]["costRub"] == pytest.approx(28.0)
    finally:
        store.close()


def test_cancelled_stream_flushes_usage_to_quota(tmp_path: Path) -> None:
    import asyncio
    import json as py_json
    import httpx
    from backend.teacher_agent.config import ModelEndpointSpec, TeacherAgentConfig
    from backend.teacher_agent.orchestrator import TeacherAgentOrchestrator
    from backend.teacher_agent.seed import seed_demo_stand
    from backend.teacher_agent.tools import TeacherAgentTools

    store = TeacherAgentStore(get_test_pg_url(tmp_path / "cancel_stream"), data_dir=tmp_path)
    try:
        spec = ModelEndpointSpec(
            id="claude-sonnet-5-5",
            name="Claude Sonnet 5.5",
            sub="Anthropic",
            badge="",
            provider="anthropic",
            api_model="claude-sonnet-5-5",
            base_url="https://mock.llm/v1",
            api_key="sk-test",
            tone="amber",
            via_gateway=True,
        )
        cfg = TeacherAgentConfig(
            api_key="sk-test",
            base_url="https://mock.llm/v1",
            model=spec.api_model,
            timeout_sec=10.0,
            stand_now_iso="2026-12-03T10:00:00+00:00",
            tz_name="UTC",
            database_url=store.database_url,
            data_dir=tmp_path,
            presentations_dir=tmp_path / "pres",
            model_specs=(spec,),
            default_model_id="claude-sonnet-5-5",
            gemini_decision_enabled=False,
        )
        seed_demo_stand(store, reset=True, presentations_dir=cfg.presentations_dir, owner_id="u-cancel-a")
        tools = TeacherAgentTools(store, cfg)

        async def _run_cancel_case(*, with_usage_chunk: bool, owner_id: str) -> None:
            streamed_ev = asyncio.Event()
            hold_ev = asyncio.Event()

            class _SlowStream(httpx.AsyncByteStream):
                async def __aiter__(self):
                    yield (
                        "data: "
                        + py_json.dumps({"choices": [{"delta": {"content": "Частичный ответ для учителя " * 4}}]})
                        + "\n\n"
                    ).encode("utf-8")
                    if with_usage_chunk:
                        yield (
                            "data: "
                            + py_json.dumps(
                                {
                                    "usage": {
                                        "prompt_tokens": 1000,
                                        "completion_tokens": 250,
                                        "total_tokens": 1250,
                                    }
                                }
                            )
                            + "\n\n"
                        ).encode("utf-8")
                    streamed_ev.set()
                    await hold_ev.wait()

            def _handler(req: httpx.Request) -> httpx.Response:
                return httpx.Response(
                    200,
                    headers={"content-type": "text/event-stream"},
                    stream=_SlowStream(),
                )

            orch = TeacherAgentOrchestrator(tools, cfg, http_transport=httpx.MockTransport(_handler))
            orch._enable_mock_stream = True
            task = asyncio.create_task(
                orch.handle_message(
                    message="Объясни теорему Пифагора простыми словами",
                    owner_id=owner_id,
                    agent_mode="chat",
                    model_id="claude-sonnet-5-5",
                    on_event=lambda _: None,
                )
            )
            await asyncio.wait_for(streamed_ev.wait(), timeout=3.0)
            await asyncio.sleep(0.02)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

        # 1. Отмена после получения SSE-события usage
        asyncio.run(_run_cancel_case(with_usage_chunk=True, owner_id="u-cancel-a"))
        logs_a = store.list_usage_logs("u-cancel-a", limit=5)
        assert len(logs_a) == 1
        assert logs_a[0]["status"] == "cancelled"
        assert logs_a[0]["errorCode"] == "client_cancelled"
        assert logs_a[0]["inputTokens"] == 1000
        assert logs_a[0]["outputTokens"] == 250
        assert logs_a[0]["totalTokens"] == 1250
        assert logs_a[0]["costRub"] > 0.0
        q_a = store.get_owner_quota_summary("u-cancel-a", sub={"planId": "pro"})
        assert q_a["used5hRub"] == pytest.approx(logs_a[0]["costRub"])

        # 2. Отмена до прихода usage-чанка -> fallback-оценка по символам тоже списывается
        asyncio.run(_run_cancel_case(with_usage_chunk=False, owner_id="u-cancel-b"))
        logs_b = store.list_usage_logs("u-cancel-b", limit=5)
        assert len(logs_b) == 1
        assert logs_b[0]["status"] == "cancelled"
        assert logs_b[0]["errorCode"] == "client_cancelled"
        assert logs_b[0]["totalTokens"] > 0
        assert logs_b[0]["costRub"] > 0.0
    finally:
        store.close()


def test_dsh_error_records_actual_usage(tmp_path: Path) -> None:
    import asyncio
    import httpx
    from backend.teacher_agent.config import ModelEndpointSpec, TeacherAgentConfig
    from backend.teacher_agent.orchestrator import TeacherAgentOrchestrator
    from backend.teacher_agent.seed import seed_demo_stand
    from backend.teacher_agent.tools import TeacherAgentTools

    store = TeacherAgentStore(get_test_pg_url(tmp_path / "dsh_err_usage"), data_dir=tmp_path)
    try:
        spec = ModelEndpointSpec(
            id="claude-sonnet-5-5",
            name="Claude Sonnet 5.5",
            sub="Anthropic",
            badge="",
            provider="anthropic",
            api_model="claude-sonnet-5-5",
            base_url="https://mock.llm/v1",
            api_key="sk-test",
            tone="amber",
            via_gateway=True,
        )
        cfg = TeacherAgentConfig(
            api_key="sk-test",
            base_url="https://mock.llm/v1",
            model=spec.api_model,
            timeout_sec=10.0,
            stand_now_iso="2026-12-03T10:00:00+00:00",
            tz_name="UTC",
            database_url=store.database_url,
            data_dir=tmp_path,
            presentations_dir=tmp_path / "pres",
            model_specs=(spec,),
            default_model_id="claude-sonnet-5-5",
            gemini_decision_enabled=False,
        )
        seed_demo_stand(store, reset=True, presentations_dir=cfg.presentations_dir, owner_id="u-dsh-err")
        tools = TeacherAgentTools(store, cfg)

        class _ErrDshWorker:
            def is_unified_ready(self, cfg_obj: TeacherAgentConfig, model_id: str | None = None) -> bool:
                return True

            def has_persisted_session(self, owner_id: str, session_id: str) -> bool:
                return False

            def list_session_workspace_files(self, owner_id: str, session_id: str) -> list[str]:
                return []

            def cleanup_session(self, owner_id: str, session_id: str) -> None:
                return None

            async def run_agent_turn(self, **kwargs):
                return {
                    "ok": False,
                    "finishReason": "error",
                    "error": "upstream internal error 500",
                    "provider": "anthropic",
                    "canonicalModel": "claude-sonnet-5-5",
                    "durationMs": 240,
                    "usage": {
                        "steps": 2,
                        "inputTokens": 10_000,
                        "cacheReadTokens": 0,
                        "cacheWriteTokens": 0,
                        "outputTokens": 1_000,
                        "totalTokens": 11_000,
                    },
                    "costUsd": 0.03,
                    "costRub": 2.85,
                }

        orch = TeacherAgentOrchestrator(
            tools,
            cfg,
            http_transport=httpx.MockTransport(lambda req: httpx.Response(404)),
            dsh_worker=_ErrDshWorker(),
        )
        res = asyncio.run(
            orch._run_dsh_harness_turn(
                message="Собери отчёт по успеваемости",
                owner_id="u-dsh-err",
                history=[],
                active_draft_id=None,
                selected_course=None,
                attachment_text=None,
                attachment_filename=None,
                request_id="req-dsh-err",
                trace_id="tr-dsh-err",
                agent_mode="work",
                model_id="claude-sonnet-5-5",
                session_id="dsh-err-s1",
            )
        )
        assert res["ok"] is False
        logs = store.list_usage_logs("u-dsh-err", limit=5)
        assert len(logs) == 1
        assert logs[0]["status"] == "error"
        assert logs[0]["errorCode"] == "dsh_error"
        assert logs[0]["steps"] == 2
        assert logs[0]["inputTokens"] == 10_000
        assert logs[0]["outputTokens"] == 1_000
        assert logs[0]["totalTokens"] == 11_000
        assert logs[0]["costRub"] > 0.0

        # Также проверим ветку 429 rate_limited после исчерпания fallback-retry
        class _RateErrDshWorker(_ErrDshWorker):
            async def run_agent_turn(self, **kwargs):
                res_err = await super().run_agent_turn(**kwargs)
                res_err["error"] = "429 upstream rate limit"
                return res_err

        orch_429 = TeacherAgentOrchestrator(
            tools,
            cfg,
            http_transport=httpx.MockTransport(lambda req: httpx.Response(404)),
            dsh_worker=_RateErrDshWorker(),
        )
        res_429 = asyncio.run(
            orch_429._run_dsh_harness_turn(
                message="Собери отчёт по успеваемости",
                owner_id="u-dsh-429",
                history=[],
                active_draft_id=None,
                selected_course=None,
                attachment_text=None,
                attachment_filename=None,
                request_id="req-dsh-429",
                trace_id="tr-dsh-429",
                agent_mode="work",
                model_id="claude-sonnet-5-5",
                session_id="dsh-err-s2",
            )
        )
        assert res_429["ok"] is False
        logs_429 = store.list_usage_logs("u-dsh-429", limit=5)
        assert len(logs_429) >= 1
        assert any(r["status"] == "rate_limited" and r["errorCode"] == "dsh_rate_limited" and r["totalTokens"] == 11_000 for r in logs_429)
    finally:
        store.close()


def test_usage_endpoints_respect_quota_reset_at(tmp_path: Path) -> None:
    secret = "adm-reset-sync-tok"
    hdr = {"X-Admin-Token": secret}
    settings = Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / "usage_reset_sync", seed_demo=False),
        admin_api_token=secret,
        ai=AIConfig(None, None, None, None, None),
        google=GoogleOAuthConfig(None, None),
    )
    app = create_app(settings)
    with TestClient(app) as admin_c, TestClient(app) as user_c:
        assert user_c.post("/api/auth/register", json={"username": "u_rst_sync", "password": "secret123"}).status_code == 200
        uid = int(user_c.get("/api/me").json()["user"]["id"])
        owner_id = f"user-{uid}"
        assert (
            admin_c.post(f"/api/admin/users/{uid}/subscription", headers=hdr, json={"planId": "start"}).status_code
            == 200
        )

        store: TeacherAgentStore = app.state.teacher_agent_store
        store.record_usage_log(
            owner_id=owner_id,
            model="claude-opus-5-5",
            usage={"inputTokens": 100_000, "outputTokens": 0},
            status="ok",
        )

        r_u1 = user_c.get("/api/teacher-agent/usage")
        assert r_u1.status_code == 200
        j_u1 = r_u1.json()
        assert j_u1["dshUsage"]["window5h"]["totalTokens"] == 100_000
        assert j_u1["dshUsage"]["window7d"]["totalTokens"] == 100_000
        assert j_u1["dshUsage"]["total"]["totalTokens"] == 100_000

        r_w1 = user_c.get("/api/teacher-agent/dsh-worker/usage")
        assert r_w1.status_code == 200
        assert r_w1.json()["window5h"]["totalTokens"] == 100_000

        # Админ сбрасывает расход вручную
        r_rst = admin_c.post(f"/api/admin/users/{uid}/ai-quota", headers=hdr, json={"resetUsageNow": True})
        assert r_rst.status_code == 200

        # /usage и /dsh-worker/usage синхронизируются с quota_reset_at по 5ч/7д, оставляя total нетронутым
        r_u2 = user_c.get("/api/teacher-agent/usage")
        assert r_u2.status_code == 200
        j_u2 = r_u2.json()
        assert j_u2["quota"]["remaining5hPct"] == 100
        assert j_u2["dshUsage"]["window5h"]["totalTokens"] == 0
        assert j_u2["dshUsage"]["window7d"]["totalTokens"] == 0
        assert j_u2["dshUsage"]["total"]["totalTokens"] == 100_000

        r_w2 = user_c.get("/api/teacher-agent/dsh-worker/usage")
        assert r_w2.status_code == 200
        j_w2 = r_w2.json()
        assert j_w2["window5h"]["totalTokens"] == 0
        assert j_w2["window7d"]["totalTokens"] == 0
        assert j_w2["total"]["totalTokens"] == 100_000


def test_gemini_asr_tts_usage_logging_and_no_leak(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import base64
    import io
    import json as py_json
    import wave
    import httpx

    monkeypatch.setenv("CONTEST_GIGACHAT_API_KEY", "test-team-key")
    monkeypatch.setenv("GEMINI_API_KEY", "gem-media-key")
    settings = Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / "gemini_media_usage", seed_demo=False),
        env="development",
        dev_demo_mode=True,
    )
    app = create_app(settings)

    pcm_b64 = base64.b64encode(b"\x01\x00\xff\x7f" * 400).decode("ascii")
    wav_buf = io.BytesIO()
    with wave.open(wav_buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x01" * 1600)

    def media_handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "contest.ctai.dev":
            return httpx.Response(503, json={"error": "gigachat media unavailable"})
        if req.url.host == "generativelanguage.googleapis.com":
            if "gemini-3.5-transcribe:generateContent" in req.url.path:
                return httpx.Response(
                    200,
                    json={
                        "candidates": [{"content": {"parts": [{"text": "Открой расписание на пятницу"}]}}],
                        "usageMetadata": {
                            "promptTokenCount": 400,
                            "candidatesTokenCount": 40,
                            "totalTokenCount": 440,
                        },
                    },
                )
            if "gemini-3.8-flash-tts:generateContent" in req.url.path:
                # Ответ без usageMetadata проверяет fallback-оценку токенов
                return httpx.Response(
                    200,
                    json={
                        "candidates": [
                            {
                                "content": {
                                    "parts": [{"inlineData": {"mimeType": "audio/L16;rate=24000", "data": pcm_b64}}]
                                }
                            }
                        ]
                    },
                )
        return httpx.Response(404)

    with TestClient(app) as client:
        assert client.post("/api/auth/register", json={"username": "u_media_g", "password": "secret123"}).status_code == 200
        owner_id = f"user-{int(client.get('/api/me').json()['user']['id'])}"
        app.state.teacher_agent._http_transport = httpx.MockTransport(media_handler)

        r_asr = client.post(
            "/api/teacher-agent/audio/transcriptions",
            files={"file": ("speech.wav", wav_buf.getvalue(), "audio/wav")},
        )
        assert r_asr.status_code == 200
        j_asr = r_asr.json()
        assert j_asr["ok"] is True
        assert j_asr["provider"] == "gemini"
        assert "_usage" not in j_asr

        r_tts = client.post(
            "/api/teacher-agent/audio/speech",
            json={"input": "Добрый день, проверим домашнее задание!", "response_format": "wav"},
        )
        assert r_tts.status_code == 200
        assert r_tts.content[:4] == b"RIFF"

        logs = app.state.teacher_agent_store.list_usage_logs(owner_id, limit=10)
        by_mode = {row["agentMode"]: row for row in logs}
        assert "asr" in by_mode
        assert by_mode["asr"]["provider"] == "gemini"
        assert by_mode["asr"]["model"] == "gemini-3.5-transcribe"
        assert by_mode["asr"]["inputTokens"] == 400
        assert by_mode["asr"]["outputTokens"] == 40
        assert by_mode["asr"]["totalTokens"] == 440
        assert by_mode["asr"]["costRub"] > 0.0

        assert "tts" in by_mode
        assert by_mode["tts"]["provider"] == "gemini"
        assert by_mode["tts"]["model"] == "gemini-3.8-flash-tts"
        assert by_mode["tts"]["totalTokens"] > 0
        assert by_mode["tts"]["costRub"] > 0.0


def test_admin_pricing_settings_discount_percent_limits_and_usd_rate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("NEW_API_BASE_URL", "https://newapi.example/v1")
    monkeypatch.setenv("NEW_API_API_KEY", "sk-test-newapi")
    monkeypatch.setenv("GIGACHAT_API_KEY", "test-giga-key")
    secret = "adm-pricing-tok"
    hdr = {"X-Admin-Token": secret}
    settings = Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / "admin_pricing", seed_demo=False),
        admin_api_token=secret,
        ai=AIConfig(None, None, None, None, None),
        google=GoogleOAuthConfig(None, None),
    )
    app = create_app(settings)
    with TestClient(app) as client, TestClient(app) as c_user:
        assert client.post("/api/admin/pricing-settings", json={"discountPct": 20}).status_code == 401
        assert client.post("/api/admin/pricing-settings", headers=hdr, json={"discountPct": 99}).status_code in (400, 422)
        assert client.post("/api/admin/pricing-settings", headers=hdr, json={"usdRubRate": 5}).status_code in (400, 422)

        # Кастомный рублёвый оверрайд для sonnet-5-5 не должен пересчитываться от usdRubRate
        r_ov = client.post(
            "/api/admin/model-prices/claude-sonnet-5-5",
            headers=hdr,
            json={"inputRub": 250.0, "cacheReadRub": 15.0, "outputRub": 1250.0},
        )
        assert r_ov.status_code == 200

        # Задаём скидку подписки 50% (множитель 2x) и курс 100 ₽/$
        r_set = client.post(
            "/api/admin/pricing-settings",
            headers=hdr,
            json={"discountPct": 50, "usdRubRate": 100},
        )
        assert r_set.status_code == 200
        j_set = r_set.json()
        ps = j_set["pricingSettings"]
        assert ps["discountPct"] == pytest.approx(50.0)
        assert ps["discountMultiplier"] == pytest.approx(2.0)
        assert ps["usdRubRate"] == pytest.approx(100.0)
        assert ps["isCustom"] is True
        assert j_set["items"] == j_set["planLimits"]

        plans_by_id = {it["planId"]: it for it in j_set["planLimits"]}
        assert plans_by_id["start"]["discountedWeeklyNormRub"] == pytest.approx(245.0)
        assert plans_by_id["start"]["limit5hRub"] == pytest.approx(49.0)
        assert plans_by_id["start"]["limit7dRub"] == pytest.approx(245.0)
        assert plans_by_id["pro"]["discountedWeeklyNormRub"] == pytest.approx(995.0)
        assert plans_by_id["pro"]["limit5hRub"] == pytest.approx(199.0)
        assert plans_by_id["pro"]["limit7dRub"] == pytest.approx(995.0)
        assert plans_by_id["ultra"]["limit7dRub"] == pytest.approx(4950.0)

        mp_by_id = {it["modelId"]: it for it in j_set["modelPrices"]}
        assert mp_by_id["claude-opus-5-5"]["inputUsd"] == pytest.approx(4.0)
        assert mp_by_id["claude-opus-5-5"]["inputRub"] == pytest.approx(400.0)
        assert mp_by_id["claude-opus-5-5"]["cacheReadRub"] == pytest.approx(20.0)
        assert mp_by_id["claude-opus-5-5"]["outputRub"] == pytest.approx(2000.0)
        assert mp_by_id["claude-opus-5-5"]["isCustom"] is False
        assert mp_by_id["claude-sonnet-5-5"]["inputRub"] == pytest.approx(250.0)
        assert mp_by_id["claude-sonnet-5-5"]["isCustom"] is True

        # Процентный апдейт тарифа Про: 80% от скидочной нормы (796 ₽) и 25% в 5ч окне (199 ₽)
        r_pro = client.post(
            "/api/admin/plan-limits/pro",
            headers=hdr,
            json={"has5hLimit": True, "weeklyUsagePct": 80, "window5hPct": 25},
        )
        assert r_pro.status_code == 200
        pro_item = r_pro.json()["item"]
        assert pro_item["weeklyUsagePct"] == pytest.approx(80.0)
        assert pro_item["window5hPct"] == pytest.approx(25.0)
        assert pro_item["limit7dRub"] == pytest.approx(796.0)
        assert pro_item["limit5hRub"] == pytest.approx(199.0)

        # Меняем скидку обратно на 0% — процентный тариф Про автоматически пересчитывается от базовой нормы 497.5 ₽ -> 398 / 99.5 ₽
        r_disc0 = client.post(
            "/api/admin/pricing-settings",
            headers=hdr,
            json={"discountPct": 0, "usdRubRate": 100},
        )
        assert r_disc0.status_code == 200
        pro_after = {it["planId"]: it for it in r_disc0.json()["planLimits"]}["pro"]
        assert pro_after["limit7dRub"] == pytest.approx(398.0)
        assert pro_after["limit5hRub"] == pytest.approx(99.5)

        # Конечный пользователь не видит ни одного внутреннего ключа скидок, норм, USD или RUB
        assert c_user.post("/api/auth/register", json={"username": "u_pricing_priv", "password": "secret123"}).status_code == 200
        uid = int(c_user.get("/api/me").json()["user"]["id"])
        assert client.post(f"/api/admin/users/{uid}/subscription", headers=hdr, json={"planId": "pro"}).status_code == 200

        hidden_keys = (
            "discountPct",
            "discountMultiplier",
            "usdRubRate",
            "baseWeeklyNormRub",
            "discountedWeeklyNormRub",
            "weeklyUsagePct",
            "window5hPct",
            "limit5hRub",
            "limit7dRub",
            "limit5hUsd",
            "limit7dUsd",
            "used5hUsd",
            "used7dUsd",
            "remaining5hUsd",
            "remaining7dUsd",
            "used5hRub",
            "used7dRub",
        )
        r_u_usage = c_user.get("/api/teacher-agent/usage")
        assert r_u_usage.status_code == 200
        for hk in hidden_keys:
            assert hk not in r_u_usage.json()["quota"]

        r_u_state = c_user.get("/api/teacher-agent/state")
        assert r_u_state.status_code == 200
        for hk in hidden_keys:
            assert hk not in r_u_state.json()["subscription"]["quota"]
        for p_pub in r_u_state.json()["subscriptionPlans"]:
            for hk in hidden_keys:
                assert hk not in p_pub

        r_u_sub = c_user.get("/api/teacher-agent/subscription")
        assert r_u_sub.status_code == 200
        for hk in hidden_keys:
            assert hk not in r_u_sub.json()["quota"]
        for p_pub in r_u_sub.json()["plans"]:
            for hk in hidden_keys:
                assert hk not in p_pub

        # Сброс pricing-settings возвращает скидку 0% и курс 95 ₽/$
        r_rst = client.post("/api/admin/pricing-settings/reset", headers=hdr)
        assert r_rst.status_code == 200
        j_rst = r_rst.json()
        assert j_rst["pricingSettings"]["discountPct"] == pytest.approx(0.0)
        assert j_rst["pricingSettings"]["discountMultiplier"] == pytest.approx(1.0)
        assert j_rst["pricingSettings"]["usdRubRate"] == pytest.approx(95.0)
        assert j_rst["pricingSettings"]["isCustom"] is False
        opus_rst = {it["modelId"]: it for it in j_rst["modelPrices"]}["claude-opus-5-5"]
        assert opus_rst["inputRub"] == pytest.approx(380.0)
        assert opus_rst["cacheReadRub"] == pytest.approx(19.0)
        assert opus_rst["outputRub"] == pytest.approx(1900.0)


def test_cbr_xml_json_parsing_and_refresh_endpoint_and_usd_model_prices(tmp_path: Path) -> None:
    from backend.teacher_agent.cbr_rates import parse_cbr_json_usd, parse_cbr_xml_usd, should_auto_refresh_cbr

    sample_xml = (
        '<?xml version="1.0" encoding="windows-1251"?>'
        '<ValCurs Date="03.12.2026" name="Foreign Currency Market">'
        '<Valute ID="R01235"><NumCode>840</NumCode><CharCode>USD</CharCode>'
        '<Nominal>1</Nominal><Name>Доллар США</Name>'
        '<Value>83,0426</Value><VunitRate>83,0426</VunitRate></Valute>'
        '</ValCurs>'
    ).encode("windows-1251")
    parsed_xml = parse_cbr_xml_usd(sample_xml)
    assert parsed_xml["rate"] == pytest.approx(83.0426)
    assert parsed_xml["date"] == "03.12.2026"
    assert parsed_xml["source"] == "cbr"

    parsed_json = parse_cbr_json_usd(
        {
            "Date": "2026-12-03T11:30:00+03:00",
            "Valute": {"USD": {"Nominal": 1, "Value": 84.125}},
        }
    )
    assert parsed_json["rate"] == pytest.approx(84.125)
    assert parsed_json["date"] == "03.12.2026"
    assert should_auto_refresh_cbr(None) is True

    secret = "adm-cbr-tok"
    hdr = {"X-Admin-Token": secret}
    settings = Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / "admin_cbr", seed_demo=False),
        admin_api_token=secret,
        ai=AIConfig(None, None, None, None, None),
        google=GoogleOAuthConfig(None, None),
    )
    app = create_app(settings)
    with TestClient(app) as client, TestClient(app) as c_user:
        mock_state = {"rate": 83.0426, "date": "03.12.2026"}

        async def fake_cbr_fetcher(**kwargs: Any) -> dict[str, Any]:
            return {
                "rate": mock_state["rate"],
                "date": mock_state["date"],
                "fetchedAt": datetime.now(timezone.utc).isoformat(),
                "source": "cbr",
            }

        app.state.cbr_rate_fetcher = fake_cbr_fetcher

        # 1. Принудительное обновление официального курса ЦБ РФ
        r_ref = client.post("/api/admin/pricing-settings/refresh-cbr", headers=hdr, json={"switchToCbr": True})
        assert r_ref.status_code == 200
        j_ref = r_ref.json()
        assert j_ref["refreshed"] is True
        ps = j_ref["pricingSettings"]
        assert ps["rateMode"] == "cbr"
        assert ps["rateSource"] == "cbr"
        assert ps["cbrUsdRubRate"] == pytest.approx(83.0426)
        assert ps["cbrRateDate"] == "03.12.2026"
        assert ps["usdRubRate"] == pytest.approx(83.0426)
        assert ps["isCustom"] is False

        # Некастомный Claude Opus 5.5 ($4 / $0.2 / $20) конвертируется по курсу 83.0426 ₽/$ с точностью 4 знака
        mp_cbr = {it["modelId"]: it for it in j_ref["modelPrices"]}
        assert mp_cbr["claude-opus-5-5"]["inputRub"] == pytest.approx(round(4.0 * 83.0426, 4))
        assert mp_cbr["claude-opus-5-5"]["cacheReadRub"] == pytest.approx(round(0.2 * 83.0426, 4))
        assert mp_cbr["claude-opus-5-5"]["outputRub"] == pytest.approx(round(20.0 * 83.0426, 4))
        assert mp_cbr["claude-opus-5-5"]["inputUsd"] == pytest.approx(4.0)

        # 2. Сохраняем кастомный прайс claude-opus-5-5 в долларах ($5 / $0.25 / $25)
        r_mp = client.post(
            "/api/admin/model-prices/claude-opus-5-5",
            headers=hdr,
            json={"inputUsd": 5.0, "cacheReadUsd": 0.25, "outputUsd": 25.0},
        )
        assert r_mp.status_code == 200
        opus_usd = r_mp.json()["item"]
        assert opus_usd["priceCurrency"] == "usd"
        assert opus_usd["inputUsd"] == pytest.approx(5.0)
        assert opus_usd["inputRub"] == pytest.approx(round(5.0 * 83.0426, 4))
        assert opus_usd["isCustom"] is True

        # 3. При смене курса ЦБ до 90.0 ₽/$ USD-модель автоматически пересчитывается внутренним конвертатором
        mock_state["rate"] = 90.0
        mock_state["date"] = "04.12.2026"
        r_ref2 = client.post("/api/admin/pricing-settings/refresh-cbr", headers=hdr)
        assert r_ref2.status_code == 200
        mp_cbr2 = {it["modelId"]: it for it in r_ref2.json()["modelPrices"]}
        assert mp_cbr2["claude-opus-5-5"]["inputUsd"] == pytest.approx(5.0)
        assert mp_cbr2["claude-opus-5-5"]["inputRub"] == pytest.approx(450.0)
        assert mp_cbr2["claude-opus-5-5"]["cacheReadRub"] == pytest.approx(22.5)
        assert mp_cbr2["claude-opus-5-5"]["outputRub"] == pytest.approx(2250.0)

        # 4. Переключение на ручной курс 100.0 ₽/$ и обратно на ЦБ РФ (кэш ЦБ сохраняется)
        r_man = client.post(
            "/api/admin/pricing-settings",
            headers=hdr,
            json={"discountPct": 20, "rateMode": "manual", "usdRubRate": 100.0},
        )
        assert r_man.status_code == 200
        ps_man = r_man.json()["pricingSettings"]
        assert ps_man["rateMode"] == "manual"
        assert ps_man["rateSource"] == "manual"
        assert ps_man["usdRubRate"] == pytest.approx(100.0)
        assert ps_man["cbrUsdRubRate"] == pytest.approx(90.0)
        assert ps_man["isCustom"] is True
        mp_man = {it["modelId"]: it for it in r_man.json()["modelPrices"]}
        assert mp_man["claude-opus-5-5"]["inputRub"] == pytest.approx(500.0)

        r_back = client.post(
            "/api/admin/pricing-settings",
            headers=hdr,
            json={"discountPct": 20, "rateMode": "cbr"},
        )
        assert r_back.status_code == 200
        ps_back = r_back.json()["pricingSettings"]
        assert ps_back["rateMode"] == "cbr"
        assert ps_back["rateSource"] == "cbr"
        assert ps_back["usdRubRate"] == pytest.approx(90.0)
        assert ps_back["isCustom"] is True  # скидка 20% остаётся активной

        # 4b. Дробная скидка до 4 знаков (78.231%) и сохранение без сброса при refresh-cbr(switchToCbr=False)
        r_frac = client.post(
            "/api/admin/pricing-settings",
            headers=hdr,
            json={"discountPct": 78.231, "rateMode": "cbr"},
        )
        assert r_frac.status_code == 200
        ps_frac = r_frac.json()["pricingSettings"]
        assert ps_frac["discountPct"] == pytest.approx(78.231)
        assert ps_frac["discountMultiplier"] == pytest.approx(round(1.0 / (1.0 - 0.78231), 4))
        start_frac = {it["planId"]: it for it in r_frac.json()["planLimits"]}["start"]
        assert start_frac["discountPct"] == pytest.approx(78.231)

        r_ref_keep = client.post(
            "/api/admin/pricing-settings/refresh-cbr",
            headers=hdr,
            json={"switchToCbr": False},
        )
        assert r_ref_keep.status_code == 200
        assert r_ref_keep.json()["pricingSettings"]["discountPct"] == pytest.approx(78.231)

        # Возвращаем 20% для проверки кастомной 100% базы далее
        assert (
            client.post(
                "/api/admin/pricing-settings",
                headers=hdr,
                json={"discountPct": 20, "rateMode": "cbr"},
            ).status_code
            == 200
        )

        # 5. Кастомная 100% недельная база (₽/нед) на тарифе Start + автопересчёт от скидки и сброс
        r_base = client.post(
            "/api/admin/plan-limits/start",
            headers=hdr,
            json={"has5hLimit": True, "baseWeeklyNormRub": 200.0, "weeklyUsagePct": 80, "window5hPct": 25},
        )
        assert r_base.status_code == 200
        start_cfg = {it["planId"]: it for it in r_base.json()["items"]}["start"]
        assert start_cfg["baseWeeklyNormRub"] == pytest.approx(200.0)
        assert start_cfg["defaultBaseWeeklyNormRub"] == pytest.approx(122.5)
        assert start_cfg["discountedWeeklyNormRub"] == pytest.approx(250.0)  # скидка 20% -> ×1.25
        assert start_cfg["limit7dRub"] == pytest.approx(200.0)  # 80% от 250 ₽
        assert start_cfg["limit5hRub"] == pytest.approx(50.0)   # 25% от 200 ₽

        # При смене скидки на 0% лимит пересчитывается от кастомной базы 200 ₽/нед -> 160 ₽ / 40 ₽
        r_d0 = client.post(
            "/api/admin/pricing-settings",
            headers=hdr,
            json={"discountPct": 0, "rateMode": "cbr"},
        )
        assert r_d0.status_code == 200
        start_d0 = {it["planId"]: it for it in r_d0.json()["planLimits"]}["start"]
        assert start_d0["baseWeeklyNormRub"] == pytest.approx(200.0)
        assert start_d0["discountedWeeklyNormRub"] == pytest.approx(200.0)
        assert start_d0["limit7dRub"] == pytest.approx(160.0)
        assert start_d0["limit5hRub"] == pytest.approx(40.0)

        # Сброс тарифа Start возвращает дефолтную базу 122.5 ₽/нед (490 / 4)
        r_rst = client.post("/api/admin/plan-limits/reset", headers=hdr, json={"planId": "start"})
        assert r_rst.status_code == 200
        start_rst = {it["planId"]: it for it in r_rst.json()["items"]}["start"]
        assert start_rst["baseWeeklyNormRub"] == pytest.approx(122.5)
        assert start_rst["defaultBaseWeeklyNormRub"] == pytest.approx(122.5)
        assert start_rst["isCustom"] is False

        # 6. Приватность: поля ЦБ, режима курса и базовых норм полностью скрыты от обычных пользователей
        assert c_user.post("/api/auth/register", json={"username": "u_cbr_priv", "password": "secret123"}).status_code == 200
        uid = int(c_user.get("/api/me").json()["user"]["id"])
        assert client.post(f"/api/admin/users/{uid}/subscription", headers=hdr, json={"planId": "pro"}).status_code == 200
        secret_cbr_keys = (
            "rateMode",
            "rateSource",
            "cbrUsdRubRate",
            "cbrRateDate",
            "cbrFetchedAt",
            "manualUsdRubRate",
            "baseWeeklyNormRub",
            "defaultBaseWeeklyNormRub",
            "discountedWeeklyNormRub",
        )
        for url in ("/api/teacher-agent/usage", "/api/teacher-agent/state", "/api/teacher-agent/subscription"):
            body = c_user.get(url).json()
            q = body["quota"] if "quota" in body else body["subscription"]["quota"]
            for sk in secret_cbr_keys:
                assert sk not in q
            plans_list = body.get("subscriptionPlans") or body.get("plans") or []
            for p_pub in plans_list:
                for sk in secret_cbr_keys:
                    assert sk not in p_pub


def test_usage_analytics_sync_with_live_converter_rate_and_legacy_migration(tmp_path: Path) -> None:
    # 1. Единая точность округления до 4 знаков для дефолтных USD-моделей при динамическом курсе
    in_r, cr_r, out_r = get_model_price_rub("deepseek-flash", usd_rub_rate=83.0426)
    assert in_r == pytest.approx(round(0.225 * 83.0426, 4))
    assert cr_r == pytest.approx(round(0.0045 * 83.0426, 4))
    assert out_r == pytest.approx(round(0.9 * 83.0426, 4))

    # 2. Защита миграции: NOT NULL на usd_rub_rate снимается и явный rate_mode='cbr' не перебивается старым 95.0
    pg_url = get_test_pg_url(tmp_path / "legacy_ps", seed_demo=False)
    st = TeacherAgentStore(pg_url, data_dir=tmp_path / "st_data")
    try:
        with st.transaction() as conn:
            conn.execute(
                """
                INSERT INTO ta_pricing_settings (
                    id, discount_pct, usd_rub_rate, rate_mode, cbr_usd_rub_rate,
                    cbr_rate_date, cbr_fetched_at, updated_by, updated_at
                ) VALUES ('default', 0.0, 95.0, 'cbr', NULL, '', '', 'legacy', %s)
                ON CONFLICT (id) DO UPDATE SET
                    usd_rub_rate = EXCLUDED.usd_rub_rate,
                    rate_mode = 'cbr',
                    cbr_usd_rub_rate = NULL
                """,
                (datetime.now(timezone.utc).isoformat(),),
            )
            conn.execute("ALTER TABLE ta_pricing_settings ALTER COLUMN usd_rub_rate SET NOT NULL")
        st._init_schema()
        with st.connection() as conn:
            col_meta = conn.execute(
                """
                SELECT is_nullable
                FROM information_schema.columns
                WHERE table_schema = %s AND table_name = 'ta_pricing_settings' AND column_name = 'usd_rub_rate'
                """,
                (st.schema,),
            ).fetchone()
        assert col_meta is not None and str(col_meta["is_nullable"]).upper() == "YES"
        ps_mig = st.get_pricing_settings()
        assert ps_mig["rateMode"] == "cbr"
        assert ps_mig["manualUsdRubRate"] is None
        ps_after_cbr = st.save_cbr_usd_rate(rate=84.5, rate_date="04.12.2026", switch_to_cbr=False)
        assert ps_after_cbr["rateMode"] == "cbr"
        assert ps_after_cbr["usdRubRate"] == pytest.approx(84.5)
    finally:
        st.close()

    # 3. Живой курс конвертатора синхронизирован между record_usage_log, AI Analytics и квотами
    secret = "adm-sync-tok"
    hdr = {"X-Admin-Token": secret}
    settings = Settings(
        data_dir=tmp_path / "app_data",
        database_url=get_test_pg_url(tmp_path / "app_sync", seed_demo=False),
        admin_api_token=secret,
        ai=AIConfig(None, None, None, None, None),
        google=GoogleOAuthConfig(None, None),
    )
    app = create_app(settings)
    with TestClient(app) as client:
        async def fake_cbr_fetcher(**kwargs: object) -> dict[str, object]:
            return {
                "rate": 83.0426,
                "date": "03.12.2026",
                "fetchedAt": datetime.now(timezone.utc).isoformat(),
                "source": "cbr",
            }

        app.state.cbr_rate_fetcher = fake_cbr_fetcher
        assert (
            client.post(
                "/api/admin/pricing-settings",
                headers=hdr,
                json={"discountPct": 0, "rateMode": "manual", "usdRubRate": 85.0},
            ).status_code
            == 200
        )
        ta_store = app.state.teacher_agent_store
        rec_small = ta_store.record_usage_log(
            owner_id="user-10",
            model="deepseek-flash",
            usage={"steps": 1, "inputTokens": 400, "outputTokens": 90, "totalTokens": 490},
            cost_usd=0.000171,
            cost_rub=0.0162,  # имитация расчёта dsh_worker по 95 ₽/$
        )
        assert rec_small["costRub"] == pytest.approx(round(0.000171 * 85.0, 4))

        rec = ta_store.record_usage_log(
            owner_id="user-9",
            model="claude-sonnet-5-5",
            usage={"steps": 1, "inputTokens": 100_000, "outputTokens": 50_000, "totalTokens": 150_000},
            cost_usd=0.7,
            cost_rub=66.5,  # имитация расчёта dsh_worker по 95 ₽/$
        )
        assert rec["costRub"] == pytest.approx(59.5)

        # Смена курса на 80.0 ₽/$ сразу выравнивает аналитику и списание в квоте
        assert (
            client.post(
                "/api/admin/pricing-settings",
                headers=hdr,
                json={"discountPct": 0, "rateMode": "manual", "usdRubRate": 80.0},
            ).status_code
            == 200
        )
        r_an = client.get("/api/admin/ai-analytics?window=7d&model=claude-sonnet-5-5", headers=hdr)
        assert r_an.status_code == 200
        an = r_an.json()
        expected_80 = round(0.7 * 80.0, 2)  # 56.0 ₽ вместо устаревших 66.5 ₽ (95 ₽/$)
        assert an["summary"]["totalCostRub"] == pytest.approx(expected_80)
        assert an["userAnalytics"][0]["costRub"] == pytest.approx(expected_80)
        assert an["userAnalytics"][0]["quota"]["used7dRub"] == pytest.approx(expected_80)
        q_sum = ta_store.get_owner_quota_summary("user-9")
        assert q_sum["used7dRub"] == pytest.approx(expected_80)

