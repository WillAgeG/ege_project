"""Тесты изолированного sandbox-воркера DeepSeek Harness (`deepseek-harness-sdk`)."""

from __future__ import annotations

import asyncio
import http.server
import json
from pathlib import Path
import threading
import urllib.request

from fastapi.testclient import TestClient
import pytest

from backend.config import Settings
from backend.main import create_app
from backend.teacher_agent.dsh_worker import (
    DshSandboxWorker,
    DshWorkerConfig,
    build_sanitized_child_env,
    session_paths,
    stage_workspace_files,
)


def _make_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, dev_demo_mode: bool = True):
    monkeypatch.delenv("TEACHER_AGENT_DB_PATH", raising=False)
    monkeypatch.delenv("DSH_WORKER_ENABLED", raising=False)
    settings = Settings(db_path=tmp_path / "app.db", env="development", dev_demo_mode=dev_demo_mode)
    return create_app(settings)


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

    # 3. В prod (dev_demo_mode=False) воркер выключен без явного DSH_WORKER_ENABLED=1
    monkeypatch.setenv("CONTEST_GIGACHAT_API_KEY", "k-test")
    app_prod_like = _make_app(tmp_path / "prod_case", monkeypatch, dev_demo_mode=False)
    with TestClient(app_prod_like) as client:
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
        sess_dir, _, _, _ = session_paths(worker.config.root_dir, "demo-teacher", sid)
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
    assert cfg.default_model_id == "deepseek-v4-pro"
    assert cfg.embeddings_base_url == "https://generativelanguage.googleapis.com/v1beta/openai"
    assert cfg.embeddings_model == "gemini-embedding-001"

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
        st_resp = client.get("/api/teacher-agent/state")
        assert st_resp.status_code == 200
        cfg_json = st_resp.json()["config"]
        assert cfg_json["defaultModelId"] == "gigachat3"
        avail = cfg_json["availableModels"]
        assert avail[0]["id"] == "gigachat3"
        assert avail[0]["badge"] == "Бесплатно"
        for item in avail[1:]:
            assert item.get("badge") not in {"Free", "Бесплатно"}


