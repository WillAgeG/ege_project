"""Тесты изолированного sandbox-воркера DeepSeek Harness (`deepseek-harness-sdk`)."""

from __future__ import annotations

import asyncio
import http.server
import json
from pathlib import Path
import threading
from typing import Any
import urllib.request

from fastapi.testclient import TestClient
import pytest

from backend.config import Settings
from backend.main import create_app
from tests.pg_test_utils import get_test_pg_url
from backend.teacher_agent.dsh_worker import (
    DshSandboxWorker,
    DshWorkerConfig,
    build_sanitized_child_env,
    session_paths,
    stage_workspace_files,
)


def _make_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, dev_demo_mode: bool = True):
    monkeypatch.delenv("TEACHER_AGENT_DATABASE_URL", raising=False)
    monkeypatch.delenv("DSH_WORKER_ENABLED", raising=False)
    settings = Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / "app"),
        env="development",
        dev_demo_mode=False,
    )
    return create_app(settings)


def _auth_ta(client: TestClient, app, username: str = "ta_dsh_user", *, seed: bool = False) -> str:
    r = client.post(
        "/api/auth/register",
        json={"username": username, "password": "secret123", "displayName": "Преподаватель DSH", "role": "tutor"},
    )
    assert r.status_code == 200, r.text
    owner_id = f"user-{int(r.json()['user']['id'])}"
    if seed:
        from backend.teacher_agent.seed import seed_demo_stand

        seed_demo_stand(
            app.state.teacher_agent_store,
            reset=True,
            presentations_dir=app.state.teacher_agent_config.presentations_dir,
            owner_id=owner_id,
        )
    return owner_id


