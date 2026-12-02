"""Add bumped_until and multi-role/verified user columns to PostgreSQL schema."""
from __future__ import annotations

from alembic import op

revision = "20261201_0020"
down_revision = "20261201_0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    op.execute(
        "ALTER TABLE IF EXISTS oltp.tutors ADD COLUMN IF NOT EXISTS bumped_until TIMESTAMPTZ"
    )
    op.execute(
        "ALTER TABLE IF EXISTS oltp.users ADD COLUMN IF NOT EXISTS roles TEXT[] NOT NULL DEFAULT ARRAY['student']::text[]"
    )
    op.execute(
        """
        UPDATE oltp.users
        SET roles = ARRAY[role]::text[]
        WHERE roles IS NULL OR cardinality(roles) = 0 OR NOT (role = ANY(roles))
        """
    )
    op.execute(
        "ALTER TABLE IF EXISTS oltp.users ADD COLUMN IF NOT EXISTS verified BOOLEAN NOT NULL DEFAULT FALSE"
    )
    op.execute(
        "ALTER TABLE IF EXISTS oltp.users ADD COLUMN IF NOT EXISTS bumped_until TIMESTAMPTZ"
    )
    op.execute(
        "ALTER TABLE oltp.users DROP CONSTRAINT IF EXISTS users_role_check"
    )
    op.execute(
        "ALTER TABLE oltp.users ADD CONSTRAINT users_role_check CHECK (role IN ('student', 'tutor', 'ai-user', 'admin'))"
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    op.execute(
        "UPDATE oltp.users SET role = 'student' WHERE role = 'ai-user'"
    )
    op.execute(
        "ALTER TABLE oltp.users DROP CONSTRAINT IF EXISTS users_role_check"
    )
    op.execute(
        "ALTER TABLE oltp.users ADD CONSTRAINT users_role_check CHECK (role IN ('student', 'tutor', 'admin'))"
    )
    op.execute(
        "ALTER TABLE IF EXISTS oltp.users DROP COLUMN IF EXISTS bumped_until"
    )
    op.execute(
        "ALTER TABLE IF EXISTS oltp.users DROP COLUMN IF EXISTS verified"
    )
    op.execute(
        "ALTER TABLE IF EXISTS oltp.users DROP COLUMN IF EXISTS roles"
    )
    op.execute(
        "ALTER TABLE IF EXISTS oltp.tutors DROP COLUMN IF EXISTS bumped_until"
    )
