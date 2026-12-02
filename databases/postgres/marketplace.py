"""Фасад доменной логики маркетплейса (кошелёк, эскроу, заявки, каталог, отзывы и споры, PostgreSQL 17)."""

from __future__ import annotations

from .marketplace_bookings import PgMarketplaceBookingsMixin, _PG_TO_MKT_STATUS
from .marketplace_community import PgMarketplaceCommunityMixin
from .marketplace_scheduler import PgMarketplaceSchedulerMixin
from .marketplace_tutors import PgMarketplaceTutorsMixin
from .marketplace_wallet import PgMarketplaceWalletMixin


class PgMarketplaceMixin(
    PgMarketplaceWalletMixin,
    PgMarketplaceTutorsMixin,
    PgMarketplaceBookingsMixin,
    PgMarketplaceCommunityMixin,
    PgMarketplaceSchedulerMixin,
):
    """Агрегированный миксин маркетплейса и эскроу для PostgresDatabase."""


__all__ = [
    "PgMarketplaceMixin",
    "_PG_TO_MKT_STATUS",
]
