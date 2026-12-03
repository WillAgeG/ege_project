"""Тесты Rust-рендеринга графиков Vega-Lite (`vl-convert-python`), MCP `render_chart`, роутинга и HTTP-выдачи."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import httpx
import pytest

from backend.config import Settings
from backend.main import create_app
from backend.teacher_agent.chart_render import _sanitize_svg, render_vegalite_chart
from backend.teacher_agent.config import ModelEndpointSpec, TeacherAgentConfig
from backend.teacher_agent.decision_router import (
    GeminiDecisionRouter,
    _is_chart_request,
    decision_from_semantic_route,
)
from backend.teacher_agent.mcp_registry import DISPATCH_ALLOWED_TOOL_NAMES, READ_ONLY_TOOL_NAMES
from backend.teacher_agent.orchestrator import TeacherAgentOrchestrator
from backend.teacher_agent.seed import DEMO_OWNER_ID, seed_demo_stand
from backend.teacher_agent.semantic_router import RouteDecision
from backend.teacher_agent.store import TeacherAgentStore
from backend.teacher_agent.tools import TeacherAgentTools
from tests.pg_test_utils import get_test_pg_url, track_closeable


def _make_cfg(tmp_path: Path, **overrides: object) -> TeacherAgentConfig:
    dsn = get_test_pg_url(tmp_path / "ta_charts")
    base_kw: dict[str, object] = {
        "api_key": "rk_test",
        "base_url": "https://contest.ctai.dev/v1",
        "model": "ai-sage/GigaChat3-10B-A1.8B",
        "timeout_sec": 15.0,
        "stand_now_iso": "2026-12-03T12:00:00+09:00",
        "tz_name": "Asia/Yakutsk",
        "database_url": dsn,
        "data_dir": tmp_path,
        "presentations_dir": tmp_path / "pres",
        "gemini_api_key": "gem_test_key",
        "gemini_decision_model": "gemini-decision-1",
        "gemini_decision_enabled": True,
    }
    base_kw.update(overrides)
    return TeacherAgentConfig(**base_kw)  # type: ignore[arg-type]


def test_render_vegalite_png_svg_shorthand_and_security() -> None:
    # 1. Полная Vega-Lite v5 спецификация с кириллицей -> PNG
    full_spec = {
        "$schema": "https://vega.github.io/schema/vega-lite/v5.json",
        "data": {
            "values": [
                {"Месяц": "Январь", "Баллы": 74},
                {"Месяц": "Февраль", "Баллы": 81},
                {"Месяц": "Март", "Баллы": 89},
            ]
        },
        "mark": "bar",
        "encoding": {
            "x": {"field": "Месяц", "type": "nominal"},
            "y": {"field": "Баллы", "type": "quantitative"},
        },
    }
    res_png = render_vegalite_chart(title="Прогресс ЕГЭ по месяцам", spec=full_spec, fmt="png")
    assert res_png["ok"] is True
    assert res_png["ext"] == "png"
    assert res_png["mimeType"] == "image/png"
    assert res_png["engine"] == "vl-convert-rust"
    assert res_png["bytes"][:8] == b"\x89PNG\r\n\x1a\n"
    assert res_png["sizeBytes"] > 2000

    # 2. Упрощённый режим (line, bar, pie, donut, scatter) + SVG
    sample_rows = [
        {"Категория": "Алгебра", "Доля": 45},
        {"Категория": "Геометрия", "Доля": 30},
        {"Категория": "Теория вероятностей", "Доля": 25},
    ]
    for ctype in ("bar", "line", "pie", "donut"):
        r_png = render_vegalite_chart(
            title=f"Диаграмма ({ctype})",
            chart_type=ctype,
            data=sample_rows,
            x_field="Категория",
            y_field="Доля",
            fmt="png",
        )
        assert r_png["bytes"][:8] == b"\x89PNG\r\n\x1a\n"

    r_svg = render_vegalite_chart(
        title="Распределение баллов",
        chart_type="scatter",
        data=[{"Часы": 2, "Балл": 62}, {"Часы": 5, "Балл": 84}, {"Часы": 8, "Балл": 96}],
        x_field="Часы",
        y_field="Балл",
        fmt="svg",
    )
    svg_txt = r_svg["bytes"].decode("utf-8")
    assert r_svg["ext"] == "svg"
    assert r_svg["mimeType"] == "image/svg+xml"
    assert "<svg" in svg_txt and "Распределение баллов" in svg_txt

    # 3. Защита от SSRF: data.url запрещён
    with pytest.raises(ValueError, match="data.url|URL"):
        render_vegalite_chart(
            title="SSRF тест",
            spec={
                "data": {"url": "http://169.254.169.254/latest/meta-data/"},
                "mark": "bar",
                "encoding": {"x": {"field": "a"}, "y": {"field": "b"}},
            },
        )

    # 4. Санитайзер SVG вырезает <script> и обработчики событий
    dirty_svg = '<svg onload="alert(1)"><script>alert(2)</script><a href="javascript:evil()"><rect/></a></svg>'
    clean_svg = _sanitize_svg(dirty_svg)
    assert "<script" not in clean_svg.lower()
    assert "onload" not in clean_svg.lower()
    assert "javascript:" not in clean_svg.lower()


def test_chart_decision_router_gating_and_timetable_guard(tmp_path: Path) -> None:
    assert "render_chart" in READ_ONLY_TOOL_NAMES
    assert "render_chart" in DISPATCH_ALLOWED_TOOL_NAMES

    assert _is_chart_request("Построй столбчатую диаграмму продаж по месяцам") is True
    assert _is_chart_request("Визуализируй данные таблицы по расходам") is True
    assert _is_chart_request("Какой у меня график занятий на неделю?") is False
    assert _is_chart_request("Покажи график работы преподавателей") is False

    low_route = RouteDecision("smalltalk", None, None, 0.45, 0.1, 0.45, "low", "lexical_fallback", {})
    # 1. Офлайн fallback: график -> render_chart в обоих режимах (chat и work)
    for mode in ("chat", "work"):
        d_ch = decision_from_semantic_route(
            low_route,
            message="Построй столбчатую диаграмму продаж: Янв 100, Фев 150, Мар 210",
            agent_mode=mode,
        )
        assert d_ch.primary_intent == "chart_render"
        assert "render_chart" in d_ch.allowed_tool_names

    # 2. Гибридный запрос: интернет + график -> одновременно web_search и render_chart!
    d_combo = decision_from_semantic_route(
        low_route,
        message="Найди в интернете курс доллара за год и построй график",
        agent_mode="chat",
    )
    assert "web_search" in d_combo.allowed_tool_names
    assert "render_chart" in d_combo.allowed_tool_names

    # 3. «График занятий» НЕ считается графиком данных
    sched_route = RouteDecision("schedule", "show_schedule_card", "@расписание", 0.9, 0.3, 0.9, "high", "lexical_fallback", {})
    d_sched = decision_from_semantic_route(
        sched_route,
        message="Какой у меня график занятий на неделю?",
        agent_mode="chat",
    )
    assert d_sched.primary_intent == "schedule_view"
    assert "render_chart" not in d_sched.allowed_tool_names

    # 4. Gemini Decision 1 гейтинг
    cfg = _make_cfg(tmp_path)

    def dec_handler(req: httpx.Request) -> httpx.Response:
        del req
        return httpx.Response(
            200,
            json={
                "answers": {
                    "execution_mode": {"choice": "use_mcp_tools", "confidence": 0.95},
                    "primary_intent": {"choice": "chart_render", "confidence": 0.95},
                    "needs_chart_tool": {"noul": 0.96},
                }
            },
        )

    router = GeminiDecisionRouter(config=cfg, http_transport=httpx.MockTransport(dec_handler))

    async def _fb() -> RouteDecision:
        return low_route

    d_live = asyncio.run(
        router.decide(
            message="Нарисуй круговую диаграмму бюджета",
            fallback_route_fn=_fb,
            agent_mode="chat",
        )
    )
    assert d_live.engine == "gemini_decision_1"
    assert d_live.primary_intent == "chart_render"
    assert d_live.allowed_tool_names == ("render_chart",)


def test_orchestrator_render_chart_end_to_end_chat_mode(tmp_path: Path) -> None:
    spec = ModelEndpointSpec(
        id="test-chart-llm",
        name="Test Chart",
        sub="High",
        badge="",
        provider="newapi",
        api_model="test-chart-llm",
        base_url="https://contest.ctai.dev/v1",
        api_key="rk_test",
        context_window=200_000,
    )
    cfg = _make_cfg(tmp_path, model_specs=(spec,), default_model_id="test-chart-llm")
    store = track_closeable(TeacherAgentStore(cfg.database_url, data_dir=tmp_path))
    seed_demo_stand(store, reset=True, presentations_dir=cfg.presentations_dir, owner_id=DEMO_OWNER_ID)
    tools = TeacherAgentTools(store, cfg)

    calls: list[dict[str, Any]] = []

    def decision_handler(req: httpx.Request) -> httpx.Response:
        del req
        return httpx.Response(
            200,
            json={
                "answers": {
                    "execution_mode": {"choice": "use_mcp_tools", "confidence": 0.96},
                    "primary_intent": {"choice": "chart_render", "confidence": 0.96},
                    "needs_chart_tool": {"noul": 0.97},
                }
            },
        )

    def llm_handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content.decode("utf-8"))
        calls.append(body)
        if len(calls) == 1:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": "",
                                "tool_calls": [
                                    {
                                        "id": "call_ch_1",
                                        "type": "function",
                                        "function": {
                                            "name": "render_chart",
                                            "arguments": json.dumps(
                                                {
                                                    "title": "Выручка по кварталам",
                                                    "chart_type": "bar",
                                                    "data": [
                                                        {"Квартал": "Q1", "Млн ₽": 1.4},
                                                        {"Квартал": "Q2", "Млн ₽": 2.1},
                                                        {"Квартал": "Q3", "Млн ₽": 2.9},
                                                    ],
                                                    "x_field": "Квартал",
                                                    "y_field": "Млн ₽",
                                                    "format": "png",
                                                },
                                                ensure_ascii=False,
                                            ),
                                        },
                                    }
                                ],
                            }
                        }
                    ],
                    "usage": {"prompt_tokens": 200, "completion_tokens": 60, "total_tokens": 260},
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "Построил столбчатую диаграмму выручки по кварталам — виден устойчивый рост от Q1 к Q3.",
                        }
                    }
                ],
                "usage": {"prompt_tokens": 260, "completion_tokens": 30, "total_tokens": 290},
            },
        )

    orch = TeacherAgentOrchestrator(
        tools,
        cfg,
        http_transport=httpx.MockTransport(llm_handler),
        decision_http_transport=httpx.MockTransport(decision_handler),
    )
    res = asyncio.run(
        orch.handle_message(
            message="Построй график выручки по кварталам: Q1 1.4, Q2 2.1, Q3 2.9",
            owner_id=DEMO_OWNER_ID,
            agent_mode="chat",
            model_id="test-chart-llm",
        )
    )
    assert res["ok"] is True
    assert "render_chart" in (res.get("toolsCalled") or [])
    gfiles = res.get("generatedFiles") or []
    assert len(gfiles) == 1
    assert gfiles[0]["ext"] == "png"
    assert gfiles[0]["downloadUrl"].startswith("/api/teacher-agent/files/chart-")
    assert any(b.get("type") == "generated_file" for b in (res.get("uiBlocks") or []))
    # Артефакт виден в списке «Мои файлы»
    arts = store.list_user_artifacts(DEMO_OWNER_ID)
    assert any(a["id"] == gfiles[0]["id"] for a in arts)


def test_http_chart_artifact_download_and_isolation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CONTEST_GIGACHAT_API_KEY", raising=False)
    monkeypatch.delenv("GIGACHAT_API_KEY", raising=False)
    settings = Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / "app_chart"),
        env="development",
        dev_demo_mode=False,
    )
    app = create_app(settings)
    with TestClient(app) as client_a, TestClient(app) as client_b:
        ra = client_a.post(
            "/api/auth/register",
            json={"username": "chart_owner", "password": "secret123", "displayName": "Ольга", "role": "tutor"},
        )
        rb = client_b.post(
            "/api/auth/register",
            json={"username": "chart_other", "password": "secret123", "displayName": "Иван", "role": "tutor"},
        )
        assert ra.status_code == 200 and rb.status_code == 200
        owner_a = f"user-{int(ra.json()['user']['id'])}"

        tools = app.state.teacher_agent_tools
        ch_res = tools.render_chart(
            owner_id=owner_a,
            title="Средний балл групп",
            chart_type="bar",
            data=[{"Группа": "ПИ-21", "Балл": 82}, {"Группа": "ПИ-22", "Балл": 91}],
            x_field="Группа",
            y_field="Балл",
            fmt="png",
        )
        assert ch_res["ok"] is True
        dl_url = ch_res["generatedFiles"][0]["downloadUrl"]

        # Владелец получает валидный PNG по ?inline=1
        r_ok = client_a.get(f"{dl_url}?inline=1")
        assert r_ok.status_code == 200
        assert r_ok.headers["content-type"].startswith("image/png")
        assert r_ok.content[:8] == b"\x89PNG\r\n\x1a\n"

        # Чужой пользователь получает 403
        r_forbid = client_b.get(f"{dl_url}?inline=1")
        assert r_forbid.status_code == 403
