"""Рендеринг графиков и диаграмм (PNG/SVG) из Vega-Lite спецификаций на Rust-движке `vl-convert-python`."""

from __future__ import annotations

import copy
import json
import re
from typing import Any

try:
    import vl_convert as vlc  # type: ignore[import-not-found]
    _VL_CONVERT_AVAILABLE = True
except ImportError:  # pragma: no cover
    vlc = None  # type: ignore[assignment]
    _VL_CONVERT_AVAILABLE = False

MAX_CHART_BYTES = 8 * 1024 * 1024
MAX_SPEC_JSON_BYTES = 512_000
MAX_DATA_ROWS = 10_000
DEFAULT_CHART_WIDTH = 680
DEFAULT_CHART_HEIGHT = 380
DEFAULT_PNG_SCALE = 2.0

VEKTOR_CHART_PALETTE: list[str] = [
    "#2563eb",
    "#10b981",
    "#f59e0b",
    "#ef4444",
    "#8b5cf6",
    "#06b6d4",
    "#ec4899",
    "#14b8a6",
]

CHART_FONT_STACK = "DejaVu Sans, Liberation Sans, Inter, Arial, sans-serif"

_EXTERNAL_SCHEME_RE = re.compile(r"^(?:https?|file|ftp|data):", re.IGNORECASE)
_SVG_SCRIPT_RE = re.compile(r"<script\b[^>]*>[\s\S]*?</script>", re.IGNORECASE)
_SVG_FOREIGN_OBJ_RE = re.compile(r"<foreignObject\b[^>]*>[\s\S]*?</foreignObject>", re.IGNORECASE)
_SVG_EVENT_ATTR_RE = re.compile(r"""\s+on[a-z]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""", re.IGNORECASE)
_SVG_JS_URI_RE = re.compile(r"""(?:href|xlink:href)\s*=\s*(?:"\s*javascript:[^"]*"|'\s*javascript:[^']*')""", re.IGNORECASE)
_SAFE_SLUG_RE = re.compile(r"[^a-zA-Z0-9а-яА-ЯёЁ_-]+")

_CYR_TRANSLIT: dict[str, str] = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}

_VALID_SHORTHAND_TYPES = frozenset({"bar", "line", "area", "scatter", "pie", "donut"})


def _slugify_chart_filename(title: str, ext: str, explicit_filename: str | None = None) -> str:
    clean_ext = "svg" if str(ext or "").strip().lower() == "svg" else "png"
    raw = str(explicit_filename or title or "chart").strip()
    if "." in raw:
        stem, maybe_ext = raw.rsplit(".", 1)
        if maybe_ext.lower() in {"png", "svg"}:
            raw = stem
    translit = "".join(_CYR_TRANSLIT.get(ch, ch) for ch in raw.lower())
    slug = _SAFE_SLUG_RE.sub("_", translit).strip("_-")[:48] or "chart"
    return f"{slug}.{clean_ext}"


