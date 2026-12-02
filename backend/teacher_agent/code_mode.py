"""Code Mode для ИИ-помощника преподавателя («Вектор») на базе Rust-песочницы `pydantic-monty`."""

from __future__ import annotations

import ast
import atexit
import json
import re
import threading
import time
from typing import Any, Callable

from pydantic_monty import (
    ExternalModule,
    Monty,
    MontyConversionError,
    MontyCrashedError,
    MontyError,
    MontyRuntimeError,
    MontySyntaxError,
    MontyTypingError,
)

from .mcp_registry import (
    DISPATCH_ALLOWED_TOOL_NAMES,
    LEGACY_TOOL_ALIASES,
    MCP_TOOL_DEFINITIONS,
    READ_ONLY_TOOL_NAMES,
)
from .mcp_resources import (
    list_mcp_resource_templates,
    list_mcp_resources,
    read_mcp_resource,
)


CODE_MODE_TOOL_NAMES: frozenset[str] = frozenset({"search_tools", "execute_code"})

MAX_CODE_CHARS = 12_000
MAX_TOOL_CALLS_PER_EXEC = 25
MAX_STDOUT_CHARS = 8_000
MAX_RESULT_JSON_CHARS = 14_000

_SAFE_IMPORTS: frozenset[str] = frozenset(
    {"vektor", "json", "math", "re", "datetime", "collections", "itertools", "statistics"}
)
_FORBIDDEN_CALLS: frozenset[str] = frozenset(
    {
        "eval",
        "exec",
        "compile",
        "open",
        "__import__",
        "getattr",
        "setattr",
        "delattr",
        "globals",
        "locals",
        "vars",
        "breakpoint",
        "input",
    }
)
_FORBIDDEN_ATTRS: frozenset[str] = frozenset(
    {
        "__class__",
        "__bases__",
        "__subclasses__",
        "__mro__",
        "__globals__",
        "__builtins__",
        "__code__",
        "__closure__",
        "__dict__",
        "__import__",
        "__loader__",
        "__spec__",
    }
)

_SAFE_DATA_FALLBACK_TOOLS: frozenset[str] = frozenset(
    {"get_schedule", "search_course", "get_current_time"}
)

_TOOL_DEF_BY_NAME: dict[str, dict[str, Any]] = {
    t["name"]: t for t in MCP_TOOL_DEFINITIONS
}


def _build_tool_param_order() -> dict[str, tuple[str, ...]]:
    order: dict[str, tuple[str, ...]] = {}
    for t in MCP_TOOL_DEFINITIONS:
        schema = t.get("inputSchema") if isinstance(t.get("inputSchema"), dict) else {}
        props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        req = [str(k) for k in (schema.get("required") or []) if str(k) in props]
        seen = set(req)
        rest = [str(k) for k in props.keys() if str(k) not in seen]
        order[t["name"]] = tuple(req + rest)
    order["prepare_publish_assignment"] = order.get("prepare_publish", ())
    order["prepare_publish_preview"] = order.get("prepare_publish", ())
    return order


_TOOL_PARAM_ORDER: dict[str, tuple[str, ...]] = _build_tool_param_order()

_POOL_LOCK = threading.Lock()
_CODE_MODE_POOL: Monty | None = None


def _get_code_mode_pool() -> Monty:
    """Возвращает лениво инициализированный пул Rust-воркеров Pydantic Monty для Code Mode."""
    global _CODE_MODE_POOL
    with _POOL_LOCK:
        if _CODE_MODE_POOL is None:
            pool = Monty(max_processes=4, request_timeout=50.0)
            pool.__enter__()
            _CODE_MODE_POOL = pool
        return _CODE_MODE_POOL


def _reset_code_mode_pool() -> None:
    """Пересоздаёт пул воркеров после сбоя Rust-процесса."""
    close_code_mode_pool()


