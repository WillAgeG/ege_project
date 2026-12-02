"""Тесты проброса session_id / prompt_cache_key и Anthropic Prompt Caching в LLM-шлюзе и оркестраторе."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx

from backend.ai import complete_ai_json, stream_ai_text
from backend.ai_analytics import estimate_smart_key_capacity
from backend.config import AIConfig
from backend.llm_gateway import (
    GatewayTelemetry,
    apply_anthropic_prompt_cache_markers,
    apply_session_cache_routing,
    build_session_cache_key,
    post_chat_completions_same_model,
    stream_openai_with_continuation,
    strip_anthropic_prompt_cache_markers,
)
from backend.teacher_agent.config import ModelEndpointSpec, TeacherAgentConfig
from backend.teacher_agent.orchestrator import TeacherAgentOrchestrator
from backend.teacher_agent.seed import DEMO_OWNER_ID, seed_demo_stand
from backend.teacher_agent.store import TeacherAgentStore
from backend.teacher_agent.tools import TeacherAgentTools
from tests.pg_test_utils import get_test_pg_url, track_closeable


def test_build_session_cache_key_and_routing_headers() -> None:
    k1 = build_session_cache_key("user:42", "chat/abc 123", "ta-chat")
    k2 = build_session_cache_key("user:42", "chat/abc 123", "ta-chat")
    assert k1 == k2
    assert k1.startswith("vektor:ta-chat:user:42:chat-abc-123")
    assert len(build_session_cache_key("u" * 60, "s" * 80, "ta-work")) <= 96

    hdrs_gw: dict[str, str] = {}
    payload_gw: dict[str, Any] = {"model": "claude-sonnet-5-5"}
    applied = apply_session_cache_routing(
        hdrs_gw,
        payload_gw,
        session_key=k1,
        provider="anthropic",
        via_gateway=True,
    )
    assert applied == k1
    assert hdrs_gw["X-Session-ID"] == k1
    assert payload_gw["user"] == k1
    assert payload_gw["prompt_cache_key"] == k1

    hdrs_giga: dict[str, str] = {}
    payload_giga: dict[str, Any] = {"model": "ai-sage/GigaChat3-10B-A1.8B"}
    apply_session_cache_routing(
        hdrs_giga,
        payload_giga,
        session_key=k1,
        provider="gigachat",
        via_gateway=False,
    )
    assert hdrs_giga["X-Session-ID"] == k1
    assert "prompt_cache_key" not in payload_giga


def test_anthropic_prompt_cache_markers_apply_and_strip() -> None:
    long_sys = "Системная инструкция для репетитора. " * 40
    long_turn = "Подробный разбор задания №14 по ЕГЭ по информатике. " * 10
    raw_msgs: list[dict[str, Any]] = [
        {"role": "system", "content": long_sys},
        {"role": "user", "content": "Привет"},
        {"role": "assistant", "content": long_turn},
        {"role": "user", "content": "Проверь решение"},
    ]

    gpt_msgs, gpt_changed = apply_anthropic_prompt_cache_markers(
        raw_msgs,
        provider="openai",
        model="gpt-6.1-sol",
    )
    assert gpt_changed is False
    assert gpt_msgs is raw_msgs

    claude_msgs, claude_changed = apply_anthropic_prompt_cache_markers(
        raw_msgs,
        provider="anthropic",
        model="claude-sonnet-5-5",
    )
    assert claude_changed is True
    assert isinstance(claude_msgs[0]["content"], list)
    assert claude_msgs[0]["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert claude_msgs[0]["content"][0]["text"] == long_sys
    assert claude_msgs[1]["content"] == "Привет"
    assert isinstance(claude_msgs[2]["content"], list)
    assert claude_msgs[2]["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert claude_msgs[3]["content"] == "Проверь решение"
    assert isinstance(raw_msgs[0]["content"], str)

    stripped = strip_anthropic_prompt_cache_markers(claude_msgs)
    assert stripped == raw_msgs


def test_gateway_strips_prompt_cache_key_on_400_sync_and_stream() -> None:
    seen_sync: list[dict[str, Any]] = []

    def sync_handler(req: httpx.Request) -> httpx.Response:
        import json as _json

        body = _json.loads(req.content.decode("utf-8"))
        seen_sync.append(body)
        if "prompt_cache_key" in body:
            return httpx.Response(400, json={"error": {"message": "Unknown field prompt_cache_key"}})
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": true}'}}]})

    async def _run_sync() -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.MockTransport(sync_handler)) as client:
            return await post_chat_completions_same_model(
                client,
                url="https://gw.local/v1/chat/completions",
                headers={"X-Session-ID": "sess-1"},
                payload={
                    "model": "gemini-2.5-flash",
                    "prompt_cache_key": "sess-1",
                    "messages": [{"role": "user", "content": "hi"}],
                },
                max_retries=0,
            )

    res = asyncio.run(_run_sync())
    assert res.status_code == 200
    assert len(seen_sync) == 2
    assert "prompt_cache_key" in seen_sync[0]
    assert "prompt_cache_key" not in seen_sync[1]

    seen_stream: list[dict[str, Any]] = []

    def stream_handler(req: httpx.Request) -> httpx.Response:
        import json as _json

        body = _json.loads(req.content.decode("utf-8"))
        seen_stream.append(body)
        if "prompt_cache_key" in body:
            return httpx.Response(400, json={"error": {"message": "Unsupported param prompt_cache_key"}})
        sse = (
            'data: {"choices":[{"delta":{"content":"Привет"}}]}\n\n'
            'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'
            "data: [DONE]\n\n"
        ).encode("utf-8")
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse)

    async def _run_stream() -> str:
        out: list[str] = []
        async with httpx.AsyncClient(transport=httpx.MockTransport(stream_handler)) as client:
            async for chunk in stream_openai_with_continuation(
                client,
                url="https://gw.local/v1/chat/completions",
                headers={"X-Session-ID": "sess-1"},
                model="gemini-2.5-flash",
                messages=[{"role": "user", "content": "hi"}],
                max_pre_stream_retries=0,
                extra_payload={"prompt_cache_key": "sess-1", "user": "sess-1"},
            ):
                out.append(chunk)
        return "".join(out)

    text = asyncio.run(_run_stream())
    assert text == "Привет"
    assert len(seen_stream) == 2
    assert "prompt_cache_key" in seen_stream[0]
    assert "prompt_cache_key" not in seen_stream[1]


def test_ai_proxy_sends_session_headers_and_anthropic_system_cache() -> None:
    captured: list[tuple[dict[str, str], dict[str, Any]]] = []

    def gw_handler(req: httpx.Request) -> httpx.Response:
        import json as _json

        body = _json.loads(req.content.decode("utf-8"))
        captured.append((dict(req.headers), body))
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"answer": 42}'}}]})

    cfg_gw = AIConfig(
        provider="newapi",
        api_key="sk-test-gw",
        model="claude-sonnet-5-5",
        model_complex="claude-opus-5-5",
        base_url="https://gw.local/v1",
    )
    long_sys = "Правила проверки. " * 70

    async def _run() -> Any:
        async with httpx.AsyncClient(transport=httpx.MockTransport(gw_handler)) as client:
            return await complete_ai_json(
                client,
                cfg_gw,
                [{"role": "system", "content": long_sys}, {"role": "user", "content": "Сколько будет?"}],
                session_key="vektor:ai:user-7:proxy",
            )

    parsed = asyncio.run(_run())
    assert parsed == {"answer": 42}
    hdrs, body = captured[0]
    assert hdrs.get("x-session-id") == "vektor:ai:user-7:proxy"
    assert body.get("prompt_cache_key") == "vektor:ai:user-7:proxy"
    assert isinstance(body["messages"][0]["content"], list)
    assert body["messages"][0]["content"][0]["cache_control"] == {"type": "ephemeral"}


def test_orchestrator_sends_session_affinity_and_recovers_from_400(tmp_path: Path) -> None:
    dsn = get_test_pg_url(tmp_path / "ta_cache_routing")
    spec = ModelEndpointSpec(
        id="claude-sonnet-5-5",
        name="Claude Sonnet 5.5",
        sub="Anthropic",
        badge="",
        provider="anthropic",
        api_model="claude-sonnet-5-5",
        base_url="https://gw.local/v1",
        api_key="sk-gw-key",
        tone="amber",
        via_gateway=True,
    )
    cfg = TeacherAgentConfig(
        api_key="sk-gw-key",
        base_url="https://gw.local/v1",
        model="claude-sonnet-5-5",
        timeout_sec=15.0,
        stand_now_iso="2026-12-02T08:00:00+09:00",
        tz_name="Asia/Yakutsk",
        database_url=dsn,
        data_dir=tmp_path,
        presentations_dir=tmp_path / "pres",
        model_specs=(spec,),
        default_model_id="claude-sonnet-5-5",
        new_api_base_url="https://gw.local/v1",
        new_api_api_key="sk-gw-key",
        gemini_decision_enabled=False,
    )
    store = TeacherAgentStore(dsn, data_dir=tmp_path)
    track_closeable(store)
    seed_demo_stand(store, reset=True, presentations_dir=cfg.presentations_dir)
    tools = TeacherAgentTools(store, cfg)

    calls: list[tuple[dict[str, str], dict[str, Any]]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        import json as _json

        body = _json.loads(req.content.decode("utf-8"))
        calls.append((dict(req.headers), body))
        if "prompt_cache_key" in body:
            return httpx.Response(400, json={"error": {"message": "bad prompt_cache_key"}})
        if isinstance(body.get("messages"), list) and any(
            isinstance(m.get("content"), list)
            and any(isinstance(b, dict) and "cache_control" in b for b in m["content"])
            for m in body["messages"]
            if isinstance(m, dict)
        ):
            return httpx.Response(400, json={"error": {"message": "bad cache_control"}})
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "Готово, кэш обработан."}}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 10, "total_tokens": 130},
            },
        )

    orch = TeacherAgentOrchestrator(tools, cfg, http_transport=httpx.MockTransport(handler))
    long_hist = [
        {"role": "user", "content": "Давай разберём длинную задачу ЕГЭ номер пятнадцать подробно. " * 8},
        {"role": "assistant", "content": "Отлично, разберём шаг за шагом и зафиксируем критерии оценивания. " * 8},
        {"role": "user", "content": "Понятно, двигаемся дальше к следующему пункту плана. " * 8},
    ]

    res = asyncio.run(
        orch.handle_message(
            message="Подведи краткий итог.",
            owner_id=DEMO_OWNER_ID,
            session_id="chat-sess-99",
            agent_mode="chat",
            model_id="claude-sonnet-5-5",
            history=long_hist,
        )
    )
    assert res["ok"] is True
    assert "Готово" in res["reply"]
    assert len(calls) == 3
    first_hdrs, first_body = calls[0]
    assert first_hdrs.get("x-session-id") == f"vektor:ta-chat:{DEMO_OWNER_ID}:chat-sess-99"
    assert first_body.get("prompt_cache_key") == first_hdrs.get("x-session-id")
    assert first_body.get("user") == first_hdrs.get("x-session-id")
    second_hdrs, second_body = calls[1]
    assert "prompt_cache_key" not in second_body
    assert second_hdrs.get("x-session-id") == first_hdrs.get("x-session-id")
    last_hdrs, last_body = calls[-1]
    assert last_hdrs.get("x-session-id") == first_hdrs.get("x-session-id")
    assert "prompt_cache_key" not in last_body
    assert not any(
        isinstance(m.get("content"), list)
        and any(isinstance(b, dict) and "cache_control" in b for b in m["content"])
        for m in last_body["messages"]
        if isinstance(m, dict)
    )


def test_gateway_telemetry_sliding_window_slow_demotion_and_recovery() -> None:
    tel = GatewayTelemetry(
        window_sec=900.0,
        slow_ttft_ms=5000.0,
        min_samples_for_demotion=3,
        demotion_ttl_sec=180.0,
    )
    tel.record_route_outcome("slow.example", ok=True, ttft_ms=5200.0, status_code=200, now=100.0)
    tel.record_route_outcome("slow.example", ok=True, ttft_ms=5600.0, status_code=200, now=110.0)
    assert tel.is_route_slow_demoted("slow.example", now=111.0) is False

    # 3-й медленный сэмпл -> p95 > 5000 -> автоматическая мягкая деприоритизация на 3 минуты
    tel.record_route_outcome("slow.example", ok=True, ttft_ms=6100.0, status_code=200, now=120.0)
    assert tel.is_route_slow_demoted("slow.example", now=121.0) is True
    assert tel.route_p95_ttft_ms("slow.example", now=121.0) == 6100.0

    # Быстрый ответ (<= 0.85 * 5000 = 4250ms) реабилитирует маршрут досрочно
    tel.record_route_outcome("slow.example", ok=True, ttft_ms=1500.0, status_code=200, now=130.0)
    assert tel.is_route_slow_demoted("slow.example", now=131.0) is False

    # 2 подряд ошибки 503 тоже временно выводят маршрут
    tel.record_route_outcome("flaky.example", ok=False, status_code=503, now=140.0)
    tel.record_route_outcome("flaky.example", ok=False, status_code=503, now=141.0)
    assert tel.is_route_slow_demoted("flaky.example", now=142.0) is True

    snap = tel.snapshot(now=150.0)
    assert snap["slowDemotionsTotal"] == 2
    assert snap["windowRequests"] == 6
    assert snap["windowOk"] == 4
    assert snap["availabilityPct"] == 66.67
    assert snap["p50TtftMs"] == 5200.0
    assert snap["p95TtftMs"] == 6100.0
    assert "flaky.example" in snap["demotedRoutes"]


def test_ai_analytics_redundancy_summary() -> None:
    vault_keys = [
        {
            "id": "k1",
            "pool": "paid",
            "label": "Teamo",
            "provider": "teamorouter",
            "baseUrl": "https://api.teamorouter.com/v1",
            "models": ["claude-sonnet-5-5"],
            "keyMasked": "sk-teamo-...1111",
            "status": "active",
            "requests": 10,
            "successCount": 10,
            "errorCount": 0,
            "rateLimitedCount": 0,
        },
        {
            "id": "k2",
            "pool": "paid",
            "label": "OneKey",
            "provider": "onekey",
            "baseUrl": "https://api.onekey-ai.lol/v1",
            "models": ["claude-sonnet-5-5", "gpt-6-astra"],
            "keyMasked": "sk-...2222",
            "status": "active",
            "requests": 10,
            "successCount": 10,
            "errorCount": 0,
            "rateLimitedCount": 0,
        },
    ]
    cap = estimate_smart_key_capacity(
        channels_summary={},
        decision_pool_status={},
        vault_keys=vault_keys,
        vault_pool_summary={
            "free": {"pool": "free", "total": 0, "usable": 0, "active": 0, "cooldown": 0, "trash": 0},
            "paid": {"pool": "paid", "total": 2, "usable": 2, "active": 2, "cooldown": 0, "trash": 0},
            "decision": {"pool": "decision", "total": 0, "usable": 0, "active": 0, "cooldown": 0, "trash": 0},
        },
    )
    red = cap["redundancy"]
    assert red["modelsTotal"] == 2
    assert red["redundantModels"] == 1
    assert red["singleRouteModels"] == 1
    assert red["zeroRouteModels"] == 0
    assert red["redundantPct"] == 50.0
