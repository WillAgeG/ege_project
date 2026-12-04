"""Тесты автоматического резерва GigaChat 3 через New-API (`via_gateway=True`) и богатых слайдов `export_presentation`."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import time

import httpx
from pptx import Presentation
import pytest

from backend.teacher_agent.assignment_generator import _call_json_llm
from backend.teacher_agent.config import ModelEndpointSpec, TeacherAgentConfig
from backend.teacher_agent.mcp_registry import list_mcp_tools
from backend.teacher_agent.orchestrator import TeacherAgentOrchestrator
from backend.teacher_agent.seed import DEMO_OWNER_ID, seed_demo_stand
from backend.teacher_agent.store import TeacherAgentStore
from backend.teacher_agent.tools import OPENAI_TOOL_SCHEMAS, TeacherAgentTools
from tests.pg_test_utils import get_test_pg_url, track_closeable


def _make_gateway_cfg(tmp_path: Path, *, with_gateway_reserves: bool = True) -> TeacherAgentConfig:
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
            via_gateway=False,
        ),
        ModelEndpointSpec(
            id="claude-sonnet-5-5",
            name="Claude Sonnet 5.5",
            sub="Anthropic",
            badge="",
            provider="anthropic",
            api_model="claude-sonnet-5-5",
            base_url="http://new-api.internal:3000/v1",
            api_key="sk_gw_test",
            tone="amber",
            context_window=1_000_000,
            via_gateway=with_gateway_reserves,
        ),
    ]
    if with_gateway_reserves:
        specs.extend(
            [
                ModelEndpointSpec(
                    id="gemini-3.5-flash-lite",
                    name="Gemini 3.5 Flash Lite",
                    sub="Google",
                    badge="",
                    provider="gemini",
                    api_model="gemini-3.5-flash-lite",
                    base_url="http://new-api.internal:3000/v1",
                    api_key="sk_gw_test",
                    tone="violet",
                    context_window=1_000_000,
                    via_gateway=True,
                ),
                ModelEndpointSpec(
                    id="deepseek-flash",
                    name="DeepSeek Flash",
                    sub="Быстрая",
                    badge="",
                    provider="deepseek",
                    api_model="deepseek-flash",
                    base_url="http://new-api.internal:3000/v1",
                    api_key="sk_gw_test",
                    tone="emerald",
                    context_window=128_000,
                    via_gateway=True,
                ),
            ]
        )
    else:
        specs.append(
            ModelEndpointSpec(
                id="deepseek-flash",
                name="DeepSeek Flash",
                sub="Быстрая",
                badge="",
                provider="deepseek",
                api_model="deepseek-flash",
                base_url="https://api.direct-non-gw.example/v1",
                api_key="sk_direct_test",
                tone="emerald",
                context_window=128_000,
                via_gateway=False,
            )
        )
    return TeacherAgentConfig(
        api_key="rk_giga_test",
        base_url="https://contest.ctai.dev/v1",
        model="ai-sage/GigaChat3-10B-A1.8B",
        timeout_sec=5.0,
        stand_now_iso="2026-12-03T10:00:00+09:00",
        tz_name="Asia/Yakutsk",
        database_url=get_test_pg_url(tmp_path / "ta_gw_fb"),
        data_dir=tmp_path,
        presentations_dir=tmp_path / "pres",
        model_specs=tuple(specs),
        default_model_id="gigachat3",
        gemini_decision_enabled=False,
        new_api_base_url="http://new-api.internal:3000/v1" if with_gateway_reserves else None,
        new_api_api_key="sk_gw_test" if with_gateway_reserves else None,
    )


@pytest.mark.parametrize("fail_mode", ["timeout", "http_503"])
def test_gigachat_loop_fails_over_to_new_api_gateway_reserve(tmp_path: Path, fail_mode: str) -> None:
    cfg = _make_gateway_cfg(tmp_path, with_gateway_reserves=True)
    store = TeacherAgentStore(cfg.database_url, data_dir=cfg.data_dir)
    track_closeable(store)
    seed_demo_stand(store, reset=True, presentations_dir=cfg.presentations_dir)
    tools = TeacherAgentTools(store, cfg)

    calls: list[tuple[str, str]] = []
    status_labels: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/chat/completions"):
            body = json.loads(req.content.decode("utf-8"))
            host = req.url.host
            model = str(body.get("model") or "")
            calls.append((host, model))
            if host == "contest.ctai.dev":
                if fail_mode == "timeout":
                    raise httpx.ConnectTimeout("TLS handshake timeout", request=req)
                return httpx.Response(503, json={"error": "service unavailable"})
            if host == "new-api.internal":
                return httpx.Response(
                    200,
                    json={
                        "choices": [
                            {
                                "index": 0,
                                "message": {
                                    "role": "assistant",
                                    "content": "Ответ сформирован через резервную модель DeepSeek Flash.",
                                },
                            }
                        ],
                        "usage": {"prompt_tokens": 120, "completion_tokens": 35, "total_tokens": 155},
                    },
                )
        return httpx.Response(404)

    orch = TeacherAgentOrchestrator(
        tools,
        cfg,
        http_transport=httpx.MockTransport(handler),
        enable_semantic_router=False,
    )
    res = asyncio.run(
        orch.handle_message(
            message="Объясни разницу между INNER JOIN и LEFT JOIN",
            owner_id=DEMO_OWNER_ID,
            agent_mode="chat",
            model_id="gigachat3",
            on_event=lambda ev: status_labels.append(str(ev.get("label") or "")) if ev.get("type") == "status" else None,
        )
    )
    assert res["ok"] is True
    assert res["fallbackFrom"] == "gigachat3"
    assert res["fallbackTo"] == "deepseek-flash"
    assert res["fallbackModelName"] == "DeepSeek Flash"
    assert "DeepSeek Flash" in res["reply"]
    assert ("contest.ctai.dev", "ai-sage/GigaChat3-10B-A1.8B") in calls
    assert ("new-api.internal", "deepseek-flash") in calls
    assert any("DeepSeek Flash" in lbl for lbl in status_labels)


def test_gigachat_backoff_routes_directly_to_gateway_reserve_instead_of_local_stub(tmp_path: Path) -> None:
    cfg = _make_gateway_cfg(tmp_path, with_gateway_reserves=True)
    store = TeacherAgentStore(cfg.database_url, data_dir=cfg.data_dir)
    track_closeable(store)
    seed_demo_stand(store, reset=True, presentations_dir=cfg.presentations_dir)
    tools = TeacherAgentTools(store, cfg)

    seen_models: list[str] = []

    class _FakeDshWorker:
        def is_unified_ready(self, cfg_obj, model_id=None, *, model_spec_override=None) -> bool:
            return True

        def has_persisted_session(self, owner_id: str, session_id: str) -> bool:
            return False

        def list_session_workspace_files(self, owner_id: str, session_id: str) -> list[str]:
            return []

        def cleanup_session(self, owner_id: str, session_id: str) -> None:
            return None

        async def run_agent_turn(self, **kwargs):
            seen_models.append(str(kwargs.get("model_id") or ""))
            turn_ctx = kwargs.get("turn_ctx")
            assert turn_ctx is not None
            assert turn_ctx.model_id == "deepseek-flash"
            return {
                "ok": True,
                "finalResponse": "Резервная модель отработала без локальной заглушки.",
                "provider": "deepseek",
                "dshWorker": {"model": "deepseek-flash"},
                "usage": {"totalTokens": 90, "inputTokens": 60, "outputTokens": 30},
            }

    orch = TeacherAgentOrchestrator(tools, cfg, dsh_worker=_FakeDshWorker(), enable_semantic_router=False)
    orch._llm_backoff_by_base["https://contest.ctai.dev/v1"] = time.monotonic() + 120.0

    res = asyncio.run(
        orch.handle_message(
            message="Сделай план практического занятия по индексам PostgreSQL",
            owner_id=DEMO_OWNER_ID,
            agent_mode="work",
            model_id="gigachat3",
        )
    )
    assert res["ok"] is True
    assert res["mode"] == "dsh_harness"
    assert res["fallbackFrom"] == "gigachat3"
    assert res["fallbackTo"] == "deepseek-flash"
    assert seen_models == ["deepseek-flash"]


def test_dsh_gigachat_timeout_fails_over_and_passes_model_id_in_turn_ctx(tmp_path: Path) -> None:
    cfg = _make_gateway_cfg(tmp_path, with_gateway_reserves=True)
    store = TeacherAgentStore(cfg.database_url, data_dir=cfg.data_dir)
    track_closeable(store)
    seed_demo_stand(store, reset=True, presentations_dir=cfg.presentations_dir)
    tools = TeacherAgentTools(store, cfg)

    seen: list[tuple[str, str | None]] = []

    class _FakeDshWorker:
        def is_unified_ready(self, cfg_obj, model_id=None, *, model_spec_override=None) -> bool:
            return True

        def has_persisted_session(self, owner_id: str, session_id: str) -> bool:
            return False

        def list_session_workspace_files(self, owner_id: str, session_id: str) -> list[str]:
            return []

        def cleanup_session(self, owner_id: str, session_id: str) -> None:
            return None

        async def run_agent_turn(self, **kwargs):
            mid = str(kwargs.get("model_id") or "")
            tctx = kwargs.get("turn_ctx")
            seen.append((mid, getattr(tctx, "model_id", None)))
            if mid == "gigachat3":
                return {
                    "ok": False,
                    "finishReason": "error",
                    "error": "TLS handshake timeout connecting to contest.ctai.dev",
                    "durationMs": 10002,
                }
            return {
                "ok": True,
                "finalResponse": "Собрал полноценную презентацию через DeepSeek Flash.",
                "provider": "deepseek",
                "dshWorker": {"model": mid},
                "usage": {"totalTokens": 240, "inputTokens": 140, "outputTokens": 100},
            }

    orch = TeacherAgentOrchestrator(tools, cfg, dsh_worker=_FakeDshWorker(), enable_semantic_router=False)
    res = asyncio.run(
        orch._run_dsh_harness_turn(
            message="Сделай слайды к этой практике",
            owner_id=DEMO_OWNER_ID,
            history=[],
            active_draft_id=None,
            selected_course=None,
            attachment_text=None,
            attachment_filename=None,
            request_id="req-dsh-fb",
            trace_id="tr-dsh-fb",
            agent_mode="work",
            model_id="gigachat3",
            session_id="work-dsh-fb",
        )
    )
    assert res["ok"] is True
    assert res["fallbackFrom"] == "gigachat3"
    assert res["fallbackTo"] == "deepseek-flash"
    assert seen == [("gigachat3", "gigachat3"), ("deepseek-flash", "deepseek-flash")]
    assert orch._llm_backoff_by_base.get("https://contest.ctai.dev/v1", 0.0) > time.monotonic()


def test_assignment_generator_json_llm_fails_over_from_gigachat_to_gateway_reserve(tmp_path: Path) -> None:
    cfg = _make_gateway_cfg(tmp_path, with_gateway_reserves=True)
    calls: list[tuple[str, str]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content.decode("utf-8"))
        calls.append((req.url.host, str(body.get("model") or "")))
        if req.url.host == "contest.ctai.dev":
            raise httpx.ConnectTimeout("contest down", request=req)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": json.dumps(
                                {
                                    "topics": [
                                        {"title": "Введение и схема таблиц", "minutes": 15},
                                        {"title": "INNER JOIN и ключи", "minutes": 25},
                                        {"title": "LEFT JOIN и NULL", "minutes": 30},
                                        {"title": "Практикум и разбор ошибок", "minutes": 20},
                                    ]
                                },
                                ensure_ascii=False,
                            ),
                        },
                    }
                ],
                "usage": {"prompt_tokens": 200, "completion_tokens": 110, "total_tokens": 310},
            },
        )

    parsed = asyncio.run(
        _call_json_llm(
            config=cfg,
            model_id="gigachat3",
            user_prompt="Составь план практики из 4 тем в JSON",
            http_transport=httpx.MockTransport(handler),
        )
    )
    assert isinstance(parsed, dict)
    assert len(parsed.get("topics") or []) == 4
    assert ("contest.ctai.dev", "ai-sage/GigaChat3-10B-A1.8B") in calls
    assert ("new-api.internal", "deepseek-flash") in calls


def test_paid_model_strict_fidelity_and_no_non_gateway_failover(tmp_path: Path) -> None:
    # 1. Платная модель (claude-sonnet-5-5) НЕ подменяется при 503
    cfg_gw = _make_gateway_cfg(tmp_path, with_gateway_reserves=True)
    store = TeacherAgentStore(cfg_gw.database_url, data_dir=cfg_gw.data_dir)
    track_closeable(store)
    seed_demo_stand(store, reset=True, presentations_dir=cfg_gw.presentations_dir)
    tools = TeacherAgentTools(store, cfg_gw)

    calls: list[str] = []

    def fail_paid(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/chat/completions"):
            body = json.loads(req.content.decode("utf-8"))
            calls.append(str(body.get("model") or ""))
            return httpx.Response(503, json={"error": "claude overloaded"})
        return httpx.Response(404)

    orch = TeacherAgentOrchestrator(
        tools,
        cfg_gw,
        http_transport=httpx.MockTransport(fail_paid),
        enable_semantic_router=False,
    )
    res_paid = asyncio.run(
        orch.handle_message(
            message="Привет",
            owner_id=DEMO_OWNER_ID,
            agent_mode="chat",
            model_id="claude-sonnet-5-5",
        )
    )
    assert res_paid["ok"] is False
    assert "fallbackFrom" not in res_paid
    assert set(calls) == {"claude-sonnet-5-5"}

    # 2. Без via_gateway=True прямой сторонний эндпоинт НЕ вызывается
    cfg_no_gw = _make_gateway_cfg(tmp_path / "nogw", with_gateway_reserves=False)
    tools2 = TeacherAgentTools(store, cfg_no_gw)
    hosts: list[str] = []

    def fail_direct(req: httpx.Request) -> httpx.Response:
        hosts.append(req.url.host)
        if req.url.host == "contest.ctai.dev":
            raise httpx.ConnectTimeout("timeout", request=req)
        raise AssertionError(f"Non-gateway host must not be called: {req.url.host}")

    orch2 = TeacherAgentOrchestrator(
        tools2,
        cfg_no_gw,
        http_transport=httpx.MockTransport(fail_direct),
        enable_semantic_router=False,
    )
    res_no_gw = asyncio.run(
        orch2.handle_message(
            message="Привет",
            owner_id=DEMO_OWNER_ID,
            agent_mode="chat",
            model_id="gigachat3",
        )
    )
    assert res_no_gw["ok"] is False
    assert hosts == ["contest.ctai.dev"]


def test_export_presentation_rich_slides_spec_schema_course_and_standalone(tmp_path: Path) -> None:
    # 1. Проверяем схему инструмента в MCP и OpenAI tool schemas
    mcp_tool = next(t for t in list_mcp_tools() if t["name"] == "export_presentation")
    props = mcp_tool["inputSchema"]["properties"]
    assert "slides_spec" in props
    assert "tone" in props
    assert mcp_tool["inputSchema"]["required"] == ["topic"]

    oa_tool = next(t for t in OPENAI_TOOL_SCHEMAS if t["function"]["name"] == "export_presentation")
    assert "slides_spec" in oa_tool["function"]["parameters"]["properties"]

    # 2. Проверяем сборку богатой презентации через dispatch_tool (курс + автономно)
    cfg = _make_gateway_cfg(tmp_path, with_gateway_reserves=True)
    store = TeacherAgentStore(cfg.database_url, data_dir=cfg.data_dir)
    track_closeable(store)
    seed_demo_stand(store, reset=True, presentations_dir=cfg.presentations_dir)
    tools = TeacherAgentTools(store, cfg)

    dense_md = "\n\n".join(
        [
            f"### Блок {i}\nПодробное объяснение важного аспекта #{i} при проектировании реляционных запросов, "
            "обработке NULL, выборе индексов и анализе планов выполнения EXPLAIN ANALYZE."
            for i in range(1, 10)
        ]
    )
    rich_slides = [
        {
            "layout": "cover",
            "badge": "ПРАКТИКУМ",
            "title": "SQL JOIN: объединение таблиц и анализ NULL",
            "bullets": ["Группа ИС-21 · 90 минут", "Теория, разбор кейсов и практика"],
            "notes": "Начать с мотивационного примера из учебной БД.",
        },
        {
            "layout": "agenda",
            "title": "План практического занятия",
            "bullets": [
                "1. Схема таблиц students и enrollments (15 мин)",
                "2. INNER JOIN vs LEFT JOIN (25 мин)",
                "3. Самостоятельная практика на стенде (40 мин)",
                "4. Типовые ошибки и выдача ДЗ (10 мин)",
            ],
        },
        {
            "layout": "content",
            "title": "Сравнение видов JOIN",
            "content_md": "Выбор типа соединения зависит от того, нужно ли сохранять строки без совпадения.",
            "table": {
                "headers": ["Тип JOIN", "Строки без пары", "Типичный сценарий"],
                "rows": [
                    ["INNER JOIN", "Отбрасываются", "Только записанные студенты"],
                    ["LEFT JOIN", "Сохраняются с NULL", "Поиск студентов без курсов"],
                ],
            },
            "code": "SELECT s.name, e.course_id\nFROM students s\nLEFT JOIN enrollments e ON e.student_id = s.id;",
            "code_lang": "sql",
            "callout": {
                "title": "Частая ошибка",
                "text": "Условие по правой таблице в WHERE превращает LEFT JOIN в INNER JOIN.",
                "tone": "amber",
            },
            "notes": "Показать на доске, куда попадает NULL при фильтрации в WHERE vs ON.",
        },
        {
            "layout": "content",
            "title": "Подробные методические рекомендации",
            "content_md": dense_md,
        },
        {
            "layout": "summary",
            "title": "Итоги занятия и домашнее задание",
            "bullets": [
                "Сдать файл .sql с двумя запросами и пояснением",
                "Шкала оценивания: 6 + 4 = 10 баллов",
            ],
        },
    ]

    # 2a. С привязкой к существующему курсу
    res_course = tools.dispatch_tool(
        "export_presentation",
        {
            "course_id": "db",
            "group_name": "ИС-21",
            "topic": "SQL JOIN и анализ NULL",
            "tone": "emerald",
            "slides_spec": rich_slides,
        },
        owner_id=DEMO_OWNER_ID,
        request_id="req-rich-pptx-1",
        trace_id="tr-rich-pptx-1",
    )
    assert res_course["ok"] is True
    pres = res_course["presentation"]
    # Благодаря автопагинации плотного слайда слайдов строго больше исходных 5
    assert pres["slideCount"] > len(rich_slides)
    pptx_path = Path(pres["filePath"])
    assert pptx_path.is_file() and pptx_path.stat().st_size > 15000

    prs = Presentation(str(pptx_path))
    assert len(prs.slides) == pres["slideCount"]
    has_table = any(shape.has_table for slide in prs.slides for shape in slide.shapes)
    assert has_table is True
    all_text = "\n".join(
        shape.text_frame.text
        for slide in prs.slides
        for shape in slide.shapes
        if shape.has_text_frame
    )
    assert "LEFT JOIN enrollments" in all_text
    assert "Частая ошибка" in all_text
    assert "Блок 9" in all_text
    # Проверяем заметки преподавателя на титульном и контентном слайдах
    notes_texts = [
        (slide.notes_slide.notes_text_frame.text or "")
        for slide in prs.slides
        if slide.has_notes_slide
    ]
    assert any("мотивационного примера" in n for n in notes_texts)
    assert any("WHERE vs ON" in n for n in notes_texts)

    # 2b. Автономный экспорт без course_id (например, по загруженному файлу)
    res_standalone = tools.dispatch_tool(
        "export_presentation",
        {
            "topic": "Введение в машинное обучение",
            "tone": "violet",
            "slides_spec": [
                {"layout": "cover", "title": "Введение в ML", "bullets": ["Обзор задач классификации и регрессии"]},
                {"layout": "content", "title": "Метрики качества", "bullets": ["Accuracy", "Precision / Recall", "ROC-AUC"]},
                {"layout": "summary", "title": "Выводы", "bullets": ["Выбор метрики зависит от дисбаланса классов"]},
            ],
        },
        owner_id=DEMO_OWNER_ID,
        request_id="req-rich-pptx-2",
        trace_id="tr-rich-pptx-2",
    )
    assert res_standalone["ok"] is True
    p2 = res_standalone["presentation"]
    assert p2["courseId"] == "custom"
    assert p2["slideCount"] == 3
    assert Path(p2["filePath"]).is_file()


def test_all_four_free_gigachat_models_pricing_normalization_and_unlock() -> None:
    """Все 4 модели линейки GigaChat имеют отдельные канонические ID, цену 0 и открыты на тарифе free."""
    from backend.teacher_agent.dsh_events import (
        get_model_price_rub,
        get_model_price_usd,
        normalize_model_price_id,
    )
    from backend.teacher_agent.model_catalog import infer_model_metadata
    from backend.teacher_agent.subscriptions import is_model_free_quota, is_model_unlocked

    pairs = [
        ("gigachat3", "ai-sage/GigaChat3-10B-A1.8B", "GigaChat 3"),
        ("gigachat3-pro", "GigaChat/GigaChat-3-Pro", "GigaChat 3 Pro"),
        ("gigachat3.5-432b", "ai-sage/GigaChat3.5-432B-A28B", "GigaChat 3.5"),
        ("gigachat4-37b", "GigaChat/GigaChat-4-37B-A3", "GigaChat 4"),
    ]
    for canon_id, api_model, expected_name in pairs:
        assert normalize_model_price_id(canon_id) == canon_id
        assert normalize_model_price_id(api_model) == canon_id
        assert get_model_price_usd(canon_id) == (0.0, 0.0, 0.0)
        assert get_model_price_usd(api_model) == (0.0, 0.0, 0.0)
        assert get_model_price_rub(canon_id) == (0.0, 0.0, 0.0)
        assert get_model_price_rub(api_model) == (0.0, 0.0, 0.0)
        assert is_model_unlocked(canon_id, "free") is True
        assert is_model_unlocked(api_model, "free") is True
        assert is_model_free_quota(canon_id) is True
        assert is_model_free_quota(api_model) is True
        meta = infer_model_metadata(canon_id)
        assert meta["provider"] == "gigachat"
        assert meta["badge"] == "Бесплатно"
        assert meta["required_plan"] == "free"
        assert meta["name"] == expected_name


def test_gigachat3_pro_http_502_failover_preserves_source_id_and_does_not_poison_host_backoff(
    tmp_path: Path,
) -> None:
    """HTTP 502 на GigaChat 3 Pro переключает ход на резерв с fallbackFrom='gigachat3-pro' без блокировки всего хоста."""
    base_cfg = _make_gateway_cfg(tmp_path, with_gateway_reserves=True)
    extra_specs = (
        base_cfg.model_specs[0],
        ModelEndpointSpec(
            id="gigachat3-pro",
            name="GigaChat 3 Pro",
            sub="Сбер",
            badge="Бесплатно",
            provider="gigachat",
            api_model="GigaChat/GigaChat-3-Pro",
            base_url="https://contest.ctai.dev/v1",
            api_key="test-giga-key",
            tone="emerald",
            thinking_levels=(),
            default_effort="",
            context_window=128_000,
            via_gateway=False,
        ),
        *base_cfg.model_specs[1:],
    )
    cfg = TeacherAgentConfig(
        **{**base_cfg.__dict__, "model_specs": extra_specs},
    )
    store = TeacherAgentStore(cfg.database_url, data_dir=cfg.data_dir)
    track_closeable(store)
    seed_demo_stand(store, reset=True, presentations_dir=cfg.presentations_dir)
    tools = TeacherAgentTools(store, cfg)

    calls: list[tuple[str, str]] = []
    status_labels: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/chat/completions"):
            body = json.loads(req.content.decode("utf-8"))
            host = req.url.host
            model = str(body.get("model") or "")
            calls.append((host, model))
            if host == "contest.ctai.dev" and model == "GigaChat/GigaChat-3-Pro":
                return httpx.Response(502, json={"error": "bad gateway"})
            if host == "new-api.internal":
                return httpx.Response(
                    200,
                    json={
                        "choices": [
                            {
                                "index": 0,
                                "message": {
                                    "role": "assistant",
                                    "content": "Резерв для GigaChat 3 Pro сработал.",
                                },
                            }
                        ],
                        "usage": {"prompt_tokens": 50, "completion_tokens": 20, "total_tokens": 70},
                    },
                )
        return httpx.Response(404)

    orch = TeacherAgentOrchestrator(
        tools,
        cfg,
        http_transport=httpx.MockTransport(handler),
        enable_semantic_router=False,
    )
    res = asyncio.run(
        orch.handle_message(
            message="Кратко объясни что такое нормализация БД",
            owner_id=DEMO_OWNER_ID,
            agent_mode="chat",
            model_id="gigachat3-pro",
            on_event=lambda ev: status_labels.append(str(ev.get("label") or "")) if ev.get("type") == "status" else None,
        )
    )
    assert res["ok"] is True
    assert res["fallbackFrom"] == "gigachat3-pro"
    assert res["fallbackTo"] == "deepseek-flash"
    assert ("contest.ctai.dev", "GigaChat/GigaChat-3-Pro") in calls
    assert ("new-api.internal", "deepseek-flash") in calls
    assert any("GigaChat 3 Pro" in lbl and "DeepSeek Flash" in lbl for lbl in status_labels)
    assert "https://contest.ctai.dev/v1" not in orch._llm_backoff_by_base
