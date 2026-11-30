"""Конфигурация ИИ-помощника преподавателя вуза и шлюза GigaChat."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import sys
from typing import Any

from ..config import ROOT_DIR


@dataclass(frozen=True)
class ModelEndpointSpec:
    """Публичная карточка и внутренний маршрут подключения конкретной ИИ-модели."""

    id: str
    name: str
    sub: str
    badge: str
    provider: str
    api_model: str
    base_url: str
    api_key: str
    tone: str = "blue"
    thinking_levels: tuple[str, ...] = ()
    default_effort: str = ""
    context_window: int = 128_000

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "sub": self.sub,
            "badge": self.badge,
            "provider": self.provider,
            "tone": self.tone,
            "hasThinking": bool(self.thinking_levels),
            "thinkingLevels": list(self.thinking_levels),
            "defaultEffort": self.default_effort,
            "contextWindow": int(self.context_window),
        }


@dataclass(frozen=True)
class TeacherAgentConfig:
    """Настройки подключения к шлюзам LLM и изолированного хранилища стенда."""

    api_key: str | None
    base_url: str
    model: str
    timeout_sec: float
    stand_now_iso: str
    tz_name: str
    db_path: Path
    presentations_dir: Path
    asr_model: str = "GigaChat/GigaASR"
    tts_model: str = "GigaChat/SaluteSpeech"
    tts_voice: str = "Bab-Freespeech"
    embeddings_model: str = "ai-sage/Giga-Embeddings-instruct-480M"
    embeddings_base_url: str | None = None
    embeddings_api_key: str | None = None
    model_specs: tuple[ModelEndpointSpec, ...] = ()
    default_model_id: str = "gigachat3"
    enforce_subscriptions: bool = False

    @property
    def enabled(self) -> bool:
        return bool(self.api_key or self.model_specs)

    def resolve_model_spec(self, model_id: str | None = None) -> ModelEndpointSpec | None:
        clean = str(model_id or "").strip()
        if clean:
            for spec in self.model_specs:
                if clean == spec.id or clean == spec.api_model:
                    return spec
        if self.default_model_id:
            for spec in self.model_specs:
                if self.default_model_id == spec.id:
                    return spec
        return self.model_specs[0] if self.model_specs else None

    def resolve_model_endpoint(self, model_id: str | None = None) -> tuple[str, str, str, str]:
        """Возвращает `(base_url, api_key, api_model, display_label)` для выбранной модели."""
        clean = str(model_id or "").strip()
        if clean:
            for spec in self.model_specs:
                if clean == spec.id or clean == spec.api_model:
                    return spec.base_url, spec.api_key, spec.api_model, spec.name
        if self.default_model_id:
            for spec in self.model_specs:
                if self.default_model_id == spec.id:
                    return spec.base_url, spec.api_key, spec.api_model, spec.name
        if self.model_specs:
            first = self.model_specs[0]
            return first.base_url, first.api_key, first.api_model, first.name
        return self.base_url, str(self.api_key or ""), self.model, self.model

    def available_models_public(self, *, dsh_ready: bool = False) -> list[dict[str, Any]]:
        """Возвращает только реально настроенные и рабочие модели без утечки ключей."""
        del dsh_ready
        if not self.model_specs:
            return []
        return [spec.to_public_dict() for spec in self.model_specs]


def _float_env(name: str, default: float, dotenv: dict[str, str] | None = None) -> float:
    raw = _env_or_dotenv(name, dotenv)
    if not raw:
        return default
    try:
        val = float(raw)
        return val if val > 0 else default
    except ValueError:
        return default


def _read_local_dotenv() -> dict[str, str]:
    """Читает локальный .env в корне проекта (пропуская тестовую изоляцию pytest)."""
    if (
        "pytest" in sys.modules
        or os.environ.get("PYTEST_CURRENT_TEST")
        or os.environ.get("TEACHER_AGENT_IGNORE_DOTENV") == "1"
    ):
        return {}
    env_path = ROOT_DIR / ".env"
    if not env_path.is_file():
        return {}
    values: dict[str, str] = {}
    try:
        raw_text = env_path.read_text(encoding="utf-8")
    except OSError:
        return {}
    for line in raw_text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, val = stripped.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        if key:
            values[key] = val
    return values


def _env_or_dotenv(name: str, dotenv: dict[str, str] | None = None) -> str:
    explicit = os.environ.get(name, "").strip()
    if explicit:
        return explicit
    if dotenv:
        return dotenv.get(name, "").strip()
    return ""


def resolve_teacher_agent_db_path(settings: Any = None, dotenv: dict[str, str] | None = None) -> Path:
    explicit = _env_or_dotenv("TEACHER_AGENT_DB_PATH", dotenv)
    if explicit:
        return Path(explicit)
    if settings is not None and getattr(settings, "db_path", None):
        return Path(settings.db_path).parent / "teacher_agent.db"
    vol = _env_or_dotenv("RAILWAY_VOLUME_MOUNT_PATH", dotenv)
    if vol:
        return Path(vol) / "teacher_agent.db"
    return ROOT_DIR / ".local_data" / "teacher_agent.db"


def load_teacher_agent_config(settings: Any = None) -> TeacherAgentConfig:
    """Загружает конфигурацию агента из переменных окружения или локального .env без хардкода секретов."""
    dotenv = _read_local_dotenv()
    gigachat_key = (
        _env_or_dotenv("CONTEST_GIGACHAT_API_KEY", dotenv)
        or _env_or_dotenv("GIGACHAT_API_KEY", dotenv)
        or None
    )
    gigachat_base = (
        _env_or_dotenv("CONTEST_GIGACHAT_BASE_URL", dotenv)
        or _env_or_dotenv("GIGACHAT_BASE_URL", dotenv)
        or "https://contest.ctai.dev/v1"
    ).rstrip("/")
    gigachat_model = (
        _env_or_dotenv("CONTEST_GIGACHAT_MODEL", dotenv)
        or _env_or_dotenv("GIGACHAT_MODEL", dotenv)
        or "ai-sage/GigaChat3-10B-A1.8B"
    )
    gigachat_enabled_raw = _env_or_dotenv("GIGACHAT_ENABLED", dotenv).strip().lower()
    gigachat_enabled = gigachat_enabled_raw not in {"0", "false", "no", "off"}

    onekey_key = _env_or_dotenv("ONEKEY_API_KEY", dotenv) or None
    onekey_base = (_env_or_dotenv("ONEKEY_BASE_URL", dotenv) or "https://api.onekey-ai.lol/v1").rstrip("/")

    gemini_key = _env_or_dotenv("GEMINI_API_KEY", dotenv) or None
    gemini_base = (
        _env_or_dotenv("GEMINI_OPENAI_BASE_URL", dotenv)
        or "https://generativelanguage.googleapis.com/v1beta/openai"
    ).rstrip("/")
    gemini_emb_explicit = _env_or_dotenv("GEMINI_EMBEDDINGS_MODEL", dotenv)
    gemini_emb_model = gemini_emb_explicit or "gemini-embedding-001"

    specs: list[ModelEndpointSpec] = []
    if gigachat_key and gigachat_enabled:
        specs.append(
            ModelEndpointSpec(
                id="gigachat3",
                name="GigaChat 3",
                sub="10B-A1.8B",
                badge="Бесплатно",
                provider="gigachat",
                api_model=gigachat_model,
                base_url=gigachat_base,
                api_key=gigachat_key,
                tone="emerald",
                thinking_levels=(),
                default_effort="",
                context_window=128_000,
            )
        )

    if onekey_key:
        _std_levels = ("Low", "Medium", "High")
        _mid_levels = ("Low", "Medium", "High", "XHigh")
        _full_levels = ("Low", "Medium", "High", "XHigh", "Max")
        onekey_catalog = (
            ("deepseek-v4-pro", "DeepSeek V4 Pro", "Pro", "", "deepseek", "emerald", _std_levels, "Medium", 1_000_000),
            ("deepseek-flash", "DeepSeek Flash", "Быстрая", "", "deepseek", "emerald", _std_levels, "Low", 128_000),
            ("claude-fable-5-2", "Claude Fable 5.2", "Anthropic", "", "anthropic", "amber", _full_levels, "High", 1_000_000),
            ("claude-sonnet-5-5", "Claude Sonnet 5.5", "Anthropic", "", "anthropic", "amber", _mid_levels, "Medium", 1_000_000),
            ("claude-opus-5-5", "Claude Opus 5.5", "Anthropic", "", "anthropic", "amber", _full_levels, "High", 1_000_000),
            ("claude-haiku-5-5", "Claude Haiku 5.5", "Быстрая", "", "anthropic", "amber", _std_levels, "Low", 200_000),
            ("gpt-6-astra", "GPT-6 Astra", "OpenAI", "", "openai", "blue", _full_levels, "High", 1_000_000),
            ("gpt-6.1-sol", "GPT-6.1 Sol", "OpenAI", "", "openai", "blue", _mid_levels, "Medium", 400_000),
            ("gpt-6-luna", "GPT-6 Luna", "OpenAI", "", "openai", "blue", _std_levels, "Low", 272_000),
        )
        for mid, name, sub, badge, prov, tone, t_levels, def_eff, ctx_win in onekey_catalog:
            specs.append(
                ModelEndpointSpec(
                    id=mid,
                    name=name,
                    sub=sub,
                    badge=badge,
                    provider=prov,
                    api_model=mid,
                    base_url=onekey_base,
                    api_key=onekey_key,
                    tone=tone,
                    thinking_levels=t_levels,
                    default_effort=def_eff,
                    context_window=ctx_win,
                )
            )

    if gemini_key:
        _gem_levels = ("Low", "Medium", "High")
        gemini_catalog = (
            ("gemini-3.5-flash-lite", "Gemini 3.5 Flash Lite", "Google", "", "gemini", "violet", _gem_levels, "Low", 1_000_000),
            ("gemini-3.1-flash-lite", "Gemini 3.1 Flash Lite", "Google", "", "gemini", "violet", _gem_levels, "Low", 1_000_000),
            ("gemini-3-flash-preview", "Gemini 3 Flash", "Google", "", "gemini", "violet", _gem_levels, "Medium", 1_000_000),
        )
        for mid, name, sub, badge, prov, tone, t_levels, def_eff, ctx_win in gemini_catalog:
            specs.append(
                ModelEndpointSpec(
                    id=mid,
                    name=name,
                    sub=sub,
                    badge=badge,
                    provider=prov,
                    api_model=mid,
                    base_url=gemini_base,
                    api_key=gemini_key,
                    tone=tone,
                    thinking_levels=t_levels,
                    default_effort=def_eff,
                    context_window=ctx_win,
                )
            )

    default_model_id = specs[0].id if specs else "gigachat3"
    use_external_primary = bool(specs and (not gigachat_enabled or not gigachat_key))
    api_key = specs[0].api_key if use_external_primary else gigachat_key
    base_url = specs[0].base_url if use_external_primary else gigachat_base
    model = specs[0].api_model if use_external_primary else gigachat_model

    stand_now_iso = _env_or_dotenv("TEACHER_AGENT_NOW", dotenv) or "2026-12-02T08:00:00+09:00"
    asr_model = (
        _env_or_dotenv("CONTEST_GIGACHAT_ASR_MODEL", dotenv)
        or _env_or_dotenv("GIGACHAT_ASR_MODEL", dotenv)
        or "GigaChat/GigaASR"
    )
    tts_model = (
        _env_or_dotenv("CONTEST_GIGACHAT_TTS_MODEL", dotenv)
        or _env_or_dotenv("GIGACHAT_TTS_MODEL", dotenv)
        or "GigaChat/SaluteSpeech"
    )
    tts_voice = (
        _env_or_dotenv("CONTEST_GIGACHAT_TTS_VOICE", dotenv)
        or _env_or_dotenv("GIGACHAT_TTS_VOICE", dotenv)
        or "Bab-Freespeech"
    )
    embeddings_model = (
        _env_or_dotenv("CONTEST_GIGACHAT_EMBEDDINGS_MODEL", dotenv)
        or _env_or_dotenv("GIGACHAT_EMBEDDINGS_MODEL", dotenv)
        or "ai-sage/Giga-Embeddings-instruct-480M"
    )
    embeddings_base_url: str | None = None
    embeddings_api_key: str | None = None
    if gemini_key and (gemini_emb_explicit or not gigachat_enabled or not gigachat_key):
        embeddings_base_url = gemini_base
        embeddings_api_key = gemini_key
        embeddings_model = gemini_emb_model

    enforce_raw = _env_or_dotenv("TA_ENFORCE_SUBSCRIPTION", dotenv).strip().lower()
    in_pytest = bool("pytest" in sys.modules or os.environ.get("PYTEST_CURRENT_TEST"))
    if enforce_raw in {"1", "true", "yes", "on"}:
        enforce_subscriptions = True
    elif enforce_raw in {"0", "false", "no", "off"}:
        enforce_subscriptions = False
    else:
        enforce_subscriptions = not in_pytest

    db_path = resolve_teacher_agent_db_path(settings, dotenv)
    return TeacherAgentConfig(
        api_key=api_key,
        base_url=base_url,
        model=model,
        timeout_sec=_float_env("CONTEST_GIGACHAT_TIMEOUT_SEC", 45.0, dotenv),
        stand_now_iso=stand_now_iso,
        tz_name="Asia/Yakutsk",
        db_path=db_path,
        presentations_dir=db_path.parent / "teacher_presentations",
        asr_model=asr_model,
        tts_model=tts_model,
        tts_voice=tts_voice,
        embeddings_model=embeddings_model,
        embeddings_base_url=embeddings_base_url,
        embeddings_api_key=embeddings_api_key,
        model_specs=tuple(specs),
        default_model_id=default_model_id,
        enforce_subscriptions=enforce_subscriptions,
    )