def test_dsh_env_scrubbing_workspace_staging_and_prod_guard(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dsh_home = tmp_path / "dsh_home"
    tmp_dir = tmp_path / "tmp"
    ws = tmp_path / "workspace"
    ws.mkdir(parents=True, exist_ok=True)

    # 1. Чувствительные переменные хоста зануляются в окружении подпроцесса
    fake_host_env = {
        "PATH": "/usr/bin:/bin",
        "TZ": "Asia/Yakutsk",
        "DATABASE_URL": "postgresql://prod:secret@db/vektor",
        "SESSION_SECRET": "super-session-secret",
        "ADMIN_TOKEN": "adm-123",
        "YOOKASSA_SECRET_KEY": "yk-secret",
        "TELEGRAM_BOT_TOKEN": "tg-token",
        "CONTEST_GIGACHAT_API_KEY": "gigachat-secret",
    }
    child_env = build_sanitized_child_env(
        dsh_home,
        tmp_dir,
        api_key_env_name="DSH_OPENAI_API_KEY",
        api_key="dsh-only-key",
        base_environ=fake_host_env,
    )
    assert child_env["PATH"] == "/usr/bin:/bin"
    assert child_env["HOME"] == str(dsh_home)
    assert child_env["TMPDIR"] == str(tmp_dir)
    assert child_env["DSH_HOME"] == str(dsh_home)
    assert child_env["DSH_PERMISSION_MODE"] == "workspace-write"
    assert child_env["DSH_OPENAI_API_KEY"] == "dsh-only-key"
    for leaked_key in ("DATABASE_URL", "SESSION_SECRET", "ADMIN_TOKEN", "YOOKASSA_SECRET_KEY", "TELEGRAM_BOT_TOKEN", "CONTEST_GIGACHAT_API_KEY"):
        assert child_env[leaked_key] == ""

    # 2. Защита от path traversal, симлинков и скрытых dotfiles при укладке файлов в песочницу
    outside = tmp_path / "outside.txt"
    outside.write_text("SECRET", encoding="utf-8")
    (ws / "link.py").symlink_to(outside)

    staged = stage_workspace_files(
        ws,
        {
            "../../etc/passwd": "ignored-traversal",
            "link.py": "must-not-follow-symlink",
            ".hidden": "must-skip-dotfile",
            "solution.py": "print(42)\n",
        },
    )
    assert "passwd" in staged
    assert "solution.py" in staged
    assert "link.py" not in staged
    assert ".hidden" not in staged
    assert not (tmp_path / "etc").exists()
    assert (ws / "solution.py").read_text(encoding="utf-8") == "print(42)\n"

    # 3. Без явного DSH_WORKER_ENABLED=1 воркер выключен (даже локально)
    monkeypatch.setenv("CONTEST_GIGACHAT_API_KEY", "k-test")
    app_prod_like = _make_app(tmp_path / "prod_case", monkeypatch, dev_demo_mode=False)
    with TestClient(app_prod_like) as client:
        assert client.get("/api/teacher-agent/dsh-worker/status").status_code == 401
        _auth_ta(client, app_prod_like, "dsh_guard_u")
        st = client.get("/api/teacher-agent/dsh-worker/status")
        assert st.status_code == 200
        assert st.json()["enabled"] is False
        assert st.json()["ready"] is False
        run_res = client.post("/api/teacher-agent/dsh-worker/run", json={"prompt": "2+2"})
        assert run_res.status_code == 503


def test_dsh_worker_routes_work_session_cleanup_chat_guard_and_homework_autocheck(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CONTEST_GIGACHAT_API_KEY", "k-test")
    app = _make_app(tmp_path, monkeypatch, dev_demo_mode=True)

    seen_calls: list[dict] = []

    def fake_runner(**kwargs):
        seen_calls.append(kwargs)
        prompt = str(kwargs.get("prompt") or "")
        if prompt == "/compact":
            return {
                "ok": True,
                "finishReason": "completed",
                "finalResponse": "Compacted 4 history items (~320 tokens).",
                "eventsCount": 3,
                "durationMs": 42,
                "compacted": True,
                "error": "",
            }
        if "Проверь работу студента" in prompt:
            return {
                "ok": True,
                "finishReason": "completed",
                "finalResponse": json.dumps(
                    {
                        "summary": "Код в песочнице выполнен и проверен.",
                        "strengths": ["Запросы выполняются без ошибок"],
                        "issues": [],
                        "criteriaBreakdown": [
                            {
                                "criterion": "Основной критерий",
                                "suggestedPoints": 9,
                                "status": "met",
                                "evidence": "Sandbox exit code 0",
                                "advice": "Отличная работа",
                            }
                        ],
                        "draftComment": "Проверено в песочнице DeepSeek Harness.",
                    },
                    ensure_ascii=False,
                ),
                "eventsCount": 5,
                "durationMs": 120,
                "error": "",
            }
        ws: Path = kwargs["workspace"]
        staged_names = sorted(p.name for p in ws.iterdir() if p.is_file())
        return {
            "ok": True,
            "finishReason": "completed",
            "finalResponse": f"Sandbox OK (files={staged_names}, resume={kwargs.get('resume')})",
            "eventsCount": 4,
            "durationMs": 55,
            "error": "",
        }

    with TestClient(app) as client:
        owner_id = _auth_ta(client, app, "dsh_routes_u", seed=True)
        worker = DshSandboxWorker(
            DshWorkerConfig(
                enabled=True,
                root_dir=tmp_path / "dsh_worker",
                profile="sdk",
                provider="vektor-openai",
                model="ai-sage/GigaChat3-10B-A1.8B",
                base_url="http://127.0.0.1:9/v1",
                api_key="test-key",
            ),
            runner_fn=fake_runner,
        )
        app.state.dsh_worker = worker

        st = client.get("/api/teacher-agent/dsh-worker/status").json()
        assert st["ok"] is True and st["ready"] is True

        # 1. Режим «Чат» (только чтение) не запускает песочницу, а мягко предлагает «Работа»
        chat_res = client.post(
            "/api/teacher-agent/chat-sessions/new/messages",
            json={"message": "Запусти тест", "model": "deepseek-harness"},
        )
        assert chat_res.status_code == 200
        assert chat_res.json()["readOnlyBlocked"] is True
        assert chat_res.json()["suggestedMode"] == "work"
        assert len(seen_calls) == 0

        # 2. В «Работе» модель deepseek-harness маршрутизируется в worker и поддерживает upload + resume + /compact
        w_res1 = client.post(
            "/api/teacher-agent/work-sessions/new/messages",
            json={
                "message": "Проверь calc.py",
                "model": "deepseek-harness",
                "attachmentFilename": "calc.py",
                "attachmentText": "print(1 + 2)",
            },
        )
        assert w_res1.status_code == 200
        w_json1 = w_res1.json()
        sid = w_json1["session"]["id"]
        assert w_json1["ok"] is True
        assert w_json1["mode"] == "dsh_worker"
        assert "calc.py" in w_json1["reply"]
        assert "resume=False" in w_json1["reply"]
        assert w_json1["messages"][-1]["meta"]["dshWorker"]["workspaceFiles"] == ["calc.py"]

        # Повторный шаг с загрузкой файла через /upload -> resume=True
        up_res = client.post(
            f"/api/teacher-agent/work-sessions/{sid}/upload",
            data={"message": "Проверь решение", "model": "deepseek-harness"},
            files={"file": ("query.sql", b"SELECT 1;\n", "application/sql")},
        )
        assert up_res.status_code == 200
        assert "resume=True" in up_res.json()["reply"]
        assert "query.sql" in up_res.json()["reply"]

        # Ручное сжатие /compact в рабочей сессии
        cmp_res = client.post(f"/api/teacher-agent/dsh-worker/sessions/{sid}/compact")
        assert cmp_res.status_code == 200
        assert cmp_res.json()["compacted"] is True
        assert "Compacted" in cmp_res.json()["message"]

        # Удаление рабочей сессии очищает её каталог песочницы с диска
        sess_dir, _, _, _ = session_paths(worker.config.root_dir, owner_id, sid)
        assert sess_dir.exists()
        del_res = client.delete(f"/api/teacher-agent/work-sessions/{sid}")
        assert del_res.status_code == 200
        assert not sess_dir.exists()

        # 3. Автопроверка ДЗ через модель deepseek-harness
        hw_list = client.get("/api/teacher-agent/homework/submissions").json()
        assert any(m["id"] == "deepseek-harness" for m in hw_list["models"])
        sub_id = hw_list["submissions"][0]["id"]
        chk = client.post(
            f"/api/teacher-agent/homework/submissions/{sub_id}/auto-check",
            json={"modelId": "deepseek-harness", "instructions": "Проверь логику"},
        )
        assert chk.status_code == 200
        ai_rev = chk.json()["aiReview"]
        assert ai_rev["modelId"] == "deepseek-harness"
        assert ai_rev["executionMode"] == "dsh_sandbox"
        assert "DSH Sandbox" in ai_rev["astBadges"]


def test_dsh_worker_real_subprocess_executes_code_scrubs_secrets_and_compacts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Реальный интеграционный тест с настоящим Node/dsh рантаймом и локальным OpenAI SSE сервером."""
    monkeypatch.setenv("DATABASE_URL", "postgresql://should:be-scrubbed@localhost/db")
    monkeypatch.setenv("SESSION_SECRET", "top-secret-must-not-leak")

    class LoopbackOpenAISSE(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            n = int(self.headers.get("content-length") or 0)
            body = json.loads(self.rfile.read(n))
            msgs = body.get("messages") or []
            has_tool_res = any(m.get("role") == "tool" for m in msgs)
            last_user = next((m for m in reversed(msgs) if m.get("role") == "user"), {})
            user_str = json.dumps(last_user, ensure_ascii=False)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.end_headers()

            def emit(obj):
                self.wfile.write(f"data: {json.dumps(obj, ensure_ascii=False)}\n\n".encode("utf-8"))

            if "Summarize" in user_str or "compact" in user_str.lower() or "summary" in user_str.lower():
                emit({"id": "c3", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "content": "Сжатое резюме сессии."}, "finish_reason": None}]})
                emit({"id": "c3", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 5, "completion_tokens": 4, "total_tokens": 9}})
            elif not has_tool_res:
                cmd = (
                    "python3 -c \"import os; "
                    "assert os.environ.get('DATABASE_URL', '') == ''; "
                    "assert os.environ.get('SESSION_SECRET', '') == ''; "
                    "import calc\""
                )
                args_json = json.dumps({"command": cmd, "description": "Run calc.py and verify scrubbed env"})
                emit({"id": "c1", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "tool_calls": [{"index": 0, "id": "call_1", "type": "function", "function": {"name": "bash", "arguments": args_json}}]}, "finish_reason": None}]})
                emit({"id": "c1", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}})
            else:
                tool_out = str(next((m.get("content") for m in reversed(msgs) if m.get("role") == "tool"), "")).strip()
                emit({"id": "c2", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "content": f"Песочница выдала: {tool_out}"}, "finish_reason": None}]})
                emit({"id": "c2", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 20, "completion_tokens": 8, "total_tokens": 28}})
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

        def log_message(self, *args):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), LoopbackOpenAISSE)
    port = srv.server_address[1]
    srv_thread = threading.Thread(target=srv.serve_forever, daemon=True)
    srv_thread.start()
    try:
        worker = DshSandboxWorker(
            DshWorkerConfig(
                enabled=True,
                root_dir=tmp_path / "dsh_live",
                profile="sdk",
                provider="vektor-openai",
                model="ai-sage/GigaChat3-10B-A1.8B",
                base_url=f"http://127.0.0.1:{port}",
                api_key="loopback-key",
                timeout_sec=30.0,
            )
        )
        if not worker.status()["installed"]:
            pytest.skip("deepseek-harness-sdk не установлен")

        res = asyncio.run(
            worker.run_session_turn(
                owner_id="teacher-real-1",
                session_id="work-real-1",
                prompt="Запусти calc.py",
                files={"calc.py": "print(sum(i * i for i in range(1, 11)))\n"},
            )
        )
        assert res["ok"] is True, res
        assert "385" in res["finalResponse"]
        assert res["workspaceFiles"] == ["calc.py"]

        cmp_res = asyncio.run(worker.compact_session(owner_id="teacher-real-1", session_id="work-real-1"))
        assert cmp_res["ok"] is True and cmp_res["compacted"] is True
        assert "Compacted" in cmp_res["message"]

        assert worker.cleanup_session("teacher-real-1", "work-real-1") is True
    finally:
        srv.shutdown()
        srv_thread.join(timeout=2)


def test_multi_provider_available_models_and_endpoint_routing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Проверяет, что /state отдаёт только настроенные рабочие модели без утечки ключей и роутер выбирает верный шлюз."""
    from backend.teacher_agent.config import load_teacher_agent_config

    monkeypatch.setenv("TEACHER_AGENT_IGNORE_DOTENV", "1")
    monkeypatch.setenv("GIGACHAT_ENABLED", "0")
    monkeypatch.setenv("CONTEST_GIGACHAT_API_KEY", "giga-secret-ignored")
    monkeypatch.setenv("ONEKEY_API_KEY", "sk-onekey-secret-value")
    monkeypatch.setenv("ONEKEY_BASE_URL", "https://api.onekey-ai.lol/v1")
    monkeypatch.setenv("GEMINI_API_KEY", "AQ.gemini-secret-value")
    monkeypatch.setenv("GEMINI_OPENAI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai")
    monkeypatch.setenv("DSH_WORKER_ENABLED", "1")
    monkeypatch.setenv("DSH_API_KEY", "sk-onekey-secret-value")

    cfg = load_teacher_agent_config()
    assert cfg.default_model_id == "claude-opus-5-5"
    assert cfg.embeddings_base_url == "https://generativelanguage.googleapis.com/v1beta/openai"
    assert cfg.embeddings_model == "gemini-embedding-2"

    base_c, key_c, mod_c, _ = cfg.resolve_model_endpoint("claude-sonnet-5-5")
    assert base_c == "https://api.onekey-ai.lol/v1"
    assert key_c == "sk-onekey-secret-value"
    assert mod_c == "claude-sonnet-5-5"

    base_g, key_g, mod_g, _ = cfg.resolve_model_endpoint("gemini-3.5-flash-lite")
    assert base_g == "https://generativelanguage.googleapis.com/v1beta/openai"
    assert key_g == "AQ.gemini-secret-value"
    assert mod_g == "gemini-3.5-flash-lite"

    app = _make_app(tmp_path, monkeypatch, dev_demo_mode=True)
    with TestClient(app) as client:
        _auth_ta(client, app, "dsh_multi_u")
        st_resp = client.get("/api/teacher-agent/state")
        assert st_resp.status_code == 200
        raw_txt = st_resp.text
        assert "sk-onekey-secret-value" not in raw_txt
        assert "AQ.gemini-secret-value" not in raw_txt
        assert "giga-secret-ignored" not in raw_txt
        avail = st_resp.json()["config"]["availableModels"]
        avail_ids = {m["id"] for m in avail}
        assert "deepseek-v4-pro" in avail_ids
        assert "claude-sonnet-5-5" in avail_ids
        assert "gpt-6-astra" in avail_ids
        assert "gemini-3.5-flash-lite" in avail_ids
        assert "gigachat3" not in avail_ids
        assert "gemini-4-neon" not in avail_ids
        assert "gemini4-neon" not in avail_ids
        assert "orchestrator" not in avail_ids


def test_gigachat3_is_first_default_and_only_free_when_enabled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Когда GigaChat 3 включён, он идёт первым, default=gigachat3, и только у него метка Бесплатно."""
    from backend.teacher_agent.config import load_teacher_agent_config

    monkeypatch.setenv("TEACHER_AGENT_IGNORE_DOTENV", "1")
    monkeypatch.setenv("GIGACHAT_ENABLED", "1")
    monkeypatch.setenv("CONTEST_GIGACHAT_API_KEY", "giga-secret-value")
    monkeypatch.setenv("CONTEST_GIGACHAT_BASE_URL", "https://contest.ctai.dev/v1")
    monkeypatch.setenv("ONEKEY_API_KEY", "sk-onekey-secret-value")
    monkeypatch.setenv("ONEKEY_BASE_URL", "https://api.onekey-ai.lol/v1")
    monkeypatch.setenv("GEMINI_API_KEY", "AQ.gemini-secret-value")
    monkeypatch.setenv("GEMINI_OPENAI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai")
    monkeypatch.setenv("GEMINI_EMBEDDINGS_MODEL", "gemini-embedding-001")
    monkeypatch.setenv("DSH_WORKER_ENABLED", "1")
    monkeypatch.setenv("DSH_API_KEY", "sk-onekey-secret-value")

    cfg = load_teacher_agent_config()
    assert cfg.default_model_id == "gigachat3"
    assert cfg.embeddings_base_url == "https://generativelanguage.googleapis.com/v1beta/openai"
    assert cfg.embeddings_model == "gemini-embedding-001"

    base_giga, key_giga, mod_giga, _ = cfg.resolve_model_endpoint("gigachat3")
    assert base_giga == "https://contest.ctai.dev/v1"
    assert key_giga == "giga-secret-value"
    assert mod_giga == "ai-sage/GigaChat3-10B-A1.8B"

    for mid, expected_api_model in (
        ("gigachat3-pro", "GigaChat/GigaChat-3-Pro"),
        ("gigachat3.5-432b", "ai-sage/GigaChat3.5-432B-A28B"),
        ("gigachat4-37b", "GigaChat/GigaChat-4-37B-A3"),
    ):
        b_u, k_u, m_u, _ = cfg.resolve_model_endpoint(mid)
        assert b_u == "https://contest.ctai.dev/v1"
        assert k_u == "giga-secret-value"
        assert m_u == expected_api_model

    base_c, key_c, mod_c, _ = cfg.resolve_model_endpoint("claude-sonnet-5-5")
    assert base_c == "https://api.onekey-ai.lol/v1"
    assert key_c == "sk-onekey-secret-value"
    assert mod_c == "claude-sonnet-5-5"

    base_gem, key_gem, mod_gem, _ = cfg.resolve_model_endpoint("gemini-3.5-flash-lite")
    assert base_gem == "https://generativelanguage.googleapis.com/v1beta/openai"
    assert key_gem == "AQ.gemini-secret-value"
    assert mod_gem == "gemini-3.5-flash-lite"

    app = _make_app(tmp_path, monkeypatch, dev_demo_mode=True)
    with TestClient(app) as client:
        _auth_ta(client, app, "dsh_multi_u")
        st_resp = client.get("/api/teacher-agent/state")
        assert st_resp.status_code == 200
        cfg_json = st_resp.json()["config"]
        assert cfg_json["defaultModelId"] == "gigachat3"
        avail = cfg_json["availableModels"]
        assert [m["id"] for m in avail[:4]] == [
            "gigachat3",
            "gigachat3-pro",
            "gigachat3.5-432b",
            "gigachat4-37b",
        ]
        for item in avail[:4]:
            assert item["badge"] == "Бесплатно"
        assert avail[4]["id"] == "claude-opus-5-5"
        assert avail[4]["badge"] == "Рекомендуем"
        for item in avail[4:]:
            assert item.get("badge") not in {"Free", "Бесплатно"}


def test_unified_dsh_chat_work_mcp_and_cross_model_resume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Единый контур DSH: чат вызывает MCP Вектора (`get_schedule`), поддерживает /chat-sessions/.../compact и чистку."""
    monkeypatch.setenv("TEACHER_AGENT_IGNORE_DOTENV", "1")
    monkeypatch.setenv("ONEKEY_API_KEY", "sk-onekey-secret")
    monkeypatch.setenv("ONEKEY_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("DSH_WORKER_ENABLED", "1")
    monkeypatch.setenv("DSH_API_KEY", "sk-onekey-secret")

    seen_calls: list[dict] = []

    def fake_unified_runner(**kwargs):
        seen_calls.append(kwargs)
        prompt = kwargs["prompt"]
        if prompt == "/compact":
            return {
                "ok": True,
                "finishReason": "completed",
                "finalResponse": "Compacted 6 messages (~320 tokens).",
                "eventsCount": 3,
                "durationMs": 42,
            }
        # Симулируем реальный вызов MCP-инструмента Вектора прямо по HTTP loopback URL моста!
        mcp_url = kwargs.get("mcp_url")
        mcp_auth = kwargs.get("mcp_auth")
        assert mcp_url and mcp_auth
        req_body = json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "show_schedule_card", "arguments": {"period": "today"}},
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            mcp_url,
            data=req_body,
            headers={"Authorization": mcp_auth, "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            rpc = json.loads(resp.read().decode("utf-8"))
        assert rpc["result"]["isError"] is False
        return {
            "ok": True,
            "finishReason": "completed",
            "finalResponse": "Сегодня по расписанию: 09:00–10:30 — Базы данных (ИС-21).",
            "eventsCount": 5,
            "durationMs": 95,
        }

    app = _make_app(tmp_path, monkeypatch, dev_demo_mode=True)
    with TestClient(app) as client:
        owner_id = _auth_ta(client, app, "dsh_routes_u", seed=True)
        worker = DshSandboxWorker(
            DshWorkerConfig(
                enabled=True,
                root_dir=tmp_path / "dsh_worker",
                profile="sdk",
                provider="vektor-onekey",
                model="claude-sonnet-5-5",
                base_url="http://127.0.0.1:9/v1",
                api_key="sk-onekey-secret",
            ),
            runner_fn=fake_unified_runner,
        )
        worker.attach_vektor_mcp(app.state.teacher_agent_tools, app.state.teacher_agent)
        app.state.teacher_agent.dsh_worker = worker
        app.state.dsh_worker = worker

        st = client.get("/api/teacher-agent/state").json()
        assert st["config"]["harnessEngine"] == "deepseek-harness"
        assert not any(m["id"] == "deepseek-harness" for m in st["config"]["availableModels"])

        res = client.post(
            "/api/teacher-agent/chat-sessions/new/messages",
            json={"message": "Какие у меня сегодня пары?", "model": "claude-sonnet-5-5"},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert data["mode"] == "dsh_harness"
        assert data["harness"] == "deepseek-harness"
        assert data["scheduleCard"] is not None
        assert data["dshWorker"]["engine"] == "deepseek-harness"
        assert data["dshWorker"]["agentMode"] == "chat"
        assert "show_schedule_card" in data["toolsCalled"]
        assert seen_calls[-1]["provider"] == "vektor-onekey"
        assert seen_calls[-1]["model"] == "claude-sonnet-5-5"

        sid = data["session"]["id"]
        cmp_res = client.post(f"/api/teacher-agent/chat-sessions/{sid}/compact")
        assert cmp_res.status_code == 200
        assert cmp_res.json()["compacted"] is True

        sess_dir, _, _, _ = session_paths(worker.config.root_dir, owner_id, f"chat-{sid}")
        assert sess_dir.exists()
        del_res = client.delete(f"/api/teacher-agent/chat-sessions/{sid}")
        assert del_res.status_code == 200
        assert not sess_dir.exists()


def test_homework_autocheck_uses_dsh_for_all_real_models(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Автопроверка ДЗ отдаёт реальные модели и прогоняет их через DeepSeek Harness."""
    monkeypatch.setenv("TEACHER_AGENT_IGNORE_DOTENV", "1")
    monkeypatch.setenv("ONEKEY_API_KEY", "sk-onekey-secret")
    monkeypatch.setenv("ONEKEY_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("DSH_WORKER_ENABLED", "1")
    monkeypatch.setenv("DSH_API_KEY", "sk-onekey-secret")

    seen_models: list[str] = []

    def fake_hw_runner(**kwargs):
        seen_models.append(str(kwargs.get("model") or ""))
        return {
            "ok": True,
            "finishReason": "completed",
            "finalResponse": json.dumps(
                {
                    "summary": "Проверено через DeepSeek Harness.",
                    "strengths": ["Запрос синтаксически корректен"],
                    "issues": [],
                    "criteriaBreakdown": [
                        {"criterion": "SQL", "suggestedPoints": 10, "status": "met", "evidence": "SELECT", "advice": "Ок"}
                    ],
                    "draftComment": "Отличная работа!",
                },
                ensure_ascii=False,
            ),
            "eventsCount": 4,
            "durationMs": 60,
        }

    app = _make_app(tmp_path, monkeypatch, dev_demo_mode=True)
    with TestClient(app) as client:
        owner_id = _auth_ta(client, app, "dsh_routes_u", seed=True)
        worker = DshSandboxWorker(
            DshWorkerConfig(
                enabled=True,
                root_dir=tmp_path / "dsh_worker",
                profile="sdk",
                provider="vektor-onekey",
                model="deepseek-flash",
                base_url="http://127.0.0.1:9/v1",
                api_key="sk-onekey-secret",
            ),
            runner_fn=fake_hw_runner,
        )
        worker.attach_vektor_mcp(app.state.teacher_agent_tools, app.state.teacher_agent)
        app.state.teacher_agent.dsh_worker = worker
        app.state.dsh_worker = worker

        hw_list = client.get("/api/teacher-agent/homework/submissions").json()
        model_ids = [m["id"] for m in hw_list["models"]]
        assert "claude-sonnet-5-5" in model_ids
        assert "rust-ast-hybrid" in model_ids

        sub_id = hw_list["submissions"][0]["id"]
        chk = client.post(
            f"/api/teacher-agent/homework/submissions/{sub_id}/auto-check",
            json={"modelId": "claude-sonnet-5-5", "instructions": "Проверь логику"},
        )
        assert chk.status_code == 200
        ai_rev = chk.json()["aiReview"]
        assert ai_rev["executionMode"] == "dsh_sandbox"
        assert "DSH Sandbox" in ai_rev["astBadges"]
        assert seen_models == ["claude-sonnet-5-5"]


def test_dsh_stable_prompt_lean_tools_and_usage_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Проверяет единый system_prompt при смене темы, отключение лишних плагинов и учёт токенов/кэша в SQLite."""
    from backend.teacher_agent.dsh_worker import write_unified_patch

    monkeypatch.setenv("TEACHER_AGENT_IGNORE_DOTENV", "1")
    monkeypatch.setenv("ONEKEY_API_KEY", "sk-onekey-secret")
    monkeypatch.setenv("ONEKEY_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("DSH_WORKER_ENABLED", "1")
    monkeypatch.setenv("DSH_API_KEY", "sk-onekey-secret")

    # 1. Проверяем, что write_unified_patch отключает мусорные встроенные инструменты в chat и work
    for mode in ("chat", "work"):
        patch_p, _ = write_unified_patch(
            tmp_path,
            dsh_cfg=DshWorkerConfig(
                enabled=True,
                root_dir=tmp_path / "dsh_worker",
                profile="sdk",
                provider="vektor-onekey",
                model="claude-sonnet-5-5",
                base_url="https://api.onekey-ai.lol/v1",
                api_key="sk-onekey-secret",
            ),
            ta_cfg=None,
            dsh_provider="vektor-onekey",
            api_kind="openai-completions",
            base_url="https://api.onekey-ai.lol/v1",
            api_key_env="DSH_ONEKEY_API_KEY",
            api_model="claude-sonnet-5-5",
            extra_cfg={},
            agent_mode=mode,
            system_prompt="test persona",
        )
        entries = json.loads(patch_p.read_text(encoding="utf-8"))
        disabled_ids = {e["id"] for e in entries if isinstance(e, dict) and e.get("disabled") is True}
        for must_disable in ("tool-pwsh", "tool-jobs", "tool-schedule", "tool-plugin-manager", "present"):
            assert must_disable in disabled_ids
        assert "mcp-resources" not in disabled_ids
        assert "tool-office" not in disabled_ids
        assert "skill-office" not in disabled_ids
        if mode == "chat":
            assert "tool-working-directory" in disabled_ids
            for chat_disabled in (
                "tool-subagent",
                "tool-subagent-fork",
                "tool-subagent-control",
                "tool-agent-team",
                "tool-workflow",
                "tool-skill",
                "skill-filesystem",
                "tool-web",
                "tool-ask-user",
            ):
                assert chat_disabled in disabled_ids
            assert "tool-bash" not in disabled_ids
            assert "tool-fs" not in disabled_ids
        else:
            assert "tool-working-directory" not in disabled_ids
            for work_enabled in (
                "tool-subagent",
                "tool-subagent-fork",
                "tool-subagent-control",
                "tool-agent-team",
                "tool-workflow",
                "tool-skill",
                "skill-filesystem",
                "tool-web",
                "tool-ask-user",
            ):
                assert work_enabled not in disabled_ids
            team_cfg = next((e.get("config") for e in entries if isinstance(e, dict) and e.get("id") == "agent-team"), None)
            assert isinstance(team_cfg, dict) and team_cfg.get("defaultEnabled") is True
            sk_cfg = next((e.get("config") for e in entries if isinstance(e, dict) and e.get("id") == "skill-filesystem"), None)
            assert isinstance(sk_cfg, dict) and sk_cfg.get("watch") is False and isinstance(sk_cfg.get("customSkillDirs"), list)

    # 2. Проверяем стабильность personaPrefix (patch) между «привет» и учебным запросом + запись usage в SQLite
    seen_turns: list[dict] = []

    def fake_usage_runner(**kwargs):
        seen_turns.append(kwargs)
        is_second = len(seen_turns) >= 2
        return {
            "ok": True,
            "finishReason": "completed",
            "finalResponse": "Сегодня 2 пары." if is_second else "Привет!",
            "eventsCount": 3,
            "durationMs": 55,
            "resumed": is_second,
            "usage": {
                "steps": 1,
                "inputTokens": 220 if is_second else 850,
                "cacheReadTokens": 1800 if is_second else 0,
                "cacheWriteTokens": 0,
                "outputTokens": 40,
                "totalTokens": 2060 if is_second else 890,
            },
        }

    app = _make_app(tmp_path, monkeypatch, dev_demo_mode=True)
    with TestClient(app) as client:
        owner_id = _auth_ta(client, app, "dsh_routes_u", seed=True)
        worker = DshSandboxWorker(
            DshWorkerConfig(
                enabled=True,
                root_dir=tmp_path / "dsh_worker",
                profile="sdk",
                provider="vektor-onekey",
                model="claude-sonnet-5-5",
                base_url="http://127.0.0.1:9/v1",
                api_key="sk-onekey-secret",
            ),
            runner_fn=fake_usage_runner,
        )
        worker.attach_vektor_mcp(app.state.teacher_agent_tools, app.state.teacher_agent)
        app.state.teacher_agent.dsh_worker = worker
        app.state.dsh_worker = worker

        r1 = client.post(
            "/api/teacher-agent/chat-sessions/new/messages",
            json={"message": "привет", "model": "claude-sonnet-5-5"},
        )
        assert r1.status_code == 200
        sid = r1.json()["session"]["id"]

        r2 = client.post(
            f"/api/teacher-agent/chat-sessions/{sid}/messages",
            json={
                "message": "Какие у меня сегодня пары?",
                "model": "claude-sonnet-5-5",
                "reasoningEffort": "xhigh",
            },
        )
        assert r2.status_code == 200
        assert len(seen_turns) == 2
        # Системный промпт на обоих шагах идентичен (не сбрасывает префикс KV-кэша!)
        assert seen_turns[0]["system_hint"] == seen_turns[1]["system_hint"]
        assert seen_turns[0]["patch_path"] == seen_turns[1]["patch_path"]
        assert seen_turns[1].get("reasoning_effort") == "xhigh"

        usage_ctx = client.get(
            f"/api/teacher-agent/usage?sessionId={sid}&mode=chat&model=claude-sonnet-5-5"
        )
        assert usage_ctx.status_code == 200
        ctx_block = usage_ctx.json()["context"]
        assert ctx_block["contextWindow"] == 1_000_000
        assert ctx_block["usedTokens"] == 2060
        assert ctx_block["usedPct"] >= 1

        # Разные лимиты контекстных окон по моделям (включая 1 млн для Claude Fable 5.2)
        expected_windows = {
            "claude-fable-5-2": 1_000_000,
            "claude-haiku-5-5": 200_000,
            "gpt-6-astra": 1_000_000,
            "gpt-6.1-sol": 400_000,
            "gpt-6-luna": 272_000,
            "deepseek-flash": 128_000,
        }
        for mid, exp_win in expected_windows.items():
            u_m = client.get(f"/api/teacher-agent/usage?sessionId={sid}&mode=chat&model={mid}")
            assert u_m.status_code == 200
            assert u_m.json()["context"]["contextWindow"] == exp_win

        u_resp = client.get("/api/teacher-agent/dsh-worker/usage")
        assert u_resp.status_code == 200
        u_json = u_resp.json()
        assert u_json["ok"] is True
        tot = u_json["total"]
        assert tot["requests"] == 2
        assert tot["inputTokens"] == 1070
        assert tot["cacheReadTokens"] == 1800
        assert tot["outputTokens"] == 80
        assert tot["totalTokens"] == 2950
        assert tot["cacheHitPct"] > 60.0
        assert tot["costUsd"] > 0.0
        assert tot["costRub"] > 0.0
        assert u_json["window5h"]["requests"] == 2
        assert u_json["window7d"]["requests"] == 2
        assert len(u_json["recent"]) == 2

        # Потоковый SSE-вывод по словам для Чата и Работы
        with client.stream(
            "POST",
            f"/api/teacher-agent/chat-sessions/{sid}/messages/stream",
            json={"message": "Какие пары завтра?", "model": "claude-fable-5-2"},
        ) as s_resp:
            assert s_resp.status_code == 200
            assert "text/event-stream" in s_resp.headers.get("content-type", "")
            raw_sse = s_resp.read().decode("utf-8")
        assert "event: status" in raw_sse
        assert "event: delta" in raw_sse
        assert "event: done" in raw_sse
        deltas = []
        done_obj = None
        for block in raw_sse.strip().split("\n\n"):
            evt = ""
            data_txt = ""
            for ln in block.splitlines():
                if ln.startswith("event:"):
                    evt = ln[6:].strip()
                elif ln.startswith("data:"):
                    data_txt = ln[5:].strip()
            if not data_txt:
                continue
            parsed = json.loads(data_txt)
            if evt == "delta":
                deltas.append(parsed.get("text", ""))
            elif evt == "done":
                done_obj = parsed
        assert len(deltas) >= 1
        assert done_obj is not None
        assert "".join(deltas) == done_obj["reply"]
        assert done_obj["session"]["id"] == sid

        with client.stream(
            "POST",
            "/api/teacher-agent/work-sessions/new/messages/stream",
            json={"message": "Проверь статус работы", "model": "gpt-6.1-sol"},
        ) as w_stream:
            assert w_stream.status_code == 200
            assert "text/event-stream" in w_stream.headers.get("content-type", "")
            w_raw = w_stream.read().decode("utf-8")
        assert "event: status" in w_raw
        assert "event: delta" in w_raw
        assert "event: done" in w_raw

        u_resp2 = client.get("/api/teacher-agent/dsh-worker/usage")
        assert u_resp2.status_code == 200
        assert u_resp2.json()["total"]["requests"] == 4


def test_subscription_tiers_lock_paid_models_and_demo_checkout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """На бесплатном тарифе открыта только GigaChat 3; 3 тарифа (490 / 1990 / 9900 ₽) разблокируют модели."""
    monkeypatch.setenv("TEACHER_AGENT_IGNORE_DOTENV", "1")
    monkeypatch.setenv("CONTEST_GIGACHAT_API_KEY", "giga-secret")
    monkeypatch.setenv("GIGACHAT_ENABLED", "1")
    monkeypatch.setenv("ONEKEY_API_KEY", "sk-onekey-secret")
    monkeypatch.setenv("GEMINI_API_KEY", "gem-secret")
    monkeypatch.setenv("TA_ENFORCE_SUBSCRIPTION", "1")

    app = _make_app(tmp_path, monkeypatch, dev_demo_mode=True)
    with TestClient(app) as client:
        owner_id = _auth_ta(client, app, "dsh_sub_u")
        st0 = client.get("/api/teacher-agent/state")
        assert st0.status_code == 200
        d0 = st0.json()
        assert d0["subscription"]["planId"] == "free"
        plans = d0["subscriptionPlans"]
        assert [p["priceRub"] for p in plans] == [490, 1990, 9900]
        assert [p["id"] for p in plans] == ["start", "pro", "ultra"]

        by_id0 = {m["id"]: m for m in d0["config"]["availableModels"]}
        free_giga_ids = {"gigachat3", "gigachat3-pro", "gigachat3.5-432b", "gigachat4-37b"}
        for g_mid in free_giga_ids:
            assert by_id0[g_mid]["locked"] is False
            assert by_id0[g_mid]["contextWindow"] == 128_000
            assert by_id0[g_mid]["badge"] == "Бесплатно"
            assert by_id0[g_mid]["hasThinking"] is False
            assert by_id0[g_mid]["thinkingLevels"] == []
        assert by_id0["claude-fable-5-2"]["contextWindow"] == 1_000_000
        assert by_id0["claude-fable-5-2"]["thinkingLevels"] == ["Low", "Medium", "High", "XHigh", "Max"]
        assert by_id0["claude-opus-5-5"]["thinkingLevels"] == ["Low", "Medium", "High", "XHigh", "Max"]
        assert by_id0["claude-sonnet-5-5"]["thinkingLevels"] == ["Low", "Medium", "High", "XHigh"]
        assert by_id0["deepseek-flash"]["thinkingLevels"] == ["Low", "Medium", "High"]
        for mid, mdl in by_id0.items():
            if mid not in free_giga_ids:
                assert mdl["locked"] is True, f"Ожидалась блокировка {mid} на тарифе free"

        # На тарифе free при TA_ENFORCE_SUBSCRIPTION=1:
        # - остальные модели (включая Opus 5.5) требуют 490 ₽
        # - Fable 5.2 и Astra требуют 1990 ₽
        blocked_opus = client.post(
            "/api/teacher-agent/chat-sessions/new/messages",
            json={"message": "Привет", "model": "claude-opus-5-5"},
        )
        assert blocked_opus.status_code == 402
        assert blocked_opus.json()["detail"]["code"] == "subscription_required"
        assert blocked_opus.json()["detail"]["requiredPriceRub"] == 490

        blocked_fable = client.post(
            "/api/teacher-agent/chat-sessions/new/messages",
            json={"message": "Привет", "model": "claude-fable-5-2"},
        )
        assert blocked_fable.status_code == 402
        assert blocked_fable.json()["detail"]["code"] == "subscription_required"
        assert blocked_fable.json()["detail"]["requiredPriceRub"] == 1990

        # Без платёжного шлюза демо-покупка тарифов и сброс в /checkout запрещены (503 / 400)
        assert client.post("/api/teacher-agent/subscription/checkout", json={"planId": "start"}).status_code == 503
        assert client.post("/api/teacher-agent/subscription/checkout", json={"planId": "free"}).status_code == 400

        def _apply_plan(plan_id: str) -> dict:
            sub = app.state.teacher_agent_store.set_subscription(owner_id, plan_id=plan_id, provider="manual")
            st_cur = client.get("/api/teacher-agent/state").json()
            sub_cur = client.get("/api/teacher-agent/subscription").json()
            assert st_cur["subscription"]["planId"] == plan_id
            return {
                "subscription": sub,
                "availableModels": st_cur["config"]["availableModels"],
                "quota": sub_cur["quota"],
            }

        # Тариф Старт (490 ₽): открыты ВСЕ модели, кроме Fable и Astra
        j_start = _apply_plan("start")
        assert j_start["subscription"]["planId"] == "start"
        by_start = {m["id"]: m for m in j_start["availableModels"]}
        for mid, mdl in by_start.items():
            if mid in {"claude-fable-5-2", "gpt-6-astra"}:
                assert mdl["locked"] is True, f"{mid} должна оставаться заблокированной на 490 ₽"
            else:
                assert mdl["locked"] is False, f"{mid} должна быть открыта на 490 ₽"

        # Апгрейд до Про (1990 ₽): открыты ВСЕ 13 моделей, 5ч и 7д окна активны, внутренний ₽-бюджет скрыт от пользователя
        j_pro = _apply_plan("pro")
        by_pro = {m["id"]: m for m in j_pro["availableModels"]}
        assert all(not m["locked"] for m in by_pro.values())
        assert j_pro["quota"]["has5hLimit"] is True
        assert j_pro["quota"]["remaining5hPct"] == 100
        assert j_pro["quota"]["remaining7dPct"] == 100
        for hidden_k in ("limit5hRub", "limit7dRub", "used5hRub", "used7dRub", "limit5hTokens", "limit7dTokens"):
            assert hidden_k not in j_pro["quota"]

        # Апгрейд до Максимум (9900 ₽): все 13 моделей, НЕТ 5-часового лимита
        j_ultra = _apply_plan("ultra")
        by_ultra = {m["id"]: m for m in j_ultra["availableModels"]}
        assert all(not m["locked"] for m in by_ultra.values())
        assert j_ultra["quota"]["has5hLimit"] is False
        assert j_ultra["quota"]["remaining5hPct"] == 100
        assert j_ultra["quota"]["remaining7dPct"] == 100
        for hidden_k in ("limit5hRub", "limit7dRub", "used5hRub", "used7dRub", "limit5hTokens", "limit7dTokens"):
            assert hidden_k not in j_ultra["quota"]

        # Возврат на бесплатный тариф
        j_free = _apply_plan("free")
        assert j_free["subscription"]["planId"] == "free"


def test_activity_trace_helpers_diff_tracker_and_collector(tmp_path: Path) -> None:
    """activity_trace строит live-diff по файлам, парсит read/edit/todo и собирает итог хода."""
    from backend.teacher_agent.activity_trace import (
        TurnActivityCollector,
        WorkspaceDiffTracker,
        build_dsh_tool_call_step,
        compute_compact_diff,
        sanitize_activity_trace,
    )

    ws = tmp_path / "ws"
    ws.mkdir()
    sample = ws / "app.py"
    sample.write_text("line1 = 1\nline2 = 2\nline3 = 3\n", encoding="utf-8")

    diff_lines, added, removed, lrange = compute_compact_diff("a = 1\nb = 2\n", "a = 1\nb = 99\nc = 3\n")
    assert added == 2 and removed == 1
    assert lrange.startswith("#L")
    assert any(d["t"] == "del" and "b = 2" in d["s"] for d in diff_lines)
    assert any(d["t"] == "add" and "b = 99" in d["s"] for d in diff_lines)

    tracker = WorkspaceDiffTracker(ws)

    read_step, chk0 = build_dsh_tool_call_step(
        "c-read",
        "read_file",
        {"file_path": str(sample), "offset": 2, "limit": 2},
        ws_tracker=tracker,
    )
    assert chk0 is None and read_step is not None
    assert read_step["kind"] == "read"
    assert read_step["file"] == "app.py"
    assert read_step["ext"] == "py"
    assert read_step["lineRange"] == "#L2-3"

    edit_step, chk1 = build_dsh_tool_call_step(
        "c-edit",
        "edit_file",
        {"path": "app.py", "old_string": "line2 = 2", "new_string": "line2 = 42"},
        ws_tracker=tracker,
    )
    assert chk1 is None and edit_step is not None
    assert edit_step["kind"] == "edit"
    assert edit_step["file"] == "app.py"
    assert edit_step["added"] == 1 and edit_step["removed"] == 1
    assert any(d["t"] == "add" and "42" in d["s"] for d in edit_step["diff"])

    # Симулируем правку через bash-скрипт на диске
    sample.write_text("line1 = 1\nline2 = 42\nline3 = 3\nline4 = 4\n", encoding="utf-8")
    (ws / "notes.md").write_text("# План\nПункт 1\n", encoding="utf-8")
    changes = tracker.scan_changes()
    by_file = {c["file"]: c for c in changes}
    assert "app.py" in by_file and by_file["app.py"]["kind"] == "edit"
    assert "notes.md" in by_file and by_file["notes.md"]["kind"] == "write"
    assert by_file["notes.md"]["added"] == 2

    todo_step, chk2 = build_dsh_tool_call_step(
        "c-todo",
        "todo_write",
        {"todos": [{"content": "Проверить SQL", "status": "completed"}, {"content": "Собрать ДЗ", "status": "in_progress"}]},
        ws_tracker=tracker,
    )
    assert todo_step is None and chk2 is not None
    assert [x["status"] for x in chk2] == ["done", "in_progress"]

    col = TurnActivityCollector()
    col.record_event({"type": "step", "step": read_step})
    auto_chk = col.record_event({"type": "step", "step": edit_step})
    assert auto_chk is not None and len(auto_chk) == 2
    col.record_event({"type": "checklist", "items": chk2})
    trace = col.finalize(ok=True)
    assert trace is not None
    assert len(trace["steps"]) == 2
    assert all(st["status"] == "done" for st in trace["steps"])
    assert all(ch["status"] == "done" for ch in trace["checklist"])
    assert sanitize_activity_trace({"steps": [], "checklist": []}) is None


def test_sse_stream_emits_live_steps_checklist_and_persists_activity_trace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SSE /messages/stream отдаёт event: step и event: checklist в реальном времени и сохраняет activityTrace в meta."""
    monkeypatch.setenv("TEACHER_AGENT_IGNORE_DOTENV", "1")
    monkeypatch.setenv("CONTEST_GIGACHAT_API_KEY", "")
    monkeypatch.setenv("GIGACHAT_ENABLED", "0")

    app = _make_app(tmp_path, monkeypatch, dev_demo_mode=True)
    with TestClient(app) as client:
        _auth_ta(client, app, "dsh_sse_u", seed=True)
        with client.stream(
            "POST",
            "/api/teacher-agent/work-sessions/new/messages/stream",
            json={"message": "Подготовь практическое задание по SQL JOIN для ИС-21"},
        ) as resp:
            assert resp.status_code == 200
            raw = resp.read().decode("utf-8")

        events: list[tuple[str, dict[str, Any]]] = []
        for block in raw.strip().split("\n\n"):
            evt = ""
            data_txt = ""
            for ln in block.splitlines():
                if ln.startswith("event:"):
                    evt = ln[6:].strip()
                elif ln.startswith("data:"):
                    data_txt = ln[5:].strip()
            if evt and data_txt:
                events.append((evt, json.loads(data_txt)))

        ev_names = [e[0] for e in events]
        assert "status" in ev_names
        assert "step" in ev_names
        assert "checklist" in ev_names
        assert "delta" in ev_names
        assert "done" in ev_names

        step_payloads = [p["step"] for n, p in events if n == "step" and isinstance(p.get("step"), dict)]
        assert any(s.get("status") == "running" for s in step_payloads)
        done_steps = [s for s in step_payloads if s.get("status") == "done"]
        assert done_steps
        assert any(s.get("diff") for s in done_steps)

        done_obj = [p for n, p in events if n == "done"][-1]
        trace = done_obj.get("activityTrace")
        assert isinstance(trace, dict)
        assert len(trace["steps"]) >= 1
        assert len(trace["checklist"]) >= 1
        sid = done_obj["session"]["id"]

        # После перезагрузки сессии activityTrace сохранён в meta последнего сообщения
        st_resp = client.get("/api/teacher-agent/state")
        assert st_resp.status_code == 200
        work_sess = next(s for s in st_resp.json()["workSessions"] if s["id"] == sid)
        sess_resp = client.get(f"/api/teacher-agent/work-sessions/{sid}")
        assert sess_resp.status_code == 200
        a_msg = [m for m in sess_resp.json()["messages"] if m.get("role") == "assistant"][-1]
        assert isinstance((a_msg.get("meta") or {}).get("activityTrace"), dict)
        assert len(a_msg["meta"]["activityTrace"]["steps"]) == len(trace["steps"])
        assert work_sess["id"] == sid


def test_libreoffice_kit_docx_xlsx_and_workspace_artifact_capture(tmp_path: Path) -> None:
    """LibreOffice Kit конвертирует DOCX в PDF, пересчитывает XLSX и коллектор отбирает целевые файлы."""
    from docx import Document
    from openpyxl import Workbook
    from deepseek_harness.office import convert, recalculate

    from backend.teacher_agent.dsh_worker import (
        collect_created_workspace_files,
        is_office_kit_ready,
        snapshot_workspace_files,
    )

    assert is_office_kit_ready() is True

    ws = tmp_path / "ws_office"
    ws.mkdir(parents=True, exist_ok=True)
    before = snapshot_workspace_files(ws)

    # 1. Word (.docx) + конвертация в PDF через LibreOffice Kit
    docx_path = ws / "lesson_plan.docx"
    doc = Document()
    doc.add_heading("План занятия · SQL JOIN", level=1)
    doc.add_paragraph("Разбор INNER JOIN и LEFT JOIN на примере студентов и оценок.")
    doc.save(str(docx_path))

    pdf_out = ws / "lesson_plan.pdf"
    conv_res = convert(docx_path, pdf_out)
    assert conv_res.output_path == pdf_out
    assert pdf_out.read_bytes()[:4] == b"%PDF"

    # 2. Excel (.xlsx) с формулой + пересчёт через LibreOffice Kit
    xlsx_raw = ws / "raw_grades.xlsx"
    wb = Workbook()
    sh = wb.active
    sh.title = "Grades"
    sh.append(["Студент", "Балл"])
    sh.append(["Иванов", 80])
    sh.append(["Петров", 90])
    sh.append(["Средний", "=AVERAGE(B2:B3)"])
    wb.save(str(xlsx_raw))

    xlsx_calc = ws / "grades_calc.xlsx"
    calc_res = recalculate(xlsx_raw, xlsx_calc)
    assert calc_res.output_path == xlsx_calc
    assert xlsx_calc.stat().st_size > 1000

    # 3. Вспомогательный Python-скрипт и вложенный preview PNG отфильтровываются при наличии Office/PDF
    (ws / "build.py").write_text("print('helper')\n", encoding="utf-8")
    (ws / "preview").mkdir(exist_ok=True)
    (ws / "preview" / "manifest.json").write_text("{}", encoding="utf-8")
    (ws / "preview" / "page_1.png").write_bytes(b"\x89PNG\r\n\x1a\n1234")
    (ws / "demo.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")

    captured = collect_created_workspace_files(ws, before)
    captured_names = {c["filename"] for c in captured}
    assert {"lesson_plan.docx", "lesson_plan.pdf", "grades_calc.xlsx", "demo.mp4"} <= captured_names
    assert "build.py" not in captured_names
    assert "manifest.json" not in captured_names
    assert "page_1.png" not in captured_names


def test_dsh_runtime_env_keeps_venv_bin_first_and_longer_timeouts(monkeypatch, tmp_path):
    import os
    import sys
    from pathlib import Path
    from backend.teacher_agent.config import ModelEndpointSpec, TeacherAgentConfig
    from backend.teacher_agent.dsh_worker import (
        DshWorkerConfig,
        load_dsh_worker_config,
        resolve_dsh_route,
        resolve_dsh_runtime_extra_env,
    )

    extra = resolve_dsh_runtime_extra_env()
    first_path = extra["PATH"].split(os.pathsep)[0]
    assert first_path == str(Path(os.path.abspath(sys.executable)).parent)

    monkeypatch.delenv("DSH_TIMEOUT_SEC", raising=False)
    monkeypatch.setattr("backend.teacher_agent.dsh_worker._read_local_dotenv", lambda: {})
    ta_cfg = TeacherAgentConfig(
        api_key="test-key",
        base_url="https://example.invalid/v1",
        model="claude-opus-5-5",
        timeout_sec=45.0,
        stand_now_iso="2026-12-01T09:00:00+03:00",
        tz_name="Europe/Moscow",
        database_url=get_test_pg_url(tmp_path / "ta"),
        data_dir=tmp_path,
        presentations_dir=tmp_path / "pres",
        embeddings_api_key="emb",
        embeddings_base_url="https://example.invalid/v1",
        embeddings_model="text-embedding-3-large",
        model_specs=(
            ModelEndpointSpec(
                id="claude-opus-5-5",
                name="Claude Opus 5.5",
                sub="Anthropic",
                badge="Opus",
                provider="openai",
                api_model="claude-opus-5-5",
                base_url="https://example.invalid/v1",
                api_key="test-key",
            ),
            ModelEndpointSpec(
                id="gigachat3",
                name="GigaChat 3",
                sub="Sber",
                badge="Giga",
                provider="gigachat",
                api_model="GigaChat-2",
                base_url="https://giga.invalid/v1",
                api_key="giga-key",
            ),
        ),
        default_model_id="claude-opus-5-5",
    )
    dsh_cfg = load_dsh_worker_config(ta_cfg)
    assert dsh_cfg.timeout_sec == 120.0
    assert isinstance(DshWorkerConfig(enabled=True, root_dir=tmp_path, profile="full", provider="openai", model="m", base_url="", api_key="k").timeout_sec, float)

    _, _, _, _, _, _, extra_onekey = resolve_dsh_route(ta_cfg, dsh_cfg, "claude-opus-5-5")
    assert extra_onekey["timeoutMs"] >= 90000
    _, _, _, _, _, _, extra_giga = resolve_dsh_route(ta_cfg, dsh_cfg, "gigachat3")
    assert extra_giga["timeoutMs"] == 10000


def test_reset_conversation_state_clears_dsh_sessions_but_preserves_workspace_and_cache(
    tmp_path: Path,
) -> None:
    """`reset_conversation_state()` удаляет persisted DSH-сессию и маркер, сохраняя workspace, `.cache` и `profiles`."""
    from backend.teacher_agent.dsh_worker import _has_persisted_dsh_session, _session_slug

    worker = DshSandboxWorker(
        DshWorkerConfig(
            enabled=True,
            root_dir=tmp_path / "dsh_worker",
            profile="sdk",
            provider="vektor-gigachat",
            model="ai-sage/GigaChat3-10B-A1.8B",
            base_url="https://contest.ctai.dev/v1",
            api_key="test-key",
        )
    )
    owner_id = "user-8"
    session_id = "chat-chat-74621a1e"
    slug = _session_slug(session_id)
    sess_root, dsh_home, workspace, _ = session_paths(worker.config.root_dir, owner_id, session_id)

    marker = sess_root / ".dsh_session_ready"
    ws_dir = dsh_home / "sessions" / "--ws--" / slug
    proj_file = dsh_home / "storages" / "session_projcache" / "sessions" / f"{slug}.json"
    cache_file = dsh_home / ".cache" / "pkg" / "keep.txt"
    profile_file = dsh_home / "profiles" / "sdk" / "cordis.yml"
    user_file = workspace / "notes.txt"

    for p in (ws_dir, proj_file.parent, cache_file.parent, profile_file.parent, workspace):
        p.mkdir(parents=True, exist_ok=True)
    marker.write_text("1", encoding="utf-8")
    (ws_dir / "session.v4.jsonl.zstd").write_bytes(b"zstd")
    proj_file.write_text("{}", encoding="utf-8")
    cache_file.write_text("keep", encoding="utf-8")
    profile_file.write_text("keep: true\n", encoding="utf-8")
    user_file.write_text("user draft", encoding="utf-8")

    assert _has_persisted_dsh_session(dsh_home, slug) is True
    worker.reset_conversation_state(owner_id, session_id)

    assert not marker.exists()
    assert not ws_dir.exists()
    assert not proj_file.exists()
    assert _has_persisted_dsh_session(dsh_home, slug) is False
    assert user_file.read_text(encoding="utf-8") == "user draft"
    assert cache_file.exists()
    assert profile_file.exists()


def test_unified_turn_clears_orphaned_persisted_session_and_recovers_from_already_exists_or_corrupt_resume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Повторный ход очищает сироту от упавшего 1-го хода и чинит `JsonRpcError: already exists` / битый resume."""
    import types
    from backend.teacher_agent import dsh_worker as dsh_mod
    from backend.teacher_agent.dsh_worker import _has_persisted_dsh_session, _session_slug

    worker = DshSandboxWorker(
        DshWorkerConfig(
            enabled=True,
            root_dir=tmp_path / "dsh_worker",
            profile="sdk",
            provider="vektor-gigachat",
            model="ai-sage/GigaChat3-10B-A1.8B",
            base_url="https://contest.ctai.dev/v1",
            api_key="test-key",
        )
    )
    owner_id = "user-8"
    session_id = "chat-chat-74621a1e"
    slug = _session_slug(session_id)
    sess_root, dsh_home, workspace, tmp_dir = session_paths(worker.config.root_dir, owner_id, session_id)

    def _seed_persisted_files() -> None:
        ws_dir = dsh_home / "sessions" / "--ws--" / slug
        proj_file = dsh_home / "storages" / "session_projcache" / "sessions" / f"{slug}.json"
        ws_dir.mkdir(parents=True, exist_ok=True)
        proj_file.parent.mkdir(parents=True, exist_ok=True)
        workspace.mkdir(parents=True, exist_ok=True)
        tmp_dir.mkdir(parents=True, exist_ok=True)
        (ws_dir / "session.v4.jsonl.zstd").write_bytes(b"zstd")
        proj_file.write_text("{}", encoding="utf-8")

    # Сценарий A: от предыдущего упавшего хода остались файлы DSH без .dsh_session_ready.
    # Они должны очиститься ещё до старта демона и старт должен пройти с 1-й попытки.
    _seed_persisted_files()
    calls_a: list[tuple[str, bool]] = []

    class FakeSessionA:
        def __init__(self, sid: str) -> None:
            self.sid = sid

        def run(self, prompt: str, *, on_notification=None):
            del prompt, on_notification
            assert not _has_persisted_dsh_session(dsh_home, slug)
            calls_a.append(("run", True))
            return types.SimpleNamespace(finish_reason="completed", final_response="OK after orphan cleanup", events=[])

    class FakeHarnessA:
        def __init__(self, **kwargs) -> None:
            del kwargs

        def start(self) -> None:
            pass

        def close(self) -> None:
            pass

        def start_session(self, sid: str) -> FakeSessionA:
            calls_a.append(("start_session", False))
            return FakeSessionA(sid)

        def resume_session(self, sid: str) -> FakeSessionA:
            raise AssertionError(f"unexpected resume for {sid}")

    monkeypatch.setattr(dsh_mod, "DeepSeekHarness", FakeHarnessA)
    res_a = worker._run_unified_sync_turn(
        owner_id=owner_id,
        session_id=session_id,
        session_root=sess_root,
        dsh_home=dsh_home,
        workspace=workspace,
        tmp_dir=tmp_dir,
        session_slug=slug,
        prompt="привет",
        system_prompt="sys",
        agent_mode="chat",
        dsh_provider="vektor-gigachat",
        api_kind="openai-completions",
        base_url="https://contest.ctai.dev/v1",
        api_key_env="DSH_GIGACHAT_API_KEY",
        api_key="test-key",
        api_model="ai-sage/GigaChat3-10B-A1.8B",
        extra_cfg={"timeoutMs": 10000},
        ta_cfg=None,
        turn_ctx=None,
        timeout_sec=30.0,
    )
    assert res_a["ok"] is True
    assert res_a["finalResponse"] == "OK after orphan cleanup"
    assert calls_a == [("start_session", False), ("run", True)]

    # Сценарий B: session.run() кидает JsonRpcError('session "..." already exists'), затем при 2-й попытке проходит.
    worker.reset_conversation_state(owner_id, session_id)
    _seed_persisted_files()
    run_counter = {"n": 0}

    class FakeSessionB:
        def run(self, prompt: str, *, on_notification=None):
            del prompt, on_notification
            run_counter["n"] += 1
            if run_counter["n"] == 1:
                raise dsh_mod.JsonRpcError(-32000, f'session "{slug}" already exists')
            assert not _has_persisted_dsh_session(dsh_home, slug)
            return types.SimpleNamespace(finish_reason="completed", final_response="Recovered from JsonRpcError", events=[])

    class FakeHarnessB:
        def __init__(self, **kwargs) -> None:
            del kwargs

        def start(self) -> None:
            pass

        def close(self) -> None:
            pass

        def start_session(self, sid: str) -> FakeSessionB:
            del sid
            return FakeSessionB()

        def resume_session(self, sid: str) -> FakeSessionB:
            del sid
            return FakeSessionB()

    monkeypatch.setattr(dsh_mod, "DeepSeekHarness", FakeHarnessB)
    # Имитируем случай, когда демон стартует поверх неожиданно созданной сессии во время run()
    monkeypatch.setattr(dsh_mod, "_has_persisted_dsh_session", lambda h, s: run_counter["n"] >= 1 and False)
    res_b = worker._run_unified_sync_turn(
        owner_id=owner_id,
        session_id=session_id,
        session_root=sess_root,
        dsh_home=dsh_home,
        workspace=workspace,
        tmp_dir=tmp_dir,
        session_slug=slug,
        prompt="привет",
        system_prompt="sys",
        agent_mode="chat",
        dsh_provider="vektor-gigachat",
        api_kind="openai-completions",
        base_url="https://contest.ctai.dev/v1",
        api_key_env="DSH_GIGACHAT_API_KEY",
        api_key="test-key",
        api_model="ai-sage/GigaChat3-10B-A1.8B",
        extra_cfg={"timeoutMs": 10000},
        ta_cfg=None,
        turn_ctx=None,
        timeout_sec=30.0,
    )
    assert res_b["ok"] is True
    assert res_b["finalResponse"] == "Recovered from JsonRpcError"
    assert run_counter["n"] == 2

    # Сценарий C: при наличии .dsh_session_ready битый resume_session падает с JsonRpcError ->
    # воркер сбрасывает маркер/демона/persisted state и успешно стартует заново.
    worker.reset_conversation_state(owner_id, session_id)
    _seed_persisted_files()
    (sess_root / ".dsh_session_ready").write_text("1", encoding="utf-8")
    monkeypatch.undo()
    resume_calls = {"n": 0}

    class FakeSessionC:
        def run(self, prompt: str, *, on_notification=None):
            del prompt, on_notification
            return types.SimpleNamespace(finish_reason="completed", final_response="Recovered after corrupt resume", events=[])

    class FakeHarnessC:
        def __init__(self, **kwargs) -> None:
            del kwargs

        def start(self) -> None:
            pass

        def close(self) -> None:
            pass

        def resume_session(self, sid: str) -> FakeSessionC:
            del sid
            resume_calls["n"] += 1
            raise dsh_mod.JsonRpcError(-32000, "corrupt persisted session")

        def start_session(self, sid: str) -> FakeSessionC:
            del sid
            assert not (sess_root / ".dsh_session_ready").exists()
            assert not _has_persisted_dsh_session(dsh_home, slug)
            return FakeSessionC()

    monkeypatch.setattr(dsh_mod, "DeepSeekHarness", FakeHarnessC)
    res_c = worker._run_unified_sync_turn(
        owner_id=owner_id,
        session_id=session_id,
        session_root=sess_root,
        dsh_home=dsh_home,
        workspace=workspace,
        tmp_dir=tmp_dir,
        session_slug=slug,
        prompt="привет",
        system_prompt="sys",
        agent_mode="chat",
        dsh_provider="vektor-gigachat",
        api_kind="openai-completions",
        base_url="https://contest.ctai.dev/v1",
        api_key_env="DSH_GIGACHAT_API_KEY",
        api_key="test-key",
        api_model="ai-sage/GigaChat3-10B-A1.8B",
        extra_cfg={"timeoutMs": 10000},
        ta_cfg=None,
        turn_ctx=None,
        timeout_sec=30.0,
    )
    assert res_c["ok"] is True
    assert res_c["finalResponse"] == "Recovered after corrupt resume"
    assert resume_calls["n"] == 1


def test_dsh_worker_multimodal_images_in_warm_session_with_sandbox(tmp_path: Path) -> None:
    """Реальный прогретый dsh: Session.run(input=[text, image]) передаёт image_url и сохраняет доступ к песочнице."""
    import base64
    import io
    from PIL import Image

    captured_requests: list[dict] = []

    class MultimodalLoopbackSSE(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            n = int(self.headers.get("content-length") or 0)
            body = json.loads(self.rfile.read(n).decode("utf-8"))
            captured_requests.append(body)
            msgs = body.get("messages") or []
            has_tool_res = any(m.get("role") == "tool" for m in msgs)
            req_idx = len(captured_requests)

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.end_headers()

            def emit(obj):
                self.wfile.write(f"data: {json.dumps(obj, ensure_ascii=False)}\n\n".encode("utf-8"))

            if req_idx == 1:
                emit({"id": "m1", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "content": "Вижу заметки по JOIN на фото notes.png."}, "finish_reason": None}]})
                emit({"id": "m1", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 30, "completion_tokens": 12, "total_tokens": 42}})
            elif not has_tool_res:
                cmd = (
                    "python3 -c \"from pathlib import Path; "
                    "assert Path('notes.png').is_file(); "
                    "Path('summary.md').write_text('# JOIN summary\\nFROM notes.png\\n', encoding='utf-8'); "
                    "print('CREATED_SUMMARY_FROM_NOTES')\""
                )
                args_json = json.dumps({"command": cmd, "description": "Check notes.png and write summary.md"})
                emit({"id": "m2", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "tool_calls": [{"index": 0, "id": "call_sum", "type": "function", "function": {"name": "bash", "arguments": args_json}}]}, "finish_reason": None}]})
                emit({"id": "m2", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 45, "completion_tokens": 15, "total_tokens": 60}})
            else:
                tool_out = str(next((m.get("content") for m in reversed(msgs) if m.get("role") == "tool"), "")).strip()
                emit({"id": "m3", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "content": f"Создан summary.md: {tool_out}"}, "finish_reason": None}]})
                emit({"id": "m3", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 60, "completion_tokens": 14, "total_tokens": 74}})
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), MultimodalLoopbackSSE)
    port = srv.server_address[1]
    srv_thread = threading.Thread(target=srv.serve_forever, daemon=True)
    srv_thread.start()

    buf = io.BytesIO()
    Image.new("RGB", (48, 32), (30, 120, 220)).save(buf, format="PNG")
    png_bytes = buf.getvalue()
    data_url = f"data:image/png;base64,{base64.b64encode(png_bytes).decode('ascii')}"

    worker = DshSandboxWorker(
        DshWorkerConfig(
            enabled=True,
            root_dir=tmp_path / "dsh_mm",
            profile="sdk",
            provider="vektor-openai",
            model="ai-sage/GigaChat3-10B-A1.8B",
            base_url=f"http://127.0.0.1:{port}",
            api_key="loopback-mm-key",
            timeout_sec=30.0,
        )
    )
    if not worker.status()["installed"]:
        srv.shutdown()
        srv_thread.join(timeout=2)
        pytest.skip("deepseek-harness-sdk не установлен")

    try:
        img_att = [{"name": "notes.png", "mimeType": "image/png", "rawBytes": png_bytes, "llmDataUrl": data_url}]
        res1 = asyncio.run(
            worker.run_agent_turn(
                owner_id="teacher-mm-1",
                session_id="chat-mm-1",
                prompt="Прочитай текст на этом фото.",
                agent_mode="work",
                attachment_images=img_att,
            )
        )
        assert res1["ok"] is True, res1
        assert "notes.png" in res1["finalResponse"]
        assert "notes.png" in res1["workspaceFiles"]
        assert res1["createdFiles"] == []
        _, _, ws_dir, _ = session_paths(worker.config.root_dir, "teacher-mm-1", "chat-mm-1")
        assert (ws_dir / "notes.png").read_bytes() == png_bytes

        # В запросе Turn 1 ушёл image_url с тем же PNG, а не text-only placeholder
        first_user_msgs = [m for m in captured_requests[0]["messages"] if m.get("role") == "user"]
        assert any(
            isinstance(m.get("content"), list)
            and any(
                isinstance(p, dict)
                and p.get("type") == "image_url"
                and str((p.get("image_url") or {}).get("url") or "").startswith("data:image/png;base64,")
                for p in m["content"]
            )
            for m in first_user_msgs
        )

        # Turn 2 в той же прогретой сессии (без сброса!) видит notes.png и создаёт summary.md через bash
        res2 = asyncio.run(
            worker.run_agent_turn(
                owner_id="teacher-mm-1",
                session_id="chat-mm-1",
                prompt="Проверь notes.png в песочнице и создай summary.md.",
                agent_mode="work",
            )
        )
        assert res2["ok"] is True, res2
        assert res2["dshWorker"]["resumed"] is True
        assert "CREATED_SUMMARY_FROM_NOTES" in res2["finalResponse"]
        created_names = [f["filename"] for f in (res2.get("createdFiles") or [])]
        assert "summary.md" in created_names
        assert any(
            m.get("role") == "assistant" and "notes.png" in json.dumps(m.get("content"), ensure_ascii=False)
            for m in captured_requests[1]["messages"]
        )
    finally:
        worker.cleanup_session("teacher-mm-1", "chat-mm-1")
        worker.close()
        srv.shutdown()
        srv_thread.join(timeout=2)