def test_unified_dsh_chat_work_mcp_and_cross_model_resume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Единый контур DSH: чат вызывает MCP Вектора (`get_schedule`), поддерживает /chat-sessions/.../compact и чистку."""
    monkeypatch.setenv("TEACHER_AGENT_IGNORE_DOTENV", "1")
    monkeypatch.setenv("ONEKEY_API_KEY", "sk-onekey-secret")
    monkeypatch.setenv("ONEKEY_BASE_URL", "https://api.onekey-ai.lol/v1")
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
                "params": {"name": "get_schedule", "arguments": {"period": "today"}},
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
        worker = DshSandboxWorker(
            DshWorkerConfig(
                enabled=True,
                root_dir=tmp_path / "dsh_worker",
                profile="sdk",
                provider="vektor-onekey",
                model="claude-sonnet-5-5",
                base_url="https://api.onekey-ai.lol/v1",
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
        assert "get_schedule" in data["toolsCalled"]
        assert seen_calls[-1]["provider"] == "vektor-onekey"
        assert seen_calls[-1]["model"] == "claude-sonnet-5-5"

        sid = data["session"]["id"]
        cmp_res = client.post(f"/api/teacher-agent/chat-sessions/{sid}/compact")
        assert cmp_res.status_code == 200
        assert cmp_res.json()["compacted"] is True

        sess_dir, _, _, _ = session_paths(worker.config.root_dir, "demo-teacher", f"chat-{sid}")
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
        worker = DshSandboxWorker(
            DshWorkerConfig(
                enabled=True,
                root_dir=tmp_path / "dsh_worker",
                profile="sdk",
                provider="vektor-onekey",
                model="deepseek-flash",
                base_url="https://api.onekey-ai.lol/v1",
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
    monkeypatch.setenv("ONEKEY_BASE_URL", "https://api.onekey-ai.lol/v1")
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
        for must_disable in ("tool-subagent-control", "tool-skill", "skill-filesystem", "mcp-resources", "skill-office"):
            assert must_disable in disabled_ids
        if mode == "chat":
            assert "tool-working-directory" in disabled_ids
        else:
            assert "tool-working-directory" not in disabled_ids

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
        worker = DshSandboxWorker(
            DshWorkerConfig(
                enabled=True,
                root_dir=tmp_path / "dsh_worker",
                profile="sdk",
                provider="vektor-onekey",
                model="claude-sonnet-5-5",
                base_url="https://api.onekey-ai.lol/v1",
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
        st0 = client.get("/api/teacher-agent/state")
        assert st0.status_code == 200
        d0 = st0.json()
        assert d0["subscription"]["planId"] == "free"
        plans = d0["subscriptionPlans"]
        assert [p["priceRub"] for p in plans] == [490, 1990, 9900]
        assert [p["id"] for p in plans] == ["start", "pro", "ultra"]

        by_id0 = {m["id"]: m for m in d0["config"]["availableModels"]}
        assert by_id0["gigachat3"]["locked"] is False
        assert by_id0["gigachat3"]["contextWindow"] == 128_000
        assert by_id0["claude-fable-5-2"]["contextWindow"] == 1_000_000
        assert by_id0["gigachat3"]["badge"] == "Бесплатно"
        assert by_id0["gigachat3"]["hasThinking"] is False
        assert by_id0["gigachat3"]["thinkingLevels"] == []
        assert by_id0["claude-fable-5-2"]["thinkingLevels"] == ["Low", "Medium", "High", "XHigh", "Max"]
        assert by_id0["claude-opus-5-5"]["thinkingLevels"] == ["Low", "Medium", "High", "XHigh", "Max"]
        assert by_id0["claude-sonnet-5-5"]["thinkingLevels"] == ["Low", "Medium", "High", "XHigh"]
        assert by_id0["deepseek-flash"]["thinkingLevels"] == ["Low", "Medium", "High"]
        for mid, mdl in by_id0.items():
            if mid != "gigachat3":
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

        # Покупка тарифа Старт (490 ₽): открыты ВСЕ модели, кроме Fable и Astra
        r_start = client.post("/api/teacher-agent/subscription/checkout", json={"planId": "start"})
        assert r_start.status_code == 200
        j_start = r_start.json()
        assert j_start["activated"] is True
        assert j_start["subscription"]["planId"] == "start"
        by_start = {m["id"]: m for m in j_start["availableModels"]}
        for mid, mdl in by_start.items():
            if mid in {"claude-fable-5-2", "gpt-6-astra"}:
                assert mdl["locked"] is True, f"{mid} должна оставаться заблокированной на 490 ₽"
            else:
                assert mdl["locked"] is False, f"{mid} должна быть открыта на 490 ₽"

        # Апгрейд до Про (1990 ₽): открыты ВСЕ 13 моделей, лимиты 5× больше чем на 490 ₽
        r_pro = client.post("/api/teacher-agent/subscription/checkout", json={"planId": "pro"})
        assert r_pro.status_code == 200
        j_pro = r_pro.json()
        by_pro = {m["id"]: m for m in j_pro["availableModels"]}
        assert all(not m["locked"] for m in by_pro.values())
        assert j_pro["quota"]["has5hLimit"] is True
        assert j_pro["quota"]["limit5hRub"] == pytest.approx(j_start["quota"]["limit5hRub"] * 5.0)
        assert j_pro["quota"]["limit7dRub"] == pytest.approx(j_start["quota"]["limit7dRub"] * 5.0)

        # Апгрейд до Максимум (9900 ₽): все 13 моделей, 25× от 490 ₽ (= 5× от 1990 ₽), НЕТ 5-часового лимита
        r_ultra = client.post("/api/teacher-agent/subscription/checkout", json={"planId": "ultra"})
        assert r_ultra.status_code == 200
        j_ultra = r_ultra.json()
        by_ultra = {m["id"]: m for m in j_ultra["availableModels"]}
        assert all(not m["locked"] for m in by_ultra.values())
        assert j_ultra["quota"]["has5hLimit"] is False
        assert j_ultra["quota"]["limit5hRub"] == 0.0
        assert j_ultra["quota"]["limit7dRub"] == pytest.approx(j_start["quota"]["limit7dRub"] * 25.0)
        assert j_ultra["quota"]["limit7dRub"] == pytest.approx(j_pro["quota"]["limit7dRub"] * 5.0)

        # Возврат на бесплатный тариф в демо-режиме
        r_free = client.post("/api/teacher-agent/subscription/checkout", json={"planId": "free"})
        assert r_free.status_code == 200
        assert r_free.json()["subscription"]["planId"] == "free"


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
