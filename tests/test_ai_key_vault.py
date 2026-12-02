"""Тесты умного PostgreSQL-хранилища ключей ИИ (`AiKeyVault`), 3 пулов, ротации и авто-свалки."""

from __future__ import annotations

import asyncio
from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
import httpx
import pytest

from backend.ai_analytics import build_ai_analytics_payload, estimate_smart_key_capacity
from backend.ai_key_vault import (
    AiKeyVault,
    classify_key_failure,
    parse_smart_key_input,
    probe_key_live,
)
from backend.llm_gateway import GatewayTelemetry
from backend.teacher_agent.seed import DEMO_OWNER_ID
from backend.api import create_api_app
from backend.config import AIConfig, GoogleOAuthConfig, Settings
from backend.teacher_agent import (
    TeacherAgentOrchestrator,
    TeacherAgentStore,
    TeacherAgentTools,
    load_teacher_agent_config,
    seed_demo_stand,
)
from backend.teacher_agent.config import ModelEndpointSpec, TeacherAgentConfig
from backend.teacher_agent.decision_router import GeminiDecisionRouter
from tests.pg_test_utils import get_test_pg_url, track_closeable


def _make_store(tmp_path: Path, name: str = "kv_pg") -> TeacherAgentStore:
    dsn = get_test_pg_url(tmp_path / name)
    store = TeacherAgentStore(dsn, data_dir=tmp_path)
    track_closeable(store)
    seed_demo_stand(store, reset=True, presentations_dir=tmp_path / "presentations")
    return store


def test_parse_smart_key_input_formats_and_pool_detection() -> None:
    raw = """
    # Комментарий должен игнорироваться
    OPENAI_API_KEY=sk-openaiAlphaBeta1234567890
    OPENROUTER_API_KEY="sk-or-v1-abcde12345678901234"
    Bearer sk-ant-api03-AnthropicSecret987654321
    https://api.deepseek.com | sk-dsSecretKeyValue1234567890
    AIzaSyFirstGeminiKey1234567890123456, AIzaSyFirstGeminiKey1234567890123456
    """
    parsed = parse_smart_key_input(raw, pool="paid", models_override="gpt-6-astra")
    providers = [p["provider"] for p in parsed]
    assert len(parsed) == 5  # дубль AIza схлопнулся
    assert "openai" in providers
    assert "openrouter" in providers
    assert "anthropic" in providers
    assert "deepseek" in providers
    assert "gemini" in providers

    ds = next(p for p in parsed if p["provider"] == "deepseek")
    assert ds["baseUrl"] == "https://api.deepseek.com"
    assert ds["models"] == ["gpt-6-astra"]

    # JSON-вставка и пул decision / free
    raw_json = json.dumps(
        [
            {"apiKey": "AIzaSyDecisionJsonKey11111111111111", "label": "Dec JSON"},
            {"key": "AIzaSyDecisionJsonKey22222222222222", "models": ["gemini-3.1-flash-lite"]},
        ]
    )
    dec_parsed = parse_smart_key_input(raw_json, pool="decision")
    assert len(dec_parsed) == 2
    assert all(x["pool"] == "decision" for x in dec_parsed)
    assert all(x["provider"] == "gemini" for x in dec_parsed)
    assert dec_parsed[0]["models"] == ["gemini-decision-1"]
    assert dec_parsed[1]["models"] == ["gemini-3.1-flash-lite"]

    free_parsed = parse_smart_key_input("sk-or-v1-freeTierKey12345678901234", pool="free")
    assert free_parsed[0]["pool"] == "free"
    assert free_parsed[0]["provider"] == "openrouter"


