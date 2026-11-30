"""Детерминированный резолвер естественных русских дат, диапазонов и горизонта расписания."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
import re
from typing import Any

_WD_RU = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
_WD_FULL_RU = (
    "Понедельник",
    "Вторник",
    "Среда",
    "Четверг",
    "Пятница",
    "Суббота",
    "Воскресенье",
)
_MONTH_SHORT_RU = (
    "",
    "янв.",
    "февр.",
    "мар.",
    "апр.",
    "мая",
    "июн.",
    "июл.",
    "авг.",
    "сент.",
    "окт.",
    "нояб.",
    "дек.",
)
_MONTH_NOM_RU = (
    "",
    "Январь",
    "Февраль",
    "Март",
    "Апрель",
    "Май",
    "Июнь",
    "Июль",
    "Август",
    "Сентябрь",
    "Октябрь",
    "Ноябрь",
    "Декабрь",
)
_MONTH_GEN_RU = (
    "",
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
)

_MONTH_STEMS: dict[str, int] = {
    "январ": 1,
    "феврал": 2,
    "март": 3,
    "апрел": 4,
    "мая": 5,
    "май": 5,
    "мае": 5,
    "июн": 6,
    "июл": 7,
    "август": 8,
    "сентябр": 9,
    "октябр": 10,
    "ноябр": 11,
    "декабр": 12,
}

_WEEKDAY_FORMS: tuple[tuple[str, int], ...] = (
    (r"понедельник\w*", 0),
    (r"вторник\w*", 1),
    (r"сред[ауеы]\b", 2),
    (r"четверг\w*", 3),
    (r"пятниц\w*", 4),
    (r"суббот\w*", 5),
    (r"воскресен\w*", 6),
)

_RU_NUM_WORDS: dict[str, int] = {
    "один": 1,
    "одного": 1,
    "одной": 1,
    "одну": 1,
    "два": 2,
    "двух": 2,
    "две": 2,
    "три": 3,
    "трех": 3,
    "четыре": 4,
    "четырех": 4,
    "пять": 5,
    "пяти": 5,
    "шесть": 6,
    "шести": 6,
    "семь": 7,
    "семи": 7,
    "восемь": 8,
    "восьми": 8,
    "девять": 9,
    "девяти": 9,
    "десять": 10,
    "десяти": 10,
    "пару": 2,
    "пара": 2,
}

_MONTH_GROUP_PATTERN = (
    r"январ[ьяею]|феврал[ьяею]|март[аеу]?|апрел[ьяею]|ма[йяею]|"
    r"июн[ьяею]|июл[ьяею]|август[аеу]?|сентябр[ьяею]|октябр[ьяею]|ноябр[ьяею]|декабр[ьяею]"
)

_NUM_OR_WORD_RE = (
    r"\d+|один|одного|одной|одну|два|двух|две|три|трех|четыре|четырех|"
    r"пять|пяти|шесть|шести|семь|семи|восемь|восьми|девять|девяти|десять|десяти|пару|пара"
)

_UNIT_GROUP_RE = r"дн[яейь]{0,2}|ден[ья]|недел[ьяиюе]{0,2}|месяц[аеув]{0,2}|год[ауы]?|лет"

_NEAR_HORIZON_DAYS = 120


@dataclass(frozen=True)
class TemporalSpan:
    """Распознанный временной интервал для запроса расписания."""

    period: str
    date_from: str | None
    date_to: str | None
    label: str
    range_label: str
    horizon: str
    empty_message: str
    allow_weekly_mirror: bool
    out_of_range: bool = False
    span_start: int = 0
    span_end: int = 0

    def to_tool_dict(self) -> dict[str, Any]:
        return {
            "period": self.period,
            "date_from": self.date_from,
            "date_to": self.date_to,
            "label": self.label,
            "range_label": self.range_label,
            "horizon": self.horizon,
            "empty_message": self.empty_message,
            "allow_weekly_mirror": bool(self.allow_weekly_mirror),
            "out_of_range": bool(self.out_of_range),
        }


def _norm_low(text: str) -> str:
    cleaned = re.sub(r"[«»\"'`]+", " ", str(text or "").lower().replace("ё", "е"))
    return re.sub(r"\s+", " ", cleaned).strip()


def _parse_num_token(raw: str | None) -> int:
    if not raw:
        return 1
    tok = raw.strip().lower().replace("ё", "е")
    if tok.isdigit():
        return max(1, int(tok))
    return _RU_NUM_WORDS.get(tok, 1)


def _plural_ru(n: int, form1: str, form2: str, form5: str) -> str:
    n_abs = abs(n) % 100
    n1 = n_abs % 10
    if 11 <= n_abs <= 19:
        return form5
    if n1 == 1:
        return form1
    if 2 <= n1 <= 4:
        return form2
    return form5


def _month_from_token(tok: str) -> int | None:
    low = (tok or "").strip().lower().replace("ё", "е")
    for stem, num in _MONTH_STEMS.items():
        if low.startswith(stem):
            return num
    return None


def add_months_safe(d: date, delta_months: int) -> tuple[date | None, int]:
    """Сдвигает дату на заданное число месяцев, ограничивая год диапазоном [1900, 9999]."""
    total_months = d.year * 12 + (d.month - 1) + delta_months
    target_year, rem = divmod(total_months, 12)
    target_month = rem + 1
    if target_year < 1900 or target_year > 9999:
        return None, target_year
    max_day = calendar.monthrange(target_year, target_month)[1]
    return date(target_year, target_month, min(d.day, max_day)), target_year


def add_years_safe(d: date, delta_years: int) -> tuple[date | None, int]:
    """Сдвигает дату на delta_years лет с безопасной обработкой 29 февраля и границ года."""
    target_year = d.year + delta_years
    if target_year < 1900 or target_year > 9999:
        return None, target_year
    if d.month == 2 and d.day == 29 and not calendar.isleap(target_year):
        return date(target_year, 2, 28), target_year
    return date(target_year, d.month, d.day), target_year


def classify_horizon(
    d_from: date | None,
    d_to: date | None,
    today: date,
    *,
    out_of_range_future: bool = False,
    out_of_range_past: bool = False,
) -> str:
    """Классифицирует временной горизонт: past, current_semester или far_future."""
    if out_of_range_past or (d_to is not None and d_to < today):
        return "past"
    if out_of_range_future or (d_from is not None and d_from > today + timedelta(days=_NEAR_HORIZON_DAYS)):
        return "far_future"
    return "current_semester"


def format_date_ru(d: date, *, include_year: bool = True, include_weekday: bool = True) -> str:
    """Форматирует дату на русском, например «ср, 2 дек. 2026»."""
    base = f"{d.day} {_MONTH_SHORT_RU[d.month]}"
    if include_year:
        base = f"{base} {d.year}"
    if include_weekday:
        return f"{_WD_RU[d.weekday()]}, {base}"
    return base


def _format_range_ru(d0: date, d1: date) -> str:
    if d0 == d1:
        return format_date_ru(d0, include_year=True, include_weekday=True)
    if d0.year == d1.year and d0.month == d1.month:
        return f"{d0.day}–{d1.day} {_MONTH_SHORT_RU[d0.month]} {d0.year}"
    if d0.year == d1.year:
        return f"{d0.day} {_MONTH_SHORT_RU[d0.month]} – {d1.day} {_MONTH_SHORT_RU[d1.month]} {d0.year}"
    return f"{d0.day} {_MONTH_SHORT_RU[d0.month]} {d0.year} – {d1.day} {_MONTH_SHORT_RU[d1.month]} {d1.year}"


def _build_honest_empty_msg(horizon: str, phrase: str) -> str:
    if horizon == "past":
        return f"За {phrase} занятий в расписании не было."
    if horizon == "far_future":
        return f"На {phrase} занятий в расписании пока не запланировано."
    return f"На {phrase} занятий не запланировано."


def _overlaps(occupied: list[tuple[int, int]], start: int, end: int) -> bool:
    for s0, e0 in occupied:
        if start < e0 and end > s0:
            return True
    return False


def _claim(occupied: list[tuple[int, int]], start: int, end: int) -> None:
    occupied.append((start, end))


def _make_single_day_span(
    target: date | None,
    *,
    now_date: date,
    period: str,
    label: str,
    empty_phrase: str,
    span_start: int,
    span_end: int,
    out_of_range_year: int | None = None,
) -> TemporalSpan:
    if target is None:
        yr_str = f"{out_of_range_year} год" if out_of_range_year is not None else label
        is_past = out_of_range_year is not None and out_of_range_year < now_date.year
        horizon = "past" if is_past else "far_future"
        return TemporalSpan(
            period="custom",
            date_from=None,
            date_to=None,
            label=label,
            range_label=yr_str,
            horizon=horizon,
            empty_message=_build_honest_empty_msg(horizon, f"{label.lower()} ({yr_str})"),
            allow_weekly_mirror=False,
            out_of_range=True,
            span_start=span_start,
            span_end=span_end,
        )
    horizon = classify_horizon(target, target, now_date)
    r_label = format_date_ru(target, include_year=True, include_weekday=True)
    return TemporalSpan(
        period=period,
        date_from=target.isoformat(),
        date_to=target.isoformat(),
        label=label,
        range_label=r_label,
        horizon=horizon,
        empty_message=_build_honest_empty_msg(horizon, f"{empty_phrase} ({r_label})"),
        allow_weekly_mirror=False,
        out_of_range=False,
        span_start=span_start,
        span_end=span_end,
    )


def _make_range_span(
    d0: date,
    d1: date,
    *,
    now_date: date,
    period: str,
    label: str,
    empty_phrase: str,
    span_start: int,
    span_end: int,
    allow_mirror_flag: bool | None = None,
) -> TemporalSpan:
    if d1 < d0:
        d0, d1 = d1, d0
    horizon = classify_horizon(d0, d1, now_date)
    r_label = _format_range_ru(d0, d1)
    if allow_mirror_flag is not None:
        can_mirror = bool(allow_mirror_flag and horizon == "current_semester")
    else:
        cur_w_end = now_date - timedelta(days=now_date.weekday()) + timedelta(days=6)
        can_mirror = horizon == "current_semester" and (d1 - d0).days >= 1 and d1 > cur_w_end
    return TemporalSpan(
        period=period,
        date_from=d0.isoformat(),
        date_to=d1.isoformat(),
        label=label,
        range_label=r_label,
        horizon=horizon,
        empty_message=_build_honest_empty_msg(horizon, f"{empty_phrase} ({r_label})"),
        allow_weekly_mirror=can_mirror,
        out_of_range=False,
        span_start=span_start,
        span_end=span_end,
    )


def _year_range_span(
    target_year: int,
    *,
    now_date: date,
    label: str,
    empty_phrase: str,
    span_start: int,
    span_end: int,
) -> TemporalSpan:
    if target_year < 1900 or target_year > 9999:
        horizon = "past" if target_year < now_date.year else "far_future"
        yr_str = f"{target_year} год"
        return TemporalSpan(
            period="custom",
            date_from=None,
            date_to=None,
            label=label,
            range_label=yr_str,
            horizon=horizon,
            empty_message=_build_honest_empty_msg(horizon, yr_str),
            allow_weekly_mirror=False,
            out_of_range=True,
            span_start=span_start,
            span_end=span_end,
        )
    d0 = date(target_year, 1, 1)
    d1 = date(target_year, 12, 31)
    horizon = classify_horizon(d0, d1, now_date)
    yr_str = f"{target_year} год"
    return TemporalSpan(
        period="custom",
        date_from=d0.isoformat(),
        date_to=d1.isoformat(),
        label=label,
        range_label=yr_str,
        horizon=horizon,
        empty_message=_build_honest_empty_msg(horizon, empty_phrase),
        allow_weekly_mirror=False,
        out_of_range=False,
        span_start=span_start,
        span_end=span_end,
    )


def resolve_temporal_expressions(text: str, now_date: date) -> list[TemporalSpan]:
    """Извлекает из русского текста все временные выражения в порядке упоминания."""
    low = _norm_low(text)
    if not low:
        return []

    occupied: list[tuple[int, int]] = []
    spans: list[TemporalSpan] = []

    def add_span(sp: TemporalSpan) -> None:
        if _overlaps(occupied, sp.span_start, sp.span_end):
            return
        _claim(occupied, sp.span_start, sp.span_end)
        spans.append(sp)

    # 1. Явные диапазоны: «с DD.MM(.YYYY) по DD.MM(.YYYY)»
    for m in re.finditer(
        r"\bс\s+(\d{1,2})\.(\d{1,2})(?:\.(\d{4}))?\s+по\s+(\d{1,2})\.(\d{1,2})(?:\.(\d{4}))?\b",
        low,
    ):
        if _overlaps(occupied, m.start(), m.end()):
            continue
        d1_day, d1_mon, d1_yr = int(m.group(1)), int(m.group(2)), int(m.group(3) or m.group(6) or now_date.year)
        d2_day, d2_mon, d2_yr = int(m.group(4)), int(m.group(5)), int(m.group(6) or m.group(3) or now_date.year)
        try:
            d0 = date(d1_yr, d1_mon, d1_day)
            d1 = date(d2_yr, d2_mon, d2_day)
        except ValueError:
            continue
        add_span(
            _make_range_span(
                d0,
                d1,
                now_date=now_date,
                period="custom",
                label=_format_range_ru(d0, d1),
                empty_phrase=_format_range_ru(d0, d1),
                span_start=m.start(),
                span_end=m.end(),
            )
        )

    # 1b. Диапазон вида «с DD по DD декабря [YYYY]»
    for m in re.finditer(
        rf"\bс\s+(\d{{1,2}})\s+по\s+(\d{{1,2}})\s+({_MONTH_GROUP_PATTERN})(?:\s+(\d{{4}}))?\b",
        low,
    ):
        if _overlaps(occupied, m.start(), m.end()):
            continue
        mon = _month_from_token(m.group(3))
        yr = int(m.group(4)) if m.group(4) else now_date.year
        if not mon:
            continue
        try:
            d0 = date(yr, mon, int(m.group(1)))
            d1 = date(yr, mon, int(m.group(2)))
        except ValueError:
            continue
        lbl = f"{d0.day}–{d1.day} {_MONTH_GEN_RU[mon]} {yr}"
        add_span(
            _make_range_span(
                d0,
                d1,
                now_date=now_date,
                period="custom",
                label=lbl,
                empty_phrase=lbl,
                span_start=m.start(),
                span_end=m.end(),
            )
        )

    # 2. Точные даты: YYYY-MM-DD, DD.MM.YYYY, DD <месяц> [YYYY]
    for m in re.finditer(r"\b(\d{4})-(\d{2})-(\d{2})\b", low):
        if _overlaps(occupied, m.start(), m.end()):
            continue
        try:
            dt = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
        lbl = f"{dt.day} {_MONTH_GEN_RU[dt.month]} {dt.year}"
        add_span(
            _make_single_day_span(
                dt,
                now_date=now_date,
                period="custom",
                label=lbl,
                empty_phrase=lbl,
                span_start=m.start(),
                span_end=m.end(),
            )
        )

    for m in re.finditer(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b", low):
        if _overlaps(occupied, m.start(), m.end()):
            continue
        try:
            dt = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            continue
        lbl = f"{dt.day} {_MONTH_GEN_RU[dt.month]} {dt.year}"
        add_span(
            _make_single_day_span(
                dt,
                now_date=now_date,
                period="custom",
                label=lbl,
                empty_phrase=lbl,
                span_start=m.start(),
                span_end=m.end(),
            )
        )

    for m in re.finditer(rf"\b(\d{{1,2}})\s+({_MONTH_GROUP_PATTERN})(?:\s+(\d{{4}}))?(?:\s+год[аеу]?)?\b", low):
        if _overlaps(occupied, m.start(), m.end()):
            continue
        mon = _month_from_token(m.group(2))
        if not mon:
            continue
        yr = int(m.group(3)) if m.group(3) else now_date.year
        try:
            dt = date(yr, mon, int(m.group(1)))
        except ValueError:
            continue
        lbl = f"{dt.day} {_MONTH_GEN_RU[mon]} {dt.year}"
        add_span(
            _make_single_day_span(
                dt,
                now_date=now_date,
                period="custom",
                label=lbl,
                empty_phrase=lbl,
                span_start=m.start(),
                span_end=m.end(),
            )
        )

    # 3. Явный год: «в 2030 году», «на 2027 год»
    for m in re.finditer(r"(?:\b(?:в|во|на|за)\s+)?\b(\d{4})\s+год\w*", low):
        if _overlaps(occupied, m.start(), m.end()):
            continue
        yr = int(m.group(1))
        add_span(
            _year_range_span(
                yr,
                now_date=now_date,
                label=f"{yr} год",
                empty_phrase=f"{yr} год",
                span_start=m.start(),
                span_end=m.end(),
            )
        )

    # 4. Относительные сдвиги: «через полгода», «полгода назад», «через [N] дн/нед/мес/год/лет», «[N] ... назад»
    for m in re.finditer(r"\bчерез\s+полгода\b", low):
        if _overlaps(occupied, m.start(), m.end()):
            continue
        tgt, ty = add_months_safe(now_date, 6)
        add_span(
            _make_single_day_span(
                tgt,
                now_date=now_date,
                period="custom",
                label="Через полгода",
                empty_phrase="полгода вперёд",
                span_start=m.start(),
                span_end=m.end(),
                out_of_range_year=ty if tgt is None else None,
            )
        )

    for m in re.finditer(r"\bполгода\s+назад\b", low):
        if _overlaps(occupied, m.start(), m.end()):
            continue
        tgt, ty = add_months_safe(now_date, -6)
        add_span(
            _make_single_day_span(
                tgt,
                now_date=now_date,
                period="custom",
                label="Полгода назад",
                empty_phrase="полгода назад",
                span_start=m.start(),
                span_end=m.end(),
                out_of_range_year=ty if tgt is None else None,
            )
        )

    for m in re.finditer(rf"\bчерез\s+(?:({_NUM_OR_WORD_RE})\s+)?({_UNIT_GROUP_RE})\b", low):
        if _overlaps(occupied, m.start(), m.end()):
            continue
        n = _parse_num_token(m.group(1))
        unit = m.group(2)
        if unit.startswith(("дн", "ден")):
            tgt = now_date + timedelta(days=n)
            lbl = f"Через {n} {_plural_ru(n, 'день', 'дня', 'дней')}"
            add_span(
                _make_single_day_span(
                    tgt,
                    now_date=now_date,
                    period="custom",
                    label=lbl,
                    empty_phrase=lbl.lower(),
                    span_start=m.start(),
                    span_end=m.end(),
                )
            )
        elif unit.startswith("недел"):
            tgt = now_date + timedelta(weeks=n)
            lbl = f"Через {n} {_plural_ru(n, 'неделю', 'недели', 'недель')}"
            add_span(
                _make_single_day_span(
                    tgt,
                    now_date=now_date,
                    period="custom",
                    label=lbl,
                    empty_phrase=lbl.lower(),
                    span_start=m.start(),
                    span_end=m.end(),
                )
            )
        elif unit.startswith("месяц"):
            tgt, ty = add_months_safe(now_date, n)
            lbl = f"Через {n} {_plural_ru(n, 'месяц', 'месяца', 'месяцев')}"
            add_span(
                _make_single_day_span(
                    tgt,
                    now_date=now_date,
                    period="custom",
                    label=lbl,
                    empty_phrase=lbl.lower(),
                    span_start=m.start(),
                    span_end=m.end(),
                    out_of_range_year=ty if tgt is None else None,
                )
            )
        else:
            tgt, ty = add_years_safe(now_date, n)
            lbl = f"Через {n} {_plural_ru(n, 'год', 'года', 'лет')}"
            add_span(
                _make_single_day_span(
                    tgt,
                    now_date=now_date,
                    period="custom",
                    label=lbl,
                    empty_phrase=lbl.lower(),
                    span_start=m.start(),
                    span_end=m.end(),
                    out_of_range_year=ty if tgt is None else None,
                )
            )

    for m in re.finditer(rf"\b(?:({_NUM_OR_WORD_RE})\s+)?({_UNIT_GROUP_RE})\s+назад\b", low):
        if _overlaps(occupied, m.start(), m.end()):
            continue
        n = _parse_num_token(m.group(1))
        unit = m.group(2)
        if unit.startswith(("дн", "ден")):
            tgt = now_date - timedelta(days=n)
            lbl = f"{n} {_plural_ru(n, 'день', 'дня', 'дней')} назад"
            add_span(
                _make_single_day_span(
                    tgt,
                    now_date=now_date,
                    period="custom",
                    label=lbl,
                    empty_phrase=lbl.lower(),
                    span_start=m.start(),
                    span_end=m.end(),
                )
            )
        elif unit.startswith("недел"):
            tgt = now_date - timedelta(weeks=n)
            lbl = f"{n} {_plural_ru(n, 'неделя', 'недели', 'недель')} назад" if n > 1 else "Неделю назад"
            add_span(
                _make_single_day_span(
                    tgt,
                    now_date=now_date,
                    period="custom",
                    label=lbl,
                    empty_phrase=lbl.lower(),
                    span_start=m.start(),
                    span_end=m.end(),
                )
            )
        elif unit.startswith("месяц"):
            tgt, ty = add_months_safe(now_date, -n)
            lbl = f"{n} {_plural_ru(n, 'месяц', 'месяца', 'месяцев')} назад" if n > 1 else "Месяц назад"
            add_span(
                _make_single_day_span(
                    tgt,
                    now_date=now_date,
                    period="custom",
                    label=lbl,
                    empty_phrase=lbl.lower(),
                    span_start=m.start(),
                    span_end=m.end(),
                    out_of_range_year=ty if tgt is None else None,
                )
            )
        else:
            tgt, ty = add_years_safe(now_date, -n)
            lbl = f"{n} {_plural_ru(n, 'год', 'года', 'лет')} назад" if n > 1 else "Год назад"
            add_span(
                _make_single_day_span(
                    tgt,
                    now_date=now_date,
                    period="custom",
                    label=lbl,
                    empty_phrase=lbl.lower(),
                    span_start=m.start(),
                    span_end=m.end(),
                    out_of_range_year=ty if tgt is None else None,
                )
            )

    # 5. Именованные относительные годы/месяцы/недели
    for m in re.finditer(r"(?:\b(?:в|на|за)\s+)?\bпрошл\w*\s+год\w*", low):
        add_span(
            _year_range_span(
                now_date.year - 1,
                now_date=now_date,
                label="Прошлый год",
                empty_phrase=f"прошлый год ({now_date.year - 1})",
                span_start=m.start(),
                span_end=m.end(),
            )
        )
    for m in re.finditer(r"(?:\b(?:в|на|за)\s+)?\bследующ\w*\s+год\w*", low):
        add_span(
            _year_range_span(
                now_date.year + 1,
                now_date=now_date,
                label="Следующий год",
                empty_phrase=f"следующий год ({now_date.year + 1})",
                span_start=m.start(),
                span_end=m.end(),
            )
        )
    for m in re.finditer(r"(?:\b(?:в|на|за)\s+)?\bэт\w*\s+год\w*", low):
        add_span(
            _year_range_span(
                now_date.year,
                now_date=now_date,
                label="Этот год",
                empty_phrase=f"{now_date.year} год",
                span_start=m.start(),
                span_end=m.end(),
            )
        )

    for m in re.finditer(r"(?:\b(?:в|на|за)\s+)?\bпрошл\w*\s+месяц\w*", low):
        if _overlaps(occupied, m.start(), m.end()):
            continue
        prev_m_anchor = add_months_safe(date(now_date.year, now_date.month, 1), -1)[0]
        if prev_m_anchor is not None:
            d0 = date(prev_m_anchor.year, prev_m_anchor.month, 1)
            d1 = date(prev_m_anchor.year, prev_m_anchor.month, calendar.monthrange(prev_m_anchor.year, prev_m_anchor.month)[1])
            lbl = f"{_MONTH_NOM_RU[d0.month]} {d0.year}"
            add_span(
                _make_range_span(
                    d0,
                    d1,
                    now_date=now_date,
                    period="custom",
                    label=lbl,
                    empty_phrase=lbl,
                    span_start=m.start(),
                    span_end=m.end(),
                    allow_mirror_flag=False,
                )
            )

    for m in re.finditer(r"(?:\b(?:в|на|за)\s+)?\bследующ\w*\s+месяц\w*", low):
        if _overlaps(occupied, m.start(), m.end()):
            continue
        nxt_m = add_months_safe(date(now_date.year, now_date.month, 1), 1)[0]
        if nxt_m is not None:
            d0 = date(nxt_m.year, nxt_m.month, 1)
            d1 = date(nxt_m.year, nxt_m.month, calendar.monthrange(nxt_m.year, nxt_m.month)[1])
            lbl = f"{_MONTH_NOM_RU[d0.month]} {d0.year}"
            add_span(
                _make_range_span(
                    d0,
                    d1,
                    now_date=now_date,
                    period="next_month",
                    label=lbl,
                    empty_phrase=lbl,
                    span_start=m.start(),
                    span_end=m.end(),
                    allow_mirror_flag=True,
                )
            )

    for m in re.finditer(r"(?:\b(?:в|на|за)\s+)?\b(?:эт\w*\s+месяц\w*|месяц[еу]?|месц\w*)\b", low):
        if _overlaps(occupied, m.start(), m.end()):
            continue
        d0 = date(now_date.year, now_date.month, 1)
        d1 = date(now_date.year, now_date.month, calendar.monthrange(now_date.year, now_date.month)[1])
        lbl = f"{_MONTH_NOM_RU[d0.month]} {d0.year}"
        add_span(
            _make_range_span(
                d0,
                d1,
                now_date=now_date,
                period="month",
                label=lbl,
                empty_phrase=lbl,
                span_start=m.start(),
                span_end=m.end(),
                allow_mirror_flag=True,
            )
        )

    for m in re.finditer(rf"(?:\b(?:в|во|на|за)\s+)?\b(?:(прошл\w*)|(следующ\w*))?\s*({_MONTH_GROUP_PATTERN})(?:\s+(\d{{4}}))?\b", low):
        if _overlaps(occupied, m.start(), m.end()):
            continue
        mon = _month_from_token(m.group(3))
        if not mon:
            continue
        if m.group(4):
            ty = int(m.group(4))
        elif m.group(1):
            ty = now_date.year - 1 if mon >= now_date.month else now_date.year
        elif m.group(2):
            ty = now_date.year + 1 if mon <= now_date.month else now_date.year
        else:
            ty = now_date.year + 1 if mon < now_date.month else now_date.year
        d0 = date(ty, mon, 1)
        d1 = date(ty, mon, calendar.monthrange(ty, mon)[1])
        lbl = f"{_MONTH_NOM_RU[mon]} {ty}"
        per = "month" if (ty == now_date.year and mon == now_date.month) else ("next_month" if (add_months_safe(date(now_date.year, now_date.month, 1), 1)[0] == d0) else "custom")
        can_m = per in ("month", "next_month") or classify_horizon(d0, d1, now_date) == "current_semester"
        add_span(
            _make_range_span(
                d0,
                d1,
                now_date=now_date,
                period=per,
                label=lbl,
                empty_phrase=lbl,
                span_start=m.start(),
                span_end=m.end(),
                allow_mirror_flag=can_m,
            )
        )

    w0_s = now_date - timedelta(days=now_date.weekday())
    w0_e = w0_s + timedelta(days=6)
    for m in re.finditer(r"\bэту\s+и\s+следующ\w*\s+недел\w*", low):
        add_span(
            _make_range_span(
                w0_s,
                w0_e + timedelta(days=7),
                now_date=now_date,
                period="two_weeks",
                label="Эта и следующая неделя",
                empty_phrase="эту и следующую неделю",
                span_start=m.start(),
                span_end=m.end(),
                allow_mirror_flag=True,
            )
        )
    for m in re.finditer(r"(?:\bна\s+)?\bпрошл\w*\s+недел\w*", low):
        add_span(
            _make_range_span(
                w0_s - timedelta(days=7),
                w0_e - timedelta(days=7),
                now_date=now_date,
                period="custom",
                label="Прошлая неделя",
                empty_phrase="прошлую неделю",
                span_start=m.start(),
                span_end=m.end(),
                allow_mirror_flag=False,
            )
        )
    for m in re.finditer(r"(?:\bна\s+)?\bследующ\w*\s+недел\w*", low):
        add_span(
            _make_range_span(
                w0_s + timedelta(days=7),
                w0_e + timedelta(days=7),
                now_date=now_date,
                period="custom",
                label="Следующая неделя",
                empty_phrase="следующую неделю",
                span_start=m.start(),
                span_end=m.end(),
                allow_mirror_flag=True,
            )
        )
    for m in re.finditer(r"(?:\bна\s+)?\bэт\w*\s+недел\w*", low):
        add_span(
            _make_range_span(
                now_date,
                w0_e,
                now_date=now_date,
                period="week",
                label="Неделя",
                empty_phrase="эту неделю",
                span_start=m.start(),
                span_end=m.end(),
                allow_mirror_flag=False,
            )
        )
    for m in re.finditer(r"\b(?:на\s+)?нед[е]?л[еюи]\b", low):
        add_span(
            _make_range_span(
                w0_s,
                w0_e + timedelta(days=7),
                now_date=now_date,
                period="two_weeks",
                label="Эта и следующая неделя",
                empty_phrase="эту и следующую неделю",
                span_start=m.start(),
                span_end=m.end(),
                allow_mirror_flag=True,
            )
        )

    # 6. Выходные и дни недели
    for m in re.finditer(r"(?:\b(?:в|на)\s+)?\b(?:(прошл\w*)|(следующ\w*))?\s*выходн\w*", low):
        if _overlaps(occupied, m.start(), m.end()):
            continue
        sat = w0_s + timedelta(days=5)
        sun = w0_s + timedelta(days=6)
        lbl = "Выходные"
        can_m = False
        if m.group(1):
            sat -= timedelta(days=7)
            sun -= timedelta(days=7)
            lbl = "Прошлые выходные"
        elif m.group(2) or now_date.weekday() >= 6:
            sat += timedelta(days=7)
            sun += timedelta(days=7)
            lbl = "Следующие выходные"
            can_m = True
        add_span(
            _make_range_span(
                sat,
                sun,
                now_date=now_date,
                period="custom",
                label=lbl,
                empty_phrase=lbl.lower(),
                span_start=m.start(),
                span_end=m.end(),
                allow_mirror_flag=can_m,
            )
        )

    for wd_pat, wd_idx in _WEEKDAY_FORMS:
        for m in re.finditer(rf"(?:\b(?:в|во|на|за)\s+)?\b(?:(прошл\w*)|(следующ\w*))?\s*(?:{wd_pat})", low):
            if _overlaps(occupied, m.start(), m.end()):
                continue
            if m.group(1):
                delta_days = (now_date.weekday() - wd_idx) % 7
                if delta_days == 0:
                    delta_days = 7
                tgt = now_date - timedelta(days=delta_days)
                lbl = f"Прошлый день ({_WD_FULL_RU[wd_idx]})" if wd_idx in (0, 1, 3, 6) else f"Прошлая ({_WD_FULL_RU[wd_idx]})"
            elif m.group(2):
                tgt = w0_s + timedelta(days=7 + wd_idx)
                lbl = _WD_FULL_RU[wd_idx]
            else:
                delta_days = (wd_idx - now_date.weekday()) % 7
                tgt = now_date + timedelta(days=delta_days)
                lbl = _WD_FULL_RU[wd_idx]
            add_span(
                _make_single_day_span(
                    tgt,
                    now_date=now_date,
                    period="custom",
                    label=lbl,
                    empty_phrase=_WD_FULL_RU[wd_idx].lower(),
                    span_start=m.start(),
                    span_end=m.end(),
                )
            )

    # 7. Позавчера / вчера / послезавтра / сегодня / завтра
    for m in re.finditer(r"\bпозавчера\w*", low):
        add_span(
            _make_single_day_span(
                now_date - timedelta(days=2),
                now_date=now_date,
                period="custom",
                label="Позавчера",
                empty_phrase="позавчера",
                span_start=m.start(),
                span_end=m.end(),
            )
        )
    for m in re.finditer(r"\bвчера\w*", low):
        add_span(
            _make_single_day_span(
                now_date - timedelta(days=1),
                now_date=now_date,
                period="custom",
                label="Вчера",
                empty_phrase="вчера",
                span_start=m.start(),
                span_end=m.end(),
            )
        )
    for m in re.finditer(r"\bпослезавтра\w*", low):
        add_span(
            _make_single_day_span(
                now_date + timedelta(days=2),
                now_date=now_date,
                period="custom",
                label="Послезавтра",
                empty_phrase="послезавтра",
                span_start=m.start(),
                span_end=m.end(),
            )
        )
    for m in re.finditer(r"\b(?:сегодн\w*|сегдня)\b", low):
        add_span(
            _make_single_day_span(
                now_date,
                now_date=now_date,
                period="today",
                label="Сегодня",
                empty_phrase="сегодня",
                span_start=m.start(),
                span_end=m.end(),
            )
        )
    for m in re.finditer(r"\b(?:завтра|завра)\w*", low):
        add_span(
            _make_single_day_span(
                now_date + timedelta(days=1),
                now_date=now_date,
                period="tomorrow",
                label="Завтра",
                empty_phrase="завтра",
                span_start=m.start(),
                span_end=m.end(),
            )
        )

    # 8. Ближайшее
    for m in re.finditer(r"\bближайш\w*", low):
        add_span(
            _make_single_day_span(
                now_date,
                now_date=now_date,
                period="next",
                label="Ближайшее занятие",
                empty_phrase="ближайшее время",
                span_start=m.start(),
                span_end=m.end(),
            )
        )

    spans.sort(key=lambda sp: sp.span_start)
    deduped: list[TemporalSpan] = []
    seen_keys: set[tuple[str, str | None, str | None, str]] = set()
    for sp in spans:
        key = (sp.period, sp.date_from, sp.date_to, sp.label)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        deduped.append(sp)
        if len(deduped) >= 8:
            break
    return deduped


_AGENDA_CUES = (
    "у меня",
    "мои дела",
    "какие дела",
    "будущ",
    "будуш",
    "что было",
    "что запланир",
    "что мне делать",
    "пары",
    "пар ",
    "пара ",
    "занят",
    "расписан",
    "нагрузк",
    "а что в",
    "посмотри",
)

_NON_AGENDA_CUES = (
    "объявлен",
    "опублик",
    "публик",
    "задай срок",
    "установи срок",
    "дедлайн",
    "срок сдачи",
    "слайд",
    "презентац",
    "pptx",
    "подготов",
    "созда",
    "состав",
    "накида",
    "провер",
    "требует",
    "требован",
    "методичк",
)


def has_temporal_schedule_cue(text: str) -> bool:
    """Проверяет, является ли фраза запросом о делах/расписании во времени."""
    low = _norm_low(text)
    if not low or "у тебя дела" in low or "как дела" in low and "мои" not in low and "у меня" not in low:
        return False
    if any(k in low for k in _NON_AGENDA_CUES):
        return False
    if not any(k in low for k in _AGENDA_CUES):
        return False
    return bool(resolve_temporal_expressions(low, date(2026, 12, 2)))