def _assert_safe_vegalite_spec(spec: dict[str, Any]) -> None:
    """Блокирует любые внешние URL в `data` / `lookup` (защита от SSRF) и ограничивает размер."""
    if not isinstance(spec, dict):
        raise ValueError("Спецификация Vega-Lite должна быть JSON-объектом.")
    try:
        serialized = json.dumps(spec, ensure_ascii=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Спецификация Vega-Lite не сериализуется в JSON: {exc}") from exc
    if len(serialized.encode("utf-8")) > MAX_SPEC_JSON_BYTES:
        raise ValueError("Спецификация графика слишком большая (максимум 512 КБ).")

    row_count = 0

    def _walk(node: Any, in_data_ctx: bool = False) -> None:
        nonlocal row_count
        if isinstance(node, dict):
            for k, v in node.items():
                kl = str(k).lower()
                if in_data_ctx and kl == "url":
                    raise ValueError("Внешние URL в data.url запрещены; передайте данные напрямую в data.values.")
                if kl == "url" and isinstance(v, str) and _EXTERNAL_SCHEME_RE.match(v.strip()):
                    raise ValueError("Внешние сетевые URL в спецификации графика запрещены; передайте данные в data.values.")
                if kl == "values" and isinstance(v, list):
                    row_count += len(v)
                    if row_count > MAX_DATA_ROWS:
                        raise ValueError(f"Слишком много точек данных (максимум {MAX_DATA_ROWS}).")
                child_in_data = in_data_ctx or kl in {"data", "from", "datasets"}
                _walk(v, in_data_ctx=child_in_data)
        elif isinstance(node, list):
            for item in node:
                _walk(item, in_data_ctx=in_data_ctx)

    _walk(spec)


def _infer_vl_field_type(values: list[Any], *, prefer_nominal: bool = False) -> str:
    non_null = [v for v in values if v is not None]
    if not non_null:
        return "nominal"
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in non_null):
        return "ordinal" if prefer_nominal else "quantitative"
    # Простая проверка ISO-дат (YYYY-MM-DD)
    iso_date_re = re.compile(r"^\d{4}-\d{2}(?:-\d{2})?(?:[T ]\d{2}:\d{2})?")
    if all(isinstance(v, str) and iso_date_re.match(v.strip()) for v in non_null):
        return "temporal"
    return "nominal"


def build_shorthand_vegalite_spec(
    *,
    title: str,
    chart_type: str,
    data: list[dict[str, Any]],
    x_field: str | None = None,
    y_field: str | None = None,
    series_field: str | None = None,
    x_title: str | None = None,
    y_title: str | None = None,
    width: int | None = None,
    height: int | None = None,
) -> dict[str, Any]:
    """Собирает аккуратную Vega-Lite v5 спецификацию из упрощённых параметров."""
    ctype = str(chart_type or "bar").strip().lower()
    if ctype not in _VALID_SHORTHAND_TYPES:
        raise ValueError(
            f"Неподдерживаемый тип графика «{chart_type}». Доступны: bar, line, area, scatter, pie, donut."
        )
    if not isinstance(data, list) or not data:
        raise ValueError("Передайте непустой массив объектов `data` для построения графика.")
    rows = [r for r in data if isinstance(r, dict)]
    if not rows:
        raise ValueError("Элементы `data` должны быть JSON-объектами с полями значений.")
    if len(rows) > MAX_DATA_ROWS:
        raise ValueError(f"Слишком много точек данных (максимум {MAX_DATA_ROWS}).")

    sample_keys = list(rows[0].keys())
    xf = str(x_field or "").strip() or (sample_keys[0] if sample_keys else "")
    yf = str(y_field or "").strip() or (sample_keys[1] if len(sample_keys) >= 2 else "")
    sf = str(series_field or "").strip() or None
    if not xf or not yf:
        raise ValueError("Укажите поля `x_field` и `y_field` (или не менее двух полей в каждом объекте `data`).")

    x_vals = [r.get(xf) for r in rows]
    y_vals = [r.get(yf) for r in rows]

    if ctype in {"pie", "donut"}:
        mark_obj: dict[str, Any] = {"type": "arc", "tooltip": True}
        if ctype == "donut":
            mark_obj["innerRadius"] = 68
        encoding: dict[str, Any] = {
            "theta": {"field": yf, "type": "quantitative", "stack": True},
            "color": {
                "field": xf,
                "type": "nominal",
                "legend": {"title": x_title or xf, "orient": "right"},
            },
        }
        return {
            "$schema": "https://vega.github.io/schema/vega-lite/v5.json",
            "title": str(title or "").strip(),
            "width": int(width or 460),
            "height": int(height or 360),
            "data": {"values": rows},
            "mark": mark_obj,
            "encoding": encoding,
        }

    x_type = _infer_vl_field_type(x_vals, prefer_nominal=(ctype == "bar"))
    y_type = _infer_vl_field_type(y_vals, prefer_nominal=False)

    mark_map: dict[str, Any] = {
        "bar": {"type": "bar", "cornerRadiusTopLeft": 4, "cornerRadiusTopRight": 4},
        "line": {"type": "line", "point": {"filled": True, "size": 52}, "strokeWidth": 2.5},
        "area": {"type": "area", "line": {"strokeWidth": 2}, "opacity": 0.35},
        "scatter": {"type": "circle", "size": 72, "opacity": 0.82},
    }
    x_enc: dict[str, Any] = {"field": xf, "type": x_type, "title": x_title or xf}
    if x_type in {"nominal", "ordinal"}:
        x_enc["sort"] = None
        if len(rows) > 7:
            x_enc["axis"] = {"labelAngle": -28}
    y_enc: dict[str, Any] = {"field": yf, "type": y_type, "title": y_title or yf}
    encoding = {"x": x_enc, "y": y_enc}
    if sf:
        encoding["color"] = {"field": sf, "type": "nominal", "legend": {"title": sf}}
        if ctype == "bar":
            encoding["xOffset"] = {"field": sf}

    return {
        "$schema": "https://vega.github.io/schema/vega-lite/v5.json",
        "title": str(title or "").strip(),
        "width": int(width or DEFAULT_CHART_WIDTH),
        "height": int(height or DEFAULT_CHART_HEIGHT),
        "data": {"values": rows},
        "mark": mark_map[ctype],
        "encoding": encoding,
    }