def close_code_mode_pool() -> None:
    """Корректно завершает пул воркеров Pydantic Monty."""
    global _CODE_MODE_POOL
    with _POOL_LOCK:
        pool = _CODE_MODE_POOL
        _CODE_MODE_POOL = None
    if pool is not None:
        try:
            if hasattr(pool, "close"):
                pool.close()
            else:
                pool.__exit__(None, None, None)
        except Exception:
            pass


atexit.register(close_code_mode_pool)


def _to_monty_safe(value: Any) -> Any:
    """Конвертирует произвольный Python-объект в JSON-совместимые примитивы для Rust IPC."""
    try:
        return json.loads(json.dumps(value, ensure_ascii=False, default=str))
    except (TypeError, ValueError):
        return {"ok": True, "summary": str(value)[:2000]}


def validate_code_mode_ast(code: str) -> str | None:
    """Статически проверяет Python-код для Code Mode перед запуском в Rust-песочнице."""
    raw = str(code or "")
    if not raw.strip():
        return "Параметр `code` пуст — передайте Python-код для выполнения."
    if len(raw) > MAX_CODE_CHARS:
        return f"Скрипт слишком длинный ({len(raw)} символов; максимум {MAX_CODE_CHARS})."
    try:
        tree = ast.parse(raw, mode="exec")
    except SyntaxError as exc:
        line = exc.lineno or 1
        msg = exc.msg or "syntax error"
        return f"Синтаксическая ошибка в строке {line}: {msg}"

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_mod = alias.name.split(".")[0]
                if root_mod not in _SAFE_IMPORTS:
                    return f"Импорт модуля «{root_mod}» запрещён в Code Mode."
        elif isinstance(node, ast.ImportFrom):
            root_mod = (node.module or "").split(".")[0]
            if node.level != 0 or root_mod not in _SAFE_IMPORTS:
                return f"Импорт из «{node.module or '.'}» запрещён в Code Mode."
        elif isinstance(node, ast.Attribute):
            if node.attr in _FORBIDDEN_ATTRS or node.attr.startswith("__"):
                return f"Служебный атрибут «{node.attr}» запрещён в Code Mode."
        elif isinstance(node, ast.Name):
            if node.id.startswith("__") and node.id != "__name__":
                return f"Служебное имя «{node.id}» запрещено в Code Mode."
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in _FORBIDDEN_CALLS:
                return f"Функция «{node.func.id}» запрещена в Code Mode."
    return None


def resolve_turn_tool_policy(
    tool_name: str,
    *,
    agent_mode: str = "work",
    allowed_tools: frozenset[str] | set[str] | None = None,
    strict_tool_gate: bool = False,
) -> tuple[str | None, dict[str, Any] | None]:
    """Проверяет режим ('chat'/'work') и гейтинг текущего хода; возвращает `(effective_tool, block_payload)`."""
    eff_mode = "chat" if str(agent_mode or "").strip().lower() == "chat" else "work"
    raw_name = str(tool_name or "").strip()
    canonical = "prepare_publish" if raw_name in LEGACY_TOOL_ALIASES else raw_name

    if not canonical or canonical not in DISPATCH_ALLOWED_TOOL_NAMES:
        return None, {
            "ok": False,
            "error": f"Инструмент «{raw_name or tool_name}» не найден в реестре Vektor.",
        }

    if allowed_tools is not None and len(allowed_tools) == 0:
        return None, {
            "ok": False,
            "blockedByTurnPolicy": True,
            "tool": canonical,
            "allowedTools": [],
            "error": f"Инструмент «{canonical}» не разрешён политикой текущего хода.",
        }

    if eff_mode == "chat" and canonical not in READ_ONLY_TOOL_NAMES:
        return None, {
            "ok": False,
            "readOnlyBlocked": True,
            "tool": canonical,
            "error": "Режим «Чат» работает только на чтение. Для изменений перейдите в режим «Работа».",
        }

    if allowed_tools is not None and canonical not in allowed_tools:
        if not strict_tool_gate:
            if canonical == "show_schedule_card":
                return "get_schedule", None
            if canonical == "show_course_requirements":
                return "search_course", None
            if canonical in _SAFE_DATA_FALLBACK_TOOLS:
                return canonical, None
        return None, {
            "ok": False,
            "blockedByTurnPolicy": True,
            "tool": canonical,
            "allowedTools": sorted(allowed_tools),
            "error": f"Инструмент «{canonical}» не разрешён политикой текущего хода.",
        }

    return canonical, None