def test_vault_encryption_masking_and_auto_trash_rules(tmp_path: Path) -> None:
    store = _make_store(tmp_path, "vault_rules")
    vault = AiKeyVault(store, secret="test-vault-secret-123")

    secret_paid = "sk-proj-VerySecretPlaintextPaid9988"
    secret_rl = "sk-proj-RateLimitKeyToTrash7766"
    secret_ok = "sk-proj-HealthyActiveKey11223344"

    res = asyncio.run(
        vault.add_keys(
            f"{secret_paid}\n{secret_rl}\n{secret_ok}",
            pool="paid",
            models="gpt-6-astra",
            probe=False,
        )
    )
    assert res["added"] == 3
    assert res["duplicates"] == 0

    # В БД хранится только шифртекст v1:, открытого ключа нигде нет в ответах
    with store.connection() as conn:
        raw_rows = conn.execute("SELECT id, key_encrypted, key_masked FROM ta_ai_key_vault").fetchall()
    assert len(raw_rows) == 3
    for r in raw_rows:
        assert str(r["key_encrypted"]).startswith("v1:")
        assert secret_paid not in str(r["key_encrypted"])
        assert secret_ok not in str(r["key_encrypted"])

    listed = vault.list_keys()
    serialized = json.dumps(listed, ensure_ascii=False)
    for sec in (secret_paid, secret_rl, secret_ok):
        assert sec not in serialized

    k_paid = next(x for x in listed if x["keyMasked"].endswith("9988"))
    k_rl = next(x for x in listed if x["keyMasked"].endswith("7766"))

    # 1. classify_key_failure: 402, 401/403, quota 429 -> сразу на свалку
    assert classify_key_failure(402, error_body="insufficient balance")[0] is True
    assert classify_key_failure(401, error_body="invalid_api_key")[0] is True
    assert classify_key_failure(429, error_body="RESOURCE_EXHAUSTED: exceeded your current quota")[0] is True
    assert classify_key_failure(429, error_body="rate limit exceeded", consecutive_429=1)[0] is False
    assert classify_key_failure(429, error_body="rate limit exceeded", consecutive_429=3)[0] is True

    # 402 сразу перемещает ключ в свалку
    f402 = vault.record_failure(k_paid["id"], status_code=402, error_body="Out of quota balance")
    assert f402["trashed"] is True
    unused = vault.list_unused_keys(pool="paid")
    assert any(u["id"] == k_paid["id"] and u["status"] == "trash" for u in unused)

    # Временный 429: 1-й и 2-й -> cooldown, 3-й подряд -> мгновенно в свалку
    f1 = vault.record_failure(k_rl["id"], status_code=429, error_body="Please retry later", retry_after_sec=12)
    f2 = vault.record_failure(k_rl["id"], status_code=429, error_body="Please retry later", retry_after_sec=12)
    assert f1["trashed"] is False
    assert f2["trashed"] is False
    mid_row = next(x for x in vault.list_keys(pool="paid") if x["id"] == k_rl["id"])
    assert mid_row["status"] == "cooldown"
    f3 = vault.record_failure(k_rl["id"], status_code=429, error_body="Still rate limited")
    assert f3["trashed"] is True
    end_row = next(x for x in vault.list_keys(pool="paid") if x["id"] == k_rl["id"])
    assert end_row["status"] == "trash"

    summary = vault.pool_summary()
    assert summary["paid"]["total"] == 3
    assert summary["paid"]["usable"] == 1
    assert summary["paid"]["trash"] == 2

    # Восстановление из свалки обнуляет ошибки, clear_trash удаляет только свалку
    restored = vault.restore_key(k_rl["id"])
    assert restored["status"] == "active"
    assert restored["consecutive429"] == 0
    cleared = vault.clear_trash(pool="paid")
    assert cleared == 1
    remaining_ids = {k["id"] for k in vault.list_keys(pool="paid")}
    assert k_paid["id"] not in remaining_ids
    assert k_rl["id"] in remaining_ids


