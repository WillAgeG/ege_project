"""Роль ai-user в oltp.users и таблицы двусторонней техподдержки support_threads / support_messages."""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "20261201_0018"
down_revision = "20261201_0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(sa.text("ALTER TABLE oltp.users DROP CONSTRAINT IF EXISTS users_role_check"))
        op.execute(
            sa.text(
                "ALTER TABLE oltp.users ADD CONSTRAINT users_role_check "
                "CHECK (role IN ('student', 'tutor', 'ai-user', 'admin'))"
            )
        )
        op.execute(
            sa.text(
                """
                CREATE TABLE IF NOT EXISTS oltp.support_threads (
                    thread_id TEXT PRIMARY KEY,
                    code TEXT NOT NULL UNIQUE,
                    user_id BIGINT REFERENCES oltp.users(id) ON DELETE SET NULL,
                    user_name TEXT NOT NULL DEFAULT '',
                    user_role TEXT NOT NULL DEFAULT 'student',
                    contact TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'in_progress', 'resolved', 'closed')),
                    unread_for_admin INTEGER NOT NULL DEFAULT 0,
                    unread_for_user INTEGER NOT NULL DEFAULT 0,
                    last_message TEXT NOT NULL DEFAULT '',
                    last_sender_role TEXT NOT NULL DEFAULT 'user',
                    last_message_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
        )
        op.execute(
            sa.text(
                "CREATE INDEX IF NOT EXISTS idx_oltp_support_threads_last_msg "
                "ON oltp.support_threads(last_message_at DESC, thread_id DESC)"
            )
        )
        op.execute(
            sa.text(
                "CREATE INDEX IF NOT EXISTS idx_oltp_support_threads_user "
                "ON oltp.support_threads(user_id)"
            )
        )
        op.execute(
            sa.text(
                """
                CREATE TABLE IF NOT EXISTS oltp.support_messages (
                    id TEXT PRIMARY KEY,
                    thread_id TEXT NOT NULL REFERENCES oltp.support_threads(thread_id) ON DELETE CASCADE,
                    sender_user_id BIGINT REFERENCES oltp.users(id) ON DELETE SET NULL,
                    sender_role TEXT NOT NULL CHECK (sender_role IN ('user', 'admin', 'system')),
                    sender_name TEXT NOT NULL DEFAULT '',
                    body TEXT NOT NULL DEFAULT '',
                    feedback_ticket_id TEXT,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
        )
        op.execute(
            sa.text(
                "CREATE INDEX IF NOT EXISTS idx_oltp_support_messages_thread_created "
                "ON oltp.support_messages(thread_id, created_at ASC, id ASC)"
            )
        )
        op.execute(
            sa.text(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_oltp_support_messages_feedback_ticket "
                "ON oltp.support_messages(feedback_ticket_id) WHERE feedback_ticket_id IS NOT NULL"
            )
        )
        op.execute(
            sa.text(
                """
                CREATE TABLE IF NOT EXISTS oltp.support_message_attachments (
                    id TEXT PRIMARY KEY,
                    message_id TEXT NOT NULL REFERENCES oltp.support_messages(id) ON DELETE CASCADE,
                    asset_id TEXT NOT NULL REFERENCES oltp.media_assets(id) ON DELETE CASCADE,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
        )
        op.execute(
            sa.text(
                "CREATE INDEX IF NOT EXISTS idx_oltp_support_msg_attachments_message "
                "ON oltp.support_message_attachments(message_id)"
            )
        )
    else:
        op.execute(
            sa.text(
                """
                CREATE TABLE IF NOT EXISTS support_threads (
                    thread_id TEXT PRIMARY KEY,
                    code TEXT NOT NULL UNIQUE,
                    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                    user_name TEXT NOT NULL DEFAULT '',
                    user_role TEXT NOT NULL DEFAULT 'student',
                    contact TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'in_progress', 'resolved', 'closed')),
                    unread_for_admin INTEGER NOT NULL DEFAULT 0,
                    unread_for_user INTEGER NOT NULL DEFAULT 0,
                    last_message TEXT NOT NULL DEFAULT '',
                    last_sender_role TEXT NOT NULL DEFAULT 'user',
                    last_message_at TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
        )
        op.execute(
            sa.text(
                "CREATE INDEX IF NOT EXISTS idx_support_threads_last_msg "
                "ON support_threads(last_message_at DESC, thread_id DESC)"
            )
        )
        op.execute(
            sa.text(
                "CREATE INDEX IF NOT EXISTS idx_support_threads_user "
                "ON support_threads(user_id)"
            )
        )
        op.execute(
            sa.text(
                """
                CREATE TABLE IF NOT EXISTS support_messages (
                    id TEXT PRIMARY KEY,
                    thread_id TEXT NOT NULL REFERENCES support_threads(thread_id) ON DELETE CASCADE,
                    sender_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                    sender_role TEXT NOT NULL CHECK (sender_role IN ('user', 'admin', 'system')),
                    sender_name TEXT NOT NULL DEFAULT '',
                    body TEXT NOT NULL DEFAULT '',
                    feedback_ticket_id TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
        )
        op.execute(
            sa.text(
                "CREATE INDEX IF NOT EXISTS idx_support_messages_thread_created "
                "ON support_messages(thread_id, created_at ASC, id ASC)"
            )
        )
        op.execute(
            sa.text(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_support_messages_feedback_ticket "
                "ON support_messages(feedback_ticket_id) WHERE feedback_ticket_id IS NOT NULL"
            )
        )
        op.execute(
            sa.text(
                """
                CREATE TABLE IF NOT EXISTS support_message_attachments (
                    id TEXT PRIMARY KEY,
                    message_id TEXT NOT NULL REFERENCES support_messages(id) ON DELETE CASCADE,
                    asset_id TEXT NOT NULL REFERENCES media_assets(id) ON DELETE CASCADE,
                    created_at TEXT NOT NULL
                )
                """
            )
        )
        op.execute(
            sa.text(
                "CREATE INDEX IF NOT EXISTS idx_support_msg_attachments_message "
                "ON support_message_attachments(message_id)"
            )
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(sa.text("DROP TABLE IF EXISTS oltp.support_message_attachments CASCADE"))
        op.execute(sa.text("DROP TABLE IF EXISTS oltp.support_messages CASCADE"))
        op.execute(sa.text("DROP TABLE IF EXISTS oltp.support_threads CASCADE"))
        ai_cnt = bind.execute(
            sa.text("SELECT COUNT(*) FROM oltp.users WHERE role = 'ai-user'")
        ).scalar() or 0
        if int(ai_cnt) == 0:
            op.execute(sa.text("ALTER TABLE oltp.users DROP CONSTRAINT IF EXISTS users_role_check"))
            op.execute(
                sa.text(
                    "ALTER TABLE oltp.users ADD CONSTRAINT users_role_check "
                    "CHECK (role IN ('student', 'tutor', 'admin'))"
                )
            )
    else:
        op.execute(sa.text("DROP TABLE IF EXISTS support_message_attachments"))
        op.execute(sa.text("DROP TABLE IF EXISTS support_messages"))
        op.execute(sa.text("DROP TABLE IF EXISTS support_threads"))
