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
from backend.teacher_agent.dsh_events import estimate_usage_cost, get_model_price_rub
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
    assert SUBSCRIPTION_PLANS["start"]["has5hLimit"] is True
    assert SUBSCRIPTION_PLANS["start"]["limit5hRub"] == pytest.approx(80.0)
    assert SUBSCRIPTION_PLANS["start"]["limit7dRub"] == pytest.approx(460.0)
    assert SUBSCRIPTION_PLANS["pro"]["has5hLimit"] is True
    assert SUBSCRIPTION_PLANS["pro"]["limit5hRub"] == pytest.approx(400.0)
    assert SUBSCRIPTION_PLANS["pro"]["limit7dRub"] == pytest.approx(2300.0)
    assert SUBSCRIPTION_PLANS["pro"]["limit5hRub"] == pytest.approx(SUBSCRIPTION_PLANS["start"]["limit5hRub"] * 5)
    assert SUBSCRIPTION_PLANS["pro"]["limit7dRub"] == pytest.approx(SUBSCRIPTION_PLANS["start"]["limit7dRub"] * 5)
    assert SUBSCRIPTION_PLANS["ultra"]["has5hLimit"] is False
    assert SUBSCRIPTION_PLANS["ultra"]["limit5hRub"] == pytest.approx(0.0)
    assert SUBSCRIPTION_PLANS["ultra"]["limit7dRub"] == pytest.approx(11500.0)
    assert SUBSCRIPTION_PLANS["ultra"]["limit7dRub"] == pytest.approx(SUBSCRIPTION_PLANS["pro"]["limit7dRub"] * 5)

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
    # На Claude Opus 5.5 (380 / 19 / 1900 ₽ за 1M):
    # 100k*380 + 50k*380 + 1M*19 + 20k*1900 = (38 + 19 + 19 + 38) = 114.0 ₽
    usage_opus = {
        "model": "claude-opus-5-5",
        "inputTokens": 100_000,
        "cacheWriteTokens": 50_000,
        "cacheReadTokens": 1_000_000,
        "outputTokens": 20_000,
        "totalTokens": 1_170_000,
    }
    spent, raw = spent_rub_from_usage(usage_opus)
    assert spent == pytest.approx(114.0)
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

    # Для Старт (80 ₽ / 5ч, 460 ₽ / 7д): 20 ₽ дают ровно 75% остатка
    q = build_quota_summary("start", {"costRub": 20.0, "inputTokens": 50_000}, {"costRub": 20.0, "inputTokens": 50_000})
    assert q["used5hRub"] == pytest.approx(20.0)
    assert q["used5hTokens"] == 50_000
    assert q["remaining5hPct"] == 75
    assert q["exceeded"] is False

    # Порог 99.75%: remaining не округляется до 0 и не блокирует раньше достижения 80 ₽
    q_near = build_quota_summary("start", {"costRub": 79.8}, {"costRub": 79.8})
    assert q_near["remaining5hPct"] == 1
    assert q_near["exceeded"] is False

    # Достижение 80 ₽ блокирует 5ч квоту
    q_over = build_quota_summary("start", {"costRub": 80.0}, {"costRub": 80.0})
    assert q_over["remaining5hPct"] == 0
    assert q_over["exceeded"] is True
    assert q_over["exceededWindow"] == "5h"

    # Для Максимум has5hLimit=False -> 5ч окно не блокируется
    q_ultra = build_quota_summary("ultra", {"costRub": 5000.0}, {"costRub": 5000.0})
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
    assert safe_start["limit5hRub"] == pytest.approx(80.0)
    assert safe_start["limit7dRub"] == pytest.approx(460.0)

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
        assert initial[1]["limit5hRub"] == pytest.approx(80.0)
        assert initial[2]["limit7dRub"] == pytest.approx(2300.0)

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

        # Runtime enforcement 429 на Start (80 ₽ / 5ч) при вызове claude-sonnet-5-5 (190 / 9.5 / 950):
        # 260k*190 + 1M*9.5 + 30k*950 = 49.4 + 9.5 + 28.5 = 87.4 ₽ > 80 ₽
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
        assert "modelPrices" in body and len(body["modelPrices"]) == 16

        # ai-analytics также включает planLimits и modelPrices
        r_ai = client.get("/api/admin/ai-analytics", headers=hdr)
        assert r_ai.status_code == 200
        assert [it["planId"] for it in r_ai.json()["planLimits"]] == ["free", "start", "pro", "ultra"]
        assert len(r_ai.json()["modelPrices"]) == 16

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

        # Сброс pro к дефолтному 400 ₽ -> 500 ₽ >= 400 ₽, поэтому остаток сразу 0% (exceeded=True)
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
        {"model": "claude-opus-5-5", "inputTokens": 100_000, "oldestCreatedAt": oldest_5h},
        {"model": "claude-opus-5-5", "inputTokens": 100_000, "oldestCreatedAt": oldest_7d},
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
    assert len(MODEL_PRICE_CATALOG) == 16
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

    # На тарифе Про (400 ₽ / 5ч, 2300 ₽ / 7д):
    # - 100K output на Opus 5.5 (1900 ₽/1M) = 190 ₽ -> остаток 52%
    q_opus_out = build_quota_summary("pro", {"byModel": [{"model": "claude-opus-5-5", "outputTokens": 100_000}]}, None)
    assert q_opus_out["used5hRub"] == pytest.approx(190.0)
    assert q_opus_out["remaining5hPct"] == 52

    # - 100K output на Fable 5.2 (3800 ₽/1M) = 380 ₽ (5% остатка), 200K = 760 ₽ (0%, exceeded)
    q_fable_100 = build_quota_summary("pro", {"byModel": [{"model": "claude-fable-5-2", "outputTokens": 100_000}]}, None)
    assert q_fable_100["used5hRub"] == pytest.approx(380.0)
    assert q_fable_100["remaining5hPct"] == 5
    q_fable_200 = build_quota_summary("pro", {"byModel": [{"model": "claude-fable-5-2", "outputTokens": 200_000}]}, None)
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
        assert len(items) == 16
        assert items[0]["modelId"] == "gigachat3" and items[0]["inputRub"] == pytest.approx(0.0)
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

        # Регистрируем пользователя с тарифом Про (400 ₽ / 5ч) и записываем 200K input Fable 5.2 (= 200 ₽ -> 50%)
        assert c_user.post("/api/auth/register", json={"username": "mp_u1", "password": "secret123"}).status_code == 200
        uid = c_user.get("/api/me").json()["user"]["id"]
        owner_id = f"user-{uid}"
        assert client.post(f"/api/admin/users/{uid}/subscription", headers=hdr, json={"planId": "pro"}).status_code == 200

        store: TeacherAgentStore = app.state.teacher_agent_store
        store.record_usage_log(
            owner_id=owner_id,
            model="claude-fable-5-2",
            usage={"inputTokens": 200_000, "outputTokens": 0},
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

        # В /api/admin/ai-analytics расход и маржа этого пользователя сходятся 1-в-1 (200 ₽)
        r_ai1 = client.get("/api/admin/ai-analytics?window=24h", headers=hdr)
        assert r_ai1.status_code == 200
        mp_ai = {it["modelId"]: it for it in r_ai1.json()["modelPrices"]}
        assert mp_ai["claude-fable-5-2"]["inputRub"] == pytest.approx(1000.0)
        u_row1 = next(u for u in r_ai1.json()["userAnalytics"] if u["ownerId"] == owner_id)
        assert u_row1["costRub"] == pytest.approx(200.0)
        assert u_row1["marginRub"] == pytest.approx(1790.0)

        # Админ поднимает цену входа Fable 5.2 до 2000 ₽/1M -> 200K = 400 ₽ (0% квоты и costRub=400 ₽)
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
        assert u_row2["costRub"] == pytest.approx(400.0)
        assert u_row2["marginRub"] == pytest.approx(1590.0)

        # Сброс прайса claude-fable-5-2 возвращает 760 ₽/1M -> 200K = 152 ₽ (остаток 62%, exceeded=False)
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
        assert u_row3["costRub"] == pytest.approx(152.0)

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
        assert u_q_row["quota"]["used5hRub"] == pytest.approx(152.0)
        assert u_q_row["quota"]["limit5hRub"] == pytest.approx(400.0)
        assert u_q_row["quota"]["remaining5hPct"] == 62
        assert u_q_row["quota"]["used7dRub"] == pytest.approx(152.0)
        assert u_q_row["quota"]["limit7dRub"] == pytest.approx(2300.0)
        assert u_q_row["quota"]["remaining7dPct"] == 93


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
