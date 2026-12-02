"""Тесты Code Mode (Rust `pydantic-monty`) для MCP, DSH-моста, оркестратора и Activity Trace."""

from __future__ import annotations

import asyncio
from datetime import date
import json
from pathlib import Path
from typing import Any
import urllib.request

import httpx

from backend.teacher_agent.activity_trace import build_mcp_tool_step
from backend.teacher_agent.code_mode import (
    execute_code_mode_script,
    search_code_mode_tools,
)
from backend.teacher_agent.config import TeacherAgentConfig
from backend.teacher_agent.dsh_mcp_bridge import DshTurnContext, VektorMcpHttpBridge
from backend.teacher_agent.mcp_registry import handle_mcp_jsonrpc
from backend.teacher_agent.orchestrator import TeacherAgentOrchestrator
from backend.teacher_agent.seed import DEMO_OWNER_ID, seed_demo_stand
from backend.teacher_agent.store import TeacherAgentStore
from backend.teacher_agent.tools import TeacherAgentTools
from tests.pg_test_utils import get_test_pg_url, track_closeable


def _make_env(
    tmp_path: Path,
    *,
    gemini_key: str | None = "gem_cm_key",
) -> tuple[TeacherAgentStore, TeacherAgentTools, TeacherAgentConfig]:
    dsn = get_test_pg_url(tmp_path / "ta_code_mode")
    cfg = TeacherAgentConfig(
        api_key="rk_cm_test",
        base_url="https://contest.ctai.dev/v1",
        model="ai-sage/GigaChat3-10B-A1.8B",
        timeout_sec=15.0,
        stand_now_iso="2026-12-02T08:00:00+09:00",
        tz_name="Asia/Yakutsk",
        database_url=dsn,
        data_dir=tmp_path,
        presentations_dir=tmp_path / "pres",
        gemini_api_key=gemini_key,
        gemini_decision_model="gemini-decision-1",
        gemini_decision_enabled=bool(gemini_key),
    )
    store = TeacherAgentStore(dsn, data_dir=tmp_path)
    track_closeable(store)
    seed_demo_stand(store, reset=True, presentations_dir=cfg.presentations_dir)
    return store, TeacherAgentTools(store, cfg), cfg


def test_search_code_mode_tools_chat_vs_work_and_gating() -> None:
    full_work = search_code_mode_tools(query="", agent_mode="work")
    full_chat = search_code_mode_tools(query="", agent_mode="chat")

    work_names = {t["name"] for t in full_work["tools"]}
    chat_names = {t["name"] for t in full_chat["tools"]}

    assert "save_draft" in work_names
    assert "create_scheduled_task" in work_names
    assert "save_draft" not in chat_names
    assert "create_scheduled_task" not in chat_names
    assert {"get_schedule", "search_course", "get_current_time"} <= chat_names
    assert "resourcesApi" in full_chat

    q_sched = search_code_mode_tools(query="расписание", agent_mode="chat")
    assert any(t["name"] == "get_schedule" for t in q_sched["tools"])
    assert any("vektor.get_schedule(" in t["signature"] for t in q_sched["tools"])

    cat_auto = search_code_mode_tools(category="automations", agent_mode="work")
    assert {"create_scheduled_task", "list_scheduled_tasks", "start_background_job"} <= {
        t["name"] for t in cat_auto["tools"]
    }

    gated = search_code_mode_tools(
        query="",
        agent_mode="chat",
        allowed_tools=frozenset({"get_schedule", "save_draft"}),
    )
    assert "save_draft" not in {t["name"] for t in gated["tools"]}

    strict = search_code_mode_tools(
        query="",
        agent_mode="work",
        allowed_tools=frozenset({"review_submission"}),
        strict_tool_gate=True,
    )
    assert [t["name"] for t in strict["tools"]] == ["review_submission"]
    assert "resourcesApi" not in strict

    empty_gate = search_code_mode_tools(
        query="",
        agent_mode="chat",
        allowed_tools=frozenset(),
    )
    assert empty_gate["count"] == 0
    assert "resourcesApi" not in empty_gate