def normalize_vegalite_spec(
    spec: dict[str, Any],
    *,
    title: str = "",
    width: int | None = None,
    height: int | None = None,
) -> tuple[dict[str, Any], int, int]:
    """Валидирует спецификацию, применяет безопасные размеры и читаемую типографику."""
    norm = copy.deepcopy(spec)
    _assert_safe_vegalite_spec(norm)

    if not norm.get("$schema"):
        norm["$schema"] = "https://vega.github.io/schema/vega-lite/v5.json"

    clean_title = str(title or "").strip()
    if clean_title and not norm.get("title"):
        norm["title"] = clean_title

    is_composite = any(k in norm for k in ("hconcat", "vconcat", "concat", "facet", "repeat"))
    eff_w = max(240, min(1400, int(width or norm.get("width") or DEFAULT_CHART_WIDTH))) if isinstance(width or norm.get("width") or DEFAULT_CHART_WIDTH, (int, float)) else DEFAULT_CHART_WIDTH
    eff_h = max(180, min(1000, int(height or norm.get("height") or DEFAULT_CHART_HEIGHT))) if isinstance(height or norm.get("height") or DEFAULT_CHART_HEIGHT, (int, float)) else DEFAULT_CHART_HEIGHT
    if not is_composite:
        norm["width"] = eff_w
        norm["height"] = eff_h

    if "background" not in norm:
        norm["background"] = "#ffffff"
    if "padding" not in norm:
        norm["padding"] = {"left": 14, "right": 16, "top": 14, "bottom": 14}

    cfg = norm.get("config")
    if not isinstance(cfg, dict):
        cfg = {}
    cfg.setdefault("font", CHART_FONT_STACK)
    cfg.setdefault("view", {"stroke": "transparent"})
    cfg.setdefault(
        "title",
        {
            "font": CHART_FONT_STACK,
            "fontSize": 16,
            "fontWeight": 700,
            "color": "#0f172a",
            "anchor": "start",
            "offset": 14,
        },
    )
    cfg.setdefault(
        "axis",
        {
            "labelFont": CHART_FONT_STACK,
            "titleFont": CHART_FONT_STACK,
            "labelFontSize": 11.5,
            "titleFontSize": 12.5,
            "titleFontWeight": 600,
            "labelColor": "#334155",
            "titleColor": "#0f172a",
            "gridColor": "#e2e8f0",
            "domainColor": "#cbd5e1",
            "tickColor": "#cbd5e1",
            "titlePadding": 10,
        },
    )
    cfg.setdefault(
        "legend",
        {
            "labelFont": CHART_FONT_STACK,
            "titleFont": CHART_FONT_STACK,
            "labelFontSize": 11.5,
            "titleFontSize": 12,
            "labelColor": "#334155",
            "titleColor": "#0f172a",
        },
    )
    cfg.setdefault("range", {"category": VEKTOR_CHART_PALETTE})
    norm["config"] = cfg
    return norm, eff_w, eff_h


