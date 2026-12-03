"""Add notifications_muted_until to oltp.telegram_bindings for silent 1-year auto-reenable."""
from __future__ import annotations

from alembic import op

revision = "20261203_0023"
down_revision = "20261202_0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    op.execute(
        "ALTER TABLE IF EXISTS oltp.telegram_bindings ADD COLUMN IF NOT EXISTS notifications_muted_until TIMESTAMPTZ"
    )
    op.execute(
        """
        UPDATE oltp.telegram_bindings
        SET notifications_muted_until = COALESCE(updated_at, NOW()) + INTERVAL '365 days'
        WHERE notifications_enabled = FALSE
          AND notifications_muted_until IS NULL
        """
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    op.execute(
        "ALTER TABLE IF EXISTS oltp.telegram_bindings DROP COLUMN IF EXISTS notifications_muted_until"
    )