def test_probe_key_live_and_add_with_probe(tmp_path: Path) -> None:
    store = _make_store(tmp_path, "vault_probe")
    vault = AiKeyVault(store, secret="probe-secret")

    def handler(req: httpx.Request) -> httpx.Response:
        auth = req.headers.get("authorization") or ""
        if "GoodProbeKey" in auth:
            return httpx.Response(200, json={"data": [{"id": "gpt-6-astra"}, {"id": "gpt-6-luna"}]})
        if "Dead402Key" in auth:
            return httpx.Response(402, json={"error": {"message": "Insufficient credits"}})
        return httpx.Response(401, json={"error": {"message": "Invalid key"}})

    transport = httpx.MockTransport(handler)
    res = asyncio.run(
        vault.add_keys(
            "sk-GoodProbeKey1234567890123456\nsk-Dead402Key1234567890123456",
            pool="paid",
            probe=True,
            http_transport=transport,
        )
    )
    assert res["added"] == 1
    assert res["trashedOnAdd"] == 1
    active = vault.list_active_keys(pool="paid")
    unused = vault.list_unused_keys(pool="paid")
    assert len(active) == 1
    assert "gpt-6-astra" in active[0]["models"]
    assert len(unused) == 1
    assert unused[0]["status"] == "trash"

    # Ручная перепроверка протухшего активного ключа через probe_key_live тоже уводит его в свалку
    dead_probe = asyncio.run(
        probe_key_live(
            "sk-Bad401Manual123456789012",
            pool="paid",
            provider="openai",
            base_url="https://api.openai.com/v1",
            http_transport=transport,
        )
    )
    assert dead_probe["shouldTrash"] is True


def test_decision_router_uses_vault_rotates_and_trashes_dead_key(tmp_path: Path) -> None:
    store = _make_store(tmp_path, "vault_decision")
    vault = AiKeyVault(store, secret="dec-secret")
    asyncio.run(
        vault.add_keys(
            "AIzaSyDeadDecisionKey11111111111111\nAIzaSyGoodDecisionKey22222222222222",
            pool="decision",
            probe=False,
        )
    )

    seen_keys: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        gk = req.headers.get("x-goog-api-key") or ""
        seen_keys.append(gk)
        if gk.endswith("1111"):
            return httpx.Response(402, json={"error": {"message": "quota balance exhausted"}})
        return httpx.Response(
            200,
            json={
                "answers": {
                    "primary_intent": {"choice": "general_chat", "confidence": 0.96},
                    "execution_mode": {"choice": "chat_only", "confidence": 0.95},
                    "expected_output_size": {"choice": "short"},
                }
            },
        )

    transport = httpx.MockTransport(handler)
    dec_cfg = replace(
        load_teacher_agent_config(),
        gemini_decision_model="gemini-3.1-flash-lite",
        gemini_decision_enabled=True,
        gemini_api_keys=(),
        gemini_api_key=None,
        database_url=store.database_url,
        data_dir=tmp_path,
        presentations_dir=tmp_path / "presentations",
    )
    router = GeminiDecisionRouter(
        config=dec_cfg,
        key_vault=vault,
        http_transport=transport,
    )
    decision = asyncio.run(
        router.decide(
            message="Привет! Что такое логарифм?",
            fallback_route_fn=lambda: None,
            agent_mode="chat",
        )
    )
    assert decision.engine == "gemini_decision_1"
    assert decision.primary_intent == "general_chat"
    assert len(seen_keys) == 2
    assert seen_keys[0].endswith("1111")
    assert seen_keys[1].endswith("2222")

    # Мёртвый ключ должен сразу уйти в свалку и исчезнуть из DecisionKeyPool
    unused = vault.list_unused_keys(pool="decision")
    assert len(unused) == 1
    assert unused[0]["keyMasked"].endswith("1111")
    assert len(router.key_pool.keys) == 1
    assert router.key_pool.status()["totalKeys"] == 1


