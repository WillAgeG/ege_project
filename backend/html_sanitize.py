"""Быстрая очистка HTML и извлечение безопасного текста на Rust (библиотека nh3)."""

from __future__ import annotations

import html
import re

import nh3

HTML_SANITIZER_BACKEND = "nh3-rust"

ALLOWED_HTML_TAGS: set[str] = {
    "p", "br", "strong", "b", "em", "i", "u", "s", "mark", "span",
    "code", "pre", "ul", "ol", "li", "blockquote", "a",
    "table", "thead", "tbody", "tr", "th", "td",
    "h1", "h2", "h3", "h4", "hr", "sub", "sup",
}

ALLOWED_HTML_ATTRIBUTES: dict[str, set[str]] = {
    "a": {"href", "title"},
    "code": {"class"},
    "span": {"class"},
    "mark": {"class"},
    "th": {"colspan", "rowspan"},
    "td": {"colspan", "rowspan"},
}

ALLOWED_URL_SCHEMES: set[str] = {"http", "https", "mailto"}
CLEAN_CONTENT_TAGS: set[str] = {"script", "style", "iframe", "object", "embed"}

_EMPTY_TAGS: set[str] = set()
_BLOCK_BREAK_TAG_RE = re.compile(r"<(?:br|/p|/div|/li|/tr|/h[1-4])\b[^>]*>", re.IGNORECASE)
_SPACE_COLLAPSE_RE = re.compile(r"[ \t]{2,}")


def sanitize_html(raw: str | None) -> str:
    """Удаляет XSS, скрипты, обработчики событий и опасные ссылки через Rust nh3."""
    s = str(raw or "")
    if not s:
        return ""
    return nh3.clean(
        s,
        tags=ALLOWED_HTML_TAGS,
        attributes=ALLOWED_HTML_ATTRIBUTES,
        url_schemes=ALLOWED_URL_SCHEMES,
        clean_content_tags=CLEAN_CONTENT_TAGS,
        link_rel="noopener noreferrer",
    )


def strip_html_to_text(raw: str | None) -> str:
    """Безопасно извлекает чистый текст из HTML/Markdown без тегов и script/style содержимого."""
    s = str(raw or "")
    if not s:
        return ""
    if "<" not in s and "&" not in s:
        return s
    # Добавляем пробел вместо блочных разрывов до прохода nh3, чтобы слова не склеивались.
    if "<" in s:
        s = _BLOCK_BREAK_TAG_RE.sub(lambda m: f" {m.group(0)}", s)
    cleaned = nh3.clean(
        s,
        tags=_EMPTY_TAGS,
        clean_content_tags=CLEAN_CONTENT_TAGS,
    )
    unescaped = html.unescape(cleaned)
    return _SPACE_COLLAPSE_RE.sub(" ", unescaped).strip()
