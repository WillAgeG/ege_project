"""Синхронизация CHECK-ограничений/дефолтов, FK-индексов, BIGINT-типов и очистка устаревших объектов."""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "20261202_0022"
down_revision = "20261202_0021"
branch_labels = None
depends_on = None

_PG_FK_INDEXES: tuple[tuple[str, str], ...] = (
    (
        "idx_oltp_tutors_user",
        "CREATE INDEX IF NOT EXISTS idx_oltp_tutors_user ON oltp.tutors(user_id)",
    ),
    (
        "idx_oltp_escrow_holds_tutor",
        "CREATE INDEX IF NOT EXISTS idx_oltp_escrow_holds_tutor ON oltp.escrow_holds(tutor_id)",
    ),
    (
        "idx_oltp_escrow_holds_student",
        "CREATE INDEX IF NOT EXISTS idx_oltp_escrow_holds_student ON oltp.escrow_holds(student_user_id)",
    ),
    (
        "idx_oltp_payout_requests_tutor",
        "CREATE INDEX IF NOT EXISTS idx_oltp_payout_requests_tutor ON oltp.payout_requests(tutor_id)",
    ),
    (
        "idx_oltp_student_leads_student",
        "CREATE INDEX IF NOT EXISTS idx_oltp_student_leads_student ON oltp.student_leads(student_user_id)",
    ),
    (
        "idx_oltp_tutor_reviews_student",
        "CREATE INDEX IF NOT EXISTS idx_oltp_tutor_reviews_student ON oltp.tutor_reviews(student_user_id)",
    ),
    (
        "idx_oltp_tutor_reviews_tutor",
        "CREATE INDEX IF NOT EXISTS idx_oltp_tutor_reviews_tutor ON oltp.tutor_reviews(tutor_id, created_at DESC)",
    ),
    (
        "idx_oltp_lesson_disputes_student",
        "CREATE INDEX IF NOT EXISTS idx_oltp_lesson_disputes_student ON oltp.lesson_disputes(student_user_id)",
    ),
    (
        "idx_oltp_calendar_sync_tokens_user",
        "CREATE INDEX IF NOT EXISTS idx_oltp_calendar_sync_tokens_user ON oltp.calendar_sync_tokens(user_id)",
    ),
    (
        "idx_oltp_tutor_applications_user",
        "CREATE INDEX IF NOT EXISTS idx_oltp_tutor_applications_user ON oltp.tutor_applications(user_id)",
    ),
    (
        "idx_oltp_feedback_tickets_user",
        "CREATE INDEX IF NOT EXISTS idx_oltp_feedback_tickets_user ON oltp.feedback_tickets(user_id)",
    ),
    (
        "idx_oltp_feedback_attachments_asset",
        "CREATE INDEX IF NOT EXISTS idx_oltp_feedback_attachments_asset ON oltp.feedback_attachments(asset_id)",
    ),
    (
        "idx_oltp_chat_messages_sender",
        "CREATE INDEX IF NOT EXISTS idx_oltp_chat_messages_sender ON oltp.chat_messages(sender_user_id)",
    ),
    (
        "idx_oltp_chat_msg_attachments_asset",
        "CREATE INDEX IF NOT EXISTS idx_oltp_chat_msg_attachments_asset ON oltp.chat_message_attachments(asset_id)",
    ),
    (
        "idx_oltp_support_messages_sender",
        "CREATE INDEX IF NOT EXISTS idx_oltp_support_messages_sender ON oltp.support_messages(sender_user_id)",
    ),
    (
        "idx_oltp_support_msg_attachments_asset",
        "CREATE INDEX IF NOT EXISTS idx_oltp_support_msg_attachments_asset ON oltp.support_message_attachments(asset_id)",
    ),
    (
        "idx_oltp_telegram_link_tokens_user",
        "CREATE INDEX IF NOT EXISTS idx_oltp_telegram_link_tokens_user ON oltp.telegram_link_tokens(user_id)",
    ),
    (
        "idx_oltp_tutor_verifications_asset",
        "CREATE INDEX IF NOT EXISTS idx_oltp_tutor_verifications_asset ON oltp.tutor_verifications(asset_id)",
    ),
)


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    for stmt in (
        "ALTER TABLE IF EXISTS outbox.kafka_outbox DROP CONSTRAINT IF EXISTS kafka_outbox_topic_check",
        """
        ALTER TABLE outbox.kafka_outbox ADD CONSTRAINT kafka_outbox_topic_check CHECK (topic IN (
            'vektor.user.clickstream.v1',
            'vektor.market.bids.v1',
            'vektor.payments.ledger.v1',
            'vektor.study.attempts.v1',
            'vektor.tutors.raw.v1',
            'vektor.support.raw.v1'
        ))
        """,
        "ALTER TABLE IF EXISTS oltp.tutor_slots DROP CONSTRAINT IF EXISTS tutor_slots_hour_slot_check",
        """
        ALTER TABLE oltp.tutor_slots ADD CONSTRAINT tutor_slots_hour_slot_check
        CHECK (hour_slot IN ('10:00','11:00','12:00','13:00','14:00','15:00','16:00','17:00','18:00','19:00','20:00','21:00','22:00','23:00'))
        """,
        "ALTER TABLE IF EXISTS oltp.lesson_requests DROP CONSTRAINT IF EXISTS lesson_requests_hour_slot_check",
        """
        ALTER TABLE oltp.lesson_requests ADD CONSTRAINT lesson_requests_hour_slot_check
        CHECK (hour_slot IN ('10:00','11:00','12:00','13:00','14:00','15:00','16:00','17:00','18:00','19:00','20:00','21:00','22:00','23:00'))
        """,
        "ALTER TABLE IF EXISTS oltp.lesson_requests DROP CONSTRAINT IF EXISTS lesson_requests_offer_price_rub_check",
        "ALTER TABLE oltp.lesson_requests ADD CONSTRAINT lesson_requests_offer_price_rub_check CHECK (offer_price_rub >= 0)",
        "ALTER TABLE IF EXISTS oltp.lesson_requests DROP CONSTRAINT IF EXISTS lesson_requests_final_price_rub_check",
        "ALTER TABLE oltp.lesson_requests ADD CONSTRAINT lesson_requests_final_price_rub_check CHECK (final_price_rub IS NULL OR final_price_rub >= 0)",
        "ALTER TABLE IF EXISTS oltp.lesson_requests DROP CONSTRAINT IF EXISTS lesson_requests_city_check",
        "ALTER TABLE oltp.lesson_requests ADD CONSTRAINT lesson_requests_city_check CHECK (length(trim(city)) > 0)",
        """
        UPDATE oltp.users
        SET roles = ARRAY(
            SELECT DISTINCT r
            FROM unnest(COALESCE(roles, ARRAY[]::text[]) || ARRAY[role]::text[]) AS r
            WHERE r IN ('student', 'tutor', 'ai-user', 'admin')
        )
        WHERE roles IS NULL
           OR cardinality(roles) = 0
           OR NOT (role = ANY(roles))
           OR NOT (roles <@ ARRAY['student', 'tutor', 'ai-user', 'admin']::text[])
        """,
        """
        UPDATE oltp.users u
        SET verified = TRUE
        WHERE u.verified = FALSE
          AND EXISTS (SELECT 1 FROM oltp.tutors t WHERE t.user_id = u.id AND t.verified = TRUE)
        """,
        "ALTER TABLE IF EXISTS oltp.users DROP CONSTRAINT IF EXISTS users_roles_check",
        """
        ALTER TABLE oltp.users ADD CONSTRAINT users_roles_check CHECK (
            cardinality(roles) >= 1
            AND role = ANY(roles)
            AND roles <@ ARRAY['student', 'tutor', 'ai-user', 'admin']::text[]
        )
        """,
        "ALTER TABLE IF EXISTS oltp.calendar_sync_tokens ALTER COLUMN tutor_name SET DEFAULT 'Преподаватель Вектор'",
    ):
        op.execute(sa.text(stmt))

    for _idx_name, stmt in _PG_FK_INDEXES:
        op.execute(sa.text(stmt))

    op.execute(
        sa.text(
            """
            DO $$
            BEGIN
                IF to_regclass('teacher_agent.ta_model_weights') IS NOT NULL THEN
                    DROP TABLE teacher_agent.ta_model_weights;
                END IF;
                IF EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema = 'teacher_agent'
                      AND table_name = 'ta_phone_subscriptions'
                      AND column_name = 'claimed_by_user_id'
                      AND data_type = 'integer'
                ) THEN
                    ALTER TABLE teacher_agent.ta_phone_subscriptions
                        ALTER COLUMN claimed_by_user_id TYPE BIGINT;
                END IF;
                IF EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema = 'teacher_agent'
                      AND table_name = 'ta_remote_connections'
                      AND column_name = 'expires_at'
                      AND data_type = 'integer'
                ) THEN
                    ALTER TABLE teacher_agent.ta_remote_connections
                        ALTER COLUMN expires_at TYPE BIGINT;
                END IF;
                IF to_regclass('ctx_index.symbols') IS NOT NULL THEN
                    CREATE INDEX IF NOT EXISTS idx_symbols_file_id ON ctx_index.symbols(file_id);
                END IF;
            END $$;
            """
        )
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    for idx_name, _stmt in reversed(_PG_FK_INDEXES):
        op.execute(sa.text(f"DROP INDEX IF EXISTS oltp.{idx_name}"))

    op.execute(sa.text("ALTER TABLE IF EXISTS oltp.users DROP CONSTRAINT IF EXISTS users_roles_check"))
    op.execute(
        sa.text(
            "ALTER TABLE IF EXISTS oltp.calendar_sync_tokens ALTER COLUMN tutor_name SET DEFAULT 'Преподаватель Вектор ЕГЭ'"
        )
    )
