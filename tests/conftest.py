"""Общие фикстуры и тестовые ускорители (только для pytest)."""

from __future__ import annotations

from collections.abc import Callable, Iterator
import socketserver

import pytest

from tests.pg_test_utils import (
    cleanup_active_test_dbs,
    cleanup_worker_templates,
    create_test_db,
    current_worker_id,
    drop_test_db,
)


@pytest.fixture(scope="session", autouse=True)
def _fast_test_crypto() -> Iterator[None]:
    """Снижает стоимость scrypt (N) в тестовой сессии без ослабления прод-безопасности."""
    import databases.common as db_common

    prev_n = db_common.SCRYPT_N
    db_common.SCRYPT_N = 256
    try:
        yield
    finally:
        db_common.SCRYPT_N = prev_n


@pytest.fixture(scope="session", autouse=True)
def _fast_test_http_server_shutdown() -> Iterator[None]:
    """Снижает poll_interval в BaseServer.serve_forever (0.5s -> 0.02s), убирая паузу на shutdown() в тестах."""
    orig_serve_forever = socketserver.BaseServer.serve_forever

    def _fast_serve_forever(self: socketserver.BaseServer, poll_interval: float = 0.5) -> None:
        eff_interval = 0.02 if poll_interval == 0.5 else poll_interval
        orig_serve_forever(self, poll_interval=eff_interval)

    socketserver.BaseServer.serve_forever = _fast_serve_forever  # type: ignore[method-assign]
    try:
        yield
    finally:
        socketserver.BaseServer.serve_forever = orig_serve_forever  # type: ignore[method-assign]


@pytest.fixture(scope="session")
def pg_worker_id() -> str:
    return current_worker_id()


@pytest.fixture(scope="session", autouse=True)
def _cleanup_pg_templates(pg_worker_id: str) -> Iterator[None]:
    try:
        yield
    finally:
        cleanup_worker_templates(pg_worker_id)


@pytest.fixture(autouse=True)
def _cleanup_active_test_dbs() -> Iterator[None]:
    try:
        yield
    finally:
        cleanup_active_test_dbs()


@pytest.fixture
def pg_url(pg_worker_id: str) -> Iterator[str]:
    """Изолированная БД PostgreSQL 17 (с демо-сидами и схемами oltp/outbox/teacher_agent)."""
    db_name, dsn = create_test_db(pg_worker_id, seed_demo=True)
    try:
        yield dsn
    finally:
        drop_test_db(db_name)


@pytest.fixture
def pg_empty_url(pg_worker_id: str) -> Iterator[str]:
    """Изолированная БД PostgreSQL 17 без демо-сидов."""
    db_name, dsn = create_test_db(pg_worker_id, seed_demo=False)
    try:
        yield dsn
    finally:
        drop_test_db(db_name)


@pytest.fixture
def pg_blank_url(pg_worker_id: str) -> Iterator[str]:
    """Полностью пустая БД PostgreSQL 17 (для тестов миграций Alembic)."""
    db_name, dsn = create_test_db(pg_worker_id, blank=True)
    try:
        yield dsn
    finally:
        drop_test_db(db_name)


@pytest.fixture
def pg_db_factory(pg_worker_id: str) -> Iterator[Callable[..., str]]:
    """Фабрика дополнительных изолированных тестовых БД PostgreSQL 17 в рамках одного теста."""
    created: list[str] = []

    def _make(*, seed_demo: bool = True, blank: bool = False) -> str:
        db_name, dsn = create_test_db(pg_worker_id, seed_demo=seed_demo, blank=blank)
        created.append(db_name)
        return dsn

    try:
        yield _make
    finally:
        for db_name in reversed(created):
            drop_test_db(db_name)
