"""Утилиты изоляции тестовых баз данных PostgreSQL 17 для pytest (TEMPLATE cloning per xdist worker)."""

from __future__ import annotations

import os
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit, urlunsplit
import uuid

import psycopg

DEFAULT_TEST_PG_URL = "postgresql://postgres@127.0.0.1:5433/vektor_ege"
_IDENT_RE = re.compile(r"^[a-zA-Z0-9_]+$")
_SESSION_SALT = uuid.uuid4().hex[:6]
_TEMPLATE_CACHE: dict[tuple[str, str], str] = {}
_TRACKED_DBS: set[str] = set()
_ACTIVE_KEYED_DBS: dict[tuple[str, bool, bool], tuple[str, str]] = {}
_ACTIVE_EXTRA_DBS: list[str] = []
_ACTIVE_CLOSEABLES: list[object] = []


def track_closeable(obj: object) -> object:
    _ACTIVE_CLOSEABLES.append(obj)
    return obj


def _base_pg_url() -> str:
    return (
        os.environ.get("TEST_PG_URL", "").strip()
        or os.environ.get("DATABASE_URL", "").strip()
        or DEFAULT_TEST_PG_URL
    )


def swap_db_name(dsn: str, db_name: str) -> str:
    parts = urlsplit(dsn)
    return urlunsplit((parts.scheme, parts.netloc, f"/{db_name}", parts.query, parts.fragment))


def admin_pg_url() -> str:
    return swap_db_name(_base_pg_url(), "postgres")


def _safe_ident(raw: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_]", "_", raw.strip().lower())
    if not cleaned or not _IDENT_RE.match(cleaned):
        return "gw0"
    return cleaned[:24]


def current_worker_id() -> str:
    return _safe_ident(os.environ.get("PYTEST_XDIST_WORKER") or "main")


def drop_test_db(db_name: str) -> None:
    if not _IDENT_RE.match(db_name):
        raise ValueError(f"Unsafe database name: {db_name}")
    try:
        with psycopg.connect(admin_pg_url(), autocommit=True) as conn:
            conn.execute(
                """
                SELECT pg_terminate_backend(pid)
                FROM pg_stat_activity
                WHERE datname = %s AND pid <> pg_backend_pid()
                """,
                (db_name,),
            )
            conn.execute(f'DROP DATABASE IF EXISTS "{db_name}"')
    finally:
        _TRACKED_DBS.discard(db_name)


def ensure_template_db(worker_id: str, kind: str = "demo") -> str:
    """Создаёт и кэширует шаблонную БД для воркера (kind: 'demo' | 'empty')."""
    if kind not in ("demo", "empty"):
        raise ValueError(f"Unsupported template kind: {kind}")
    w = _safe_ident(worker_id)
    key = (w, kind)
    cached = _TEMPLATE_CACHE.get(key)
    if cached:
        return cached

    tpl_name = f"vektor_tpl_{kind}_{w}_{_SESSION_SALT}"
    with psycopg.connect(admin_pg_url(), autocommit=True) as conn:
        conn.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()",
            (tpl_name,),
        )
        conn.execute(f'DROP DATABASE IF EXISTS "{tpl_name}"')
        conn.execute(f'CREATE DATABASE "{tpl_name}"')

    tpl_dsn = swap_db_name(_base_pg_url(), tpl_name)
    from backend.teacher_agent.store import TeacherAgentStore
    from databases.postgres import PostgresDatabase

    with tempfile.TemporaryDirectory(prefix="vektor_tpl_") as tmp_dir:
        pg_db = PostgresDatabase(tpl_dsn, min_size=1, max_size=2, seed_demo=(kind == "demo"))
        try:
            ta_store = TeacherAgentStore(tpl_dsn, data_dir=Path(tmp_dir), min_size=1, max_size=2)
            ta_store.close()
        finally:
            pg_db.close()

    with psycopg.connect(admin_pg_url(), autocommit=True) as conn:
        conn.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()",
            (tpl_name,),
        )

    _TEMPLATE_CACHE[key] = tpl_name
    return tpl_name


def create_test_db(worker_id: str | None = None, *, seed_demo: bool = True, blank: bool = False) -> tuple[str, str]:
    """Создаёт изолированную тестовую БД (через TEMPLATE для скорости) и возвращает (db_name, dsn)."""
    w = _safe_ident(worker_id or current_worker_id())
    db_name = f"vektor_t_{w}_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(admin_pg_url(), autocommit=True) as conn:
        if blank:
            conn.execute(f'CREATE DATABASE "{db_name}"')
        else:
            tpl_name = ensure_template_db(w, "demo" if seed_demo else "empty")
            conn.execute(f'CREATE DATABASE "{db_name}" TEMPLATE "{tpl_name}"')
    _TRACKED_DBS.add(db_name)
    return db_name, swap_db_name(_base_pg_url(), db_name)


def get_test_pg_url(
    key: object | None = None,
    *,
    seed_demo: bool = True,
    blank: bool = False,
) -> str:
    """Возвращает изолированный PostgreSQL DSN для текущего теста.

    При одинаковом ``key`` (например ``tmp_path / "app.db"``) в пределах одного
    теста возвращает ту же самую временную БД (эмулируя повторное открытие файла).
    Все созданные БД удаляются в teardown фикстуры ``_cleanup_active_test_dbs``.
    """
    if key is not None:
        norm_key = (str(key), bool(seed_demo), bool(blank))
        existing = _ACTIVE_KEYED_DBS.get(norm_key)
        if existing is not None:
            return existing[1]
        db_name, dsn = create_test_db(current_worker_id(), seed_demo=seed_demo, blank=blank)
        _ACTIVE_KEYED_DBS[norm_key] = (db_name, dsn)
        return dsn
    db_name, dsn = create_test_db(current_worker_id(), seed_demo=seed_demo, blank=blank)
    _ACTIVE_EXTRA_DBS.append(db_name)
    return dsn


def cleanup_active_test_dbs() -> None:
    """Закрывает зарегистрированные пулы и удаляет все временные БД текущего теста."""
    for obj in reversed(_ACTIVE_CLOSEABLES):
        try:
            close_fn = getattr(obj, "close", None)
            if callable(close_fn):
                close_fn()
        except Exception:
            pass
    _ACTIVE_CLOSEABLES.clear()
    names: list[str] = []
    for db_name, _dsn in _ACTIVE_KEYED_DBS.values():
        names.append(db_name)
    _ACTIVE_KEYED_DBS.clear()
    names.extend(_ACTIVE_EXTRA_DBS)
    _ACTIVE_EXTRA_DBS.clear()
    for db_name in reversed(names):
        drop_test_db(db_name)


def cleanup_worker_templates(worker_id: str | None = None) -> None:
    cleanup_active_test_dbs()
    w = _safe_ident(worker_id) if worker_id else None
    for db_name in list(_TRACKED_DBS):
        drop_test_db(db_name)
    for key in list(_TEMPLATE_CACHE.keys()):
        if w is None or key[0] == w:
            tpl_name = _TEMPLATE_CACHE.pop(key)
            drop_test_db(tpl_name)