def test_dsh_worker_review_mode_approval_requests_block_reject_and_allow_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Реальный dsh с approval_requests=True в режиме review: блокирует, отклоняет (rejected) и пропускает (allowed-once)."""
    from backend.teacher_agent.dsh_worker import _PendingApproval

    class ReviewLoopbackSSE(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            n = int(self.headers.get("content-length") or 0)
            body = json.loads(self.rfile.read(n).decode("utf-8"))
            msgs = body.get("messages") or []
            has_tool_res = False
            for m in reversed(msgs):
                if m.get("role") == "user" and not any(
                    k in json.dumps(m.get("content"), ensure_ascii=False)
                    for k in ("<system-reminder>",)
                ):
                    break
                if m.get("role") == "tool":
                    has_tool_res = True
                    break

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.end_headers()

            def emit(obj):
                self.wfile.write(f"data: {json.dumps(obj, ensure_ascii=False)}\n\n".encode("utf-8"))

            if not has_tool_res:
                args_json = json.dumps({
                    "command": "echo APPROVED_OK > review_proof.txt && cat review_proof.txt",
                    "description": "Создать файл review_proof.txt",
                    "sandbox_permissions": "workspace-write",
                    "justification": "Создать файл review_proof.txt",
                })
                emit({"id": "rv1", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "tool_calls": [{"index": 0, "id": "call_rev", "type": "function", "function": {"name": "bash", "arguments": args_json}}]}, "finish_reason": None}]})
                emit({"id": "rv1", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30}})
            else:
                tool_out = str(next((m.get("content") for m in reversed(msgs) if m.get("role") == "tool"), "")).strip()
                emit({"id": "rv2", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "content": f"OUT: {tool_out}"}, "finish_reason": None}]})
                emit({"id": "rv2", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 30, "completion_tokens": 10, "total_tokens": 40}})
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), ReviewLoopbackSSE)
    port = srv.server_address[1]
    srv_thread = threading.Thread(target=srv.serve_forever, daemon=True)
    srv_thread.start()

    worker = DshSandboxWorker(
        DshWorkerConfig(
            enabled=True,
            root_dir=tmp_path / "dsh_review",
            profile="sdk",
            provider="vektor-openai",
            model="ai-sage/GigaChat3-10B-A1.8B",
            base_url=f"http://127.0.0.1:{port}",
            api_key="loopback-rev-key",
            timeout_sec=30.0,
        )
    )
    if not worker.status()["installed"]:
        srv.shutdown()
        srv_thread.join(timeout=2)
        pytest.skip("deepseek-harness-sdk не установлен")

    async def _run_cases():
        _, _, ws_dir, _ = session_paths(worker.config.root_dir, "teacher-rev-1", "rev-s1")

        # 1. Отклонение (rejected) реально блокирует создание файла + проверка изоляции чужого owner_id
        ev_list_1: list[dict] = []
        ev_req_1 = asyncio.Event()
        loop = asyncio.get_running_loop()

        def on_ev1(ev: dict):
            ev_list_1.append(ev)
            if ev.get("type") == "approval_request":
                loop.call_soon_threadsafe(ev_req_1.set)

        t1 = asyncio.create_task(
            worker.run_agent_turn(
                owner_id="teacher-rev-1",
                session_id="rev-s1",
                prompt="Создай файл review_proof.txt.",
                agent_mode="work",
                perm_mode="review",
                on_event=on_ev1,
            )
        )
        await asyncio.wait_for(ev_req_1.wait(), timeout=20.0)
        assert not (ws_dir / "review_proof.txt").exists()
        assert worker.list_pending_approvals(owner_id="teacher-rev-2") == []
        pending1 = worker.list_pending_approvals(owner_id="teacher-rev-1", session_id="rev-s1")
        assert len(pending1) == 1
        aid1 = pending1[0]["approvalId"]
        assert "review_proof.txt" in pending1[0]["command"]
        with pytest.raises(PermissionError):
            worker.resolve_approval(approval_id=aid1, owner_id="teacher-rev-2", decision="allowed-once")

        resolved1 = worker.resolve_approval(approval_id=aid1, owner_id="teacher-rev-1", decision="rejected")
        assert resolved1["status"] == "rejected"
        res1 = await asyncio.wait_for(t1, timeout=20.0)
        assert res1["ok"] is True, res1
        assert not (ws_dir / "review_proof.txt").exists()
        assert any(
            e.get("type") == "approval_resolved" and (e.get("approval") or {}).get("status") == "rejected"
            for e in ev_list_1
        )

        # 2. Однократное разрешение (allowed-once) в той же прогретой сессии пропускает команду
        ev_list_2: list[dict] = []
        ev_req_2 = asyncio.Event()

        def on_ev2(ev: dict):
            ev_list_2.append(ev)
            if ev.get("type") == "approval_request":
                loop.call_soon_threadsafe(ev_req_2.set)

        t2 = asyncio.create_task(
            worker.run_agent_turn(
                owner_id="teacher-rev-1",
                session_id="rev-s1",
                prompt="Теперь создай review_proof.txt с разрешением.",
                agent_mode="work",
                perm_mode="review",
                on_event=on_ev2,
            )
        )
        await asyncio.wait_for(ev_req_2.wait(), timeout=20.0)
        pending2 = worker.list_pending_approvals(owner_id="teacher-rev-1", session_id="rev-s1")
        assert len(pending2) == 1
        aid2 = pending2[0]["approvalId"]
        resolved2 = worker.resolve_approval(approval_id=aid2, owner_id="teacher-rev-1", decision="allowed-once")
        assert resolved2["status"] == "allowed-once"
        res2 = await asyncio.wait_for(t2, timeout=20.0)
        assert res2["ok"] is True, res2
        assert (ws_dir / "review_proof.txt").exists()
        assert "APPROVED_OK" in (ws_dir / "review_proof.txt").read_text(encoding="utf-8")
        assert "review_proof.txt" in [f["filename"] for f in (res2.get("createdFiles") or [])]
        assert any(
            e.get("type") == "approval_resolved" and (e.get("approval") or {}).get("status") == "allowed-once"
            for e in ev_list_2
        )

    try:
        asyncio.run(_run_cases())

        # 3. HTTP-эндпоинты GET /dsh-worker/approvals и POST /dsh-worker/approvals/{id}/resolve с изоляцией 403/404
        app = _make_app(tmp_path / "http_rev", monkeypatch, dev_demo_mode=True)
        with TestClient(app) as client_a, TestClient(app) as client_b:
            assert client_a.post(
                "/api/auth/register",
                json={"username": "aprtutorA", "password": "Password123!", "displayName": "Преподаватель А", "role": "tutor"},
            ).status_code == 200
            assert client_b.post(
                "/api/auth/register",
                json={"username": "aprtutorB", "password": "Password123!", "displayName": "Преподаватель Б", "role": "tutor"},
            ).status_code == 200
            owner_a = client_a.get("/api/teacher-agent/state").json()["ownerId"]
            w_http = app.state.dsh_worker
            fake_ev = threading.Event()
            with w_http._approvals_lock:
                w_http._pending_approvals["apr-http-1"] = _PendingApproval(
                    approval_id="apr-http-1",
                    owner_id=owner_a,
                    session_id="ws-http-1",
                    tool_name="bash",
                    call_id="c-http-1",
                    reason="Тест HTTP подтверждения",
                    command="echo test > a.txt",
                    file_path="",
                    description="Тест",
                    created_at=1.0,
                    event=fake_ev,
                )

            assert len(client_a.get("/api/teacher-agent/dsh-worker/approvals").json()["approvals"]) == 1
            assert client_b.get("/api/teacher-agent/dsh-worker/approvals").json()["approvals"] == []
            assert client_b.post(
                "/api/teacher-agent/dsh-worker/approvals/apr-http-1/resolve",
                json={"decision": "allowed-once"},
            ).status_code == 403
            assert client_a.post(
                "/api/teacher-agent/dsh-worker/approvals/apr-missing/resolve",
                json={"decision": "rejected"},
            ).status_code == 404
            ok_http = client_a.post(
                "/api/teacher-agent/dsh-worker/approvals/apr-http-1/resolve",
                json={"decision": "allowed-once"},
            )
            assert ok_http.status_code == 200 and ok_http.json()["approval"]["status"] == "allowed-once"
            assert fake_ev.is_set()
    finally:
        worker.cleanup_session("teacher-rev-1", "rev-s1")
        worker.close()
        srv.shutdown()
        srv_thread.join(timeout=2)


def test_dsh_worker_work_tools_subagent_web_fetch_and_ask_user_question(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Выборочные tool-subagent, tool-web и tool-ask-user в «Работе»: патч-конфиг, реальный dsh и HTTP-эндпоинты."""
    from backend.teacher_agent.dsh_worker import _PendingQuestion, normalize_work_tools, write_unified_patch

    cfg_stub = DshWorkerConfig(
        enabled=True,
        root_dir=tmp_path / "patch_chk",
        profile="sdk",
        provider="vektor-openai",
        model="test-model",
        base_url="http://127.0.0.1:9/v1",
        api_key="test-key",
    )
    patch_root = tmp_path / "patch_chk"
    patch_root.mkdir(parents=True, exist_ok=True)
    # 1. Проверка write_unified_patch и normalize_work_tools
    assert normalize_work_tools(None, "chat") == {
        "subagent": False,
        "subagentFork": False,
        "agentTeam": False,
        "workflow": False,
        "skills": False,
        "web": False,
        "askUser": False,
        "mcpResources": True,
        "codeMode": True,
    }
    assert normalize_work_tools(None, "work") == {
        "subagent": True,
        "subagentFork": True,
        "agentTeam": True,
        "workflow": True,
        "skills": True,
        "web": True,
        "askUser": True,
        "mcpResources": True,
        "codeMode": True,
    }

    p_chat, _ = write_unified_patch(
        patch_root,
        dsh_cfg=cfg_stub,
        ta_cfg=None,
        dsh_provider="vektor-openai",
        api_kind="openai-completions",
        base_url="http://127.0.0.1:9/v1",
        api_key_env="DSH_ONEKEY_API_KEY",
        api_model="test-model",
        extra_cfg={},
        agent_mode="chat",
        system_prompt="sys",
    )
    chat_disabled = {x["id"] for x in json.loads(p_chat.read_text(encoding="utf-8")) if x.get("disabled")}
    assert {
        "tool-subagent",
        "tool-subagent-fork",
        "tool-subagent-control",
        "tool-agent-team",
        "tool-workflow",
        "tool-skill",
        "skill-filesystem",
        "tool-web",
        "tool-ask-user",
    }.issubset(chat_disabled)
    assert "mcp-resources" not in chat_disabled

    p_work_all, _ = write_unified_patch(
        patch_root,
        dsh_cfg=cfg_stub,
        ta_cfg=None,
        dsh_provider="vektor-openai",
        api_kind="openai-completions",
        base_url="http://127.0.0.1:9/v1",
        api_key_env="DSH_ONEKEY_API_KEY",
        api_model="test-model",
        extra_cfg={},
        agent_mode="work",
        system_prompt="sys",
    )
    work_entries = json.loads(p_work_all.read_text(encoding="utf-8"))
    work_disabled = {x["id"] for x in work_entries if x.get("disabled")}
    assert not (
        {
            "tool-subagent",
            "tool-subagent-fork",
            "tool-subagent-control",
            "tool-agent-team",
            "tool-workflow",
            "tool-skill",
            "skill-filesystem",
            "tool-web",
            "tool-ask-user",
            "mcp-resources",
        }
        & work_disabled
    )

    p_sel, _ = write_unified_patch(
        patch_root,
        dsh_cfg=cfg_stub,
        ta_cfg=None,
        dsh_provider="vektor-openai",
        api_kind="openai-completions",
        base_url="http://127.0.0.1:9/v1",
        api_key_env="DSH_ONEKEY_API_KEY",
        api_model="test-model",
        extra_cfg={},
        agent_mode="work",
        system_prompt="sys",
        work_tools={
            "subagent": False,
            "subagentFork": False,
            "agentTeam": False,
            "workflow": False,
            "skills": False,
            "web": True,
            "askUser": False,
            "mcpResources": False,
        },
    )
    sel_disabled = {x["id"] for x in json.loads(p_sel.read_text(encoding="utf-8")) if x.get("disabled")}
    assert {
        "tool-subagent",
        "tool-subagent-fork",
        "tool-subagent-control",
        "tool-agent-team",
        "tool-workflow",
        "tool-skill",
        "skill-filesystem",
        "tool-ask-user",
        "mcp-resources",
    }.issubset(sel_disabled)
    assert "tool-web" not in sel_disabled

    child_seen: list[str] = []

    class WorkToolsLoopbackServer(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            html = (
                "<!doctype html><html><head><title>Postgres JOIN Docs</title></head>"
                "<body><h1>Postgres JOIN Docs</h1><p>LEFT OUTER JOIN returns NULL for unmatched right rows.</p></body></html>"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)

        def do_POST(self):
            n = int(self.headers.get("content-length") or 0)
            body = json.loads(self.rfile.read(n).decode("utf-8"))
            msgs = body.get("messages") or []
            user_strs = [json.dumps(m.get("content"), ensure_ascii=False) for m in msgs if m.get("role") == "user"]
            last_user = "\n".join(user_strs)
            all_txt = json.dumps(msgs, ensure_ascii=False)

            # Определяем tool-ответы последнего хода
            has_tool_in_turn = False
            for m in reversed(msgs):
                if m.get("role") == "user" and "<system-reminder>" not in json.dumps(m.get("content"), ensure_ascii=False):
                    break
                if m.get("role") == "tool":
                    has_tool_in_turn = True
                    break

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.end_headers()

            def emit(obj):
                self.wfile.write(f"data: {json.dumps(obj, ensure_ascii=False)}\n\n".encode("utf-8"))

            if "BATCH_CHILD_WORK_1" in last_user:
                child_seen.append("w1")
                emit({"id": "c1", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "content": "GRADE_1: 10/10 INNER JOIN OK"}, "finish_reason": None}]})
                emit({"id": "c1", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 10, "completion_tokens": 6, "total_tokens": 16}})
            elif "BATCH_CHILD_WORK_2" in last_user:
                child_seen.append("w2")
                emit({"id": "c2", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "content": "GRADE_2: 7/10 LEFT JOIN OK"}, "finish_reason": None}]})
                emit({"id": "c2", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 10, "completion_tokens": 6, "total_tokens": 16}})
            elif "CASE_ASK_USER" in last_user and not has_tool_in_turn:
                q_args = {
                    "questions": [{
                        "id": "diff_level",
                        "header": "Уровень",
                        "question": "Какую сложность выбрать?",
                        "options": [
                            {"label": "Базовый", "description": "Только INNER/LEFT JOIN"},
                            {"label": "Продвинутый", "description": "Сложные запросы"},
                        ],
                    }]
                }
                emit({"id": "aq1", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "tool_calls": [{"index": 0, "id": "call_q", "type": "function", "function": {"name": "ask_user_question", "arguments": json.dumps(q_args, ensure_ascii=False)}}]}, "finish_reason": None}]})
                emit({"id": "aq1", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 15, "completion_tokens": 8, "total_tokens": 23}})
            elif "CASE_WEB_FETCH" in last_user and not has_tool_in_turn:
                w_args = {"url": f"http://127.0.0.1:{self.server.server_address[1]}/sql_doc.html"}
                emit({"id": "wf1", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "tool_calls": [{"index": 0, "id": "call_wf", "type": "function", "function": {"name": "web_fetch", "arguments": json.dumps(w_args)}}]}, "finish_reason": None}]})
                emit({"id": "wf1", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 15, "completion_tokens": 8, "total_tokens": 23}})
            elif "CASE_BATCH_SUBAGENTS" in all_txt and ("GRADE_1:" not in all_txt or "GRADE_2:" not in all_txt):
                if not has_tool_in_turn:
                    tcs = [
                        {"index": 0, "id": "call_sa1", "type": "function", "function": {"name": "subagent", "arguments": json.dumps({"description": "Check hw1", "name": "hw-1", "prompt": "BATCH_CHILD_WORK_1"})}},
                        {"index": 1, "id": "call_sa2", "type": "function", "function": {"name": "subagent", "arguments": json.dumps({"description": "Check hw2", "name": "hw-2", "prompt": "BATCH_CHILD_WORK_2"})}},
                    ]
                    emit({"id": "sa_root", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "tool_calls": tcs}, "finish_reason": None}]})
                    emit({"id": "sa_root", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 20, "completion_tokens": 12, "total_tokens": 32}})
                else:
                    emit({"id": "wa_root", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "tool_calls": [{"index": 0, "id": "call_wa", "type": "function", "function": {"name": "wait_agent", "arguments": json.dumps({"timeout_ms": 12000})}}]}, "finish_reason": None}]})
                    emit({"id": "wa_root", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 20, "completion_tokens": 8, "total_tokens": 28}})
            elif "CASE_BATCH_SUBAGENTS" in all_txt:
                emit({"id": "fin_sa", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "content": "BATCH_OK: hw1=10/10, hw2=7/10"}, "finish_reason": None}]})
                emit({"id": "fin_sa", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 35, "completion_tokens": 10, "total_tokens": 45}})
            else:
                tool_out = str(next((m.get("content") for m in reversed(msgs) if m.get("role") == "tool"), "")).strip()
                emit({"id": "fin", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "content": f"RESULT: {tool_out[:240]}"}, "finish_reason": None}]})
                emit({"id": "fin", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 25, "completion_tokens": 10, "total_tokens": 35}})

            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), WorkToolsLoopbackServer)
    port = srv.server_address[1]
    srv_thread = threading.Thread(target=srv.serve_forever, daemon=True)
    srv_thread.start()

    worker = DshSandboxWorker(
        DshWorkerConfig(
            enabled=True,
            root_dir=tmp_path / "dsh_wt_live",
            profile="sdk",
            provider="vektor-openai",
            model="ai-sage/GigaChat3-10B-A1.8B",
            base_url=f"http://127.0.0.1:{port}",
            api_key="loopback-wt-key",
            max_concurrency=3,
            timeout_sec=30.0,
        )
    )
    if not worker.status()["installed"]:
        srv.shutdown()
        srv_thread.join(timeout=2)
        pytest.skip("deepseek-harness-sdk не установлен")

    async def _run_work_tools():
        async def _case_ask():
            # A. ask_user_question: интерактивная карточка + изоляция owner_id
            ev_q_list: list[dict] = []
            ev_q_ready = asyncio.Event()
            loop = asyncio.get_running_loop()

            def on_ev_q(ev: dict):
                ev_q_list.append(ev)
                if ev.get("type") == "user_question":
                    loop.call_soon_threadsafe(ev_q_ready.set)

            t_q = asyncio.create_task(
                worker.run_agent_turn(
                    owner_id="teacher-wt-1",
                    session_id="wt-s-ask",
                    prompt="CASE_ASK_USER",
                    agent_mode="work",
                    on_event=on_ev_q,
                )
            )
            await asyncio.wait_for(ev_q_ready.wait(), timeout=20.0)
            assert worker.list_pending_questions(owner_id="teacher-wt-2") == []
            pend = worker.list_pending_questions(owner_id="teacher-wt-1", session_id="wt-s-ask")
            assert len(pend) == 1
            qid = pend[0]["questionId"]
            assert pend[0]["questions"][0]["id"] == "diff_level"
            with pytest.raises(PermissionError):
                worker.answer_user_question(question_id=qid, owner_id="teacher-wt-2", answers=[{"id": "diff_level", "selected": ["Базовый"]}])

            ans_res = worker.answer_user_question(
                question_id=qid,
                owner_id="teacher-wt-1",
                answers=[{"id": "diff_level", "selected": ["Базовый"]}],
            )
            assert ans_res["status"] == "answered"
            r_ask = await asyncio.wait_for(t_q, timeout=20.0)
            assert r_ask["ok"] is True, r_ask
            assert "Базовый" in r_ask["finalResponse"]
            assert any(e.get("type") == "user_question_resolved" and (e.get("question") or {}).get("status") == "answered" for e in ev_q_list)

        async def _case_web():
            # B. web_fetch: чтение веб-источника
            r_web = await worker.run_agent_turn(
                owner_id="teacher-wt-1",
                session_id="wt-s-web",
                prompt="CASE_WEB_FETCH",
                agent_mode="work",
            )
            assert r_web["ok"] is True, r_web
            assert "Postgres JOIN Docs" in r_web["finalResponse"]
            assert "LEFT OUTER JOIN" in r_web["finalResponse"]

        async def _case_sub():
            # C. subagent + wait_agent: параллельная проверка 2 работ
            r_sa = await worker.run_agent_turn(
                owner_id="teacher-wt-1",
                session_id="wt-s-sub",
                prompt="CASE_BATCH_SUBAGENTS",
                agent_mode="work",
            )
            assert r_sa["ok"] is True, r_sa
            assert set(child_seen) >= {"w1", "w2"}
            assert "BATCH_OK" in r_sa["finalResponse"]

        await asyncio.gather(_case_ask(), _case_web(), _case_sub())

    try:
        asyncio.run(_run_work_tools())

        # D. HTTP-эндпоинты GET /dsh-worker/questions и POST /dsh-worker/questions/{id}/answer
        app = _make_app(tmp_path / "http_wt", monkeypatch, dev_demo_mode=True)
        with TestClient(app) as client_a, TestClient(app) as client_b:
            assert client_a.post(
                "/api/auth/register",
                json={"username": "uqtutorA", "password": "Password123!", "displayName": "Преподаватель А", "role": "tutor"},
            ).status_code == 200
            assert client_b.post(
                "/api/auth/register",
                json={"username": "uqtutorB", "password": "Password123!", "displayName": "Преподаватель Б", "role": "tutor"},
            ).status_code == 200
            owner_a = client_a.get("/api/teacher-agent/state").json()["ownerId"]
            w_http = app.state.dsh_worker
            fake_ev = threading.Event()
            with w_http._questions_lock:
                w_http._pending_questions["uqd-http-1"] = _PendingQuestion(
                    question_id="uqd-http-1",
                    request_id="rq-http-1",
                    owner_id=owner_a,
                    session_id="ws-http-q1",
                    questions=[{"id": "q1", "header": "Формат", "question": "Какой формат?", "options": [{"label": "PDF"}, {"label": "DOCX"}]}],
                    created_at=1.0,
                    event=fake_ev,
                )

            assert len(client_a.get("/api/teacher-agent/dsh-worker/questions").json()["questions"]) == 1
            assert client_b.get("/api/teacher-agent/dsh-worker/questions").json()["questions"] == []
            assert client_b.post(
                "/api/teacher-agent/dsh-worker/questions/uqd-http-1/answer",
                json={"answers": [{"id": "q1", "selected": ["PDF"]}]},
            ).status_code == 403
            assert client_a.post(
                "/api/teacher-agent/dsh-worker/questions/uqd-missing/answer",
                json={"cancelled": True},
            ).status_code == 404
            ok_q = client_a.post(
                "/api/teacher-agent/dsh-worker/questions/uqd-http-1/answer",
                json={"answers": [{"id": "q1", "selected": ["PDF"]}]},
            )
            assert ok_q.status_code == 200 and ok_q.json()["question"]["status"] == "answered"
            assert fake_ev.is_set()
    finally:
        for sid in ("wt-s-ask", "wt-s-web", "wt-s-sub"):
            worker.cleanup_session("teacher-wt-1", sid)
        worker.close()
        srv.shutdown()
        srv_thread.join(timeout=2)


