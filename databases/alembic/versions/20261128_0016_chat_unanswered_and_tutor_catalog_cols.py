"""Таблица chat_unanswered_notifications и каталожные колонки admin_tutors / oltp.tutors."""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "20261128_0016"
down_revision = "20261126_0015"
branch_labels = None
depends_on = None


_SQLITE_TUTOR_COLS: tuple[tuple[str, str], ...] = (
    ("is_published", "INTEGER NOT NULL DEFAULT 1"),
    ("custom_badges_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("min_fair_rub", "INTEGER NOT NULL DEFAULT 0"),
)


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for stmt in (
            "ALTER TABLE IF EXISTS oltp.tutors ADD COLUMN IF NOT EXISTS is_published BOOLEAN NOT NULL DEFAULT TRUE",
            "ALTER TABLE IF EXISTS oltp.tutors ADD COLUMN IF NOT EXISTS custom_badges_json JSONB NOT NULL DEFAULT '[]'::jsonb",
            "ALTER TABLE IF EXISTS oltp.tutors ADD COLUMN IF NOT EXISTS min_fair_rub INTEGER NOT NULL DEFAULT 0",
            """
            CREATE TABLE IF NOT EXISTS oltp.chat_unanswered_notifications (
                thread_id TEXT NOT NULL,
                anchor_message_id TEXT NOT NULL,
                recipient_role TEXT NOT NULL CHECK (recipient_role IN ('student', 'tutor')),
                latest_message_id TEXT NOT NULL DEFAULT '',
                channels TEXT NOT NULL DEFAULT '',
                sent_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                PRIMARY KEY (thread_id, anchor_message_id, recipient_role)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_oltp_chat_unanswered_notif_sent ON oltp.chat_unanswered_notifications(sent_at DESC)",
        ):
            op.execute(sa.text(stmt))
    else:
        existing_tables = set(sa.inspect(bind).get_table_names())
        if "admin_tutors" in existing_tables:
            cols = {str(r[1]) for r in bind.execute(sa.text("PRAGMA table_info(admin_tutors)")).fetchall()}
            for col_name, col_def in _SQLITE_TUTOR_COLS:
                if col_name not in cols:
                    op.execute(sa.text(f"ALTER TABLE admin_tutors ADD COLUMN {col_name} {col_def}"))
        op.execute(
            sa.text(
                """
                CREATE TABLE IF NOT EXISTS chat_unanswered_notifications (
                    thread_id TEXT NOT NULL,
                    anchor_message_id TEXT NOT NULL,
                    recipient_role TEXT NOT NULL CHECK (recipient_role IN ('student', 'tutor')),
                    latest_message_id TEXT NOT NULL DEFAULT '',
                    channels TEXT NOT NULL DEFAULT '',
                    sent_at TEXT NOT NULL,
                    PRIMARY KEY (thread_id, anchor_message_id, recipient_role)
                )
                """
            )
        )
        op.execute(
            sa.text(
                "CREATE INDEX IF NOT EXISTS idx_chat_unanswered_notif_sent "
                "ON chat_unanswered_notifications(sent_at DESC)"
            )
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for stmt in (
            "DROP INDEX IF EXISTS oltp.idx_oltp_chat_unanswered_notif_sent",
            "DROP TABLE IF EXISTS oltp.chat_unanswered_notifications",
            "ALTER TABLE IF EXISTS oltp.tutors DROP COLUMN IF EXISTS min_fair_rub",
            "ALTER TABLE IF EXISTS oltp.tutors DROP COLUMN IF EXISTS custom_badges_json",
            "ALTER TABLE IF EXISTS oltp.tutors DROP COLUMN IF EXISTS is_published",
        ):
            op.execute(sa.text(stmt))
    else:
        op.execute(sa.text("DROP INDEX IF EXISTS idx_chat_unanswered_notif_sent"))
        op.execute(sa.text("DROP TABLE IF EXISTS chat_unanswered_notifications"))
        existing_tables = set(sa.inspect(bind).get_table_names())
        if "admin_tutors" in existing_tables:
            cols = {str(r[1]) for r in bind.execute(sa.text("PRAGMA table_info(admin_tutors)")).fetchall()}
            for col_name, _col_def in reversed(_SQLITE_TUTOR_COLS):
                if col_name in cols:
                    op.execute(sa.text(f"ALTER TABLE admin_tutors DROP COLUMN {col_name}"))
