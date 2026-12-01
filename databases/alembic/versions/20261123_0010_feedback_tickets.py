"""Таблицы feedback_tickets и feedback_attachments + kind='feedback' в media_assets."""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "20261123_0010"
down_revision = "20261123_0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for stmt in (
            "ALTER TABLE IF EXISTS oltp.media_assets DROP CONSTRAINT IF EXISTS media_assets_kind_check",
            "ALTER TABLE IF EXISTS oltp.media_assets ADD CONSTRAINT media_assets_kind_check CHECK (kind IN ('avatar', 'diploma', 'feedback'))",
            "ALTER TABLE IF EXISTS outbox.kafka_outbox DROP CONSTRAINT IF EXISTS kafka_outbox_topic_check",
            """
            ALTER TABLE IF EXISTS outbox.kafka_outbox ADD CONSTRAINT kafka_outbox_topic_check CHECK (topic IN (
                'vektor.user.clickstream.v1',
                'vektor.market.bids.v1',
                'vektor.payments.ledger.v1',
                'vektor.study.attempts.v1',
                'vektor.tutors.raw.v1',
                'vektor.support.raw.v1'
            ))
            """,
            """
            CREATE TABLE IF NOT EXISTS oltp.feedback_tickets (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL CHECK (kind IN ('bug', 'cooperation')),
                user_id BIGINT REFERENCES oltp.users(id) ON DELETE SET NULL,
                author_name TEXT NOT NULL DEFAULT '',
                contact TEXT NOT NULL DEFAULT '',
                subject TEXT NOT NULL DEFAULT '',
                message TEXT NOT NULL,
                page_url TEXT NOT NULL DEFAULT '',
                context_json JSONB NOT NULL DEFAULT '{}'::jsonb,
                status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'in_progress', 'resolved', 'closed')),
                review_note TEXT NOT NULL DEFAULT '',
                reviewed_by TEXT NOT NULL DEFAULT '',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                reviewed_at TIMESTAMPTZ
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_oltp_feedback_tickets_status_created ON oltp.feedback_tickets(status, created_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_oltp_feedback_tickets_kind_created ON oltp.feedback_tickets(kind, created_at DESC)",
            """
            CREATE TABLE IF NOT EXISTS oltp.feedback_attachments (
                id TEXT PRIMARY KEY,
                ticket_id TEXT NOT NULL REFERENCES oltp.feedback_tickets(id) ON DELETE CASCADE,
                asset_id TEXT NOT NULL REFERENCES oltp.media_assets(id) ON DELETE CASCADE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_oltp_feedback_attachments_ticket ON oltp.feedback_attachments(ticket_id)",
        ):
            op.execute(sa.text(stmt))


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for stmt in (
            "DROP TABLE IF EXISTS oltp.feedback_attachments CASCADE",
            "DROP TABLE IF EXISTS oltp.feedback_tickets CASCADE",
            "DELETE FROM oltp.media_assets WHERE kind = 'feedback'",
            "ALTER TABLE IF EXISTS oltp.media_assets DROP CONSTRAINT IF EXISTS media_assets_kind_check",
            "ALTER TABLE IF EXISTS oltp.media_assets ADD CONSTRAINT media_assets_kind_check CHECK (kind IN ('avatar', 'diploma'))",
            "ALTER TABLE IF EXISTS outbox.kafka_outbox DROP CONSTRAINT IF EXISTS kafka_outbox_topic_check",
            """
            ALTER TABLE IF EXISTS outbox.kafka_outbox ADD CONSTRAINT kafka_outbox_topic_check CHECK (topic IN (
                'vektor.user.clickstream.v1',
                'vektor.market.bids.v1',
                'vektor.payments.ledger.v1',
                'vektor.study.attempts.v1',
                'vektor.tutors.raw.v1'
            ))
            """,
        ):
            op.execute(sa.text(stmt))
