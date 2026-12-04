"""Каталог тарифных планов ИИ-помощника (490 ₽ / 1 990 ₽ / 9 900 ₽) и расчёт квот через внутренний бюджет."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any

from .dsh_events import (
    _MODEL_PRICE_ALIASES,
    get_cache_write_multiplier,
    get_model_price_rub,
    get_model_price_usd,
    get_usd_rub_rate,
    normalize_model_price_id,
)

SUBSCRIPTION_PLANS: dict[str, dict[str, Any]] = {
    "free": {
        "id": "free",
        "rank": 0,
        "name": "Бесплатный",
        "priceRub": 0,
        "periodLabel": "навсегда",
        "badge": "Бесплатно",
        "popular": False,
        "tagline": "Базовый доступ к ИИ-помощнику GigaChat 3 в браузере",
        "limitsHighlight": "GigaChat 3 — бесплатно и сразу в браузере",
        "has5hLimit": False,
        "limit5hTokens": 0,
        "limit7dTokens": 0,
        "weeklyUsagePct": 0.0,
        "window5hPct": 0.0,
        "limit5hRub": 0.0,
        "limit7dRub": 0.0,
        "cacheReadWeight": 0.10,
        "quotaMultiplier": "1×",
        "features": (
            "Работает в РФ напрямую из браузера",
            "GigaChat 3 — бесплатно навсегда",
        ),
    },
    "start": {
        "id": "start",
        "rank": 1,
        "name": "Старт",
        "priceRub": 490,
        "periodLabel": "в месяц",
        "badge": "1× лимиты",
        "popular": False,
        "tagline": "Для повседневных учебных и рабочих задач с 11 моделями",
        "limitsHighlight": "11 ИИ-моделей платформы · оплата по СБП и картой РФ",
        "has5hLimit": True,
        "limit5hTokens": 0,
        "limit7dTokens": 0,
        "weeklyUsagePct": 100.0,
        "window5hPct": 20.0,
        "limit5hRub": 24.5,
        "limit7dRub": 122.5,
        "cacheReadWeight": 0.10,
        "quotaMultiplier": "1×",
        "features": (
            "Работает в РФ напрямую из браузера",
            "Оплата по СБП (0%) и картой РФ (МИР)",
            "11 моделей платформы: Opus 5.5, Sonnet 5.5, Sol, DeepSeek V4 Pro, Gemini 3 Flash и быстрые",
        ),
    },
    "pro": {
        "id": "pro",
        "rank": 2,
        "name": "Про",
        "priceRub": 1990,
        "periodLabel": "в месяц",
        "badge": "Популярный · 5×",
        "popular": True,
        "tagline": "Все передовые модели платформы и расширенные квоты",
        "limitsHighlight": "Расширенные квоты (в 5× выше «Старта») за счёт умного кэширования контекста",
        "has5hLimit": True,
        "limit5hTokens": 0,
        "limit7dTokens": 0,
        "weeklyUsagePct": 100.0,
        "window5hPct": 20.0,
        "limit5hRub": 99.5,
        "limit7dRub": 497.5,
        "cacheReadWeight": 0.10,
        "quotaMultiplier": "5×",
        "features": (
            "Работает в РФ напрямую из браузера",
            "Оплата по СБП (0%) и картой РФ (МИР)",
            "Все передовые модели платформы, включая Claude Fable 5.2 и GPT-6 Astra",
            "Расширенные квоты (в 5× выше «Старта») за счёт умного кэширования контекста",
        ),
    },
    "ultra": {
        "id": "ultra",
        "rank": 3,
        "name": "Максимум",
        "priceRub": 9900,
        "periodLabel": "в месяц",
        "badge": "25× · без 5ч лимита",
        "popular": False,
        "tagline": "Без 5-часовых ограничений для интенсивной работы",
        "limitsHighlight": "Без 5-часовых лимитов · максимальный запас (в 5× выше «Про»)",
        "has5hLimit": False,
        "limit5hTokens": 0,
        "limit7dTokens": 0,
        "weeklyUsagePct": 100.0,
        "window5hPct": 0.0,
        "limit5hRub": 0.0,
        "limit7dRub": 2475.0,
        "cacheReadWeight": 0.10,
        "quotaMultiplier": "25×",
        "features": (
            "Работает в РФ напрямую из браузера",
            "Оплата по СБП (0%) и картой РФ (МИР)",
            "Все передовые модели платформы, включая Claude Fable 5.2 и GPT-6 Astra",
            "Максимальные квоты (в 5× выше «Про») за счёт умного кэширования контекста",
            "Нет 5-часовых лимитов — только большой недельный запас",
        ),
    },
}

ALL_PLAN_ORDER: tuple[str, ...] = ("free", "start", "pro", "ultra")
PAID_PLAN_ORDER: tuple[str, ...] = ("start", "pro", "ultra")

MODEL_REQUIRED_PLAN: dict[str, str] = {
    "gigachat3": "free",
    "ai-sage/gigachat3-10b-a1.8b": "free",
    "gigachat3-pro": "free",
    "gigachat/gigachat-3-pro": "free",
    "gigachat3.5-432b": "free",
    "ai-sage/gigachat3.5-432b-a28b": "free",
    "gigachat4-37b": "free",
    "gigachat/gigachat-4-37b-a3": "free",
    "deepseek-harness": "start",
    "deepseek-flash": "start",
    "deepseek-v4-pro": "start",
    "claude-haiku-5-5": "start",
    "claude-sonnet-5-5": "start",
    "claude-opus-5-5": "start",
    "gpt-6-luna": "start",
    "gpt-6.1-sol": "start",
    "gemini-3.6-flash": "start",
    "gemini-3.5-flash": "start",
    "gemini-3.5-flash-lite": "start",
    "gemini-3.1-flash-lite": "start",
    "gemini-3-flash-preview": "start",
    "gemma-4-31b-it": "start",
    "claude-fable-5-2": "pro",
    "gpt-6-astra": "pro",
}

MODEL_PRICE_CATALOG: tuple[dict[str, Any], ...] = (
    {"id": "gigachat3", "name": "GigaChat 3", "provider": "Сбер"},
    {"id": "gigachat3-pro", "name": "GigaChat 3 Pro", "provider": "Сбер"},
    {"id": "gigachat3.5-432b", "name": "GigaChat 3.5", "provider": "Сбер"},
    {"id": "gigachat4-37b", "name": "GigaChat 4", "provider": "Сбер"},
    {"id": "gemma-4-31b-it", "name": "Gemma 4 31B", "provider": "Google Open"},
    {"id": "claude-haiku-5-5", "name": "Claude Haiku 5.5", "provider": "Anthropic"},
    {"id": "gpt-6-luna", "name": "GPT-6 Luna", "provider": "OpenAI"},
    {"id": "deepseek-flash", "name": "DeepSeek Flash", "provider": "DeepSeek"},
    {"id": "gemini-3.1-flash-lite", "name": "Gemini 3.1 Flash Lite", "provider": "Google"},
    {"id": "gemini-3.5-flash-lite", "name": "Gemini 3.5 Flash Lite", "provider": "Google"},
    {"id": "gemini-3.6-flash", "name": "Gemini 3.6 Flash", "provider": "Google"},
    {"id": "gemini-3-flash-preview", "name": "Gemini 3 Flash", "provider": "Google"},
    {"id": "gemini-3.5-flash", "name": "Gemini 3.5 Flash", "provider": "Google"},
    {"id": "deepseek-v4-pro", "name": "DeepSeek V4 Pro", "provider": "DeepSeek"},
    {"id": "claude-sonnet-5-5", "name": "Claude Sonnet 5.5", "provider": "Anthropic"},
    {"id": "gpt-6.1-sol", "name": "GPT-6.1 Sol", "provider": "OpenAI"},
    {"id": "claude-opus-5-5", "name": "Claude Opus 5.5", "provider": "Anthropic"},
    {"id": "claude-fable-5-2", "name": "Claude Fable 5.2", "provider": "Anthropic"},
    {"id": "gpt-6-astra", "name": "GPT-6 Astra", "provider": "OpenAI"},
)

_PUBLIC_PLAN_INTERNAL_KEYS: tuple[str, ...] = (
    "limit5hRub",
    "limit7dRub",
    "limit5hUsd",
    "limit7dUsd",
    "limit5hTokens",
    "limit7dTokens",
    "cacheReadWeight",
    "weeklyUsagePct",
    "window5hPct",
    "baseWeeklyNormRub",
    "defaultBaseWeeklyNormRub",
    "baseWeeklyNormUsd",
    "discountedWeeklyNormRub",
    "discountedWeeklyNormUsd",
    "discountPct",
    "discountMultiplier",
    "usePercentMode",
    "rateMode",
    "rateSource",
    "cbrUsdRubRate",
    "cbrRateDate",
    "cbrFetchedAt",
    "manualUsdRubRate",
)

_PUBLIC_QUOTA_INTERNAL_KEYS: tuple[str, ...] = (
    "used5hRub",
    "used7dRub",
    "limit5hRub",
    "limit7dRub",
    "limit5hUsd",
    "limit7dUsd",
    "remaining5hRub",
    "remaining7dRub",
    "defaultHas5hLimit",
    "defaultLimit5hRub",
    "defaultLimit7dRub",
    "defaultWeeklyUsagePct",
    "defaultWindow5hPct",
    "weeklyUsagePct",
    "window5hPct",
    "baseWeeklyNormRub",
    "defaultBaseWeeklyNormRub",
    "discountedWeeklyNormRub",
    "discountPct",
    "discountMultiplier",
    "usePercentMode",
    "rateMode",
    "rateSource",
    "cbrUsdRubRate",
    "cbrRateDate",
    "cbrFetchedAt",
    "manualUsdRubRate",
    "isCustomQuota",
    "quotaResetAt",
    "remaining5hRubPct",
    "remaining7dRubPct",
    "limit5hTokens",
    "limit7dTokens",
    "remaining5hTokensPct",
    "remaining7dTokensPct",
    "raw5hTokens",
    "raw7dTokens",
)


def format_rub(amount: int | float) -> str:
    val = int(round(float(amount or 0)))
    return f"{val:,}".replace(",", " ") + " ₽"


def normalize_plan_id(plan_id: str | None) -> str:
    clean = str(plan_id or "").strip().lower()
    return clean if clean in SUBSCRIPTION_PLANS else "free"


def _parse_bounded_rate(val: Any) -> float | None:
    if val is None or val == "":
        return None
    try:
        cand = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(cand) or cand < 10.0 or cand > 500.0:
        return None
    return round(cand, 4)


def normalize_pricing_settings(pricing_settings: dict[str, Any] | None = None) -> dict[str, Any]:
    """Нормализует уровень скидки подписки (%), режим и официальный курс ЦБ РФ (USD/RUB)."""
    raw = pricing_settings if isinstance(pricing_settings, dict) else {}
    def_rate = round(get_usd_rub_rate(), 4)
    try:
        disc = float(raw.get("discountPct") if raw.get("discountPct") is not None else 0.0)
    except (TypeError, ValueError):
        disc = 0.0
    if not math.isfinite(disc):
        disc = 0.0
    disc = round(max(0.0, min(95.0, disc)), 4)

    cbr_rate = _parse_bounded_rate(raw.get("cbrUsdRubRate"))
    cbr_date = str(raw.get("cbrRateDate") or "").strip()[:32]
    cbr_fetched_at = str(raw.get("cbrFetchedAt") or "").strip()[:64]
    manual_rate = _parse_bounded_rate(raw.get("manualUsdRubRate"))
    raw_mode = str(raw.get("rateMode") or "").strip().lower()

    legacy_rate = _parse_bounded_rate(raw.get("usdRubRate"))
    if manual_rate is None and legacy_rate is not None and (
        raw_mode == "manual"
        or bool(raw.get("hasCustomRate"))
        or (not raw_mode and abs(legacy_rate - def_rate) > 1e-6 and cbr_rate is None)
    ):
        manual_rate = legacy_rate

    rate_mode = "manual" if raw_mode == "manual" or (not raw_mode and manual_rate is not None) else "cbr"
    if rate_mode == "manual" and manual_rate is not None:
        eff_rate = manual_rate
        rate_source = "manual"
    elif cbr_rate is not None:
        eff_rate = cbr_rate
        rate_source = "cbr"
    elif legacy_rate is not None and raw_mode != "manual":
        eff_rate = legacy_rate
        rate_source = "fallback"
    else:
        eff_rate = def_rate
        rate_source = "fallback"

    mult = 1.0 / (1.0 - disc / 100.0) if disc > 0.0 else 1.0
    is_custom = bool(raw.get("isCustom")) if "isCustom" in raw else (disc > 0.0 or (rate_mode == "manual" and manual_rate is not None))
    return {
        "discountPct": disc,
        "discountMultiplier": round(mult, 4),
        "usdRubRate": round(eff_rate, 4),
        "defaultUsdRubRate": round(def_rate, 4),
        "rateMode": rate_mode,
        "rateSource": rate_source,
        "cbrUsdRubRate": cbr_rate,
        "cbrRateDate": cbr_date,
        "cbrFetchedAt": cbr_fetched_at,
        "manualUsdRubRate": manual_rate,
        "isCustom": is_custom,
        "updatedBy": str(raw.get("updatedBy") or ""),
        "updatedAt": str(raw.get("updatedAt") or ""),
    }


def is_model_free_quota(
    model_id: str | None,
    *,
    price_overrides: dict[str, Any] | None = None,
    usd_rub_rate: float | None = None,
) -> bool:
    """Возвращает True, если модель бесплатна (0 ₽ по всем типам токенов)."""
    in_r, cr_r, out_r = get_model_price_rub(
        model_id,
        price_overrides=price_overrides,
        usd_rub_rate=usd_rub_rate,
    )
    return in_r <= 0.0 and cr_r <= 0.0 and out_r <= 0.0


def _is_legacy_token_only_override(ov: dict[str, Any] | None) -> bool:
    """Распознаёт устаревшие токен-переопределения без рублёвого бюджета (0 ₽)."""
    if not isinstance(ov, dict):
        return False
    if bool(ov.get("usePercentMode")):
        return False
    return (
        float(ov.get("limit5hRub") or 0.0) <= 0.0
        and float(ov.get("limit7dRub") or 0.0) <= 0.0
        and (int(ov.get("limit5hTokens") or 0) > 0 or int(ov.get("limit7dTokens") or 0) > 0)
    )


def get_plan(
    plan_id: str | None,
    *,
    overrides: dict[str, dict[str, Any]] | None = None,
    pricing_settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    pid = normalize_plan_id(plan_id)
    base = SUBSCRIPTION_PLANS[pid]
    ov = overrides.get(pid) if isinstance(overrides, dict) else None
    active_ov = ov if (isinstance(ov, dict) and ov and not _is_legacy_token_only_override(ov)) else None
    merged = dict(base)
    pricing = normalize_pricing_settings(pricing_settings)
    disc_pct = pricing["discountPct"]
    disc_mult = pricing["discountMultiplier"]
    usd_rub = pricing["usdRubRate"]

    price_rub = float(merged.get("priceRub") or 0.0)
    default_base_norm_rub = round(price_rub / 4.0, 2)
    if active_ov is not None and active_ov.get("baseWeeklyNormRub") is not None:
        base_norm_rub = round(max(0.0, float(active_ov["baseWeeklyNormRub"])), 2)
    else:
        base_norm_rub = default_base_norm_rub
    disc_norm_rub = round(base_norm_rub * disc_mult, 2)

    if active_ov is not None and active_ov.get("has5hLimit") is not None:
        merged["has5hLimit"] = bool(active_ov["has5hLimit"])
    has_5h = bool(merged.get("has5hLimit", True))

    use_pct = True
    if active_ov is not None and not bool(active_ov.get("usePercentMode", False)):
        use_pct = False
        lim7_rub = round(
            max(0.0, float(active_ov["limit7dRub"])) if active_ov.get("limit7dRub") is not None else float(base.get("limit7dRub") or 0.0),
            2,
        )
        lim5_rub = round(
            max(0.0, float(active_ov["limit5hRub"])) if active_ov.get("limit5hRub") is not None else float(base.get("limit5hRub") or 0.0),
            2,
        )
        if active_ov.get("weeklyUsagePct") is not None:
            w_pct = round(max(0.0, float(active_ov["weeklyUsagePct"])), 2)
        else:
            w_pct = round((lim7_rub / disc_norm_rub) * 100.0, 2) if disc_norm_rub > 0.0 else 0.0
        if active_ov.get("window5hPct") is not None:
            h5_pct = round(max(0.0, float(active_ov["window5hPct"])), 2)
        else:
            h5_pct = round((lim5_rub / lim7_rub) * 100.0, 2) if (has_5h and lim7_rub > 0.0) else 0.0
    else:
        raw_w = active_ov.get("weeklyUsagePct") if active_ov is not None else None
        raw_h5 = active_ov.get("window5hPct") if active_ov is not None else None
        w_pct = round(max(0.0, float(raw_w if raw_w is not None else base.get("weeklyUsagePct") or 0.0)), 2)
        h5_pct = round(max(0.0, min(100.0, float(raw_h5 if raw_h5 is not None else base.get("window5hPct") or 0.0))), 2)
        lim7_rub = round(disc_norm_rub * (w_pct / 100.0), 2) if disc_norm_rub > 0.0 else 0.0
        lim5_rub = round(lim7_rub * (h5_pct / 100.0), 2) if (has_5h and lim7_rub > 0.0) else 0.0

    merged["limit5hRub"] = lim5_rub
    merged["limit7dRub"] = lim7_rub
    merged["limit5hUsd"] = round(lim5_rub / usd_rub, 2) if usd_rub > 0.0 else 0.0
    merged["limit7dUsd"] = round(lim7_rub / usd_rub, 2) if usd_rub > 0.0 else 0.0
    merged["baseWeeklyNormRub"] = base_norm_rub
    merged["defaultBaseWeeklyNormRub"] = default_base_norm_rub
    merged["baseWeeklyNormUsd"] = round(base_norm_rub / usd_rub, 2) if usd_rub > 0.0 else 0.0
    merged["discountedWeeklyNormRub"] = disc_norm_rub
    merged["discountedWeeklyNormUsd"] = round(disc_norm_rub / usd_rub, 2) if usd_rub > 0.0 else 0.0
    merged["weeklyUsagePct"] = w_pct
    merged["window5hPct"] = h5_pct if has_5h else 0.0
    merged["usePercentMode"] = use_pct
    merged["discountPct"] = disc_pct
    merged["discountMultiplier"] = pricing["discountMultiplier"]
    merged["limit5hTokens"] = 0
    merged["limit7dTokens"] = 0
    merged["cacheReadWeight"] = float(base.get("cacheReadWeight") if base.get("cacheReadWeight") is not None else 0.10)
    return {
        **merged,
        "isCustom": active_ov is not None,
        "features": list(merged.get("features") or ()),
        "priceFormatted": format_rub(merged["priceRub"]) if merged["priceRub"] > 0 else "0 ₽",
    }


def list_plan_limits_config(
    overrides: dict[str, dict[str, Any]] | None = None,
    *,
    pricing_settings: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Возвращает настройки лимитов и процентов от недельной нормы по всем 4 тарифам для админки."""
    out: list[dict[str, Any]] = []
    for pid in ALL_PLAN_ORDER:
        ov = overrides.get(pid) if isinstance(overrides, dict) else None
        active_ov = ov if (isinstance(ov, dict) and ov and not _is_legacy_token_only_override(ov)) else None
        def_eff = get_plan(pid, overrides=None, pricing_settings=pricing_settings)
        eff = get_plan(pid, overrides=overrides, pricing_settings=pricing_settings)
        out.append(
            {
                "planId": pid,
                "name": eff["name"],
                "priceRub": int(eff["priceRub"]),
                "priceFormatted": eff["priceFormatted"],
                "badge": eff["badge"],
                "quotaMultiplier": eff["quotaMultiplier"],
                "has5hLimit": bool(eff.get("has5hLimit", True)),
                "weeklyUsagePct": round(float(eff.get("weeklyUsagePct") or 0.0), 2),
                "window5hPct": round(float(eff.get("window5hPct") or 0.0), 2),
                "usePercentMode": bool(eff.get("usePercentMode", True)),
                "baseWeeklyNormRub": round(float(eff.get("baseWeeklyNormRub") or 0.0), 2),
                "defaultBaseWeeklyNormRub": round(float(eff.get("defaultBaseWeeklyNormRub") or 0.0), 2),
                "baseWeeklyNormUsd": round(float(eff.get("baseWeeklyNormUsd") or 0.0), 2),
                "discountedWeeklyNormRub": round(float(eff.get("discountedWeeklyNormRub") or 0.0), 2),
                "discountedWeeklyNormUsd": round(float(eff.get("discountedWeeklyNormUsd") or 0.0), 2),
                "discountPct": round(float(eff.get("discountPct") or 0.0), 4),
                "discountMultiplier": round(float(eff.get("discountMultiplier") or 1.0), 4),
                "limit5hRub": round(float(eff.get("limit5hRub") or 0.0), 2),
                "limit7dRub": round(float(eff.get("limit7dRub") or 0.0), 2),
                "limit5hUsd": round(float(eff.get("limit5hUsd") or 0.0), 2),
                "limit7dUsd": round(float(eff.get("limit7dUsd") or 0.0), 2),
                "isCustom": active_ov is not None,
                "updatedAt": str(active_ov.get("updatedAt") or "") if active_ov is not None else "",
                "updatedBy": str(active_ov.get("updatedBy") or "") if active_ov is not None else "",
                "defaults": {
                    "has5hLimit": bool(def_eff.get("has5hLimit", True)),
                    "baseWeeklyNormRub": round(float(def_eff.get("baseWeeklyNormRub") or 0.0), 2),
                    "weeklyUsagePct": round(float(def_eff.get("weeklyUsagePct") or 0.0), 2),
                    "window5hPct": round(float(def_eff.get("window5hPct") or 0.0), 2),
                    "limit5hRub": round(float(def_eff.get("limit5hRub") or 0.0), 2),
                    "limit7dRub": round(float(def_eff.get("limit7dRub") or 0.0), 2),
                },
            }
        )
    return out


