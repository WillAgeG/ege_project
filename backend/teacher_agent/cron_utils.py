"""Утилиты расписаний (5-полевой cron + отложенные одноразовые задачи) без внешних зависимостей."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import re
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TZ_NAME = "Asia/Yakutsk"

SUPPORTED_TIMEZONES: tuple[dict[str, str], ...] = (
    {"id": "Asia/Yakutsk", "label": "Якутск (UTC+9)"},
    {"id": "Europe/Moscow", "label": "Москва (UTC+3)"},
    {"id": "Asia/Vladivostok", "label": "Владивосток (UTC+10)"},
    {"id": "Asia/Yekaterinburg", "label": "Екатеринбург (UTC+5)"},
    {"id": "Asia/Novosibirsk", "label": "Новосибирск (UTC+7)"},
    {"id": "UTC", "label": "UTC+0"},
)

SCHEDULE_PRESETS: tuple[dict[str, Any], ...] = (
    {
        "id": "weekdays_0830",
        "label": "Будни в 08:30",
        "kind": "cron",
        "cronExpr": "30 8 * * 1-5",
        "tzName": DEFAULT_TZ_NAME,
    },
    {
        "id": "monday_0900",
        "label": "Пн в 09:00",
        "kind": "cron",
        "cronExpr": "0 9 * * 1",
        "tzName": DEFAULT_TZ_NAME,
    },
    {
        "id": "daily_1900",
        "label": "Ежедневно в 19:00",
        "kind": "cron",
        "cronExpr": "0 19 * * *",
        "tzName": DEFAULT_TZ_NAME,
    },
    {
        "id": "hourly",
        "label": "Каждый час",
        "kind": "cron",
        "cronExpr": "0 * * * *",
        "tzName": DEFAULT_TZ_NAME,
    },
    {
        "id": "once_15m",
        "label": "Через 15 мин",
        "kind": "once",
        "delayMinutes": 15,
        "tzName": DEFAULT_TZ_NAME,
    },
    {
        "id": "once_60m",
        "label": "Через 1 час",
        "kind": "once",
        "delayMinutes": 60,
        "tzName": DEFAULT_TZ_NAME,
    },
)

STARTER_TEMPLATES: tuple[dict[str, Any], ...] = (
    {
        "id": "tpl-morning-digest",
        "title": "Утренняя сводка пар и ДЗ",
        "description": "По будням перед началом занятий собирает пары дня, активные дедлайны и непроверенные работы.",
        "kind": "cron",
        "cronExpr": "30 8 * * 1-5",
        "tzName": DEFAULT_TZ_NAME,
        "prompt": (
            "Собери короткую утреннюю сводку на сегодня: какие пары по расписанию, "
            "какие задания и черновики требуют внимания, и выдели 3 главных шага на день."
        ),
    },
    {
        "id": "tpl-weekly-report",
        "title": "Еженедельный отчёт по курсам",
        "description": "Каждый понедельник формирует план-обзор тем недели и готовит черновик объявления для групп.",
        "kind": "cron",
        "cronExpr": "0 9 * * 1",
        "tzName": DEFAULT_TZ_NAME,
        "prompt": (
            "Подготовь еженедельный обзор на ближайшую неделю по расписанию и материалам курсов: "
            "список ключевых тем, групп и рекомендации по дедлайнам."
        ),
    },
)

_DOW_MAP = {
    0: "вс",
    1: "пн",
    2: "вт",
    3: "ср",
    4: "чт",
    5: "пт",
    6: "сб",
}

_DOW_FULL_RU = {
    0: "воскресеньям",
    1: "понедельникам",
    2: "вторникам",
    3: "средам",
    4: "четвергам",
    5: "пятницам",
    6: "субботам",
}


def normalize_tz_name(tz_name: str | None, default: str = DEFAULT_TZ_NAME) -> str:
    """Проверяет имя часового пояса через ZoneInfo и возвращает валидную строку."""
    clean = str(tz_name or "").strip() or default
    try:
        ZoneInfo(clean)
        return clean
    except (ZoneInfoNotFoundError, ValueError):
        return default


def _parse_cron_field(
    raw: str,
    min_val: int,
    max_val: int,
    field_label: str,
    *,
    is_dow: bool = False,
) -> tuple[frozenset[int], bool]:
    """Разбирает одно поле 5-полевого cron (`*`, `*/n`, `a-b`, `a-b/n`, `a,b`)."""
    token = str(raw or "").strip()
    if not token:
        raise ValueError(f"Пустое поле «{field_label}» в cron-выражении.")
    is_wildcard = token == "*"
    out: set[int] = set()
    for part in token.split(","):
        p = part.strip()
        if not p:
            raise ValueError(f"Некорректный список в поле «{field_label}»: {token}")
        step = 1
        if "/" in p:
            base, step_raw = p.split("/", 1)
            if not step_raw.isdigit() or int(step_raw) <= 0:
                raise ValueError(f"Некорректный шаг «{p}» в поле «{field_label}».")
            step = int(step_raw)
            p = base.strip()
        if p == "*":
            lo, hi = min_val, max_val
        elif "-" in p:
            lo_raw, hi_raw = p.split("-", 1)
            if not (lo_raw.isdigit() and hi_raw.isdigit()):
                raise ValueError(f"Некорректный диапазон «{p}» в поле «{field_label}».")
            lo, hi = int(lo_raw), int(hi_raw)
            if lo < min_val or hi > max_val or lo > hi:
                raise ValueError(
                    f"Значение «{p}» в поле «{field_label}» вне диапазона {min_val}–{max_val}."
                )
        else:
            if not p.isdigit():
                raise ValueError(f"Ожидалось число в поле «{field_label}», получено «{p}».")
            val = int(p)
            if val < min_val or val > max_val:
                raise ValueError(
                    f"Значение {val} в поле «{field_label}» вне диапазона {min_val}–{max_val}."
                )
            lo = hi = val
        for v in range(lo, hi + 1, step):
            out.add(0 if (is_dow and v == 7) else v)
    if not out:
        raise ValueError(f"Поле «{field_label}» не содержит ни одного значения.")
    return frozenset(out), is_wildcard


def parse_cron_expr(
    expr: str,
) -> tuple[frozenset[int], frozenset[int], frozenset[int], frozenset[int], frozenset[int], bool, bool]:
    """Разбирает 5-полевое cron-выражение (`мин час день месяц день_недели`)."""
    clean = re.sub(r"\s+", " ", str(expr or "").strip())
    parts = clean.split(" ") if clean else []
    if len(parts) != 5:
        raise ValueError("Cron-выражение должно состоять ровно из 5 полей: «мин час день месяц дн_нед».")
    mins, _ = _parse_cron_field(parts[0], 0, 59, "минуты")
    hours, _ = _parse_cron_field(parts[1], 0, 23, "часы")
    doms, dom_wild = _parse_cron_field(parts[2], 1, 31, "день месяца")
    months, _ = _parse_cron_field(parts[3], 1, 12, "месяц")
    dows, dow_wild = _parse_cron_field(parts[4], 0, 7, "день недели", is_dow=True)
    return mins, hours, doms, months, dows, dom_wild, dow_wild


def _day_matches(
    dt_local: datetime,
    doms: frozenset[int],
    dows: frozenset[int],
    dom_wild: bool,
    dow_wild: bool,
) -> bool:
    dom_ok = dt_local.day in doms
    cron_dow = (dt_local.weekday() + 1) % 7
    dow_ok = cron_dow in dows
    if not dom_wild and not dow_wild:
        return dom_ok or dow_ok
    return dom_ok and dow_ok


def compute_next_cron_utc(
    expr: str,
    *,
    tz_name: str = DEFAULT_TZ_NAME,
    after_utc: datetime | None = None,
) -> str:
    """Вычисляет следующее срабатывание cron в формате ISO UTC (`YYYY-MM-DDTHH:MM:SSZ`)."""
    mins, hours, doms, months, dows, dom_wild, dow_wild = parse_cron_expr(expr)
    eff_tz = normalize_tz_name(tz_name)
    tz = ZoneInfo(eff_tz)

    base_utc = after_utc or datetime.now(timezone.utc)
    if base_utc.tzinfo is None:
        base_utc = base_utc.replace(tzinfo=timezone.utc)
    else:
        base_utc = base_utc.astimezone(timezone.utc)

    cur = base_utc.astimezone(tz).replace(second=0, microsecond=0) + timedelta(minutes=1)
    limit = cur + timedelta(days=366 * 4)

    while cur < limit:
        if cur.month not in months:
            if cur.month == 12:
                cur = cur.replace(year=cur.year + 1, month=1, day=1, hour=0, minute=0)
            else:
                cur = cur.replace(month=cur.month + 1, day=1, hour=0, minute=0)
            continue
        if not _day_matches(cur, doms, dows, dom_wild, dow_wild):
            cur = (cur + timedelta(days=1)).replace(hour=0, minute=0)
            continue
        if cur.hour not in hours:
            cur = (cur + timedelta(hours=1)).replace(minute=0)
            continue
        if cur.minute not in mins:
            cur = cur + timedelta(minutes=1)
            continue
        return cur.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    raise ValueError(f"Не удалось найти ближайшее срабатывание для cron «{expr}».")


def compute_once_run_utc(
    *,
    delay_minutes: int | None = None,
    run_at_iso: str | None = None,
    tz_name: str = DEFAULT_TZ_NAME,
    now_utc: datetime | None = None,
) -> str:
    """Вычисляет время одноразового отложенного запуска в ISO UTC."""
    base = now_utc or datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    else:
        base = base.astimezone(timezone.utc)

    if run_at_iso and str(run_at_iso).strip():
        raw = str(run_at_iso).strip()
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(raw)
        except ValueError as exc:
            raise ValueError(f"Некорректная дата/время запуска: {run_at_iso}") from exc
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=ZoneInfo(normalize_tz_name(tz_name)))
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    if delay_minutes is not None:
        mins = int(delay_minutes)
        if mins < 1 or mins > 60 * 24 * 365:
            raise ValueError("Задержка запуска (delay_minutes) должна быть от 1 минуты до 1 года.")
        target = base + timedelta(minutes=mins)
        return target.strftime("%Y-%m-%dT%H:%M:%SZ")

    raise ValueError("Укажите delay_minutes или run_at_iso для одноразового расписания.")


def describe_cron_ru(expr: str, tz_name: str = DEFAULT_TZ_NAME) -> str:
    """Возвращает понятное описание 5-полевого cron-выражения на русском языке."""
    clean = re.sub(r"\s+", " ", str(expr or "").strip())
    if not clean:
        return "Одноразовый запуск"
    try:
        mins, hours, doms, months, dows, dom_wild, dow_wild = parse_cron_expr(clean)
    except ValueError:
        return clean

    parts = clean.split(" ")
    if parts == ["*", "*", "*", "*", "*"]:
        return "Каждую минуту"
    if re.fullmatch(r"\*/\d+", parts[0]) and parts[1:] == ["*", "*", "*", "*"]:
        step = int(parts[0][2:])
        return f"Каждые {step} мин"
    if len(mins) == 1 and parts[1:] == ["*", "*", "*", "*"]:
        mm = next(iter(mins))
        return "Каждый час" if mm == 0 else f"Каждый час в :{mm:02d}"

    if len(mins) == 1 and len(hours) == 1 and dom_wild and len(months) == 12:
        hh = next(iter(hours))
        mm = next(iter(mins))
        hhmm = f"{hh:02d}:{mm:02d}"
        if dow_wild:
            return f"Ежедневно в {hhmm}"
        if dows == frozenset({1, 2, 3, 4, 5}):
            return f"По будням в {hhmm}"
        if dows == frozenset({0, 6}):
            return f"По выходным в {hhmm}"
        if len(dows) == 1:
            d = next(iter(dows))
            return f"По {_DOW_FULL_RU.get(d, str(d))} в {hhmm}"
        days_lbl = ", ".join(_DOW_MAP[d] for d in sorted(dows, key=lambda x: (x - 1) % 7))
        return f"{days_lbl} в {hhmm}"

    if len(mins) == 1 and len(hours) == 1 and len(doms) == 1 and len(months) == 12 and dow_wild:
        return f"Каждый месяц {next(iter(doms))}-го в {next(iter(hours)):02d}:{next(iter(mins)):02d}"

    del tz_name
    return f"Cron: {clean}"
