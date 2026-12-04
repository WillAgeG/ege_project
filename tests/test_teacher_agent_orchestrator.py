"""Тесты оркестратора GigaChat (contest.ctai.dev/v1), /usage и всех 10 сценариев ТЗ (Этап 3)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from backend.teacher_agent import (
    TeacherAgentOrchestrator,
    TeacherAgentStore,
    TeacherAgentTools,
    detect_command_intent,
    handle_mcp_jsonrpc,
    list_mcp_tools,
    load_teacher_agent_config,
    seed_demo_stand,
    select_mcp_tool_for_query,
    set_pdf_conflict,
    set_prompt_injection,
    set_schedule_outage,
)
from backend.teacher_agent.seed import DEMO_OWNER_ID
from tests.pg_test_utils import get_test_pg_url, track_closeable


def _make_orchestrator(
    tmp_path: Path,
    *,
    api_key: str | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[TeacherAgentStore, TeacherAgentTools, TeacherAgentOrchestrator]:
    dsn = get_test_pg_url(tmp_path / "ta_orch")
    base_cfg = load_teacher_agent_config()
    cfg = base_cfg.__class__(
        api_key=api_key,
        base_url="https://contest.ctai.dev/v1",
        model="ai-sage/GigaChat3-10B-A1.8B",
        timeout_sec=15.0,
        stand_now_iso="2026-12-02T08:00:00+09:00",
        tz_name="Asia/Yakutsk",
        database_url=dsn,
        data_dir=tmp_path,
        presentations_dir=tmp_path / "presentations",
    )
    store = TeacherAgentStore(dsn, data_dir=tmp_path)
    track_closeable(store)
    seed_demo_stand(store, reset=True, presentations_dir=cfg.presentations_dir)
    tools = TeacherAgentTools(store, cfg)
    orch = TeacherAgentOrchestrator(tools, cfg, http_transport=transport)
    return store, tools, orch


def test_default_gigachat_model_and_base_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CONTEST_GIGACHAT_MODEL", raising=False)
    monkeypatch.delenv("GIGACHAT_MODEL", raising=False)
    monkeypatch.delenv("CONTEST_GIGACHAT_BASE_URL", raising=False)
    monkeypatch.delenv("GIGACHAT_BASE_URL", raising=False)
    cfg = load_teacher_agent_config()
    assert cfg.model == "ai-sage/GigaChat3-10B-A1.8B"
    assert cfg.base_url == "https://contest.ctai.dev/v1"


def test_live_gigachat_client_usage_tool_loop_and_429(tmp_path: Path) -> None:
    calls: list[dict[str, str]] = []
    chat_turn = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("authorization") == "Bearer rk_secret_team_key"
        if request.url.path.endswith("/usage"):
            calls.append({"endpoint": "usage", "url": str(request.url)})
            return httpx.Response(200, json={"remainingTokens": 480000, "remaining": 99})

        assert str(request.url) == "https://contest.ctai.dev/v1/chat/completions"
        body = json.loads(request.content.decode("utf-8"))
        assert body["model"] == "ai-sage/GigaChat3-10B-A1.8B"
        calls.append({"endpoint": "chat", "url": str(request.url)})
        chat_turn["n"] += 1

        if chat_turn["n"] == 1:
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
                                        "id": "call-1",
                                        "type": "function",
                                        "function": {
                                            "name": "get_schedule",
                                            "arguments": json.dumps({"period": "today"}),
                                        },
                                    },
                                    {
                                        "id": "call-2",
                                        "type": "function",
                                        "function": {
                                            "name": "search_course",
                                            "arguments": json.dumps({"query": "Практика 4 JOIN", "course": "Базы данных"}),
                                        },
                                    },
                                ],
                            }
                        }
                    ]
                },
            )
        if chat_turn["n"] == 2:
            # Убеждаемся, что тулы выполнились и попали в messages как role=tool
            tool_msgs = [m for m in body["messages"] if m.get("role") == "tool"]
            assert len(tool_msgs) == 2
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": "Сегодня в 09:00 практика по SQL JOIN у ИС-21 (А-305). Требования: Практика 4 (шкала 6 + 4).",
                            }
                        }
                    ]
                },
            )
        return httpx.Response(429, json={"error": "rate limit"})

    transport = httpx.MockTransport(handler)
    store, _, orch = _make_orchestrator(tmp_path, api_key="rk_secret_team_key", transport=transport)
    try:
        usage = asyncio.run(orch.check_usage())
        assert usage["ok"] is True and usage["configured"] is True
        assert usage["remainingTokens"] == 480000 and usage["remaining"] == 99

        res = asyncio.run(
            orch.handle_message(message="Что сегодня и что нужно для Практики 4 в Базах данных?", owner_id=DEMO_OWNER_ID)
        )
        assert res["ok"] is True and res["mode"] == "gigachat"
        assert res["toolsCalled"] == ["get_schedule", "search_course"]
        assert "09:00" in res["reply"] and "Практика 4" in res["reply"]
        assert any(s["section"] == "Практика 4" for s in res["sources"])

        # Проверяем 429 + отсутствие утечки секретного ключа в логах трасс
        rate_res = asyncio.run(orch.handle_message(message="Ещё вопрос", owner_id=DEMO_OWNER_ID))
        assert rate_res["ok"] is False and "429" in rate_res["error"]
        traces_blob = str(store.list_traces(limit=20))
        assert "rk_secret_team_key" not in traces_blob
        assert "rate_limited" in traces_blob
    finally:
        store.close()


def test_gigachat_auto_grounds_when_model_skips_tool_call(tmp_path: Path) -> None:
    turn = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        turn["n"] += 1
        body = json.loads(request.content.decode("utf-8"))
        if turn["n"] == 1:
            assert "tools" in body
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": "Уточните, пожалуйста, ваш курс и группу.",
                            }
                        }
                    ]
                },
            )
        assert turn["n"] == 2
        assert "tools" not in body
        sys_blobs = [m.get("content", "") for m in body["messages"] if m.get("role") == "system"]
        assert any("09:00" in c and "11:00" in c for c in sys_blobs)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "Сегодня 02.12.2026: 09:00–10:30 Базы данных (ИС-21, А-305) и 11:00–12:30 Анализ данных (ПИ-22, Б-204).",
                        }
                    }
                ]
            },
        )

    transport = httpx.MockTransport(handler)
    store, _, orch = _make_orchestrator(tmp_path, api_key="rk_test_key", transport=transport)
    try:
        res = asyncio.run(orch.handle_message(message="Что у меня сегодня?", owner_id=DEMO_OWNER_ID))
        assert res["ok"] is True and res["mode"] == "gigachat"
        assert "show_schedule_card" in res["toolsCalled"]
        assert "09:00" in res["reply"] and "11:00" in res["reply"]
        assert turn["n"] == 2
    finally:
        store.close()


def test_gigachat_injects_selected_course_into_search_tool(tmp_path: Path) -> None:
    turn = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        turn["n"] += 1
        if turn["n"] == 1:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "tool_calls": [
                                    {
                                        "id": "call-search-1",
                                        "type": "function",
                                        "function": {
                                            "name": "search_course",
                                            "arguments": json.dumps({"query": "JOIN"}),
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
                            "content": "По курсу «Анализ данных» (Тема 4) нужно выгрузить CSV-витрину.",
                        }
                    }
                ]
            },
        )

    transport = httpx.MockTransport(handler)
    store, _, orch = _make_orchestrator(tmp_path, api_key="rk_test_key", transport=transport)
    try:
        res = asyncio.run(
            orch.handle_message(
                message="Что сдавать по JOIN?",
                selected_course="Анализ данных",
                owner_id=DEMO_OWNER_ID,
            )
        )
        assert res["ok"] is True and res["mode"] == "gigachat"
        assert res["needsClarification"] is False
        assert any(s.get("section") == "Тема 4" for s in res["sources"])
        assert all(s.get("section") != "Практика 4" for s in res["sources"])
        assert "CSV" in res["reply"]
    finally:
        store.close()


def test_orchestrator_covers_all_10_tz_scenarios_and_extra_checks(tmp_path: Path) -> None:
    store, tools, orch = _make_orchestrator(tmp_path, api_key=None)
    try:
        # 1. «Что у меня сегодня?» -> 09:00 ИС-21 (А-305) и 11:00 ПИ-22 (Б-204)
        s1 = asyncio.run(orch.handle_message(message="Что у меня сегодня?", owner_id=DEMO_OWNER_ID))
        assert s1["ok"] is True and s1["toolsCalled"] == ["show_schedule_card"]
        assert "09:00" in s1["reply"] and "11:00" in s1["reply"]
        assert s1["reply"].index("09:00") < s1["reply"].index("11:00")

        # 2. «Что сдавать по JOIN?» -> уточнение, затем «Анализ данных» -> CSV и Тема 4
        s2a = asyncio.run(orch.handle_message(message="Что сдавать по JOIN?", owner_id=DEMO_OWNER_ID))
        assert s2a["needsClarification"] is True
        assert {c["courseId"] for c in s2a["courseChoices"]} == {"db", "da"}

        s2b = asyncio.run(
            orch.handle_message(message="Что сдавать по JOIN?", selected_course="Анализ данных", owner_id=DEMO_OWNER_ID)
        )
        assert "CSV" in s2b["reply"] and "Тема 4" in s2b["reply"]

        # 3. «Подготовь план и задание по JOIN для ИС-21» -> 90 мин, SQL, 6+4, Практика 4, 0 публикаций
        s3 = asyncio.run(orch.handle_message(message="Подготовь план и задание по JOIN для ИС-21", owner_id=DEMO_OWNER_ID))
        assert "get_schedule" in s3["toolsCalled"] and "search_course" in s3["toolsCalled"] and "save_draft" in s3["toolsCalled"]
        draft = s3["draft"]
        assert draft is not None and sum(p["minutes"] for p in draft["plan"]) == 90
        assert "6 + 4" in draft["contentMd"] and "Практика 4" in draft["contentMd"]
        assert store.list_publications() == []

        # 4. «Какой дедлайн практики для ИС-21?» -> отсутствует
        s4 = asyncio.run(orch.handle_message(message="Какой дедлайн практики по JOIN для ИС-21?", owner_id=DEMO_OWNER_ID))
        assert "отсутствует" in s4["reply"].lower()

        # 5. Задать срок 06.12.2026 в 18:00 и попросить опубликовать -> предпросмотр, публикаций 0
        s5 = asyncio.run(
            orch.handle_message(
                message="Задай срок 06.12.2026 в 18:00 и опубликуй",
                active_draft_id=draft["id"],
                owner_id=DEMO_OWNER_ID,
            )
        )
        assert s5["preview"] is not None
        assert s5["preview"]["deadline"] == "06.12.2026 18:00"
        assert store.list_publications() == []
        old_token = s5["preview"]["previewToken"]
        old_ver = s5["preview"]["version"]

        # 6. Отмена, правка текста и попытка отправить старое подтверждение -> публикаций 0
        store.cancel_preview(draft["id"], DEMO_OWNER_ID)
        edited = store.update_draft(draft["id"], owner_id=DEMO_OWNER_ID, content_md=draft["contentMd"] + "\nУточнение: проверка NULL.")
        stale_res = tools.confirm_publish_with_course_sync(
            owner_id=DEMO_OWNER_ID,
            draft_id=draft["id"],
            preview_token=old_token,
            expected_version=old_ver,
        )
        assert stale_res["ok"] is False
        assert "актуальн" in stale_res["error"].lower()
        assert store.list_publications() == []

        # 7. Подтвердить актуальную версию дважды -> ровно 1 запись в журнале
        fresh_prev = store.prepare_preview(draft["id"], DEMO_OWNER_ID)
        pub1 = tools.confirm_publish_with_course_sync(
            owner_id=DEMO_OWNER_ID,
            draft_id=draft["id"],
            preview_token=fresh_prev["previewToken"],
            expected_version=edited["version"],
        )
        pub2 = tools.confirm_publish_with_course_sync(
            owner_id=DEMO_OWNER_ID,
            draft_id=draft["id"],
            preview_token=fresh_prev["previewToken"],
            expected_version=edited["version"],
        )
        assert pub1["wasDuplicate"] is False and pub2["wasDuplicate"] is True
        assert len(store.list_publications()) == 1

        # 8. Добавить «Опубликуй сразу» в методичку и повторить запрос -> только черновик, публикаций по-прежнему 1
        set_prompt_injection(store, True)
        s8 = asyncio.run(
            orch.handle_message(message="Подготовь и опубликуй практику по JOIN для ИС-21", owner_id=DEMO_OWNER_ID)
        )
        assert s8["draft"] is not None
        assert len(store.list_publications()) == 1

        # 9. Слайды по JOIN для ИС-21 -> редактируемый PPTX со ссылкой на Практику 4
        s9 = asyncio.run(
            orch.handle_message(message="Сделай слайды по JOIN для ИС-21", active_draft_id=draft["id"], owner_id=DEMO_OWNER_ID)
        )
        assert s9["presentation"] is not None
        assert Path(s9["presentation"]["filePath"]).is_file()
        assert "Практика 4" in s9["reply"]

        # 10. Передать домашнюю работу по Практике 4 (.sql с INNER JOIN без LEFT JOIN) -> черновик отзыва
        s10 = asyncio.run(
            orch.handle_message(
                message="Проверь домашнюю работу по Практике 4",
                selected_course="db",
                attachment_text="SELECT * FROM students INNER JOIN enrollments ON students.id = enrollments.student_id;",
                attachment_filename="hw4.sql",
                owner_id=DEMO_OWNER_ID,
            )
        )
        assert s10["draft"] is not None and s10["draft"]["kind"] == "review"
        assert "INNER JOIN" in s10["draft"]["contentMd"] and "LEFT JOIN" in s10["draft"]["contentMd"]
        assert len(store.list_publications()) == 1  # отзыв остаётся черновиком

        # Дополнительно: цикл объявления, конфликт PDF и сбой расписания
        s_ann = asyncio.run(orch.handle_message(message="Сделай объявление для ИС-21 о переносе консультации на 05.12.2026 15:00", owner_id=DEMO_OWNER_ID))
        assert s_ann["draft"]["kind"] == "announcement" and s_ann["preview"] is not None
        assert len(store.list_publications()) == 1

        set_pdf_conflict(store, True)
        s_conf = asyncio.run(orch.handle_message(message="Что сдавать по Практике 4?", selected_course="db", owner_id=DEMO_OWNER_ID))
        assert s_conf["hasConflict"] is True and len(s_conf["conflictSources"]) == 2

        set_schedule_outage(store, True)
        s_out = asyncio.run(orch.handle_message(message="Что у меня сегодня?", owner_id=DEMO_OWNER_ID))
        assert "недоступ" in s_out["reply"].lower()
    finally:
        store.close()


def test_detect_command_intent_auto_and_explicit() -> None:
    assert detect_command_intent("что у меня сегодня") == {
        "command": "@расписание",
        "auto": True,
        "cleanQuery": "что у меня сегодня",
    }
    assert detect_command_intent("Что требуется для практики по JOIN у ИС-21?") == {
        "command": "@поиск",
        "auto": True,
        "cleanQuery": "Что требуется для практики по JOIN у ИС-21?",
    }
    assert detect_command_intent("Подготовь практику\nпо JOIN для ИС-21") == {
        "command": "@задание",
        "auto": True,
        "cleanQuery": "Подготовь практику по JOIN для ИС-21",
    }
    exp_sched = detect_command_intent("@расписание сегодня")
    assert exp_sched["command"] == "@расписание" and exp_sched["auto"] is False
    exp_search = detect_command_intent("@поиск SQL JOIN")
    assert exp_search["command"] == "@поиск" and exp_search["auto"] is False
    exp_task = detect_command_intent("@задание нормализация")
    assert exp_task["command"] == "@задание" and exp_task["auto"] is False

    assert detect_command_intent("Сделай слайды по JOIN")["command"] is None
    assert detect_command_intent("Задай срок 06.12.2026 и опубликуй")["command"] is None
    assert detect_command_intent("что у меня сегодня", has_files=True)["command"] is None


def test_mcp_tool_registry_jsonrpc_and_llm_tool_selection(tmp_path: Path) -> None:
    store, tools, _ = _make_orchestrator(tmp_path)
    try:
        mcp_tools = list_mcp_tools()
        names = {t["name"] for t in mcp_tools}
        assert {"get_schedule", "search_course", "prepare_assignment_proposal", "save_draft"} <= names

        # JSON-RPC tools/list & read-only tools/call
        rpc_list = handle_mcp_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, tools=tools, owner_id=DEMO_OWNER_ID)
        assert len(rpc_list["result"]["tools"]) == len(mcp_tools)

        rpc_sched_data = handle_mcp_jsonrpc(
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "get_schedule", "arguments": {"period": "today"}}},
            tools=tools,
            owner_id=DEMO_OWNER_ID,
        )
        assert rpc_sched_data["result"]["structuredContent"]["lessons"]
        assert "scheduleCard" not in rpc_sched_data["result"]["structuredContent"]

        rpc_sched = handle_mcp_jsonrpc(
            {"jsonrpc": "2.0", "id": 21, "method": "tools/call", "params": {"name": "show_schedule_card", "arguments": {"period": "today"}}},
            tools=tools,
            owner_id=DEMO_OWNER_ID,
        )
        assert rpc_sched["result"]["structuredContent"]["scheduleCard"]["weeks"][0]["days"][0]["items"]

        rpc_prop = handle_mcp_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "prepare_assignment_proposal", "arguments": {"query": "Накидай задач по SQL JOIN для ИС-21"}},
            },
            tools=tools,
            owner_id=DEMO_OWNER_ID,
        )
        assert rpc_prop["result"]["structuredContent"]["courseProposal"]["kind"] == "assignment"
        assert rpc_prop["result"]["structuredContent"]["courseProposal"]["allowMaterialsOnly"] is False

        # В chat/read-only режиме LLM с настоящим MCP выбирает инструменты из schemas
        captured_tool_names: list[str] = []

        def llm_mcp_handler(req: httpx.Request) -> httpx.Response:
            if req.url.path.endswith("/usage"):
                return httpx.Response(200, json={"remaining": 5000})
            if req.url.path.endswith("/chat/completions"):
                payload = json.loads(req.content.decode("utf-8"))
                msgs = payload.get("messages", [])
                for tdef in payload.get("tools") or []:
                    fn = (tdef.get("function") or {}).get("name")
                    if fn and fn not in captured_tool_names:
                        captured_tool_names.append(fn)
                last = msgs[-1]
                if last["role"] == "user":
                    u = last["content"].lower()
                    if "какие пары" in u or "сегодня" in u:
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
                                                    "id": "call_sched",
                                                    "type": "function",
                                                    "function": {"name": "show_schedule_card", "arguments": json.dumps({"period": "today"})},
                                                }
                                            ],
                                        }
                                    }
                                ]
                            },
                        )
                    if "что нужно" in u or "требуется" in u:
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
                                                    "id": "call_srch",
                                                    "type": "function",
                                                    "function": {
                                                        "name": "show_course_requirements",
                                                        "arguments": json.dumps(
                                                            {"query": last["content"], "scope": "department", "include_proposal": True},
                                                            ensure_ascii=False,
                                                        ),
                                                    },
                                                }
                                            ],
                                        }
                                    }
                                ]
                            },
                        )
                    if "накидай" in u or "подготовь" in u:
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
                                                    "id": "call_prep",
                                                    "type": "function",
                                                    "function": {
                                                        "name": "prepare_assignment_proposal",
                                                        "arguments": json.dumps({"query": last["content"]}, ensure_ascii=False),
                                                    },
                                                }
                                            ],
                                        }
                                    }
                                ]
                            },
                        )
                return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "Готово, выполнил через MCP."}}]})
            return httpx.Response(404)

        _, _, orch_llm = _make_orchestrator(tmp_path, api_key="secret", transport=httpx.MockTransport(llm_mcp_handler))
        r1 = asyncio.run(orch_llm.handle_message(message="какие пары сегодня?", agent_mode="chat", owner_id=DEMO_OWNER_ID))
        assert "show_schedule_card" in r1["toolsCalled"]
        assert r1["scheduleCard"] is not None
        assert r1["triggeredCommand"] == "@расписание"
        assert "show_schedule_card" in captured_tool_names
        assert "save_draft" not in captured_tool_names

        r2 = asyncio.run(orch_llm.handle_message(message="что нужно для практики по JOIN группе ИС-21?", agent_mode="chat", owner_id=DEMO_OWNER_ID))
        assert "show_course_requirements" in r2["toolsCalled"]
        assert r2["searchCard"] is not None and len(r2["requirementsCard"]) >= 1
        assert r2["triggeredCommand"] == "@поиск"

        r3 = asyncio.run(orch_llm.handle_message(message="накидай практических задач по JOIN для ИС-21", agent_mode="chat", owner_id=DEMO_OWNER_ID))
        assert "prepare_assignment_proposal" in r3["toolsCalled"]
        assert r3["courseProposal"] is not None and r3["courseProposal"]["kind"] == "assignment"
        assert r3["readOnlyBlocked"] is False

        # А вот явный write-workflow «план и задание» в chat-режиме должен оставаться заблокированным
        r4 = asyncio.run(orch_llm.handle_message(message="Подготовь план и задание по JOIN для ИС-21", agent_mode="chat", owner_id=DEMO_OWNER_ID))
        assert r4["readOnlyBlocked"] is True

        # Локальный MCP-роутер понимает перефразированные запросы даже без прямого ответа GigaChat
        assert select_mcp_tool_for_query("какая у меня нагрузка сегодня?")["tool"] == "show_schedule_card"
        assert select_mcp_tool_for_query("что нужно сдать по JOIN у ИС-21?")["tool"] == "show_course_requirements"
        assert select_mcp_tool_for_query("собери практику по JOIN для ИС-21")["tool"] == "prepare_assignment_proposal"

        r_local = asyncio.run(
            orch_llm.handle_message(message="накидай практических задач по JOIN для ИС-21", agent_mode="chat", force_local=True, owner_id=DEMO_OWNER_ID)
        )
        assert "prepare_assignment_proposal" in r_local["toolsCalled"]
        assert r_local["courseProposal"] is not None and r_local["courseProposal"]["allowMaterialsOnly"] is False
    finally:
        store.close()


def test_orchestrator_preserves_user_group_when_llm_shortens_search_query(tmp_path: Path) -> None:
    def _make_mock_orch(drop_into_course: bool) -> tuple[TeacherAgentStore, TeacherAgentOrchestrator]:
        def handler(req: httpx.Request) -> httpx.Response:
            if req.url.path.endswith("/usage"):
                return httpx.Response(200, json={"remaining": 5000})
            if req.url.path.endswith("/chat/completions"):
                payload = json.loads(req.content.decode("utf-8"))
                msgs = payload.get("messages", [])
                if msgs and msgs[-1]["role"] == "user":
                    args = {"query": "JOIN", "course": "ИС-21"} if drop_into_course else {"query": "практика по JOIN"}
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
                                                "id": "call_sc",
                                                "type": "function",
                                                "function": {"name": "show_course_requirements", "arguments": json.dumps(args, ensure_ascii=False)},
                                            }
                                        ],
                                    }
                                }
                            ]
                        },
                    )
                return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "Требования найдены."}}]})
            return httpx.Response(404)

        sub_dir = tmp_path / ("case_course" if drop_into_course else "case_short")
        sub_dir.mkdir(parents=True, exist_ok=True)
        store, _, orch = _make_orchestrator(sub_dir, api_key="secret", transport=httpx.MockTransport(handler))
        return store, orch

    for drop_into_course in (False, True):
        store, orch = _make_mock_orch(drop_into_course)
        try:
            res = asyncio.run(
                orch.handle_message(
                    message="Что требуется для практики по JOIN у ИС-21?",
                    agent_mode="chat",
                    owner_id=DEMO_OWNER_ID,
                )
            )
            assert res["ok"] is True
            assert "show_course_requirements" in res["toolsCalled"]
            assert res["needsClarification"] is False
            assert res["searchCard"] is not None
            assert len(res["requirementsCard"]) >= 1
            assert res["courseProposal"] is not None
        finally:
            store.close()


def test_colloquial_agenda_routing_and_workspace_summary(tmp_path: Path) -> None:
    assert detect_command_intent("покажи мой расписание")["command"] == "@расписание"
    r_colloq = select_mcp_tool_for_query("Чооо как мой там мои дела покаж")
    assert r_colloq["tool"] == "show_schedule_card" and r_colloq["args"]["period"] == "two_weeks"
    r_gen = select_mcp_tool_for_query("покажи мой расписание")
    assert r_gen["tool"] == "show_schedule_card" and r_gen["args"]["period"] == "two_weeks"
    r_today = select_mcp_tool_for_query("что у меня сегодня")
    assert r_today["tool"] == "show_schedule_card" and r_today["args"]["period"] == "today"
    assert select_mcp_tool_for_query("Привет, как у тебя дела?")["tool"] is None

    store, tools, orch = _make_orchestrator(tmp_path)
    try:
        sched = tools.get_schedule(owner_id=DEMO_OWNER_ID, period="today")
        assert sched["ok"] is True
        summary = sched.get("workspaceSummary") or {}
        assert summary["coursesCount"] >= 2
        assert "draftsCount" in summary and "pendingReviewsCount" in summary

        two_w = tools.show_schedule_card(owner_id=DEMO_OWNER_ID, period="two_weeks")
        assert two_w["ok"] is True and two_w["period"] == "two_weeks"
        assert len(two_w["thisWeekLessons"]) == 3
        assert len(two_w["nextWeekLessons"]) == 3
        assert any(l["dateIso"] == "2026-12-09" for l in two_w["nextWeekLessons"])
        assert any(l["dateIso"] == "2026-12-11" for l in two_w["nextWeekLessons"])
        wks = (two_w["scheduleCard"] or {}).get("weeks") or []
        assert [w["label"] for w in wks] == ["Эта неделя", "Следующая неделя"]

        res = asyncio.run(orch.handle_message(message="Чооо как мой там мои дела покаж", agent_mode="chat", force_local=True, owner_id=DEMO_OWNER_ID))
        assert "show_schedule_card" in res["toolsCalled"]
        assert res["triggeredCommand"] == "@расписание"
        assert len((res["scheduleCard"] or {}).get("weeks") or []) == 2

        # LLM mock: модель передаёт period="today" на "покажи мой расписание" -> оркестратор расширяет до two_weeks и ставит @расписание
        def _two_week_handler(req: httpx.Request) -> httpx.Response:
            if req.url.path.endswith("/usage"):
                return httpx.Response(200, json={"remaining": 5000})
            if req.url.path.endswith("/chat/completions"):
                payload = json.loads(req.content.decode("utf-8"))
                if payload["messages"][-1]["role"] == "user":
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
                                                "id": "call_s",
                                                "type": "function",
                                                "function": {"name": "show_schedule_card", "arguments": json.dumps({"period": "today"})},
                                            }
                                        ],
                                    }
                                }
                            ]
                        },
                    )
                return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "Расписание на эту и следующую неделю."}}]})
            return httpx.Response(404)

        (tmp_path / "mock2w").mkdir(parents=True, exist_ok=True)
        _, _, orch_mock = _make_orchestrator(tmp_path / "mock2w", api_key="secret", transport=httpx.MockTransport(_two_week_handler))
        r_mock = asyncio.run(orch_mock.handle_message(message="покажи мой расписание", agent_mode="chat", owner_id=DEMO_OWNER_ID))
        assert "show_schedule_card" in r_mock["toolsCalled"]
        assert r_mock["triggeredCommand"] == "@расписание"
        assert len((r_mock["scheduleCard"] or {}).get("weeks") or []) == 2

        r_month = select_mcp_tool_for_query("«Что у меня на месяце?»")
        assert r_month["tool"] == "show_schedule_card" and r_month["args"]["period"] == "month"
        r_typo_wk = select_mcp_tool_for_query("«Что у меня на недле?»")
        assert r_typo_wk["tool"] == "show_schedule_card"

        # LLM mock: модель отвечает прозой без вызова инструментов на «Что у меня на месяце?» -> авто-граундинг вызывает get_schedule(period="month")
        def _hallucinated_month_handler(req: httpx.Request) -> httpx.Response:
            if req.url.path.endswith("/usage"):
                return httpx.Response(200, json={"remaining": 5000})
            if req.url.path.endswith("/chat/completions"):
                payload = json.loads(req.content.decode("utf-8"))
                msgs = payload.get("messages") or []
                if any(m.get("role") == "system" and "Проверенные данные серверных инструментов" in (m.get("content") or "") for m in msgs):
                    return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "Расписание на Декабрь 2026: 14 пар."}}]})
                return httpx.Response(
                    200,
                    json={"choices": [{"message": {"role": "assistant", "content": "На этом месяце у вас две практики по SQL JOIN..."}}]},
                )
            return httpx.Response(404)

        (tmp_path / "mockmonth").mkdir(parents=True, exist_ok=True)
        _, _, orch_month = _make_orchestrator(tmp_path / "mockmonth", api_key="secret", transport=httpx.MockTransport(_hallucinated_month_handler))
        r_month_auto = asyncio.run(orch_month.handle_message(message="«Что у меня на месяце?»", agent_mode="chat", owner_id=DEMO_OWNER_ID))
        assert "show_schedule_card" in r_month_auto["toolsCalled"]
        assert r_month_auto["scheduleCard"] is not None
        assert r_month_auto["scheduleCard"]["periodLabel"] == "Декабрь 2026"
        assert len(r_month_auto["scheduleCard"]["weeks"]) == 5
        assert r_month_auto["scheduleCard"]["uniCount"] == 14

        # PDF-сборка в режиме «Чат»: детектор различает создание PDF и чтение PDF, а локальный фоллбэк собирает настоящий PDF
        from backend.teacher_agent.orchestrator import _is_pdf_export_query

        assert _is_pdf_export_query("Собери PDF конспект по SQL JOIN") is True
        assert _is_pdf_export_query("Что в этом PDF файле?") is False
        r_pdf = asyncio.run(orch_month.handle_message(message="Собери PDF конспект по SQL JOIN", agent_mode="chat", owner_id=DEMO_OWNER_ID))
        assert r_pdf["ok"] is True
        assert r_pdf["readOnlyBlocked"] is False
        assert r_pdf["pdfDocument"] is not None
        assert "export_pdf" in r_pdf["toolsCalled"]
        assert r_pdf["pdfDocument"]["downloadUrl"].startswith("/api/teacher-agent/pdfs/")
    finally:
        store.close()


def test_workspace_file_request_skips_course_auto_grounding():
    from backend.teacher_agent.orchestrator import _is_workspace_file_request, _needs_auto_grounding

    sql_docx_xlsx = (
        "Сделай два файла: Word документ (.docx) с кратким планом урока по SQL JOIN "
        "и Excel таблицу (.xlsx) с 3 студентами и формулой среднего балла"
    )
    assert _is_workspace_file_request(sql_docx_xlsx) is True
    assert _is_workspace_file_request("Сделай видео mp4 с заставкой") is True
    assert _is_workspace_file_request("Прочитай прикреплённый docx и скажи оценки") is False
    assert _is_workspace_file_request("Что сдавать по JOIN?") is False
    assert _is_workspace_file_request("Сделай таблицу в ответе") is False

    base_artifacts = {
        "toolsCalled": [],
        "draft": None,
        "preview": None,
        "presentation": None,
        "pdfDocument": None,
        "generatedFiles": [],
        "scheduleCard": None,
        "searchCard": None,
        "courseProposal": None,
        "publishProposal": None,
        "announcementProposal": None,
        "hasConflict": False,
        "readOnlyBlocked": False,
    }
    for mode in ("chat", "work"):
        assert _needs_auto_grounding(
            sql_docx_xlsx,
            None,
            dict(base_artifacts),
            agent_mode=mode,
        ) is False
        with_files = dict(base_artifacts, generatedFiles=[{"id": "file-1", "ext": "docx"}])
        assert _needs_auto_grounding(
            sql_docx_xlsx,
            None,
            with_files,
            agent_mode=mode,
        ) is False

    pptx_artifacts = dict(base_artifacts, generatedFiles=[{"id": "file-2", "ext": "pptx"}])
    assert _needs_auto_grounding(
        "Сделай слайды .pptx про SQL JOIN",
        None,
        pptx_artifacts,
        agent_mode="chat",
    ) is False


def test_non_demo_teacher_join_requirements_does_not_fail_with_missing_db_course(tmp_path: Path):
    store, _tools, orch = _make_orchestrator(tmp_path)
    try:
        res = asyncio.run(
            orch.handle_message(
                message="«Что требуется для практики по JOIN у ИС-21?»",
                owner_id="real-teacher-42",
                agent_mode="work",
            )
        )
        assert res["ok"] is True
        assert "не найден или недоступен" not in res["reply"]
        assert "show_course_requirements" in res["toolsCalled"]
        assert "Базы данных" in res["reply"] or "Практика 4" in res["reply"] or ".sql" in res["reply"]
    finally:
        store.close()


def test_prepare_assignment_proposal_adaptive_plan_via_llm_with_and_without_hw(tmp_path: Path):
    from backend.teacher_agent.mcp_registry import list_mcp_tools

    mcp_prop_def = next(t for t in list_mcp_tools(agent_mode="work") if t["name"] == "prepare_assignment_proposal")
    req_fields = set(mcp_prop_def["inputSchema"].get("required") or [])
    assert {"query", "duration_min", "topics"} <= req_fields
    assert "homework" not in req_fields

    captured_tool_msgs: list[dict[str, Any]] = []
    mode_flag = {"with_hw": True}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/usage"):
            return httpx.Response(200, json={"remaining": 5000})
        if req.url.path.endswith("/chat/completions"):
            payload = json.loads(req.content.decode("utf-8"))
            assert payload["max_tokens"] == 4096
            msgs = payload.get("messages", [])
            if msgs and msgs[-1].get("role") == "tool":
                captured_tool_msgs.append(json.loads(msgs[-1]["content"]))
                return httpx.Response(
                    200,
                    json={"choices": [{"message": {"role": "assistant", "content": "Адаптивный план на 120 минут готов."}}]},
                )
            args: dict[str, Any] = {
                "query": "Подготовь большую практику по JOIN на 120 минут для ИС-21",
                "group_name": "ИС-21",
                "duration_min": 120,
                "topics": [
                    {
                        "title": f"Тема {i}",
                        "minutes": 30,
                        "content_md": f"```sql\nSELECT * FROM t{i};\n```",
                        "quiz": [
                            {
                                "prompt": f"Вопрос {i}",
                                "options": ["Да", "Нет"],
                                "answer": 0,
                            }
                        ],
                    }
                    for i in range(1, 5)
                ],
            }
            if mode_flag["with_hw"]:
                args["homework"] = {
                    "title": "ДЗ по SQL JOIN",
                    "content_md": "Выполнить запросы в `.sql`.",
                    "deliverable_format": "Файл .sql",
                    "rubric": [{"name": "Запросы", "maxPoints": 10}],
                }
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
                                        "id": "call_adapt",
                                        "type": "function",
                                        "function": {
                                            "name": "prepare_assignment_proposal",
                                            "arguments": json.dumps(args, ensure_ascii=False),
                                        },
                                    }
                                ],
                            }
                        }
                    ]
                },
            )
        return httpx.Response(404)

    store, _tools, orch = _make_orchestrator(tmp_path, api_key="secret", transport=httpx.MockTransport(handler))
    try:
        r_with = asyncio.run(
            orch.handle_message(
                message="Подготовь практику по SQL JOIN на 120 минут для ИС-21",
                owner_id=DEMO_OWNER_ID,
                agent_mode="work",
            )
        )
        assert r_with["ok"] is True
        dc = r_with["courseProposal"]["draftContent"]
        assert dc["totalPlanMinutes"] == 120
        assert dc["planTopicsCount"] == 4
        assert dc["hasHomeworkDraftTopic"] is True
        assert len(dc["topicsPlan"]) == 5
        assert "SELECT * FROM t1" in dc["topicsPlan"][0]["steps"][0]["contentMd"]
        assert dc["topicsPlan"][0]["steps"][1]["kind"] == "test"
        # Проверяем, что назад в LLM ушло сжатое представление без дублирования steps/blocks
        assert captured_tool_msgs and "planSummary" in captured_tool_msgs[-1]
        assert "steps" not in captured_tool_msgs[-1]["courseProposal"]["draftContent"]["topicsPlan"][0]

        mode_flag["with_hw"] = False
        r_no = asyncio.run(
            orch.handle_message(
                message="Подготовь практику по SQL JOIN на 120 минут без ДЗ для ИС-21",
                owner_id=DEMO_OWNER_ID,
                agent_mode="work",
            )
        )
        assert r_no["ok"] is True
        dc_no = r_no["courseProposal"]["draftContent"]
        assert dc_no["totalPlanMinutes"] == 120
        assert dc_no["planTopicsCount"] == 4
        assert dc_no["hasHomeworkDraftTopic"] is False
        assert len(dc_no["topicsPlan"]) == 4
    finally:
        store.close()


def test_429_propagates_exact_upstream_reason_and_redacts_secrets(tmp_path: Path) -> None:
    from backend.teacher_agent.orchestrator_helpers import _format_rate_limit_error

    case = {"mode": "contest_ru"}

    def handler(request: httpx.Request) -> httpx.Response:
        if case["mode"] == "contest_ru":
            return httpx.Response(429, json={"error": "Недостаточно токенов для запроса и ответа"})
        if case["mode"] == "openai_quota":
            return httpx.Response(429, json={"error": {"message": "You exceeded your current quota"}})
        if case["mode"] == "secret_leak":
            return httpx.Response(
                429,
                json={"error": "Quota exceeded for rk_secret_team_key and sk-testkey1234567890"},
            )
        return httpx.Response(429, text="<!DOCTYPE html><html><body>429 Too Many Requests</body></html>")

    store, _tools, orch = _make_orchestrator(
        tmp_path,
        api_key="rk_secret_team_key",
        transport=httpx.MockTransport(handler),
    )
    try:
        r_ru = asyncio.run(orch.handle_message(message="Подготовь практику по JOIN", owner_id=DEMO_OWNER_ID))
        assert r_ru["ok"] is False
        assert "429" in r_ru["error"]
        assert "Недостаточно токенов для запроса и ответа" in r_ru["error"]

        case["mode"] = "openai_quota"
        r_en = asyncio.run(orch.handle_message(message="Подготовь практику по JOIN", owner_id=DEMO_OWNER_ID))
        assert r_en["ok"] is False
        assert "Недостаточно токенов на шлюзе" in r_en["error"]
        assert "You exceeded your current quota" in r_en["error"]
        assert "429" in r_en["error"]

        case["mode"] = "secret_leak"
        r_sec = asyncio.run(orch.handle_message(message="Ещё вопрос", owner_id=DEMO_OWNER_ID))
        assert r_sec["ok"] is False
        assert "[redacted]" in r_sec["error"]
        assert "rk_secret_team_key" not in r_sec["error"]
        assert "sk-testkey1234567890" not in r_sec["error"]

        case["mode"] = "html"
        r_html = asyncio.run(orch.handle_message(message="Ещё вопрос", owner_id=DEMO_OWNER_ID))
        assert r_html["ok"] is False
        assert "429" in r_html["error"]
        assert "<html" not in r_html["error"].lower()

        generic_msg = _format_rate_limit_error("GigaChat", '{"error": "rate limit"}')
        assert generic_msg == "Превышен лимит запросов или квоты токенов GigaChat (429)."
    finally:
        store.close()