def test_orchestrator_rotates_free_and_paid_vault_keys_and_trashes_exhausted(tmp_path: Path) -> None:
    store = _make_store(tmp_path, "vault_orch")
    vault = AiKeyVault(store, secret="orch-secret")

    dead_free = "sk-freeDeadKey123456789012341111"
    good_free = "sk-freeGoodKey123456789012342222"
    good_paid = "sk-paidGoodKey123456789012343333"

    asyncio.run(
        vault.add_keys(
            f"{dead_free}\n{good_free}",
            pool="free",
            base_url="https://contest.ctai.dev/v1",
            models="ai-sage/GigaChat3-10B-A1.8B",
            probe=False,
        )
    )
    asyncio.run(
        vault.add_keys(
            good_paid,
            pool="paid",
            base_url="https://api.anthropic.com/v1",
            models="claude-sonnet-5-5",
            probe=False,
        )
    )

    used_auths: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        auth = req.headers.get("authorization") or ""
        used_auths.append(auth)
        if dead_free in auth:
            return httpx.Response(402, json={"error": {"message": "Free tier quota finished"}})
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "Ответ оркестратора через живой ключ пула!"}}],
                "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30},
            },
        )

    transport = httpx.MockTransport(handler)
    base_cfg = load_teacher_agent_config()
    cfg = replace(
        base_cfg,
        api_key=None,
        base_url="https://contest.ctai.dev/v1",
        model="ai-sage/GigaChat3-10B-A1.8B",
        model_specs=(
            ModelEndpointSpec(
                id="ai-sage/GigaChat3-10B-A1.8B",
                name="GigaChat 3",
                sub="Бесплатная",
                badge="Free",
                provider="gigachat",
                api_model="ai-sage/GigaChat3-10B-A1.8B",
                base_url="https://contest.ctai.dev/v1",
                api_key=None,
            ),
            ModelEndpointSpec(
                id="claude-sonnet-5-5",
                name="Claude Sonnet 5.5",
                sub="Anthropic",
                badge="Pro",
                provider="anthropic",
                api_model="claude-sonnet-5-5",
                base_url="https://api.anthropic.com/v1",
                api_key=None,
            ),
        ),
        database_url=store.database_url,
        data_dir=tmp_path,
        presentations_dir=tmp_path / "presentations",
    )
    tools = TeacherAgentTools(store, cfg)
    orch = TeacherAgentOrchestrator(tools, cfg, http_transport=transport, key_vault=vault)

    # 1. Бесплатная модель -> пул free -> 402 на 1-м ключе -> авто-свалка -> успех на 2-м
    out_free = asyncio.run(
        orch.handle_message(
            owner_id="demo-teacher",
            session_id="sess-free",
            message="Привет, объясни производную кратко.",
            agent_mode="chat",
            model_id="ai-sage/GigaChat3-10B-A1.8B",
        )
    )
    assert out_free["ok"] is True
    assert out_free["mode"] == "gigachat"
    assert "живой ключ пула" in out_free["reply"]
    assert any(dead_free in a for a in used_auths)
    assert any(good_free in a for a in used_auths)

    unused_free = vault.list_unused_keys(pool="free")
    assert len(unused_free) == 1
    assert unused_free[0]["keyMasked"].endswith("1111")

    # 2. Платная модель -> пул paid
    out_paid = asyncio.run(
        orch.handle_message(
            owner_id="demo-teacher",
            session_id="sess-paid",
            message="Привет, помоги составить задачу на параметры.",
            agent_mode="chat",
            model_id="claude-sonnet-5-5",
        )
    )
    assert out_paid["ok"] is True
    assert any(good_paid in a for a in used_auths)
    paid_row = vault.list_active_keys(pool="paid")[0]
    assert paid_row["successCount"] == 1