def test_dsh_worker_skills_subagent_fork_and_agent_team(tmp_path: Path) -> None:
    """Реальный dsh в «Работе»: tool-skill + skill-filesystem, tool-subagent-fork и tool-agent-team."""
    from backend.teacher_agent.activity_trace import build_dsh_tool_call_step
    from backend.teacher_agent.dsh_worker import BUILTIN_TEACHER_SKILLS_DIR, session_paths

    assert (BUILTIN_TEACHER_SKILLS_DIR / "vektor-practice-design" / "SKILL.md").is_file()
    assert (BUILTIN_TEACHER_SKILLS_DIR / "vektor-batch-grading" / "SKILL.md").is_file()

    # Юнит-проверка русскоязычных шагов трассы
    s_sk, _ = build_dsh_tool_call_step("c-sk", "skill", {"name": "vektor-practice-design"})
    assert s_sk and s_sk["title"] == "Навык" and s_sk["target"] == "vektor-practice-design"
    s_fk, _ = build_dsh_tool_call_step("c-fk", "subagent_fork", {"description": "Fork check"})
    assert s_fk and s_fk["title"] == "Форк субагента"
    s_tm, _ = build_dsh_tool_call_step("c-tm", "team_task_create", {"subject": "Проверить ИС-21"})
    assert s_tm and s_tm["title"] == "Команда агентов" and "Проверить ИС-21" in s_tm["target"]

    seen_builtin_in_prompt: list[bool] = []
    fork_inherited_secret: list[bool] = []

    class SkillsForkTeamLoopbackServer(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            n = int(self.headers.get("content-length") or 0)
            body = json.loads(self.rfile.read(n).decode("utf-8"))
            msgs = body.get("messages") or []
            user_strs = [json.dumps(m.get("content"), ensure_ascii=False) for m in msgs if m.get("role") == "user"]
            last_user = "\n".join(user_strs)
            all_txt = json.dumps(msgs, ensure_ascii=False)
            seen_builtin_in_prompt.append("vektor-practice-design" in all_txt)

            tool_msgs_in_turn = 0
            for m in reversed(msgs):
                if m.get("role") == "user" and "<system-reminder>" not in json.dumps(m.get("content"), ensure_ascii=False):
                    break
                if m.get("role") == "tool":
                    tool_msgs_in_turn += 1

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.end_headers()

            def emit(obj):
                self.wfile.write(f"data: {json.dumps(obj, ensure_ascii=False)}\n\n".encode("utf-8"))

            if "FORK_CHILD_QUERY" in last_user:
                has_secret = "FORK_SECRET_8821" in all_txt
                fork_inherited_secret.append(has_secret)
                ans = "FORK_CHILD_OK: saw FORK_SECRET_8821" if has_secret else "FORK_CHILD_MISSING"
                emit({"id": "fk_c", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "content": ans}, "finish_reason": None}]})
                emit({"id": "fk_c", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 12, "completion_tokens": 6, "total_tokens": 18}})
            elif "CASE_SKILL" in last_user and tool_msgs_in_turn == 0:
                emit({"id": "sk1", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "tool_calls": [{"index": 0, "id": "call_sk", "type": "function", "function": {"name": "skill", "arguments": json.dumps({"name": "custom-rubric"})}}]}, "finish_reason": None}]})
                emit({"id": "sk1", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 12, "completion_tokens": 6, "total_tokens": 18}})
            elif "CASE_REMEMBER_SECRET" in last_user and "CASE_FORK" not in last_user:
                emit({"id": "fk_m", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "content": "SECRET_ACK_8821"}, "finish_reason": None}]})
                emit({"id": "fk_m", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14}})
            elif "CASE_FORK" in last_user and "FORK_CHILD_OK:" not in all_txt:
                if tool_msgs_in_turn == 0:
                    tc = {"index": 0, "id": "call_fk", "type": "function", "function": {"name": "subagent_fork", "arguments": json.dumps({"name": "fork-helper", "description": "Check inherited context", "prompt": "FORK_CHILD_QUERY: Repeat secret."})}}
                    emit({"id": "fk_r1", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "tool_calls": [tc]}, "finish_reason": None}]})
                    emit({"id": "fk_r1", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 15, "completion_tokens": 8, "total_tokens": 23}})
                else:
                    tc = {"index": 0, "id": "call_fw", "type": "function", "function": {"name": "wait_agent", "arguments": json.dumps({"timeout_ms": 12000})}}
                    emit({"id": "fk_r2", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "tool_calls": [tc]}, "finish_reason": None}]})
                    emit({"id": "fk_r2", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 15, "completion_tokens": 8, "total_tokens": 23}})
            elif "CASE_FORK" in last_user:
                emit({"id": "fk_fin", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "content": "FORK_ROOT_DONE: FORK_SECRET_8821"}, "finish_reason": None}]})
                emit({"id": "fk_fin", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 20, "completion_tokens": 8, "total_tokens": 28}})
            elif "CASE_TEAM" in last_user and tool_msgs_in_turn == 0:
                tc = {"index": 0, "id": "call_tc", "type": "function", "function": {"name": "team_task_create", "arguments": json.dumps({"subject": "Grade SQL join batch", "description": "Verify IS-21 answers"})}}
                emit({"id": "tm1", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "tool_calls": [tc]}, "finish_reason": None}]})
                emit({"id": "tm1", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 15, "completion_tokens": 8, "total_tokens": 23}})
            elif "CASE_TEAM" in last_user and tool_msgs_in_turn == 1:
                tc = {"index": 0, "id": "call_tl", "type": "function", "function": {"name": "team_task_list", "arguments": "{}"}}
                emit({"id": "tm2", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "tool_calls": [tc]}, "finish_reason": None}]})
                emit({"id": "tm2", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 15, "completion_tokens": 8, "total_tokens": 23}})
            else:
                tool_out = str(next((m.get("content") for m in reversed(msgs) if m.get("role") == "tool"), "")).strip()
                emit({"id": "fin", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "content": f"RESULT: {tool_out[:1200]}"}, "finish_reason": None}]})
                emit({"id": "fin", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 20, "completion_tokens": 8, "total_tokens": 28}})

            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), SkillsForkTeamLoopbackServer)
    port = srv.server_address[1]
    srv_thread = threading.Thread(target=srv.serve_forever, daemon=True)
    srv_thread.start()

    worker = DshSandboxWorker(
        DshWorkerConfig(
            enabled=True,
            root_dir=tmp_path / "dsh_wt_adv",
            profile="sdk",
            provider="vektor-openai",
            model="ai-sage/GigaChat3-10B-A1.8B",
            base_url=f"http://127.0.0.1:{port}",
            api_key="loopback-adv-key",
            max_concurrency=3,
            timeout_sec=30.0,
        )
    )
    if not worker.status()["installed"]:
        srv.shutdown()
        srv_thread.join(timeout=2)
        pytest.skip("deepseek-harness-sdk не установлен")

    async def _run_cases():
        # Кладём пользовательский SKILL.md в рабочую область сессии wt-s-skill
        _, _, ws_sk, _ = session_paths(worker.config.root_dir, "teacher-adv-1", "wt-s-skill")
        custom_sk = ws_sk / ".dsh" / "skills" / "custom-rubric" / "SKILL.md"
        custom_sk.parent.mkdir(parents=True, exist_ok=True)
        custom_sk.write_text("---\nname: custom-rubric\ndescription: Custom SQL JOIN rubric\n---\nRUBRIC_RULE_42: Check LEFT JOIN.\n", encoding="utf-8")

        async def _case_skill():
            # 1. skill (workspace + встроенный каталог teacher_agent/skills)
            r_sk = await worker.run_agent_turn(
                owner_id="teacher-adv-1",
                session_id="wt-s-skill",
                prompt="CASE_SKILL",
                agent_mode="work",
            )
            assert r_sk["ok"] is True, r_sk
            assert "RUBRIC_RULE_42" in r_sk["finalResponse"]
            assert any(seen_builtin_in_prompt)

        async def _case_fork():
            # 2. subagent_fork (прогретый ход + ответвление с унаследованной историей)
            r_m1 = await worker.run_agent_turn(
                owner_id="teacher-adv-1",
                session_id="wt-s-fork",
                prompt="CASE_REMEMBER_SECRET FORK_SECRET_8821",
                agent_mode="work",
            )
            assert r_m1["ok"] is True, r_m1
            r_fk = await worker.run_agent_turn(
                owner_id="teacher-adv-1",
                session_id="wt-s-fork",
                prompt="CASE_FORK",
                agent_mode="work",
            )
            assert r_fk["ok"] is True, r_fk
            assert any(fork_inherited_secret), "subagent_fork должен наследовать историю предыдущего хода"
            assert "FORK_ROOT_DONE" in r_fk["finalResponse"]

        async def _case_team():
            # 3. agent-team (общая доска team_task_create + team_task_list)
            r_tm = await worker.run_agent_turn(
                owner_id="teacher-adv-1",
                session_id="wt-s-team",
                prompt="CASE_TEAM",
                agent_mode="work",
            )
            assert r_tm["ok"] is True, r_tm
            assert "Grade SQL join batch" in r_tm["finalResponse"]

        await asyncio.gather(_case_skill(), _case_fork(), _case_team())

    try:
        asyncio.run(_run_cases())
    finally:
        for sid in ("wt-s-skill", "wt-s-fork", "wt-s-team"):
            worker.cleanup_session("teacher-adv-1", sid)
        worker.close()
        srv.shutdown()
        srv_thread.join(timeout=2)


