"""Тесты гибридного веб-поиска, SSRF-защиты, Gemini Decision 1 гейтинга и интеграции с оркестратором."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import socket

import httpx

from backend.teacher_agent.config import ModelEndpointSpec, TeacherAgentConfig
from backend.teacher_agent.decision_router import (
    GeminiDecisionRouter,
    decision_from_semantic_route,
)
from backend.teacher_agent.dsh_mcp_bridge import _compact_tool_result_for_llm
from backend.teacher_agent.mcp_registry import DISPATCH_ALLOWED_TOOL_NAMES, READ_ONLY_TOOL_NAMES
from backend.teacher_agent.orchestrator import TeacherAgentOrchestrator
from backend.teacher_agent.orchestrator_helpers import _merge_sources, _needs_auto_grounding
from backend.teacher_agent.seed import DEMO_OWNER_ID, seed_demo_stand
from backend.teacher_agent.semantic_router import RouteDecision
from backend.teacher_agent.store import TeacherAgentStore
from backend.teacher_agent.tools import TeacherAgentTools
from backend.teacher_agent.ui_blocks import collect_ui_blocks_and_artifacts, merge_sources
from backend.teacher_agent.web_search import HybridWebSearchClient
from tests.pg_test_utils import get_test_pg_url, track_closeable


def _make_cfg(tmp_path: Path, **overrides: object) -> TeacherAgentConfig:
    dsn = get_test_pg_url(tmp_path / "ta_web")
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
        "web_search_enabled": True,
        "web_search_timeout_sec": 5.0,
        "web_search_cache_ttl_sec": 900,
    }
    base_kw.update(overrides)
    return TeacherAgentConfig(**base_kw)  # type: ignore[arg-type]


def test_gemini_decision_1_web_search_gating_chat_and_work(tmp_path: Path) -> None:
    assert "web_search" in READ_ONLY_TOOL_NAMES
    assert "web_fetch" in READ_ONLY_TOOL_NAMES
    assert "web_search" in DISPATCH_ALLOWED_TOOL_NAMES
    assert "web_fetch" in DISPATCH_ALLOWED_TOOL_NAMES

    cfg = _make_cfg(tmp_path)

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content.decode("utf-8"))
        txt = body["input"].lower()
        if "баратраума" in txt or "обновление" in txt:
            return httpx.Response(
                200,
                json={
                    "answers": {
                        "execution_mode": {"choice": "use_mcp_tools", "confidence": 0.94},
                        "allow_ui_cards": {"noul": 0.04},
                        "primary_intent": {
                            "choice": "web_search",
                            "confidence": 0.95,
                            "probabilities": {"web_search": 0.95},
                        },
                        "needs_web_search": {"noul": 0.96},
                    }
                },
            )
        if "консервативный веб" in txt:
            return httpx.Response(
                200,
                json={
                    "answers": {
                        "execution_mode": {"choice": "chat_only", "confidence": 0.72},
                        "primary_intent": {"choice": "general_chat", "confidence": 0.70},
                        "needs_web_search": {"noul": 0.85},
                    }
                },
            )
        return httpx.Response(
            200,
            json={
                "answers": {
                    "execution_mode": {"choice": "chat_only", "confidence": 0.96},
                    "primary_intent": {"choice": "general_chat", "confidence": 0.96},
                    "needs_web_search": {"noul": 0.02},
                }
            },
        )

    router = GeminiDecisionRouter(config=cfg, http_transport=httpx.MockTransport(handler))

    async def fallback_route() -> RouteDecision:
        return RouteDecision("smalltalk", None, None, 0.5, 0.2, 0.5, "low", "lexical_fallback", {})

    for mode in ("chat", "work"):
        d_web = asyncio.run(
            router.decide(
                message="В баратраума вышло обновление опиши его",
                fallback_route_fn=fallback_route,
                agent_mode=mode,
            )
        )
        assert d_web.engine == "gemini_decision_1"
        assert d_web.primary_intent == "web_search"
        assert d_web.is_chat_only() is False
        assert d_web.allowed_tool_names == ("web_search", "web_fetch")

    d_cons = asyncio.run(
        router.decide(
            message="Консервативный веб-запрос",
            fallback_route_fn=fallback_route,
            agent_mode="chat",
        )
    )
    assert d_cons.is_chat_only() is False
    assert d_cons.allowed_tool_names == ("web_search", "web_fetch")

    for static_msg in ("Привет, как дела?", "Объясни теорему Пифагора"):
        d_chat = asyncio.run(
            router.decide(
                message=static_msg,
                fallback_route_fn=fallback_route,
                agent_mode="chat",
            )
        )
        assert d_chat.is_chat_only() is True
        assert d_chat.allowed_tool_names == ()


def test_offline_fallback_web_search_heuristic() -> None:
    low_route = RouteDecision("smalltalk", None, None, 0.55, 0.1, 0.55, "low", "lexical_fallback", {})

    for q in (
        "В баратраума вышло обновление опиши его",
        "Какой сегодня курс доллара?",
        "Прочитай https://store.steampowered.com/news/app/602960",
    ):
        d = decision_from_semantic_route(low_route, message=q, agent_mode="chat")
        assert d.primary_intent == "web_search", q
        assert d.is_chat_only() is False, q
        assert d.allowed_tool_names == ("web_search", "web_fetch"), q
        assert _needs_auto_grounding(q, None, {"toolsCalled": []}, agent_mode="chat", route=d.to_route_decision()) is False

    d_hi = decision_from_semantic_route(
        RouteDecision("smalltalk", None, None, 0.9, 0.4, 0.9, "high", "lexical_fallback", {}),
        message="Привет, как дела?",
        agent_mode="chat",
    )
    assert d_hi.primary_intent == "general_chat"
    assert d_hi.is_chat_only() is True
    assert d_hi.allowed_tool_names == ()

    d_sched = decision_from_semantic_route(
        RouteDecision("schedule", "show_schedule_card", "@расписание", 0.9, 0.4, 0.9, "high", "lexical_fallback", {}),
        message="Какие пары у меня сегодня?",
        agent_mode="chat",
    )
    assert d_sched.primary_intent == "schedule_view"
    assert "web_search" not in d_sched.allowed_tool_names

    d_gdrive = decision_from_semantic_route(
        low_route,
        message="Прочитай файл из Google Drive https://docs.google.com/document/d/abc123",
        agent_mode="chat",
    )
    assert d_gdrive.primary_intent == "remote_files"
    assert "web_search" not in d_gdrive.allowed_tool_names


def test_hybrid_web_search_cascade_and_ttl_cache(tmp_path: Path) -> None:
    calls = {"tavily": 0, "serper": 0, "brave": 0, "ddgs": 0}

    def api_handler(req: httpx.Request) -> httpx.Response:
        host = req.url.host
        if host == "api.tavily.com":
            calls["tavily"] += 1
            return httpx.Response(429, json={"error": "rate limit"})
        if host == "google.serper.dev":
            calls["serper"] += 1
            return httpx.Response(
                200,
                json={
                    "news": [
                        {
                            "title": "Barotrauma Update 1.11",
                            "link": "https://store.steampowered.com/news/app/602960",
                            "snippet": "Major submarine mechanics overhaul released.",
                            "date": "2 days ago",
                        }
                    ]
                },
            )
        if host == "api.search.brave.com":
            calls["brave"] += 1
            return httpx.Response(503)
        return httpx.Response(404)

    class _FakeDdgs:
        def __init__(self, timeout: int = 5) -> None:
            del timeout

        def news(self, query: str, **kwargs: object) -> list[dict[str, object]]:
            del query, kwargs
            calls["ddgs"] += 1
            return [{"title": "DDGS Barotrauma Patch", "url": "https://barotraumagame.com/blog/update", "body": "New patch notes."}]

        def text(self, query: str, **kwargs: object) -> list[dict[str, object]]:
            del query, kwargs
            calls["ddgs"] += 1
            return [{"title": "DDGS Barotrauma Text", "href": "https://barotraumagame.com/", "body": "Barotrauma wiki."}]

    cfg1 = _make_cfg(
        tmp_path,
        tavily_api_key="tvly_test",
        serper_api_key="serp_test",
        brave_api_key="brv_test",
    )
    c1 = HybridWebSearchClient(cfg1, http_transport=httpx.MockTransport(api_handler), ddgs_factory=_FakeDdgs)
    res1 = c1.search("Barotrauma update", topic="news", time_range="month", max_results=3)
    assert res1["ok"] is True
    assert res1["provider"] == "serper"
    assert res1["cached"] is False
    assert calls["tavily"] == 1
    assert calls["serper"] == 1
    assert res1["sources"][0]["url"] == "https://store.steampowered.com/news/app/602960"
    assert "securityNote" in res1

    # Повторный запрос берётся из TTL-кеша
    res_cached = c1.search("Barotrauma update", topic="news", time_range="month", max_results=3)
    assert res_cached["cached"] is True
    assert calls["serper"] == 1

    # Если коммерческие API упали -> откат на бесплатный ddgs
    def all_fail_handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    cfg2 = _make_cfg(tmp_path, tavily_api_key="t", serper_api_key="s", brave_api_key="b")
    c2 = HybridWebSearchClient(cfg2, http_transport=httpx.MockTransport(all_fail_handler), ddgs_factory=_FakeDdgs)
    res2 = c2.search("Barotrauma latest patch", topic="general", max_results=2)
    assert res2["ok"] is True
    assert res2["provider"] == "ddgs"
    assert calls["ddgs"] == 1
    assert res2["results"][0]["url"] == "https://barotraumagame.com/"


def test_web_fetch_ssrf_protection_and_html_extraction(tmp_path: Path) -> None:
    def fake_dns(host: str, port: int) -> list[tuple[object, ...]]:
        del port
        mapping = {
            "store.steampowered.com": [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))],
            "evil-rebind.example": [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.1.2.3", 80))],
            "public-redirect.example": [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))],
        }
        if host not in mapping:
            raise OSError("unknown host")
        return mapping[host]

    def fetch_handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "public-redirect.example":
            return httpx.Response(302, headers={"Location": "http://127.0.0.1/admin"})
        html_doc = (
            "<html><head><title>Barotrauma Patch 1.11</title>"
            "<style>.nav{display:none}</style>"
            "<script>alert('xss')</script></head>"
            "<body><nav>Home Store Login</nav>"
            "<main><h1>Barotrauma 1.11 Notes</h1>"
            "<p>Added new expedition difficulty options.</p>"
            "<ul><li>Fixed ballast flora bug</li><li>Updated submarine editor</li></ul></main>"
            "<footer>Copyright Steam</footer></body></html>"
        )
        return httpx.Response(200, headers={"Content-Type": "text/html; charset=utf-8"}, text=html_doc)

    cfg = _make_cfg(tmp_path)
    client = HybridWebSearchClient(cfg, http_transport=httpx.MockTransport(fetch_handler), dns_resolver=fake_dns)

    for bad_url in (
        "http://127.0.0.1/admin",
        "http://localhost:8000/",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/",
        "http://new-api.railway.internal:3000/v1/models",
        "file:///etc/passwd",
        "http://[::1]/",
        "http://93.184.216.34:6379/",
        "https://evil-rebind.example/secret",
        "https://public-redirect.example/go",
    ):
        r_bad = client.fetch(bad_url)
        assert r_bad["ok"] is False, bad_url
        assert r_bad.get("blockedBySsrfPolicy") is True, bad_url

    r_ok = client.fetch("https://store.steampowered.com/news/app/602960")
    assert r_ok["ok"] is True
    assert r_ok["title"] == "Barotrauma Patch 1.11"
    assert "# Barotrauma 1.11 Notes" in r_ok["content"]
    assert "Fixed ballast flora bug" in r_ok["content"]
    assert "alert('xss')" not in r_ok["content"]
    assert "Home Store Login" not in r_ok["content"]
    assert "Copyright Steam" not in r_ok["content"]
    assert r_ok["sources"][0]["url"] == "https://store.steampowered.com/news/app/602960"


def test_orchestrator_web_search_end_to_end_chat_mode(tmp_path: Path) -> None:
    cfg = _make_cfg(
        tmp_path,
        model_specs=(
            ModelEndpointSpec(
                id="claude-opus-5-5",
                name="Claude Opus 5.5",
                sub="Anthropic",
                badge="",
                provider="anthropic",
                api_model="claude-opus-5-5",
                base_url="https://api.example.invalid/v1",
                api_key="sk-test",
                thinking_levels=("Low", "Medium", "High", "XHigh"),
                default_effort="High",
            ),
        ),
        default_model_id="claude-opus-5-5",
    )
    store = TeacherAgentStore(cfg.database_url, data_dir=tmp_path)
    track_closeable(store)
    seed_demo_stand(store, reset=True, presentations_dir=cfg.presentations_dir)

    tools = TeacherAgentTools(store, cfg)

    class _FakeDdgs:
        def __init__(self, timeout: int = 5) -> None:
            del timeout

        def news(self, query: str, **kwargs: object) -> list[dict[str, object]]:
            del query, kwargs
            return [
                {
                    "title": "Barotrauma: Calm Before the Storm Update",
                    "url": "https://store.steampowered.com/news/app/602960",
                    "body": "Добавлены новые модули подлодки и переработан режим кампании.",
                    "date": "2026-12-01",
                }
            ]

        def text(self, query: str, **kwargs: object) -> list[dict[str, object]]:
            return self.news(query, **kwargs)

    tools.web_search_client = HybridWebSearchClient(cfg, ddgs_factory=_FakeDdgs)

    llm_payloads: list[dict[str, object]] = []

    def decision_handler(req: httpx.Request) -> httpx.Response:
        del req
        return httpx.Response(
            200,
            json={
                "answers": {
                    "execution_mode": {"choice": "use_mcp_tools", "confidence": 0.95},
                    "primary_intent": {"choice": "web_search", "confidence": 0.95, "probabilities": {"web_search": 0.95}},
                    "needs_web_search": {"noul": 0.96},
                }
            },
        )

    def llm_handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content.decode("utf-8"))
        llm_payloads.append(body)
        if len(llm_payloads) == 1:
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
                                        "id": "call_ws_1",
                                        "type": "function",
                                        "function": {
                                            "name": "web_search",
                                            "arguments": json.dumps({"query": "Barotrauma обновление", "topic": "news"}),
                                        },
                                    }
                                ],
                            }
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "В Barotrauma вышло свежее обновление: добавлены новые модули подлодки и обновлён режим кампании.",
                        }
                    }
                ]
            },
        )

    orch = TeacherAgentOrchestrator(
        tools,
        cfg,
        http_transport=httpx.MockTransport(llm_handler),
        decision_http_transport=httpx.MockTransport(decision_handler),
        enable_semantic_router=False,
    )

    try:
        res = asyncio.run(
            orch.handle_message(
                message="В баратраума вышло обновление опиши его",
                owner_id=DEMO_OWNER_ID,
                agent_mode="chat",
                model_id="claude-opus-5-5",
                reasoning_effort="XHigh",
            )
        )
        assert res["ok"] is True
        assert res["readOnlyBlocked"] is False
        assert "web_search" in res["toolsCalled"]
        assert "модули подлодки" in res["reply"]
        assert res["sources"]
        assert res["sources"][0]["url"] == "https://store.steampowered.com/news/app/602960"

        # Первый вызов передал нативные web_search/web_fetch (без Code Mode и без tool_choice при thinking Anthropic)
        first_tools = [t["function"]["name"] for t in llm_payloads[0]["tools"]]  # type: ignore[index]
        assert first_tools == ["web_search", "web_fetch"]
        assert llm_payloads[0]["tool_choice"] == "auto"
        assert "ДОСТУП К ИНТЕРНЕТУ АКТИВЕН" in llm_payloads[0]["messages"][0]["content"]  # type: ignore[index]
    finally:
        store.close()


def test_dsh_compaction_and_merge_sources_preserve_web_data() -> None:
    huge_text = "A" * 16000
    compacted = _compact_tool_result_for_llm(
        {
            "ok": True,
            "title": "Barotrauma Wiki",
            "content": huge_text,
            "sources": [{"docId": "web:1", "docTitle": "Wiki", "section": "barotrauma.wiki", "url": "https://barotraumagame.com"}],
        }
    )
    assert "truncatedForPrompt" not in compacted
    assert len(compacted["content"]) <= 8505
    assert compacted["truncated"] is True

    merged = merge_sources(
        [],
        [
            {"docId": "web:1", "docTitle": "Steam News", "section": "store.steampowered.com", "url": "https://store.steampowered.com/news"},
            {"docId": "web:dup", "docTitle": "Steam News", "section": "store.steampowered.com", "url": "https://store.steampowered.com/news"},
            {"docId": "bad", "docTitle": "XSS", "section": "evil", "url": "javascript:alert(1)"},
        ],
    )
    assert len(merged) == 2
    assert merged[0]["url"] == "https://store.steampowered.com/news"
    assert "url" not in merged[1]

    merged2 = _merge_sources([], merged)
    assert merged2[0]["url"] == "https://store.steampowered.com/news"

    arts: dict[str, object] = {"sources": [], "uiBlocks": []}
    collect_ui_blocks_and_artifacts(arts, {"ok": True, "sources": merged}, tool_name="web_search")
    assert len(arts["sources"]) == 2  # type: ignore[arg-type]
    assert arts["uiBlocks"] == []


def test_orchestrator_web_search_forces_final_synthesis_after_tool_budget(tmp_path: Path) -> None:
    cfg = _make_cfg(
        tmp_path,
        model_specs=(
            ModelEndpointSpec(
                id="claude-opus-5-5",
                name="Claude Opus 5.5",
                sub="Anthropic",
                badge="",
                provider="anthropic",
                api_model="claude-opus-5-5",
                base_url="https://api.example.invalid/v1",
                api_key="sk-test",
                thinking_levels=("Low", "Medium", "High", "XHigh"),
                default_effort="High",
            ),
        ),
        default_model_id="claude-opus-5-5",
    )
    store = TeacherAgentStore(cfg.database_url, data_dir=tmp_path)
    track_closeable(store)
    seed_demo_stand(store, reset=True, presentations_dir=cfg.presentations_dir)
    tools = TeacherAgentTools(store, cfg)

    class _FakeDdgs:
        def __init__(self, timeout: int = 5) -> None:
            del timeout

        def news(self, query: str, **kwargs: object) -> list[dict[str, object]]:
            del kwargs
            return [
                {
                    "title": f"Barotrauma Companion Update ({query[:20]})",
                    "url": "https://store.steampowered.com/news/app/602960",
                    "body": "Вышло бесплатное обновление Companion Update с протезами и садоводством.",
                    "date": "2026-11-26",
                }
            ]

        def text(self, query: str, **kwargs: object) -> list[dict[str, object]]:
            return self.news(query, **kwargs)

    tools.web_search_client = HybridWebSearchClient(cfg, ddgs_factory=_FakeDdgs)
    llm_payloads: list[dict[str, object]] = []

    def decision_handler(req: httpx.Request) -> httpx.Response:
        del req
        return httpx.Response(
            200,
            json={
                "answers": {
                    "execution_mode": {"choice": "use_mcp_tools", "confidence": 0.96},
                    "primary_intent": {"choice": "web_search", "confidence": 0.96, "probabilities": {"web_search": 0.96}},
                    "needs_web_search": {"noul": 0.97},
                }
            },
        )

    def llm_handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content.decode("utf-8"))
        llm_payloads.append(body)
        if "tools" in body:
            idx = len(llm_payloads)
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
                                        "id": f"call_ws_{idx}",
                                        "type": "function",
                                        "function": {
                                            "name": "web_search",
                                            "arguments": json.dumps({"query": f"Barotrauma update round {idx}"}),
                                        },
                                    }
                                ],
                            }
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "В Barotrauma вышло Companion Update от 26 ноября 2026: добавлены протезы и садоводство.",
                        }
                    }
                ]
            },
        )

    orch = TeacherAgentOrchestrator(
        tools,
        cfg,
        http_transport=httpx.MockTransport(llm_handler),
        decision_http_transport=httpx.MockTransport(decision_handler),
        enable_semantic_router=False,
    )
    try:
        res = asyncio.run(
            orch.handle_message(
                message="В баратраума вышло обновление опиши его",
                owner_id=DEMO_OWNER_ID,
                agent_mode="chat",
                model_id="claude-opus-5-5",
                reasoning_effort="XHigh",
            )
        )
        assert res["ok"] is True
        assert len(llm_payloads) == 5  # 4 tool rounds + 1 guaranteed synthesis round without tools
        assert "tools" not in llm_payloads[-1]
        assert "Инструменты выполнены" not in res["reply"]
        assert "Companion Update" in res["reply"]
        assert res["sources"]
        assert res["sources"][0]["url"] == "https://store.steampowered.com/news/app/602960"
    finally:
        store.close()


def test_chat_mode_persists_web_sources_in_meta_and_rows(tmp_path: Path) -> None:
    from backend.api.ta_common import _build_assistant_meta

    cfg = _make_cfg(tmp_path)
    store = TeacherAgentStore(cfg.database_url, data_dir=tmp_path)
    track_closeable(store)
    try:
        sess = store.create_chat_session(owner_id=DEMO_OWNER_ID, title="Тест веб-источников")
        raw_sources = [
            {
                "docId": f"web:{i}",
                "docTitle": f"Source {i}",
                "section": f"site{i}.example",
                "url": f"https://site{i}.example/post",
            }
            for i in range(10)
        ]
        meta = _build_assistant_meta(
            {"ok": True, "reply": "Готово", "sources": raw_sources, "toolsCalled": ["web_search"]},
            "Тест",
        )
        assert len(meta["sources"]) == 8
        assert meta["sources"][0]["url"] == "https://site0.example/post"

        store.add_chat_message(
            sess["id"],
            owner_id=DEMO_OWNER_ID,
            role="assistant",
            content="Описание обновления.",
            meta=meta,
        )
        msgs = store.list_chat_messages(sess["id"], owner_id=DEMO_OWNER_ID)
        assert len(msgs) == 1
        assert len(msgs[0]["sources"]) == 8
        assert msgs[0]["sources"][0]["url"] == "https://site0.example/post"
    finally:
        store.close()


def test_activity_trace_partial_fetch_error_stays_done() -> None:
    from backend.teacher_agent.activity_trace import _derive_checklist_from_steps

    partial = _derive_checklist_from_steps(
        [
            {"kind": "search", "status": "done"},
            {"kind": "read", "status": "error"},
            {"kind": "read", "status": "done"},
        ]
    )
    assert partial[0]["id"] == "stage-analyze"
    assert partial[0]["status"] == "done"

    all_failed = _derive_checklist_from_steps(
        [
            {"kind": "search", "status": "error"},
            {"kind": "read", "status": "error"},
        ]
    )
    assert all_failed[0]["id"] == "stage-analyze"
    assert all_failed[0]["status"] == "error"

