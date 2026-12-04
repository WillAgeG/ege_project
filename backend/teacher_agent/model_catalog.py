"""Динамический каталог ИИ-моделей с автоопределением провайдера, тарифа и маршрутизации."""

from __future__ import annotations

from dataclasses import dataclass, replace
import re
from typing import Any, Iterable

from .config import ModelEndpointSpec, TeacherAgentConfig
from .subscriptions import is_model_unlocked, normalize_plan_id, required_plan_for_model

PROVIDER_META: dict[str, dict[str, str]] = {
    "anthropic": {"label": "Claude", "sub": "Anthropic", "tone": "amber"},
    "gemini": {"label": "Gemini", "sub": "Google", "tone": "violet"},
    "openai": {"label": "ChatGPT", "sub": "OpenAI", "tone": "blue"},
    "deepseek": {"label": "DeepSeek", "sub": "DeepSeek", "tone": "emerald"},
    "gigachat": {"label": "GigaChat", "sub": "Сбер", "tone": "emerald"},
    "custom": {"label": "Другие", "sub": "AI", "tone": "slate"},
}

VALID_TONES: tuple[str, ...] = ("amber", "violet", "blue", "emerald", "slate", "rose")

_THINKING_STD: tuple[str, ...] = ("Low", "Medium", "High")
_THINKING_MID: tuple[str, ...] = ("Low", "Medium", "High", "XHigh")
_THINKING_FULL: tuple[str, ...] = ("Low", "Medium", "High", "XHigh", "Max")

_KNOWN_PROVIDER_ALIASES: dict[str, str] = {
    "claude": "anthropic",
    "anthropic": "anthropic",
    "google": "gemini",
    "gemini": "gemini",
    "gemma": "gemini",
    "openai": "openai",
    "chatgpt": "openai",
    "gpt": "openai",
    "deepseek": "deepseek",
    "sber": "gigachat",
    "gigachat": "gigachat",
    "custom": "custom",
    "other": "custom",
}

_DATE_SUFFIX_RE = re.compile(r"-\d{8}$")
_VERSION_PAIR_RE = re.compile(r"(?<![0-9])-(\d+)-(\d+)(?![0-9])")


def normalize_provider_key(raw_provider: str | None, model_id: str = "") -> str:
    """Нормализует ключ провайдера к каноническому набору интерфейса."""
    clean = str(raw_provider or "").strip().lower()
    if clean in _KNOWN_PROVIDER_ALIASES:
        return _KNOWN_PROVIDER_ALIASES[clean]
    if model_id:
        return infer_model_metadata(model_id)["provider"]
    return "custom"


def provider_display_label(provider: str | None) -> str:
    """Возвращает человекочитаемое название семейства моделей."""
    key = normalize_provider_key(provider)
    return PROVIDER_META.get(key, PROVIDER_META["custom"])["label"]


def _format_human_model_name(core_id: str, family: str) -> str:
    """Преобразует технический slug модели в аккуратное отображаемое имя."""
    cleaned = _DATE_SUFFIX_RE.sub("", core_id.strip())
    # Форматируем парные версии вроде `4-6` -> `4.6` без порчи дат.
    cleaned = _VERSION_PAIR_RE.sub(r" \1.\2", cleaned)
    parts = [p for p in re.split(r"[-_ ]+", cleaned) if p]
    out: list[str] = []
    for idx, part in enumerate(parts):
        low = part.lower()
        if idx == 0 and family == "openai" and low == "gpt":
            out.append("GPT")
            continue
        if idx == 0 and family == "openai" and re.fullmatch(r"o\d+", low):
            out.append(low)
            continue
        if low in {"gpt"}:
            out.append("GPT")
        elif low == "ai":
            out.append("AI")
        elif low == "it":
            continue
        elif re.fullmatch(r"\d+(?:\.\d+)?[a-z]?", low):
            out.append(low)
        else:
            out.append(low.capitalize())
    joined = " ".join(out)
    if family == "openai" and joined.startswith("GPT "):
        rest = joined[4:]
        if rest and rest[0].isdigit():
            return f"GPT-{rest}"
    return joined or core_id


