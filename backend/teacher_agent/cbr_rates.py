"""Официальный курс USD/RUB Центрального банка РФ (ЦБ РФ) с кэшированием и fallback."""

from __future__ import annotations

from datetime import datetime, timezone
import logging
import math
import os
import sys
import time
from typing import Any
import xml.etree.ElementTree as ET

import httpx

logger = logging.getLogger(__name__)

CBR_XML_DAILY_URL: str = "https://www.cbr.ru/scripts/XML_daily.asp"
CBR_JSON_DAILY_URL: str = "https://www.cbr-xml-daily.ru/daily_json.js"
CBR_CACHE_TTL_HOURS: float = 4.0
CBR_ERROR_COOLDOWN_SEC: float = 600.0

_MIN_VALID_RATE: float = 10.0
_MAX_VALID_RATE: float = 500.0
_LAST_ERROR_MONO: float = 0.0


def is_pytest_running() -> bool:
    """Возвращает True внутри тестового прогона pytest (чтобы тесты не ходили в сеть)."""
    return bool("pytest" in sys.modules or os.environ.get("PYTEST_CURRENT_TEST"))


def _parse_rate_number(raw: Any) -> float:
    txt = str(raw or "").strip().replace("\u00a0", "").replace(" ", "").replace(",", ".")
    if not txt:
        raise ValueError("Пустое значение курса.")
    val = float(txt)
    if not math.isfinite(val) or val < _MIN_VALID_RATE or val > _MAX_VALID_RATE:
        raise ValueError(f"Курс вне допустимого диапазона ({_MIN_VALID_RATE}–{_MAX_VALID_RATE}).")
    return round(val, 4)


def _format_cbr_date(raw_date: str | None) -> str:
    txt = str(raw_date or "").strip()
    if not txt:
        return ""
    if len(txt) >= 10 and txt[2] == "." and txt[5] == ".":
        return txt[:10]
    iso_part = txt[:10]
    try:
        dt = datetime.strptime(iso_part, "%Y-%m-%d")
        return dt.strftime("%d.%m.%Y")
    except ValueError:
        return txt[:16]


def parse_cbr_xml_usd(raw_bytes: bytes) -> dict[str, Any]:
    """Разбирает XML ежедневных курсов ЦБ РФ и возвращает курс доллара США."""
    if not raw_bytes:
        raise ValueError("Пустой ответ XML от ЦБ РФ.")
    try:
        root = ET.fromstring(raw_bytes)
    except ET.ParseError:
        text = raw_bytes.decode("windows-1251", errors="replace")
        root = ET.fromstring(text.encode("utf-8"))

    date_str = _format_cbr_date(root.attrib.get("Date"))
    target = None
    for valute in root.findall(".//Valute"):
        vid = str(valute.attrib.get("ID") or "").strip().upper()
        char_code = str(valute.findtext("CharCode") or "").strip().upper()
        if vid == "R01235" or char_code == "USD":
            target = valute
            break
    if target is None:
        raise ValueError("Валюта USD (R01235) не найдена в XML ЦБ РФ.")

    vunit_txt = target.findtext("VunitRate")
    if vunit_txt and str(vunit_txt).strip():
        rate = _parse_rate_number(vunit_txt)
    else:
        val = _parse_rate_number(target.findtext("Value"))
        nom_txt = str(target.findtext("Nominal") or "1").strip().replace(",", ".")
        nominal = float(nom_txt) if nom_txt else 1.0
        if not math.isfinite(nominal) or nominal <= 0.0:
            nominal = 1.0
        rate = _parse_rate_number(val / nominal)
    return {"rate": rate, "date": date_str, "source": "cbr"}


def parse_cbr_json_usd(data: dict[str, Any]) -> dict[str, Any]:
    """Разбирает резервный JSON-фид cbr-xml-daily для курса USD/RUB."""
    if not isinstance(data, dict):
        raise ValueError("Некорректный JSON-ответ курса ЦБ.")
    valute = data.get("Valute")
    usd = valute.get("USD") if isinstance(valute, dict) else None
    if not isinstance(usd, dict):
        raise ValueError("Поле USD отсутствует в JSON-ответе ЦБ.")
    val = float(usd.get("Value"))
    nominal = float(usd.get("Nominal") or 1.0)
    if not math.isfinite(nominal) or nominal <= 0.0:
        nominal = 1.0
    rate = _parse_rate_number(val / nominal)
    date_str = _format_cbr_date(data.get("Date") or data.get("Timestamp"))
    return {"rate": rate, "date": date_str, "source": "cbr"}


def should_auto_refresh_cbr(
    cbr_fetched_at: str | None,
    *,
    ttl_hours: float = CBR_CACHE_TTL_HOURS,
    now_utc: datetime | None = None,
) -> bool:
    """Возвращает True, если кэш курса ЦБ отсутствует или старше `ttl_hours`."""
    raw = str(cbr_fetched_at or "").strip()
    if not raw:
        return True
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return True
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    ref_now = now_utc or datetime.now(timezone.utc)
    age_sec = (ref_now - dt.astimezone(timezone.utc)).total_seconds()
    return age_sec >= max(60.0, float(ttl_hours) * 3600.0)


async def fetch_cbr_usd_rate(
    client: httpx.AsyncClient | None = None,
    *,
    timeout: float = 5.0,
    respect_error_cooldown: bool = False,
) -> dict[str, Any] | None:
    """Загружает официальный курс USD/RUB с сайта ЦБ РФ (XML) или зеркала JSON."""
    global _LAST_ERROR_MONO

    now_mono = time.monotonic()
    if respect_error_cooldown and _LAST_ERROR_MONO > 0.0 and (now_mono - _LAST_ERROR_MONO) < CBR_ERROR_COOLDOWN_SEC:
        return None

    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=timeout, follow_redirects=True)
    headers = {"User-Agent": "VektorEGE/1.0 (+https://vektor-ege.ru)"}
    try:
        try:
            resp = await http.get(CBR_XML_DAILY_URL, headers=headers, timeout=timeout)
            resp.raise_for_status()
            parsed = parse_cbr_xml_usd(resp.content)
            _LAST_ERROR_MONO = 0.0
            return {**parsed, "fetchedAt": datetime.now(timezone.utc).isoformat()}
        except Exception as xml_exc:
            logger.debug("CBR XML_daily fetch/parse failed: %s", xml_exc)

        try:
            resp = await http.get(CBR_JSON_DAILY_URL, headers=headers, timeout=timeout)
            resp.raise_for_status()
            parsed = parse_cbr_json_usd(resp.json())
            _LAST_ERROR_MONO = 0.0
            return {**parsed, "fetchedAt": datetime.now(timezone.utc).isoformat()}
        except Exception as json_exc:
            logger.warning("CBR daily rate fetch failed (XML & JSON): %s", json_exc)
            _LAST_ERROR_MONO = time.monotonic()
            return None
    finally:
        if owns_client:
            await http.aclose()
