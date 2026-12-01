"""Каталог тарифных планов ИИ-помощника (490 ₽ / 1 990 ₽ / 9 900 ₽) и расчёт квот моделей."""

from __future__ import annotations

from typing import Any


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
        "limit5hTokens": 630_000,
        "limit7dTokens": 2_520_000,
        "limit5hRub": 32.0,
        "limit7dRub": 95.0,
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
        "limit5hTokens": 3_150_000,
        "limit7dTokens": 12_600_000,
        "limit5hRub": 158.0,
        "limit7dRub": 473.0,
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
        "limit7dTokens": 63_000_000,
        "limit5hRub": 0.0,
        "limit7dRub": 2363.0,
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


def format_rub(amount: int | float) -> str:
    val = int(round(float(amount or 0)))
    return f"{val:,}".replace(",", " ") + " ₽"


def normalize_plan_id(plan_id: str | None) -> str:
    clean = str(plan_id or "").strip().lower()
    return clean if clean in SUBSCRIPTION_PLANS else "free"


def get_plan(
    plan_id: str | None,
    *,
    overrides: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    pid = normalize_plan_id(plan_id)
    base = SUBSCRIPTION_PLANS[pid]
    ov = overrides.get(pid) if isinstance(overrides, dict) else None
    merged = dict(base)
    if isinstance(ov, dict) and ov:
        if ov.get("has5hLimit") is not None:
            merged["has5hLimit"] = bool(ov["has5hLimit"])
        if ov.get("limit5hTokens") is not None:
            merged["limit5hTokens"] = max(0, int(ov["limit5hTokens"]))
        if ov.get("limit7dTokens") is not None:
            merged["limit7dTokens"] = max(0, int(ov["limit7dTokens"]))
        if ov.get("limit5hRub") is not None:
            merged["limit5hRub"] = max(0.0, float(ov["limit5hRub"]))
        if ov.get("limit7dRub") is not None:
            merged["limit7dRub"] = max(0.0, float(ov["limit7dRub"]))
        if ov.get("cacheReadWeight") is not None:
            merged["cacheReadWeight"] = max(0.0, min(1.0, float(ov["cacheReadWeight"])))
    return {
        **merged,
        "isCustom": isinstance(ov, dict) and bool(ov),
        "features": list(merged.get("features") or ()),
        "priceFormatted": format_rub(merged["priceRub"]) if merged["priceRub"] > 0 else "0 ₽",
    }


def list_plan_limits_config(
    overrides: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Возвращает настройки токен- и рублёвых лимитов по всем 4 тарифам."""
    out: list[dict[str, Any]] = []
    for pid in ALL_PLAN_ORDER:
        base = SUBSCRIPTION_PLANS[pid]
        ov = overrides.get(pid) if isinstance(overrides, dict) else None
        eff = get_plan(pid, overrides=overrides)
        def_crw = float(base.get("cacheReadWeight") if base.get("cacheReadWeight") is not None else 0.10)
        eff_crw = float(eff.get("cacheReadWeight") if eff.get("cacheReadWeight") is not None else 0.10)
        out.append(
            {
                "planId": pid,
                "name": eff["name"],
                "priceRub": int(eff["priceRub"]),
                "priceFormatted": eff["priceFormatted"],
                "badge": eff["badge"],
                "quotaMultiplier": eff["quotaMultiplier"],
                "has5hLimit": bool(eff.get("has5hLimit", True)),
                "limit5hTokens": int(eff.get("limit5hTokens") or 0),
                "limit7dTokens": int(eff.get("limit7dTokens") or 0),
                "limit5hRub": round(float(eff.get("limit5hRub") or 0.0), 2),
                "limit7dRub": round(float(eff.get("limit7dRub") or 0.0), 2),
                "cacheReadWeight": round(eff_crw, 4),
                "isCustom": isinstance(ov, dict) and bool(ov),
                "updatedAt": str(ov.get("updatedAt") or "") if isinstance(ov, dict) else "",
                "updatedBy": str(ov.get("updatedBy") or "") if isinstance(ov, dict) else "",
                "defaults": {
                    "has5hLimit": bool(base.get("has5hLimit", True)),
                    "limit5hTokens": int(base.get("limit5hTokens") or 0),
                    "limit7dTokens": int(base.get("limit7dTokens") or 0),
                    "limit5hRub": round(float(base.get("limit5hRub") or 0.0), 2),
                    "limit7dRub": round(float(base.get("limit7dRub") or 0.0), 2),
                    "cacheReadWeight": round(def_crw, 4),
                },
            }
        )
    return out


def effective_tokens_from_usage(
    usage: dict[str, Any] | None,
    *,
    cache_read_weight: float = 0.10,
) -> tuple[int, int]:
    """Считает эффективные токены с учётом скидки за чтение кэша промптов и возвращает (eff, raw)."""
    u = usage if isinstance(usage, dict) else {}
    inp = max(0, int(u.get("inputTokens") or 0))
    cread = max(0, int(u.get("cacheReadTokens") or 0))
    cwrite = max(0, int(u.get("cacheWriteTokens") or 0))
    outp = max(0, int(u.get("outputTokens") or 0))
    raw_tot = max(0, int(u.get("totalTokens") or 0))
    w = max(0.0, min(1.0, float(cache_read_weight)))
    parts_sum = inp + cread + cwrite + outp
    if parts_sum > 0:
        eff = inp + cwrite + int(round(cread * w)) + outp
        raw = max(raw_tot, parts_sum)
        return eff, raw
    return raw_tot, raw_tot


def required_plan_for_model(model_id: str | None) -> dict[str, Any]:
    clean = str(model_id or "").strip().lower()
    if not clean:
        return get_plan("free")
    req_id = MODEL_REQUIRED_PLAN.get(clean)
    if req_id is None:
        req_id = "free" if (clean.startswith("gigachat") or clean.startswith("ai-sage/gigachat")) else "start"
    return get_plan(req_id)


def is_model_unlocked(model_id: str | None, active_plan_id: str | None) -> bool:
    cur = get_plan(active_plan_id)
    req = required_plan_for_model(model_id)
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
) -> list[dict[str, Any]]:
    """Добавляет признак блокировки и требуемый тариф каждой модели без изменения `badge`."""
    cur = get_plan(active_plan_id)
    out: list[dict[str, Any]] = []
    for item in models:
        if not isinstance(item, dict):
            continue
        req = required_plan_for_model(item.get("id"))
        locked = int(cur["rank"]) < int(req["rank"])
        out.append(
            {
                **item,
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
) -> list[dict[str, Any]]:
    """Возвращает 3 платных тарифа (490 ₽ / 1 990 ₽ / 9 900 ₽) с привязанными моделями."""
    cur = get_plan(active_plan_id, overrides=overrides)
    out: list[dict[str, Any]] = []
    for pid in PAID_PLAN_ORDER:
        plan = get_plan(pid, overrides=overrides)
        unlocked_names: list[str] = []
        if models:
            for m in models:
                if not isinstance(m, dict):
                    continue
                req = required_plan_for_model(m.get("id"))
                if int(plan["rank"]) >= int(req["rank"]) and m.get("name"):
                    unlocked_names.append(str(m["name"]))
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


def build_quota_summary(
    plan_id: str | None,
    usage_5h: dict[str, Any] | None,
    usage_7d: dict[str, Any] | None,
    *,
    overrides: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Считает остаток 5-часового и недельного лимита по токенам (с весом кэша) и ₽-потолку."""
    plan = get_plan(plan_id, overrides=overrides)
    u5 = usage_5h if isinstance(usage_5h, dict) else {}
    u7 = usage_7d if isinstance(usage_7d, dict) else {}
    cache_weight = max(
        0.0,
        min(1.0, float(plan.get("cacheReadWeight") if plan.get("cacheReadWeight") is not None else 0.10)),
    )
    used5_eff, used5_raw = effective_tokens_from_usage(u5, cache_read_weight=cache_weight)
    used7_eff, used7_raw = effective_tokens_from_usage(u7, cache_read_weight=cache_weight)
    used5_rub = max(0.0, float(u5.get("costRub") or 0.0))
    used7_rub = max(0.0, float(u7.get("costRub") or 0.0))

    lim5_tok = max(0, int(plan.get("limit5hTokens") or 0))
    lim7_tok = max(0, int(plan.get("limit7dTokens") or 0))
    lim5_rub = max(0.0, float(plan.get("limit5hRub") or 0.0))
    lim7_rub = max(0.0, float(plan.get("limit7dRub") or 0.0))
    has_5h = bool(plan.get("has5hLimit", True))

    if has_5h:
        rem5_tok_pct, ex5_tok = _remaining_pct(float(used5_eff), float(lim5_tok))
        rem5_rub_pct, ex5_rub = _remaining_pct(used5_rub, lim5_rub)
        active_5h = [p for p in (rem5_tok_pct, rem5_rub_pct) if p is not None]
        rem5_pct = min(active_5h) if active_5h else 100
        exceeded_5h = bool(ex5_tok or ex5_rub)
    else:
        rem5_tok_pct = None
        rem5_rub_pct = None
        rem5_pct = 100
        exceeded_5h = False

    rem7_tok_pct, ex7_tok = _remaining_pct(float(used7_eff), float(lim7_tok))
    rem7_rub_pct, ex7_rub = _remaining_pct(used7_rub, lim7_rub)
    active_7d = [p for p in (rem7_tok_pct, rem7_rub_pct) if p is not None]
    rem7_pct = min(active_7d) if active_7d else 100
    exceeded_7d = bool(ex7_tok or ex7_rub)

    exceeded = bool(exceeded_5h or exceeded_7d)
    exceeded_window = "5h" if exceeded_5h else ("7d" if exceeded_7d else None)

    return {
        "planId": plan["id"],
        "planName": plan["name"],
        "has5hLimit": has_5h,
        "quotaMultiplier": plan.get("quotaMultiplier") or "1×",
        "remaining5hPct": rem5_pct,
        "remaining7dPct": rem7_pct,
        "remaining5hTokensPct": rem5_tok_pct,
        "remaining7dTokensPct": rem7_tok_pct,
        "remaining5hRubPct": rem5_rub_pct,
        "remaining7dRubPct": rem7_rub_pct,
        "used5hTokens": used5_eff,
        "used7dTokens": used7_eff,
        "raw5hTokens": used5_raw,
        "raw7dTokens": used7_raw,
        "limit5hTokens": lim5_tok,
        "limit7dTokens": lim7_tok,
        "cacheReadWeight": round(cache_weight, 4),
        "used5hRub": round(used5_rub, 2),
        "used7dRub": round(used7_rub, 2),
        "limit5hRub": lim5_rub,
        "limit7dRub": lim7_rub,
        "exceeded": exceeded,
        "exceededWindow": exceeded_window,
        "requests5h": int(u5.get("requests") or 0),
        "requests7d": int(u7.get("requests") or 0),
        "cacheHit5hPct": float(u5.get("cacheHitPct") or 0.0),
        "cacheHit7dPct": float(u7.get("cacheHitPct") or 0.0),
    }