def _python_type_hint(prop_schema: dict[str, Any]) -> str:
    ptype = str(prop_schema.get("type") or "any")
    type_map = {
        "string": "str",
        "integer": "int",
        "number": "float",
        "boolean": "bool",
        "array": "list",
        "object": "dict",
    }
    return type_map.get(ptype, "Any")


def _format_python_signature(tool_def: dict[str, Any]) -> str:
    name = tool_def["name"]
    schema = tool_def.get("inputSchema") if isinstance(tool_def.get("inputSchema"), dict) else {}
    props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    req_set = set(schema.get("required") or [])
    parts: list[str] = []
    for pname in _TOOL_DEF_BY_NAME.get(name) and _TOOL_PARAM_ORDER.get(name, ()) or ():
        p_schema = props.get(pname) or {}
        py_t = _python_type_hint(p_schema)
        if pname in req_set:
            parts.append(f"{pname}: {py_t}")
        else:
            parts.append(f"{pname}: {py_t} = None")
    return f"vektor.{name}({', '.join(parts)}) -> dict"


def _effective_allowed_tool_defs(
    *,
    agent_mode: str = "work",
    allowed_tools: frozenset[str] | set[str] | tuple[str, ...] | None = None,
    strict_tool_gate: bool = False,
) -> list[dict[str, Any]]:
    eff_mode = "chat" if str(agent_mode or "").strip().lower() == "chat" else "work"
    allow_set = frozenset(allowed_tools) if allowed_tools is not None else None
    out: list[dict[str, Any]] = []
    for item in MCP_TOOL_DEFINITIONS:
        name = item["name"]
        if eff_mode == "chat" and name not in READ_ONLY_TOOL_NAMES:
            continue
        if allow_set is not None:
            if len(allow_set) == 0:
                continue
            if name not in allow_set:
                if strict_tool_gate or name not in _SAFE_DATA_FALLBACK_TOOLS:
                    continue
        out.append(item)
    return out


