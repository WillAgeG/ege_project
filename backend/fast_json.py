"""Высокопроизводительный JSON-адаптер на базе Rust-библиотеки orjson.

Повторяет интерфейс стандартного модуля `json` (`dumps`, `loads`, `dump`, `load`,
`JSONDecodeError`, `JSONDecoder`) и предоставляет `FastORJSONResponse` для FastAPI.
"""

from __future__ import annotations

import json as _stdlib_json
from typing import IO, Any, Callable

from fastapi.responses import JSONResponse
import orjson

JSONDecodeError = _stdlib_json.JSONDecodeError
JSONDecoder = _stdlib_json.JSONDecoder

DEFAULT_OPT = orjson.OPT_NON_STR_KEYS | orjson.OPT_SERIALIZE_NUMPY


def dumps_bytes(
    obj: Any,
    *,
    indent: int | str | None = None,
    sort_keys: bool = False,
    default: Callable[[Any], Any] | None = None,
) -> bytes:
    """Сериализует объект в компактные UTF-8 байты через Rust `orjson`."""
    opt = DEFAULT_OPT
    if indent == 2:
        opt |= orjson.OPT_INDENT_2
    elif indent is not None:
        return _stdlib_json.dumps(
            obj,
            ensure_ascii=False,
            indent=indent,
            sort_keys=sort_keys,
            default=default,
        ).encode("utf-8")
    if sort_keys:
        opt |= orjson.OPT_SORT_KEYS
    return orjson.dumps(obj, option=opt, default=default)


def dumps(
    obj: Any,
    *,
    ensure_ascii: bool = False,
    separators: tuple[str, str] | None = None,
    indent: int | str | None = None,
    sort_keys: bool = False,
    default: Callable[[Any], Any] | None = None,
    **_extra: Any,
) -> str:
    """Сериализует объект в JSON-строку через Rust `orjson` (для ASCII/нестандартного indent — fallback)."""
    del separators
    if ensure_ascii or (indent is not None and indent != 2):
        return _stdlib_json.dumps(
            obj,
            ensure_ascii=ensure_ascii,
            indent=indent,
            sort_keys=sort_keys,
            default=default,
        )
    return dumps_bytes(obj, indent=indent, sort_keys=sort_keys, default=default).decode("utf-8")


def loads(data: bytes | bytearray | memoryview | str) -> Any:
    """Десериализует JSON из `bytes` или `str` через Rust `orjson`."""
    return orjson.loads(data)


def load(fp: IO[bytes] | IO[str]) -> Any:
    """Читает и парсит JSON из файлового объекта."""
    return orjson.loads(fp.read())


def dump(
    obj: Any,
    fp: IO[str],
    *,
    ensure_ascii: bool = False,
    indent: int | str | None = None,
    sort_keys: bool = False,
    default: Callable[[Any], Any] | None = None,
) -> None:
    """Записывает сериализованный JSON в файловый объект."""
    fp.write(
        dumps(
            obj,
            ensure_ascii=ensure_ascii,
            indent=indent,
            sort_keys=sort_keys,
            default=default,
        )
    )


class FastORJSONResponse(JSONResponse):
    """Быстрый JSONResponse для FastAPI с прямой выдачей UTF-8 байтов через `orjson`."""

    def render(self, content: Any) -> bytes:
        return dumps_bytes(content)
