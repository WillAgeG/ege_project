"""Тесты MCP Resources (`vektor://...`), JSON-RPC `resources/*`, DSH loopback-моста и REST API."""

from __future__ import annotations

import json
from pathlib import Path
import urllib.request

from fastapi.testclient import TestClient
import pytest

from backend.config import load_settings
from backend.main import create_app
from backend.teacher_agent import (
    TeacherAgentConfig,
    TeacherAgentStore,
    TeacherAgentTools,
    ensure_demo_hw_submissions,
    handle_mcp_jsonrpc,
    list_mcp_resource_templates,
    list_mcp_resources,
    read_mcp_resource,
)
from backend.teacher_agent.dsh_mcp_bridge import DshTurnContext, VektorMcpHttpBridge
from backend.teacher_agent.seed import seed_demo_stand
from tests.pg_test_utils import get_test_pg_url


def _cfg(tmp_path: Path) -> TeacherAgentConfig:
    return TeacherAgentConfig(
        api_key=None,
        base_url="https://contest.ctai.dev/v1",
        model="ai-sage/GigaChat3-10B-A1.8B",
        timeout_sec=10.0,
        stand_now_iso="2026-12-02T08:00:00+09:00",
        tz_name="Asia/Yakutsk",
        database_url=get_test_pg_url(tmp_path / "ta_res"),
        data_dir=tmp_path,
        presentations_dir=tmp_path / "presentations",
    )


def test_mcp_resources_list_read_and_owner_isolation(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path)
    store = TeacherAgentStore(cfg.database_url, data_dir=cfg.data_dir)
    try:
        seed_demo_stand(
            store,
            reset=True,
            stand_now_iso=cfg.stand_now_iso,
            presentations_dir=cfg.presentations_dir,
        )
        ensure_demo_hw_submissions(store, "demo-teacher")

        listed = list_mcp_resources(store, "demo-teacher", include_ui_meta=False)
        uris = {r["uri"] for r in listed["resources"]}
        assert {
            "vektor://courses",
            "vektor://courses/db",
            "vektor://courses/db/materials",
            "vektor://schedule/upcoming",
            "vektor://schedule/all",
            "vektor://drafts",
            "vektor://homework/pending",
            "vektor://projects",
            "vektor://automations",
        }.issubset(uris)

        tpls = list_mcp_resource_templates(include_ui_meta=False)
        tpl_uris = {t["uriTemplate"] for t in tpls["resourceTemplates"]}
        assert "vektor://courses/{course_id}" in tpl_uris
        assert "vektor://projects/{project_id}" in tpl_uris

        # Чтение курса, материалов, JSON-расписания и автоматизаций
        c_doc = read_mcp_resource(store, "demo-teacher", "vektor://courses/db")
        assert c_doc["contents"][0]["mimeType"] == "text/markdown"
        assert "Базы данных" in c_doc["contents"][0]["text"]

        s_json = read_mcp_resource(store, "demo-teacher", "vektor://schedule/all")
        assert s_json["contents"][0]["mimeType"] == "application/json"
        parsed = json.loads(s_json["contents"][0]["text"])
        assert isinstance(parsed["schedule"], list) and len(parsed["schedule"]) >= 1

        # Создаём курс, черновик, проект для teacher-a и проверяем изоляцию владельцев
        store.create_course(
            course_id="c-a",
            title="Приватный курс А",
            groups=["А-1"],
            owner_id="teacher-a",
        )
        dr = store.create_draft(
            owner_id="teacher-a",
            kind="homework",
            course_id="c-a",
            group_name="А-1",
            title="Приватный черновик А",
            content_md="# Секрет",
        )
        pr = store.create_work_project(
            owner_id="teacher-a",
            title="Приватный проект А",
            instructions="Инструкция А",
            files=[{"name": "notes.md", "content": "Текст заметки А"}],
        )

        # Владелец А видит и читает свои ресурсы
        pr_res = read_mcp_resource(store, "teacher-a", f"vektor://projects/{pr['id']}")
        assert "notes.md" in pr_res["contents"][0]["text"]
        assert "Текст заметки А" in pr_res["contents"][0]["text"]

        # Владелец Б не может прочитать чужой курс/черновик/проект
        with pytest.raises(PermissionError):
            read_mcp_resource(store, "teacher-b", "vektor://courses/c-a")
        with pytest.raises(PermissionError):
            read_mcp_resource(store, "teacher-b", f"vektor://drafts/{dr['id']}")
        with pytest.raises(PermissionError):
            read_mcp_resource(store, "teacher-b", f"vektor://projects/{pr['id']}")

        with pytest.raises(ValueError):
            read_mcp_resource(store, "teacher-a", "https://example.com/secret")
        with pytest.raises(LookupError):
            read_mcp_resource(store, "teacher-a", "vektor://drafts/missing-id")
    finally:
        store.close()


