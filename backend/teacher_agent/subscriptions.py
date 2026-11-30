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
        "tagline": "Базовый доступ к GigaChat 3 без VPN",
        "limitsHighlight": "GigaChat 3, песочница «Работа», PPTX и автопроверка ДЗ — бесплатно",
        "has5hLimit": True,
        "limit5hRub": 0.0,
        "limit7dRub": 0.0,
        "quotaMultiplier": "1×",
        "features": (
            "GigaChat 3 (бесплатно и без VPN)",
            "Песочница «Работа» + экспорт PPTX и автопроверка ДЗ",
            "Поиск по курсам, расписание и озвучка SaluteSpeech",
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
        "tagline": "Все модели, кроме Claude Fable 5.2 и GPT-6 Astra",
        "limitsHighlight": "Все рабочие модели без VPN (кроме Fable и Astra)",
        "has5hLimit": True,
        "limit5hRub": 30.0,
        "limit7dRub": 90.0,
        "quotaMultiplier": "1×",
        "features": (
            "Все модели, кроме Fable и Astra (Opus 5.5, Sonnet 5.5, Sol, DeepSeek V4 Pro, Gemini 3 Flash и быстрые)",
            "Базовые 5ч и недельные лимиты (1×)",
            "Песочница «Работа» + экспорт PPTX и автопроверка ДЗ",
            "Оплата картой РФ и СБП, работает без VPN",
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
        "tagline": "Все 13 моделей и в 5 раз больше лимитов, чем за 490 ₽",
        "limitsHighlight": "Лимитов в 5× больше, чем за 490 ₽, и больше чем в ChatGPT, Claude и Gemini",
        "has5hLimit": True,
        "limit5hRub": 150.0,
        "limit7dRub": 450.0,
        "quotaMultiplier": "5×",
        "features": (
            "Все 13 моделей, включая Claude Fable 5.2 и GPT-6 Astra",
            "В 5 раз больше лимитов (5ч и неделя), чем за 490 ₽",
            "Лимитов больше, чем в ChatGPT Plus, Claude Pro и Gemini за $20",
            "Песочница «Работа» + экспорт PPTX и автопроверка ДЗ · без VPN",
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
        "tagline": "Лимитов в 25× больше от 490 ₽ (5× от 1 990 ₽) и нет 5ч лимитов",
        "limitsHighlight": "Без 5-часовых лимитов · недельный запас 25× от 490 ₽",
        "has5hLimit": False,
        "limit5hRub": 0.0,
        "limit7dRub": 2250.0,
        "quotaMultiplier": "25×",
        "features": (
            "Все 13 моделей, включая Claude Fable 5.2 и GPT-6 Astra",
            "Лимитов в 25 раз больше, чем за 490 ₽ (и в 5 раз больше, чем за 1 990 ₽)",
            "Нет 5-часовых лимитов — только большой недельный запас",
            "Песочница «Работа» + экспорт PPTX и автопроверка ДЗ · без VPN",
        ),
    },
}

PAID_PLAN_ORDER: tuple[str, ...] = ("start", "pro", "ultra")

MODEL_REQUIRED_PLAN: dict[str, str] = {
    "gigachat3": "free",
    "ai-sage/gigachat3-10b-a1.8b": "free",
    "deepseek-harness": "free",
    "deepseek-flash": "start",
    "deepseek-v4-pro": "start",
    "claude-haiku-5-5": "start",
    "claude-sonnet-5-5": "start",
    "claude-opus-5-5": "start",
    "gpt-6-luna": "start",
    "gpt-6.1-sol": "start",
    "gemini-3.5-flash-lite": "start",
    "gemini-3.1-flash-lite": "start",
    "gemini-3-flash-preview": "start",
    "claude-fable-5-2": "pro",
    "gpt-6-astra": "pro",
}


def format_rub(amount: int | float) -> str:
    val = int(round(float(amount or 0)))
    return f"{val:,}".replace(",", " ") + " ₽"


def normalize_plan_id(plan_id: str | None) -> str:
    clean = str(plan_id or "").strip().lower()
    return clean if clean in SUBSCRIPTION_PLANS else "free"


def get_plan(plan_id: str | None) -> dict[str, Any]:
    pid = normalize_plan_id(plan_id)
    plan = SUBSCRIPTION_PLANS[pid]
    return {
        **plan,
        "features": list(plan.get("features") or ()),
        "priceFormatted": format_rub(plan["priceRub"]) if plan["priceRub"] > 0 else "0 ₽",
    }


def required_plan_for_model(model_id: str | None) -> dict[str, Any]:
    clean = str(model_id or "").strip().lower()
    if not clean:
        return get_plan("free")
    req_id = MODEL_REQUIRED_PLAN.get(clean, "free")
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
) -> list[dict[str, Any]]:
    """Возвращает 3 платных тарифа (490 ₽ / 1 990 ₽ / 9 900 ₽) с привязанными моделями."""
    cur = get_plan(active_plan_id)
    out: list[dict[str, Any]] = []
    for pid in PAID_PLAN_ORDER:
        plan = get_plan(pid)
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


def build_quota_summary(
    plan_id: str | None,
    usage_5h: dict[str, Any] | None,
    usage_7d: dict[str, Any] | None,
) -> dict[str, Any]:
    """Считает процент остатка 5-часового и недельного лимита по реальному usage_rub."""
    plan = get_plan(plan_id)
    u5 = usage_5h if isinstance(usage_5h, dict) else {}
    u7 = usage_7d if isinstance(usage_7d, dict) else {}
    used5_rub = max(0.0, float(u5.get("costRub") or 0.0))
    used7_rub = max(0.0, float(u7.get("costRub") or 0.0))
    lim5 = float(plan.get("limit5hRub") or 0.0)
    lim7 = float(plan.get("limit7dRub") or 0.0)
    has_5h = bool(plan.get("has5hLimit", True))
    if not has_5h:
        rem5_pct = 100
    elif lim5 > 0:
        rem5_pct = max(0, min(100, int(round(max(0.0, 1.0 - used5_rub / lim5) * 100))))
    else:
        rem5_pct = 100
    if lim7 > 0:
        rem7_pct = max(0, min(100, int(round(max(0.0, 1.0 - used7_rub / lim7) * 100))))
    else:
        rem7_pct = 100
    return {
        "planId": plan["id"],
        "planName": plan["name"],
        "has5hLimit": has_5h,
        "quotaMultiplier": plan.get("quotaMultiplier") or "1×",
        "remaining5hPct": rem5_pct,
        "remaining7dPct": rem7_pct,
        "used5hRub": round(used5_rub, 2),
        "used7dRub": round(used7_rub, 2),
        "limit5hRub": lim5,
        "limit7dRub": lim7,
        "requests5h": int(u5.get("requests") or 0),
        "requests7d": int(u7.get("requests") or 0),
        "cacheHit5hPct": float(u5.get("cacheHitPct") or 0.0),
        "cacheHit7dPct": float(u7.get("cacheHitPct") or 0.0),
    }