def infer_model_metadata(model_id: str) -> dict[str, Any]:
    """Автоматически определяет провайдера, название, рассуждения, контекст и тариф по ID модели."""
    raw = str(model_id or "").strip()
    core = raw.split("/", 1)[1].strip() if "/" in raw else raw
    low = core.lower()
    full_low = raw.lower()

    if low.startswith("claude") or full_low.startswith("anthropic/"):
        is_opus = "opus" in low or "fable" in low
        is_sonnet = "sonnet" in low
        is_haiku = "haiku" in low
        ver_match = re.search(r"(?:claude-|sonnet-|opus-|haiku-|fable-)(\d+)", low)
        major = int(ver_match.group(1)) if ver_match else 4
        if not ver_match:
            pair = re.search(r"(\d+)[.-](\d+)", low)
            if pair:
                major = int(pair.group(1))
        if is_opus:
            thinking = _THINKING_FULL
            def_eff = "High"
        elif is_sonnet:
            thinking = _THINKING_MID
            def_eff = "Medium"
        else:
            thinking = _THINKING_STD
            def_eff = "Low"
        return {
            "id": raw,
            "name": _format_human_model_name(core, "anthropic"),
            "sub": "Быстрая" if is_haiku else "Anthropic",
            "badge": "",
            "provider": "anthropic",
            "tone": "amber",
            "thinking_levels": thinking,
            "default_effort": def_eff,
            "context_window": 1_000_000 if major >= 5 else 200_000,
            "required_plan": "pro" if is_opus else "start",
        }

    if low.startswith("gemini") or low.startswith("gemma") or full_low.startswith("google/"):
        is_gemma = "gemma" in low
        is_lite = "lite" in low
        thinking = () if is_gemma else _THINKING_STD
        def_eff = "" if is_gemma else ("Low" if (is_lite or "3.5-flash" in low or "3-5-flash" in low) else "Medium")
        return {
            "id": raw,
            "name": _format_human_model_name(core, "gemini"),
            "sub": "Google Open" if is_gemma else "Google",
            "badge": "",
            "provider": "gemini",
            "tone": "violet",
            "thinking_levels": thinking,
            "default_effort": def_eff,
            "context_window": 128_000 if is_gemma else 1_000_000,
            "required_plan": "start",
        }

    if (
        low.startswith(("gpt", "chatgpt", "o1", "o3", "o4"))
        or full_low.startswith("openai/")
    ):
        is_reasoning = any(tok in low for tok in ("gpt-5", "gpt-6", "o1", "o3", "o4"))
        is_pro_tier = any(tok in low for tok in ("astra", "o1-pro", "gpt-5-pro", "o3-pro"))
        thinking = _THINKING_MID if is_reasoning else ()
        if not thinking:
            def_eff = ""
        elif is_pro_tier or low.startswith(("o1", "o3")):
            def_eff = "High"
        else:
            def_eff = "Medium"
        if "astra" in low:
            ctx = 1_000_000
        elif "gpt-5" in low or "gpt-6" in low:
            ctx = 400_000
        else:
            ctx = 128_000
        return {
            "id": raw,
            "name": _format_human_model_name(core, "openai"),
            "sub": "OpenAI",
            "badge": "",
            "provider": "openai",
            "tone": "blue",
            "thinking_levels": thinking,
            "default_effort": def_eff,
            "context_window": ctx,
            "required_plan": "pro" if is_pro_tier else "start",
        }

    if "deepseek" in low:
        return {
            "id": raw,
            "name": _format_human_model_name(core, "deepseek"),
            "sub": "DeepSeek",
            "badge": "",
            "provider": "deepseek",
            "tone": "emerald",
            "thinking_levels": _THINKING_STD,
            "default_effort": "Medium",
            "context_window": 128_000,
            "required_plan": "start",
        }

    if "gigachat" in full_low:
        if "gigachat3-pro" in low or "gigachat-3-pro" in low:
            gc_name = "GigaChat 3 Pro"
        elif "gigachat3.5" in low:
            gc_name = "GigaChat 3.5"
        elif "gigachat4-37b" in low or "gigachat-4-37b" in low:
            gc_name = "GigaChat 4"
        elif "gigachat3" in low:
            gc_name = "GigaChat 3"
        else:
            gc_name = _format_human_model_name(core, "gigachat")
        return {
            "id": raw,
            "name": gc_name,
            "sub": "Сбер",
            "badge": "Бесплатно",
            "provider": "gigachat",
            "tone": "emerald",
            "thinking_levels": (),
            "default_effort": "",
            "context_window": 128_000,
            "required_plan": "free",
        }

    is_or_free = full_low.endswith(":free")
    clean_core = core[:-5].strip() if core.lower().endswith(":free") else core
    return {
        "id": raw,
        "name": _format_human_model_name(clean_core, "custom"),
        "sub": "OpenRouter Free" if is_or_free else ("OpenRouter" if "/" in raw else "AI"),
        "badge": "Бесплатно" if is_or_free else "",
        "provider": "custom",
        "tone": "emerald" if is_or_free else "slate",
        "thinking_levels": (),
        "default_effort": "",
        "context_window": 128_000,
        "required_plan": "free" if is_or_free else "start",
    }


