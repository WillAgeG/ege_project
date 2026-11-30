"""Изолированный и единый агентский движок на базе `deepseek-harness-sdk` (DeepSeek Harness / Cordis)."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from dataclasses import dataclass
import hashlib
from importlib.metadata import PackageNotFoundError, version as pkg_version
import json
import os
from pathlib import Path
import re
import shutil
import threading
import time
from typing import Any, Callable
import uuid

from ..ai import extract_json
from .activity_trace import (
    VEKTOR_MCP_TOOL_NAMES,
    WorkspaceDiffTracker,
    _ext_from_file,
    build_dsh_tool_call_step,
    build_mcp_tool_step,
    strip_mcp_prefix,
)
from .config import ModelEndpointSpec, TeacherAgentConfig, _env_or_dotenv, _read_local_dotenv
from .dsh_mcp_bridge import DshTurnContext, VektorMcpHttpBridge

try:
    from deepseek_harness import DeepSeekHarness, SdkProtocolError  # type: ignore[import-not-found]
    _DSH_INSTALLED = True
except ImportError:  # pragma: no cover - фоллбэк без опционального пакета
    DeepSeekHarness = None  # type: ignore[assignment,misc]

    class SdkProtocolError(RuntimeError):  # type: ignore[no-redef]
        pass

    _DSH_INSTALLED = False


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
_SESSION_SLUG_RE = re.compile(r"^[A-Za-z0-9_-]{1,48}$")
_MAX_STAGED_FILES = 12
_MAX_FILE_BYTES = 256 * 1024
_MAX_TOTAL_BYTES = 1024 * 1024
_MAX_BINARY_STAGED_FILES = 4
_MAX_BINARY_FILE_BYTES = 8 * 1024 * 1024
_MAX_BINARY_TOTAL_BYTES = 16 * 1024 * 1024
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
    timeout_sec: float = 60.0
    initialize_timeout_sec: float = 30.0
    max_tokens: int = 4096

    @property
    def ready(self) -> bool:
        return bool(self.enabled and _DSH_INSTALLED and self.api_key)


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
    """Загружает настройки DeepSeek Harness (в prod выключен без DSH_WORKER_ENABLED=1)."""
    dotenv = _read_local_dotenv()
    explicit_enabled = _parse_bool_flag(_env_or_dotenv("DSH_WORKER_ENABLED", dotenv))
    if explicit_enabled is not None:
        enabled = explicit_enabled
    elif settings is not None and hasattr(settings, "dev_demo_mode"):
        enabled = bool(settings.dev_demo_mode)
    else:
        enabled = _parse_bool_flag(_env_or_dotenv("DEV_DEMO_MODE", dotenv)) is True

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
        tout = float(_env_or_dotenv("DSH_TIMEOUT_SEC", dotenv) or "60")
    except ValueError:
        tout = 60.0
    timeout_sec = max(10.0, min(180.0, tout))

    return DshWorkerConfig(
        enabled=enabled,
        root_dir=ta_cfg.db_path.parent / "dsh_worker",
        profile=profile,
        provider=provider,
        model=model,
        base_url=base_url,
        api_key=api_key,
        max_concurrency=max_concurrency,
        timeout_sec=timeout_sec,
    )


def _owner_slug(owner_id: str) -> str:
    clean = str(owner_id or "demo-teacher").strip() or "demo-teacher"
    return hashlib.sha256(clean.encode("utf-8")).hexdigest()[:16]


def _session_slug(session_id: str) -> str:
    raw = str(session_id or "").strip()
    if _SESSION_SLUG_RE.match(raw):
        return raw
    return f"s-{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16]}" if raw else f"s-{uuid.uuid4().hex[:12]}"


def session_paths(
    root_dir: Path,
    owner_id: str,
    session_id: str,
) -> tuple[Path, Path, Path, Path]:
    """Возвращает изолированные каталоги `(session_root, dsh_home, workspace, tmp_dir)`."""
    root_res = root_dir.resolve()
    sess_root = (root_res / "owners" / _owner_slug(owner_id) / "sessions" / _session_slug(session_id)).resolve()
    if not sess_root.is_relative_to(root_res):
        raise ValueError("Некорректный путь сессии песочницы.")
    dsh_home = sess_root / "dsh_home"
    workspace = sess_root / "workspace"
    tmp_dir = sess_root / "tmp"
    return sess_root, dsh_home, workspace, tmp_dir


def _resolve_safe_stage_path(ws_res: Path, raw_name: str) -> tuple[str, Path] | None:
    if "\x00" in str(raw_name):
        return None
    clean_name = Path(str(raw_name or "").replace("\\", "/")).name.strip()
    if not clean_name or clean_name in {".", ".."} or clean_name.startswith("."):
        return None
    clean_name = re.sub(r"[^A-Za-zА-Яа-яЁё0-9._-]", "_", clean_name)[:120]
    if not clean_name or clean_name in {".", ".."}:
        return None
    target = (ws_res / clean_name).resolve()
    if target.parent != ws_res or target.is_symlink():
        return None
    return clean_name, target


def stage_workspace_files(
    workspace: Path,
    files: dict[str, str] | None,
    *,
    overwrite: bool = True,
) -> list[str]:
    """Безопасно раскладывает до 12 текстовых/кодовых файлов в песочницу (без traversal и симлинков)."""
    if not files:
        return []
    ws_res = workspace.resolve()
    ws_res.mkdir(parents=True, exist_ok=True)
    staged: list[str] = []
    total_bytes = 0
    for raw_name, raw_content in files.items():
        if len(staged) >= _MAX_STAGED_FILES:
            break
        resolved = _resolve_safe_stage_path(ws_res, raw_name)
        if resolved is None:
            continue
        clean_name, target = resolved
        if not overwrite and target.exists():
            staged.append(clean_name)
            continue
        encoded = str(raw_content or "").encode("utf-8", errors="replace")
        if len(encoded) > _MAX_FILE_BYTES:
            encoded = encoded[:_MAX_FILE_BYTES]
        if total_bytes + len(encoded) > _MAX_TOTAL_BYTES:
            break
        target.write_bytes(encoded)
        total_bytes += len(encoded)
        staged.append(clean_name)
    return sorted(staged)


def stage_workspace_binary_files(
    workspace: Path,
    files: dict[str, bytes] | None,
    *,
    overwrite: bool = True,
) -> list[str]:
    """Безопасно раскладывает до 4 бинарных изображений в песочницу (без traversal и симлинков)."""
    if not files:
        return []
    ws_res = workspace.resolve()
    ws_res.mkdir(parents=True, exist_ok=True)
    staged: list[str] = []
    total_bytes = 0
    for raw_name, raw_content in files.items():
        if len(staged) >= _MAX_BINARY_STAGED_FILES:
            break
        resolved = _resolve_safe_stage_path(ws_res, raw_name)
        if resolved is None:
            continue
        clean_name, target = resolved
        if not overwrite and target.exists():
            staged.append(clean_name)
            continue
        payload = bytes(raw_content or b"")
        if not payload or len(payload) > _MAX_BINARY_FILE_BYTES:
            continue
        if total_bytes + len(payload) > _MAX_BINARY_TOTAL_BYTES:
            break
        target.write_bytes(payload)
        total_bytes += len(payload)
        staged.append(clean_name)
    return sorted(staged)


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
    if api_key_env_name and api_key:
        sanitized[api_key_env_name] = str(api_key)
    if extra_env:
        for k, v in extra_env.items():
            sanitized[str(k)] = str(v)
    return sanitized


def _route_for_spec(spec: ModelEndpointSpec) -> tuple[str, str, str, str, str, str, dict[str, Any]]:
    prov = str(spec.provider or "").strip().lower()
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
            {"timeoutMs": 30000},
        )
    if prov == "gigachat":
        return (
            "vektor-gigachat",
            "openai-completions",
            spec.base_url.rstrip("/"),
            "DSH_GIGACHAT_API_KEY",
            spec.api_key,
            spec.api_model,
            {
                "timeoutMs": 10000,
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
            "timeoutMs": 45000,
            "compat": {"supportsStore": False},
        },
    )


def resolve_dsh_route(
    ta_cfg: TeacherAgentConfig | None,
    dsh_cfg: DshWorkerConfig,
    model_id: str | None = None,
) -> tuple[str, str, str, str, str, str, dict[str, Any]]:
    """Возвращает `(dsh_provider, api_kind, base_url, api_key_env, api_key, api_model, extra_cfg)` для модели."""
    clean = str(model_id or "").strip()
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
        {"timeoutMs": 45000, "compat": {"supportsStore": False}},
    )


def write_provider_patch(
    session_root: Path,
    cfg: DshWorkerConfig,
    *,
    system_hint: str = "",
) -> Path:
    """Создаёт legacy `provider.patch.yml` для прямого вызова `run_session_turn`."""
    persona = _DEFAULT_SANDBOX_PERSONA
    clean_hint = str(system_hint or "").strip()
    if clean_hint:
        persona = f"{persona}\n\nИнструкции преподавателя:\n{clean_hint[:1500]}"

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
        ])
    lines.extend([
        "- id: approval",
        "  config:",
        "    policy: never",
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
    mcp_url: str | None = None,
    mcp_auth: str | None = None,
) -> tuple[Path, str]:
    """Создаёт конфигурационный YAML-патч для единого DeepSeek Harness (провайдеры + права + MCP Вектора)."""
    eff_mode = "chat" if str(agent_mode or "").strip().lower() == "chat" else "work"
    providers_map: dict[str, dict[str, Any]] = {}

    if ta_cfg is not None and ta_cfg.model_specs:
        for spec in ta_cfg.model_specs:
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
            m_obj = {"id": api_model}
            if extra_cfg.get("compat"):
                m_obj["compat"] = extra_cfg["compat"]
            active_entry["models"].append(m_obj)

    patches: list[dict[str, Any]] = [
        {
            "id": "approval",
            "config": {"policy": "never"},
        },
        {
            "id": "permission",
            "config": {
                "defaultPreset": "read-only" if eff_mode == "chat" else "workspace-write",
                "presets": {
                    "read-only": {"sandbox": "read-only", "approval": "never"},
                    "workspace-write": {"sandbox": "workspace-write", "approval": "never"},
                },
            },
        },
        {
            "id": "system-prompt",
            "config": {"personaPrefix": system_prompt},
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

    disabled_always = (
        "tool-pwsh",
        "tool-jobs",
        "tool-web",
        "tool-office",
        "skill-office",
        "tool-subagent",
        "tool-subagent-fork",
        "tool-subagent-control",
        "tool-agent-team",
        "tool-workflow",
        "tool-schedule",
        "tool-ask-user",
        "tool-plugin-manager",
        "tool-skill",
        "skill-filesystem",
        "mcp-resources",
        "present",
    )
    disabled_chat_only = ("tool-bash", "tool-fs", "tool-fs-search", "tool-goal", "tool-todo", "tool-working-directory")
    to_disable = disabled_always + (disabled_chat_only if eff_mode == "chat" else ())
    for tid in to_disable:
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
                            "toolCallTimeoutMs": 45000,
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


MODEL_PRICE_PER_1M_USD: dict[str, tuple[float, float, float]] = {
    # (uncached_input_usd, cache_read_usd, output_usd)
    "gigachat3": (0.0, 0.0, 0.0),
    "ai-sage/gigachat3-10b-a1.8b": (0.0, 0.0, 0.0),
    "deepseek-flash": (0.22, 0.0045, 0.90),
    "deepseek-v4-pro": (0.99, 0.033, 2.97),
    "claude-haiku-5-5": (0.10, 0.01, 0.50),
    "claude-sonnet-5-5": (2.00, 0.10, 10.00),
    "claude-opus-5-5": (4.00, 0.20, 20.00),
    "claude-fable-5-2": (8.00, 0.20, 40.00),
    "gpt-6-luna": (0.10, 0.01, 0.50),
    "gpt-6.1-sol": (2.00, 0.10, 10.00),
    "gpt-6-astra": (10.00, 0.50, 50.00),
    "gemini-3.5-flash-lite": (0.10, 0.01, 0.40),
    "gemini-3.1-flash-lite": (0.10, 0.01, 0.40),
    "gemini-3-flash-preview": (0.75, 0.075, 3.75),
}


def _normalize_usage_dict(raw: dict[str, Any] | None, *, default_steps: int = 1) -> dict[str, Any]:
    u = raw if isinstance(raw, dict) else {}
    inp = max(0, int(u.get("inputTokens") or u.get("input_tokens") or 0))
    cread = max(0, int(u.get("cacheReadTokens") or u.get("cache_read_tokens") or 0))
    cwrite = max(0, int(u.get("cacheWriteTokens") or u.get("cache_write_tokens") or 0))
    out = max(0, int(u.get("outputTokens") or u.get("output_tokens") or 0))
    tot = max(0, int(u.get("totalTokens") or u.get("total_tokens") or (inp + cread + cwrite + out)))
    steps = max(0, int(u.get("steps") or (default_steps if tot > 0 else 0)))
    denom = inp + cread + cwrite
    hit_pct = round((cread / denom) * 100.0, 1) if denom > 0 else 0.0
    return {
        "steps": steps,
        "inputTokens": inp,
        "cacheReadTokens": cread,
        "cacheWriteTokens": cwrite,
        "outputTokens": out,
        "totalTokens": tot,
        "cacheHitPct": hit_pct,
    }


def _extract_dsh_usage(events: list[Any]) -> dict[str, Any]:
    steps = 0
    inp = 0
    cread = 0
    cwrite = 0
    out = 0
    tot = 0
    for ev in events:
        if not isinstance(ev, dict) or ev.get("type") != "assistant/message":
            continue
        data = ev.get("data")
        if not isinstance(data, dict):
            continue
        u = data.get("usage")
        if not isinstance(u, dict):
            msg = data.get("message")
            u = msg.get("usage") if isinstance(msg, dict) else None
        if not isinstance(u, dict):
            continue
        steps += 1
        s_in = max(0, int(u.get("inputTokens") or 0))
        s_cr = max(0, int(u.get("cacheReadTokens") or 0))
        s_cw = max(0, int(u.get("cacheWriteTokens") or 0))
        s_out = max(0, int(u.get("outputTokens") or 0))
        s_tot = max(0, int(u.get("totalTokens") or (s_in + s_cr + s_cw + s_out)))
        inp += s_in
        cread += s_cr
        cwrite += s_cw
        out += s_out
        tot += s_tot
    denom = inp + cread + cwrite
    hit_pct = round((cread / denom) * 100.0, 1) if denom > 0 else 0.0
    return {
        "steps": steps,
        "inputTokens": inp,
        "cacheReadTokens": cread,
        "cacheWriteTokens": cwrite,
        "outputTokens": out,
        "totalTokens": tot,
        "cacheHitPct": hit_pct,
    }


def estimate_usage_cost(model_id: str | None, usage: dict[str, Any] | None) -> tuple[float, float]:
    """Оценивает себестоимость запроса в USD и RUB по тарифам вход/кэш/выход за 1M токенов."""
    u = usage if isinstance(usage, dict) else {}
    key = str(model_id or "").strip().lower()
    in_p, cr_p, out_p = MODEL_PRICE_PER_1M_USD.get(key, (0.50, 0.05, 1.50))
    inp = max(0, int(u.get("inputTokens") or 0))
    cread = max(0, int(u.get("cacheReadTokens") or 0))
    cwrite = max(0, int(u.get("cacheWriteTokens") or 0))
    out = max(0, int(u.get("outputTokens") or 0))
    cost_usd = ((inp + cwrite) * in_p + cread * cr_p + out * out_p) / 1_000_000.0
    try:
        usd_rub = float(os.environ.get("USD_RUB_RATE", "95.0") or "95.0")
    except ValueError:
        usd_rub = 95.0
    return round(cost_usd, 6), round(cost_usd * usd_rub, 4)


def _extract_dsh_error(events: list[Any], final_text: str) -> str:
    for ev in reversed(events):
        data = ev.get("data") if isinstance(ev, dict) else None
        if not isinstance(data, dict):
            continue
        reason = data.get("reason")
        if isinstance(reason, dict):
            err_obj = reason.get("error") or reason.get("failure")
            if isinstance(err_obj, dict) and err_obj.get("message"):
                return str(err_obj["message"])
    if final_text:
        return final_text
    return ""


def _tool_status_label(tool_name: str) -> str:
    clean = str(tool_name or "").strip().lower()
    if "get_schedule" in clean:
        return "Проверяю расписание…"
    if "gdrive" in clean:
        return "Обращаюсь к Google Drive…"
    if "github" in clean:
        return "Обращаюсь к GitHub…"
    if any(k in clean for k in ("rag_search", "search_materials", "search_courses")):
        return "Ищу в курсах…"
    if any(k in clean for k in ("prepare_assignment", "create_draft", "prepare_presentation", "publish", "announcement")):
        return "Готовлю материалы…"
    if any(k in clean for k in ("bash", "shell", "write", "edit", "read", "glob", "grep")):
        return "Работаю в песочнице…"
    return "Выполняю шаг…"


def _emit_status_event(
    cb: Callable[[dict[str, Any]], None] | None,
    *,
    stage: str,
    label: str,
    tool_name: str = "",
) -> None:
    if cb is None:
        return
    try:
        ev: dict[str, Any] = {"type": "status", "stage": stage, "label": label}
        if tool_name:
            ev["toolName"] = tool_name
        cb(ev)
    except Exception:
        pass


def _emit_step_event(
    cb: Callable[[dict[str, Any]], None] | None,
    step: dict[str, Any] | None,
) -> None:
    if cb is None or not isinstance(step, dict):
        return
    try:
        cb({"type": "step", "step": step})
    except Exception:
        pass


def _emit_checklist_event(
    cb: Callable[[dict[str, Any]], None] | None,
    items: list[dict[str, str]] | None,
) -> None:
    if cb is None or not items:
        return
    try:
        cb({"type": "checklist", "items": items})
    except Exception:
        pass


def _make_dsh_notif_handler(
    *,
    on_event: Callable[[dict[str, Any]], None] | None,
    workspace: Path,
    skip_vektor_mcp: bool = True,
) -> Callable[[Any], None] | None:
    if on_event is None:
        return None
    ws_tracker = WorkspaceDiffTracker(workspace)
    call_steps: dict[str, dict[str, Any]] = {}
    call_t0: dict[str, float] = {}

    def _on_notif(notif: Any) -> None:
        try:
            payload = getattr(notif, "payload", None)
            ev = payload.get("event") if isinstance(payload, dict) else None
            if not isinstance(ev, dict):
                return
            ev_type = str(ev.get("type") or "")
            low_type = ev_type.lower()
            data = ev.get("data") if isinstance(ev.get("data"), dict) else {}

            if ev_type == "step/start":
                _emit_status_event(on_event, stage="thinking", label="Думаю…")
                return

            if ev_type == "todo/write":
                raw_todos = data.get("todos") or data.get("items") or data.get("steps")
                if isinstance(raw_todos, list):
                    from .activity_trace import _extract_todos_list
                    chk = _extract_todos_list({"todos": raw_todos})
                    _emit_checklist_event(on_event, chk)
                return

            if ev_type == "tool/result" or ("tool" in low_type and "result" in low_type):
                msg = data.get("message") if isinstance(data.get("message"), dict) else {}
                src = msg.get("source") if isinstance(msg.get("source"), dict) else {}
                call_id = str(
                    src.get("callId")
                    or msg.get("toolCallId")
                    or data.get("callId")
                    or data.get("subCallId")
                    or ""
                )
                is_err = bool(msg.get("isError") or data.get("isError"))
                changes = ws_tracker.scan_changes()
                matched_files: set[str] = set()
                prev_step = call_steps.get(call_id)
                if prev_step is not None:
                    dur_ms = max(1, int(round((time.monotonic() - call_t0.get(call_id, time.monotonic())) * 1000)))
                    done_step = dict(prev_step)
                    done_step["status"] = "error" if is_err else "done"
                    done_step["durationMs"] = dur_ms
                    step_file = str(done_step.get("file") or "")
                    for ch in changes:
                        if ch["file"] == step_file or (
                            step_file and ch["file"].rsplit("/", 1)[-1] == step_file.rsplit("/", 1)[-1]
                        ):
                            matched_files.add(ch["file"])
                            if ch.get("diff"):
                                done_step["diff"] = ch["diff"]
                                done_step["added"] = ch["added"]
                                done_step["removed"] = ch["removed"]
                            if ch.get("lineRange") and not done_step.get("lineRange"):
                                done_step["lineRange"] = ch["lineRange"]
                            if ch.get("ext") and not done_step.get("ext"):
                                done_step["ext"] = ch["ext"]
                    call_steps[call_id] = done_step
                    _emit_step_event(on_event, done_step)

                for idx, ch in enumerate(changes):
                    if ch["file"] in matched_files:
                        continue
                    ws_step = {
                        "id": f"ws-{call_id or 'ch'}-{idx + 1}",
                        "kind": ch["kind"],
                        "status": "done",
                        "title": "Запись" if ch["kind"] == "write" else "Правка",
                        "target": ch["file"],
                        "file": ch["file"],
                        "ext": ch.get("ext") or _ext_from_file(ch["file"]),
                        "lineRange": ch.get("lineRange") or "",
                        "summary": "",
                        "diff": ch.get("diff") or [],
                        "added": ch.get("added") or 0,
                        "removed": ch.get("removed") or 0,
                    }
                    _emit_step_event(on_event, ws_step)
                return

            if ev_type == "tool/call" or ("tool" in low_type and "result" not in low_type):
                tname = str(
                    data.get("name") or data.get("toolName") or data.get("tool") or ""
                )
                call_id = str(
                    data.get("callId") or data.get("id") or data.get("subCallId") or f"dsh-{len(call_steps) + 1}"
                )
                stripped = strip_mcp_prefix(tname)
                if skip_vektor_mcp and stripped in VEKTOR_MCP_TOOL_NAMES:
                    # Для MCP Вектора подробный шаг с результатом и превью эмитит attach_vektor_mcp.
                    return
                raw_args = data.get("arguments") or data.get("input") or data.get("args")
                step, chk = build_dsh_tool_call_step(call_id, tname, raw_args, ws_tracker=ws_tracker)
                if chk:
                    _emit_checklist_event(on_event, chk)
                if step:
                    call_steps[call_id] = step
                    call_t0[call_id] = time.monotonic()
                    _emit_step_event(on_event, step)
                    _emit_status_event(
                        on_event,
                        stage="tool",
                        label=str(step.get("label") or _tool_status_label(tname)),
                        tool_name=tname,
                    )
                else:
                    _emit_status_event(
                        on_event,
                        stage="tool",
                        label=_tool_status_label(tname),
                        tool_name=tname,
                    )
        except Exception:
            pass

    return _on_notif


class DshSandboxWorker:
    """Единый пул DeepSeek Harness (`deepseek-harness-sdk`) для чата, песочницы и проверки ДЗ."""

    def __init__(
        self,
        config: DshWorkerConfig,
        *,
        runner_fn: Callable[..., dict[str, Any]] | None = None,
    ) -> None:
        self.config = config
        self._runner_fn = runner_fn
        self._sem_loop: asyncio.AbstractEventLoop | None = None
        self._sem: asyncio.Semaphore | None = None
        self._active_jobs = 0
        self._closed = False
        self._pool_lock = threading.Lock()
        self._session_locks: dict[str, threading.Lock] = {}
        self._daemons: OrderedDict[str, _PooledDaemon] = OrderedDict()
        self._mcp_bridge: VektorMcpHttpBridge | None = None

    def attach_vektor_mcp(self, tools: Any, orchestrator: Any) -> None:
        """Привязывает единый MCP-мост к исполнителю инструментов оркестратора."""
        del tools

        def _exec(tname: str, targs: dict[str, Any], ctx: DshTurnContext) -> dict[str, Any]:
            on_ev = getattr(ctx, "on_event", None)
            step_id = f"mcp-{uuid.uuid4().hex[:8]}"
            t0 = time.monotonic()
            start_step = build_mcp_tool_step(step_id, tname, targs, status="running")
            _emit_step_event(on_ev, start_step)
            _emit_status_event(
                on_ev,
                stage="tool",
                label=str(start_step.get("label") or _tool_status_label(tname)),
                tool_name=tname,
            )
            res = orchestrator.execute_enriched_tool(
                tname,
                targs,
                owner_id=ctx.owner_id,
                message=ctx.message,
                selected_course=ctx.selected_course,
                active_draft_id=ctx.active_draft_id,
                agent_mode=ctx.agent_mode,
                session_memory=ctx.session_memory,
                request_id=ctx.request_id,
                trace_id=ctx.trace_id,
                now_date=ctx.now_date,
                project_context=ctx.project_context,
                artifacts=ctx.artifacts,
            )
            dur_ms = max(1, int(round((time.monotonic() - t0) * 1000)))
            st = "done" if (not isinstance(res, dict) or res.get("ok", True)) else "error"
            done_step = build_mcp_tool_step(
                step_id,
                tname,
                targs,
                status=st,
                result=res if isinstance(res, dict) else None,
                duration_ms=dur_ms,
            )
            _emit_step_event(on_ev, done_step)
            return res

        if self._mcp_bridge is None:
            self._mcp_bridge = VektorMcpHttpBridge(tool_executor=_exec)
        else:
            self._mcp_bridge.set_tool_executor(_exec)

    def _get_session_lock(self, key: str) -> threading.Lock:
        with self._pool_lock:
            lk = self._session_locks.get(key)
            if lk is None:
                lk = threading.Lock()
                self._session_locks[key] = lk
            return lk

    def _get_semaphore(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        if self._sem is None or self._sem_loop is not loop:
            self._sem = asyncio.Semaphore(self.config.max_concurrency)
            self._sem_loop = loop
        return self._sem

    def is_unified_ready(self, ta_cfg: TeacherAgentConfig | None = None, model_id: str | None = None) -> bool:
        """Проверяет, готов ли DeepSeek Harness обслуживать данный запрос и модель."""
        if self._closed or not self.config.enabled:
            return False
        if not _DSH_INSTALLED and self._runner_fn is None:
            return False
        _, _, _, _, key, _, _ = resolve_dsh_route(ta_cfg, self.config, model_id)
        return bool(key)

    def has_persisted_session(self, owner_id: str, session_id: str) -> bool:
        try:
            sess_root, _, _, _ = session_paths(self.config.root_dir, owner_id, session_id)
        except ValueError:
            return False
        return (sess_root / ".dsh_session_ready").exists()

    def status(self) -> dict[str, Any]:
        with self._pool_lock:
            warm_daemons = len(self._daemons)
        return {
            "installed": _DSH_INSTALLED,
            "sdkVersion": _dsh_sdk_version(),
            "enabled": self.config.enabled,
            "ready": bool((_DSH_INSTALLED or self._runner_fn is not None) and self.config.enabled and self.config.api_key),
            "unifiedHarness": True,
            "mcpAttached": self._mcp_bridge is not None,
            "warmDaemons": warm_daemons,
            "profile": self.config.profile,
            "provider": self.config.provider,
            "model": self.config.model,
            "baseUrlConfigured": bool(self.config.base_url),
            "maxConcurrency": self.config.max_concurrency,
            "activeJobs": self._active_jobs,
            "rootDir": str(self.config.root_dir),
        }

    def _drop_daemon(self, key: str) -> None:
        with self._pool_lock:
            daemon = self._daemons.pop(key, None)
        if daemon is not None:
            if self._mcp_bridge is not None and daemon.mcp_channel:
                self._mcp_bridge.unregister_channel(daemon.mcp_channel)
            try:
                daemon.harness.close()
            except Exception:
                pass

    def _acquire_daemon(
        self,
        *,
        pool_key: str,
        session_slug: str,
        dsh_home: Path,
        workspace: Path,
        tmp_dir: Path,
        dsh_provider: str,
        dsh_model: str,
        reasoning_effort: str | None = None,
        api_key_env: str,
        api_key: str,
        agent_mode: str,
        patch_path: Path,
        patch_hash: str,
        mcp_channel: str,
        initialize_timeout_sec: float,
        request_timeout_sec: float,
    ) -> tuple[_PooledDaemon, bool]:
        """Возвращает прогретый демон из LRU-пула или поднимает новый с `resume_session` при смене модели."""
        evicted: list[_PooledDaemon] = []
        with self._pool_lock:
            existing = self._daemons.get(pool_key)
            if existing is not None:
                if (
                    existing.provider == dsh_provider
                    and existing.model == dsh_model
                    and existing.reasoning_effort == reasoning_effort
                    and existing.agent_mode == agent_mode
                    and existing.patch_hash == patch_hash
                ):
                    existing.last_used = time.monotonic()
                    self._daemons.move_to_end(pool_key)
                    return existing, False
                self._daemons.pop(pool_key, None)
                evicted.append(existing)
            while len(self._daemons) >= _MAX_POOLED_DAEMONS:
                _, old_d = self._daemons.popitem(last=False)
                evicted.append(old_d)

        for old_d in evicted:
            if self._mcp_bridge is not None and old_d.mcp_channel and old_d.mcp_channel != mcp_channel:
                self._mcp_bridge.unregister_channel(old_d.mcp_channel)
            try:
                old_d.harness.close()
            except Exception:
                pass

        child_env = build_sanitized_child_env(
            dsh_home,
            tmp_dir,
            api_key_env_name=api_key_env,
            api_key=api_key,
            permission_mode="read-only" if agent_mode == "chat" else "workspace-write",
        )
        harness = DeepSeekHarness(
            dsh_home=str(dsh_home),
            cwd=str(workspace),
            profile=self.config.profile,
            patches=(str(patch_path),),
            provider=dsh_provider,
            model=dsh_model,
            reasoning_effort=reasoning_effort,
            max_tokens=self.config.max_tokens,
            env=child_env,
            initialize_timeout_seconds=initialize_timeout_sec,
            request_timeout_seconds=request_timeout_sec,
            shutdown_timeout_seconds=1.5,
        )
        harness.start()
        daemon = _PooledDaemon(
            harness=harness,
            provider=dsh_provider,
            model=dsh_model,
            agent_mode=agent_mode,
            patch_hash=patch_hash,
            mcp_channel=mcp_channel,
            last_used=time.monotonic(),
            reasoning_effort=reasoning_effort,
        )
        with self._pool_lock:
            self._daemons[pool_key] = daemon
            self._daemons.move_to_end(pool_key)
        return daemon, True

    def _run_unified_sync_turn(
        self,
        *,
        owner_id: str,
        session_id: str,
        session_root: Path,
        dsh_home: Path,
        workspace: Path,
        tmp_dir: Path,
        session_slug: str,
        prompt: str,
        system_prompt: str,
        agent_mode: str,
        dsh_provider: str,
        api_kind: str,
        base_url: str,
        api_key_env: str,
        api_key: str,
        api_model: str,
        extra_cfg: dict[str, Any],
        ta_cfg: TeacherAgentConfig | None,
        turn_ctx: DshTurnContext | None,
        timeout_sec: float,
        reasoning_effort: str | None = None,
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        pool_key = f"{_owner_slug(owner_id)}:{session_slug}"
        mcp_channel = f"{_owner_slug(owner_id)}-{session_slug}"
        eff_mode = "chat" if str(agent_mode or "").strip().lower() == "chat" else "work"
        mcp_url: str | None = None
        mcp_auth: str | None = None
        if self._mcp_bridge is not None and turn_ctx is not None:
            mcp_url = self._mcp_bridge.register_channel(mcp_channel, eff_mode)
            mcp_auth = self._mcp_bridge.auth_header()

        patch_path, patch_hash = write_unified_patch(
            session_root,
            dsh_cfg=self.config,
            ta_cfg=ta_cfg,
            dsh_provider=dsh_provider,
            api_kind=api_kind,
            base_url=base_url,
            api_key_env=api_key_env,
            api_model=api_model,
            extra_cfg=extra_cfg,
            agent_mode=eff_mode,
            system_prompt=system_prompt,
            mcp_url=mcp_url,
            mcp_auth=mcp_auth,
        )
        marker_file = session_root / ".dsh_session_ready"

        if self._runner_fn is not None:
            child_env = build_sanitized_child_env(
                dsh_home,
                tmp_dir,
                api_key_env_name=api_key_env,
                api_key=api_key,
                permission_mode="read-only" if eff_mode == "chat" else "workspace-write",
            )
            if self._mcp_bridge is not None and turn_ctx is not None:
                self._mcp_bridge.set_turn_context(mcp_channel, turn_ctx)
            try:
                res = self._runner_fn(
                    config=self.config,
                    session_root=session_root,
                    dsh_home=dsh_home,
                    workspace=workspace,
                    tmp_dir=tmp_dir,
                    session_slug=session_slug,
                    prompt=prompt,
                    system_hint=system_prompt,
                    agent_mode=eff_mode,
                    provider=dsh_provider,
                    model=api_model,
                    reasoning_effort=reasoning_effort,
                    base_url=base_url,
                    mcp_url=mcp_url,
                    mcp_auth=mcp_auth,
                    patch_path=patch_path,
                    env=child_env,
                    resume=marker_file.exists(),
                    timeout_sec=timeout_sec,
                    turn_ctx=turn_ctx,
                )
            finally:
                if self._mcp_bridge is not None:
                    self._mcp_bridge.set_turn_context(mcp_channel, None)
            if res.get("ok") and str(prompt).strip() != "/compact":
                marker_file.write_text("1", encoding="utf-8")
            if "usage" not in res:
                res["usage"] = _normalize_usage_dict(None, default_steps=0)
            else:
                res["usage"] = _normalize_usage_dict(res.get("usage"))
            return res

        if DeepSeekHarness is None:
            return {"ok": False, "error": "Пакет deepseek-harness-sdk не установлен."}

        sess_lock = self._get_session_lock(pool_key)
        t0 = time.monotonic()
        with sess_lock:
            if self._mcp_bridge is not None and turn_ctx is not None:
                self._mcp_bridge.set_turn_context(mcp_channel, turn_ctx)
            try:
                req_timeout = float(extra_cfg.get("timeoutMs", 45000)) / 1000.0 + 10.0
                daemon, started_fresh = self._acquire_daemon(
                    pool_key=pool_key,
                    session_slug=session_slug,
                    dsh_home=dsh_home,
                    workspace=workspace,
                    tmp_dir=tmp_dir,
                    dsh_provider=dsh_provider,
                    dsh_model=api_model,
                    reasoning_effort=reasoning_effort,
                    api_key_env=api_key_env,
                    api_key=api_key,
                    agent_mode=eff_mode,
                    patch_path=patch_path,
                    patch_hash=patch_hash,
                    mcp_channel=mcp_channel,
                    initialize_timeout_sec=min(self.config.initialize_timeout_sec, timeout_sec),
                    request_timeout_sec=min(max(20.0, req_timeout), timeout_sec),
                )
                was_resumed = False
                if started_fresh and marker_file.exists():
                    try:
                        session = daemon.harness.resume_session(session_slug)
                        was_resumed = True
                    except (SdkProtocolError, RuntimeError, ValueError):
                        session = daemon.harness.start_session(session_slug)
                else:
                    session = daemon.harness.start_session(session_slug)
                    was_resumed = not started_fresh

                _on_notif = _make_dsh_notif_handler(
                    on_event=on_event,
                    workspace=workspace,
                    skip_vektor_mcp=True,
                )
                run_res = session.run(prompt, on_notification=_on_notif)
                duration_ms = max(1, int(round((time.monotonic() - t0) * 1000)))
                events = list(getattr(run_res, "events", ()) or ())
                finish_reason = getattr(run_res, "finish_reason", None)
                final_text = str(getattr(run_res, "final_response", "") or "").strip()
                usage_stats = _extract_dsh_usage(events)

                if finish_reason == "error" or not finish_reason:
                    err_msg = _extract_dsh_error(events, final_text)
                    return {
                        "ok": False,
                        "finishReason": finish_reason or "error",
                        "finalResponse": final_text,
                        "eventsCount": len(events),
                        "durationMs": duration_ms,
                        "resumed": was_resumed,
                        "usage": usage_stats,
                        "error": err_msg or "DeepSeek Harness завершился с ошибкой.",
                    }

                if str(prompt).strip() != "/compact":
                    marker_file.write_text("1", encoding="utf-8")
                return {
                    "ok": True,
                    "finishReason": finish_reason,
                    "finalResponse": final_text or "Готово.",
                    "eventsCount": len(events),
                    "durationMs": duration_ms,
                    "resumed": was_resumed,
                    "usage": usage_stats,
                    "error": "",
                }
            except Exception as exc:
                self._drop_daemon(pool_key)
                return {
                    "ok": False,
                    "finishReason": "error",
                    "finalResponse": "",
                    "eventsCount": 0,
                    "durationMs": max(1, int(round((time.monotonic() - t0) * 1000))),
                    "resumed": False,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            finally:
                if self._mcp_bridge is not None:
                    self._mcp_bridge.set_turn_context(mcp_channel, None)

    def list_session_workspace_files(self, owner_id: str, session_id: str) -> list[str]:
        """Возвращает имена обычных нескрытых файлов в рабочей папке указанного чата."""
        try:
            _, _, workspace, _ = session_paths(self.config.root_dir, owner_id, session_id)
        except ValueError:
            return []
        if not workspace.is_dir():
            return []
        out: list[str] = []
        for entry in sorted(workspace.iterdir(), key=lambda p: p.name):
            if len(out) >= 30:
                break
            if entry.name.startswith(".") or entry.is_symlink():
                continue
            if entry.is_file():
                out.append(entry.name)
        return out

    async def run_agent_turn(
        self,
        *,
        owner_id: str,
        session_id: str,
        prompt: str,
        system_prompt: str = _DEFAULT_SANDBOX_PERSONA,
        agent_mode: str = "work",
        model_id: str | None = None,
        reasoning_effort: str | None = None,
        ta_cfg: TeacherAgentConfig | None = None,
        files: dict[str, str] | None = None,
        seed_files: dict[str, str] | None = None,
        turn_ctx: DshTurnContext | None = None,
        timeout_sec: float | None = None,
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Универсальный асинхронный запуск хода агента (Чат, Работа, MCP Вектора, песочница) через `dsh`."""
        if self._closed:
            return {"ok": False, "error": "Движок DeepSeek Harness остановлен."}
        if not self.config.enabled:
            return {"ok": False, "error": "Движок DeepSeek Harness отключён."}
        if not _DSH_INSTALLED and self._runner_fn is None:
            return {"ok": False, "error": "Пакет deepseek-harness-sdk не установлен."}

        clean_prompt = str(prompt or "").strip()
        if not clean_prompt:
            return {"ok": False, "error": "Пустой запрос для DeepSeek Harness."}

        dsh_provider, api_kind, base_url, api_key_env, api_key, api_model, extra_cfg = resolve_dsh_route(
            ta_cfg, self.config, model_id
        )
        active_spec = ta_cfg.resolve_model_spec(model_id) if ta_cfg is not None else None
        eff_reasoning = normalize_reasoning_effort(reasoning_effort, active_spec)
        if not api_key:
            return {"ok": False, "error": f"Не задан API-ключ для модели {api_model}."}

        sess_root, dsh_home, workspace, tmp_dir = session_paths(self.config.root_dir, owner_id, session_id)
        for p in (sess_root, dsh_home, workspace, tmp_dir):
            p.mkdir(parents=True, exist_ok=True)

        if seed_files:
            stage_workspace_files(workspace, seed_files, overwrite=False)
        staged_files = stage_workspace_files(workspace, files)
        eff_timeout = max(5.0, min(180.0, float(timeout_sec or self.config.timeout_sec)))
        s_slug = _session_slug(session_id)
        eff_mode = "chat" if str(agent_mode or "").strip().lower() == "chat" else "work"

        sem = self._get_semaphore()
        async with sem:
            self._active_jobs += 1
            t0 = time.monotonic()
            try:
                raw = await asyncio.wait_for(
                    asyncio.to_thread(
                        self._run_unified_sync_turn,
                        owner_id=owner_id,
                        session_id=session_id,
                        session_root=sess_root,
                        dsh_home=dsh_home,
                        workspace=workspace,
                        tmp_dir=tmp_dir,
                        session_slug=s_slug,
                        prompt=clean_prompt,
                        system_prompt=system_prompt,
                        agent_mode=eff_mode,
                        dsh_provider=dsh_provider,
                        api_kind=api_kind,
                        base_url=base_url,
                        api_key_env=api_key_env,
                        api_key=api_key,
                        api_model=api_model,
                        extra_cfg=extra_cfg,
                        ta_cfg=ta_cfg,
                        turn_ctx=turn_ctx,
                        timeout_sec=eff_timeout,
                        reasoning_effort=eff_reasoning,
                        on_event=on_event,
                    ),
                    timeout=eff_timeout + 5.0,
                )
            except asyncio.TimeoutError:
                self._drop_daemon(f"{_owner_slug(owner_id)}:{s_slug}")
                return {
                    "ok": False,
                    "sessionId": session_id,
                    "finishReason": "timeout",
                    "finalResponse": "",
                    "durationMs": int(round((time.monotonic() - t0) * 1000)),
                    "provider": dsh_provider,
                    "model": api_model,
                    "workspaceFiles": staged_files,
                    "error": f"Таймаут DeepSeek Harness ({int(eff_timeout)} с).",
                }
            except Exception as exc:
                return {
                    "ok": False,
                    "sessionId": session_id,
                    "finishReason": "error",
                    "finalResponse": "",
                    "durationMs": int(round((time.monotonic() - t0) * 1000)),
                    "provider": dsh_provider,
                    "model": api_model,
                    "workspaceFiles": staged_files,
                    "error": f"Ошибка DeepSeek Harness: {exc}",
                }
            finally:
                self._active_jobs = max(0, self._active_jobs - 1)

        dur = int(raw.get("durationMs") or int(round((time.monotonic() - t0) * 1000)))
        usage_stats = _normalize_usage_dict(raw.get("usage"))
        cost_usd, cost_rub = estimate_usage_cost(api_model, usage_stats)
        final_ws_files = self.list_session_workspace_files(owner_id, session_id) or staged_files
        return {
            "ok": bool(raw.get("ok")),
            "sessionId": session_id,
            "finalResponse": str(raw.get("finalResponse") or ""),
            "finishReason": raw.get("finishReason"),
            "durationMs": dur,
            "provider": dsh_provider,
            "model": api_model,
            "workspaceFiles": final_ws_files,
            "eventsCount": int(raw.get("eventsCount") or 0),
            "compacted": bool(raw.get("compacted", False)),
            "usage": usage_stats,
            "costUsd": cost_usd,
            "costRub": cost_rub,
            "error": str(raw.get("error") or ""),
            "dshWorker": {
                "engine": "deepseek-harness",
                "sessionId": session_id,
                "provider": dsh_provider,
                "model": api_model,
                "agentMode": eff_mode,
                "durationMs": dur,
                "workspaceFiles": final_ws_files,
                "resumed": bool(raw.get("resumed", False)),
                "usage": usage_stats,
                "costUsd": cost_usd,
                "costRub": cost_rub,
            },
        }

    def _run_sync_turn(
        self,
        *,
        session_root: Path,
        dsh_home: Path,
        workspace: Path,
        tmp_dir: Path,
        session_slug: str,
        prompt: str,
        system_hint: str,
        timeout_sec: float,
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        api_key_env = "DEEPSEEK_API_KEY" if self.config.provider == "deepseek-official" else "DSH_OPENAI_API_KEY"
        child_env = build_sanitized_child_env(
            dsh_home,
            tmp_dir,
            api_key_env_name=api_key_env,
            api_key=self.config.api_key,
        )
        patch_path = write_provider_patch(session_root, self.config, system_hint=system_hint)
        marker_file = session_root / ".dsh_session_ready"

        if self._runner_fn is not None:
            res = self._runner_fn(
                config=self.config,
                session_root=session_root,
                dsh_home=dsh_home,
                workspace=workspace,
                tmp_dir=tmp_dir,
                session_slug=session_slug,
                prompt=prompt,
                system_hint=system_hint,
                patch_path=patch_path,
                env=child_env,
                resume=marker_file.exists(),
                timeout_sec=timeout_sec,
            )
            if res.get("ok") and str(prompt).strip() != "/compact":
                marker_file.write_text("1", encoding="utf-8")
            if "usage" not in res:
                res["usage"] = _normalize_usage_dict(None, default_steps=0)
            else:
                res["usage"] = _normalize_usage_dict(res.get("usage"))
            return res

        if DeepSeekHarness is None:
            return {"ok": False, "error": "Пакет deepseek-harness-sdk не установлен."}

        t0 = time.monotonic()
        with DeepSeekHarness(
            dsh_home=str(dsh_home),
            cwd=str(workspace),
            profile=self.config.profile,
            patches=(str(patch_path),),
            provider=self.config.provider,
            model=self.config.model,
            max_tokens=self.config.max_tokens,
            env=child_env,
            initialize_timeout_seconds=min(self.config.initialize_timeout_sec, timeout_sec),
            request_timeout_seconds=min(30.0, timeout_sec),
            shutdown_timeout_seconds=1.5,
        ) as harness:
            if marker_file.exists():
                try:
                    session = harness.resume_session(session_slug)
                except (SdkProtocolError, RuntimeError, ValueError):
                    session = harness.start_session(session_slug)
            else:
                session = harness.start_session(session_slug)

            _on_notif = _make_dsh_notif_handler(
                on_event=on_event,
                workspace=workspace,
                skip_vektor_mcp=False,
            )
            run_res = session.run(prompt, on_notification=_on_notif)
            duration_ms = max(1, int(round((time.monotonic() - t0) * 1000)))
            events = list(getattr(run_res, "events", ()) or ())
            finish_reason = getattr(run_res, "finish_reason", None)
            final_text = str(getattr(run_res, "final_response", "") or "").strip()
            usage_stats = _extract_dsh_usage(events)

            if finish_reason == "error" or not finish_reason:
                err_msg = _extract_dsh_error(events, final_text)
                return {
                    "ok": False,
                    "finishReason": finish_reason or "error",
                    "finalResponse": final_text,
                    "eventsCount": len(events),
                    "durationMs": duration_ms,
                    "usage": usage_stats,
                    "error": err_msg or "Воркер DeepSeek Harness завершился с ошибкой.",
                }

            if str(prompt).strip() != "/compact":
                marker_file.write_text("1", encoding="utf-8")
            return {
                "ok": True,
                "finishReason": finish_reason,
                "finalResponse": final_text or "Готово.",
                "eventsCount": len(events),
                "durationMs": duration_ms,
                "usage": usage_stats,
                "error": "",
            }

    async def run_session_turn(
        self,
        *,
        owner_id: str,
        session_id: str,
        prompt: str,
        files: dict[str, str] | None = None,
        seed_files: dict[str, str] | None = None,
        system_hint: str = "",
        timeout_sec: float | None = None,
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Запускает один шаг агента DeepSeek Harness в изолированной директории песочницы."""
        if self._closed:
            return {"ok": False, "error": "Воркер DeepSeek Harness остановлен."}
        if not self.config.enabled:
            return {
                "ok": False,
                "error": "Изолированный воркер DeepSeek Harness отключён (установите DSH_WORKER_ENABLED=1).",
            }
        if not _DSH_INSTALLED and self._runner_fn is None:
            return {"ok": False, "error": "Пакет deepseek-harness-sdk не установлен в окружении сервера."}
        if not self.config.api_key:
            return {"ok": False, "error": "Не задан API-ключ для DeepSeek Harness."}

        clean_prompt = str(prompt or "").strip()
        if not clean_prompt:
            return {"ok": False, "error": "Пустой запрос для воркера песочницы."}

        sess_root, dsh_home, workspace, tmp_dir = session_paths(self.config.root_dir, owner_id, session_id)
        for p in (sess_root, dsh_home, workspace, tmp_dir):
            p.mkdir(parents=True, exist_ok=True)

        if seed_files:
            stage_workspace_files(workspace, seed_files, overwrite=False)
        staged_files = stage_workspace_files(workspace, files)
        eff_timeout = max(5.0, min(180.0, float(timeout_sec or self.config.timeout_sec)))
        s_slug = _session_slug(session_id)

        sem = self._get_semaphore()
        async with sem:
            self._active_jobs += 1
            t0 = time.monotonic()
            try:
                raw = await asyncio.wait_for(
                    asyncio.to_thread(
                        self._run_sync_turn,
                        session_root=sess_root,
                        dsh_home=dsh_home,
                        workspace=workspace,
                        tmp_dir=tmp_dir,
                        session_slug=s_slug,
                        prompt=clean_prompt,
                        system_hint=system_hint,
                        timeout_sec=eff_timeout,
                        on_event=on_event,
                    ),
                    timeout=eff_timeout + 5.0,
                )
            except asyncio.TimeoutError:
                return {
                    "ok": False,
                    "sessionId": session_id,
                    "finishReason": "timeout",
                    "finalResponse": "",
                    "durationMs": int(round((time.monotonic() - t0) * 1000)),
                    "profile": self.config.profile,
                    "provider": self.config.provider,
                    "model": self.config.model,
                    "workspaceFiles": staged_files,
                    "eventsCount": 0,
                    "compacted": False,
                    "error": f"Таймаут песочницы DeepSeek Harness ({int(eff_timeout)} с).",
                }
            except Exception as exc:
                return {
                    "ok": False,
                    "sessionId": session_id,
                    "finishReason": "error",
                    "finalResponse": "",
                    "durationMs": int(round((time.monotonic() - t0) * 1000)),
                    "profile": self.config.profile,
                    "provider": self.config.provider,
                    "model": self.config.model,
                    "workspaceFiles": staged_files,
                    "eventsCount": 0,
                    "compacted": False,
                    "error": f"Ошибка песочницы DeepSeek Harness: {exc}",
                }
            finally:
                self._active_jobs = max(0, self._active_jobs - 1)

        usage_stats = _normalize_usage_dict(raw.get("usage"))
        cost_usd, cost_rub = estimate_usage_cost(self.config.model, usage_stats)
        final_ws_files = self.list_session_workspace_files(owner_id, session_id) or staged_files
        return {
            "ok": bool(raw.get("ok")),
            "sessionId": session_id,
            "finalResponse": str(raw.get("finalResponse") or ""),
            "finishReason": raw.get("finishReason"),
            "durationMs": int(raw.get("durationMs") or int(round((time.monotonic() - t0) * 1000))),
            "profile": self.config.profile,
            "provider": self.config.provider,
            "model": self.config.model,
            "workspaceFiles": final_ws_files,
            "eventsCount": int(raw.get("eventsCount") or 0),
            "compacted": bool(raw.get("compacted", False)),
            "usage": usage_stats,
            "costUsd": cost_usd,
            "costRub": cost_rub,
            "error": str(raw.get("error") or ""),
        }

    async def compact_session(
        self,
        *,
        owner_id: str,
        session_id: str,
        agent_mode: str = "work",
        model_id: str | None = None,
        ta_cfg: TeacherAgentConfig | None = None,
    ) -> dict[str, Any]:
        """Вызывает встроенную команду `/compact` для изолированной чат- или рабочей сессии."""
        sess_root, _, _, _ = session_paths(self.config.root_dir, owner_id, session_id)
        marker_file = sess_root / ".dsh_session_ready"
        if not marker_file.exists():
            return {
                "ok": True,
                "sessionId": session_id,
                "compacted": False,
                "message": "История DeepSeek Harness в этой сессии пока пуста — сжимать нечего.",
            }
        # Для /compact в реальном едином режиме используем выбранную модель или fallback-модель (если gigachat3 недоступен)
        if ta_cfg is not None and ta_cfg.model_specs and self._runner_fn is None:
            compact_model = str(model_id or ta_cfg.default_model_id or "").strip()
            if compact_model == "gigachat3":
                for sp in ta_cfg.model_specs:
                    if sp.id != "gigachat3":
                        compact_model = sp.id
                        break
            res = await self.run_agent_turn(
                owner_id=owner_id,
                session_id=session_id,
                prompt="/compact",
                system_prompt=_DEFAULT_SANDBOX_PERSONA,
                agent_mode=agent_mode,
                model_id=compact_model,
                ta_cfg=ta_cfg,
                timeout_sec=min(45.0, self.config.timeout_sec),
            )
        else:
            res = await self.run_session_turn(
                owner_id=owner_id,
                session_id=session_id,
                prompt="/compact",
                timeout_sec=min(45.0, self.config.timeout_sec),
            )
        if not res.get("ok"):
            return {
                "ok": False,
                "sessionId": session_id,
                "compacted": False,
                "error": res.get("error") or "Не удалось сжать контекст DeepSeek Harness.",
            }
        return {
            "ok": True,
            "sessionId": session_id,
            "compacted": True,
            "message": res.get("finalResponse") or "Контекст DeepSeek Harness сжат.",
            "durationMs": res.get("durationMs", 0),
        }

    async def run_homework_sandbox_review(
        self,
        *,
        owner_id: str,
        submission: dict[str, Any],
        bundle: dict[str, Any],
        rubric: list[dict[str, Any]],
        instructions: str = "",
        model_id: str | None = None,
        ta_cfg: TeacherAgentConfig | None = None,
    ) -> dict[str, Any] | None:
        """Запускает проверку работы студента через DeepSeek Harness (для любой выбранной модели) и возвращает JSON."""
        if ta_cfg is not None and ta_cfg.model_specs:
            if not self.is_unified_ready(ta_cfg, model_id):
                return None
        elif not self.status().get("ready"):
            return None

        sub_id = str(submission.get("id") or "hw")
        temp_sid = f"hw-{_session_slug(sub_id)[:24]}-{uuid.uuid4().hex[:6]}"
        files_to_stage: dict[str, str] = {}
        filenames = [str(f) for f in (bundle.get("filenames") or []) if f]
        combined = str(bundle.get("combinedText") or "").strip()
        if filenames and combined:
            files_to_stage[filenames[0]] = combined
        elif combined:
            ext = "sql" if "join" in combined.lower() or "select " in combined.lower() else "py"
            files_to_stage[f"submission.{ext}"] = combined

        rubric_lines = "\n".join(f"- {r['name']} (макс. {r['maxPoints']} б.)" for r in rubric)
        prompt = (
            f"Проверь работу студента в текущей директории (файлы: {', '.join(files_to_stage) or 'только текст в условии'}).\n"
            f"Задание: {submission.get('assignmentTitle', '')}\n"
            f"Условие: {str(submission.get('assignmentPrompt') or '')[:1000]}\n"
            f"Критерии оценивания:\n{rubric_lines}\n"
            + (f"Инструкции преподавателя: {instructions.strip()[:500]}\n" if instructions.strip() else "")
            + "\nПри необходимости запусти код или проверь синтаксис в терминале (только внутри ./). "
            "Верни ТОЛЬКО валидный JSON-объект без пояснений вокруг: "
            '{"summary": "...", "strengths": ["..."], "issues": ["..."], '
            '"criteriaBreakdown": [{"criterion": "...", "suggestedPoints": 0, "status": "met|partial|missing", '
            '"evidence": "...", "advice": "..."}], "draftComment": "..."}.'
        )
        try:
            if ta_cfg is not None and ta_cfg.model_specs and (model_id and model_id != "deepseek-harness"):
                sys_p = _DEFAULT_SANDBOX_PERSONA
                if instructions.strip():
                    sys_p += f"\n\nИнструкции преподавателя:\n{instructions.strip()[:1500]}"
                res = await self.run_agent_turn(
                    owner_id=owner_id,
                    session_id=temp_sid,
                    prompt=prompt,
                    system_prompt=sys_p,
                    agent_mode="work",
                    model_id=model_id,
                    ta_cfg=ta_cfg,
                    files=files_to_stage,
                    timeout_sec=min(45.0, self.config.timeout_sec),
                )
            else:
                res = await self.run_session_turn(
                    owner_id=owner_id,
                    session_id=temp_sid,
                    prompt=prompt,
                    files=files_to_stage,
                    system_hint=instructions,
                    timeout_sec=min(45.0, self.config.timeout_sec),
                )
            if not res.get("ok"):
                return None
            parsed = extract_json(str(res.get("finalResponse") or ""))
            if not isinstance(parsed, dict):
                return None
            parsed["_dshMeta"] = {
                "durationMs": res.get("durationMs", 0),
                "finishReason": res.get("finishReason"),
                "workspaceFiles": res.get("workspaceFiles") or [],
                "provider": res.get("provider") or self.config.provider,
                "model": res.get("model") or model_id,
                "usage": res.get("usage") or {},
                "costUsd": float(res.get("costUsd") or 0.0),
                "costRub": float(res.get("costRub") or 0.0),
            }
            return parsed
        finally:
            self.cleanup_session(owner_id, temp_sid)

    def cleanup_session(self, owner_id: str, session_id: str) -> bool:
        """Закрывает прогретый демон (если есть) и удаляет изолированную директорию сессии с диска."""
        try:
            sess_root, _, _, _ = session_paths(self.config.root_dir, owner_id, session_id)
        except ValueError:
            return False
        pool_key = f"{_owner_slug(owner_id)}:{_session_slug(session_id)}"
        self._drop_daemon(pool_key)
        if not sess_root.exists():
            return False
        shutil.rmtree(sess_root, ignore_errors=True)
        return True

    def stage_session_binary_files(
        self,
        owner_id: str,
        session_id: str,
        files: dict[str, bytes] | None,
    ) -> list[str]:
        """Раскладывает бинарные вложения (изображения) в workspace сессии без запуска демона."""
        if not files:
            return []
        sess_root, dsh_home, workspace, tmp_dir = session_paths(self.config.root_dir, owner_id, session_id)
        for p in (sess_root, dsh_home, workspace, tmp_dir):
            p.mkdir(parents=True, exist_ok=True)
        return stage_workspace_binary_files(workspace, files)

    def reset_conversation_state(self, owner_id: str, session_id: str) -> None:
        """Сбрасывает прогретого демона и маркер реплики, сохраняя файлы workspace."""
        try:
            sess_root, _, _, _ = session_paths(self.config.root_dir, owner_id, session_id)
        except ValueError:
            return
        pool_key = f"{_owner_slug(owner_id)}:{_session_slug(session_id)}"
        self._drop_daemon(pool_key)
        marker_file = sess_root / ".dsh_session_ready"
        try:
            marker_file.unlink(missing_ok=True)
        except OSError:
            pass

    def close(self) -> None:
        self._closed = True
        with self._pool_lock:
            daemons = list(self._daemons.values())
            self._daemons.clear()
        for daemon in daemons:
            try:
                daemon.harness.close()
            except Exception:
                pass
        if self._mcp_bridge is not None:
            self._mcp_bridge.close()
