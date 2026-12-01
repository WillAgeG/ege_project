"""Фасад PostgreSQL 17 хранилища (psycopg_pool) и Transactional Outbox."""

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from backend.config import Settings

from .admin import PgAdminMixin
from .auth_docs import PgAuthDocsMixin
from .calendar_realtime import PgCalendarRealtimeMixin
from .chat import PgChatMixin
from .marketplace import PgMarketplaceMixin
from .media import PgMediaMixin
from .payments import PgPaymentsMixin
from .payouts import PgPayoutsMixin
from .schema import (
    PgSchemaMixin,
    _build_envelope,
    _doc_outbox_meta,
    _iso_utc,
    _normalize_dow,
    _normalize_tz,
    _row_to_user,
    _utc_now,
)
from .telegram import PgTelegramMixin


class PostgresDatabase(
    PgSchemaMixin,
    PgAuthDocsMixin,
    PgCalendarRealtimeMixin,
    PgAdminMixin,
    PgMarketplaceMixin,
    PgChatMixin,
    PgTelegramMixin,
    PgMediaMixin,
    PgPaymentsMixin,
    PgPayoutsMixin,
):
    """PostgreSQL 17 хранилище с psycopg_pool и Transactional Outbox."""

    def __init__(
        self,
        database_url: str,
        *,
        min_size: int = 1,
        max_size: int = 10,
        seed_demo: bool = False,
        run_constraint_migrations: bool = True,
        skip_schema_init: bool = False,
    ) -> None:
        dsn = str(database_url or "").strip()
        if not dsn:
            raise RuntimeError("DATABASE_URL is required (PostgreSQL only)")
        self.database_url = dsn
        self._seed_demo = bool(seed_demo)
        self._run_constraint_migrations = bool(run_constraint_migrations)
        self._pool = ConnectionPool(
            conninfo=dsn,
            min_size=min_size,
            max_size=max_size,
            kwargs={"row_factory": dict_row},
            open=True,
        )
        if not skip_schema_init:
            self._init_schema()


def create_store(settings: Settings) -> PostgresDatabase:
    """Фабрика PostgreSQL-хранилища по настройкам Settings."""
    dsn = str(getattr(settings, "database_url", "") or "").strip()
    if not dsn:
        raise RuntimeError("DATABASE_URL is required (PostgreSQL only)")
    seed_demo = False
    is_prod = str(getattr(settings, "env", "development") or "").strip().lower() == "production"
    raw_ddl = getattr(settings, "db_run_constraint_ddl", None)
    run_constraint_migrations = (not is_prod) if raw_ddl is None else bool(raw_ddl)
    skip_schema_init = bool(getattr(settings, "db_skip_schema_init", False))
    return PostgresDatabase(
        dsn,
        seed_demo=seed_demo,
        run_constraint_migrations=run_constraint_migrations,
        skip_schema_init=skip_schema_init,
    )


__all__ = [
    "PgAdminMixin",
    "PgAuthDocsMixin",
    "PgCalendarRealtimeMixin",
    "PgChatMixin",
    "PgMarketplaceMixin",
    "PgMediaMixin",
    "PgPaymentsMixin",
    "PgPayoutsMixin",
    "PgSchemaMixin",
    "PgTelegramMixin",
    "PostgresDatabase",
    "_build_envelope",
    "_doc_outbox_meta",
    "_iso_utc",
    "_normalize_dow",
    "_normalize_tz",
    "_row_to_user",
    "_utc_now",
    "create_store",
]