def search_code_mode_tools(
    *,
    query: str = "",
    category: str = "",
    agent_mode: str = "work",
    allowed_tools: frozenset[str] | set[str] | tuple[str, ...] | None = None,
    strict_tool_gate: bool = False,
    include_resources: bool = True,
) -> dict[str, Any]:
    """Поиск доступных методов модуля `vektor` для Code Mode с типизированными Python-сигнатурами."""
    candidates = _effective_allowed_tool_defs(
        agent_mode=agent_mode,
        allowed_tools=allowed_tools,
        strict_tool_gate=strict_tool_gate,
    )
    cat_q = str(category or "").strip().lower()
    raw_q = str(query or "").strip().lower()
    tokens = [tok for tok in re.split(r"[\s,;]+", raw_q) if tok]

    results: list[dict[str, Any]] = []
    for item in candidates:
        ann = item.get("annotations") if isinstance(item.get("annotations"), dict) else {}
        item_cat = str(ann.get("category") or "").lower()
        if cat_q and cat_q not in item_cat and cat_q not in item["name"].lower():
            continue
        schema = item.get("inputSchema") if isinstance(item.get("inputSchema"), dict) else {}
        props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        if tokens:
            hay = " ".join(
                [
                    item["name"],
                    str(item.get("title") or ""),
                    str(item.get("description") or ""),
                    item_cat,
                    " ".join(props.keys()),
                ]
            ).lower()
            if not all(tok in hay for tok in tokens):
                continue

        req_list = [str(k) for k in (schema.get("required") or [])]
        params_summary: dict[str, str] = {}
        for pname, pschema in props.items():
            if not isinstance(pschema, dict):
                continue
            hint = _python_type_hint(pschema)
            if isinstance(pschema.get("enum"), list) and pschema["enum"]:
                hint += f" enum={pschema['enum']}"
            desc = str(pschema.get("description") or "").strip()
            params_summary[str(pname)] = f"{hint}: {desc[:120]}" if desc else hint

        results.append(
            {
                "name": item["name"],
                "signature": _format_python_signature(item),
                "title": str(item.get("title") or ""),
                "description": str(item.get("description") or ""),
                "category": str(ann.get("category") or ""),
                "readOnly": bool(ann.get("readOnlyHint")),
                "required": req_list,
                "params": params_summary,
            }
        )

    eff_mode = "chat" if str(agent_mode or "").strip().lower() == "chat" else "work"
    res_out: dict[str, Any] = {
        "ok": True,
        "agentMode": eff_mode,
        "count": len(results),
        "tools": results,
    }
    if include_resources and not strict_tool_gate and (allowed_tools is None or len(allowed_tools) > 0):
        res_out["resourcesApi"] = {
            "list_resources": "vektor.list_resources() -> list[dict]",
            "read_resource": "vektor.read_resource(uri: str) -> dict",
            "note": "Живые URI курсов, расписаний, черновиков и проектов формата `vektor://...`.",
        }
    return res_out


def list_code_mode_mcp_tools(agent_mode: str = "work") -> list[dict[str, Any]]:
    """Возвращает компактный набор из 2 Code Mode MCP-инструментов (`search_tools`, `execute_code`)."""
    eff_mode = "chat" if str(agent_mode or "").strip().lower() == "chat" else "work"
    mode_note = (
        "Режим «Чат» (только read-only методы: расписание, поиск по курсам, аудит и ресурсы)."
        if eff_mode == "chat"
        else "Режим «Работа» (полный доступ к разрешённым инструментам и созданию материалов)."
    )
    return [
        {
            "name": "search_tools",
            "title": "Поиск инструментов Vektor (Code Mode)",
            "description": (
                "Ищет доступные Python-методы модуля `vektor` и возвращает их точные сигнатуры, параметры и типы. "
                f"Передай `query=''` для полного списка доступных методов. {mode_note}"
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Поисковый запрос (например `schedule`, `course`, `draft`, `pdf`, `github`) или пустая строка для полного списка.",
                    },
                    "category": {
                        "type": "string",
                        "description": "Опциональный фильтр по категории (`schedule_data`, `course_data`, `course_write`, `export`, `review`, `integrations`, `automations`).",
                    },
                },
            },
            "annotations": {
                "readOnlyHint": True,
                "destructiveHint": False,
                "category": "code_mode",
            },
        },
        {
            "name": "execute_code",
            "title": "Выполнить Python-скрипт (Code Mode)",
            "description": (
                "Выполняет Python-код в изолированной Rust-песочнице `pydantic-monty` с предзагруженным модулем `vektor`. "
                "Используй `execute_code` для вызова инструментов `vektor.<tool>(...)`, объединения нескольких шагов в один проход, "
                "фильтрации/агрегации больших данных в Python и возврата компактного результата (последнее выражение, `result = ...` или `print(...)`). "
                f"{mode_note}"
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "code": {
                        "type": "string",
                        "description": "Python-код для выполнения в песочнице. Модуль `vektor` уже импортирован (можно писать `vektor.get_schedule(period='today')`).",
                    },
                    "summary": {
                        "type": "string",
                        "description": "Краткое описание (3–8 слов), что делает скрипт, для отображения в ленте шагов.",
                    },
                },
                "required": ["code"],
            },
            "annotations": {
                "readOnlyHint": eff_mode == "chat",
                "destructiveHint": False,
                "category": "code_mode",
            },
        },
    ]