def test_admin_ai_keys_http_endpoints_and_analytics_dedup(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / "kv_api"),
        admin_api_token="adm-secret-vault",
        admin_require_auth=True,
        ai=AIConfig(None, None, None, None, None),
        google=GoogleOAuthConfig(None, None),
    )
    app = create_api_app(settings)
    headers = {"X-Admin-Token": "adm-secret-vault"}

    with TestClient(app) as client:
        # Авторизация обязательна
        assert client.get("/api/admin/ai-keys").status_code == 401
        assert client.post("/api/admin/ai-keys", json={"rawText": "sk-test12345678901234", "pool": "paid"}).status_code == 401

        raw_paid = "OPENAI_API_KEY=sk-PaidEndpointKey12345678904444"
        raw_dec = "AIzaSyDecisionEndpointKey12345678905555"
        raw_free = "sk-or-v1-FreeEndpointKey12345678906666"

        # Preview
        r_prev = client.post(
            "/api/admin/ai-keys/preview",
            headers=headers,
            json={"rawText": raw_paid, "pool": "paid"},
        )
        assert r_prev.status_code == 200
        assert r_prev.json()["count"] == 1
        assert "PaidEndpointKey" not in r_prev.text  # секрет не утекает!

        # Add в 3 разных пула (probe=False в оффлайн тесте)
        for txt, pool_id in ((raw_free, "free"), (raw_paid, "paid"), (raw_dec, "decision")):
            r_add = client.post(
                "/api/admin/ai-keys",
                headers=headers,
                json={"rawText": txt, "pool": pool_id, "probe": False},
            )
            assert r_add.status_code == 200
            assert r_add.json()["added"] == 1
            assert "EndpointKey" not in r_add.text

        r_list = client.get("/api/admin/ai-keys", headers=headers)
        assert r_list.status_code == 200
        body = r_list.json()
        assert body["poolSummary"]["free"]["usable"] == 1
        assert body["poolSummary"]["paid"]["usable"] == 1
        assert body["poolSummary"]["decision"]["usable"] == 1
        assert "EndpointKey" not in r_list.text

        free_id = next(k["id"] for k in body["activeKeys"] if k["pool"] == "free")

        # Вручную в свалку -> проверяем аналитику -> восстанавливаем -> снова в свалку -> чистим свалку
        r_tr = client.post(
            f"/api/admin/ai-keys/{free_id}/trash",
            headers=headers,
            json={"reason": "Тест ручной свалки"},
        )
        assert r_tr.status_code == 200
        assert r_tr.json()["item"]["status"] == "trash"

        r_an = client.get("/api/admin/ai-analytics?window=24h", headers=headers)
        assert r_an.status_code == 200
        sk = r_an.json()["smartKeyCapacity"]
        assert sk["unusedKeysCount"] >= 1
        assert any(u["vaultId"] == free_id for u in sk["unusedKeys"])
        # Ключ Decision (5555) из DecisionKeyPool не должен задваиваться!
        dec_slots = [s for s in sk["slots"] if s["pool"] == "decision" and "5555" in (s.get("keyMasked") or s.get("name") or "")]
        assert len(dec_slots) == 1
        assert sk["poolSummary"]["free"]["trash"] == 1

        # Дедупликация при передаче одинакового direct_env и vault ключа в estimate_smart_key_capacity
        ta_cfg_dup = SimpleNamespace(
            model_specs=(
                ModelEndpointSpec(
                    id="gpt-6-astra",
                    name="GPT-6",
                    sub="OpenAI",
                    badge="",
                    provider="openai",
                    api_model="gpt-6-astra",
                    base_url="https://api.openai.com/v1",
                    api_key="sk-PaidEndpointKey12345678904444",
                    via_gateway=False,
                ),
            ),
            effective_gemini_keys=(),
            new_api_base_url=None,
            new_api_api_key=None,
            gemini_decision_model="gemini-3.1-flash-lite",
        )
        dedup_cap = estimate_smart_key_capacity(
            channels_summary={},
            decision_pool_status={},
            ta_cfg=ta_cfg_dup,
            vault_keys=app.state.ai_key_vault.list_keys(),
            vault_pool_summary=app.state.ai_key_vault.pool_summary(),
        )
        paid_4444 = [s for s in dedup_cap["slots"] if "4444" in (s.get("keyMasked") or s.get("name") or "")]
        assert len(paid_4444) == 1

        # Восстановление -> удаление
        r_res = client.post(f"/api/admin/ai-keys/{free_id}/restore", headers=headers)
        assert r_res.status_code == 200
        assert r_res.json()["item"]["status"] == "active"

        r_tr2 = client.post(f"/api/admin/ai-keys/{free_id}/trash", headers=headers, json={"reason": "Удаляем"})
        assert r_tr2.status_code == 200
        r_clr = client.post("/api/admin/ai-keys/trash/clear", headers=headers)
        assert r_clr.status_code == 200
        assert r_clr.json()["deleted"] == 1

        r_del = client.delete(f"/api/admin/ai-keys/{free_id}", headers=headers)
        assert r_del.status_code == 404