def test_dsh_worker_tool_workflow_declarative_pipeline(tmp_path: Path) -> None:
    """Проверяет декларативные пайплайны tool-workflow: конфиг, живой прогон в DSH, шаги трассы и чек-лист."""
    from backend.teacher_agent.activity_trace import build_dsh_tool_call_step

    s_wf, chk_wf = build_dsh_tool_call_step(
        "c-wf",
        "workflow",
        {
            "meta": {
                "name": "grade-is21",
                "description": "Проверка работ ИС-21",
                "phases": [{"title": "Проверка работ"}, {"title": "Сводка"}],
            },
            "script": "return {};",
        },
    )
    assert s_wf and s_wf["title"] == "Пайплайн"
    assert s_wf["target"] == "Проверка работ ИС-21"
    assert s_wf["summary"] == "2 этапа"
    assert isinstance(chk_wf, list) and len(chk_wf) == 2
    assert chk_wf[0]["title"] == "Проверка работ" and chk_wf[0]["status"] == "in_progress"
    assert chk_wf[1]["title"] == "Сводка" and chk_wf[1]["status"] == "pending"

    class WorkflowLoopbackServer(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            n = int(self.headers.get("content-length") or 0)
            body = json.loads(self.rfile.read(n).decode("utf-8"))
            msgs = body.get("messages") or []
            user_txt = "\n".join(str(m.get("content") or "") for m in msgs if m.get("role") == "user")
            tool_msgs = [m for m in msgs if m.get("role") == "tool"]

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.end_headers()

            def emit(obj):
                self.wfile.write(f"data: {json.dumps(obj, ensure_ascii=False)}\n\n".encode("utf-8"))

            if "GRADE_ITEM:" in user_txt:
                ans = "Ivan: 9/10" if "Ivan" in user_txt else "Anna: 10/10"
                emit({"id": "wf_c", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "content": ans}, "finish_reason": None}]})
                emit({"id": "wf_c", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}})
            elif not tool_msgs:
                script = (
                    'phase("Проверка работ");\n'
                    'log("Старт пайплайна");\n'
                    'const res = await pipeline(args.students, async (_, s) => {\n'
                    '  return await agent("GRADE_ITEM: " + s, { label: "Проверка " + s, phase: "Проверка работ" });\n'
                    '});\n'
                    'phase("Сводка");\n'
                    'return { graded: res.filter(Boolean) };\n'
                )
                wf_args = {
                    "meta": {
                        "name": "grade-batch",
                        "description": "Пакетная проверка ИС-21",
                        "phases": [{"title": "Проверка работ"}, {"title": "Сводка"}],
                    },
                    "args": {"students": ["Ivan", "Anna"]},
                    "script": script,
                }
                tc = {"index": 0, "id": "call_wf_1", "type": "function", "function": {"name": "workflow", "arguments": json.dumps(wf_args, ensure_ascii=False)}}
                emit({"id": "wf1", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "tool_calls": [tc]}, "finish_reason": None}]})
                emit({"id": "wf1", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 20, "completion_tokens": 12, "total_tokens": 32}})
            else:
                tool_out = str(tool_msgs[-1].get("content") or "")
                emit({"id": "wf2", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant", "content": f"WF_DONE: {tool_out[:600]}"}, "finish_reason": None}]})
                emit({"id": "wf2", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 25, "completion_tokens": 10, "total_tokens": 35}})

            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), WorkflowLoopbackServer)
    port = srv.server_address[1]
    srv_thread = threading.Thread(target=srv.serve_forever, daemon=True)
    srv_thread.start()

    worker = DshSandboxWorker(
        DshWorkerConfig(
            enabled=True,
            root_dir=tmp_path / "dsh_wf",
            profile="sdk",
            provider="vektor-openai",
            model="ai-sage/GigaChat3-10B-A1.8B",
            base_url=f"http://127.0.0.1:{port}",
            api_key="loopback-wf-key",
            timeout_sec=30.0,
        )
    )
    if not worker.status()["installed"]:
        worker.close()
        srv.shutdown()
        srv_thread.join(timeout=2)
        pytest.skip("deepseek-harness-sdk не установлен")

    events: list[dict] = []

    async def _run_wf():
        res = await worker.run_agent_turn(
            owner_id="teacher-wf-1",
            session_id="wt-s-workflow",
            prompt="Проверь работы в пайплайне",
            agent_mode="work",
            work_tools={
                "subagent": False,
                "subagentFork": False,
                "agentTeam": False,
                "workflow": True,
                "skills": False,
                "web": False,
                "askUser": False,
            },
            on_event=lambda e: events.append(e),
        )
        assert res["ok"] is True, res
        assert "Ivan: 9/10" in res["finalResponse"]
        assert "Anna: 10/10" in res["finalResponse"]

    try:
        asyncio.run(_run_wf())
    finally:
        worker.cleanup_session("teacher-wf-1", "wt-s-workflow")
        worker.close()
        srv.shutdown()
        srv_thread.join(timeout=2)

    step_events = [e.get("step") for e in events if e.get("type") == "step" and isinstance(e.get("step"), dict)]
    assert any(st.get("title") == "Пайплайн" and st.get("status") == "done" for st in step_events)
    stage_done = [st for st in step_events if st.get("title") == "Этап пайплайна" and st.get("status") == "done"]
    assert len(stage_done) >= 2
    assert not any(st.get("title") == "Инструмент" and not st.get("target") for st in step_events), (
        "События tool-workflow/* не должны попадать в пустые tool/call шаги"
    )
    chk_events = [e.get("items") for e in events if e.get("type") == "checklist" and isinstance(e.get("items"), list)]
    assert chk_events and all(item.get("status") == "done" for item in chk_events[-1])