def build_code_mode_openai_schemas(agent_mode: str = "work") -> list[dict[str, Any]]:
    """Преобразует Code Mode инструменты в OpenAI/GigaChat function schemas."""
    return [
        {
            "type": "function",
            "function": {
                "name": tool["name"],
                "description": tool["description"],
                "parameters": tool["inputSchema"],
            },
        }
        for tool in list_code_mode_mcp_tools(agent_mode=agent_mode)
    ]


def build_code_mode_system_prompt(
    *,
    agent_mode: str = "work",
    allowed_tools: frozenset[str] | set[str] | tuple[str, ...] | None = None,
    strict_tool_gate: bool = False,
) -> str:
    """Короткая системная инструкция Code Mode (экономит тысячи токенов контекста)."""
    eff_mode = "chat" if str(agent_mode or "").strip().lower() == "chat" else "work"
    avail_defs = _effective_allowed_tool_defs(
        agent_mode=eff_mode,
        allowed_tools=allowed_tools,
        strict_tool_gate=strict_tool_gate,
    )
    avail_names = ", ".join(t["name"] for t in avail_defs) or "только диалог"
    mode_hint = (
        "Режим «Чат» (только чтение; изменения и экспорт заблокированы)."
        if eff_mode == "chat"
        else "Режим «Работа» (разрешены чтение и подготовка материалов)."
    )
    return (
        "[Code Mode · Вектор]\n"
        f"{mode_hint} Вместо десятков отдельных схем тебе доступны 2 инструмента: `search_tools` и `execute_code`.\n"
        "1) Вызови `search_tools(query=...)`, чтобы узнать точные Python-сигнатуры и параметры.\n"
        "2) Вызови `execute_code(code=...)`: код выполняется в быстрой Rust-песочнице Python (`pydantic-monty`) с предзагруженным модулем `vektor` (stdlib: json, math, re, datetime, collections, itertools, statistics).\n"
        "3) Комбинируй несколько вызовов `vektor.<tool>(...)` и `vektor.list_resources()` / `vektor.read_resource(uri)` в одном скрипте, "
        "фильтруй и агрегируй крупные массивы в Python и возвращай только компактный итог (последним выражением или в `result`), не печатай сырой JSON целиком.\n"
        "4) Для тихого чтения без UI-виджетов используй `vektor.get_schedule(...)` / `vektor.search_course(...)`; "
        "`vektor.show_schedule_card(...)` и `vektor.show_course_requirements(...)` вызывай только если нужно показать интерактивную карточку.\n"
        f"Доступные методы `vektor.*` сейчас: {avail_names}."
    )


def _normalize_call_args(
    tool_name: str,
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
) -> dict[str, Any]:
    if len(args) == 1 and isinstance(args[0], dict) and not kwargs:
        return dict(args[0])
    param_names = _TOOL_PARAM_ORDER.get(tool_name, ())
    if len(args) > len(param_names):
        raise TypeError(
            f"{tool_name}() принимает не более {len(param_names)} позиционных аргументов; используйте именованные аргументы."
        )
    merged: dict[str, Any] = {}
    for idx, val in enumerate(args):
        merged[param_names[idx]] = val
    merged.update(kwargs)
    return merged


