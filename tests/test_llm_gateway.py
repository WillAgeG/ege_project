"""Тесты умного LLM-шлюза Вектора: пул ключей Decision 1, повторы на той же модели, доклейка стрима и мониторинг New-API."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import httpx
import pytest

from backend.ai import stream_ai_text
from backend.api import create_api_app
from backend.config import AIConfig, GoogleOAuthConfig, Settings
from backend.llm_gateway import (
    DecisionKeyPool,
    GatewayTelemetry,
    NewApiChannelMonitor,
    dedupe_continuation_overlap,
    normalize_new_api_root,
    normalize_new_api_v1_base,
    parse_api_keys_csv,
    post_chat_completions_same_model,
    stream_openai_with_continuation,
)
from backend.teacher_agent.config import TeacherAgentConfig, load_teacher_agent_config
from backend.teacher_agent.decision_router import GeminiDecisionRouter
from backend.teacher_agent.dsh_config import _route_for_spec
from tests.pg_test_utils import get_test_pg_url


def test_parse_keys_and_new_api_config_routing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEACHER_AGENT_IGNORE_DOTENV", "1")
    monkeypatch.setenv("GIGACHAT_ENABLED", "0")
    monkeypatch.setenv("NEW_API_BASE_URL", "http://127.0.0.1:3000")
    monkeypatch.setenv("NEW_API_API_KEY", "sk-newapi-master")
    monkeypatch.setenv("NEW_API_ADMIN_TOKEN", "adm-tok-1")
    monkeypatch.setenv("NEW_API_MODELS", "qwen3-coder,grok-4")
    monkeypatch.setenv("GEMINI_DECISION_API_KEYS", "gk-1, gk-2; gk-1")
    monkeypatch.setenv("GEMINI_API_KEYS", "gk-2\ngk-3")

    assert parse_api_keys_csv("a, b; a\n c") == ("a", "b", "c")
    assert normalize_new_api_v1_base("http://127.0.0.1:3000/") == "http://127.0.0.1:3000/v1"
    assert normalize_new_api_root("http://127.0.0.1:3000/v1/") == "http://127.0.0.1:3000"

    cfg = load_teacher_agent_config()
    assert cfg.new_api_base_url == "http://127.0.0.1:3000/v1"
    assert cfg.new_api_api_key == "sk-newapi-master"
    assert cfg.new_api_admin_token == "adm-tok-1"
    assert cfg.effective_gemini_keys == ("gk-1", "gk-2", "gk-3")

    ids = {s.id for s in cfg.model_specs}
    assert {"claude-sonnet-5-5", "gpt-6.1-sol", "gemini-3.6-flash", "qwen3-coder", "grok-4"} <= ids

    gem_spec = cfg.resolve_model_spec("gemini-3.6-flash")
    assert gem_spec is not None
    assert gem_spec.via_gateway is True
    assert gem_spec.base_url == "http://127.0.0.1:3000/v1"
    assert gem_spec.api_key == "sk-newapi-master"

    # Через New-API даже Gemini должен идти как openai-completions, а не google-generative-ai
    dsh_prov, dsh_api_kind, dsh_base, dsh_env, dsh_key, dsh_model, _ = _route_for_spec(gem_spec)
    assert dsh_prov == "vektor-newapi"
    assert dsh_api_kind == "openai-completions"
    assert dsh_base == "http://127.0.0.1:3000/v1"
    assert dsh_env == "DSH_NEW_API_KEY"
    assert dsh_key == "sk-newapi-master"
    assert dsh_model == "gemini-3.6-flash"


def test_decision_key_pool_rotation_and_expected_output_size(tmp_path: Path) -> None:
    keys_seen: list[str] = []

    def dec_handler(request: httpx.Request) -> httpx.Response:
        k = request.headers.get("x-goog-api-key") or ""
        keys_seen.append(k)
        if k == "gem_key_1":
            return httpx.Response(429, headers={"Retry-After": "45"}, json={"error": "quota exhausted"})
        if k == "gem_key_2":
            return httpx.Response(401, json={"error": "invalid key"})
        return httpx.Response(
            200,
            json={
                "answers": {
                    "execution_mode": {"choice": "use_mcp_tools", "confidence": 0.96},
                    "allow_ui_cards": {"noul": 0.1},
                    "primary_intent": {"choice": "create_assignment", "confidence": 0.94},
                    "expected_output_size": {"choice": "long", "confidence": 0.92},
                    "needs_assignment_tool": {"noul": 0.95},
                    "needs_course_data": {"noul": 0.91},
                    "needs_schedule_data": {"noul": 0.72},
                }
            },
        )

    cfg = TeacherAgentConfig(
        api_key=None,
        base_url="http://127.0.0.1:3000/v1",
        model="claude-sonnet-5-5",
        timeout_sec=10.0,
        stand_now_iso="2026-12-02T08:00:00+09:00",
        tz_name="Asia/Yakutsk",
        database_url=get_test_pg_url(tmp_path / "gw_dec"),
        data_dir=tmp_path,
        presentations_dir=tmp_path / "pres",
        gemini_api_key="gem_key_1",
        gemini_api_keys=("gem_key_1", "gem_key_2", "gem_key_3"),
        gemini_decision_enabled=True,
    )
    router = GeminiDecisionRouter(config=cfg, http_transport=httpx.MockTransport(dec_handler))

    async def _never_fallback():  # pragma: no cover
        raise AssertionError("Should not fall back when key #3 works")

    td = asyncio.run(
        router.decide(
            message="Подготовь большой план практики по SQL JOIN на 90 минут",
            fallback_route_fn=_never_fallback,
            agent_mode="work",
        )
    )
    assert keys_seen == ["gem_key_1", "gem_key_2", "gem_key_3"]
    assert td.engine == "gemini_decision_1"
    assert td.expected_output_size == "long"

    st = router.key_pool.status()
    assert st["totalKeys"] == 3
    assert st["availableKeys"] == 1
    assert st["cooledDownKeys"] == 2
    assert st["totalRateLimited"] == 1
    # Полные секреты никогда не попадают в статус
    st_dump = json.dumps(st)
    assert "gem_key_1" not in st_dump and "gem_key_2" not in st_dump and "gem_key_3" not in st_dump


def test_same_model_retries_and_telemetry() -> None:
    telemetry = GatewayTelemetry()
    calls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content.decode("utf-8"))
        calls.append(str(body.get("model") or ""))
        if len(calls) == 1:
            return httpx.Response(429, headers={"retry-after": "0.1", "x-ratelimit-remaining-requests": "0"}, json={"error": "429"})
        if len(calls) == 2:
            return httpx.Response(503, json={"error": "503"})
        return httpx.Response(
            200,
            headers={"x-ratelimit-remaining-requests": "41", "x-ratelimit-remaining-tokens": "98000"},
            json={"choices": [{"message": {"role": "assistant", "content": "OK"}}]},
        )

    async def _no_sleep(_sec: float) -> None:
        return None

    async def _run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await post_chat_completions_same_model(
                client,
                url="http://127.0.0.1:3000/v1/chat/completions",
                headers={"Authorization": "Bearer sk-na", "Content-Type": "application/json"},
                payload={"model": "claude-sonnet-5-5", "messages": [{"role": "user", "content": "Привет"}]},
                max_retries=2,
                telemetry=telemetry,
                sleep_fn=_no_sleep,
            )

    resp = asyncio.run(_run())
    assert resp.status_code == 200
    assert calls == ["claude-sonnet-5-5", "claude-sonnet-5-5", "claude-sonnet-5-5"]
    snap = telemetry.snapshot()
    assert snap["totalRequests"] == 3
    assert snap["sameModelRetries"] == 2
    assert snap["rateLimitedCount"] == 1
    assert snap["lastRateLimitHeaders"]["x-ratelimit-remaining-requests"] == "41"


def test_stream_continuation_stitch_and_ai_py_newapi() -> None:
    assert dedupe_continuation_overlap("Запрос SELECT * FROM ", "SELECT * FROM students;") == "students;"
    assert dedupe_continuation_overlap("Привет, мир", "\nмир — это круто") == " — это круто"

    models_seen: list[str] = []
    attempt_no = {"n": 0}

    class _InterruptingStream(httpx.AsyncByteStream):
        def __init__(self, chunks: list[bytes], fail_after: bool = False) -> None:
            self._chunks = chunks
            self._fail_after = fail_after

        async def __aiter__(self) -> AsyncIterator[bytes]:
            for ch in self._chunks:
                yield ch
            if self._fail_after:
                raise httpx.RemoteProtocolError("upstream key exhausted mid-stream")

    def stream_handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content.decode("utf-8"))
        models_seen.append(str(body.get("model") or ""))
        attempt_no["n"] += 1
        n = attempt_no["n"]
        if n == 1:
            return httpx.Response(429, json={"error": "rate limit before first chunk"})
        if n == 2:
            sse_chunks = [
                b'data: {"choices":[{"delta":{"content":"SQL JOIN "}}]}\n\n',
                b'data: {"choices":[{"delta":{"content":"\xd1\x81\xd0\xbe\xd0\xb5\xd0\xb4\xd0\xb8\xd0\xbd\xd1\x8f\xd0\xb5\xd1\x82 \xd1\x82\xd0\xb0\xd0\xb1\xd0\xbb\xd0\xb8\xd1\x86\xd1\x8b"}}]}\n\n',
            ]
            return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, stream=_InterruptingStream(sse_chunks, fail_after=True))
        # Проверка, что передан весь накопленный текст в messages для продолжения
        msgs = body.get("messages") or []
        assert any("соединяет таблицы" in str(m.get("content") or "") for m in msgs)
        cont_chunks = [
            b'data: {"choices":[{"delta":{"content":"\xd1\x82\xd0\xb0\xd0\xb1\xd0\xbb\xd0\xb8\xd1\x86\xd1\x8b \xd0\xbf\xd0\xbe \xd0\xb2\xd0\xbd\xd0\xb5\xd1\x88\xd0\xbd\xd0\xb5\xd0\xbc\xd1\x83 "}}]}\n\n',
            b'data: {"choices":[{"delta":{"content":"\xd0\xba\xd0\xbb\xd1\x8e\xd1\x87\xd1\x83."},"finish_reason":"stop"}]}\n\n',
            b"data: [DONE]\n\n",
        ]
        return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, stream=_InterruptingStream(cont_chunks, fail_after=False))

    async def _run_ai_stream() -> str:
        cfg = AIConfig(
            provider="newapi",
            api_key="na-stream-key",
            model="claude-sonnet-5-5",
            model_complex="claude-sonnet-5-5",
            base_url="http://127.0.0.1:3000",
        )
        out: list[str] = []
        async with httpx.AsyncClient(transport=httpx.MockTransport(stream_handler)) as client:
            async for part in stream_ai_text(client, cfg, "Объясни SQL JOIN"):
                out.append(part)
        return "".join(out)

    text = asyncio.run(_run_ai_stream())
    assert text == "SQL JOIN соединяет таблицы по внешнему ключу."
    assert models_seen == ["claude-sonnet-5-5", "claude-sonnet-5-5", "claude-sonnet-5-5"]


def test_new_api_channel_monitor_alert_and_admin_endpoint(tmp_path: Path) -> None:
    alerts_sent: list[tuple[str, str]] = []

    class _FakeTelegram:
        async def notify_admin_alert(self, title: str, body: str) -> bool:
            alerts_sent.append((title, body))
            return True

    def chan_handler(req: httpx.Request) -> httpx.Response:
        assert req.headers.get("New-Api-User") == "7"
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "items": [
                        {"id": 1, "name": "gem-1", "key": "SUPER-SECRET-RAW-KEY-1", "status": 1, "models": "gemini-3.6-flash", "balance": 12.5, "used_quota": 500},
                        {"id": 2, "name": "gem-2", "key": "SUPER-SECRET-RAW-KEY-2", "status": 3, "models": "gemini-3.6-flash", "balance": 0.0, "used_quota": 10000},
                        {"id": 3, "name": "claude-1", "key": "SUPER-SECRET-RAW-KEY-3", "status": 3, "models": "claude-sonnet-5-5", "balance": 0.0, "used_quota": 50000},
                    ]
                },
            },
        )

    monitor = NewApiChannelMonitor(
        base_url="http://127.0.0.1:3000/v1",
        admin_token="adm-newapi",
        user_id="7",
        min_healthy_ratio=0.60,
        http_transport=httpx.MockTransport(chan_handler),
    )
    tg = _FakeTelegram()
    res1 = asyncio.run(monitor.check_and_alert(tg))
    assert res1["ok"] is True
    assert res1["totalChannels"] == 3
    assert res1["enabledChannels"] == 1
    assert res1["autoDisabledChannels"] == 2
    assert res1["models"]["claude-sonnet-5-5"]["lowStock"] is True
    assert res1["alertSent"] is True
    assert len(alerts_sent) == 1
    assert "SUPER-SECRET-RAW-KEY" not in json.dumps(res1)

    # Cooldown подавляет повторный алерт на втором тике
    res2 = asyncio.run(monitor.check_and_alert(tg))
    assert res2.get("alertSent") is not True
    assert len(alerts_sent) == 1

    # Проверяем эндпоинт /api/admin/ai-gateway
    settings = Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / "gw_admin"),
        admin_api_token="adm-secret-tok",
        admin_require_auth=True,
        ai=AIConfig(None, None, None, None, None),
        google=GoogleOAuthConfig(None, None),
    )
    app = create_api_app(settings)
    with TestClient(app) as client:
        assert client.get("/api/admin/ai-gateway").status_code == 401
        r_ok = client.get("/api/admin/ai-gateway", headers={"X-Admin-Token": "adm-secret-tok"})
        assert r_ok.status_code == 200
        body = r_ok.json()
        assert body["ok"] is True
        assert "gateway" in body and "telemetry" in body and "decisionKeyPool" in body and "channels" in body