def test_execute_code_mode_monty_chaining_resources_and_guards(tmp_path: Path) -> None:
    store, tools, _ = _make_env(tmp_path)
    try:
        artifacts: dict[str, Any] = {"sources": []}
        called: list[str] = []

        def caller(name: str, args: dict[str, Any]) -> dict[str, Any]:
            called.append(name)
            return tools.dispatch_tool(
                name,
                args,
                owner_id=DEMO_OWNER_ID,
                request_id="req-cm",
                trace_id="tr-cm",
            )

        # 1. Цепочка инструментов + MCP resource + stdlib Python внутри Rust pydantic-monty (без явного import vektor)
        script = """
import json
sched = vektor.get_schedule({"period": "today"})
course = vektor.search_course("JOIN", course="db")
res_list = vektor.list_resources()
db_res = vektor.read_resource("vektor://courses/db")
sched_res = vektor.read_resource("vektor://schedule/all")
print("lessons:", len(sched.get("lessons") or []))
{
    "lessonsCount": len(sched.get("lessons") or []),
    "matchesCount": len(course.get("matches") or []),
    "resourcesCount": len(res_list.get("resources") or []),
    "dbOk": db_res.get("ok") and bool(db_res.get("text")),
    "hasData": isinstance(sched_res.get("data"), (dict, list)),
}
"""
        out = execute_code_mode_script(
            code=script,
            tool_caller=caller,
            agent_mode="chat",
            store=store,
            owner_id=DEMO_OWNER_ID,
            artifacts=artifacts,
        )
        assert out["ok"] is True
        assert out["result"]["lessonsCount"] >= 1
        assert out["result"]["matchesCount"] >= 1
        assert out["result"]["resourcesCount"] >= 1
        assert out["result"]["dbOk"] is True
        assert out["result"]["hasData"] is True
        assert "lessons:" in out["stdout"]
        assert called == ["get_schedule", "search_course"]
        assert any(s.get("docId") == "vektor://courses/db" for s in artifacts["sources"])

        # 2. Переменная `result = ...` без финального выражения
        res_var = execute_code_mode_script(
            code='info = vektor.get_current_time()\nresult = {"tz": info.get("timezone"), "ok": info.get("ok")}',
            tool_caller=caller,
            agent_mode="chat",
        )
        assert res_var["ok"] is True
        assert res_var["result"]["ok"] is True
        assert res_var["result"]["tz"]

        # 3. Режим «Чат» блокирует запись
        ro_artifacts: dict[str, Any] = {}
        ro_out = execute_code_mode_script(
            code='vektor.save_draft(title="Запрещено", content_md="x")',
            tool_caller=caller,
            agent_mode="chat",
            artifacts=ro_artifacts,
        )
        assert ro_out["ok"] is True
        assert ro_out["result"]["readOnlyBlocked"] is True
        assert ro_artifacts.get("readOnlyBlocked") is True
        assert ro_artifacts.get("suggestedMode") == "work"

        # 4. Понижение UI-карточки до data-only в нестрогом policy gate
        downgraded_calls: list[str] = []
        down_out = execute_code_mode_script(
            code='vektor.show_schedule_card(period="today")',
            tool_caller=lambda n, a: (downgraded_calls.append(n), caller(n, a))[1],
            agent_mode="work",
            allowed_tools=frozenset({"get_schedule"}),
            strict_tool_gate=False,
        )
        assert down_out["ok"] is True
        assert downgraded_calls == ["get_schedule"]

        # 5. Строгий карантин пропускает только review_submission
        strict_out = execute_code_mode_script(
            code=(
                'a = vektor.get_schedule(period="today")\n'
                'b = vektor.list_resources()\n'
                '{"schedBlk": a.get("blockedByTurnPolicy"), "resBlk": b.get("blockedByTurnPolicy")}'
            ),
            tool_caller=caller,
            agent_mode="work",
            allowed_tools=frozenset({"review_submission"}),
            strict_tool_gate=True,
        )
        assert strict_out["ok"] is True
        assert strict_out["result"] == {"schedBlk": True, "resBlk": True}

        # 6. AST-защита и лимиты песочницы
        for bad_code in (
            "import os\nos.listdir('.')",
            "open('/etc/passwd').read()",
            "eval('1+1')",
            "(1).__class__.__mro__",
        ):
            bad_res = execute_code_mode_script(code=bad_code, tool_caller=caller)
            assert bad_res["ok"] is False

        loop_res = execute_code_mode_script(
            code="x = 0\nwhile True:\n    x += 1",
            tool_caller=caller,
            feed_timeout_secs=0.25,
        )
        assert loop_res["ok"] is False
        assert "лимит" in loop_res["error"].lower()

        budget_res = execute_code_mode_script(
            code="vektor.get_current_time()\nvektor.get_current_time()\nvektor.get_current_time()",
            tool_caller=caller,
            max_tool_calls=2,
        )
        assert budget_res["ok"] is False
        assert "лимит" in budget_res["error"].lower()
    finally:
        store.close()