def test_probe_stored_key_transient_503_preserves_trash_and_pick_skips_corrupted(tmp_path: Path) -> None:
    store = _make_store(tmp_path, "kv_reg_503")
    vault = AiKeyVault(store, secret="test-vault-reg-secret")

    res = asyncio.run(
        vault.add_keys(
            "sk-proj-BadRowCorrupted111122223333\nsk-proj-HealthySecondKey444455556666",
            pool="paid",
            models="gpt-6-astra",
            probe=False,
        )
    )
    assert res["added"] == 2
    items = vault.list_keys(pool="paid")
    id1, id2 = items[0]["id"], items[1]["id"]

    # 1. Временный 503 при probe_stored_key НЕ должен воскрешать ключ из свалки
    vault.trash_key(id1, reason="401 invalid")
    transport_503 = httpx.MockTransport(
        lambda request: httpx.Response(503, json={"error": {"message": "upstream overloaded"}})
    )
    probed = asyncio.run(vault.probe_stored_key(id1, http_transport=transport_503))
    assert probed["probe"]["ok"] is False
    assert probed["probe"]["shouldTrash"] is False
    assert probed["item"]["status"] == "trash"
    assert probed["item"]["trashReason"] == "401 invalid"
    assert probed["item"]["trashedAt"]
    assert probed["item"]["lastError"]

    # 2. Восстановленный, но повреждённый (невалидный ciphertext) ключ не ломает pick_key_for_model
    vault.restore_key(id1)
    with store.transaction() as conn:
        conn.execute(
            "UPDATE ta_ai_key_vault SET key_encrypted = %s WHERE id = %s",
            ("corrupted-ciphertext", id1),
        )

    picked_first = vault.pick_key_for_model("gpt-6-astra", pool="paid")
    picked_second = vault.pick_key_for_model("gpt-6-astra", pool="paid")
    assert picked_first is not None and picked_first["id"] == id2
    assert picked_second is not None and picked_second["id"] == id2


def test_parse_mixed_multi_service_keys_isolated_base_urls() -> None:
    raw = """
    https://api.teamorouter.com/v1
    sk-teamo-FirstTeamoSecret1234567890
    AIzaSyGeminiKeyShouldNotUseTeamo12345678
    AQ.Ab8RN6GeminiOAuthStyleKey123456789012
    sk-ant-api03-AnthropicKeyShouldUseAnthropic1234
    sk-or-v1-OpenRouterKeyShouldUseOpenRouter1234
    https://api.onekey-ai.lol/v1
    sk-OneKeyGenericSecret12345678901234
    """
    parsed = parse_smart_key_input(raw, pool="paid", models_override="claude-sonnet-5-5")
    by_prov: dict[str, list[dict[str, str]]] = {}
    for item in parsed:
        by_prov.setdefault(item["provider"], []).append(item)

    assert by_prov["teamorouter"][0]["baseUrl"] == "https://api.teamorouter.com/v1"
    assert len(by_prov["gemini"]) == 2
    for g_item in by_prov["gemini"]:
        assert g_item["baseUrl"] == "https://generativelanguage.googleapis.com/v1beta/openai"
    assert by_prov["anthropic"][0]["baseUrl"] == "https://api.anthropic.com/v1"
    assert by_prov["openrouter"][0]["baseUrl"] == "https://openrouter.ai/api/v1"
    assert by_prov["onekey"][0]["baseUrl"] == "https://api.onekey-ai.lol/v1"