def test_mcp_jsonrpc_and_dsh_bridge_resources_protocol(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path)
    store = TeacherAgentStore(cfg.database_url, data_dir=cfg.data_dir)
    seed_demo_stand(
        store,
        reset=True,
        stand_now_iso=cfg.stand_now_iso,
        presentations_dir=cfg.presentations_dir,
    )
    tools = TeacherAgentTools(store, cfg)
    bridge = VektorMcpHttpBridge(store=store)
    try:
        # 1. Прямой JSON-RPC обработчик (POST /api/teacher-agent/mcp)
        init_res = handle_mcp_jsonrpc({"id": 1, "method": "initialize"}, tools=tools, owner_id="demo-teacher")
        assert init_res["result"]["capabilities"]["resources"] == {"subscribe": False, "listChanged": False}

        list_res = handle_mcp_jsonrpc({"id": 2, "method": "resources/list"}, tools=tools, owner_id="demo-teacher")
        assert any(r["uri"] == "vektor://courses/db" for r in list_res["result"]["resources"])

        tpl_res = handle_mcp_jsonrpc({"id": 3, "method": "resources/templates/list"}, tools=tools, owner_id="demo-teacher")
        assert any(t["uriTemplate"] == "vektor://courses/{course_id}" for t in tpl_res["result"]["resourceTemplates"])

        read_res = handle_mcp_jsonrpc(
            {"id": 4, "method": "resources/read", "params": {"uri": "vektor://courses/db/materials"}},
            tools=tools,
            owner_id="demo-teacher",
        )
        assert "SQL JOIN" in read_res["result"]["contents"][0]["text"]

        # 2. Loopback HTTP мост для DSH (@deepseek-ai/dsh-mcp-client + mcp-resources)
        chan_url = bridge.register_channel("chan-res-1", "work", owner_id="demo-teacher")
        from datetime import date

        ctx = DshTurnContext(
            owner_id="demo-teacher",
            session_id="work-res-1",
            agent_mode="work",
            selected_course=None,
            active_draft_id=None,
            session_memory=None,
            message="прочитай ресурс курса",
            request_id="req-br-1",
            trace_id="tr-br-1",
            now_date=date(2026, 12, 2),
            artifacts={"sources": []},
        )
        bridge.set_turn_context("chan-res-1", ctx)

        def _post_rpc(payload: dict) -> dict:
            req = urllib.request.Request(
                chan_url,
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": bridge.auth_header(),
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                return json.loads(resp.read().decode("utf-8"))

        b_init = _post_rpc({"jsonrpc": "2.0", "id": 10, "method": "initialize", "params": {}})
        assert b_init["result"]["capabilities"]["resources"] == {"subscribe": False, "listChanged": False}

        b_list = _post_rpc({"jsonrpc": "2.0", "id": 11, "method": "resources/list", "params": {}})
        assert any(r["uri"] == "vektor://schedule/upcoming" for r in b_list["result"]["resources"])

        b_read = _post_rpc(
            {"jsonrpc": "2.0", "id": 12, "method": "resources/read", "params": {"uri": "vektor://courses/db"}}
        )
        assert "Базы данных" in b_read["result"]["contents"][0]["text"]
        assert any(s.get("docId") == "vektor://courses/db" for s in ctx.artifacts["sources"])
    finally:
        bridge.close()
        store.close()


def test_rest_mcp_resources_endpoints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dsn = get_test_pg_url(tmp_path / "mcp_rest")
    monkeypatch.setenv("DATABASE_URL", dsn)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("TEACHER_AGENT_PRESENTATIONS_DIR", str(tmp_path / "presentations"))
    monkeypatch.setenv("DEV_DEMO_MODE", "1")
    monkeypatch.setenv("SCHEDULER_ENABLED", "0")
    monkeypatch.delenv("CONTEST_GIGACHAT_API_KEY", raising=False)

    app = create_app(load_settings())
    with TestClient(app) as client:
        assert client.get("/api/teacher-agent/mcp/resources").status_code == 401
        r_reg = client.post(
            "/api/auth/register",
            json={"username": "ta_mcp_res_u", "password": "secret123", "displayName": "Преподаватель MCP", "role": "tutor"},
        )
        assert r_reg.status_code == 200
        uid = int(r_reg.json()["user"]["id"])
        seed_demo_stand(
            app.state.teacher_agent_store,
            reset=True,
            presentations_dir=app.state.teacher_agent_config.presentations_dir,
            owner_id=f"user-{uid}",
        )

        r_list = client.get("/api/teacher-agent/mcp/resources")
        assert r_list.status_code == 200
        data = r_list.json()
        assert data["ok"] is True
        assert data["server"] == "vektor"
        assert len(data["categories"]) == 4
        assert any(r["uri"] == "vektor://courses/db" for r in data["resources"])
        assert any(t["uriTemplate"] == "vektor://courses/{course_id}" for t in data["templates"])

        r_read = client.get("/api/teacher-agent/mcp/resources/read", params={"uri": "vektor://courses/db"})
        assert r_read.status_code == 200
        doc = r_read.json()
        assert doc["ok"] is True
        assert doc["mimeType"] == "text/markdown"
        assert "Базы данных" in doc["text"]
        assert doc["meta"]["chars"] > 10

        r_bad = client.get("/api/teacher-agent/mcp/resources/read", params={"uri": "http://bad/uri"})
        assert r_bad.status_code == 400

        r_miss = client.get("/api/teacher-agent/mcp/resources/read", params={"uri": "vektor://courses/no-such-course"})
        assert r_miss.status_code == 404