def test_dsh_mcp_bridge_code_mode_and_activity_trace(tmp_path: Path) -> None:
    store, tools, _ = _make_env(tmp_path)
    bridge = VektorMcpHttpBridge(store=store)
    try:
        events: list[dict[str, Any]] = []
        artifacts: dict[str, Any] = {"toolsCalled": [], "sources": [], "uiBlocks": []}

        def executor(name: str, args: dict[str, Any], ctx: DshTurnContext) -> dict[str, Any]:
            artifacts["toolsCalled"].append(name)
            return tools.dispatch_tool(name, args, owner_id=ctx.owner_id, request_id="r-br", trace_id="tr-br")

        bridge.set_tool_executor(executor)

        url_cm = bridge.register_channel("chan-cm-on", "work", owner_id=DEMO_OWNER_ID, code_mode=True)
        url_classic = bridge.register_channel("chan-cm-off", "chat", owner_id=DEMO_OWNER_ID, code_mode=False)

        bridge.set_turn_context(
            "chan-cm-on",
            DshTurnContext(
                owner_id=DEMO_OWNER_ID,
                session_id="sess-cm",
                agent_mode="work",
                selected_course="db",
                active_draft_id=None,
                session_memory=None,
                message="Собери расписание и курс JOIN",
                request_id="req-cm",
                trace_id="tr-cm",
                now_date=date(2026, 12, 2),
                allowed_tools=frozenset({"get_schedule", "search_course"}),
                artifacts=artifacts,
                on_event=events.append,
            ),
        )

        def post_rpc(url: str, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
            body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}).encode("utf-8")
            req = urllib.request.Request(
                url,
                data=body,
                headers={"Authorization": bridge.auth_header(), "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                return json.loads(resp.read().decode("utf-8"))

        cm_list = post_rpc(url_cm, "tools/list")
        assert [t["name"] for t in cm_list["result"]["tools"]] == ["search_tools", "execute_code"]

        classic_list = post_rpc(url_classic, "tools/list")
        assert len(classic_list["result"]["tools"]) > 5

        search_rpc = post_rpc(url_cm, "tools/call", {"name": "search_tools", "arguments": {"query": "course"}})
        assert search_rpc["result"]["isError"] is False
        search_payload = json.loads(search_rpc["result"]["content"][0]["text"])
        assert any(t["name"] == "search_course" for t in search_payload["tools"])

        exec_rpc = post_rpc(
            url_cm,
            "tools/call",
            {
                "name": "execute_code",
                "arguments": {
                    "summary": "Проверка расписания и темы JOIN",
                    "code": (
                        "s = vektor.get_schedule(period='today')\n"
                        "c = vektor.search_course(query='JOIN', course='db')\n"
                        "{'lessons': len(s.get('lessons') or []), 'matches': len(c.get('matches') or [])}"
                    ),
                },
            },
        )
        assert exec_rpc["result"]["isError"] is False
        exec_payload = json.loads(exec_rpc["result"]["content"][0]["text"])
        assert exec_payload["ok"] is True
        assert exec_payload["result"]["lessons"] >= 1
        assert exec_payload["result"]["matches"] >= 1
        assert artifacts["toolsCalled"] == ["get_schedule", "search_course"]
        assert artifacts["codeModeUsed"] is True

        steps = [e["step"] for e in events if e.get("type") == "step" and isinstance(e.get("step"), dict)]
        exec_done = next(s for s in steps if s.get("toolName") == "execute_code" and s.get("status") == "done")
        assert exec_done["title"] == "Code Mode · Python"
        assert exec_done["ext"] == "py"
        assert exec_done["diff"]
        assert exec_done["summary"] == "2 выз."

        step_helper = build_mcp_tool_step("s1", "search_tools", {"query": "pdf"}, status="done", result={"count": 3}, duration_ms=12)
        assert step_helper["title"] == "Поиск инструментов"
        assert step_helper["summary"] == "3 инстр."
    finally:
        bridge.close()
        store.close()


def test_orchestrator_direct_code_mode_and_jsonrpc(tmp_path: Path) -> None:
    store, tools, cfg = _make_env(tmp_path, gemini_key="gem_cm_key")
    try:
        # 1. Публичный JSON-RPC tools/list (code_mode=True) + tools/call
        rpc_list = handle_mcp_jsonrpc(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {"mode": "work", "code_mode": True}},
            tools=tools,
            owner_id=DEMO_OWNER_ID,
        )
        assert [t["name"] for t in rpc_list["result"]["tools"]] == ["search_tools", "execute_code"]

        rpc_exec = handle_mcp_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "execute_code",
                    "mode": "chat",
                    "arguments": {"code": "len(vektor.get_schedule(period='today').get('lessons') or [])"},
                },
            },
            tools=tools,
            owner_id=DEMO_OWNER_ID,
        )
        assert rpc_exec["result"]["isError"] is False
        assert rpc_exec["result"]["structuredContent"]["result"] >= 1

        # 2. Прямой _run_gigachat_loop через Code Mode
        def decision_handler(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "answers": {
                        "primary_intent": {"choice": "create_assignment", "confidence": 0.94, "probabilities": {"create_assignment": 0.94}},
                        "show_schedule_card": {"noul": 0.02},
                        "show_course_requirements": {"noul": 0.05},
                        "needs_schedule_data": {"noul": 0.90},
                        "needs_course_data": {"noul": 0.92},
                        "needs_assignment_tool": {"noul": 0.95},
                        "needs_publish_tool": {"noul": 0.01},
                        "needs_announcement_tool": {"noul": 0.01},
                        "needs_export_tool": {"noul": 0.01},
                        "needs_review_tool": {"noul": 0.01},
                        "needs_remote_files": {"noul": 0.01},
                        "needs_automations": {"noul": 0.01},
                        "requires_write_mode": {"noul": 0.92},
                    }
                },
            )

        captured_payloads: list[dict[str, Any]] = []
        turn_n = {"i": 0}

        def llm_handler(req: httpx.Request) -> httpx.Response:
            if req.url.path.endswith("/usage"):
                return httpx.Response(200, json={"remaining": 5000})
            if req.url.path.endswith("/chat/completions"):
                payload = json.loads(req.content.decode("utf-8"))
                captured_payloads.append(payload)
                turn_n["i"] += 1
                if turn_n["i"] == 1:
                    py_script = (
                        "sched = vektor.get_schedule(period='today')\n"
                        "crs = vektor.search_course(query='JOIN', course='db', include_proposal=True)\n"
                        "prop = vektor.prepare_assignment_proposal(query='План и задание по JOIN для ИС-21')\n"
                        "{'lessons': len(sched.get('lessons') or []), 'matches': len(crs.get('matches') or []), 'propOk': prop.get('ok')}"
                    )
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
                                                "id": "call_cm_1",
                                                "type": "function",
                                                "function": {
                                                    "name": "execute_code",
                                                    "arguments": json.dumps({"code": py_script, "summary": "План и задание по JOIN"}, ensure_ascii=False),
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
                    json={"choices": [{"message": {"role": "assistant", "content": "План и задание по JOIN подготовлены через Code Mode."}}]},
                )
            return httpx.Response(404)

        orch = TeacherAgentOrchestrator(
            tools,
            cfg,
            http_transport=httpx.MockTransport(llm_handler),
            decision_http_transport=httpx.MockTransport(decision_handler),
        )
        emitted: list[dict[str, Any]] = []
        res = asyncio.run(
            orch.handle_message(
                message="Собери план и задание по JOIN для ИС-21",
                owner_id=DEMO_OWNER_ID,
                agent_mode="work",
                on_event=emitted.append,
            )
        )
        assert res["ok"] is True
        assert res.get("codeModeUsed") is True
        assert set(res["toolsCalled"]) == {"get_schedule", "search_course", "prepare_assignment_proposal"}
        assert res["courseProposal"] is not None
        assert [t["function"]["name"] for t in captured_payloads[0]["tools"]] == ["search_tools", "execute_code"]
        assert "[Code Mode" in captured_payloads[0]["messages"][0]["content"]
        assert any(
            e.get("type") == "step" and (e.get("step") or {}).get("toolName") == "execute_code"
            for e in emitted
        )

        # 3. Отключение codeMode через work_tools={"codeMode": False} возвращает классические схемы
        captured_payloads.clear()
        turn_n["i"] = 0

        def llm_classic_handler(req: httpx.Request) -> httpx.Response:
            if req.url.path.endswith("/usage"):
                return httpx.Response(200, json={"remaining": 5000})
            if req.url.path.endswith("/chat/completions"):
                payload = json.loads(req.content.decode("utf-8"))
                captured_payloads.append(payload)
                return httpx.Response(
                    200,
                    json={"choices": [{"message": {"role": "assistant", "content": "Классический режим."}}]},
                )
            return httpx.Response(404)

        orch_classic = TeacherAgentOrchestrator(
            tools,
            cfg,
            http_transport=httpx.MockTransport(llm_classic_handler),
            decision_http_transport=httpx.MockTransport(decision_handler),
        )
        asyncio.run(
            orch_classic.handle_message(
                message="Собери план и задание по JOIN для ИС-21",
                owner_id=DEMO_OWNER_ID,
                agent_mode="work",
                work_tools={"codeMode": False},
            )
        )
        classic_names = [t["function"]["name"] for t in captured_payloads[0]["tools"]]
        assert "execute_code" not in classic_names
        assert {"get_schedule", "search_course", "prepare_assignment_proposal"} <= set(classic_names)
    finally:
        store.close()
