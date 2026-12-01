"""Таблица чёрного списка пользователей user_blacklist / oltp.user_blacklist."""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "20261201_0019"
down_revision = "20261201_0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            sa.text(
                """
                CREATE TABLE IF NOT EXISTS oltp.user_blacklist (
                    id TEXT PRIMARY KEY,
                    user_id BIGINT REFERENCES oltp.users(id) ON DELETE SET NULL,
                    phone_digits TEXT NOT NULL DEFAULT '',
                    display_name TEXT NOT NULL DEFAULT '',
                    reason TEXT NOT NULL DEFAULT '',
                    added_by TEXT NOT NULL DEFAULT 'admin',
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
        )
        op.execute(
            sa.text(
                "CREATE INDEX IF NOT EXISTS idx_oltp_user_blacklist_created "
                "ON oltp.user_blacklist(created_at DESC, id DESC)"
            )
        )
        op.execute(
            sa.text(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_oltp_user_blacklist_phone "
                "ON oltp.user_blacklist(phone_digits) WHERE phone_digits <> ''"
            )
        )
        op.execute(
            sa.text(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_oltp_user_blacklist_user "
                "ON oltp.user_blacklist(user_id) WHERE user_id IS NOT NULL"
            )
        )
    else:
        op.execute(
            sa.text(
                """
                CREATE TABLE IF NOT EXISTS user_blacklist (
                    id TEXT PRIMARY KEY,
                    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                    phone_digits TEXT NOT NULL DEFAULT '',
                    display_name TEXT NOT NULL DEFAULT '',
                    reason TEXT NOT NULL DEFAULT '',
                    added_by TEXT NOT NULL DEFAULT 'admin',
                    created_at TEXT NOT NULL
                )
                """
            )
        )
        op.execute(
            sa.text(
                "CREATE INDEX IF NOT EXISTS idx_user_blacklist_created "
                "ON user_blacklist(created_at DESC, id DESC)"
            )
        )
        op.execute(
            sa.text(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_user_blacklist_phone "
                "ON user_blacklist(phone_digits) WHERE phone_digits <> ''"
            )
        )
        op.execute(
            sa.text(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_user_blacklist_user "
                "ON user_blacklist(user_id) WHERE user_id IS NOT NULL"
            )
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(sa.text("DROP TABLE IF EXISTS oltp.user_blacklist CASCADE"))
    else:
        op.execute(sa.text("DROP TABLE IF EXISTS user_blacklist"))