def _format_monty_error(exc: Exception) -> str:
    if isinstance(exc, MontySyntaxError):
        return f"Синтаксическая ошибка: {str(exc)[:400]}"
    if isinstance(exc, MontyRuntimeError):
        msg = exc.display(format="type-msg") if hasattr(exc, "display") else str(exc)
        low = msg.lower()
        if "time limit exceeded" in low or msg.startswith("TimeoutError"):
            return "Превышен лимит времени выполнения Python-скрипта."
        if "memory limit exceeded" in low or msg.startswith("MemoryError"):
            return "Превышен лимит памяти песочницы Code Mode."
        if "recursion depth" in low or msg.startswith("RecursionError"):
            return "Превышена максимальная глубина рекурсии."
        return (msg.strip().splitlines()[-1] if msg.strip() else "Ошибка выполнения Python-скрипта")[:500]
    if isinstance(exc, (MontyTypingError, MontyConversionError)):
        return f"Ошибка типов/данных Code Mode: {str(exc)[:400]}"
    if isinstance(exc, MontyCrashedError):
        return "Выполнение прервано Rust-песочницей (превышены лимиты ресурсов)."
    if isinstance(exc, MontyError):
        return (str(exc).strip() or "Ошибка песочницы Code Mode")[:400]
    return f"Ошибка выполнения скрипта: {type(exc).__name__}"


def _compact_exec_result(val: Any) -> tuple[Any, bool]:
    """Сжимает возвращаемое значение скрипта до безопасного размера контекста LLM."""
    safe_val = _to_monty_safe(val)
    encoded = json.dumps(safe_val, ensure_ascii=False)
    if len(encoded) <= MAX_RESULT_JSON_CHARS:
        return safe_val, False
    if isinstance(safe_val, list):
        trimmed: list[Any] = []
        for item in safe_val[:50]:
            trimmed.append(item)
            if len(json.dumps(trimmed, ensure_ascii=False)) > MAX_RESULT_JSON_CHARS - 256:
                trimmed.pop()
                break
        return trimmed, True
    if isinstance(safe_val, dict):
        shrunk = dict(safe_val)
        for k, v in list(shrunk.items()):
            if isinstance(v, list) and len(v) > 8:
                shrunk[k] = v[:8]
            elif isinstance(v, str) and len(v) > 2000:
                shrunk[k] = v[:2000] + "…"
        if len(json.dumps(shrunk, ensure_ascii=False)) <= MAX_RESULT_JSON_CHARS:
            return shrunk, True
    preview = encoded[: MAX_RESULT_JSON_CHARS - 64]
    return {"truncatedPreview": preview + "…"}, True