def _vault_match_key(
    key_vault: Any,
    model_id: str,
    provider: str,
    explicit_base: str = "",
) -> tuple[str, str]:
    """Подбирает подходящий активный ключ из AiKeyVault без раскрытия в UI."""
    if key_vault is None:
        return "", ""
    base_low = str(explicit_base or "").strip().lower().rstrip("/")
    prov_low = normalize_provider_key(provider, model_id)
    try:
        rows = list(key_vault.list_active_keys() or [])
    except Exception:
        rows = []
    if hasattr(key_vault, "pick_key_for_model"):
        try:
            picked = key_vault.pick_key_for_model(model_id)
            if isinstance(picked, dict) and picked.get("apiKey"):
                p_base = str(picked.get("baseUrl") or "").strip().rstrip("/")
                if not base_low or not p_base or p_base.lower() == base_low:
                    return p_base, str(picked["apiKey"])
        except Exception:
            pass
    for item in rows:
        if not isinstance(item, dict):
            continue
        p_key = str(item.get("apiKey") or "").strip()
        if not p_key:
            continue
        p_base = str(item.get("baseUrl") or "").strip().rstrip("/")
        item_prov = normalize_provider_key(item.get("provider"), model_id)
        item_models = {str(m).strip().lower() for m in (item.get("models") or []) if str(m).strip()}
        if base_low and p_base.lower() == base_low:
            return p_base, p_key
        if model_id.lower() in item_models:
            return p_base, p_key
        if prov_low != "custom" and item_prov == prov_low:
            return p_base, p_key
    return "", ""