def list_model_prices_config(
    price_overrides: dict[str, dict[str, Any]] | None = None,
    *,
    extra_models: list[Any] | None = None,
    plan_overrides: dict[str, str] | None = None,
    usd_rub_rate: float | None = None,
) -> list[dict[str, Any]]:
    """Возвращает единый каталог прайса моделей ($ и ₽ за 1M токенов) с учётом переопределений и курса."""
    overrides = price_overrides if isinstance(price_overrides, dict) else {}
    entries: list[tuple[str, str, str]] = [
        (str(item["id"]), str(item["name"]), str(item["provider"]))
        for item in MODEL_PRICE_CATALOG
    ]
    seen = {mid for mid, _, _ in entries}
    enabled_by_id: dict[str, bool] = {}
    if isinstance(extra_models, list):
        for raw_m in extra_models:
            if isinstance(raw_m, str):
                mid_raw = raw_m.strip().lower()
                canon = normalize_model_price_id(mid_raw)
                if not canon or canon in seen or mid_raw in _MODEL_PRICE_ALIASES:
                    continue
                seen.add(canon)
                entries.append((canon, raw_m.strip(), "Custom"))
                continue
            if not isinstance(raw_m, dict):
                continue
            mid_raw = str(raw_m.get("id") or raw_m.get("model") or "").strip().lower()
            canon = normalize_model_price_id(mid_raw)
            if not canon:
                continue
            if "enabled" in raw_m:
                enabled_by_id[canon] = bool(raw_m.get("enabled"))
            if canon in seen or mid_raw in _MODEL_PRICE_ALIASES:
                continue
            seen.add(canon)
            mname = str(raw_m.get("name") or raw_m.get("id") or canon).strip() or canon
            mprov = str(raw_m.get("sub") or raw_m.get("provider") or "Custom").strip() or "Custom"
            entries.append((canon, mname, mprov))
    for raw_k in overrides:
        canon = normalize_model_price_id(raw_k)
        if not canon or canon in seen:
            continue
        seen.add(canon)
        entries.append((canon, canon, "Custom"))

    out: list[dict[str, Any]] = []
    for mid, mname, mprov in entries:
        def_in, def_cr, def_out = get_model_price_rub(mid, usd_rub_rate=usd_rub_rate)
        def_in_u, def_cr_u, def_out_u = get_model_price_usd(mid, usd_rub_rate=usd_rub_rate)
        ov = overrides.get(mid)
        has_custom = isinstance(ov, dict) and any(
            ov.get(k) is not None
            for k in ("inputUsd", "cacheReadUsd", "outputUsd", "inputRub", "cacheReadRub", "outputRub")
        )
        raw_cur = (
            str(ov.get("priceCurrency") or ("usd" if ov.get("inputUsd") is not None else "rub")).strip().lower()
            if (isinstance(ov, dict) and has_custom)
            else "usd"
        )
        price_currency = raw_cur if raw_cur in {"usd", "rub"} else "usd"
        eff_in, eff_cr, eff_out = get_model_price_rub(
            mid,
            price_overrides=overrides,
            usd_rub_rate=usd_rub_rate,
        )
        eff_in_u, eff_cr_u, eff_out_u = get_model_price_usd(
            mid,
            price_overrides=overrides,
            usd_rub_rate=usd_rub_rate,
        )
        req_plan = required_plan_for_model(mid, plan_overrides=plan_overrides)
        out.append(
            {
                "modelId": mid,
                "name": mname,
                "provider": mprov,
                "requiredPlan": req_plan["id"],
                "requiredPlanName": req_plan["name"],
                "enabled": enabled_by_id.get(mid, True),
                "priceCurrency": price_currency,
                "inputRub": round(eff_in, 4),
                "cacheReadRub": round(eff_cr, 4),
                "outputRub": round(eff_out, 4),
                "defaultInputRub": round(def_in, 4),
                "defaultCacheReadRub": round(def_cr, 4),
                "defaultOutputRub": round(def_out, 4),
                "inputUsd": round(eff_in_u, 4),
                "cacheReadUsd": round(eff_cr_u, 4),
                "outputUsd": round(eff_out_u, 4),
                "defaultInputUsd": round(def_in_u, 4),
                "defaultCacheReadUsd": round(def_cr_u, 4),
                "defaultOutputUsd": round(def_out_u, 4),
                "isCustom": has_custom,
                "updatedAt": str(ov.get("updatedAt") or "") if isinstance(ov, dict) else "",
                "updatedBy": str(ov.get("updatedBy") or "") if isinstance(ov, dict) else "",
            }
        )
    return out


