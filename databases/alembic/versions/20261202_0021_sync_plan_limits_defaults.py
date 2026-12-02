"""Reset stale ta_plan_limits overrides so updated default plan limits apply."""
from __future__ import annotations

from alembic import op

revision = "20261202_0021"
down_revision = "20261201_0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    op.execute(
        """
        DO $$
        BEGIN
            IF to_regclass('teacher_agent.ta_plan_limits') IS NOT NULL THEN
                DELETE FROM teacher_agent.ta_plan_limits
                WHERE plan_id IN ('free', 'start', 'pro', 'ultra');
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    pass