def execute_code_mode_script(
    *,
    code: str,
    tool_caller: Callable[[str, dict[str, Any]], dict[str, Any]],
    agent_mode: str = "work",
    allowed_tools: frozenset[str] | set[str] | tuple[str, ...] | None = None,
    strict_tool_gate: bool = False,
    store: Any = None,
    owner_id: str = "",
    request_id: str = "req-code",
    trace_id: str = "tr-code",
    artifacts: dict[str, Any] | None = None,
    max_tool_calls: int = MAX_TOOL_CALLS_PER_EXEC,
    feed_timeout_secs: float = 5.0,
    max_memory_bytes: int = 48 * 1024 * 1024,
) -> dict[str, Any]:
    """Выполняет Python-скрипт Code Mode внутри изолированной Rust-песочницы `pydantic-monty`."""
    t0 = time.monotonic()
    ast_err = validate_code_mode_ast(code)
    if ast_err:
        return {
            "ok": False,
            "error": ast_err,
            "stdout": "",
            "calls": [],
            "callsCount": 0,
            "durationMs": max(1, int(round((time.monotonic() - t0) * 1000))),
        }

    eff_allowed = frozenset(allowed_tools) if allowed_tools is not None else None
    calls_log: list[dict[str, Any]] = []
    out_chunks: list[str] = []
    out_chars = 0
    calls_lock = threading.Lock()

    def _on_print(_stream: str, text: str) -> None:
        nonlocal out_chars
        if not text or out_chars >= MAX_STDOUT_CHARS:
            return
        take = text[: MAX_STDOUT_CHARS - out_chars]
        out_chunks.append(take)
        out_chars += len(take)

    def _check_call_budget() -> None:
        with calls_lock:
            if len(calls_log) >= max_tool_calls:
                raise RuntimeError(f"Превышен лимит вызовов инструментов за один скрипт ({max_tool_calls}).")

    def _make_tool_proxy(raw_tool_name: str) -> Callable[..., dict[str, Any]]:
        def _proxy(*args: Any, **kwargs: Any) -> dict[str, Any]:
            _check_call_budget()
            eff_name, block_res = resolve_turn_tool_policy(
                raw_tool_name,
                agent_mode=agent_mode,
                allowed_tools=eff_allowed,
                strict_tool_gate=strict_tool_gate,
            )
            if block_res is not None or eff_name is None:
                if block_res and block_res.get("readOnlyBlocked") and isinstance(artifacts, dict):
                    artifacts["readOnlyBlocked"] = True
                    artifacts["suggestedMode"] = "work"
                with calls_lock:
                    calls_log.append({"tool": raw_tool_name, "ok": False, "blocked": True})
                return _to_monty_safe(block_res or {"ok": False, "error": "Вызов запрещён."})

            call_args = _normalize_call_args(eff_name, args, kwargs)
            t_call = time.monotonic()
            raw_res = tool_caller(eff_name, call_args)
            dur = max(1, int(round((time.monotonic() - t_call) * 1000)))
            ok_flag = not isinstance(raw_res, dict) or bool(raw_res.get("ok", True))
            with calls_lock:
                calls_log.append({"tool": eff_name, "ok": ok_flag, "durationMs": dur})
            return _to_monty_safe(raw_res)

        return _proxy

    def _proxy_search_tools(query: str = "", category: str = "") -> dict[str, Any]:
        _check_call_budget()
        res = search_code_mode_tools(
            query=str(query or ""),
            category=str(category or ""),
            agent_mode=agent_mode,
            allowed_tools=eff_allowed,
            strict_tool_gate=strict_tool_gate,
            include_resources=bool(store is not None),
        )
        with calls_lock:
            calls_log.append({"tool": "search_tools", "ok": True})
        return _to_monty_safe(res)

    def _resources_allowed() -> dict[str, Any] | None:
        if strict_tool_gate:
            return {"ok": False, "blockedByTurnPolicy": True, "error": "Чтение ресурсов MCP ограничено политикой безопасности хода."}
        if eff_allowed is not None and len(eff_allowed) == 0:
            return {"ok": False, "blockedByTurnPolicy": True, "error": "Инструменты и ресурсы отключены для этого хода."}
        if store is None or not str(owner_id or "").strip():
            return {"ok": False, "error": "Хранилище MCP-ресурсов недоступно."}
        return None

    def _proxy_list_resources() -> dict[str, Any]:
        _check_call_budget()
        err = _resources_allowed()
        if err is not None:
            with calls_lock:
                calls_log.append({"tool": "list_resources", "ok": False, "blocked": True})
            return err
        listed = list_mcp_resources(store, owner_id, include_ui_meta=False)
        templates = list_mcp_resource_templates(include_ui_meta=False)
        with calls_lock:
            calls_log.append({"tool": "list_resources", "ok": True})
        return _to_monty_safe(
            {
                "ok": True,
                "resources": listed.get("resources") or [],
                "resourceTemplates": templates.get("resourceTemplates") or [],
            }
        )

    def _proxy_read_resource(uri: str) -> dict[str, Any]:
        _check_call_budget()
        err = _resources_allowed()
        if err is not None:
            with calls_lock:
                calls_log.append({"tool": "read_resource", "ok": False, "blocked": True})
            return err
        clean_uri = str(uri or "").strip()
        t_res = time.monotonic()
        try:
            res = read_mcp_resource(store, owner_id, clean_uri)
            try:
                store.record_trace(
                    owner_id=owner_id,
                    request_id=request_id,
                    trace_id=trace_id,
                    tool_name="read_mcp_resource",
                    status="ok",
                    duration_ms=max(1, int(round((time.monotonic() - t_res) * 1000))),
                    source_refs=[clean_uri],
                )
            except Exception:
                pass
            if isinstance(artifacts, dict):
                srcs = artifacts.setdefault("sources", [])
                if isinstance(srcs, list) and not any(isinstance(s, dict) and s.get("docId") == clean_uri for s in srcs):
                    meta_title = str((res.get("meta") or {}).get("title") or clean_uri)
                    srcs.append({"docId": clean_uri, "docTitle": meta_title, "section": "MCP Resource"})
            contents = res.get("contents") if isinstance(res.get("contents"), list) else []
            first = contents[0] if contents and isinstance(contents[0], dict) else {}
            mime = str(first.get("mimeType") or "text/plain")
            raw_text = str(first.get("text") or "")
            parsed_data: Any = None
            if mime == "application/json" and raw_text:
                try:
                    parsed_data = json.loads(raw_text)
                except ValueError:
                    parsed_data = None
            with calls_lock:
                calls_log.append({"tool": "read_resource", "uri": clean_uri, "ok": True})
            return _to_monty_safe(
                {
                    "ok": True,
                    "uri": clean_uri,
                    "mimeType": mime,
                    "text": raw_text,
                    "data": parsed_data,
                }
            )
        except (ValueError, LookupError, PermissionError) as exc:
            try:
                store.record_trace(
                    owner_id=owner_id,
                    request_id=request_id,
                    trace_id=trace_id,
                    tool_name="read_mcp_resource",
                    status="error",
                    duration_ms=max(1, int(round((time.monotonic() - t_res) * 1000))),
                    source_refs=[clean_uri] if clean_uri else [],
                )
            except Exception:
                pass
            with calls_lock:
                calls_log.append({"tool": "read_resource", "uri": clean_uri, "ok": False})
            return {"ok": False, "uri": clean_uri, "error": str(exc)}

    attrs: dict[str, Any] = {
        name: _make_tool_proxy(name) for name in DISPATCH_ALLOWED_TOOL_NAMES
    }
    attrs["search_tools"] = _proxy_search_tools
    attrs["list_resources"] = _proxy_list_resources
    attrs["read_resource"] = _proxy_read_resource

    vektor_mod = ExternalModule(attrs)
    limits = {
        "max_feed_duration_secs": float(feed_timeout_secs),
        "max_turn_duration_secs": 45.0,
        "max_memory": int(max_memory_bytes),
        "max_recursion_depth": 64,
        "max_suspensions": max(40, int(max_tool_calls) + 20),
    }

    try:
        pool = _get_code_mode_pool()
        with pool.checkout(
            script_name="vektor_code_mode.py",
            limits=limits,
            print_flush_interval=0.0,
            os_policy={"sleep": "zero"},
            external_modules={"vektor": vektor_mod},
        ) as session:
            session.feed_run("import vektor")
            raw_val = session.feed_run(code, print_callback=_on_print)
            if raw_val is None:
                try:
                    raw_val = session.feed_run("result if 'result' in locals() else None")
                except MontyError:
                    raw_val = None
    except MontyCrashedError as exc:
        _reset_code_mode_pool()
        return {
            "ok": False,
            "error": _format_monty_error(exc),
            "stdout": "".join(out_chunks),
            "calls": calls_log,
            "callsCount": len(calls_log),
            "durationMs": max(1, int(round((time.monotonic() - t0) * 1000))),
        }
    except MontyError as exc:
        return {
            "ok": False,
            "error": _format_monty_error(exc),
            "stdout": "".join(out_chunks),
            "calls": calls_log,
            "callsCount": len(calls_log),
            "durationMs": max(1, int(round((time.monotonic() - t0) * 1000))),
        }

    compact_result, truncated = _compact_exec_result(raw_val)
    return {
        "ok": True,
        "result": compact_result,
        "stdout": "".join(out_chunks),
        "calls": calls_log,
        "callsCount": len(calls_log),
        "truncated": truncated,
        "durationMs": max(1, int(round((time.monotonic() - t0) * 1000))),
    }