def _single_row_spent_rub(
    row: dict[str, Any],
    model_id: str | None,
    *,
    model_prices: dict[str, Any] | None = None,
    usd_rub_rate: float | None = None,
) -> tuple[float, int]:
    """Вычисляет списанный виртуальный бюджет (₽) и сырые токены для одной записи или агрегата модели."""
    u = row if isinstance(row, dict) else {}
    inp = max(0, int(u.get("inputTokens") or u.get("input_tokens") or 0))
    cread = max(0, int(u.get("cacheReadTokens") or u.get("cache_read_tokens") or 0))
    cwrite = max(0, int(u.get("cacheWriteTokens") or u.get("cache_write_tokens") or 0))
    outp = max(0, int(u.get("outputTokens") or u.get("output_tokens") or 0))
    raw_tot = max(0, int(u.get("totalTokens") or u.get("total_tokens") or 0))
    parts_sum = inp + cread + cwrite + outp
    raw = max(raw_tot, parts_sum)
    row_cost_rub = max(0.0, float(u.get("costRub") or u.get("cost_rub") or 0.0))

    clean_mid = str(model_id or "").strip()
    if clean_mid:
        in_r, cr_r, out_r = get_model_price_rub(
            clean_mid,
            price_overrides=model_prices,
            usd_rub_rate=usd_rub_rate,
        )
        if in_r <= 0.0 and cr_r <= 0.0 and out_r <= 0.0:
            return 0.0, 0
        if parts_sum > 0:
            cw_mult = get_cache_write_multiplier(clean_mid)
            spent = ((inp + cwrite * cw_mult) * in_r + cread * cr_r + outp * out_r) / 1_000_000.0
            return spent, raw
        if raw_tot > 0:
            if row_cost_rub > 0.0:
                return row_cost_rub, raw_tot
            return (raw_tot * in_r) / 1_000_000.0, raw_tot
        if row_cost_rub > 0.0:
            return row_cost_rub, 0
        return 0.0, 0

    if row_cost_rub > 0.0:
        return row_cost_rub, raw
    in_r, cr_r, out_r = get_model_price_rub(None, usd_rub_rate=usd_rub_rate)
    if parts_sum > 0:
        spent = ((inp + cwrite) * in_r + cread * cr_r + outp * out_r) / 1_000_000.0
        return spent, raw
    if raw_tot > 0:
        return (raw_tot * in_r) / 1_000_000.0, raw_tot
    return 0.0, 0


