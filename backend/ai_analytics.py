"""Аналитика вызовов ИИ, средних дневных трат и умная оценка доступности API-ключей."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import math
import os
import statistics
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from .ai_key_vault import POOL_LABELS, PROVIDER_LABELS as VAULT_PROVIDER_LABELS, VALID_KEY_POOLS, normalize_pool
from .llm_gateway import GATEWAY_TELEMETRY, normalize_new_api_root
from .teacher_agent.dsh_events import _has_price_override, estimate_usage_cost, get_model_price_rub
from .teacher_agent.subscriptions import build_quota_summary, required_plan_for_model

USD_RUB_DEFAULT = 95.0
NEW_API_QUOTA_PER_USD_DEFAULT = 500_000.0

MODEL_PALETTE_20: tuple[str, ...] = (
    "#16a34a",
    "#0070ff",
    "#f97316",
    "#0284c7",
    "#c59b5f",
    "#7c3aed",
    "#e11d48",
    "#0d9488",
    "#d97706",
    "#6366f1",
    "#db2777",
    "#65a30d",
    "#2563eb",
    "#9333ea",
    "#dc2626",
    "#0891b2",
    "#ca8a04",
    "#4f46e5",
    "#ea580c",
    "#059669",
)

_PINNED_MODEL_COLORS: dict[str, str] = {
    "gpt-6-astra": "#16a34a",
    "gpt-6.1-sol": "#2563eb",
    "gpt-6-luna": "#0891b2",
    "claude-sonnet-5-5": "#0070ff",
    "claude-opus-5-5": "#4f46e5",
    "claude-haiku-5-5": "#6366f1",
    "gemini-3.6-flash": "#f97316",
    "gemini-3.5-flash": "#ea580c",
    "gemini-3.5-flash-lite": "#d97706",
    "gemini-3.1-flash-lite": "#ca8a04",
    "gemini-3-flash-preview": "#fb923c",
    "gemma-4-31b-it": "#7c3aed",
    "deepseek-flash": "#0284c7",
    "deepseek-v4-pro": "#0d9488",
    "gigachat3": "#c59b5f",
    "gigachat3-pro": "#b08a4e",
    "gigachat3.5-432b": "#059669",
    "gigachat4-37b": "#10b981",
}

_PROVIDER_LABELS: dict[str, str] = {
    "new_api": "New-API",
    "decision_pool": "Decision 1 Пул",
    "direct_env": "Прямой ключ (.env)",
    "vault": "Добавленный ключ",
}


def _infer_slot_pool(models: list[str], fallback: str = "paid") -> str:
    """Определяет пул (`free`/`paid`/`decision`) для ENV/New-API слота по его моделям."""
    cleaned = [str(m or "").strip() for m in (models or []) if str(m or "").strip()]
    if not cleaned:
        return fallback if fallback in VALID_KEY_POOLS else "paid"
    for m in cleaned:
        low = m.lower()
        req_plan = required_plan_for_model(m)
        plan_id = req_plan.get("id") if isinstance(req_plan, dict) else str(req_plan)
        if low.endswith(":free") or plan_id == "free":
            continue
        return "paid"
    return "free"


def model_color(model_id: str, idx_hint: int = 0) -> str:
    """Возвращает детерминированный контрастный цвет для модели."""
    key = str(model_id or "").strip().lower()
    if key in _PINNED_MODEL_COLORS:
        return _PINNED_MODEL_COLORS[key]
    if not key:
        return MODEL_PALETTE_20[idx_hint % len(MODEL_PALETTE_20)]
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    return MODEL_PALETTE_20[int.from_bytes(digest[:2], "big") % len(MODEL_PALETTE_20)]


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        val = float(raw)
        return val if val > 0 else default
    except ValueError:
        return default


def _parse_iso_utc(raw: Any, fallback: datetime) -> datetime:
    txt = str(raw or "").strip()
    if not txt:
        return fallback
    if txt.endswith("Z"):
        txt = txt[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(txt)
    except ValueError:
        return fallback
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _normalize_window(window: str | None) -> tuple[str, int | None, int]:
    """Возвращает (window_key, window_hours_or_none, rpm_minutes)."""
    w = str(window or "24h").strip().lower()
    if w in {"24h", "1d", "day"}:
        return "24h", 24, 24 * 60
    if w in {"7d", "week"}:
        return "7d", 168, 7 * 24 * 60
    if w in {"30d", "month"}:
        return "30d", 720, 30 * 24 * 60
    if w == "all":
        return "all", None, 24 * 60
    return "24h", 24, 24 * 60


def _percentile_nearest(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil(pct * len(ordered)) - 1))
    return float(ordered[idx])


def _p50(values: list[float]) -> float:
    return _percentile_nearest(values, 0.50)


def _p95(values: list[float]) -> float:
    return _percentile_nearest(values, 0.95)


def _key_suffix(raw_key: str) -> str:
    clean = str(raw_key or "").strip()
    if len(clean) <= 4:
        return "****"
    return f"...{clean[-4:]}"


def _key_hash(raw_key: str) -> str:
    return hashlib.sha256(str(raw_key or "").encode("utf-8")).hexdigest()[:12]


def _collect_direct_env_slots(
    ta_cfg: Any | None,
    ai_cfg: Any | None,
    decision_pool_status: dict[str, Any] | None,
    exclude_key_hashes: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Собирает дедуплицированные прямые ключи из `TeacherAgentConfig` и `AIConfig` без раскрытия секретов."""
    slots: list[dict[str, Any]] = []
    seen_fingerprints: set[tuple[str, str]] = set()
    excluded = {str(h)[:12] for h in (exclude_key_hashes or set()) if str(h).strip()}

    decision_hashes: set[str] = set()
    if ta_cfg is not None:
        for dk in getattr(ta_cfg, "effective_gemini_keys", ()) or ():
            if str(dk or "").strip():
                decision_hashes.add(_key_hash(str(dk).strip()))

    if ta_cfg is not None:
        by_fp: dict[tuple[str, str], dict[str, Any]] = {}
        for spec in getattr(ta_cfg, "model_specs", ()) or ():
            if getattr(spec, "via_gateway", False):
                continue
            raw_key = str(getattr(spec, "api_key", "") or "").strip()
            if not raw_key:
                continue
            prov = str(getattr(spec, "provider", "") or "openai").strip().lower()
            base = str(getattr(spec, "base_url", "") or "").strip().rstrip("/")
            kh = _key_hash(raw_key)
            if kh in excluded:
                continue
            fp = (base, kh)
            seen_fingerprints.add(fp)
            bucket = by_fp.get(fp)
            if bucket is None:
                bucket = {
                    "id": f"env:{prov}:{kh[:8]}",
                    "name": f"Прямой ключ {prov.upper()} ({_key_suffix(raw_key)})",
                    "source": "direct_env",
                    "sourceLabel": _PROVIDER_LABELS["direct_env"],
                    "provider": prov,
                    "keyMasked": f"****{_key_suffix(raw_key)}" if len(raw_key) > 4 else "****",
                    "models": [],
                    "rawStatus": 1,
                    "knownBalance": None,
                    "usedQuotaUsd": 0.0,
                    "responseTimeMs": 0,
                    "requests": 0,
                    "rateLimited": 0,
                    "cooldownRemainingSec": 0,
                    "lastError": "",
                    "sharedWithDecisionPool": kh in decision_hashes,
                    "_providers": {prov},
                }
                by_fp[fp] = bucket
            else:
                provs = bucket["_providers"]
                if prov not in provs:
                    provs.add(prov)
                    bucket["provider"] = "multi"
                    bucket["name"] = f"Мульти-ключ API ({_key_suffix(raw_key)})"
            mid = str(getattr(spec, "id", "") or "").strip()
            if mid and mid not in bucket["models"]:
                bucket["models"].append(mid)
        for bucket in by_fp.values():
            bucket.pop("_providers", None)
            p_slug = _infer_slot_pool(bucket["models"], fallback="paid")
            bucket["pool"] = p_slug
            bucket["poolLabel"] = POOL_LABELS[p_slug]
            slots.append(bucket)

        # Если прямой GigaChat задан без отдельной model_spec (legacy-режим)
        gc_key = str(getattr(ta_cfg, "api_key", "") or "").strip()
        gc_base = str(getattr(ta_cfg, "base_url", "") or "").strip().rstrip("/")
        gc_model = str(getattr(ta_cfg, "model", "") or "gigachat3").strip()
        if gc_key and not (
            getattr(ta_cfg, "new_api_base_url", None)
            and getattr(ta_cfg, "new_api_api_key", None)
            and gc_key == getattr(ta_cfg, "new_api_api_key", None)
        ):
            kh = _key_hash(gc_key)
            fp = (gc_base, kh)
            if kh not in excluded and fp not in seen_fingerprints and not any(kh == x[1] for x in seen_fingerprints):
                seen_fingerprints.add(fp)
                gc_models = [gc_model] if gc_model else ["gigachat3"]
                gc_pool = _infer_slot_pool(gc_models, fallback="paid")
                slots.append(
                    {
                        "id": f"env:gigachat:{kh[:8]}",
                        "name": f"Прямой ключ LLM ({_key_suffix(gc_key)})",
                        "source": "direct_env",
                        "sourceLabel": _PROVIDER_LABELS["direct_env"],
                        "provider": "gigachat",
                        "keyMasked": f"****{_key_suffix(gc_key)}" if len(gc_key) > 4 else "****",
                        "pool": gc_pool,
                        "poolLabel": POOL_LABELS[gc_pool],
                        "models": gc_models,
                        "rawStatus": 1,
                        "knownBalance": None,
                        "usedQuotaUsd": 0.0,
                        "responseTimeMs": 0,
                        "requests": 0,
                        "rateLimited": 0,
                        "cooldownRemainingSec": 0,
                        "lastError": "",
                        "sharedWithDecisionPool": False,
                    }
                )

    if ai_cfg is not None and bool(getattr(ai_cfg, "enabled", False)):
        ai_prov = str(getattr(ai_cfg, "provider", "") or "").strip().lower()
        ai_key = str(getattr(ai_cfg, "api_key", "") or "").strip()
        ai_base = str(getattr(ai_cfg, "base_url", "") or "").strip().rstrip("/")
        if ai_key and ai_prov != "newapi":
            kh = _key_hash(ai_key)
            fp = (ai_base, kh)
            if kh not in excluded and fp not in seen_fingerprints:
                seen_fingerprints.add(fp)
                ai_models = list(
                    dict.fromkeys(
                        str(x)
                        for x in (getattr(ai_cfg, "model", None), getattr(ai_cfg, "model_complex", None))
                        if x
                    )
                )
                ai_pool = _infer_slot_pool(ai_models, fallback="paid")
                slots.append(
                    {
                        "id": f"env:ai:{kh[:8]}",
                        "name": f"AI Proxy {ai_prov.upper()} ({_key_suffix(ai_key)})",
                        "source": "direct_env",
                        "sourceLabel": _PROVIDER_LABELS["direct_env"],
                        "provider": ai_prov or "ai",
                        "keyMasked": f"****{_key_suffix(ai_key)}" if len(ai_key) > 4 else "****",
                        "pool": ai_pool,
                        "poolLabel": POOL_LABELS[ai_pool],
                        "models": ai_models,
                        "rawStatus": 1,
                        "knownBalance": None,
                        "usedQuotaUsd": 0.0,
                        "responseTimeMs": 0,
                        "requests": 0,
                        "rateLimited": 0,
                        "cooldownRemainingSec": 0,
                        "lastError": "",
                        "sharedWithDecisionPool": kh in decision_hashes,
                    }
                )

    # DecisionKeyPool уже агрегируется отдельно; избегаем возврата пустого списка без поля
    _ = decision_pool_status
    return slots