def _resolve_upstream_for_dynamic_model(
    cfg: TeacherAgentConfig | None,
    *,
    model_id: str,
    api_model: str,
    provider: str,
    explicit_base: str,
    key_vault: Any,
    prefer_gateway: bool,
) -> tuple[str, str, bool, bool]:
    """Возвращает `(base_url, api_key, via_gateway, upstream_ready)` для динамической модели."""
    clean_exp = str(explicit_base or "").strip().rstrip("/")
    gw_base = str(getattr(cfg, "new_api_base_url", "") or "").strip().rstrip("/")
    gw_key = str(getattr(cfg, "new_api_api_key", "") or "").strip()

    if clean_exp:
        v_base, v_key = _vault_match_key(key_vault, api_model or model_id, provider, clean_exp)
        if v_key:
            return clean_exp, v_key, False, True
        if gw_base and gw_key and clean_exp.lower() == gw_base.lower():
            return gw_base, gw_key, True, True
        if cfg is not None:
            for spec in getattr(cfg, "model_specs", ()) or ():
                if spec.base_url.rstrip("/").lower() == clean_exp.lower() and spec.api_key:
                    return clean_exp, spec.api_key, bool(spec.via_gateway), True
        return clean_exp, "", False, False

    if prefer_gateway and gw_base and gw_key:
        return gw_base, gw_key, True, True

    if gw_base and gw_key:
        return gw_base, gw_key, True, True

    v_base, v_key = _vault_match_key(key_vault, api_model or model_id, provider)
    if v_key:
        return (v_base or getattr(cfg, "base_url", "") or ""), v_key, False, True

    if cfg is not None:
        prov_key = normalize_provider_key(provider, model_id)
        for spec in getattr(cfg, "model_specs", ()) or ():
            if normalize_provider_key(spec.provider, spec.id) == prov_key and spec.base_url and spec.api_key:
                return spec.base_url.rstrip("/"), spec.api_key, bool(spec.via_gateway), True
        if prov_key == "gemini" and cfg.gemini_api_key:
            return "https://generativelanguage.googleapis.com/v1beta/openai", str(cfg.gemini_api_key), False, True
        if prov_key in {"anthropic", "openai", "deepseek"}:
            for spec in getattr(cfg, "model_specs", ()) or ():
                if not spec.via_gateway and spec.provider in {"anthropic", "openai", "deepseek"} and spec.api_key:
                    return spec.base_url.rstrip("/"), spec.api_key, False, True

    fallback_base = str(getattr(cfg, "base_url", "") or "").strip().rstrip("/")
    return fallback_base, "", False, False


@dataclass(frozen=True)
class LiveModelCatalog:
    """Итоговый снимок динамического каталога активных и скрытых моделей."""

    specs: tuple[ModelEndpointSpec, ...]
    all_entries: list[dict[str, Any]]
    required_plans: dict[str, str]
    default_model_id: str

    def public_models(self) -> list[dict[str, Any]]:
        """Публичный список включённых моделей без секретов для пользовательского UI."""
        meta_by_id = {str(e["id"]): e for e in self.all_entries}
        out: list[dict[str, Any]] = []
        for spec in self.specs:
            d = spec.to_public_dict()
            entry = meta_by_id.get(spec.id) or {}
            prov = normalize_provider_key(spec.provider, spec.id)
            d["provider"] = prov
            d["providerLabel"] = provider_display_label(prov)
            d["apiModel"] = spec.api_model
            d["recommended"] = bool(entry.get("recommended"))
            d["isDefault"] = bool(spec.id == self.default_model_id and self.default_model_id)
            out.append(d)
        return out

    def resolve_spec(self, model_id: str | None) -> ModelEndpointSpec | None:
        """Ищет активную модель по ID или API-имени (exact -> case-insensitive)."""
        clean = str(model_id or "").strip()
        if not clean:
            if self.default_model_id:
                for spec in self.specs:
                    if spec.id == self.default_model_id:
                        return spec
            return self.specs[0] if self.specs else None
        for spec in self.specs:
            if clean == spec.id or clean == spec.api_model:
                return spec
        low = clean.lower()
        for spec in self.specs:
            if low == spec.id.lower() or low == spec.api_model.lower():
                return spec
        return None

    def resolve_for_user(
        self,
        requested_model_id: str | None,
        active_plan_id: str | None,
    ) -> tuple[ModelEndpointSpec | None, str | None, bool]:
        """Безопасно подбирает модель для пользователя с fallback при удалении/отключении.

        Возвращает `(spec_or_none, fallback_from_id, is_locked_requested)`.
        """
        clean_req = str(requested_model_id or "").strip()
        if clean_req:
            exact = self.resolve_spec(clean_req)
            if exact is not None:
                unlocked = is_model_unlocked(
                    exact.id,
                    active_plan_id,
                    plan_overrides=self.required_plans,
                )
                return exact, None, (not unlocked)

        unlocked_specs = [
            s
            for s in self.specs
            if is_model_unlocked(s.id, active_plan_id, plan_overrides=self.required_plans)
        ]
        if not unlocked_specs:
            return None, (clean_req or None), False

        picked: ModelEndpointSpec | None = None
        if clean_req:
            req_prov = infer_model_metadata(clean_req)["provider"]
            picked = next(
                (s for s in unlocked_specs if normalize_provider_key(s.provider, s.id) == req_prov),
                None,
            )
        if picked is None and self.default_model_id:
            picked = next((s for s in unlocked_specs if s.id == self.default_model_id), None)
        if picked is None:
            picked = unlocked_specs[0]
        return picked, (clean_req or None), False


