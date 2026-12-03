"""Локальный in-process loopback MCP-мост (`streamable-http`) для `deepseek-harness`."""

from __future__ import annotations

from dataclasses import dataclass, field
import http.server
import json
import secrets
import socketserver
import threading
import time
from typing import Any, Callable

from .activity_trace import build_mcp_tool_step
from .code_mode import (
    CODE_MODE_TOOL_NAMES,
    execute_code_mode_script,
    list_code_mode_mcp_tools,
    search_code_mode_tools,
)
from .mcp_registry import DISPATCH_ALLOWED_TOOL_NAMES, LEGACY_TOOL_ALIASES, list_mcp_tools
from .mcp_resources import (
    list_mcp_resource_templates,
    list_mcp_resources,
    read_mcp_resource,
)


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
    attachment_text: str | None = None
    attachment_filename: str | None = None
    allowed_tools: frozenset[str] | None = None
    strict_tool_gate: bool = False
    artifacts: dict[str, Any] = field(default_factory=dict)
    on_event: Callable[[dict[str, Any]], None] | None = None
    model_id: str | None = None


def _slim_topics_plan_list(tplan: list[Any]) -> list[dict[str, Any]]:
    slim_topics: list[dict[str, Any]] = []
    for item in tplan[:16]:
        if not isinstance(item, dict):
            continue
        slim_item = {
            k: v
            for k, v in item.items()
            if k not in {"blocks", "templateSteps", "steps", "html"}
        }
        if isinstance(item.get("steps"), list):
            slim_item["stepsCount"] = len(item["steps"])
        if isinstance(item.get("templateSteps"), list):
            slim_item["stepsCount"] = len(item["templateSteps"])
        slim_topics.append(slim_item)
    return slim_topics


def _compact_tool_result_for_llm(raw_res: Any) -> dict[str, Any]:
    """Сжимает тяжёлые вложенные поля (`templateSteps`/`blocks`/`steps`) перед отправкой обратно в `dsh`/LLM, сохраняя полные артефакты в памяти сервера."""
    if not isinstance(raw_res, dict):
        return {"ok": True, "result": str(raw_res)[:2000]}
    compact = dict(raw_res)
    compact.pop("uiBlock", None)
    compact.pop("uiBlocks", None)
    cp = compact.get("courseProposal")
    if isinstance(cp, dict):
        cp_copy = dict(cp)
        tplan = cp_copy.get("topicsPlan")
        if isinstance(tplan, list):
            cp_copy["topicsPlan"] = _slim_topics_plan_list(tplan)
        dc = cp_copy.get("draftContent")
        if isinstance(dc, dict):
            dc_copy = dict(dc)
            dc_tp = dc_copy.get("topicsPlan")
            if isinstance(dc_tp, list):
                dc_copy["topicsPlan"] = _slim_topics_plan_list(dc_tp)
            if isinstance(dc_copy.get("contentMd"), str) and len(dc_copy["contentMd"]) > 2000:
                dc_copy["contentMd"] = dc_copy["contentMd"][:2000] + "…"
            cp_copy["draftContent"] = dc_copy
        for big_key in ("templateSteps", "steps", "blocks"):
            if isinstance(cp_copy.get(big_key), list):
                cp_copy[f"{big_key}Count"] = len(cp_copy[big_key])
                cp_copy.pop(big_key, None)
        compact["courseProposal"] = cp_copy

    encoded = json.dumps(compact, ensure_ascii=False)
    if len(encoded) <= _MAX_MCP_TOOL_JSON_CHARS:
        return compact

    # Вторая ступень сжатия для очень крупных ответов (например RAG/курс целиком или длинная веб-страница)
    for key in ("matches", "chunks", "items", "courses"):
        if isinstance(compact.get(key), list) and len(compact[key]) > 4:
            compact[key] = compact[key][:4]
    if isinstance(compact.get("results"), list):
        trimmed_results: list[Any] = []
        for r in compact["results"][:5]:
            if isinstance(r, dict):
                rc = dict(r)
                if isinstance(rc.get("snippet"), str) and len(rc["snippet"]) > 500:
                    rc["snippet"] = rc["snippet"][:500] + "…"
                trimmed_results.append(rc)
            else:
                trimmed_results.append(r)
        compact["results"] = trimmed_results
    if isinstance(compact.get("content"), str) and len(compact["content"]) > 8500:
        compact["content"] = compact["content"][:8500] + "…"
        compact["truncated"] = True
    encoded2 = json.dumps(compact, ensure_ascii=False)
    if len(encoded2) <= _MAX_MCP_TOOL_JSON_CHARS:
        return compact
    return {
        "ok": bool(compact.get("ok", True)),
        "summary": str(compact.get("summary") or compact.get("message") or compact.get("reply") or "Инструмент выполнен."),
        "truncatedForPrompt": True,
        "toolsHint": "Полный результат сохранён на сервере для UI-карточек.",
    }


