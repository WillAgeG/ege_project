"""Локальный in-process loopback MCP-мост (`streamable-http`) для `deepseek-harness`."""

from __future__ import annotations

from dataclasses import dataclass, field
import http.server
import json
import secrets
import socketserver
import threading
from typing import Any, Callable

from .mcp_registry import LLM_ALLOWED_TOOL_NAMES, list_mcp_tools


_MAX_MCP_TOOL_JSON_CHARS = 14000


@dataclass
class DshTurnContext:
    """Контекст текущего хода пользователя для исполнения MCP-инструментов и сбора артефактов."""

    owner_id: str
    session_id: str
    agent_mode: str
    selected_course: str | None
    active_draft_id: str | None
    session_memory: dict[str, Any] | None
    message: str
    request_id: str
    trace_id: str
    now_date: Any
    project_context: dict[str, Any] | None = None
    artifacts: dict[str, Any] = field(default_factory=dict)
    on_event: Callable[[dict[str, Any]], None] | None = None


def _compact_tool_result_for_llm(raw_res: Any) -> dict[str, Any]:
    """Сжимает тяжёлые вложенные поля (`templateSteps`/`blocks`) перед отправкой обратно в `dsh`, сохраняя полные артефакты в памяти сервера."""
    if not isinstance(raw_res, dict):
        return {"ok": True, "result": str(raw_res)[:2000]}
    compact = dict(raw_res)
    cp = compact.get("courseProposal")
    if isinstance(cp, dict):
        cp_copy = dict(cp)
        tplan = cp_copy.get("topicsPlan")
        if isinstance(tplan, list):
            slim_topics: list[dict[str, Any]] = []
            for item in tplan[:16]:
                if not isinstance(item, dict):
                    continue
                slim_item = {
                    k: v
                    for k, v in item.items()
                    if k not in {"blocks", "templateSteps", "steps", "html"}
                }
                if "templateSteps" in item and isinstance(item["templateSteps"], list):
                    slim_item["stepsCount"] = len(item["templateSteps"])
                slim_topics.append(slim_item)
            cp_copy["topicsPlan"] = slim_topics
        for big_key in ("templateSteps", "steps", "blocks"):
            if isinstance(cp_copy.get(big_key), list):
                cp_copy[f"{big_key}Count"] = len(cp_copy[big_key])
                cp_copy.pop(big_key, None)
        compact["courseProposal"] = cp_copy

    encoded = json.dumps(compact, ensure_ascii=False)
    if len(encoded) <= _MAX_MCP_TOOL_JSON_CHARS:
        return compact

    # Вторая ступень сжатия для очень крупных ответов (например RAG/курс целиком)
    for key in ("matches", "chunks", "items", "courses"):
        if isinstance(compact.get(key), list) and len(compact[key]) > 4:
            compact[key] = compact[key][:4]
    encoded2 = json.dumps(compact, ensure_ascii=False)
    if len(encoded2) <= _MAX_MCP_TOOL_JSON_CHARS:
        return compact
    return {
        "ok": bool(compact.get("ok", True)),
        "summary": str(compact.get("summary") or compact.get("message") or compact.get("reply") or "Инструмент выполнен."),
        "truncatedForPrompt": True,
        "toolsHint": "Полный результат сохранён на сервере для UI-карточек.",
    }


def _normalize_mcp_tool_name(raw_name: str) -> str:
    clean = str(raw_name or "").strip()
    if clean in LLM_ALLOWED_TOOL_NAMES:
        return clean
    for prefix in ("mcp__vektor__", "vektor__", "vektor/"):
        if clean.startswith(prefix):
            cand = clean[len(prefix) :]
            if cand in LLM_ALLOWED_TOOL_NAMES:
                return cand
    if "__" in clean:
        tail = clean.rsplit("__", 1)[-1]
        if tail in LLM_ALLOWED_TOOL_NAMES:
            return tail
    return clean