def _merge_override_into_spec(
    spec: ModelEndpointSpec,
    ov: dict[str, Any] | None,
    cfg: TeacherAgentConfig | None,
    key_vault: Any,
) -> tuple[ModelEndpointSpec, bool, bool, bool, int]:
    """Применяет переопределение из `ta_model_catalog` к `ModelEndpointSpec`."""
    is_rec = bool(spec.id == "claude-opus-5-5" or spec.badge == "Рекомендуем")
    if not ov:
        return spec, True, is_rec, False, int(spec.context_window)

    enabled = bool(ov.get("enabled", True))
    is_rec = bool(ov.get("recommended")) if ov.get("recommended") is not None else is_rec
    is_def = bool(ov.get("isDefault", False))
    sort_order = int(ov.get("sortOrder") if ov.get("sortOrder") is not None else 100)

    new_name = str(ov.get("displayName") or "").strip() or spec.name
    new_api = str(ov.get("apiModel") or "").strip() or spec.api_model
    new_prov = str(ov.get("provider") or "").strip() or spec.provider
    if new_prov:
        new_prov = normalize_provider_key(new_prov, spec.id)
    new_sub = str(ov.get("sub")) if ov.get("sub") is not None and str(ov.get("sub")).strip() != "" else spec.sub
    new_badge = str(ov.get("badge")) if ov.get("badge") is not None else spec.badge
    raw_tone = str(ov.get("tone") or "").strip().lower()
    new_tone = raw_tone if raw_tone in VALID_TONES else spec.tone

    raw_tl = ov.get("thinkingLevels")
    if isinstance(raw_tl, (list, tuple)):
        thinking_levels = tuple(str(x).strip() for x in raw_tl if str(x).strip())
    else:
        thinking_levels = spec.thinking_levels
    def_eff = str(ov.get("defaultEffort") or "").strip() if ov.get("defaultEffort") is not None else spec.default_effort
    if not thinking_levels:
        def_eff = ""
    elif not def_eff or def_eff not in thinking_levels:
        def_eff = thinking_levels[min(1, len(thinking_levels) - 1)]

    ctx_win = int(ov.get("contextWindow") or 0) or spec.context_window
    explicit_base = str(ov.get("baseUrl") or "").strip().rstrip("/")
    base_url = spec.base_url
    api_key = spec.api_key
    via_gw = spec.via_gateway
    if explicit_base and explicit_base.lower() != spec.base_url.rstrip("/").lower():
        u_base, u_key, u_gw, _ = _resolve_upstream_for_dynamic_model(
            cfg,
            model_id=spec.id,
            api_model=new_api,
            provider=new_prov,
            explicit_base=explicit_base,
            key_vault=key_vault,
            prefer_gateway=spec.via_gateway,
        )
        base_url = u_base or explicit_base
        if u_key:
            api_key = u_key
        via_gw = u_gw

    merged = replace(
        spec,
        name=new_name,
        sub=new_sub,
        badge=new_badge,
        provider=new_prov,
        api_model=new_api,
        base_url=base_url,
        api_key=api_key,
        tone=new_tone,
        thinking_levels=thinking_levels,
        default_effort=def_eff,
        context_window=ctx_win,
        via_gateway=via_gw,
    )
    return merged, enabled, is_rec, is_def, ctx_win


