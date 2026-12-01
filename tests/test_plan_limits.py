"""Тесты токен-лимитов подписок, учёта кэша промптов, PostgreSQL и Admin API."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest

from backend.api.ta_common import _assert_model_subscription_allowed, _is_payments_configured
from backend.config import AIConfig, GoogleOAuthConfig, PaymentsConfig, Settings
from backend.main import create_app
from backend.teacher_agent import TeacherAgentStore
from backend.teacher_agent.subscriptions import (
    ALL_PLAN_ORDER,
    SUBSCRIPTION_PLANS,
    build_quota_summary,
    effective_tokens_from_usage,
    get_plan,
    is_model_unlocked,
    list_plan_limits_config,
)
from tests.pg_test_utils import get_test_pg_url


def test_default_plan_token_limits_and_copy_invariants() -> None:
    assert ALL_PLAN_ORDER == ("free", "start", "pro", "ultra")
    assert SUBSCRIPTION_PLANS["free"]["has5hLimit"] is False
    assert SUBSCRIPTION_PLANS["free"]["limit5hTokens"] == 0
    assert SUBSCRIPTION_PLANS["free"]["limit7dTokens"] == 0
    assert SUBSCRIPTION_PLANS["start"]["limit5hTokens"] == 800_000
    assert SUBSCRIPTION_PLANS["start"]["limit7dTokens"] == 3_000_000
    assert SUBSCRIPTION_PLANS["start"]["limit5hRub"] == pytest.approx(0.0)
    assert SUBSCRIPTION_PLANS["start"]["limit7dRub"] == pytest.approx(0.0)
    assert SUBSCRIPTION_PLANS["pro"]["limit5hTokens"] == 4_000_000
    assert SUBSCRIPTION_PLANS["pro"]["limit7dTokens"] == 14_000_000
    assert SUBSCRIPTION_PLANS["pro"]["limit5hRub"] == pytest.approx(0.0)
    assert SUBSCRIPTION_PLANS["pro"]["limit7dRub"] == pytest.approx(0.0)
    assert SUBSCRIPTION_PLANS["ultra"]["has5hLimit"] is False
    assert SUBSCRIPTION_PLANS["ultra"]["limit5hTokens"] == 0
    assert SUBSCRIPTION_PLANS["ultra"]["limit7dTokens"] == 70_000_000
    assert SUBSCRIPTION_PLANS["ultra"]["limit7dRub"] == pytest.approx(0.0)

    # На бесплатном тарифе открыт только GigaChat 3
    assert is_model_unlocked("gigachat3", "free") is True
    assert is_model_unlocked("ai-sage/gigachat3-10b-a1.8b", "free") is True
    assert is_model_unlocked("deepseek-harness", "free") is False
    assert is_model_unlocked("claude-sonnet-5-5", "free") is False
    assert is_model_unlocked("some-new-paid-model", "free") is False
    assert is_model_unlocked("deepseek-harness", "start") is True

    for plan in SUBSCRIPTION_PLANS.values():
        assert plan["cacheReadWeight"] == pytest.approx(0.10)
        haystack = " ".join(
            [str(plan.get("tagline") or ""), str(plan.get("limitsHighlight") or ""), *plan.get("features", ())]
        ).lower()
        assert "без vpn" not in haystack
        assert "chatgpt" not in haystack
        assert "оригинальной подписк" not in haystack


def test_effective_tokens_and_dual_cap_quota_summary() -> None:
    usage = {
        "inputTokens": 100_000,
        "cacheWriteTokens": 50_000,
        "cacheReadTokens": 1_000_000,
        "outputTokens": 20_000,
        "totalTokens": 1_170_000,
        "costRub": 16.0,
    }
    # 100k + 50k + round(1M * 0.10) + 20k = 270_000
    eff, raw = effective_tokens_from_usage(usage, cache_read_weight=0.10)
    assert eff == 270_000
    assert raw == 1_170_000

    eff_full, _ = effective_tokens_from_usage(usage, cache_read_weight=1.0)
    assert eff_full == 1_170_000

    # Fallback на totalTokens при отсутствии разбивки
    eff_legacy, raw_legacy = effective_tokens_from_usage({"totalTokens": 42_000}, cache_read_weight=0.10)
    assert (eff_legacy, raw_legacy) == (42_000, 42_000)

    # Бесплатный тариф (GigaChat 3): лимиты по умолчанию 0 -> безлимит
    q_free = build_quota_summary("free", usage, usage)
    assert q_free["has5hLimit"] is False
    assert q_free["remaining5hPct"] == 100
    assert q_free["remaining7dPct"] == 100
    assert q_free["exceeded"] is False

    # Для Старт (0.8M / 5ч, без ₽-лимита): 270k из 800k дают 66% остатка
    q = build_quota_summary("start", usage, usage)
    assert q["used5hTokens"] == 270_000
    assert q["raw5hTokens"] == 1_170_000
    assert q["remaining5hTokensPct"] == 66
    assert q["remaining5hRubPct"] is None
    assert q["remaining5hPct"] == 66
    assert q["exceeded"] is False

    # Порог 99.9%: remaining не округляется до 0 и не блокирует раньше достижения лимита
    near_full = {"inputTokens": 799_500, "costRub": 1.0}
    q_near = build_quota_summary("start", near_full, near_full)
    assert q_near["remaining5hPct"] == 1
    assert q_near["exceeded"] is False

    # Большой costRub НЕ должен блокировать, так как рублёвая себестоимость отключена
    high_rub = {"inputTokens": 10_000, "costRub": 9999.0}
    q_rub = build_quota_summary("start", high_rub, high_rub)
    assert q_rub["remaining5hRubPct"] is None
    assert q_rub["exceeded"] is False

    # Превышение по токенам корректно блокирует квоту 5h
    over_tok = {"inputTokens": 800_000, "costRub": 0.0}
    q_over = build_quota_summary("start", over_tok, over_tok)
    assert q_over["remaining5hTokensPct"] == 0
    assert q_over["remaining5hPct"] == 0
    assert q_over["exceeded"] is True
    assert q_over["exceededWindow"] == "5h"

    # Для Максимум has5hLimit=False -> 5ч окно не блокируется
    q_ultra = build_quota_summary("ultra", {"inputTokens": 9_000_000, "costRub": 500.0}, {"inputTokens": 9_000_000, "costRub": 500.0})
    assert q_ultra["has5hLimit"] is False
    assert q_ultra["remaining5hPct"] == 100
    assert q_ultra["exceeded"] is False


def test_store_plan_limits_persistence_and_enforcement(tmp_path: Path) -> None:
    store = TeacherAgentStore(get_test_pg_url(tmp_path / "ta_limits"), data_dir=tmp_path)
    try:
        initial = store.list_plan_limits()
        assert [it["planId"] for it in initial] == ["free", "start", "pro", "ultra"]
        assert all(it["isCustom"] is False for it in initial)

        updated = store.upsert_plan_limit(
            "pro",
            has_5h_limit=True,
            limit_5h_tokens=4_000_000,
            limit_7d_tokens=15_000_000,
            limit_5h_rub=220.0,
            limit_7d_rub=650.0,
            cache_read_weight=0.05,
            updated_by="+79990001122",
        )
        assert updated["planId"] == "pro"
        assert updated["isCustom"] is True
        assert updated["limit5hTokens"] == 4_000_000
        assert updated["limit7dTokens"] == 15_000_000
        assert updated["limit5hRub"] == pytest.approx(0.0)
        assert updated["limit7dRub"] == pytest.approx(0.0)
        assert updated["cacheReadWeight"] == pytest.approx(0.10)
        assert updated["updatedBy"] == "+79990001122"

        overrides = store.get_plan_limits_overrides()
        assert "pro" in overrides
        plan_pro = get_plan("pro", overrides=overrides)
        assert plan_pro["limit5hTokens"] == 4_000_000
        assert plan_pro["cacheReadWeight"] == pytest.approx(0.10)

        # Проверяем runtime enforcement 429 quota_exceeded на реальной записи лога
        owner_id = "user-501"
        store.set_subscription(owner_id, "start", price_rub=490, provider="admin", duration_days=30)
        store.record_usage_log(
            owner_id=owner_id,
            model="claude-sonnet-5-5",
            usage={
                "inputTokens": 710_000,
                "cacheReadTokens": 1_000_000,  # +100k eff -> итого 820k > 800k
                "cacheWriteTokens": 0,
                "outputTokens": 10_000,
            },
            cost_rub=12.0,
        )
        cfg_enforced = SimpleNamespace(enforce_subscriptions=True)
        with pytest.raises(HTTPException) as exc_info:
            _assert_model_subscription_allowed(store, cfg_enforced, owner_id, "claude-sonnet-5-5")
        assert exc_info.value.status_code == 429
        detail = exc_info.value.detail
        assert detail["code"] == "quota_exceeded"
        assert detail["window"] == "5h"
        assert detail["quota"]["used5hTokens"] == 820_000

        # Если админ повысит лимит для start — следующий запрос проходит
        store.upsert_plan_limit("start", limit_5h_tokens=1_000_000, limit_7d_tokens=5_000_000)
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

        # ai-analytics также включает planLimits
        r_ai = client.get("/api/admin/ai-analytics", headers=hdr)
        assert r_ai.status_code == 200
        assert [it["planId"] for it in r_ai.json()["planLimits"]] == ["free", "start", "pro", "ultra"]

        # Неизвестный тариф -> 400
        assert (
            client.post("/api/admin/plan-limits/unknown", headers=hdr, json={"limit5hTokens": 100}).status_code
            == 400
        )

        # Обновляем лимиты pro и ultra
        r_upd = client.post(
            "/api/admin/plan-limits/pro",
            headers=hdr,
            json={
                "has5hLimit": True,
                "limit5hTokens": 3_200_000,
                "limit7dTokens": 15_000_000,
                "limit5hRub": 190.0,
                "limit7dRub": 550.0,
                "cacheReadWeight": 0.15,
            },
        )
        assert r_upd.status_code == 200
        upd_item = r_upd.json()["item"]
        assert upd_item["limit5hTokens"] == 3_200_000
        assert upd_item["limit7dTokens"] == 15_000_000
        assert upd_item["limit5hRub"] == pytest.approx(0.0)
        assert upd_item["limit7dRub"] == pytest.approx(0.0)
        assert upd_item["cacheReadWeight"] == pytest.approx(0.10)
        assert upd_item["isCustom"] is True

        # Тариф ultra тоже можно включить/отключить 5ч окном
        r_ultra = client.post(
            "/api/admin/plan-limits/ultra",
            headers=hdr,
            json={"has5hLimit": True, "limit5hTokens": 8_000_000, "limit5hRub": 400.0},
        )
        assert r_ultra.status_code == 200
        assert r_ultra.json()["item"]["has5hLimit"] is True
        assert r_ultra.json()["item"]["limit5hTokens"] == 8_000_000

        # Авторизованный пользователь с тарифом pro видит новые лимиты в /usage и /subscription
        assert c_user.post("/api/auth/register", json={"username": "lim_u1", "password": "secret123"}).status_code == 200
        uid = c_user.get("/api/me").json()["user"]["id"]
        assert (
            client.post(f"/api/admin/users/{uid}/subscription", headers=hdr, json={"planId": "pro"}).status_code
            == 200
        )
        r_usage = c_user.get("/api/teacher-agent/usage")
        assert r_usage.status_code == 200
        assert r_usage.json()["quota"]["limit5hTokens"] == 3_200_000
        assert r_usage.json()["quota"]["limit7dTokens"] == 15_000_000

        r_sub = c_user.get("/api/teacher-agent/subscription")
        assert r_sub.status_code == 200
        assert r_sub.json()["quota"]["limit5hTokens"] == 3_200_000
        pro_pub = next(p for p in r_sub.json()["plans"] if p["id"] == "pro")
        assert pro_pub["limit7dTokens"] == 15_000_000

        # Сброс одного тарифа (pro)
        r_reset_one = client.post("/api/admin/plan-limits/reset", headers=hdr, json={"planId": "pro"})
        assert r_reset_one.status_code == 200
        items_after_one = {it["planId"]: it for it in r_reset_one.json()["items"]}
        assert items_after_one["pro"]["isCustom"] is False
        assert items_after_one["pro"]["limit5hTokens"] == 4_000_000
        assert items_after_one["ultra"]["isCustom"] is True

        # Пользователь снова видит дефолтный лимит 4M
        assert c_user.get("/api/teacher-agent/usage").json()["quota"]["limit5hTokens"] == 4_000_000

        # Полный сброс
        r_reset_all = client.post("/api/admin/plan-limits/reset", headers=hdr, json={"planId": "all"})
        assert r_reset_all.status_code == 200
        assert all(it["isCustom"] is False for it in r_reset_all.json()["items"])


def test_payments_auto_detection_and_telegram_fallback(tmp_path: Path) -> None:
    # 1. Провайдер none -> False
    assert _is_payments_configured(PaymentsConfig(provider="none")) == (False, "none")
    # 2. Провайдер указан (tbank), но ключи не заданы -> False (не даёт ложное paymentsConfigured=True)
    assert _is_payments_configured(PaymentsConfig(provider="tbank")) == (False, "none")
    # 3. Провайдер tbank с реальными ключами -> True
    assert _is_payments_configured(
        PaymentsConfig(provider="tbank", tbank_terminal_key="TBankTest", tbank_password="secret")
    ) == (True, "tbank")

    # API /subscription и /checkout при нерабочей платёжке отдают paymentsConfigured=False и 503 с @willagex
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
