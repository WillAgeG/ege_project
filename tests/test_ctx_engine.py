"""Тесты модульной архитектуры контекста (GEMINI.md + docs/context/*) и поискового движка tools/ctx.py + MCP."""

from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import sys
import uuid

from fastapi.testclient import TestClient

from backend.config import AIConfig, GoogleOAuthConfig, Settings
from backend.main import create_app
import tools.ctx as ctx_engine

ROOT_DIR = Path(__file__).resolve().parent.parent


def _run_cli(*args: str, schema: str, dsn: str) -> str:
    proc = subprocess.run(
        [sys.executable, str(ROOT_DIR / "tools" / "ctx.py"), "--schema", schema, "--db-url", dsn, *args],
        cwd=str(ROOT_DIR),
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout


def _run_cli_inproc(*args: str, schema: str, dsn: str) -> str:
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = ctx_engine.main(["--schema", schema, "--db-url", dsn, *args])
    assert rc == 0, f"ctx_engine.main failed ({rc}) for args={args}"
    return buf.getvalue()


def test_context_sharding_and_budget_guards() -> None:
    gemini_path = ROOT_DIR / "GEMINI.md"
    assert gemini_path.is_file()
    assert gemini_path.stat().st_size <= 3200, "Always-on GEMINI.md must stay slim (<= 3200 bytes)"

    assert (ROOT_DIR / "docs" / "README.md").is_file(), "Missing docs/README.md map"
    shards = (
        "README",
        "overview",
        "ux-ui",
        "frontend",
        "backend",
        "databases",
        "etl",
        "token-economy",
        "ai/teacher-agent",
        "ai/deepseek-harness",
        "product/marketplace-payments",
        "product/courses-homework",
        "infra/admin-ops",
        "infra/deploy-security",
    )
    for name in shards:
        p = ROOT_DIR / "docs" / "context" / f"{name}.md"
        assert p.is_file(), f"Missing context shard: {p}"
        assert p.stat().st_size <= 10_240, f"Context shard too large (> 10 KB): {p}"

    skill = ROOT_DIR / ".agents" / "skills" / "context-engine" / "SKILL.md"
    assert skill.is_file()
    skill_text = skill.read_text(encoding="utf-8")
    assert "name: context-engine" in skill_text


def test_ctx_cli_routes_actions_symbols_outline_punctuation_and_bank_exclusion(pg_url: str) -> None:
    schema = f"ctx_test_{uuid.uuid4().hex[:8]}"

    idx_out = _run_cli_inproc("index", schema=schema, dsn=pg_url)
    assert "INDEX_OK" in idx_out

    routes_out = _run_cli_inproc("routes", schema=schema, dsn=pg_url)
    for route in ("/api/admin/overview", "/api/realtime/stream", "/api/calendar/{feed_token}.ics"):
        assert route in routes_out, f"Missing route {route}"

    act_book = _run_cli_inproc("actions", "book-submit", schema=schema, dsn=pg_url)
    assert "frontend/core/market-bb-actions.js:" in act_book and "book-submit" in act_book

    act_req = _run_cli_inproc("actions", "tc-req-accept", schema=schema, dsn=pg_url)
    assert "frontend/views/tutor-cabinet.js:" in act_req and "tc-req-accept" in act_req

    sym_pg = _run_cli_inproc("symbol", "PostgresDatabase", schema=schema, dsn=pg_url)
    assert "databases/postgres/store.py:" in sym_pg

    sym_dt = _run_cli_inproc("symbol", "dataTableHTML", "--slice", "--max-lines", "25", schema=schema, dsn=pg_url)
    assert "ux-ui/components/tables.js:" in sym_dt
    assert "function dataTableHTML" in sym_dt

    outline_out = _run_cli_inproc("outline", "frontend/app.js", schema=schema, dsn=pg_url)
    outline_lines = [ln for ln in outline_out.splitlines() if ln.strip()]
    assert 40 < len(outline_lines) < 250, f"Expected compact outline (<250 lines), got {len(outline_lines)}"

    # Punctuation-heavy queries must not raise tsvector syntax errors
    p_route = _run_cli_inproc("search", "/api/admin/tutors", schema=schema, dsn=pg_url)
    assert "backend/api/admin.py:" in p_route

    p_css = _run_cli_inproc("search", ".bb-data-table", schema=schema, dsn=pg_url)
    assert "ux-ui/styles/brandbook.css:" in p_css

    # Question-bank noise exclusion by default
    no_bank = _run_cli_inproc("search", "митоз", "--limit", "15", schema=schema, dsn=pg_url)
    assert "frontend/subjects/" not in no_bank

    with_bank = _run_cli_inproc("search", "митоз", "--include-bank", "--limit", "10", schema=schema, dsn=pg_url)
    assert "frontend/subjects/" in with_bank

    # Doc shard section lookup & nested directory listing
    doc_index = _run_cli_inproc("doc", schema=schema, dsn=pg_url)
    for expected in (
        "docs/context/ai/teacher-agent.md",
        "docs/context/ai/deepseek-harness.md",
        "docs/context/product/marketplace-payments.md",
        "docs/context/infra/admin-ops.md",
    ):
        assert expected in doc_index, f"Missing nested shard in doc listing: {expected}"

    doc_sec = _run_cli_inproc("doc", "backend", "--section", "ENV-переменные", schema=schema, dsn=pg_url)
    assert "DATABASE_URL" in doc_sec
    assert "RealtimeBroker" not in doc_sec

    doc_ta = _run_cli_inproc("doc", "teacher-agent", "--section", "Модульная структура", schema=schema, dsn=pg_url)
    assert "ta_sessions" in doc_ta

    for topic, marker in (
        ("dsh", "render_images"),
        ("marketplace", "±50 ₽"),
        ("courses", "pydantic_monty"),
        ("admin", "admin_streamlit"),
        ("deploy", "rustus"),
    ):
        out = _run_cli_inproc("doc", topic, schema=schema, dsn=pg_url)
        assert marker in out, f"Missing marker {marker} in doc {topic}"

    # Stats sanity (keep 1 real CLI subprocess check end-to-end)
    stats_json = json.loads(_run_cli("stats", "--json", schema=schema, dsn=pg_url))
    assert stats_json["geminiRuleSavingsPct"] >= 90.0
    assert stats_json["indexedFiles"] >= 60
    assert stats_json["indexedSymbols"] >= 500


def test_mcp_stdio_newline_and_content_length_modes(pg_url: str) -> None:
    schema = f"ctx_mcp_{uuid.uuid4().hex[:8]}"

    # 1. Newline-delimited JSON-RPC (MCP 2025-03-26 stdio)
    reqs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "ctx_search", "arguments": {"query": "/api/admin/overview"}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "ctx_stats", "arguments": {"allRepos": False}}},
    ]
    stdin_payload = "\n".join(json.dumps(r) for r in reqs) + "\n"
    proc = subprocess.run(
        [sys.executable, str(ROOT_DIR / "tools" / "ctx_mcp.py"), schema, pg_url],
        cwd=str(ROOT_DIR),
        input=stdin_payload,
        capture_output=True,
        text=True,
        check=True,
    )
    resps = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    assert [r["id"] for r in resps] == [1, 2, 3, 4]
    assert resps[0]["result"]["serverInfo"]["name"] == "vektor-ctx"
    tool_names = {t["name"] for t in resps[1]["result"]["tools"]}
    assert {"ctx_search", "ctx_symbol", "ctx_outline", "ctx_routes", "ctx_actions", "ctx_doc", "ctx_stats"}.issubset(tool_names)
    assert "backend/api/admin.py:" in resps[2]["result"]["content"][0]["text"]
    stats_payload = json.loads(resps[3]["result"]["content"][0]["text"])
    assert stats_payload["geminiRuleSavingsPct"] >= 90.0

    # 2. Content-Length LSP-style framing
    def frame(obj: dict) -> bytes:
        b = json.dumps(obj).encode("utf-8")
        return f"Content-Length: {len(b)}\r\n\r\n".encode("ascii") + b

    cl_stdin = b"".join([
        frame({"jsonrpc": "2.0", "id": 10, "method": "initialize", "params": {}}),
        frame({"jsonrpc": "2.0", "id": 11, "method": "tools/call", "params": {"name": "ctx_doc", "arguments": {"topic": "databases", "section": "PostgreSQL 17"}}}),
        frame({"jsonrpc": "2.0", "id": 12, "method": "tools/call", "params": {"name": "ctx_doc", "arguments": {"topic": "databases", "section": "Transactional Outbox"}}}),
    ])
    proc_cl = subprocess.run(
        [sys.executable, str(ROOT_DIR / "tools" / "ctx_mcp.py"), schema, pg_url],
        cwd=str(ROOT_DIR),
        input=cl_stdin,
        capture_output=True,
        check=True,
    )
    assert b"Content-Length:" in proc_cl.stdout
    assert b"kafka_outbox" in proc_cl.stdout
    assert b"PostgresDatabase" in proc_cl.stdout


def test_context_tools_and_docs_not_exposed_via_http(tmp_path: Path, pg_url: str) -> None:
    settings = Settings(
        data_dir=tmp_path,
        database_url=pg_url,
        ai=AIConfig(None, None, None, None, None),
        google=GoogleOAuthConfig(None, None),
    )
    app = create_app(settings)
    with TestClient(app) as client:
        for forbidden in (
            "/tools/ctx.py",
            "/tools/ctx_mcp.py",
            "/docs/context/backend.md",
            "/docs/context/ai/deepseek-harness.md",
            "/GEMINI.md",
            "/.agents/skills/context-engine/SKILL.md",
        ):
            assert client.get(forbidden).status_code == 404, f"Must not expose {forbidden}"