def resolve_live_model_catalog(
    cfg: TeacherAgentConfig | None,
    store: Any = None,
    *,
    key_vault: Any = None,
    new_api_channels: dict[str, Any] | None = None,
    include_disabled: bool = True,
) -> LiveModelCatalog:
    """Собирает единый динамический каталог моделей из ENV, KeyVault, New-API и PG."""
    db_overrides: dict[str, dict[str, Any]] = {}
    if store is not None and hasattr(store, "list_model_catalog_overrides"):
        try:
            db_overrides = dict(store.list_model_catalog_overrides() or {})
        except Exception:
            db_overrides = {}

    gw_channels_map: dict[str, dict[str, Any]] = {}
    if isinstance(new_api_channels, dict):
        raw_ch_models = new_api_channels.get("models")
        if isinstance(raw_ch_models, dict):
            gw_channels_map = {str(k).strip().lower(): v for k, v in raw_ch_models.items() if isinstance(v, dict)}

    vault_model_map: dict[str, list[dict[str, Any]]] = {}
    if key_vault is not None and hasattr(key_vault, "list_active_keys"):
        try:
            for vk in key_vault.list_active_keys() or []:
                if not isinstance(vk, dict):
                    continue
                for m_name in vk.get("models") or []:
                    low_m = str(m_name or "").strip().lower()
                    if low_m and low_m not in {"unknown", "*"}:
                        vault_model_map.setdefault(low_m, []).append(vk)
        except Exception:
            vault_model_map = {}

    # 1. Базовые модели из TeacherAgentConfig
    ordered_ids: list[str] = []
    entries_by_low: dict[str, dict[str, Any]] = {}

    def _register_entry(
        spec: ModelEndpointSpec,
        *,
        source: str,
        built_in: bool,
        upstream_ready: bool,
        sort_order: int,
        base_url_override: str = "",
    ) -> None:
        low_id = spec.id.strip().lower()
        if not low_id or low_id in entries_by_low:
            return
        ov = db_overrides.get(low_id)
        merged_spec, enabled, is_rec, is_def, _ = _merge_override_into_spec(spec, ov, cfg, key_vault)
        eff_sort = int(ov.get("sortOrder")) if (ov and ov.get("sortOrder") is not None) else sort_order
        ch_info = gw_channels_map.get(merged_spec.api_model.lower()) or gw_channels_map.get(low_id) or {}
        ch_count = int(ch_info.get("enabled") or 0)
        vk_list = vault_model_map.get(low_id) or vault_model_map.get(merged_spec.api_model.lower()) or []
        req_plan_ov = str(ov.get("requiredPlan") or "").strip().lower() if ov else ""
        if req_plan_ov:
            req_plan = normalize_plan_id(req_plan_ov)
        else:
            req_plan = required_plan_for_model(merged_spec.id)["id"]

        ordered_ids.append(low_id)
        entries_by_low[low_id] = {
            "low_id": low_id,
            "spec": merged_spec,
            "source": str(ov.get("source") or source) if ov and ov.get("source") == "admin" and not built_in else source,
            "builtIn": built_in,
            "enabled": enabled,
            "recommended": is_rec,
            "isDefault": is_def,
            "sortOrder": eff_sort,
            "origIdx": len(ordered_ids) - 1,
            "requiredPlan": req_plan,
            "upstreamReady": bool(upstream_ready or ch_count > 0 or vk_list or merged_spec.api_key),
            "channelCount": ch_count,
            "vaultKeyCount": len(vk_list),
            "baseUrl": base_url_override or (ov.get("baseUrl") if ov else "") or "",
        }

    for idx, spec in enumerate(getattr(cfg, "model_specs", ()) or ()):
        _register_entry(
            spec,
            source="gateway" if spec.via_gateway else "env",
            built_in=True,
            upstream_ready=bool(spec.api_key),
            sort_order=idx * 10,
        )

    # 2. Модели из активного AiKeyVault (уже заданные на конкретных ключах)
    for vk_low, vk_items in vault_model_map.items():
        if vk_low in entries_by_low:
            continue
        first_vk = vk_items[0]
        raw_model_id = next(
            (str(m).strip() for m in (first_vk.get("models") or []) if str(m).strip().lower() == vk_low),
            vk_low,
        )
        inferred = infer_model_metadata(raw_model_id)
        v_base = str(first_vk.get("baseUrl") or "").strip().rstrip("/")
        v_key = str(first_vk.get("apiKey") or "").strip()
        spec = ModelEndpointSpec(
            id=inferred["id"],
            name=inferred["name"],
            sub=inferred["sub"],
            badge=inferred["badge"],
            provider=inferred["provider"],
            api_model=inferred["id"],
            base_url=v_base,
            api_key=v_key,
            tone=inferred["tone"],
            thinking_levels=tuple(inferred["thinking_levels"]),
            default_effort=inferred["default_effort"],
            context_window=int(inferred["context_window"]),
            via_gateway=False,
        )
        _register_entry(
            spec,
            source="vault",
            built_in=False,
            upstream_ready=bool(v_key),
            sort_order=200,
            base_url_override=v_base,
        )

    # 3. Живые модели из каналов New-API (когда шлюз настроен)
    gw_base = str(getattr(cfg, "new_api_base_url", "") or "").strip().rstrip("/")
    gw_key = str(getattr(cfg, "new_api_api_key", "") or "").strip()
    if gw_base and gw_key and gw_channels_map:
        raw_ch_names = list((new_api_channels or {}).get("models", {}).keys())
        for raw_name in raw_ch_names:
            ch_low = str(raw_name or "").strip().lower()
            if not ch_low or ch_low in entries_by_low:
                continue
            ch_meta = gw_channels_map.get(ch_low) or {}
            if int(ch_meta.get("enabled") or 0) <= 0:
                continue
            inferred = infer_model_metadata(str(raw_name).strip())
            spec = ModelEndpointSpec(
                id=inferred["id"],
                name=inferred["name"],
                sub=inferred["sub"],
                badge=inferred["badge"],
                provider=inferred["provider"],
                api_model=inferred["id"],
                base_url=gw_base,
                api_key=gw_key,
                tone=inferred["tone"],
                thinking_levels=tuple(inferred["thinking_levels"]),
                default_effort=inferred["default_effort"],
                context_window=int(inferred["context_window"]),
                via_gateway=True,
            )
            _register_entry(
                spec,
                source="new_api",
                built_in=False,
                upstream_ready=True,
                sort_order=250,
            )

    # 4. Пользовательские / переопределённые модели из PostgreSQL (ta_model_catalog)
    for db_low, ov in db_overrides.items():
        if db_low in entries_by_low:
            continue
        raw_mid = str(ov.get("modelId") or db_low).strip()
        inferred = infer_model_metadata(raw_mid)
        prov = normalize_provider_key(ov.get("provider") or inferred["provider"], raw_mid)
        api_model = str(ov.get("apiModel") or raw_mid).strip() or raw_mid
        explicit_base = str(ov.get("baseUrl") or "").strip().rstrip("/")
        u_base, u_key, u_gw, u_ready = _resolve_upstream_for_dynamic_model(
            cfg,
            model_id=raw_mid,
            api_model=api_model,
            provider=prov,
            explicit_base=explicit_base,
            key_vault=key_vault,
            prefer_gateway=bool(gw_base and gw_key),
        )
        raw_tl = ov.get("thinkingLevels")
        if isinstance(raw_tl, (list, tuple)):
            tl = tuple(str(x).strip() for x in raw_tl if str(x).strip())
        else:
            tl = tuple(inferred["thinking_levels"])
        def_eff = str(ov.get("defaultEffort") or "").strip() if ov.get("defaultEffort") is not None else inferred["default_effort"]
        if not tl:
            def_eff = ""
        elif not def_eff or def_eff not in tl:
            def_eff = tl[min(1, len(tl) - 1)]
        raw_tone = str(ov.get("tone") or inferred["tone"]).strip().lower()
        tone = raw_tone if raw_tone in VALID_TONES else inferred["tone"]
        spec = ModelEndpointSpec(
            id=raw_mid,
            name=str(ov.get("displayName") or "").strip() or inferred["name"],
            sub=str(ov.get("sub")) if ov.get("sub") is not None and str(ov.get("sub")).strip() != "" else inferred["sub"],
            badge=str(ov.get("badge")) if ov.get("badge") is not None else inferred["badge"],
            provider=prov,
            api_model=api_model,
            base_url=u_base,
            api_key=u_key,
            tone=tone,
            thinking_levels=tl,
            default_effort=def_eff,
            context_window=int(ov.get("contextWindow") or 0) or int(inferred["context_window"]),
            via_gateway=u_gw,
        )
        _register_entry(
            spec,
            source=str(ov.get("source") or "admin"),
            built_in=False,
            upstream_ready=u_ready,
            sort_order=int(ov.get("sortOrder") if ov.get("sortOrder") is not None else 300),
            base_url_override=explicit_base,
        )

    sorted_items = sorted(entries_by_low.values(), key=lambda x: (int(x["sortOrder"]), int(x["origIdx"])))
    active_specs = tuple(item["spec"] for item in sorted_items if item["enabled"])

    required_plans: dict[str, str] = {}
    for item in sorted_items:
        s: ModelEndpointSpec = item["spec"]
        required_plans[s.id.lower()] = item["requiredPlan"]
        if s.api_model and s.api_model.lower() not in required_plans:
            required_plans[s.api_model.lower()] = item["requiredPlan"]

    # Определяем активную модель по умолчанию
    default_model_id = ""
    explicit_defaults = [item["spec"].id for item in sorted_items if item["enabled"] and item["isDefault"]]
    if explicit_defaults:
        default_model_id = explicit_defaults[0]
    elif cfg is not None and cfg.default_model_id:
        cfg_def = next((s.id for s in active_specs if s.id == cfg.default_model_id), "")
        if cfg_def:
            default_model_id = cfg_def
    if not default_model_id:
        free_first = next((s.id for s in active_specs if required_plans.get(s.id.lower()) == "free"), "")
        default_model_id = free_first or (active_specs[0].id if active_specs else "")

    all_entries: list[dict[str, Any]] = []
    for item in sorted_items:
        if not include_disabled and not item["enabled"]:
            continue
        s = item["spec"]
        prov = normalize_provider_key(s.provider, s.id)
        req_p = item["requiredPlan"]
        all_entries.append(
            {
                "id": s.id,
                "name": s.name,
                "apiModel": s.api_model,
                "sub": s.sub,
                "badge": s.badge,
                "provider": prov,
                "providerLabel": provider_display_label(prov),
                "tone": s.tone,
                "hasThinking": bool(s.thinking_levels),
                "thinkingLevels": list(s.thinking_levels),
                "defaultEffort": s.default_effort,
                "contextWindow": int(s.context_window),
                "requiredPlan": req_p,
                "enabled": bool(item["enabled"]),
                "recommended": bool(item["recommended"]),
                "isDefault": bool(s.id == default_model_id and default_model_id),
                "sortOrder": int(item["sortOrder"]),
                "source": item["source"],
                "builtIn": bool(item["builtIn"]),
                "upstreamReady": bool(item["upstreamReady"]),
                "viaGateway": bool(s.via_gateway),
                "channelCount": int(item["channelCount"]),
                "vaultKeyCount": int(item["vaultKeyCount"]),
                "baseUrl": item["baseUrl"] or (s.base_url if not s.via_gateway else ""),
            }
        )

    return LiveModelCatalog(
        specs=active_specs,
        all_entries=all_entries,
        required_plans=required_plans,
        default_model_id=default_model_id,
    )
