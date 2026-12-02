"""Фасад админ-аналитики, модерации, заявок, выплат НПД и техподдержки (PostgreSQL 17)."""

from __future__ import annotations

from .admin_access import PgAdminAccessMixin
from .admin_feedback import PgAdminFeedbackMixin
from .admin_helpers import (
    PgAdminSerializersMixin,
    _is_row_in_top,
    _resolve_bump_until,
    _to_utc_dt,
)
from .admin_ops import PgAdminOpsMixin
from .admin_support import PgAdminSupportMixin
from .admin_users import PgAdminUsersMixin


class PgAdminMixin(
    PgAdminSerializersMixin,
    PgAdminUsersMixin,
    PgAdminAccessMixin,
    PgAdminOpsMixin,
    PgAdminFeedbackMixin,
    PgAdminSupportMixin,
):
    """Агрегированный миксин администрирования, модерации и поддержки для PostgresDatabase."""


__all__ = [
    "PgAdminMixin",
    "_is_row_in_top",
    "_resolve_bump_until",
    "_to_utc_dt",
]