def test_failure_isolation_and_last_route_protection(tmp_path: Path) -> None:
    store = _make_store(tmp_path, "kv_isolation")
    vault = AiKeyVault(store, secret="iso-secret")

    raw = """
    https://service-a.example/v1 | sk-ServiceAKeyOne12345678901111
    https://service-a.example/v1 | sk-ServiceAKeyTwo12345678902222
    https://service-b.example/v1 | sk-ServiceBKeyOne12345678903333
    """
    res = asyncio.run(vault.add_keys(raw, pool="paid", models="gpt-6-astra", probe=False))
    assert res["added"] == 3

    keys = {k["keyMasked"]: k for k in vault.list_keys(pool="paid")}
    id_a1 = keys[next(m for m in keys if m.endswith("1111"))]["id"]
    id_a2 = keys[next(m for m in keys if m.endswith("2222"))]["id"]
    id_b1 = keys[next(m for m in keys if m.endswith("3333"))]["id"]

    # 1. 403 model_not_allowed и 503 НЕ отправляют ключ в свалку; 403 не включает глобальный cooldown
    r403 = vault.record_failure(id_a1, status_code=403, error_body="model_not_allowed for this tier")
    assert r403["trashed"] is False
    assert r403["modelRestricted"] is True
    r503 = vault.record_failure(id_a1, status_code=503, error_body="upstream temporarily down")
    assert r503["trashed"] is False

    # 2. 402 на id_a2 отправляет в свалку ТОЛЬКО id_a2, остальные сервисы/ключи живы
    r402 = vault.record_failure(id_a2, status_code=402, error_body="insufficient balance")
    assert r402["trashed"] is True
    statuses = {k["id"]: k["status"] for k in vault.list_keys(pool="paid")}
    assert statuses[id_a2] == "trash"
    assert statuses[id_a1] != "trash"
    assert statuses[id_b1] == "active"

    # 3. deprioritize_domains={"service-a.example"} обходит сервис A и выбирает сервис B
    picked_failover = vault.pick_key_for_model(
        "gpt-6-astra",
        pool="paid",
        exclude_ids={id_a2},
        deprioritize_domains={"service-a.example"},
    )
    assert picked_failover is not None
    assert picked_failover["id"] == id_b1

    # 4. Last-Route Protection: если единственный оставшийся маршрут (id_b1) замедлен и/или в cooldown,
    # pick_key_for_model НЕ оставляет модель без ключа!
    vault.trash_key(id_a1, reason="manual isolate")
    tel = GatewayTelemetry(slow_ttft_ms=1000.0, min_samples_for_demotion=2, demotion_ttl_sec=180.0)
    tel.record_route_outcome("service-b.example", ok=True, ttft_ms=1600.0, status_code=200, now=100.0)
    tel.record_route_outcome("service-b.example", ok=True, ttft_ms=1800.0, status_code=200, now=101.0)
    assert tel.is_route_slow_demoted("service-b.example", now=102.0) is True
    vault.record_failure(id_b1, status_code=429, error_body="Please retry later", retry_after_sec=60)
    picked_last = vault.pick_key_for_model("gpt-6-astra", pool="paid", route_telemetry=tel)
    assert picked_last is not None
    assert picked_last["id"] == id_b1