_BRIDGE_TOOL_NAMES: frozenset[str] = DISPATCH_ALLOWED_TOOL_NAMES | CODE_MODE_TOOL_NAMES


def _normalize_mcp_tool_name(raw_name: str) -> str:
    clean = str(raw_name or "").strip()
    if clean in _BRIDGE_TOOL_NAMES:
        return clean
    for prefix in ("mcp__vektor__", "vektor__", "vektor/"):
        if clean.startswith(prefix):
            cand = clean[len(prefix) :]
            if cand in _BRIDGE_TOOL_NAMES:
                return cand
    if "__" in clean:
        tail = clean.rsplit("__", 1)[-1]
        if tail in _BRIDGE_TOOL_NAMES:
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
        store: Any = None,
    ) -> None:
        self._tool_executor = tool_executor
        self._store = store
        self._token = secrets.token_hex(24)
        self._lock = threading.Lock()
        self._channel_modes: dict[str, str] = {}
        self._channel_code_mode: dict[str, bool] = {}
        self._channel_owners: dict[str, str] = {}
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

    def set_store(self, store: Any) -> None:
        with self._lock:
            self._store = store

    def _get_store(self) -> Any:
        with self._lock:
            return self._store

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
                                    "capabilities": {
                                        "tools": {"listChanged": False},
                                        "resources": {"subscribe": False, "listChanged": False},
                                    },
                                    "serverInfo": {"name": "vektor-mcp", "version": "1.0.0"},
                                },
                            },
                        )
                        return

                    if method == "ping":
                        self._send_json(200, {"jsonrpc": "2.0", "id": rpc_id, "result": {}})
                        return

                    if method == "resources/list":
                        store_obj = bridge._get_store()
                        ctx = bridge.get_turn_context(chan)
                        eff_owner = (ctx.owner_id if ctx else None) or bridge.get_channel_owner(chan)
                        if store_obj is None or not eff_owner:
                            self._send_json(200, {"jsonrpc": "2.0", "id": rpc_id, "result": {"resources": []}})
                            return
                        try:
                            res = list_mcp_resources(store_obj, eff_owner, include_ui_meta=False)
                            self._send_json(200, {"jsonrpc": "2.0", "id": rpc_id, "result": res})
                        except (ValueError, LookupError, PermissionError) as exc:
                            self._send_json(
                                200,
                                {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32602, "message": str(exc)}},
                            )
                        except Exception as exc:  # noqa: BLE001
                            self._send_json(
                                200,
                                {
                                    "jsonrpc": "2.0",
                                    "id": rpc_id,
                                    "error": {"code": -32603, "message": f"Ошибка чтения ресурса: {type(exc).__name__}"},
                                },
                            )
                        return

                    if method == "resources/templates/list":
                        res = list_mcp_resource_templates(include_ui_meta=False)
                        self._send_json(200, {"jsonrpc": "2.0", "id": rpc_id, "result": res})
                        return

                    if method == "resources/read":
                        store_obj = bridge._get_store()
                        ctx = bridge.get_turn_context(chan)
                        eff_owner = (ctx.owner_id if ctx else None) or bridge.get_channel_owner(chan)
                        uri = str(params.get("uri") or "").strip()
                        if store_obj is None or not eff_owner:
                            self._send_json(
                                200,
                                {
                                    "jsonrpc": "2.0",
                                    "id": rpc_id,
                                    "error": {"code": -32602, "message": "Контекст владельца для чтения ресурса недоступен."},
                                },
                            )
                            return
                        t0 = time.monotonic()
                        try:
                            res = read_mcp_resource(store_obj, eff_owner, uri)
                            req_id = ctx.request_id if ctx else "req-dsh-res"
                            tr_id = ctx.trace_id if ctx else "tr-dsh-res"
                            store_obj.record_trace(
                                owner_id=eff_owner,
                                request_id=req_id,
                                trace_id=tr_id,
                                tool_name="read_mcp_resource",
                                status="ok",
                                duration_ms=max(1, int(round((time.monotonic() - t0) * 1000))),
                                source_refs=[uri],
                            )
                            if ctx is not None and isinstance(ctx.artifacts, dict):
                                srcs = ctx.artifacts.setdefault("sources", [])
                                if isinstance(srcs, list) and not any(isinstance(s, dict) and s.get("docId") == uri for s in srcs):
                                    meta_title = str((res.get("meta") or {}).get("title") or uri)
                                    srcs.append({"docId": uri, "docTitle": meta_title, "section": "MCP Resource"})
                            self._send_json(
                                200,
                                {"jsonrpc": "2.0", "id": rpc_id, "result": {"contents": res["contents"]}},
                            )
                        except (ValueError, LookupError, PermissionError) as exc:
                            req_id = ctx.request_id if ctx else "req-dsh-res"
                            tr_id = ctx.trace_id if ctx else "tr-dsh-res"
                            store_obj.record_trace(
                                owner_id=eff_owner,
                                request_id=req_id,
                                trace_id=tr_id,
                                tool_name="read_mcp_resource",
                                status="error",
                                duration_ms=max(1, int(round((time.monotonic() - t0) * 1000))),
                                source_refs=[uri] if uri else [],
                            )
                            self._send_json(
                                200,
                                {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32602, "message": str(exc)}},
                            )
                        except Exception as exc:  # noqa: BLE001
                            self._send_json(
                                200,
                                {
                                    "jsonrpc": "2.0",
                                    "id": rpc_id,
                                    "error": {"code": -32603, "message": f"Ошибка чтения ресурса: {type(exc).__name__}"},
                                },
                            )
                        return

                    if method == "tools/list":
                        mode = bridge.get_channel_mode(chan)
                        use_code_mode = bridge.get_channel_code_mode(chan)
                        catalog = (
                            list_code_mode_mcp_tools(agent_mode=mode)
                            if use_code_mode
                            else list_mcp_tools(agent_mode=mode)
                        )
                        tools_payload = [
                            {
                                "name": t["name"],
                                "description": t["description"],
                                "inputSchema": t["inputSchema"],
                            }
                            for t in catalog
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
                            if tname in CODE_MODE_TOOL_NAMES:
                                on_ev = getattr(ctx, "on_event", None)
                                cm_step_id = f"mcp-{secrets.token_hex(4)}"
                                t0_cm = time.monotonic()
                                if on_ev is not None:
                                    try:
                                        start_step = build_mcp_tool_step(cm_step_id, tname, targs, status="running")
                                        on_ev({"type": "step", "step": start_step})
                                        on_ev(
                                            {
                                                "type": "status",
                                                "stage": "tool",
                                                "label": str(start_step.get("label") or "Выполняю Code Mode…"),
                                                "toolName": tname,
                                            }
                                        )
                                    except Exception:
                                        pass
                                if isinstance(ctx.artifacts, dict):
                                    ctx.artifacts["codeModeUsed"] = True
                                if tname == "search_tools":
                                    cm_res = search_code_mode_tools(
                                        query=str(targs.get("query") or ""),
                                        category=str(targs.get("category") or ""),
                                        agent_mode=ctx.agent_mode,
                                        allowed_tools=ctx.allowed_tools,
                                        strict_tool_gate=ctx.strict_tool_gate,
                                        include_resources=bool(bridge._get_store() is not None),
                                    )
                                else:
                                    cm_res = execute_code_mode_script(
                                        code=str(targs.get("code") or ""),
                                        tool_caller=lambda inner_n, inner_a: executor(inner_n, inner_a, ctx),
                                        agent_mode=ctx.agent_mode,
                                        allowed_tools=ctx.allowed_tools,
                                        strict_tool_gate=ctx.strict_tool_gate,
                                        store=bridge._get_store(),
                                        owner_id=ctx.owner_id,
                                        request_id=ctx.request_id,
                                        trace_id=ctx.trace_id,
                                        artifacts=ctx.artifacts,
                                    )
                                dur_cm = max(1, int(round((time.monotonic() - t0_cm) * 1000)))
                                is_cm_err = isinstance(cm_res, dict) and (cm_res.get("ok") is False)
                                if on_ev is not None:
                                    try:
                                        done_step = build_mcp_tool_step(
                                            cm_step_id,
                                            tname,
                                            targs,
                                            status="error" if is_cm_err else "done",
                                            result=cm_res if isinstance(cm_res, dict) else None,
                                            duration_ms=dur_cm,
                                        )
                                        on_ev({"type": "step", "step": done_step})
                                    except Exception:
                                        pass
                                self._send_json(
                                    200,
                                    {
                                        "jsonrpc": "2.0",
                                        "id": rpc_id,
                                        "result": {
                                            "isError": is_cm_err,
                                            "content": [
                                                {
                                                    "type": "text",
                                                    "text": json.dumps(cm_res, ensure_ascii=False),
                                                }
                                            ],
                                        },
                                    },
                                )
                                return

                            canonical_tname = "prepare_publish" if tname in LEGACY_TOOL_ALIASES else tname
                            eff_tname = canonical_tname
                            if ctx.allowed_tools is not None and eff_tname not in ctx.allowed_tools:
                                has_allowed = len(ctx.allowed_tools) > 0
                                if not ctx.strict_tool_gate and has_allowed and eff_tname == "show_schedule_card":
                                    eff_tname = "get_schedule"
                                elif not ctx.strict_tool_gate and has_allowed and eff_tname == "show_course_requirements":
                                    eff_tname = "search_course"
                                elif not ctx.strict_tool_gate and has_allowed and eff_tname in {"get_schedule", "search_course", "get_current_time"}:
                                    pass
                                else:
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
                                                            {
                                                                "ok": False,
                                                                "blockedByTurnPolicy": True,
                                                                "tool": canonical_tname,
                                                                "allowedTools": sorted(ctx.allowed_tools),
                                                                "error": f"Инструмент «{canonical_tname}» не разрешён политикой текущего хода.",
                                                            },
                                                            ensure_ascii=False,
                                                        ),
                                                    }
                                                ],
                                            },
                                        },
                                    )
                                    return
                            raw_res = executor(eff_tname, dict(targs), ctx)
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
            th = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True, name="vektor-dsh-mcp-bridge")
            th.start()
            self._thread = th
            return self._port

    def _get_tool_executor(self) -> Callable[[str, dict[str, Any], DshTurnContext], dict[str, Any]] | None:
        with self._lock:
            return self._tool_executor

    def register_channel(
        self,
        channel_id: str,
        agent_mode: str,
        owner_id: str | None = None,
        *,
        code_mode: bool = True,
    ) -> str:
        port = self.ensure_started()
        eff_mode = "chat" if str(agent_mode or "").strip().lower() == "chat" else "work"
        with self._lock:
            self._channel_modes[channel_id] = eff_mode
            self._channel_code_mode[channel_id] = bool(code_mode)
            if owner_id is not None and str(owner_id).strip():
                self._channel_owners[channel_id] = str(owner_id).strip()
        return f"http://127.0.0.1:{port}/mcp/{channel_id}"

    def unregister_channel(self, channel_id: str) -> None:
        with self._lock:
            self._channel_modes.pop(channel_id, None)
            self._channel_code_mode.pop(channel_id, None)
            self._channel_owners.pop(channel_id, None)
            self._turns.pop(channel_id, None)

    def get_channel_mode(self, channel_id: str) -> str:
        with self._lock:
            return self._channel_modes.get(channel_id, "work")

    def get_channel_code_mode(self, channel_id: str) -> bool:
        with self._lock:
            return self._channel_code_mode.get(channel_id, True)

    def get_channel_owner(self, channel_id: str) -> str:
        with self._lock:
            return self._channel_owners.get(channel_id, "")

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
            self._channel_code_mode.clear()
            self._channel_owners.clear()
            self._turns.clear()
        if srv is not None:
            try:
                srv.shutdown()
                srv.server_close()
            except Exception:
                pass
        if th is not None and th.is_alive():
            th.join(timeout=1.5)
