"""Общие фикстуры и тестовые ускорители (только для pytest)."""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest

os.environ.setdefault("VEKTOR_FAST_TEST_SQLITE", "1")


@pytest.fixture(scope="session", autouse=True)
def _fast_test_crypto() -> Iterator[None]:
    """Снижает стоимость scrypt (N) в тестовой сессии без ослабления прод-безопасности."""
    import databases.sqlite.common as sqlite_common

    prev_n = sqlite_common.SCRYPT_N
    sqlite_common.SCRYPT_N = 256
    try:
        yield
    finally:
        sqlite_common.SCRYPT_N = prev_n
