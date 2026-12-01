"""Таблица chat_message_attachments и kind='chat' в media_assets для вложений мини-мессенджера."""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "20261124_0013"
down_revision = "20261124_0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for stmt in (
            "ALTER TABLE IF EXISTS oltp.media_assets DROP CONSTRAINT IF EXISTS media_assets_kind_check",
            "ALTER TABLE IF EXISTS oltp.media_assets ADD CONSTRAINT media_assets_kind_check CHECK (kind IN ('avatar', 'diploma', 'feedback', 'chat'))",
            """
            CREATE TABLE IF NOT EXISTS oltp.chat_message_attachments (
                id TEXT PRIMARY KEY,
                message_id TEXT NOT NULL REFERENCES oltp.chat_messages(id) ON DELETE CASCADE,
                asset_id TEXT NOT NULL REFERENCES oltp.media_assets(id) ON DELETE CASCADE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_oltp_chat_msg_attachments_message ON oltp.chat_message_attachments(message_id)",
        ):
            op.execute(sa.text(stmt))


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for stmt in (
            "DROP TABLE IF EXISTS oltp.chat_message_attachments CASCADE",
            "DELETE FROM oltp.media_assets WHERE kind = 'chat'",
            "ALTER TABLE IF EXISTS oltp.media_assets DROP CONSTRAINT IF EXISTS media_assets_kind_check",
            "ALTER TABLE IF EXISTS oltp.media_assets ADD CONSTRAINT media_assets_kind_check CHECK (kind IN ('avatar', 'diploma', 'feedback'))",
        ):
            op.execute(sa.text(stmt))
