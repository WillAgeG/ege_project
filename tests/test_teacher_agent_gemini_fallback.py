"""Тесты строгой верности выбранной модели (без скрытой подмены GigaChat -> Gemini), каталога и резервных ASR/TTS/Embeddings."""

from __future__ import annotations

import asyncio
import base64
import io
import json
from pathlib import Path
import wave

import httpx
import pytest

from backend.teacher_agent.config import ModelEndpointSpec, TeacherAgentConfig, load_teacher_agent_config
from backend.teacher_agent.orchestrator import TeacherAgentOrchestrator
from backend.teacher_agent.seed import DEMO_OWNER_ID, seed_demo_stand
from backend.teacher_agent.store import TeacherAgentStore
from backend.teacher_agent.tools import TeacherAgentTools
from tests.pg_test_utils import get_test_pg_url


def _build_wav_bytes() -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x01" * 1600)
    return buf.getvalue()


def _make_multi_provider_cfg(
    tmp_path: Path,
    *,
    gemini_key: str | None = "gem_test_key",
    with_gemini_specs: bool = True,
) -> TeacherAgentConfig:
    specs: list[ModelEndpointSpec] = [
        ModelEndpointSpec(
            id="gigachat3",
            name="GigaChat 3",
            sub="10B-A1.8B",
            badge="Бесплатно",
            provider="gigachat",
            api_model="ai-sage/GigaChat3-10B-A1.8B",
            base_url="https://contest.ctai.dev/v1",
            api_key="rk_giga_test",
            tone="emerald",
            context_window=128_000,
        ),
        ModelEndpointSpec(
            id="claude-sonnet-5-5",
            name="Claude Sonnet 5.5",
            sub="Anthropic",
            badge="",
            provider="anthropic",
            api_model="claude-sonnet-5-5",
            base_url="https://api.onekey-ai.lol/v1",
            api_key="sk_onekey_test",
            tone="amber",
            context_window=1_000_000,
        ),
    ]
    if with_gemini_specs and gemini_key:
        specs.append(
            ModelEndpointSpec(
                id="gemini-3.5-flash-lite",
                name="Gemini 3.5 Flash Lite",
                sub="Google",
                badge="",
                provider="gemini",
                api_model="gemini-3.5-flash-lite",
                base_url="https://generativelanguage.googleapis.com/v1beta/openai",
                api_key=gemini_key,
                tone="violet",
                thinking_levels=("Low", "Medium", "High"),
                default_effort="Low",
                context_window=1_000_000,
            )
        )
    return TeacherAgentConfig(
        api_key="rk_giga_test",
        base_url="https://contest.ctai.dev/v1",
        model="ai-sage/GigaChat3-10B-A1.8B",
        timeout_sec=5.0,
        stand_now_iso="2026-12-02T08:00:00+09:00",
        tz_name="Asia/Yakutsk",
        database_url=get_test_pg_url(tmp_path / "ta_fb"),
        data_dir=tmp_path,
        presentations_dir=tmp_path / "pres",
        model_specs=tuple(specs),
        default_model_id="gigachat3",
        gemini_api_key=gemini_key,
        gemini_decision_enabled=False,
    )


def test_gemini_catalog_and_no_silent_model_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEACHER_AGENT_IGNORE_DOTENV", "1")
    monkeypatch.setenv("GIGACHAT_ENABLED", "1")
    monkeypatch.setenv("CONTEST_GIGACHAT_API_KEY", "giga-secret")
    monkeypatch.setenv("GEMINI_API_KEY", "gem-secret")

    cfg = load_teacher_agent_config()
    ids = {s.id for s in cfg.model_specs}
    assert {"gigachat3", "gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite", "gemma-4-31b-it"} <= ids
    gem_specs = [s for s in cfg.model_specs if s.provider == "gemini"]
    assert all(s.badge == "" for s in gem_specs)
    assert not hasattr(cfg, "resolve_gigachat_fallback_spec")
    assert not hasattr(TeacherAgentOrchestrator, "_annotate_fallback_result")

    # Когда GigaChat отключён, основным эмбеддингом становится gemini-embedding-2 по умолчанию
    monkeypatch.setenv("GIGACHAT_ENABLED", "0")
    cfg_no_giga = load_teacher_agent_config()
    assert cfg_no_giga.embeddings_model == "gemini-embedding-2"