def spent_rub_from_usage(
    usage: dict[str, Any] | None,
    *,
    model_prices: dict[str, Any] | None = None,
    usd_rub_rate: float | None = None,
) -> tuple[float, int]:
    """Возвращает `(списано_руб, сырые_токены)` с учётом единого прайса моделей."""
    u = usage if isinstance(usage, dict) else {}
    by_model = u.get("byModel")
    if isinstance(by_model, list) and len(by_model) > 0:
        total_rub = 0.0
        raw_sum = 0
        for row in by_model:
            if not isinstance(row, dict):
                continue
            row_rub, row_raw = _single_row_spent_rub(
                row,
                row.get("model"),
                model_prices=model_prices,
                usd_rub_rate=usd_rub_rate,
            )
            total_rub += row_rub
            raw_sum += row_raw
        return round(total_rub, 6), raw_sum

    mod_name = str(u.get("model") or "").strip() or None
    row_rub, row_raw = _single_row_spent_rub(
        u,
        mod_name,
        model_prices=model_prices,
        usd_rub_rate=usd_rub_rate,
    )
    return round(row_rub, 6), row_raw


def required_plan_for_model(
    model_id: str | None,
    *,
    plan_overrides: dict[str, str] | None = None,
) -> dict[str, Any]:
    clean = str(model_id or "").strip().lower()
    if not clean:
        return get_plan("free")
    if isinstance(plan_overrides, dict) and clean in plan_overrides:
        return get_plan(plan_overrides[clean])
    req_id = MODEL_REQUIRED_PLAN.get(clean)
    if req_id is None:
        if clean.startswith("gigachat") or clean.startswith("ai-sage/gigachat"):
            req_id = "free"
        elif any(tok in clean for tok in ("opus", "fable", "astra", "o1-pro", "gpt-5-pro", "o3-pro")):
            req_id = "pro"
        else:
            req_id = "start"
    return get_plan(req_id)


