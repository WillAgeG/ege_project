"""Конфигурация, роутинг моделей, разрешения и патч-файлы для DeepSeek Harness."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
from importlib.metadata import PackageNotFoundError, version as pkg_version
import json
import os
from pathlib import Path
import sys
import threading
from typing import Any, Callable

from .config import ModelEndpointSpec, TeacherAgentConfig, _env_or_dotenv, _read_local_dotenv

try:
    import deepseek_harness as _dsh_pkg  # type: ignore[import-not-found]
    _DSH_INSTALLED = True
    del _dsh_pkg
except ImportError:  # pragma: no cover
    _DSH_INSTALLED = False


def _call_read_local_dotenv() -> dict[str, str]:
    """Разрешает `_read_local_dotenv` через модуль `dsh_worker` (для monkeypatch в тестах)."""
    mod = sys.modules.get("backend.teacher_agent.dsh_worker")
    fn = getattr(mod, "_read_local_dotenv", _read_local_dotenv) if mod is not None else _read_local_dotenv
    return fn()


BUILTIN_TEACHER_SKILLS_DIR = (Path(__file__).resolve().parent / "skills").resolve()

_SAFE_ENV_KEYS = frozenset({
    "PATH",
    "SYSTEMROOT",
    "COMSPEC",
    "USER",
    "LOGNAME",
    "SHELL",
    "TERM",
    "TZ",
})
_MAX_POOLED_DAEMONS = 4

_DEFAULT_SANDBOX_PERSONA = (
    "Ты — изолированный технический воркер песочницы в кабинете преподавателя «Вектор». "
    "Работаешь ТОЛЬКО внутри текущей рабочей директории (`./`) в режиме workspace-write. "
    "Отвечай строго на русском языке, кратко и по делу. Если нужно проверить Python или SQL-код, "
    "запусти его в терминале и приведи точный наблюдаемый вывод без домыслов."
)

def _dsh_sdk_version() -> str | None:
    if not _DSH_INSTALLED:
        return None
    try:
        return pkg_version("deepseek-harness-sdk")
    except PackageNotFoundError:
        return None


def _parse_bool_flag(raw: str) -> bool | None:
    low = str(raw or "").strip().lower()
    if low in {"1", "true", "yes", "on"}:
        return True
    if low in {"0", "false", "no", "off"}:
        return False
    return None


@dataclass(frozen=True)
class DshWorkerConfig:
    """Конфигурация воркера и единого движка DeepSeek Harness."""

    enabled: bool
    root_dir: Path
    profile: str
    provider: str
    model: str
    base_url: str
    api_key: str | None
    max_concurrency: int = 2
    timeout_sec: float = 120.0
    initialize_timeout_sec: float = 30.0
    max_tokens: int = 4096

    @property
    def ready(self) -> bool:
        return bool(self.enabled and _DSH_INSTALLED and self.api_key)


@dataclass
class _PendingApproval:
    approval_id: str
    owner_id: str
    session_id: str
    tool_name: str
    call_id: str
    reason: str
    command: str
    file_path: str
    description: str
    created_at: float
    event: threading.Event
    outcome: str = "cancelled"
    resolved: bool = False

    def to_public_dict(self, status_override: str | None = None) -> dict[str, Any]:
        status = status_override or (self.outcome if self.resolved else "pending")
        return {
            "approvalId": self.approval_id,
            "sessionId": self.session_id,
            "toolName": self.tool_name,
            "callId": self.call_id,
            "reason": self.reason,
            "command": self.command,
            "filePath": self.file_path,
            "description": self.description,
            "status": status,
            "createdAt": self.created_at,
        }


@dataclass
class _PendingQuestion:
    question_id: str
    request_id: str
    owner_id: str
    session_id: str
    questions: list[dict[str, Any]]
    created_at: float
    event: threading.Event
    answers: list[dict[str, Any]] | None = None
    cancelled: bool = False
    resolved: bool = False

    def to_public_dict(self, status_override: str | None = None) -> dict[str, Any]:
        if status_override:
            status = status_override
        elif self.resolved:
            status = "cancelled" if self.cancelled else "answered"
        else:
            status = "pending"
        norm_items: list[dict[str, Any]] = []
        for idx, q in enumerate(self.questions):
            if not isinstance(q, dict):
                continue
            opts_out: list[dict[str, str]] = []
            for opt in (q.get("options") or []):
                if isinstance(opt, dict) and str(opt.get("label") or "").strip():
                    opts_out.append({
                        "label": str(opt.get("label") or "").strip(),
                        "description": str(opt.get("description") or "").strip(),
                    })
                elif isinstance(opt, str) and opt.strip():
                    opts_out.append({"label": opt.strip(), "description": ""})
            norm_items.append({
                "id": str(q.get("id") or f"q-{idx + 1}"),
                "header": str(q.get("header") or "").strip(),
                "question": str(q.get("question") or "").strip(),
                "multiSelect": bool(q.get("multi_select") or q.get("multiSelect")),
                "options": opts_out,
            })
        return {
            "questionId": self.question_id,
            "requestId": self.request_id,
            "sessionId": self.session_id,
            "questions": norm_items,
            "answers": list(self.answers or []),
            "status": status,
            "createdAt": self.created_at,
        }


def normalize_work_tools(
    raw: dict[str, Any] | None = None,
    agent_mode: str = "work",
) -> dict[str, bool]:
    """Возвращает карту выборочных инструментов (Code Mode и MCP Resources работают в «Чате» и «Работе»)."""
    eff_mode = "chat" if str(agent_mode or "").strip().lower() == "chat" else "work"
    mcp_res_on = True
    code_mode_on = True
    if isinstance(raw, dict):
        if "mcpResources" in raw and raw["mcpResources"] is not None:
            mcp_res_on = bool(raw["mcpResources"])
        elif "mcp_resources" in raw and raw["mcp_resources"] is not None:
            mcp_res_on = bool(raw["mcp_resources"])
        if "codeMode" in raw and raw["codeMode"] is not None:
            code_mode_on = bool(raw["codeMode"])
        elif "code_mode" in raw and raw["code_mode"] is not None:
            code_mode_on = bool(raw["code_mode"])
    if eff_mode == "chat":
        return {
            "subagent": False,
            "subagentFork": False,
            "agentTeam": False,
            "workflow": False,
            "skills": False,
            "web": False,
            "askUser": False,
            "mcpResources": mcp_res_on,
            "codeMode": code_mode_on,
        }
    cfg = {
        "subagent": True,
        "subagentFork": True,
        "agentTeam": True,
        "workflow": True,
        "skills": True,
        "web": True,
        "askUser": True,
        "mcpResources": mcp_res_on,
        "codeMode": code_mode_on,
    }
    if isinstance(raw, dict):
        if "subagent" in raw and raw["subagent"] is not None:
            cfg["subagent"] = bool(raw["subagent"])
        if "subagentFork" in raw and raw["subagentFork"] is not None:
            cfg["subagentFork"] = bool(raw["subagentFork"])
        elif "subagent_fork" in raw and raw["subagent_fork"] is not None:
            cfg["subagentFork"] = bool(raw["subagent_fork"])
        if "agentTeam" in raw and raw["agentTeam"] is not None:
            cfg["agentTeam"] = bool(raw["agentTeam"])
        elif "agent_team" in raw and raw["agent_team"] is not None:
            cfg["agentTeam"] = bool(raw["agent_team"])
        if "workflow" in raw and raw["workflow"] is not None:
            cfg["workflow"] = bool(raw["workflow"])
        elif "tool_workflow" in raw and raw["tool_workflow"] is not None:
            cfg["workflow"] = bool(raw["tool_workflow"])
        elif "workflows" in raw and raw["workflows"] is not None:
            cfg["workflow"] = bool(raw["workflows"])
        if "skills" in raw and raw["skills"] is not None:
            cfg["skills"] = bool(raw["skills"])
        elif "skill" in raw and raw["skill"] is not None:
            cfg["skills"] = bool(raw["skill"])
        if "web" in raw and raw["web"] is not None:
            cfg["web"] = bool(raw["web"])
        if "askUser" in raw and raw["askUser"] is not None:
            cfg["askUser"] = bool(raw["askUser"])
        elif "ask_user" in raw and raw["ask_user"] is not None:
            cfg["askUser"] = bool(raw["ask_user"])
    return cfg


@dataclass
class _PooledDaemon:
    harness: Any
    provider: str
    model: str
    agent_mode: str
    patch_hash: str
    mcp_channel: str
    last_used: float
    reasoning_effort: str | None = None
    approval_requests: bool = False
    enable_user_questions: bool = False
    approval_cb_lock: threading.Lock = field(default_factory=threading.Lock)
    active_approval_cb: Callable[[Any], None] | None = None
    question_cb_lock: threading.Lock = field(default_factory=threading.Lock)
    active_question_cb: Callable[[Any, threading.Event], dict[str, Any]] | None = None
    request_thread: threading.Thread | None = None


def normalize_reasoning_effort(
    raw: str | None,
    spec: ModelEndpointSpec | None = None,
) -> str | None:
    """Приводит выбранный уровень усилия к формату DeepSeek Harness (`low`/`medium`/`high`/`xhigh`/`max`)."""
    aliases = {
        "low": "low",
        "medium": "medium",
        "high": "high",
        "xhigh": "xhigh",
        "extra high": "xhigh",
        "extra_high": "xhigh",
        "extra-high": "xhigh",
        "max": "max",
    }
    clean = aliases.get(str(raw or "").strip().lower(), "")
    if spec is not None:
        levels = tuple(getattr(spec, "thinking_levels", ()) or ())
        if not levels:
            return None
        allowed = {aliases.get(lv.strip().lower(), lv.strip().lower()) for lv in levels}
        if clean and clean in allowed:
            return clean
        def_eff = str(getattr(spec, "default_effort", "") or "").strip().lower()
        return aliases.get(def_eff, def_eff) or None
    return clean or None


def load_dsh_worker_config(
    ta_cfg: TeacherAgentConfig,
    settings: Any = None,
) -> DshWorkerConfig:
    """Загружает настройки DeepSeek Harness (выключен без явного DSH_WORKER_ENABLED=1)."""
    del settings
    dotenv = _call_read_local_dotenv()
    explicit_enabled = _parse_bool_flag(_env_or_dotenv("DSH_WORKER_ENABLED", dotenv))
    enabled = bool(explicit_enabled) if explicit_enabled is not None else False

    profile = _env_or_dotenv("DSH_PROFILE", dotenv) or "sdk"
    dsh_base = _env_or_dotenv("DSH_BASE_URL", dotenv) or _env_or_dotenv("DEEPSEEK_BASE_URL", dotenv)
    base_url = (dsh_base or ta_cfg.base_url).rstrip("/")

    dsh_key = _env_or_dotenv("DSH_API_KEY", dotenv) or _env_or_dotenv("DEEPSEEK_API_KEY", dotenv)
    api_key = dsh_key or ta_cfg.api_key

    explicit_provider = _env_or_dotenv("DSH_PROVIDER", dotenv)
    if explicit_provider:
        provider = explicit_provider
    elif dsh_key and (not base_url or "api.deepseek.com" in base_url.lower()):
        provider = "deepseek-official"
    else:
        provider = "vektor-openai"

    explicit_model = _env_or_dotenv("DSH_MODEL", dotenv)
    if explicit_model:
        model = explicit_model
    elif provider == "deepseek-official":
        model = "deepseek-v4-flash"
    else:
        model = ta_cfg.model

    try:
        conc = int(_env_or_dotenv("DSH_MAX_CONCURRENCY", dotenv) or "2")
    except ValueError:
        conc = 2
    max_concurrency = max(1, min(4, conc))

    try:
        tout = float(_env_or_dotenv("DSH_TIMEOUT_SEC", dotenv) or "120")
    except ValueError:
        tout = 120.0
    timeout_sec = max(10.0, min(240.0, tout))

    return DshWorkerConfig(
        enabled=enabled,
        root_dir=ta_cfg.data_dir / "dsh_worker",
        profile=profile,
        provider=provider,
        model=model,
        base_url=base_url,
        api_key=api_key,
        max_concurrency=max_concurrency,
        timeout_sec=timeout_sec,
    )



def build_sanitized_child_env(
    dsh_home: Path,
    tmp_dir: Path,
    *,
    api_key_env_name: str,
    api_key: str | None,
    extra_env: dict[str, str] | None = None,
    base_environ: dict[str, str] | None = None,
    permission_mode: str = "workspace-write",
) -> dict[str, str]:
    """Зануляет все чувствительные env-переменные процесса перед передачей в `DeepSeekHarness`.

    `HarnessClient.start()` копирует `os.environ` и поверх накладывает `config.env`,
    поэтому все переменные вне строгого allowlist явно сбрасываются в пустую строку.
    """
    src_env = base_environ if base_environ is not None else os.environ
    sanitized: dict[str, str] = {}
    for key in src_env:
        if key not in _SAFE_ENV_KEYS:
            sanitized[key] = ""
    for safe_key in _SAFE_ENV_KEYS:
        if safe_key in src_env and src_env[safe_key]:
            sanitized[safe_key] = src_env[safe_key]
    sanitized["HOME"] = str(dsh_home)
    sanitized["TMPDIR"] = str(tmp_dir)
    sanitized["TMP"] = str(tmp_dir)
    sanitized["TEMP"] = str(tmp_dir)
    sanitized["DSH_HOME"] = str(dsh_home)
    sanitized["DSH_PERMISSION_MODE"] = "read-only" if permission_mode == "read-only" else "workspace-write"
    sanitized["LANG"] = "C.UTF-8"
    sanitized["LC_ALL"] = "C.UTF-8"
    sanitized["NO_COLOR"] = "1"
    if extra_env:
        for k, v in extra_env.items():
            sanitized[str(k)] = str(v)
    if api_key_env_name and api_key:
        sanitized[api_key_env_name] = str(api_key)
    return sanitized



def resolve_dsh_runtime_extra_env(*, enable_web_search: bool = False) -> dict[str, str]:
    """Формирует PATH (.venv + ffmpeg) и пути LibreOffice Kit для подпроцесса DeepSeek Harness."""
    path_parts: list[str] = []
    seen_paths: set[str] = set()

    def _add_dir(raw_dir: str) -> None:
        clean = str(raw_dir or "").strip()
        if clean and clean not in seen_paths:
            seen_paths.add(clean)
            path_parts.append(clean)

    exec_bin_dir = Path(os.path.abspath(sys.executable)).parent
    _add_dir(str(exec_bin_dir))
    _add_dir(str(Path(sys.executable).resolve().parent))
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        _add_dir(entry)
    for extra_bin in ("/opt/homebrew/bin", "/usr/local/bin"):
        if Path(extra_bin).is_dir():
            _add_dir(extra_bin)

    extra: dict[str, str] = {}
    if path_parts:
        extra["PATH"] = os.pathsep.join(path_parts)
    if (exec_bin_dir.parent / "pyvenv.cfg").is_file():
        extra["VIRTUAL_ENV"] = str(exec_bin_dir.parent)

    try:
        from deepseek_harness_runtime import resolve_office_launch_args  # type: ignore[import-not-found]

        node_path, _ = resolve_office_launch_args()
        sidecar_dir = str(Path(node_path).resolve().parent.parent.parent)
        cache_dir = (
            os.environ.get("DSH_RESOURCE_CACHE", "").strip()
            or str(Path.home() / ".cache/deepseek-harness/resources")
        )
        extra["DSH_RESOURCE_CACHE"] = cache_dir
        extra["DSH_OFFICE_SIDECAR"] = sidecar_dir
    except Exception:
        pass
    if enable_web_search:
        dotenv = _call_read_local_dotenv()
        ws_key = _env_or_dotenv("DSH_WEB_SEARCH_API_KEY", dotenv) or _env_or_dotenv("DEEPSEEK_API_KEY", dotenv)
        if ws_key:
            extra["DEEPSEEK_API_KEY"] = ws_key
    return extra


def is_office_kit_ready() -> bool:
    """Проверяет, установлен ли и готов ли к запуску LibreOffice Kit sidecar."""
    try:
        from deepseek_harness_runtime import resolve_office_launch_args  # type: ignore[import-not-found]

        resolve_office_launch_args()
        return True
    except Exception:
        return False



def _route_for_spec(spec: ModelEndpointSpec) -> tuple[str, str, str, str, str, str, dict[str, Any]]:
    prov = str(spec.provider or "").strip().lower()
    via_gw = bool(getattr(spec, "via_gateway", False)) or (
        prov == "gemini" and "generativelanguage.googleapis.com" not in spec.base_url.lower()
    )
    if via_gw:
        return (
            "vektor-newapi",
            "openai-completions",
            spec.base_url.rstrip("/"),
            "DSH_NEW_API_KEY",
            spec.api_key,
            spec.api_model,
            {
                "timeoutMs": 90000,
                "compat": {"supportsStore": False},
            },
        )
    if prov == "gemini":
        base = spec.base_url.rstrip("/")
        if base.endswith("/openai"):
            base = base[: -len("/openai")].rstrip("/")
        return (
            "vektor-gemini",
            "google-generative-ai",
            base,
            "DSH_GEMINI_API_KEY",
            spec.api_key,
            spec.api_model,
            {"timeoutMs": 60000},
        )
    if prov == "gigachat":
        gc_timeout_ms = 10000 if str(spec.id or "").strip().lower() == "gigachat3" else 30000
        return (
            "vektor-gigachat",
            "openai-completions",
            spec.base_url.rstrip("/"),
            "DSH_GIGACHAT_API_KEY",
            spec.api_key,
            spec.api_model,
            {
                "timeoutMs": gc_timeout_ms,
                "maxRetries": 0,
                "compat": {
                    "supportsStore": False,
                    "supportsDeveloperRole": False,
                    "maxTokensField": "max_tokens",
                },
            },
        )
    return (
        "vektor-onekey",
        "openai-completions",
        spec.base_url.rstrip("/"),
        "DSH_ONEKEY_API_KEY",
        spec.api_key,
        spec.api_model,
        {
            "timeoutMs": 90000,
            "compat": {"supportsStore": False},
        },
    )


def resolve_dsh_route(
    ta_cfg: TeacherAgentConfig | None,
    dsh_cfg: DshWorkerConfig,
    model_id: str | None = None,
    *,
    model_spec_override: ModelEndpointSpec | None = None,
) -> tuple[str, str, str, str, str, str, dict[str, Any]]:
    """Возвращает `(dsh_provider, api_kind, base_url, api_key_env, api_key, api_model, extra_cfg)` для модели."""
    clean = str(model_id or "").strip()
    if model_spec_override is not None and clean != "deepseek-harness":
        return _route_for_spec(model_spec_override)
    if clean != "deepseek-harness" and ta_cfg is not None and ta_cfg.model_specs:
        picked: ModelEndpointSpec | None = None
        if clean:
            for spec in ta_cfg.model_specs:
                if clean == spec.id or clean == spec.api_model:
                    picked = spec
                    break
        if picked is None and ta_cfg.default_model_id:
            for spec in ta_cfg.model_specs:
                if ta_cfg.default_model_id == spec.id:
                    picked = spec
                    break
        if picked is None:
            picked = ta_cfg.model_specs[0]
        return _route_for_spec(picked)

    key_env = "DEEPSEEK_API_KEY" if dsh_cfg.provider == "deepseek-official" else "DSH_OPENAI_API_KEY"
    return (
        dsh_cfg.provider,
        "openai-completions",
        dsh_cfg.base_url.rstrip("/"),
        key_env,
        str(dsh_cfg.api_key or ""),
        dsh_cfg.model,
        {"timeoutMs": 90000, "compat": {"supportsStore": False}},
    )


def write_provider_patch(
    session_root: Path,
    cfg: DshWorkerConfig,
    *,
    system_hint: str = "",
    perm_mode: str = "turbo",
) -> Path:
    """Создаёт legacy `provider.patch.yml` для прямого вызова `run_session_turn`."""
    persona = _DEFAULT_SANDBOX_PERSONA
    clean_hint = str(system_hint or "").strip()
    if clean_hint:
        persona = f"{persona}\n\nИнструкции преподавателя:\n{clean_hint[:1500]}"
    review_mode = str(perm_mode or "").strip().lower() == "review"

    lines: list[str] = []
    if cfg.provider != "deepseek-official":
        lines.extend([
            "- id: llm-pi-ai",
            "  config:",
            "    providers:",
            f"      {json.dumps(cfg.provider)}:",
            "        api: openai-completions",
            f"        baseURL: {json.dumps(cfg.base_url)}",
            "        apiKeyEnv: DSH_OPENAI_API_KEY",
            "        models:",
            f"          - id: {json.dumps(cfg.model)}",
            '            input: ["text", "image"]',
        ])
    lines.extend([
        "- id: approval",
        "  config:",
        f"    policy: {'ask' if review_mode else 'never'}",
    ])
    if review_mode:
        lines.extend([
            "- id: permission",
            "  config:",
            "    defaultPreset: read-only",
            "    presets:",
            "      read-only:",
            "        sandbox: read-only",
            "        approval: ask",
            "      workspace-write:",
            "        sandbox: workspace-write",
            "        approval: never",
        ])
    lines.extend([
        "- id: system-prompt",
        "  config:",
        f"    personaPrefix: {json.dumps(persona, ensure_ascii=False)}",
    ])
    patch_path = session_root / "provider.patch.yml"
    patch_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return patch_path


def write_unified_patch(
    session_root: Path,
    *,
    dsh_cfg: DshWorkerConfig,
    ta_cfg: TeacherAgentConfig | None,
    dsh_provider: str,
    api_kind: str,
    base_url: str,
    api_key_env: str,
    api_model: str,
    extra_cfg: dict[str, Any],
    agent_mode: str,
    system_prompt: str,
    perm_mode: str = "turbo",
    work_tools: dict[str, bool] | None = None,
    mcp_url: str | None = None,
    mcp_auth: str | None = None,
    extra_specs: tuple[ModelEndpointSpec, ...] | None = None,
) -> tuple[Path, str]:
    """Создаёт конфигурационный YAML-патч для единого DeepSeek Harness (провайдеры + права + MCP Вектора)."""
    eff_mode = "chat" if str(agent_mode or "").strip().lower() == "chat" else "work"
    review_mode = eff_mode == "work" and str(perm_mode or "").strip().lower() == "review"
    wt = normalize_work_tools(work_tools, eff_mode)
    providers_map: dict[str, dict[str, Any]] = {}

    combined_specs = list(getattr(ta_cfg, "model_specs", ()) or ()) + list(extra_specs or ())
    if combined_specs:
        for spec in combined_specs:
            p_name, p_api, p_base, p_key_env, _, p_model, p_extra = _route_for_spec(spec)
            entry = providers_map.setdefault(
                p_name,
                {
                    "api": p_api,
                    "baseURL": p_base,
                    "apiKeyEnv": p_key_env,
                    "models": [],
                },
            )
            m_obj: dict[str, Any] = {
                "id": p_model,
                "name": spec.name,
                "contextWindow": int(getattr(spec, "context_window", 128_000) or 128_000),
                "input": ["text", "image"],
            }
            t_levels = tuple(getattr(spec, "thinking_levels", ()) or ())
            if t_levels:
                m_obj["reasoningEfforts"] = {lv.strip().lower(): lv.strip().lower() for lv in t_levels if lv.strip()}
            else:
                m_obj["reasoningEfforts"] = False
            if p_extra.get("compat"):
                m_obj["compat"] = p_extra["compat"]
            if not any(existing.get("id") == p_model for existing in entry["models"]):
                entry["models"].append(m_obj)

    if dsh_provider != "deepseek-official":
        active_entry = providers_map.setdefault(
            dsh_provider,
            {
                "api": api_kind,
                "baseURL": base_url,
                "apiKeyEnv": api_key_env,
                "models": [],
            },
        )
        if not any(m.get("id") == api_model for m in active_entry["models"]):
            m_obj = {"id": api_model, "input": ["text", "image"]}
            if extra_cfg.get("compat"):
                m_obj["compat"] = extra_cfg["compat"]
            active_entry["models"].append(m_obj)

    eff_persona = str(system_prompt or "").strip()
    if mcp_url and mcp_auth and wt.get("codeMode", True):
        from .code_mode import build_code_mode_system_prompt

        cm_prompt = build_code_mode_system_prompt(agent_mode=eff_mode)
        if "[Code Mode" not in eff_persona:
            eff_persona = f"{eff_persona}\n\n{cm_prompt}" if eff_persona else cm_prompt

    patches: list[dict[str, Any]] = [
        {
            "id": "approval",
            "config": {"policy": "ask" if review_mode else "never"},
        },
        {
            "id": "permission",
            "config": {
                "defaultPreset": "read-only" if review_mode else "workspace-write",
                "presets": {
                    "read-only": {"sandbox": "read-only", "approval": "ask" if review_mode else "never"},
                    "workspace-write": {"sandbox": "workspace-write", "approval": "never"},
                },
            },
        },
        {
            "id": "system-prompt",
            "config": {"personaPrefix": eff_persona},
        },
    ]

    if providers_map:
        patches.append({"id": "llm-pi-ai", "config": {"providers": providers_map}})

    if extra_cfg.get("maxRetries") is not None:
        patches.append(
            {
                "id": "llm-retry",
                "config": {
                    "maxRetries": int(extra_cfg["maxRetries"]),
                    "initialDelayMs": 200,
                    "maxDelayMs": 500,
                },
            }
        )

    disabled_always = [
        "tool-pwsh",
        # Нативные tool-jobs / tool-schedule живут только в эфемерном демоне песочницы;
        # постоянные cron-расписания и фоновые задачи реализованы на бэкенде через mcp-vektor.
        "tool-jobs",
        "tool-schedule",
        "tool-plugin-manager",
        "present",
    ]
    disabled_list = list(disabled_always)
    if eff_mode == "chat":
        disabled_list.extend(["tool-goal", "tool-todo", "tool-working-directory"])
    if not wt["mcpResources"]:
        disabled_list.append("mcp-resources")
    if not wt["subagent"]:
        disabled_list.append("tool-subagent")
    if not wt["subagentFork"]:
        disabled_list.append("tool-subagent-fork")
    if not wt["subagent"] and not wt["subagentFork"] and not wt["agentTeam"]:
        disabled_list.append("tool-subagent-control")
    if wt["agentTeam"]:
        patches.append({"id": "agent-team", "config": {"defaultEnabled": True}})
    else:
        disabled_list.append("tool-agent-team")
    if not wt["workflow"]:
        disabled_list.append("tool-workflow")
    if wt["skills"]:
        skill_dirs = [str(BUILTIN_TEACHER_SKILLS_DIR)] if BUILTIN_TEACHER_SKILLS_DIR.is_dir() else []
        patches.append(
            {
                "id": "skill-filesystem",
                "config": {
                    "customSkillDirs": skill_dirs,
                    "includeDefaultRoots": True,
                    "watch": False,
                },
            }
        )
    else:
        disabled_list.extend(["tool-skill", "skill-filesystem"])
    if not wt["web"]:
        disabled_list.append("tool-web")
    if not wt["askUser"]:
        disabled_list.append("tool-ask-user")
    for tid in disabled_list:
        patches.append({"id": tid, "disabled": True})

    if mcp_url and mcp_auth:
        patches.append(
            {
                "insert": [
                    {
                        "id": "mcp-vektor",
                        "name": "@deepseek-ai/dsh-mcp-client",
                        "config": {
                            "transport": "streamable-http",
                            "serverName": "vektor",
                            "url": mcp_url,
                            "headers": {"Authorization": mcp_auth},
                            "toolCallTimeoutMs": 60000 if wt.get("codeMode", True) else 45000,
                            "startupTimeoutMs": 12000,
                            "failOnStartupError": True,
                        },
                    }
                ]
            }
        )

    serialized = json.dumps(patches, ensure_ascii=False, indent=2)
    patch_hash = hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:16]
    patch_path = session_root / f"unified.{eff_mode}.patch.json"
    patch_path.write_text(serialized + "\n", encoding="utf-8")
    return patch_path, patch_hash