def test_orchestrator_failover_on_503_and_persists_ttft_ms(tmp_path: Path) -> None:
    store = _make_store(tmp_path, "kv_orch_503")
    vault = AiKeyVault(store, secret="orch-failover-secret")
    asyncio.run(
        vault.add_keys(
            "https://svc-a.example/v1 | sk-ServiceAOnlyKey1234567890aaaa\n"
            "https://svc-b.example/v1 | sk-ServiceBOnlyKey1234567890bbbb",
            pool="paid",
            models="claude-sonnet-5-5",
            probe=False,
        )
    )

    spec = ModelEndpointSpec(
        id="claude-sonnet-5-5",
        name="Claude Sonnet 5.5",
        sub="Anthropic",
        badge="",
        provider="anthropic",
        api_model="claude-sonnet-5-5",
        base_url="https://svc-a.example/v1",
        api_key="sk-fallback-unused",
        tone="amber",
        via_gateway=True,
    )
    cfg = TeacherAgentConfig(
        api_key="sk-fallback-unused",
        base_url="https://svc-a.example/v1",
        model="claude-sonnet-5-5",
        timeout_sec=15.0,
        stand_now_iso="2026-12-02T08:00:00+09:00",
        tz_name="Asia/Yakutsk",
        database_url=store.database_url,
        data_dir=tmp_path,
        presentations_dir=tmp_path / "pres",
        model_specs=(spec,),
        default_model_id="claude-sonnet-5-5",
        new_api_retry_attempts=0,
        gemini_decision_enabled=False,
    )
    tools = TeacherAgentTools(store, cfg)

    seen_hosts: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen_hosts.append(req.url.host)
        if req.url.host == "svc-a.example":
            return httpx.Response(503, json={"error": {"message": "service A overloaded"}})
        sse_body = (
            'data: {"choices":[{"delta":{"content":"Привет"}}]}\n\n'
            'data: {"choices":[{"delta":{"content":", всё работает!"},"finish_reason":"stop"}],"usage":{"prompt_tokens":20,"completion_tokens":8,"total_tokens":28}}\n\n'
            "data: [DONE]\n\n"
        )
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse_body.encode("utf-8"))

    orch = TeacherAgentOrchestrator(tools, cfg, http_transport=httpx.MockTransport(handler), key_vault=vault)
    orch._enable_mock_stream = True
    events: list[dict[str, str]] = []
    res = asyncio.run(
        orch.handle_message(
            message="Короткий тест failover",
            owner_id=DEMO_OWNER_ID,
            session_id="sess-failover-1",
            agent_mode="chat",
            model_id="claude-sonnet-5-5",
            on_event=lambda ev: events.append(ev),
        )
    )
    assert res["ok"] is True
    assert "Привет, всё работает!" in res["reply"]
    assert seen_hosts == ["svc-a.example", "svc-b.example"]

    # Ключ сервиса A остался живым (не в свалке!), а ключ B получил successCount >= 1
    by_dom = {k["domain"]: k for k in vault.list_keys(pool="paid")}
    assert by_dom["svc-a.example"]["status"] != "trash"
    assert by_dom["svc-b.example"]["successCount"] >= 1

    # ttft_ms записался в PostgreSQL и виден в аналитике
    with store.connection() as conn:
        row = conn.execute("SELECT ttft_ms, status FROM ta_usage_logs ORDER BY created_at DESC LIMIT 1").fetchone()
    assert row is not None and int(row["ttft_ms"]) > 0
    assert row["status"] == "ok"

    payload = asyncio.run(
        build_ai_analytics_payload(
            ta_store=store,
            ta_cfg=cfg,
            vault_keys=vault.list_keys(),
            vault_pool_summary=vault.pool_summary(),
            window="24h",
        )
    )
    assert payload["summary"]["ttftSamples"] >= 1
    assert payload["summary"]["avgTtftSec"] > 0
    assert payload["summary"]["availabilityPct"] == 100.0
    assert payload["summary"]["redundancy"]["redundantModels"] >= 1