@pytest.mark.parametrize("fail_mode", ["timeout", "http_503", "http_429"])
def test_strict_model_fidelity_no_silent_downgrade_on_failure(
    tmp_path: Path, fail_mode: str
) -> None:
    cfg = _make_multi_provider_cfg(tmp_path, gemini_key="gem_live_key")
    store = TeacherAgentStore(cfg.database_url, data_dir=cfg.data_dir)
    seed_demo_stand(store, reset=True, presentations_dir=cfg.presentations_dir)
    tools = TeacherAgentTools(store, cfg)

    calls: list[tuple[str, str]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        host = req.url.host
        if req.url.path.endswith("/chat/completions"):
            body = json.loads(req.content.decode("utf-8"))
            calls.append((host, str(body.get("model") or "")))
            if host == "contest.ctai.dev":
                if fail_mode == "timeout":
                    raise httpx.ConnectTimeout("GigaChat gateway unreachable", request=req)
                if fail_mode == "http_429":
                    return httpx.Response(429, json={"error": "rate limit"})
                return httpx.Response(503, json={"error": "upstream overloaded"})
            if host == "api.onekey-ai.lol":
                return httpx.Response(503, json={"error": "onekey down"})
            if host == "generativelanguage.googleapis.com":
                raise AssertionError("Gemini must NOT be called silently when another model was selected!")
        return httpx.Response(404)

    orch = TeacherAgentOrchestrator(tools, cfg, http_transport=httpx.MockTransport(handler))
    try:
        # 1. GigaChat 3 недоступен -> честная ошибка без подмены на Gemini 3.5 Flash Lite
        res = asyncio.run(
            orch.handle_message(
                message="Что у меня сегодня?",
                owner_id=DEMO_OWNER_ID,
                agent_mode="chat",
                model_id="gigachat3",
            )
        )
        assert res["ok"] is False
        assert "fallbackFrom" not in res
        assert ("contest.ctai.dev", "ai-sage/GigaChat3-10B-A1.8B") in calls
        assert all(host != "generativelanguage.googleapis.com" for host, _ in calls)

        # 2. Выбранная модель claude-sonnet-5-5 при сбое тоже НЕ подменяется на другую
        calls.clear()
        res_claude = asyncio.run(
            orch.handle_message(
                message="Что у меня сегодня?",
                owner_id=DEMO_OWNER_ID,
                agent_mode="chat",
                model_id="claude-sonnet-5-5",
            )
        )
        assert res_claude["ok"] is False
        assert "fallbackFrom" not in res_claude
        assert all(host != "generativelanguage.googleapis.com" for host, _ in calls)
    finally:
        store.close()


def test_gigachat_without_gemini_key_keeps_error_behavior(tmp_path: Path) -> None:
    cfg = _make_multi_provider_cfg(tmp_path, gemini_key=None, with_gemini_specs=False)
    store = TeacherAgentStore(cfg.database_url, data_dir=cfg.data_dir)
    seed_demo_stand(store, reset=True, presentations_dir=cfg.presentations_dir)
    tools = TeacherAgentTools(store, cfg)

    def timeout_handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timeout", request=req)

    orch = TeacherAgentOrchestrator(tools, cfg, http_transport=httpx.MockTransport(timeout_handler))
    try:
        res = asyncio.run(orch.handle_message(message="Что у меня сегодня?", owner_id=DEMO_OWNER_ID, model_id="gigachat3"))
        assert res["ok"] is False
        assert "таймаут" in (res.get("error") or "").lower()
    finally:
        store.close()


def test_dsh_worker_strict_model_fidelity_no_downgrade(tmp_path: Path) -> None:
    cfg = _make_multi_provider_cfg(tmp_path, gemini_key="gem_dsh_key")
    store = TeacherAgentStore(cfg.database_url, data_dir=cfg.data_dir)
    seed_demo_stand(store, reset=True, presentations_dir=cfg.presentations_dir)
    tools = TeacherAgentTools(store, cfg)

    seen_providers: list[str] = []

    class _FakeDshWorker:
        def is_unified_ready(self, cfg_obj: TeacherAgentConfig, model_id: str | None = None) -> bool:
            return True

        def has_persisted_session(self, owner_id: str, session_id: str) -> bool:
            return False

        def list_session_workspace_files(self, owner_id: str, session_id: str) -> list[str]:
            return []

        def cleanup_session(self, owner_id: str, session_id: str) -> None:
            return None

        async def run_agent_turn(self, **kwargs):
            spec = cfg.resolve_model_spec(kwargs.get("model_id"))
            prov = spec.provider if spec else "unknown"
            seen_providers.append(prov)
            return {"ok": False, "finishReason": "error", "error": "429 rate_limit", "durationMs": 120}

    def fail_if_called_handler(req: httpx.Request) -> httpx.Response:
        raise AssertionError(f"Silent fallback call triggered unexpectedly: {req.url}")

    orch = TeacherAgentOrchestrator(
        tools,
        cfg,
        http_transport=httpx.MockTransport(fail_if_called_handler),
        dsh_worker=_FakeDshWorker(),
    )
    try:
        res_file = asyncio.run(
            orch._run_dsh_harness_turn(
                message="Создай Word документ plan.docx по SQL JOIN",
                owner_id=DEMO_OWNER_ID,
                history=[],
                active_draft_id=None,
                selected_course=None,
                attachment_text=None,
                attachment_filename=None,
                request_id="req-f1",
                trace_id="tr-f1",
                agent_mode="work",
                model_id="gigachat3",
                session_id="dsh-strict",
            )
        )
        assert res_file["ok"] is False
        assert seen_providers == ["gigachat"]
        assert "fallbackFrom" not in res_file
        assert res_file["modelUsed"] == "ai-sage/GigaChat3-10B-A1.8B"
    finally:
        store.close()


def test_reserve_gemini_asr_tts_and_embeddings_failover(tmp_path: Path) -> None:
    cfg = _make_multi_provider_cfg(tmp_path, gemini_key="gem_media_key")
    store = TeacherAgentStore(cfg.database_url, data_dir=cfg.data_dir)
    seed_demo_stand(store, reset=True, presentations_dir=cfg.presentations_dir)
    tools = TeacherAgentTools(store, cfg)

    pcm_sample = b"\x01\x00\xff\x7f" * 400
    pcm_b64 = base64.b64encode(pcm_sample).decode("ascii")

    def media_handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "contest.ctai.dev":
            if req.url.path.endswith("/audio/transcriptions"):
                raise httpx.ConnectTimeout("GigaASR unreachable", request=req)
            if req.url.path.endswith("/audio/speech"):
                return httpx.Response(503, json={"error": "SaluteSpeech down"})
            if req.url.path.endswith("/embeddings"):
                raise httpx.ConnectTimeout("GigaEmbeddings unreachable", request=req)
        if req.url.host == "generativelanguage.googleapis.com":
            if "gemini-3.5-transcribe:generateContent" in req.url.path:
                return httpx.Response(
                    200,
                    json={"candidates": [{"content": {"parts": [{"text": "Какие у меня сегодня пары?"}]}}]},
                )
            if "gemini-3.8-flash-tts:generateContent" in req.url.path:
                return httpx.Response(
                    200,
                    json={"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "audio/L16;rate=24000", "data": pcm_b64}}]}}]},
                )
            if req.url.path.endswith("/openai/embeddings"):
                body = json.loads(req.content.decode("utf-8"))
                assert body["model"] == "gemini-embedding-2"
                return httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.1, 0.2, 0.3]}]})
        return httpx.Response(404)

    orch = TeacherAgentOrchestrator(tools, cfg, http_transport=httpx.MockTransport(media_handler))
    try:
        asr_res = asyncio.run(orch.transcribe_audio(audio_bytes=_build_wav_bytes()))
        assert asr_res["ok"] is True
        assert asr_res["provider"] == "gemini"
        assert asr_res["model"] == "gemini-3.5-transcribe"
        assert asr_res["fallbackFrom"] == "GigaChat/GigaASR"
        assert asr_res["text"] == "Какие у меня сегодня пары?"

        tts_wav = asyncio.run(orch.synthesize_speech(text="Привет, студенты!", response_format="wav"))
        assert tts_wav["ok"] is True
        assert tts_wav["provider"] == "gemini"
        assert tts_wav["model"] == "gemini-3.8-flash-tts"
        assert tts_wav["fallbackFrom"] == "GigaChat/SaluteSpeech"
        assert tts_wav["audio"][:4] == b"RIFF"

        tts_pcm = asyncio.run(orch.synthesize_speech(text="Привет!", response_format="pcm"))
        assert tts_pcm["ok"] is True
        assert tts_pcm["contentType"] == "audio/pcm"
        assert tts_pcm["audio"] == pcm_sample

        emb_res = asyncio.run(orch.create_embeddings(inputs="Расписание на сегодня"))
        assert emb_res["ok"] is True
        assert emb_res["provider"] == "gemini"
        assert emb_res["model"] == "gemini-embedding-2"
        assert emb_res["data"][0]["embedding"] == [0.1, 0.2, 0.3]
    finally:
        store.close()