def _sanitize_svg(svg_text: str) -> str:
    cleaned = _SVG_SCRIPT_RE.sub("", str(svg_text or ""))
    cleaned = _SVG_FOREIGN_OBJ_RE.sub("", cleaned)
    cleaned = _SVG_EVENT_ATTR_RE.sub("", cleaned)
    cleaned = _SVG_JS_URI_RE.sub('href=""', cleaned)
    return cleaned


def render_vegalite_chart(
    *,
    title: str,
    spec: dict[str, Any] | None = None,
    chart_type: str | None = None,
    data: list[dict[str, Any]] | None = None,
    x_field: str | None = None,
    y_field: str | None = None,
    series_field: str | None = None,
    x_title: str | None = None,
    y_title: str | None = None,
    fmt: str = "png",
    width: int | None = None,
    height: int | None = None,
    scale: float = DEFAULT_PNG_SCALE,
    filename: str | None = None,
) -> dict[str, Any]:
    """Рендерит Vega-Lite спецификацию (или упрощённые данные) в PNG или SVG через Rust `vl-convert`."""
    if not _VL_CONVERT_AVAILABLE or vlc is None:
        raise RuntimeError("Пакет vl-convert-python не установлен на сервере.")

    eff_fmt = "svg" if str(fmt or "").strip().lower() == "svg" else "png"
    clean_title = str(title or "График").strip() or "График"

    if isinstance(spec, dict) and spec:
        raw_spec = spec
    elif isinstance(data, list) and data:
        raw_spec = build_shorthand_vegalite_spec(
            title=clean_title,
            chart_type=chart_type or "bar",
            data=data,
            x_field=x_field,
            y_field=y_field,
            series_field=series_field,
            x_title=x_title,
            y_title=y_title,
            width=width,
            height=height,
        )
    else:
        raise ValueError("Передайте `spec` (Vega-Lite JSON) или `chart_type` + `data` для построения графика.")

    norm_spec, eff_w, eff_h = normalize_vegalite_spec(
        raw_spec,
        title=clean_title,
        width=width,
        height=height,
    )

    try:
        if eff_fmt == "svg":
            raw_svg = str(vlc.vegalite_to_svg(norm_spec) or "")
            safe_svg = _sanitize_svg(raw_svg)
            out_bytes = safe_svg.encode("utf-8")
            mime_type = "image/svg+xml"
        else:
            eff_scale = max(1.0, min(3.0, float(scale or DEFAULT_PNG_SCALE)))
            out_bytes = bytes(vlc.vegalite_to_png(norm_spec, scale=eff_scale))
            mime_type = "image/png"
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Ошибка рендеринга Vega-Lite спецификации: {exc}") from exc

    if not out_bytes:
        raise ValueError("Рендерер графика вернул пустой результат.")
    if len(out_bytes) > MAX_CHART_BYTES:
        raise ValueError("Итоговый график превышает лимит размера 8 МБ.")

    safe_fname = _slugify_chart_filename(clean_title, eff_fmt, explicit_filename=filename)
    return {
        "ok": True,
        "bytes": out_bytes,
        "ext": eff_fmt,
        "mimeType": mime_type,
        "filename": safe_fname,
        "title": clean_title,
        "width": eff_w,
        "height": eff_h,
        "sizeBytes": len(out_bytes),
        "engine": "vl-convert-rust",
    }