def estimate_smart_key_capacity(
    *,
    channels_summary: dict[str, Any] | None = None,
    decision_pool_status: dict[str, Any] | None = None,
    ta_cfg: Any | None = None,
    ai_cfg: Any | None = None,
    daily_burn_usd: float = 0.0,
    model_usage_24h: dict[str, dict[str, Any]] | None = None,
    quota_per_usd: float | None = None,
    vault_keys: list[dict[str, Any]] | None = None,
    vault_pool_summary: dict[str, Any] | None = None,
    active_catalog_entries: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Умная гибридная оценка доступности API-ключей и оставшейся ёмкости.

    Учитывает три типа ключей:
    1. С известным остатком (`exact`) — каналы New-API с числовым балансом > 0;
    2. С неизвестной квотой токенов/баланса, но с историей исчерпания аналогов (`estimated`) —
       медиана `usedQuota` у авто-отключённых (`status=3`) каналов той же модели/провайдера минус
       текущий расход живого канала;
    3. Со скрытой квотой без аналогов (`unknown`) — здоровье оценивается непрерывно по
       скользящей частоте 429-лимитов, латентности и cooldown-статусу пула без выдумывания остатка.
    """
    q_per_usd = quota_per_usd or _env_float("NEW_API_QUOTA_PER_USD", NEW_API_QUOTA_PER_USD_DEFAULT)
    burn_usd = max(0.0, float(daily_burn_usd or 0.0))
    usage_24h = model_usage_24h or {}

    raw_slots: list[dict[str, Any]] = []
    unused_keys: list[dict[str, Any]] = []
    exhausted_by_model: dict[str, list[float]] = {}
    exhausted_by_type: dict[str, list[float]] = {}

    ch_node = channels_summary if isinstance(channels_summary, dict) else {}
    for idx, ch in enumerate(ch_node.get("channels") or []):
        if not isinstance(ch, dict):
            continue
        st = int(ch.get("status") or 0)
        models_list = [str(m).strip() for m in (ch.get("models") or []) if str(m).strip()]
        ch_type = str(ch.get("type") if ch.get("type") is not None else "newapi")
        raw_used = float(ch.get("usedQuota") or 0.0)
        used_usd = max(0.0, raw_used / q_per_usd)
        raw_bal = ch.get("balance")
        known_bal: float | None = None
        if raw_bal is not None and str(raw_bal).strip() != "":
            try:
                bval = float(raw_bal)
                if bval > 0.0:
                    known_bal = bval
            except (TypeError, ValueError):
                known_bal = None

        if st == 3 and used_usd > 0.0:
            for m in models_list:
                exhausted_by_model.setdefault(m, []).append(used_usd)
            exhausted_by_type.setdefault(ch_type, []).append(used_usd)

        ch_pool = _infer_slot_pool(models_list, fallback="paid")
        ch_name = str(ch.get("name") or f"channel-{idx + 1}")
        ch_id = f"ch:{ch.get('id') if ch.get('id') is not None else idx}"
        raw_slots.append(
            {
                "id": ch_id,
                "name": ch_name,
                "source": "new_api",
                "sourceLabel": _PROVIDER_LABELS["new_api"],
                "provider": f"type-{ch_type}" if ch_type != "newapi" else "new_api",
                "channelType": ch_type,
                "pool": ch_pool,
                "poolLabel": POOL_LABELS[ch_pool],
                "models": models_list,
                "rawStatus": st,
                "knownBalance": known_bal,
                "usedQuotaUsd": round(used_usd, 4),
                "responseTimeMs": max(0, int(ch.get("responseTimeMs") or 0)),
                "requests": max(0, int(ch.get("requests") or 0)),
                "rateLimited": max(0, int(ch.get("rateLimited") or 0)),
                "cooldownRemainingSec": 0,
                "lastError": "auto_disabled" if st == 3 else "",
            }
        )
        if st == 3:
            unused_keys.append(
                {
                    "id": ch_id,
                    "vaultId": None,
                    "source": "new_api",
                    "sourceLabel": _PROVIDER_LABELS["new_api"],
                    "pool": ch_pool,
                    "poolLabel": POOL_LABELS[ch_pool],
                    "label": ch_name,
                    "keyMasked": ch_name,
                    "provider": f"type-{ch_type}" if ch_type != "newapi" else "new_api",
                    "providerLabel": _PROVIDER_LABELS["new_api"],
                    "models": models_list,
                    "reason": (
                        f"Авто-отключён · израсходовано ${used_usd:.2f}"
                        if used_usd > 0
                        else "Авто-отключён провайдером (квота/429)"
                    ),
                    "requests": max(0, int(ch.get("requests") or 0)),
                    "successCount": max(0, int(ch.get("requests") or 0) - int(ch.get("rateLimited") or 0)),
                    "trashedAt": None,
                    "canRestore": False,
                    "canDelete": False,
                }
            )

    dp_node = decision_pool_status if isinstance(decision_pool_status, dict) else {}
    decision_model = (
        str(getattr(ta_cfg, "gemini_decision_model", "") or "gemini-3.1-flash-lite").strip()
        if ta_cfg is not None
        else "gemini-3.1-flash-lite"
    )
    dp_raw_slots: list[dict[str, Any]] = []
    for idx, sl in enumerate(dp_node.get("slots") or []):
        if not isinstance(sl, dict):
            continue
        avail_flag = bool(sl.get("available"))
        cd_sec = max(0, int(sl.get("cooldownRemainingSec") or 0))
        last_err = str(sl.get("lastError") or "").strip()
        if last_err in {"http_401", "http_403"}:
            raw_st = -1  # invalid key
        elif not avail_flag or cd_sec > 0:
            raw_st = 2  # cooldown
        else:
            raw_st = 1
        key_suffix = str(sl.get("keySuffix") or "****").strip()
        dp_slot = {
            "id": f"dp:{idx}",
            "name": f"Decision ключ #{idx + 1} ({key_suffix})",
            "source": "decision_pool",
            "sourceLabel": _PROVIDER_LABELS["decision_pool"],
            "provider": "gemini",
            "channelType": "gemini_decision",
            "pool": "decision",
            "poolLabel": POOL_LABELS["decision"],
            "keyMasked": key_suffix,
            "models": [decision_model],
            "rawStatus": raw_st,
            "knownBalance": None,
            "usedQuotaUsd": 0.0,
            "responseTimeMs": 0,
            "requests": max(0, int(sl.get("requests") or 0)),
            "rateLimited": max(0, int(sl.get("rateLimited") or 0)),
            "cooldownRemainingSec": cd_sec,
            "lastError": last_err,
            "_suffix4": key_suffix[-4:] if len(key_suffix) >= 4 and "*" not in key_suffix[-4:] else "",
        }
        dp_raw_slots.append(dp_slot)

    # Ключи из PostgreSQL-хранилища (ai_key_vault): активные + cooldown -> в слоты, trash -> в свалку
    vault_list = [vk for vk in (vault_keys or []) if isinstance(vk, dict)]
    vault_key_hashes: set[str] = set()
    consumed_dp_indices: set[int] = set()
    for vk in vault_list:
        kh_full = str(vk.get("keyHash") or "").strip()
        if kh_full:
            vault_key_hashes.add(kh_full[:12])
        vk_pool = normalize_pool(vk.get("pool"))
        vk_status = str(vk.get("status") or "active").strip().lower()
        vk_id = str(vk.get("id") or "").strip()
        vk_masked = str(vk.get("keyMasked") or "****").strip()
        vk_prov = str(vk.get("provider") or ("gemini" if vk_pool == "decision" else "openai_compatible")).strip().lower()
        vk_prov_label = str(vk.get("providerLabel") or VAULT_PROVIDER_LABELS.get(vk_prov) or vk_prov)
        vk_models = [str(m).strip() for m in (vk.get("models") or []) if str(m).strip()]
        if vk_pool == "decision" and not vk_models:
            vk_models = [decision_model]
        vk_label = str(vk.get("label") or "").strip() or f"{vk_prov_label} ({vk_masked})"
        vk_reqs = max(0, int(vk.get("requests") or 0))
        vk_succ = max(0, int(vk.get("successCount") or 0))
        vk_rl = max(0, int(vk.get("rateLimitedCount") or 0))

        if vk_status == "trash":
            unused_keys.append(
                {
                    "id": f"vault:{vk_id}",
                    "vaultId": vk_id,
                    "source": "vault",
                    "sourceLabel": _PROVIDER_LABELS["vault"],
                    "pool": vk_pool,
                    "poolLabel": POOL_LABELS[vk_pool],
                    "label": vk_label,
                    "keyMasked": vk_masked,
                    "provider": vk_prov,
                    "providerLabel": vk_prov_label,
                    "models": vk_models,
                    "reason": str(vk.get("trashReason") or vk.get("lastError") or "Перемещён в свалку"),
                    "requests": vk_reqs,
                    "successCount": vk_succ,
                    "trashedAt": vk.get("trashedAt"),
                    "canRestore": True,
                    "canDelete": True,
                }
            )
            continue

        # Active or cooldown vault key -> merge optional live DecisionPool telemetry without double counting
        cd_sec = max(0, int(vk.get("cooldownRemainingSec") or 0))
        last_err = str(vk.get("lastError") or "").strip()
        raw_st = 2 if (vk_status == "cooldown" or cd_sec > 0) else 1
        vk_suf4 = vk_masked[-4:] if len(vk_masked) >= 4 and "*" not in vk_masked[-4:] else ""

        if vk_pool == "decision" and vk_suf4:
            for d_idx, dp_sl in enumerate(dp_raw_slots):
                if d_idx in consumed_dp_indices:
                    continue
                if dp_sl.get("_suffix4") == vk_suf4:
                    consumed_dp_indices.add(d_idx)
                    vk_reqs = max(vk_reqs, int(dp_sl.get("requests") or 0))
                    vk_rl = max(vk_rl, int(dp_sl.get("rateLimited") or 0))
                    cd_sec = max(cd_sec, int(dp_sl.get("cooldownRemainingSec") or 0))
                    if int(dp_sl.get("rawStatus") or 1) == -1:
                        raw_st = -1
                    elif int(dp_sl.get("rawStatus") or 1) == 2 or cd_sec > 0:
                        raw_st = 2
                    if dp_sl.get("lastError") and not last_err:
                        last_err = str(dp_sl["lastError"])
                    break

        raw_slots.append(
            {
                "id": f"vault:{vk_id}",
                "vaultId": vk_id,
                "name": vk_label,
                "source": "vault",
                "sourceLabel": _PROVIDER_LABELS["vault"],
                "provider": vk_prov,
                "providerLabel": vk_prov_label,
                "channelType": vk_pool,
                "pool": vk_pool,
                "poolLabel": POOL_LABELS[vk_pool],
                "keyMasked": vk_masked,
                "baseUrl": str(vk.get("baseUrl") or ""),
                "models": vk_models,
                "rawStatus": raw_st,
                "knownBalance": None,
                "usedQuotaUsd": 0.0,
                "responseTimeMs": 0,
                "requests": vk_reqs,
                "rateLimited": vk_rl,
                "cooldownRemainingSec": cd_sec,
                "lastError": last_err,
            }
        )

    # Непотреблённые DecisionPool слоты (.env / runtime) + 401/403 в неиспользуемые
    for d_idx, dp_sl in enumerate(dp_raw_slots):
        if d_idx in consumed_dp_indices:
            continue
        dp_sl_clean = dict(dp_sl)
        dp_sl_clean.pop("_suffix4", None)
        raw_slots.append(dp_sl_clean)
        if dp_sl["rawStatus"] == -1:
            unused_keys.append(
                {
                    "id": dp_sl["id"],
                    "vaultId": None,
                    "source": "decision_pool",
                    "sourceLabel": _PROVIDER_LABELS["decision_pool"],
                    "pool": "decision",
                    "poolLabel": POOL_LABELS["decision"],
                    "label": dp_sl["name"],
                    "keyMasked": dp_sl["keyMasked"],
                    "provider": "gemini",
                    "providerLabel": VAULT_PROVIDER_LABELS.get("gemini", "Google Gemini"),
                    "models": dp_sl["models"],
                    "reason": f"Ошибка авторизации ({dp_sl['lastError'] or '401/403'})",
                    "requests": dp_sl["requests"],
                    "successCount": max(0, dp_sl["requests"] - dp_sl["rateLimited"]),
                    "trashedAt": None,
                    "canRestore": False,
                    "canDelete": False,
                }
            )

    raw_slots.extend(
        _collect_direct_env_slots(
            ta_cfg,
            ai_cfg,
            decision_pool_status,
            exclude_key_hashes=vault_key_hashes,
        )
    )

    # Расчёт состояния, healthScore (0..100), effectiveWeight и квот по каждому слоту
    evaluated_slots: list[dict[str, Any]] = []
    by_model_acc: dict[str, dict[str, Any]] = {}

    healthy_keys = 0
    degraded_keys = 0
    cooldown_keys = 0
    exhausted_keys = 0
    disabled_keys = 0
    invalid_keys = 0

    known_quota_cnt = 0
    estimated_quota_cnt = 0
    unknown_quota_cnt = 0
    known_rem_usd = 0.0
    est_unknown_rem_usd = 0.0

    rate_pressures: list[float] = []

    for sl in raw_slots:
        st = sl["rawStatus"]
        models_list: list[str] = list(sl["models"])
        used_usd = float(sl["usedQuotaUsd"] or 0.0)
        known_bal = sl["knownBalance"]
        lat_ms = int(sl["responseTimeMs"] or 0)
        reqs = int(sl["requests"] or 0)
        rl_cnt = int(sl["rateLimited"] or 0)
        cd_sec = int(sl["cooldownRemainingSec"] or 0)
        last_err = str(sl["lastError"] or "")

        # Если per-slot счётчики пустые, опираемся на 24ч статистику моделей из ta_usage_logs
        obs_calls = reqs
        obs_rl = rl_cnt
        if obs_calls == 0 and models_list:
            for m in models_list:
                mu = usage_24h.get(m)
                if mu:
                    obs_calls += int(mu.get("calls") or 0)
                    obs_rl += int(mu.get("rateLimitedCalls") or 0)
                    if lat_ms <= 0 and float(mu.get("avgLatencySec") or 0.0) > 0:
                        lat_ms = int(round(float(mu["avgLatencySec"]) * 1000))

        p429 = obs_rl / (obs_calls + 5.0)
        if st in (1, 2):
            rate_pressures.append(p429)

        quota_mode = "unknown"
        est_cap_usd: float | None = None
        est_rem_usd: float | None = None
        rem_pct: float | None = None
        explanation = ""
        state = "healthy"
        eff_weight = 0.0
        health_score = 0

        if st == -1:
            state = "invalid"
            quota_mode = "invalid"
            invalid_keys += 1
            explanation = f"Невалидный ключ ({last_err or '401/403'})"
        elif st == 3:
            state = "exhausted"
            quota_mode = "exhausted"
            exhausted_keys += 1
            explanation = (
                f"Авто-отключён · израсходовано ${used_usd:.2f}"
                if used_usd > 0
                else "Авто-отключён провайдером (квота/429)"
            )
        elif st == 2:
            state = "cooldown"
            quota_mode = "unknown"
            cooldown_keys += 1
            eff_weight = 0.25
            health_score = 30
            explanation = f"Временный cooldown 429 (ещё ~{cd_sec} с)" if cd_sec > 0 else "Временный cooldown 429"
        elif st != 1:
            state = "disabled"
            quota_mode = "disabled"
            disabled_keys += 1
            explanation = "Отключён вручную"
        else:
            # Активный ключ / канал (status == 1)
            if known_bal is not None and known_bal > 0:
                quota_mode = "exact"
                known_quota_cnt += 1
                known_rem_usd += known_bal
            else:
                # Эмпирическая модель выживаемости по исчерпанным (status=3) аналогам в New-API
                samples: list[float] = []
                if sl.get("source") == "new_api":
                    for m in models_list:
                        samples.extend(exhausted_by_model.get(m, []))
                    if not samples and sl.get("channelType"):
                        samples.extend(exhausted_by_type.get(str(sl["channelType"]), []))

                if samples:
                    est_cap = max(used_usd, float(statistics.median(samples)))
                    est_rem = max(0.0, est_cap - used_usd)
                    quota_mode = "estimated"
                    est_cap_usd = round(est_cap, 4)
                    est_rem_usd = round(est_rem, 4)
                    rem_pct = round((est_rem / est_cap) * 100.0, 1) if est_cap > 0 else 0.0
                    estimated_quota_cnt += 1
                    est_unknown_rem_usd += est_rem
                    sample_word = "аналогу" if len(samples) == 1 else "аналогам"
                    explanation = (
                        f"Квота скрыта · оценка по {len(samples)} исчерп. {sample_word}: "
                        f"~${est_rem:.2f} из ~${est_cap:.2f}"
                    )
                else:
                    quota_mode = "unknown"
                    unknown_quota_cnt += 1

            w = math.exp(-2.5 * p429)
            if lat_ms > 20_000:
                w *= 0.65
            elif lat_ms > 8_000:
                w *= 0.85

            if quota_mode == "exact" and known_bal is not None and known_bal < 0.25:
                w *= 0.45
            elif quota_mode == "estimated" and rem_pct is not None and rem_pct < 15.0:
                w *= 0.50

            eff_weight = round(max(0.0, min(1.0, w)), 3)
            health_score = int(round(eff_weight * 100))

            if eff_weight >= 0.65:
                state = "healthy"
                healthy_keys += 1
            elif eff_weight >= 0.15:
                state = "degraded"
                degraded_keys += 1
            else:
                state = "exhausted"
                exhausted_keys += 1

            if not explanation:
                if quota_mode == "exact" and known_bal is not None:
                    explanation = f"Точный остаток ${known_bal:.2f}"
                elif p429 >= 0.12:
                    explanation = f"Квота скрыта провайдером · повышенные 429 ({int(round(p429 * 100))}%)"
                elif lat_ms > 8_000:
                    explanation = f"Квота скрыта провайдером · задержка {lat_ms / 1000:.1f} с"
                else:
                    explanation = "Квота скрыта провайдером · стабилен по 429 и задержке"

        available_bool = state in ("healthy", "degraded")
        slot_pool = normalize_pool(sl.get("pool") or _infer_slot_pool(models_list, fallback="paid"))
        slot_vault_id = sl.get("vaultId")
        slot_out = {
            "id": sl["id"],
            "vaultId": slot_vault_id,
            "canManage": bool(slot_vault_id),
            "name": sl["name"],
            "source": sl["source"],
            "sourceLabel": sl["sourceLabel"],
            "provider": sl["provider"],
            "providerLabel": sl.get("providerLabel") or VAULT_PROVIDER_LABELS.get(str(sl["provider"] or ""), str(sl["provider"] or "")),
            "pool": slot_pool,
            "poolLabel": POOL_LABELS[slot_pool],
            "keyMasked": sl.get("keyMasked") or "",
            "baseUrl": sl.get("baseUrl") or "",
            "models": models_list,
            "state": state,
            "available": available_bool,
            "quotaMode": quota_mode,
            "knownBalanceUsd": round(known_bal, 4) if known_bal is not None else None,
            "usedQuotaUsd": round(used_usd, 4),
            "estimatedCapUsd": est_cap_usd,
            "estimatedRemainingUsd": est_rem_usd,
            "remainingPct": rem_pct,
            "healthScore": health_score,
            "effectiveWeight": eff_weight,
            "responseTimeMs": lat_ms,
            "requests": obs_calls,
            "rateLimited": obs_rl,
            "cooldownRemainingSec": cd_sec,
            "explanation": explanation,
        }
        evaluated_slots.append(slot_out)

        for m in models_list:
            mb = by_model_acc.setdefault(
                m,
                {
                    "model": m,
                    "totalKeys": 0,
                    "availableKeys": 0,
                    "healthyKeys": 0,
                    "degradedKeys": 0,
                    "cooldownKeys": 0,
                    "exhaustedKeys": 0,
                    "effectiveAvailable": 0.0,
                    "knownRemainingUsd": 0.0,
                    "estimatedRemainingUsd": 0.0,
                    "unknownQuotaKeys": 0,
                },
            )
            mb["totalKeys"] += 1
            if available_bool:
                mb["availableKeys"] += 1
            if state == "healthy":
                mb["healthyKeys"] += 1
            elif state == "degraded":
                mb["degradedKeys"] += 1
            elif state == "cooldown":
                mb["cooldownKeys"] += 1
            elif state in ("exhausted", "invalid"):
                mb["exhaustedKeys"] += 1
            mb["effectiveAvailable"] = round(mb["effectiveAvailable"] + eff_weight, 2)
            if known_bal is not None:
                mb["knownRemainingUsd"] = round(mb["knownRemainingUsd"] + known_bal, 4)
            if est_rem_usd is not None:
                mb["estimatedRemainingUsd"] = round(mb["estimatedRemainingUsd"] + est_rem_usd, 4)
            if quota_mode == "unknown" and available_bool:
                mb["unknownQuotaKeys"] += 1

    total_keys = len(evaluated_slots)
    available_keys = healthy_keys + degraded_keys
    eff_avail_sum = round(sum(float(s["effectiveWeight"]) for s in evaluated_slots), 2)
    avail_pct = round((available_keys / total_keys) * 100.0, 1) if total_keys > 0 else 0.0
    eff_pct = round((eff_avail_sum / total_keys) * 100.0, 1) if total_keys > 0 else 0.0

    total_est_rem_usd = round(known_rem_usd + est_unknown_rem_usd, 4)
    known_runway = round(known_rem_usd / burn_usd, 1) if (burn_usd > 0 and known_quota_cnt > 0) else None
    est_runway = (
        round(total_est_rem_usd / burn_usd, 1)
        if (burn_usd > 0 and (known_quota_cnt + estimated_quota_cnt) > 0)
        else None
    )

    if total_keys == 0 or available_keys == 0:
        confidence = "none"
    elif known_quota_cnt > 0 and estimated_quota_cnt == 0 and unknown_quota_cnt == 0:
        confidence = "exact"
    elif known_quota_cnt > 0:
        confidence = "hybrid"
    elif estimated_quota_cnt > 0:
        confidence = "estimated"
    else:
        confidence = "health_only"

    avg_p429 = sum(rate_pressures) / len(rate_pressures) if rate_pressures else 0.0
    rl_pressure_pct = round(min(100.0, avg_p429 * 100.0), 1)

    if total_keys == 0:
        if unused_keys:
            summary_note = (
                f"Активных ключей нет — {len(unused_keys)} ключей уже перемещены в свалку неиспользуемых."
            )
        else:
            summary_note = "API-ключи и каналы New-API пока не настроены в конфигурации."
    else:
        parts = [f"Доступно {available_keys} из {total_keys} API/ключей (эффективно {eff_avail_sum:.1f})"]
        q_parts: list[str] = []
        if known_quota_cnt > 0:
            q_parts.append(f"{known_quota_cnt} с точным балансом ${known_rem_usd:.2f}")
        if estimated_quota_cnt > 0:
            q_parts.append(f"{estimated_quota_cnt} с эмпирической оценкой ~${est_unknown_rem_usd:.2f}")
        if unknown_quota_cnt > 0:
            q_parts.append(f"{unknown_quota_cnt} со скрытой квотой (контроль 429 и задержки)")
        if q_parts:
            parts.append("; ".join(q_parts))
        if est_runway is not None:
            parts.append(f"ориентировочный запас хода ~{est_runway} дн.")
        elif cooldown_keys > 0:
            parts.append(f"{cooldown_keys} на временном cooldown")
        if unused_keys:
            parts.append(f"в свалке: {len(unused_keys)}")
        summary_note = ". ".join(parts) + "."

    by_model_list = []
    for mb in sorted(by_model_acc.values(), key=lambda x: (-x["totalKeys"], x["model"])):
        low_stock = bool(
            mb["totalKeys"] > 0
            and (
                mb["availableKeys"] == 0
                or (mb["totalKeys"] >= 2 and (mb["availableKeys"] / mb["totalKeys"]) < 0.25)
            )
        )
        by_model_list.append({**mb, "lowStock": low_stock})

    pool_summary: dict[str, Any] = {}
    totals_acc = {"total": 0, "usable": 0, "active": 0, "cooldown": 0, "trash": 0}
    for p_slug in VALID_KEY_POOLS:
        p_slots = [s for s in evaluated_slots if s.get("pool") == p_slug]
        p_active = sum(1 for s in p_slots if s.get("available"))
        p_cooldown = sum(1 for s in p_slots if s.get("state") == "cooldown")
        p_slot_dead = sum(1 for s in p_slots if s.get("state") in ("exhausted", "invalid", "disabled"))
        p_vault_trash = sum(1 for u in unused_keys if u.get("pool") == p_slug and u.get("source") == "vault")
        p_trash = p_slot_dead + p_vault_trash
        p_total = len(p_slots) + p_vault_trash
        v_node = (vault_pool_summary or {}).get(p_slug) if isinstance(vault_pool_summary, dict) else None
        pool_summary[p_slug] = {
            "pool": p_slug,
            "label": POOL_LABELS[p_slug],
            "total": p_total,
            "usable": p_active,
            "active": p_active,
            "cooldown": p_cooldown,
            "trash": p_trash,
            "vaultTotal": int((v_node or {}).get("total") or 0),
            "vaultUsable": int((v_node or {}).get("usable") or 0),
            "vaultTrash": int((v_node or {}).get("trash") or p_vault_trash),
        }
        totals_acc["total"] += p_total
        totals_acc["usable"] += p_active
        totals_acc["active"] += p_active
        totals_acc["cooldown"] += p_cooldown
        totals_acc["trash"] += p_trash
    pool_summary["totals"] = totals_acc

    enabled_cat = [
        entry
        for entry in (active_catalog_entries or [])
        if isinstance(entry, dict) and entry.get("enabled", True)
    ]
    if enabled_cat:
        models_total = len(enabled_cat)
        redundant_models = 0
        single_route_models = 0
        zero_route_models = 0
        avail_slot_models: list[set[str]] = []
        for sl in evaluated_slots:
            if not sl.get("available"):
                continue
            mset: set[str] = set()
            for raw_m in sl.get("models") or ():
                ml = str(raw_m or "").strip().lower()
                if not ml:
                    continue
                mset.add(ml)
                if "/" in ml:
                    mset.add(ml.split("/")[-1].strip())
            if mset:
                avail_slot_models.append(mset)
        for entry in enabled_cat:
            id_low = str(entry.get("id") or entry.get("modelId") or "").strip().lower()
            api_low = str(entry.get("apiModel") or "").strip().lower()
            cands = {
                s
                for s in (
                    id_low,
                    api_low,
                    id_low.split("/")[-1].strip() if "/" in id_low else "",
                    api_low.split("/")[-1].strip() if "/" in api_low else "",
                )
                if s
            }
            avail_cnt = sum(1 for mset in avail_slot_models if mset & cands)
            if avail_cnt >= 2:
                redundant_models += 1
            elif avail_cnt == 1:
                single_route_models += 1
            else:
                zero_route_models += 1
        red_scope = "catalog"
    else:
        models_total = len(by_model_list)
        redundant_models = sum(1 for mb in by_model_list if int(mb.get("availableKeys") or 0) >= 2)
        single_route_models = sum(1 for mb in by_model_list if int(mb.get("availableKeys") or 0) == 1)
        zero_route_models = sum(1 for mb in by_model_list if int(mb.get("availableKeys") or 0) <= 0)
        red_scope = "all"
    redundant_pct = round((redundant_models / models_total) * 100.0, 1) if models_total > 0 else 0.0
    redundancy = {
        "modelsTotal": models_total,
        "redundantModels": redundant_models,
        "singleRouteModels": single_route_models,
        "zeroRouteModels": zero_route_models,
        "redundantPct": redundant_pct,
        "scope": red_scope,
    }

    return {
        "totalKeys": total_keys,
        "availableKeys": available_keys,
        "healthyKeys": healthy_keys,
        "degradedKeys": degraded_keys,
        "cooldownKeys": cooldown_keys,
        "exhaustedKeys": exhausted_keys,
        "disabledKeys": disabled_keys,
        "invalidKeys": invalid_keys,
        "effectiveAvailableKeys": eff_avail_sum,
        "availabilityPct": avail_pct,
        "effectiveAvailabilityPct": eff_pct,
        "knownQuotaKeysCount": known_quota_cnt,
        "estimatedQuotaKeysCount": estimated_quota_cnt,
        "unknownQuotaKeysCount": unknown_quota_cnt,
        "knownRemainingUsd": round(known_rem_usd, 4),
        "estimatedUnknownRemainingUsd": round(est_unknown_rem_usd, 4),
        "totalEstimatedRemainingUsd": total_est_rem_usd,
        "knownRunwayDays": known_runway,
        "estimatedTotalRunwayDays": est_runway,
        "runwayConfidence": confidence,
        "rateLimitPressurePct": rl_pressure_pct,
        "summaryNote": summary_note,
        "poolSummary": pool_summary,
        "redundancy": redundancy,
        "unusedKeys": unused_keys,
        "unusedKeysCount": len(unused_keys),
        "byModel": by_model_list,
        "slots": evaluated_slots,
    }


async def _fetch_new_api_overview(
    base_url: str | None,
    admin_token: str | None,
    user_id: str,
    *,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any] | None:
    root = normalize_new_api_root(base_url)
    tok = str(admin_token or "").strip()
    if not root or not tok:
        return None
    url = f"{root}/api/data/"
    headers = {
        "Authorization": f"Bearer {tok}",
        "New-Api-User": str(user_id or "1").strip() or "1",
    }
    try:
        if client is not None:
            resp = await client.get(url, headers=headers, timeout=3.0)
        else:
            async with httpx.AsyncClient(timeout=httpx.Timeout(3.0, connect=1.5)) as lc:
                resp = await lc.get(url, headers=headers)
        if resp.status_code != 200:
            return None
        data = resp.json()
        return data.get("data") if isinstance(data, dict) and isinstance(data.get("data"), dict) else data
    except (httpx.HTTPError, ValueError):
        return None


def _build_continuous_buckets(
    *,
    window_key: str,
    now_local: datetime,
    rows: list[dict[str, Any]],
    tz: ZoneInfo,
) -> tuple[str, list[dict[str, Any]]]:
    """Строит непрерывную временную сетку (24 часовых слота или дневные слоты без пропусков)."""
    bucket_unit = "hour" if window_key == "24h" else "day"
    if window_key == "24h":
        end_hour = now_local.replace(minute=0, second=0, microsecond=0)
        keys: list[tuple[datetime, str]] = []
        for off in range(23, -1, -1):
            bdt = end_hour - timedelta(hours=off)
            lbl = bdt.strftime("%m-%d %H:00") if bdt.hour == 0 or off in (23, 0) else bdt.strftime("%H:00")
            keys.append((bdt, lbl))
    else:
        today = now_local.date()
        if window_key == "7d":
            days_count = 7
        elif window_key == "30d":
            days_count = 30
        else:
            if rows:
                earliest = min(r["_dt_local"].date() for r in rows)
                span = (today - earliest).days + 1
                days_count = max(7, min(60, span))
            else:
                days_count = 14
        keys = []
        for off in range(days_count - 1, -1, -1):
            d = today - timedelta(days=off)
            bdt = datetime(d.year, d.month, d.day, tzinfo=tz)
            keys.append((bdt, d.strftime("%d.%m")))

    buckets_map: dict[str, dict[str, Any]] = {}
    ordered_keys: list[str] = []
    for bdt, lbl in keys:
        k = bdt.strftime("%Y-%m-%d %H") if bucket_unit == "hour" else bdt.strftime("%Y-%m-%d")
        ordered_keys.append(k)
        buckets_map[k] = {
            "ts": bdt.isoformat(),
            "label": lbl,
            "totalCalls": 0,
            "totalTokens": 0,
            "totalCostUsd": 0.0,
            "totalCostRub": 0.0,
            "byModel": {},
        }

    for r in rows:
        dt_loc = r["_dt_local"]
        k = dt_loc.strftime("%Y-%m-%d %H") if bucket_unit == "hour" else dt_loc.strftime("%Y-%m-%d")
        slot = buckets_map.get(k)
        if slot is None:
            continue
        m = r["model"]
        slot["totalCalls"] += 1
        slot["totalTokens"] += r["total_tokens"]
        slot["totalCostUsd"] += r["cost_usd"]
        slot["totalCostRub"] += r["cost_rub"]
        bm = slot["byModel"].setdefault(m, {"calls": 0, "tokens": 0, "costUsd": 0.0, "costRub": 0.0})
        bm["calls"] += 1
        bm["tokens"] += r["total_tokens"]
        bm["costUsd"] += r["cost_usd"]
        bm["costRub"] += r["cost_rub"]

    out: list[dict[str, Any]] = []
    for k in ordered_keys:
        slot = buckets_map[k]
        slot["totalCostUsd"] = round(slot["totalCostUsd"], 6)
        slot["totalCostRub"] = round(slot["totalCostRub"], 2)
        for m, mv in slot["byModel"].items():
            mv["costUsd"] = round(mv["costUsd"], 6)
            mv["costRub"] = round(mv["costRub"], 2)
        out.append(slot)
    return bucket_unit, out


async def build_ai_analytics_payload(
    *,
    ta_store: Any,
    db: Any | None = None,
    ta_cfg: Any | None = None,
    ai_cfg: Any | None = None,
    channels_summary: dict[str, Any] | None = None,
    decision_pool_status: dict[str, Any] | None = None,
    vault_keys: list[dict[str, Any]] | None = None,
    vault_pool_summary: dict[str, Any] | None = None,
    active_catalog_entries: list[dict[str, Any]] | None = None,
    window: str = "24h",
    model_filter: str = "all",
    http_client: httpx.AsyncClient | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Собирает единый payload аналитики вызовов оркестратора, дневных трат и умного пула ключей."""
    window_key, window_hours, default_minutes = _normalize_window(window)
    clean_model_filter = str(model_filter or "all").strip()
    if clean_model_filter.lower() in {"", "all"}:
        clean_model_filter = "all"

    tz_name = str(getattr(ta_cfg, "tz_name", "") or "Asia/Yakutsk")
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("Asia/Yakutsk")

    ref_now_utc = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    now_local = ref_now_utc.astimezone(tz)
    pricing_settings = (
        ta_store.get_pricing_settings()
        if (ta_store is not None and hasattr(ta_store, "get_pricing_settings"))
        else None
    )
    usd_rub = (
        float(pricing_settings["usdRubRate"])
        if isinstance(pricing_settings, dict) and float(pricing_settings.get("usdRubRate") or 0.0) > 0.0
        else _env_float("USD_RUB_RATE", USD_RUB_DEFAULT)
    )

    cutoff_iso: str | None = None
    if window_hours is not None:
        cutoff_iso = (ref_now_utc - timedelta(hours=window_hours)).isoformat()

    cutoff_24h_iso = (ref_now_utc - timedelta(hours=24)).isoformat()

    raw_rows: list[dict[str, Any]] = []
    raw_24h_rows: list[dict[str, Any]] = []
    if ta_store is not None:
        with ta_store.connection() as conn:
            sql = """
                SELECT id, owner_id, session_id, request_id, agent_mode, provider, model,
                       steps, input_tokens, cache_read_tokens, cache_write_tokens, output_tokens,
                       total_tokens, cost_usd, cost_rub, duration_ms, ttft_ms, status, error_code, created_at
                FROM ta_usage_logs
                WHERE NOT (steps = 0 AND COALESCE(status, 'ok') = 'ok')
            """
            params: list[Any] = []
            if cutoff_iso is not None:
                sql += " AND created_at >= %s"
                params.append(cutoff_iso)
            sql += " ORDER BY created_at ASC"
            raw_rows = list(conn.execute(sql, params).fetchall())

            # Отдельный срез 24ч для оценки свежего здоровья ключей при широких окнах
            if window_key != "24h":
                raw_24h_rows = list(
                    conn.execute(
                        """
                        SELECT model, status, duration_ms
                        FROM ta_usage_logs
                        WHERE NOT (steps = 0 AND COALESCE(status, 'ok') = 'ok')
                          AND created_at >= %s
                        """,
                        (cutoff_24h_iso,),
                    ).fetchall()
                )
            else:
                raw_24h_rows = raw_rows

    # Соберём 24ч статистику по моделям до фильтрации по модели
    model_usage_24h: dict[str, dict[str, Any]] = {}
    all_seen_models: set[str] = set()
    for r in raw_24h_rows:
        m = str(r.get("model") or "unknown").strip() or "unknown"
        st = str(r.get("status") or "ok").strip().lower()
        dur = max(0, int(r.get("duration_ms") or 0))
        b = model_usage_24h.setdefault(
            m,
            {"calls": 0, "rateLimitedCalls": 0, "errorCalls": 0, "latSumMs": 0, "latCnt": 0},
        )
        b["calls"] += 1
        if st == "rate_limited":
            b["rateLimitedCalls"] += 1
        elif st not in {"ok", "cancelled"}:
            b["errorCalls"] += 1
        if dur > 0:
            b["latSumMs"] += dur
            b["latCnt"] += 1
    for m, b in model_usage_24h.items():
        b["avgLatencySec"] = round((b["latSumMs"] / b["latCnt"]) / 1000.0, 2) if b["latCnt"] > 0 else 0.0

    price_overrides = (
        ta_store.get_model_prices_overrides()
        if (ta_store is not None and hasattr(ta_store, "get_model_prices_overrides"))
        else {}
    )
    parsed_rows: list[dict[str, Any]] = []
    for r in raw_rows:
        m = str(r.get("model") or "unknown").strip() or "unknown"
        all_seen_models.add(m)
        if clean_model_filter != "all" and m.lower() != clean_model_filter.lower():
            continue
        dt_utc = _parse_iso_utc(r.get("created_at"), ref_now_utc)
        inp = max(0, int(r.get("input_tokens") or 0))
        cr = max(0, int(r.get("cache_read_tokens") or 0))
        cw = max(0, int(r.get("cache_write_tokens") or 0))
        out = max(0, int(r.get("output_tokens") or 0))
        tot = max(0, int(r.get("total_tokens") or (inp + cr + cw + out)))
        cusd = max(0.0, float(r.get("cost_usd") or 0.0))
        crub = max(0.0, float(r.get("cost_rub") or 0.0))
        if (
            (price_overrides and tot > 0 and _has_price_override(m, price_overrides))
            or (tot > 0 and cusd <= 0.0 and crub <= 0.0)
        ):
            cusd, crub = estimate_usage_cost(
                m,
                {
                    "inputTokens": inp,
                    "cacheReadTokens": cr,
                    "cacheWriteTokens": cw,
                    "outputTokens": out,
                    "totalTokens": tot,
                },
                price_overrides=price_overrides,
                usd_rub_rate=usd_rub,
            )
        elif cusd > 0 and usd_rub > 0:
            crub = round(cusd * usd_rub, 4)
        elif crub > 0 and cusd <= 0 and usd_rub > 0:
            cusd = round(crub / usd_rub, 6)
        st = str(r.get("status") or "ok").strip().lower() or "ok"
        parsed_rows.append(
            {
                "owner_id": str(r.get("owner_id") or "demo-teacher").strip() or "demo-teacher",
                "model": m,
                "provider": str(r.get("provider") or "").strip(),
                "input_tokens": inp,
                "cache_read_tokens": cr,
                "cache_write_tokens": cw,
                "output_tokens": out,
                "total_tokens": tot,
                "cost_usd": cusd,
                "cost_rub": crub,
                "duration_ms": max(0, int(r.get("duration_ms") or 0)),
                "ttft_ms": max(0, int(r.get("ttft_ms") or 0)),
                "status": st,
                "created_at": str(r.get("created_at") or dt_utc.isoformat()),
                "_dt_utc": dt_utc,
                "_dt_local": dt_utc.astimezone(tz),
            }
        )

    # Суммарные KPI по выбранному окну и фильтру модели
    total_calls = len(parsed_rows)
    success_calls = sum(1 for r in parsed_rows if r["status"] == "ok")
    cancelled_calls = sum(1 for r in parsed_rows if r["status"] == "cancelled")
    rate_limited_calls = sum(1 for r in parsed_rows if r["status"] == "rate_limited")
    error_calls = sum(1 for r in parsed_rows if r["status"] not in {"ok", "cancelled"})
    sla_denom = success_calls + error_calls
    success_rate_pct = round((success_calls / sla_denom) * 100.0, 2) if sla_denom > 0 else None

    total_inp = sum(r["input_tokens"] for r in parsed_rows)
    total_cr = sum(r["cache_read_tokens"] for r in parsed_rows)
    total_cw = sum(r["cache_write_tokens"] for r in parsed_rows)
    total_out = sum(r["output_tokens"] for r in parsed_rows)
    total_tok = sum(r["total_tokens"] for r in parsed_rows)
    total_usd = sum(r["cost_usd"] for r in parsed_rows)
    total_rub = sum(r["cost_rub"] for r in parsed_rows)

    denom_cache = total_inp + total_cr + total_cw
    cache_hit_pct = round((total_cr / denom_cache) * 100.0, 1) if denom_cache > 0 else 0.0

    durations_ms = [float(r["duration_ms"]) for r in parsed_rows if r["duration_ms"] > 0]
    avg_latency_sec = round((sum(durations_ms) / len(durations_ms)) / 1000.0, 2) if durations_ms else 0.0
    p95_latency_sec = round(_p95(durations_ms) / 1000.0, 2) if durations_ms else 0.0
    ttft_list_ms = [float(r["ttft_ms"]) for r in parsed_rows if r["ttft_ms"] > 0]
    gw_tel_snap = GATEWAY_TELEMETRY.snapshot()
    if ttft_list_ms:
        avg_ttft_sec = round((sum(ttft_list_ms) / len(ttft_list_ms)) / 1000.0, 3)
        p50_ttft_sec = round(_p50(ttft_list_ms) / 1000.0, 3)
        p95_ttft_sec = round(_p95(ttft_list_ms) / 1000.0, 3)
        ttft_samples = len(ttft_list_ms)
    elif int(gw_tel_snap.get("ttftSamples") or 0) > 0:
        avg_ttft_sec = round(float(gw_tel_snap.get("avgTtftMs") or 0.0) / 1000.0, 3)
        p50_ttft_sec = round(float(gw_tel_snap.get("p50TtftMs") or 0.0) / 1000.0, 3)
        p95_ttft_sec = round(float(gw_tel_snap.get("p95TtftMs") or 0.0) / 1000.0, 3)
        ttft_samples = int(gw_tel_snap.get("ttftSamples") or 0)
    else:
        avg_ttft_sec = 0.0
        p50_ttft_sec = 0.0
        p95_ttft_sec = 0.0
        ttft_samples = 0
    availability_pct = success_rate_pct if success_rate_pct is not None else gw_tel_snap.get("availabilityPct")
    slow_ttft_threshold_sec = round(float(gw_tel_snap.get("slowTtftThresholdMs") or 5000.0) / 1000.0, 1)
    slow_demotions_total = int(gw_tel_snap.get("slowDemotionsTotal") or 0)
    demoted_routes_count = len(gw_tel_snap.get("demotedRoutes") or [])
    total_dur_sec = sum(durations_ms) / 1000.0
    ok_out_tokens = sum(r["output_tokens"] for r in parsed_rows if r["status"] == "ok" and r["duration_ms"] > 0)
    throughput_tps = round(ok_out_tokens / total_dur_sec, 1) if total_dur_sec > 0 and ok_out_tokens > 0 else 0.0

    if window_hours is not None:
        rpm_minutes = float(default_minutes)
    elif parsed_rows:
        span_sec = max(60.0, (ref_now_utc - parsed_rows[0]["_dt_utc"]).total_seconds())
        rpm_minutes = span_sec / 60.0
    else:
        rpm_minutes = 60.0

    avg_rpm = round(total_calls / rpm_minutes, 2) if total_calls > 0 else 0.0
    avg_tpm = round(total_tok / rpm_minutes, 1) if total_tok > 0 else 0.0
    avg_tok_per_call = round(total_tok / total_calls) if total_calls > 0 else 0

    minute_counts: dict[str, int] = {}
    for r in parsed_rows:
        mk = r["_dt_utc"].strftime("%Y-%m-%d %H:%M")
        minute_counts[mk] = minute_counts.get(mk, 0) + 1
    peak_rpm = max(minute_counts.values()) if minute_counts else 0

    # Временной ряд для графиков (столбцы / области / линии)
    bucket_unit, buckets = _build_continuous_buckets(
        window_key=window_key,
        now_local=now_local,
        rows=parsed_rows,
        tz=tz,
    )

    # Расчёт средних дневных трат (календарное среднее + EWMA тренд + прогноз 30 дней)
    daily_cost_map: dict[Any, float] = {}
    daily_rub_map: dict[Any, float] = {}
    daily_tok_map: dict[Any, int] = {}
    daily_call_map: dict[Any, int] = {}
    for r in parsed_rows:
        d = r["_dt_local"].date()
        daily_cost_map[d] = daily_cost_map.get(d, 0.0) + r["cost_usd"]
        daily_rub_map[d] = daily_rub_map.get(d, 0.0) + r["cost_rub"]
        daily_tok_map[d] = daily_tok_map.get(d, 0) + r["total_tokens"]
        daily_call_map[d] = daily_call_map.get(d, 0) + 1

    today_date = now_local.date()
    today_cost_usd = round(daily_cost_map.get(today_date, 0.0), 4)
    today_cost_rub = round(daily_rub_map.get(today_date, 0.0), 2)
    elapsed_hours_today = (
        now_local.hour + (now_local.minute / 60.0) + (now_local.second / 3600.0)
    )
    today_proj_usd = (
        round(today_cost_usd * (24.0 / max(1.0, elapsed_hours_today)), 4)
        if today_cost_usd > 0
        else 0.0
    )
    today_proj_rub = (
        round(today_cost_rub * (24.0 / max(1.0, elapsed_hours_today)), 2)
        if today_cost_rub > 0
        else 0.0
    )

    if window_key == "24h":
        active_span_days = 1.0
        avg_daily_usd = total_usd
        avg_daily_rub = total_rub
        ewma_usd = total_usd
        ewma_rub = total_rub
    else:
        win_days_cap = 7 if window_key == "7d" else (30 if window_key == "30d" else 60)
        if parsed_rows:
            first_date = min(daily_cost_map.keys())
            span_days = max(1, min(win_days_cap, (today_date - first_date).days + 1))
        else:
            span_days = win_days_cap
        active_span_days = float(span_days)
        avg_daily_usd = total_usd / active_span_days
        avg_daily_rub = total_rub / active_span_days

        start_d = today_date - timedelta(days=span_days - 1)
        series_usd = [daily_cost_map.get(start_d + timedelta(days=i), 0.0) for i in range(span_days)]
        series_rub = [daily_rub_map.get(start_d + timedelta(days=i), 0.0) for i in range(span_days)]
        alpha = 0.35
        ewma_usd = series_usd[0] if series_usd else 0.0
        ewma_rub = series_rub[0] if series_rub else 0.0
        for idx_d in range(1, len(series_usd)):
            ewma_usd = alpha * series_usd[idx_d] + (1.0 - alpha) * ewma_usd
            ewma_rub = alpha * series_rub[idx_d] + (1.0 - alpha) * ewma_rub

    today_vs_avg_pct = (
        round(((today_cost_usd - avg_daily_usd) / avg_daily_usd) * 100.0, 1)
        if avg_daily_usd > 0
        else 0.0
    )
    # Экономия кэша: точная разница стоимости (входная ставка − ставка чтения кэша) по прайсу каждой модели
    avg_1m_usd = (total_usd / (total_tok / 1_000_000.0)) if total_tok > 0 and total_usd > 0 else 0.0
    cache_saved_rub_raw = 0.0
    for r in parsed_rows:
        cr_tok = r["cache_read_tokens"]
        if cr_tok <= 0:
            continue
        in_r, cr_r, _ = get_model_price_rub(
            r["model"],
            price_overrides=price_overrides,
            usd_rub_rate=usd_rub,
        )
        if in_r > cr_r:
            cache_saved_rub_raw += (cr_tok * (in_r - cr_r)) / 1_000_000.0
    cache_saved_rub = round(cache_saved_rub_raw, 2)
    cache_saved_usd = round(cache_saved_rub_raw / usd_rub, 4) if usd_rub > 0 else 0.0

    daily_burn = {
        "avgDailyCostUsd": round(avg_daily_usd, 4),
        "avgDailyCostRub": round(avg_daily_rub, 2),
        "ewmaDailyCostUsd": round(ewma_usd, 4),
        "ewmaDailyCostRub": round(ewma_rub, 2),
        "todayCostUsd": today_cost_usd,
        "todayCostRub": today_cost_rub,
        "todayProjectedCostUsd": today_proj_usd,
        "todayProjectedCostRub": today_proj_rub,
        "todayVsAvgPct": today_vs_avg_pct,
        "projectedMonthlyUsd": round((ewma_usd if ewma_usd > 0 else avg_daily_usd) * 30.0, 2),
        "projectedMonthlyRub": round((ewma_rub if ewma_rub > 0 else avg_daily_rub) * 30.0, 2),
        "avgDailyTokens": round(total_tok / active_span_days) if active_span_days > 0 else 0,
        "avgDailyCalls": round(total_calls / active_span_days, 1) if active_span_days > 0 else 0.0,
        "activeDays": len(daily_cost_map),
        "spanDays": int(active_span_days),
        "effectiveCostPer1MTokensUsd": round(avg_1m_usd, 4),
        "cacheSavedUsd": cache_saved_usd,
        "cacheSavedRub": cache_saved_rub,
    }

    # Умный анализ пула API/ключей
    burn_for_runway = ewma_usd if ewma_usd > 0 else avg_daily_usd
    smart_keys = estimate_smart_key_capacity(
        channels_summary=channels_summary,
        decision_pool_status=decision_pool_status,
        ta_cfg=ta_cfg,
        ai_cfg=ai_cfg,
        daily_burn_usd=burn_for_runway,
        model_usage_24h=model_usage_24h,
        vault_keys=vault_keys,
        vault_pool_summary=vault_pool_summary,
        active_catalog_entries=active_catalog_entries,
    )
    keys_by_model = {
        str(item["model"]).strip().lower(): item
        for item in (smart_keys.get("byModel") or [])
        if isinstance(item, dict) and item.get("model")
    }

    # Разбивка производительности и квот по моделям
    m_acc: dict[str, dict[str, Any]] = {}
    for r in parsed_rows:
        m = r["model"]
        b = m_acc.setdefault(
            m,
            {
                "calls": 0,
                "success": 0,
                "cancelled": 0,
                "rateLimited": 0,
                "errors": 0,
                "tokens": 0,
                "inputTokens": 0,
                "cacheReadTokens": 0,
                "outputTokens": 0,
                "costUsd": 0.0,
                "costRub": 0.0,
                "latSum": 0,
                "latCnt": 0,
                "ttftsMs": [],
                "okOut": 0,
                "okDurMs": 0,
            },
        )
        b["calls"] += 1
        if r["status"] == "ok":
            b["success"] += 1
            if r["duration_ms"] > 0:
                b["okOut"] += r["output_tokens"]
                b["okDurMs"] += r["duration_ms"]
        elif r["status"] == "cancelled":
            b["cancelled"] += 1
        elif r["status"] == "rate_limited":
            b["rateLimited"] += 1
            b["errors"] += 1
        else:
            b["errors"] += 1
        b["tokens"] += r["total_tokens"]
        b["inputTokens"] += r["input_tokens"]
        b["cacheReadTokens"] += r["cache_read_tokens"]
        b["outputTokens"] += r["output_tokens"]
        b["costUsd"] += r["cost_usd"]
        b["costRub"] += r["cost_rub"]
        if r["duration_ms"] > 0:
            b["latSum"] += r["duration_ms"]
            b["latCnt"] += 1
        if r.get("ttft_ms", 0) > 0:
            b["ttftsMs"].append(float(r["ttft_ms"]))

    perf_models: list[dict[str, Any]] = []
    for idx, (m_id, b) in enumerate(
        sorted(m_acc.items(), key=lambda kv: (-kv[1]["calls"], -kv[1]["costUsd"], kv[0]))
    ):
        c_cnt = b["calls"]
        m_sla_denom = b["success"] + b["errors"]
        sr_pct = round((b["success"] / m_sla_denom) * 100.0, 2) if m_sla_denom > 0 else 100.0
        avg_lat = round((b["latSum"] / b["latCnt"]) / 1000.0, 2) if b["latCnt"] > 0 else 0.0
        tt_list = b["ttftsMs"]
        m_avg_ttft = round((sum(tt_list) / len(tt_list)) / 1000.0, 3) if tt_list else 0.0
        m_p95_ttft = round(_p95(tt_list) / 1000.0, 3) if tt_list else 0.0
        tps = round(b["okOut"] / (b["okDurMs"] / 1000.0), 1) if b["okDurMs"] > 0 and b["okOut"] > 0 else 0.0
        km = keys_by_model.get(m_id.lower()) or {}
        perf_models.append(
            {
                "model": m_id,
                "color": model_color(m_id, idx),
                "calls": c_cnt,
                "successCalls": b["success"],
                "cancelledCalls": b["cancelled"],
                "errorCalls": b["errors"],
                "rateLimitedCalls": b["rateLimited"],
                "successRatePct": sr_pct,
                "avgLatencySec": avg_lat,
                "avgTtftSec": m_avg_ttft,
                "p95TtftSec": m_p95_ttft,
                "throughputTps": tps,
                "totalTokens": b["tokens"],
                "costUsd": round(b["costUsd"], 4),
                "costRub": round(b["costRub"], 2),
                "avgDailyCostUsd": round(b["costUsd"] / active_span_days, 4),
                "avgDailyCostRub": round(b["costRub"] / active_span_days, 2),
                "sharePct": round((c_cnt / total_calls) * 100.0, 1) if total_calls > 0 else 0.0,
                "keysTotal": int(km.get("totalKeys") or 0),
                "keysAvailable": int(km.get("availableKeys") or 0),
                "lowStock": bool(km.get("lowStock")),
            }
        )

    series_models = [
        {"id": pm["model"], "color": pm["color"]}
        for pm in perf_models[:12]
    ]

    # Аналитика по пользователям и маржинальности тарифов
    u_acc: dict[str, dict[str, Any]] = {}
    for r in parsed_rows:
        oid = r["owner_id"]
        ub = u_acc.setdefault(
            oid,
            {
                "ownerId": oid,
                "calls": 0,
                "tokens": 0,
                "inputTokens": 0,
                "cacheReadTokens": 0,
                "cacheWriteTokens": 0,
                "costUsd": 0.0,
                "costRub": 0.0,
                "modelCounts": {},
                "lastActiveAt": r["created_at"],
            },
        )
        ub["calls"] += 1
        ub["tokens"] += r["total_tokens"]
        ub["inputTokens"] += r["input_tokens"]
        ub["cacheReadTokens"] += r["cache_read_tokens"]
        ub["cacheWriteTokens"] += r["cache_write_tokens"]
        ub["costUsd"] += r["cost_usd"]
        ub["costRub"] += r["cost_rub"]
        ub["modelCounts"][r["model"]] = ub["modelCounts"].get(r["model"], 0) + 1
        if r["created_at"] > ub["lastActiveAt"]:
            ub["lastActiveAt"] = r["created_at"]

    def _extract_user_id(oid_val: str) -> int | None:
        raw = str(oid_val or "").strip()
        if raw.isdigit():
            return int(raw)
        if raw.startswith("user-") and raw[5:].isdigit():
            return int(raw[5:])
        if raw.startswith("u:") and raw[2:].isdigit():
            return int(raw[2:])
        return None

    owner_ids = list(u_acc.keys())
    uid_by_owner = {oid: _extract_user_id(oid) for oid in owner_ids}
    sub_lookup_ids: list[str] = []
    for oid in owner_ids:
        sub_lookup_ids.append(oid)
        uid = uid_by_owner.get(oid)
        if uid is not None:
            sub_lookup_ids.append(f"user-{uid}")
            sub_lookup_ids.append(str(uid))

    subs_by_owner: dict[str, dict[str, Any]] = {}
    if ta_store is not None and sub_lookup_ids and hasattr(ta_store, "list_subscriptions_for_owners"):
        try:
            subs_by_owner = ta_store.list_subscriptions_for_owners(sub_lookup_ids)
        except Exception:
            subs_by_owner = {}

    users_meta_by_uid: dict[int, dict[str, Any]] = {}
    numeric_uids = sorted({uid for uid in uid_by_owner.values() if uid is not None})
    if db is not None and numeric_uids:
        try:
            conn_ctx = db.connection() if hasattr(db, "connection") else db._pool.connection()
            with conn_ctx as conn:
                urows = conn.execute(
                    "SELECT id, username, display_name, phone FROM oltp.users WHERE id = ANY(%s)",
                    (numeric_uids,),
                ).fetchall()
                for ur in urows:
                    users_meta_by_uid[int(ur["id"])] = {
                        "username": str(ur["username"] or ""),
                        "displayName": str(ur["display_name"] or ur["username"] or f"ID #{ur['id']}"),
                        "phone": str(ur["phone"] or ""),
                    }
        except Exception:
            users_meta_by_uid = {}

    plan_overrides = (
        ta_store.get_plan_limits_overrides()
        if (ta_store is not None and hasattr(ta_store, "get_plan_limits_overrides"))
        else {}
    )
    resolved_subs_by_owner: dict[str, dict[str, Any]] = {}
    for oid in owner_ids:
        uid = uid_by_owner.get(oid)
        resolved_subs_by_owner[oid] = (
            subs_by_owner.get(oid)
            or (subs_by_owner.get(f"user-{uid}") if uid is not None else None)
            or (subs_by_owner.get(str(uid)) if uid is not None else None)
            or {"planId": "free", "planName": "Бесплатный", "priceRub": 0}
        )

    quota_by_owner: dict[str, dict[str, Any]] = {}
    if ta_store is not None and owner_ids and hasattr(ta_store, "get_owners_quota_summaries"):
        try:
            quota_by_owner = ta_store.get_owners_quota_summaries(
                owner_ids,
                subs_map=resolved_subs_by_owner,
                overrides=plan_overrides,
                model_prices=price_overrides,
                pricing_settings=pricing_settings,
                now_utc=ref_now_utc,
            )
        except Exception:
            quota_by_owner = {}

    user_analytics: list[dict[str, Any]] = []
    for oid, ub in sorted(u_acc.items(), key=lambda kv: (-kv[1]["costUsd"], -kv[1]["calls"])):
        uid = uid_by_owner.get(oid)
        meta = users_meta_by_uid.get(uid, {}) if uid is not None else {}
        sub = resolved_subs_by_owner.get(oid) or {"planId": "free", "planName": "Бесплатный", "priceRub": 0}
        plan_price = int(sub.get("priceRub") or 0)
        denom = ub["inputTokens"] + ub["cacheReadTokens"] + ub["cacheWriteTokens"]
        top_m = max(ub["modelCounts"].items(), key=lambda x: x[1])[0] if ub["modelCounts"] else ""
        c_rub = round(ub["costRub"], 2)
        plan_id_str = str(sub.get("planId") or "free")
        q_user = quota_by_owner.get(oid)
        if q_user is None:
            q_user = build_quota_summary(
                plan_id_str,
                None,
                None,
                overrides=plan_overrides,
                model_prices=price_overrides,
                now_utc=ref_now_utc,
            )
        user_analytics.append(
            {
                "ownerId": oid,
                "userId": uid,
                "displayName": meta.get("displayName") or ("Демо-учитель" if oid == "demo-teacher" else oid),
                "username": meta.get("username") or "",
                "phone": meta.get("phone") or "",
                "planId": plan_id_str,
                "planName": str(sub.get("planName") or "Бесплатный"),
                "planPriceRub": plan_price,
                "calls": ub["calls"],
                "totalTokens": ub["tokens"],
                "cacheHitPct": round((ub["cacheReadTokens"] / denom) * 100.0, 1) if denom > 0 else 0.0,
                "costUsd": round(ub["costUsd"], 4),
                "costRub": c_rub,
                "avgDailyCostRub": round(ub["costRub"] / active_span_days, 2),
                "marginRub": round(plan_price - c_rub, 2),
                "topModel": top_m,
                "lastActiveAt": ub["lastActiveAt"],
                "quota": {
                    "has5hLimit": bool(q_user["has5hLimit"]),
                    "used5hRub": round(float(q_user["used5hRub"]), 2),
                    "limit5hRub": float(q_user["limit5hRub"]),
                    "remaining5hRub": round(float(q_user.get("remaining5hRub") or 0.0), 2),
                    "remaining5hPct": int(q_user["remaining5hPct"]),
                    "used7dRub": round(float(q_user["used7dRub"]), 2),
                    "limit7dRub": float(q_user["limit7dRub"]),
                    "remaining7dRub": round(float(q_user.get("remaining7dRub") or 0.0), 2),
                    "remaining7dPct": int(q_user["remaining7dPct"]),
                    "defaultHas5hLimit": bool(q_user.get("defaultHas5hLimit", q_user["has5hLimit"])),
                    "defaultLimit5hRub": float(q_user.get("defaultLimit5hRub") or 0.0),
                    "defaultLimit7dRub": float(q_user.get("defaultLimit7dRub") or 0.0),
                    "isCustomQuota": bool(q_user.get("isCustomQuota")),
                    "quotaResetAt": q_user.get("quotaResetAt"),
                    "resetAt5h": q_user.get("resetAt5h"),
                    "resetAt7d": q_user.get("resetAt7d"),
                    "resetIn5hSec": q_user.get("resetIn5hSec"),
                    "resetIn7dSec": q_user.get("resetIn7dSec"),
                    "exceeded": bool(q_user["exceeded"]),
                    "exceededWindow": q_user["exceededWindow"],
                },
            }
        )

    # Полный список доступных моделей для фильтра
    config_models = [str(s.id) for s in (getattr(ta_cfg, "model_specs", ()) or ())]
    newapi_models = list((channels_summary or {}).get("models", {}).keys()) if isinstance(channels_summary, dict) else []
    vault_models = [
        str(m).strip()
        for vk in (vault_keys or [])
        if isinstance(vk, dict)
        for m in (vk.get("models") or [])
        if str(m).strip()
    ]
    catalog_models: list[str] = []
    if ta_store is not None and hasattr(ta_store, "list_model_catalog_overrides"):
        try:
            catalog_models = [
                str(entry.get("modelId") or mid).strip()
                for mid, entry in (ta_store.list_model_catalog_overrides() or {}).items()
                if isinstance(entry, dict) and entry.get("enabled", True)
            ]
        except Exception:
            catalog_models = []
    available_models = sorted(
        {m for m in (*all_seen_models, *config_models, *newapi_models, *vault_models, *catalog_models) if m and m != "unknown"}
    )

    newapi_remote_stats: dict[str, Any] | None = None
    if ta_cfg is not None and getattr(ta_cfg, "new_api_base_url", None) and getattr(ta_cfg, "new_api_admin_token", None):
        newapi_remote_stats = await _fetch_new_api_overview(
            ta_cfg.new_api_base_url,
            ta_cfg.new_api_admin_token,
            str(getattr(ta_cfg, "new_api_user_id", "1") or "1"),
            client=http_client,
        )

    gw_enabled = bool(ta_cfg and getattr(ta_cfg, "new_api_base_url", None) and getattr(ta_cfg, "new_api_api_key", None))
    return {
        "window": window_key,
        "modelFilter": clean_model_filter,
        "tzName": tz_name,
        "usdRubRate": usd_rub,
        "generatedAt": ref_now_utc.isoformat(),
        "summary": {
            "totalCalls": total_calls,
            "successCalls": success_calls,
            "cancelledCalls": cancelled_calls,
            "errorCalls": error_calls,
            "rateLimitedCalls": rate_limited_calls,
            "successRatePct": success_rate_pct,
            "totalCostUsd": round(total_usd, 4),
            "totalCostRub": round(total_rub, 2),
            "totalTokens": total_tok,
            "inputTokens": total_inp,
            "cacheReadTokens": total_cr,
            "cacheWriteTokens": total_cw,
            "outputTokens": total_out,
            "cacheHitPct": cache_hit_pct,
            "avgRpm": avg_rpm,
            "peakRpm": peak_rpm,
            "avgTpm": avg_tpm,
            "avgTokensPerCall": avg_tok_per_call,
            "avgLatencySec": avg_latency_sec,
            "p95LatencySec": p95_latency_sec,
            "availabilityPct": availability_pct,
            "avgTtftSec": avg_ttft_sec,
            "p50TtftSec": p50_ttft_sec,
            "p95TtftSec": p95_ttft_sec,
            "ttftSamples": ttft_samples,
            "slowTtftThresholdSec": slow_ttft_threshold_sec,
            "slowDemotionsTotal": slow_demotions_total,
            "demotedRoutesCount": demoted_routes_count,
            "redundancy": smart_keys.get("redundancy") or {},
            "throughputTps": throughput_tps,
        },
        "dailyBurn": daily_burn,
        "performanceByModel": perf_models,
        "timeSeries": {
            "bucketUnit": bucket_unit,
            "models": series_models,
            "buckets": buckets,
        },
        "userAnalytics": user_analytics[:100],
        "smartKeyCapacity": smart_keys,
        "gateway": {
            "enabled": gw_enabled,
            "baseUrl": (getattr(ta_cfg, "new_api_base_url", "") or "") if ta_cfg is not None else "",
            "retryAttempts": int(getattr(ta_cfg, "new_api_retry_attempts", 2)) if ta_cfg is not None else 2,
            "modelsCount": len(config_models),
            "telemetry": gw_tel_snap,
            "newApiConfigured": bool((channels_summary or {}).get("configured")),
            "newApiOk": bool((channels_summary or {}).get("ok")),
            "newApiError": str((channels_summary or {}).get("error") or ""),
            "newApiRemoteStats": newapi_remote_stats,
        },
        "availableModels": available_models,
    }
