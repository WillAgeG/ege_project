"""PostgreSQL 17 хранилище и Transactional Outbox для «Вектор»."""

from .store import PostgresDatabase, create_store

__all__ = ["PostgresDatabase", "create_store"]