def is_model_unlocked(
    model_id: str | None,
    active_plan_id: str | None,
    *,
    plan_overrides: dict[str, str] | None = None,
) -> bool:
    cur = get_plan(active_plan_id)
    req = required_plan_for_model(model_id, plan_overrides=plan_overrides)
    return int(cur["rank"]) >= int(req["rank"])


def _required_price_label(req_plan: dict[str, Any]) -> str:
    if req_plan["id"] == "free":
        return "Бесплатно"
    if req_plan["id"] == "ultra":
        return format_rub(req_plan["priceRub"])
    return f"от {format_rub(req_plan['priceRub'])}"


def decorate_available_models(
    models: list[dict[str, Any]],
    active_plan_id: str | None,
    *,
    plan_overrides: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Добавляет признак блокировки и требуемый тариф без раскрытия внутренней экономики."""
    cur = get_plan(active_plan_id)
    out: list[dict[str, Any]] = []
    for item in models:
        if not isinstance(item, dict):
            continue
        req = required_plan_for_model(item.get("id"), plan_overrides=plan_overrides)
        locked = int(cur["rank"]) < int(req["rank"])
        cleaned = {k: v for k, v in item.items() if k not in {"quotaWeight", "quotaWeightLabel"}}
        out.append(
            {
                **cleaned,
                "requiredPlan": req["id"],
                "requiredPlanName": req["name"],
                "requiredPriceRub": int(req["priceRub"]),
                "requiredPlanLabel": _required_price_label(req),
                "locked": locked,
            }
        )
    return out


def list_paid_plans_public(
    active_plan_id: str | None,
    models: list[dict[str, Any]] | None = None,
    *,
    overrides: dict[str, dict[str, Any]] | None = None,
    plan_overrides: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Возвращает 3 платных тарифа (490 ₽ / 1 990 ₽ / 9 900 ₽) с динамическим списком моделей."""
    cur = get_plan(active_plan_id, overrides=overrides)
    valid_models = [m for m in (models or []) if isinstance(m, dict) and (m.get("name") or m.get("id"))]
    out: list[dict[str, Any]] = []
    for pid in PAID_PLAN_ORDER:
        plan = get_plan(pid, overrides=overrides)
        for hidden_k in _PUBLIC_PLAN_INTERNAL_KEYS:
            plan.pop(hidden_k, None)
        unlocked_names: list[str] = []
        pro_tier_names: list[str] = []
        if valid_models:
            for m in valid_models:
                req = required_plan_for_model(m.get("id"), plan_overrides=plan_overrides)
                m_label = str(m.get("name") or m.get("id") or "").strip()
                if not m_label:
                    continue
                if int(plan["rank"]) >= int(req["rank"]):
                    unlocked_names.append(m_label)
                    if req["id"] in {"pro", "ultra"} or m.get("recommended"):
                        pro_tier_names.append(m_label)
            features = list(plan.get("features") or ())
            if pid == "start":
                cnt = len(unlocked_names)
                if cnt > 0:
                    preview = ", ".join(unlocked_names[:5]) + (" и др." if cnt > 5 else "")
                    line = f"{cnt} моделей платформы: {preview}"
                    plan["tagline"] = f"Для повседневных учебных и рабочих задач ({cnt} моделей)"
                else:
                    line = "Доступ к активным моделям тарифа «Старт»"
                    plan["tagline"] = "Для повседневных учебных и рабочих задач"
                features = [f for f in features if "моделей платформы" not in f] + [line]
            elif pid in {"pro", "ultra"}:
                adv = pro_tier_names[:4] if pro_tier_names else unlocked_names[:4]
                line = (
                    f"Все передовые модели платформы, включая {', '.join(adv)}"
                    if adv
                    else "Доступ ко всем активным моделям платформы"
                )
                replaced = False
                new_feats: list[str] = []
                for f in features:
                    if "передовые модели" in f:
                        new_feats.append(line)
                        replaced = True
                    else:
                        new_feats.append(f)
                if not replaced:
                    new_feats.append(line)
                features = new_feats
            plan["features"] = features
        out.append(
            {
                **plan,
                "isCurrent": cur["id"] == pid,
                "isIncluded": int(cur["rank"]) >= int(plan["rank"]),
                "unlockedModelNames": unlocked_names,
            }
        )
    return out


def _remaining_pct(used: float, limit: float) -> tuple[int | None, bool]:
    if limit <= 0:
        return None, False
    if used >= limit:
        return 0, True
    pct = int(round(max(0.0, 1.0 - used / limit) * 100.0))
    return max(1, min(100, pct)), False


def _parse_utc_dt(raw: Any) -> datetime | None:
    txt = str(raw or "").strip()
    if not txt:
        return None
    norm = txt[:-1] + "+00:00" if txt.endswith("Z") else txt
    try:
        dt = datetime.fromisoformat(norm)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _compute_window_reset(
    usage: dict[str, Any],
    window_hours: float,
    now_dt: datetime,
    *,
    active: bool,
) -> tuple[str | None, int | None]:
    if not active:
        return None, None
    oldest_raw = usage.get("oldestCreatedAt") or usage.get("oldest_created_at")
    oldest_dt = _parse_utc_dt(oldest_raw)
    if oldest_dt is None:
        return None, None
    reset_dt = oldest_dt + timedelta(hours=float(window_hours))
    rem_sec = int((reset_dt - now_dt).total_seconds())
    if rem_sec <= 0:
        return None, None
    return reset_dt.strftime("%Y-%m-%dT%H:%M:%SZ"), rem_sec


def format_reset_countdown_ru(seconds: int | None) -> str:
    """Форматирует оставшееся до сброса скользящего окна время на русском языке."""
    if seconds is None:
        return ""
    sec = int(seconds)
    if sec <= 0:
        return ""
    total_min = max(1, (sec + 59) // 60)
    days, rem_min = divmod(total_min, 24 * 60)
    hours, mins = divmod(rem_min, 60)
    if days > 0:
        return f"{days} д {hours} ч" if hours > 0 else f"{days} д"
    if hours > 0:
        return f"{hours} ч {mins} мин" if mins > 0 else f"{hours} ч"
    return f"{mins} мин"


def _quota_oldest_created_at(
    usage: dict[str, Any],
    *,
    model_prices: dict[str, Any] | None = None,
    usd_rub_rate: float | None = None,
) -> str | None:
    by_model = usage.get("byModel")
    if isinstance(by_model, list) and len(by_model) > 0:
        has_paid = False
        earliest_dt: datetime | None = None
        for row in by_model:
            if not isinstance(row, dict):
                continue
            row_mid = row.get("model")
            if row_mid and is_model_free_quota(
                row_mid,
                price_overrides=model_prices,
                usd_rub_rate=usd_rub_rate,
            ):
                continue
            row_rub, _ = _single_row_spent_rub(
                row,
                row_mid,
                model_prices=model_prices,
                usd_rub_rate=usd_rub_rate,
            )
            if row_rub <= 0.0:
                continue
            has_paid = True
            row_ts = _parse_utc_dt(row.get("oldestCreatedAt") or row.get("oldest_created_at"))
            if row_ts is not None and (earliest_dt is None or row_ts < earliest_dt):
                earliest_dt = row_ts
        if earliest_dt is not None:
            return earliest_dt.isoformat()
        if not has_paid:
            return None
        top_raw = usage.get("oldestCreatedAt") or usage.get("oldest_created_at")
        return str(top_raw) if top_raw else None

    mod_name = str(usage.get("model") or "").strip()
    if mod_name and is_model_free_quota(
        mod_name,
        price_overrides=model_prices,
        usd_rub_rate=usd_rub_rate,
    ):
        return None
    top_raw = usage.get("oldestCreatedAt") or usage.get("oldest_created_at")
    return str(top_raw) if top_raw else None


def build_quota_summary(
    plan_id: str | None,
    usage_5h: dict[str, Any] | None,
    usage_7d: dict[str, Any] | None,
    *,
    overrides: dict[str, dict[str, Any]] | None = None,
    model_prices: dict[str, Any] | None = None,
    pricing_settings: dict[str, Any] | None = None,
    user_override: dict[str, Any] | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Считает остаток 5-часового и недельного лимита по внутреннему бюджету (₽/$) и время сброса окон."""
    eff_pricing = normalize_pricing_settings(pricing_settings)
    usd_rub = eff_pricing["usdRubRate"]
    plan = get_plan(plan_id, overrides=overrides, pricing_settings=eff_pricing)
    def_plan = get_plan(plan_id, overrides=None, pricing_settings=eff_pricing)
    if now_utc is None:
        now_dt = datetime.now(timezone.utc)
    elif now_utc.tzinfo is None:
        now_dt = now_utc.replace(tzinfo=timezone.utc)
    else:
        now_dt = now_utc.astimezone(timezone.utc)

    u5 = usage_5h if isinstance(usage_5h, dict) else {}
    u7 = usage_7d if isinstance(usage_7d, dict) else {}

    used5_rub, used5_raw = spent_rub_from_usage(u5, model_prices=model_prices, usd_rub_rate=usd_rub)
    used7_rub, used7_raw = spent_rub_from_usage(u7, model_prices=model_prices, usd_rub_rate=usd_rub)

    def_has_5h = bool(plan.get("has5hLimit", True))
    def_lim5_rub = round(max(0.0, float(plan.get("limit5hRub") or 0.0)), 2) if def_has_5h else 0.0
    def_lim7_rub = round(max(0.0, float(plan.get("limit7dRub") or 0.0)), 2)

    uov = user_override if isinstance(user_override, dict) else {}
    has_5h = bool(uov["has5hLimit"]) if uov.get("has5hLimit") is not None else def_has_5h
    lim5_rub = max(0.0, float(uov["limit5hRub"])) if uov.get("limit5hRub") is not None else max(0.0, float(plan.get("limit5hRub") or 0.0))
    lim7_rub = max(0.0, float(uov["limit7dRub"])) if uov.get("limit7dRub") is not None else def_lim7_rub
    is_custom_quota = any(uov.get(k) is not None for k in ("has5hLimit", "limit5hRub", "limit7dRub"))
    quota_reset_at = str(uov.get("quotaResetAt") or "").strip() or None

    if has_5h:
        rem5_rub_pct, ex5 = _remaining_pct(used5_rub, lim5_rub)
        rem5_pct = rem5_rub_pct if rem5_rub_pct is not None else 100
        exceeded_5h = bool(ex5)
        rem5_rub = round(max(0.0, lim5_rub - used5_rub), 2) if lim5_rub > 0.0 else 0.0
    else:
        rem5_pct = 100
        exceeded_5h = False
        rem5_rub = 0.0

    rem7_rub_pct, ex7 = _remaining_pct(used7_rub, lim7_rub)
    rem7_pct = rem7_rub_pct if rem7_rub_pct is not None else 100
    exceeded_7d = bool(ex7)
    rem7_rub = round(max(0.0, lim7_rub - used7_rub), 2) if lim7_rub > 0.0 else 0.0

    exceeded = bool(exceeded_5h or exceeded_7d)
    exceeded_window = "5h" if exceeded_5h else ("7d" if exceeded_7d else None)

    oldest_5h = _quota_oldest_created_at(u5, model_prices=model_prices, usd_rub_rate=usd_rub)
    oldest_7d = _quota_oldest_created_at(u7, model_prices=model_prices, usd_rub_rate=usd_rub)
    reset_at_5h, reset_in_5h_sec = _compute_window_reset(
        {"oldestCreatedAt": oldest_5h},
        5.0,
        now_dt,
        active=bool(has_5h and lim5_rub > 0.0 and used5_rub > 0.0),
    )
    reset_at_7d, reset_in_7d_sec = _compute_window_reset(
        {"oldestCreatedAt": oldest_7d},
        168.0,
        now_dt,
        active=bool(lim7_rub > 0.0 and used7_rub > 0.0),
    )
    active_reset_at = reset_at_5h if exceeded_window == "5h" else (reset_at_7d if exceeded_window == "7d" else None)
    active_reset_sec = reset_in_5h_sec if exceeded_window == "5h" else (reset_in_7d_sec if exceeded_window == "7d" else None)

    r_lim5 = round(lim5_rub, 2) if has_5h else 0.0
    r_lim7 = round(lim7_rub, 2)
    return {
        "planId": plan["id"],
        "planName": plan["name"],
        "has5hLimit": has_5h,
        "quotaMultiplier": plan.get("quotaMultiplier") or "1×",
        "remaining5hPct": rem5_pct,
        "remaining7dPct": rem7_pct,
        "used5hTokens": used5_raw,
        "used7dTokens": used7_raw,
        "used5hRub": round(used5_rub, 4),
        "used7dRub": round(used7_rub, 4),
        "limit5hRub": r_lim5,
        "limit7dRub": r_lim7,
        "limit5hUsd": round(r_lim5 / usd_rub, 2) if usd_rub > 0.0 else 0.0,
        "limit7dUsd": round(r_lim7 / usd_rub, 2) if usd_rub > 0.0 else 0.0,
        "remaining5hRub": rem5_rub,
        "remaining7dRub": rem7_rub,
        "defaultHas5hLimit": def_has_5h,
        "defaultLimit5hRub": def_lim5_rub,
        "defaultLimit7dRub": def_lim7_rub,
        "defaultWeeklyUsagePct": round(float(def_plan.get("weeklyUsagePct") or 0.0), 2),
        "defaultWindow5hPct": round(float(def_plan.get("window5hPct") or 0.0), 2),
        "weeklyUsagePct": round(float(plan.get("weeklyUsagePct") or 0.0), 2),
        "window5hPct": round(float(plan.get("window5hPct") or 0.0), 2),
        "baseWeeklyNormRub": round(float(plan.get("baseWeeklyNormRub") or 0.0), 2),
        "discountedWeeklyNormRub": round(float(plan.get("discountedWeeklyNormRub") or 0.0), 2),
        "discountPct": eff_pricing["discountPct"],
        "discountMultiplier": eff_pricing["discountMultiplier"],
        "usePercentMode": bool(plan.get("usePercentMode", True)),
        "isCustomQuota": is_custom_quota,
        "quotaResetAt": quota_reset_at,
        "exceeded": exceeded,
        "exceededWindow": exceeded_window,
        "resetAt5h": reset_at_5h,
        "resetAt7d": reset_at_7d,
        "resetIn5hSec": reset_in_5h_sec,
        "resetIn7dSec": reset_in_7d_sec,
        "resetAt": active_reset_at,
        "resetInSec": active_reset_sec,
        "requests5h": int(u5.get("requests") or 0),
        "requests7d": int(u7.get("requests") or 0),
        "cacheHit5hPct": float(u5.get("cacheHitPct") or 0.0),
        "cacheHit7dPct": float(u7.get("cacheHitPct") or 0.0),
    }


def public_quota_summary(quota: dict[str, Any] | None) -> dict[str, Any]:
    """Очищает сводку квоты от внутренних рублёвых бюджетов для пользовательского интерфейса."""
    q = dict(quota) if isinstance(quota, dict) else {}
    for hidden_k in _PUBLIC_QUOTA_INTERNAL_KEYS:
        q.pop(hidden_k, None)
    return q


DEFAULT_QUOTA_7D_TO_5H_RATIO: float = 5.0


def compute_proportional_quota_grant(
    cur_quota: dict[str, Any] | None,
    *,
    add_budget_rub: float,
    window: str = "7d",
) -> dict[str, Any]:
    """Считает новые потолки 5ч и 7д при доп. выдаче бюджета без сгорания остатка."""
    amt = float(add_budget_rub)
    if not math.isfinite(amt) or amt <= 0.0:
        raise ValueError("Укажите положительную сумму дополнительного лимита.")

    q = cur_quota if isinstance(cur_quota, dict) else {}
    cur_has_5h = bool(q.get("has5hLimit"))
    cur_lim5 = max(0.0, float(q.get("limit5hRub") or 0.0))
    cur_lim7 = max(0.0, float(q.get("limit7dRub") or 0.0))
    def_has_5h = bool(q.get("defaultHas5hLimit", cur_has_5h))
    def_lim5 = max(0.0, float(q.get("defaultLimit5hRub") or 0.0))
    def_lim7 = max(0.0, float(q.get("defaultLimit7dRub") or 0.0))

    if cur_has_5h and cur_lim5 > 0.0 and cur_lim7 > 0.0:
        ratio = cur_lim7 / cur_lim5
    elif def_has_5h and def_lim5 > 0.0 and def_lim7 > 0.0:
        ratio = def_lim7 / def_lim5
    else:
        ratio = DEFAULT_QUOTA_7D_TO_5H_RATIO

    is_unbounded_5h_plan = (not cur_has_5h) and (cur_lim7 > 0.0)
    win = str(window or "7d").strip().lower()

    if win == "pack":
        base5 = def_lim5 if def_lim5 > 0.0 else (cur_lim5 if cur_lim5 > 0.0 else 24.5)
        base7 = def_lim7 if def_lim7 > 0.0 else (cur_lim7 if cur_lim7 > 0.0 else 122.5)
        next_has_5h = (
            False
            if is_unbounded_5h_plan
            else (cur_has_5h or (cur_lim5 <= 0.0 and cur_lim7 <= 0.0) or def_has_5h)
        )
        delta_5h = round(base5 * amt, 2) if next_has_5h else 0.0
        delta_7d = round(base7 * amt, 2)
    elif win == "5h":
        if is_unbounded_5h_plan:
            next_has_5h = False
            delta_5h = 0.0
            delta_7d = round(amt * ratio, 2)
        else:
            next_has_5h = True
            delta_5h = round(amt, 2)
            delta_7d = round(amt * ratio, 2)
    else:
        next_has_5h = False if is_unbounded_5h_plan else True
        delta_7d = round(amt, 2)
        delta_5h = round(amt / ratio, 2) if next_has_5h else 0.0

    next_lim5 = round(min(1_000_000.0, cur_lim5 + delta_5h), 2) if next_has_5h else 0.0
    next_lim7 = round(min(10_000_000.0, cur_lim7 + delta_7d), 2)
    return {
        "has5hLimit": next_has_5h,
        "limit5hRub": next_lim5,
        "limit7dRub": next_lim7,
        "delta5hRub": delta_5h,
        "delta7dRub": delta_7d,
        "ratio": round(ratio, 4),
    }