class _LoopbackMcpServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class VektorMcpHttpBridge:
    """In-process `streamable-http` MCP-сервер на случайном loopback-порту 127.0.0.1."""

    def __init__(
        self,
        *,
        tool_executor: Callable[[str, dict[str, Any], DshTurnContext], dict[str, Any]] | None = None,
    ) -> None:
        self._tool_executor = tool_executor
        self._token = secrets.token_hex(24)
        self._lock = threading.Lock()
        self._channel_modes: dict[str, str] = {}
        self._turns: dict[str, DshTurnContext | None] = {}
        self._server: _LoopbackMcpServer | None = None
        self._thread: threading.Thread | None = None
        self._port: int = 0

    def set_tool_executor(
        self,
        tool_executor: Callable[[str, dict[str, Any], DshTurnContext], dict[str, Any]],
    ) -> None:
        with self._lock:
            self._tool_executor = tool_executor

    def auth_header(self) -> str:
        return f"Bearer {self._token}"

    def ensure_started(self) -> int:
        with self._lock:
            if self._server is not None and self._port > 0:
                return self._port
            bridge = self

            class _Handler(http.server.BaseHTTPRequestHandler):
                def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                    del format, args

                def _authorized(self) -> bool:
                    hdr = self.headers.get("Authorization") or ""
                    return secrets.compare_digest(hdr, f"Bearer {bridge._token}")

                def _channel_id(self) -> str | None:
                    path = self.path.split("?", 1)[0].strip("/")
                    parts = path.split("/")
                    if len(parts) == 2 and parts[0] == "mcp" and parts[1]:
                        return parts[1]
                    return None

                def _send_json(self, status_code: int, payload: dict[str, Any]) -> None:
                    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                    self.send_response(status_code)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

                def do_GET(self) -> None:
                    if not self._authorized():
                        self.send_response(401)
                        self.end_headers()
                        return
                    self.send_response(405)
                    self.end_headers()

                def do_DELETE(self) -> None:
                    if not self._authorized():
                        self.send_response(401)
                        self.end_headers()
                        return
                    self.send_response(200)
                    self.end_headers()

                def do_POST(self) -> None:
                    if not self._authorized():
                        self.send_response(401)
                        self.end_headers()
                        return
                    chan = self._channel_id()
                    if not chan:
                        self.send_response(404)
                        self.end_headers()
                        return
                    try:
                        length = int(self.headers.get("Content-Length") or "0")
                    except ValueError:
                        length = 0
                    raw = self.rfile.read(max(0, min(length, 2 * 1024 * 1024))).decode("utf-8", errors="replace")
                    try:
                        req = json.loads(raw) if raw.strip() else {}
                    except ValueError:
                        self._send_json(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Invalid JSON"}})
                        return

                    if not isinstance(req, dict):
                        self._send_json(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}})
                        return

                    rpc_id = req.get("id")
                    method = str(req.get("method") or "").strip()
                    params = req.get("params") if isinstance(req.get("params"), dict) else {}

                    # JSON-RPC notifications (e.g. notifications/initialized) do not expect a response body
                    if rpc_id is None:
                        self.send_response(202)
                        self.end_headers()
                        return

                    if method == "initialize":
                        self._send_json(
                            200,
                            {
                                "jsonrpc": "2.0",
                                "id": rpc_id,
                                "result": {
                                    "protocolVersion": "2025-03-26",
                                    "capabilities": {"tools": {"listChanged": False}},
                                    "serverInfo": {"name": "vektor-mcp", "version": "1.0.0"},
                                },
                            },
                        )
                        return

                    if method == "ping":
                        self._send_json(200, {"jsonrpc": "2.0", "id": rpc_id, "result": {}})
                        return

                    if method == "tools/list":
                        mode = bridge.get_channel_mode(chan)
                        tools_payload = [
                            {
                                "name": t["name"],
                                "description": t["description"],
                                "inputSchema": t["inputSchema"],
                            }
                            for t in list_mcp_tools(agent_mode=mode)
                        ]
                        self._send_json(200, {"jsonrpc": "2.0", "id": rpc_id, "result": {"tools": tools_payload}})
                        return

                    if method == "tools/call":
                        tname = _normalize_mcp_tool_name(str(params.get("name") or ""))
                        targs = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
                        ctx = bridge.get_turn_context(chan)
                        executor = bridge._get_tool_executor()
                        if ctx is None or executor is None:
                            self._send_json(
                                200,
                                {
                                    "jsonrpc": "2.0",
                                    "id": rpc_id,
                                    "result": {
                                        "isError": True,
                                        "content": [
                                            {
                                                "type": "text",
                                                "text": json.dumps(
                                                    {"ok": False, "error": "Контекст активного хода не найден."},
                                                    ensure_ascii=False,
                                                ),
                                            }
                                        ],
                                    },
                                },
                            )
                            return
                        try:
                            raw_res = executor(tname, dict(targs), ctx)
                            compact_res = _compact_tool_result_for_llm(raw_res)
                            is_err = isinstance(raw_res, dict) and (raw_res.get("ok") is False)
                            self._send_json(
                                200,
                                {
                                    "jsonrpc": "2.0",
                                    "id": rpc_id,
                                    "result": {
                                        "isError": is_err,
                                        "content": [
                                            {
                                                "type": "text",
                                                "text": json.dumps(compact_res, ensure_ascii=False),
                                            }
                                        ],
                                    },
                                },
                            )
                        except Exception as exc:  # noqa: BLE001
                            self._send_json(
                                200,
                                {
                                    "jsonrpc": "2.0",
                                    "id": rpc_id,
                                    "result": {
                                        "isError": True,
                                        "content": [
                                            {
                                                "type": "text",
                                                "text": json.dumps(
                                                    {"ok": False, "error": f"Ошибка инструмента: {type(exc).__name__}"},
                                                    ensure_ascii=False,
                                                ),
                                            }
                                        ],
                                    },
                                },
                            )
                        return

                    self._send_json(
                        200,
                        {
                            "jsonrpc": "2.0",
                            "id": rpc_id,
                            "error": {"code": -32601, "message": f"Unsupported MCP method: {method}"},
                        },
                    )

            srv = _LoopbackMcpServer(("127.0.0.1", 0), _Handler)
            self._server = srv
            self._port = int(srv.server_address[1])
            th = threading.Thread(target=srv.serve_forever, daemon=True, name="vektor-dsh-mcp-bridge")
            th.start()
            self._thread = th
            return self._port

    def _get_tool_executor(self) -> Callable[[str, dict[str, Any], DshTurnContext], dict[str, Any]] | None:
        with self._lock:
            return self._tool_executor

    def register_channel(self, channel_id: str, agent_mode: str) -> str:
        port = self.ensure_started()
        eff_mode = "chat" if str(agent_mode or "").strip().lower() == "chat" else "work"
        with self._lock:
            self._channel_modes[channel_id] = eff_mode
        return f"http://127.0.0.1:{port}/mcp/{channel_id}"

    def unregister_channel(self, channel_id: str) -> None:
        with self._lock:
            self._channel_modes.pop(channel_id, None)
            self._turns.pop(channel_id, None)

    def get_channel_mode(self, channel_id: str) -> str:
        with self._lock:
            return self._channel_modes.get(channel_id, "work")

    def set_turn_context(self, channel_id: str, ctx: DshTurnContext | None) -> None:
        with self._lock:
            if ctx is None:
                self._turns.pop(channel_id, None)
            else:
                self._turns[channel_id] = ctx

    def get_turn_context(self, channel_id: str) -> DshTurnContext | None:
        with self._lock:
            return self._turns.get(channel_id)

    def close(self) -> None:
        with self._lock:
            srv = self._server
            th = self._thread
            self._server = None
            self._thread = None
            self._port = 0
            self._channel_modes.clear()
            self._turns.clear()
        if srv is not None:
            try:
                srv.shutdown()
                srv.server_close()
            except Exception:
                pass
        if th is not None and th.is_alive():
            th.join(timeout=1.5)
