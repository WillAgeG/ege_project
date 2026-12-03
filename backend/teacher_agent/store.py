"""PostgreSQL 17 хранилище ИИ-помощника преподавателя вуза (Кейс №3)."""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import re
import secrets
import threading
from typing import Any, Iterator
import zlib

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from ..config import ROOT_DIR
from .artifact_storage import DEFAULT_ARTIFACTS_RETENTION_DAYS, compute_expires_at
from .store_artifacts import _StoreArtifactsMixin
from .store_automations import _StoreAutomationsMixin
from .store_courses import _StoreCoursesMixin
from .store_homework_usage import _StoreHomeworkUsageMixin
from .store_memory import _StoreMemoryMixin
from .store_notifications import _StoreNotificationsMixin
from .store_publishing import _StorePublishingMixin
from .store_sessions import _StoreSessionsMixin

_SCHEMA_NAME_RE = re.compile(r"^[a-z_][a-z0-9_]*$")
_SAFE_IDENT_RE = re.compile(r"^[a-z_][a-z0-9_]*$")


def _resolve_ta_pool_max_size(env_name: str, default: int) -> int:
    raw = os.environ.get(env_name, "").strip()
    if raw:
        try:
            return max(2, min(50, int(raw)))
        except ValueError:
            pass
    return max(2, min(50, int(default)))


class TeacherAgentStore(
    _StoreCoursesMixin,
    _StorePublishingMixin,
    _StoreArtifactsMixin,
    _StoreSessionsMixin,
    _StoreHomeworkUsageMixin,
    _StoreMemoryMixin,
    _StoreNotificationsMixin,
    _StoreAutomationsMixin,
):
    """PostgreSQL-хранилище курсов, расписания, материалов, черновиков, публикаций, чатов и трасс."""

    _ALLOWED_FLAG_COLS = frozenset({"is_conflict_doc", "is_injection_doc"})
    _VALID_WORK_STATUSES = frozenset({"active", "awaiting_approval", "completed", "archived"})
    _VALID_PERM_MODES = frozenset({"review", "default", "auto", "turbo"})
    _VALID_PROJECT_COLORS = frozenset({"blue", "green", "amber", "purple", "rose", "slate"})
    _VALID_SOURCE_MODES = frozenset({"courses", "remote", "computer"})
    _COURSE_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    _LEGACY_DB_CATEGORY_PATH = (
        "Педагогический институт / Бакалавриат / "
        "44.03.04 Профессиональное обучение (по отраслям). Информатика и вычислительная техника. ЗФО / 4 курс"
    )
    _LEGACY_DA_CATEGORY_PATH = "Институт математики и информатики / Бакалавриат / 09.03.04 Программная инженерия / 4 курс"
    DEFAULT_DB_CATEGORY_PATH = "Педагогический институт / Бакалавриат / 4 курс"
    DEFAULT_DA_CATEGORY_PATH = "Институт математики и информатики / Бакалавриат / 4 курс"

    def __init__(
        self,
        database_url: str,
        *,
        data_dir: Path | None = None,
        schema: str = "teacher_agent",
        min_size: int = 1,
        max_size: int | None = None,
    ) -> None:
        dsn = str(database_url or "").strip()
        if not dsn:
            raise RuntimeError("DATABASE_URL is required for TeacherAgentStore (PostgreSQL only)")
        clean_schema = str(schema or "teacher_agent").strip()
        if not _SCHEMA_NAME_RE.match(clean_schema):
            raise ValueError(f"Недопустимое имя схемы PostgreSQL: {schema}")

        self.database_url = dsn
        self.schema = clean_schema
        self._schema_lock_key = 8240002 + (zlib.crc32(clean_schema.encode("utf-8")) & 0x7FFFFFFF)
        self.data_dir = Path(data_dir) if data_dir is not None else (ROOT_DIR / ".local_data")
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._local = threading.local()
        self._code_registry: set[str] = set()

        with psycopg.connect(dsn, connect_timeout=10) as bootstrap_conn:
            with bootstrap_conn.transaction():
                bootstrap_conn.execute("SELECT pg_advisory_xact_lock(%s)", (self._schema_lock_key,))
                bootstrap_conn.execute(f"CREATE SCHEMA IF NOT EXISTS {clean_schema}")

        eff_max_size = (
            max(2, min(50, int(max_size)))
            if max_size is not None
            else _resolve_ta_pool_max_size("TA_DB_POOL_MAX_SIZE", 8)
        )
        eff_min_size = max(1, min(int(min_size), eff_max_size))
        self._pool = ConnectionPool(
            conninfo=dsn,
            min_size=eff_min_size,
            max_size=eff_max_size,
            max_idle=180.0,
            max_lifetime=1800.0,
            timeout=20.0,
            reconnect_timeout=30.0,
            check=ConnectionPool.check_connection,
            kwargs={
                "row_factory": dict_row,
                "options": f"-c search_path={clean_schema},public",
                "connect_timeout": 10,
                "keepalives": 1,
                "keepalives_idle": 30,
                "keepalives_interval": 10,
                "keepalives_count": 3,
            },
            open=True,
        )
        self._init_schema()

    @contextmanager
    def connection(self) -> Iterator[psycopg.Connection[Any]]:
        """Реентерабельно выдаёт подключение из пула для текущего потока."""
        active = getattr(self._local, "conn", None)
        if active is not None:
            yield active
            return
        with self._pool.connection() as conn:
            self._local.conn = conn
            try:
                yield conn
            finally:
                self._local.conn = None

    @contextmanager
    def transaction(self) -> Iterator[psycopg.Connection[Any]]:
        """Открывает транзакцию (или вложенный SAVEPOINT) в рамках потокового подключения."""
        with self.connection() as conn:
            with conn.transaction():
                yield conn

    def close(self) -> None:
        self._pool.close()

    def _init_schema(self) -> None:
        ddl_statements = (
            f"CREATE SCHEMA IF NOT EXISTS {self.schema}",
            """
            CREATE TABLE IF NOT EXISTS ta_courses (
                id TEXT PRIMARY KEY,
                code TEXT NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                subject TEXT NOT NULL DEFAULT '',
                category_path TEXT NOT NULL DEFAULT '',
                invite_code TEXT NOT NULL DEFAULT '',
                is_published INTEGER NOT NULL DEFAULT 1,
                groups_json TEXT NOT NULL DEFAULT '[]',
                owner_id TEXT NOT NULL DEFAULT 'demo-teacher',
                template_steps_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_schedule (
                id TEXT PRIMARY KEY,
                course_id TEXT NOT NULL REFERENCES ta_courses(id) ON DELETE CASCADE,
                group_name TEXT NOT NULL,
                date_iso TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                duration_min INTEGER NOT NULL DEFAULT 90,
                kind TEXT NOT NULL DEFAULT 'практика',
                topic TEXT NOT NULL,
                room TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'scheduled',
                status_note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_materials (
                id TEXT PRIMARY KEY,
                course_id TEXT NOT NULL REFERENCES ta_courses(id) ON DELETE CASCADE,
                doc_id TEXT NOT NULL,
                doc_title TEXT NOT NULL,
                section TEXT NOT NULL,
                title TEXT NOT NULL,
                content_md TEXT NOT NULL,
                deliverable_format TEXT NOT NULL DEFAULT '',
                deadline TEXT,
                rubric_json TEXT NOT NULL DEFAULT '[]',
                is_conflict_doc INTEGER NOT NULL DEFAULT 0,
                is_injection_doc INTEGER NOT NULL DEFAULT 0,
                priority INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_drafts (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                course_id TEXT NOT NULL REFERENCES ta_courses(id) ON DELETE CASCADE,
                group_name TEXT NOT NULL,
                title TEXT NOT NULL,
                content_md TEXT NOT NULL,
                plan_json TEXT NOT NULL DEFAULT '[]',
                criteria_json TEXT NOT NULL DEFAULT '[]',
                proposals_json TEXT NOT NULL DEFAULT '[]',
                sources_json TEXT NOT NULL DEFAULT '[]',
                deadline TEXT,
                version INTEGER NOT NULL DEFAULT 1,
                content_hash TEXT NOT NULL,
                preview_token TEXT,
                preview_version INTEGER,
                status TEXT NOT NULL DEFAULT 'draft',
                owner_id TEXT NOT NULL DEFAULT 'demo-teacher',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_publications (
                id TEXT PRIMARY KEY,
                draft_id TEXT NOT NULL,
                draft_version INTEGER NOT NULL,
                idempotency_key TEXT NOT NULL UNIQUE,
                kind TEXT NOT NULL,
                course_id TEXT NOT NULL REFERENCES ta_courses(id) ON DELETE CASCADE,
                group_name TEXT NOT NULL,
                title TEXT NOT NULL,
                content_md TEXT NOT NULL,
                deadline TEXT,
                status TEXT NOT NULL DEFAULT 'published',
                owner_id TEXT NOT NULL DEFAULT 'demo-teacher',
                published_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_presentations (
                id TEXT PRIMARY KEY,
                draft_id TEXT,
                owner_id TEXT NOT NULL DEFAULT '',
                course_id TEXT NOT NULL DEFAULT '',
                group_name TEXT NOT NULL,
                topic TEXT NOT NULL,
                filename TEXT NOT NULL,
                file_path TEXT NOT NULL,
                size_bytes BIGINT NOT NULL DEFAULT 0,
                s3_bucket TEXT NOT NULL DEFAULT '',
                s3_key TEXT NOT NULL DEFAULT '',
                storage_driver TEXT NOT NULL DEFAULT 'local',
                slides_json TEXT NOT NULL DEFAULT '[]',
                sources_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL DEFAULT '',
                expired_at TEXT NOT NULL DEFAULT ''
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_pdf_documents (
                id TEXT PRIMARY KEY,
                owner_id TEXT NOT NULL DEFAULT 'demo-teacher',
                course_id TEXT,
                title TEXT NOT NULL,
                subtitle TEXT NOT NULL DEFAULT '',
                filename TEXT NOT NULL,
                file_path TEXT NOT NULL,
                page_count INTEGER NOT NULL DEFAULT 1,
                size_bytes INTEGER NOT NULL DEFAULT 0,
                s3_bucket TEXT NOT NULL DEFAULT '',
                s3_key TEXT NOT NULL DEFAULT '',
                storage_driver TEXT NOT NULL DEFAULT 'local',
                sources_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL DEFAULT '',
                expired_at TEXT NOT NULL DEFAULT ''
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_ta_pdf_docs_owner ON ta_pdf_documents(owner_id, created_at DESC)",
            """
            CREATE TABLE IF NOT EXISTS ta_publish_previews (
                preview_key TEXT PRIMARY KEY,
                owner_id TEXT NOT NULL,
                session_id TEXT NOT NULL,
                version INTEGER NOT NULL DEFAULT 1,
                active_token TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'previewed',
                title TEXT NOT NULL DEFAULT '',
                content_md TEXT NOT NULL DEFAULT '',
                deadline TEXT NOT NULL DEFAULT '',
                published_result_json TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_generated_files (
                id TEXT PRIMARY KEY,
                owner_id TEXT NOT NULL DEFAULT 'demo-teacher',
                session_id TEXT,
                title TEXT NOT NULL,
                filename TEXT NOT NULL,
                ext TEXT NOT NULL DEFAULT '',
                mime_type TEXT NOT NULL DEFAULT 'application/octet-stream',
                file_path TEXT NOT NULL,
                size_bytes INTEGER NOT NULL DEFAULT 0,
                s3_bucket TEXT NOT NULL DEFAULT '',
                s3_key TEXT NOT NULL DEFAULT '',
                storage_driver TEXT NOT NULL DEFAULT 'local',
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL DEFAULT '',
                expired_at TEXT NOT NULL DEFAULT ''
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_ta_gen_files_owner ON ta_generated_files(owner_id, created_at DESC)",
            """
            CREATE TABLE IF NOT EXISTS ta_group_messages (
                id TEXT PRIMARY KEY,
                course_id TEXT NOT NULL REFERENCES ta_courses(id) ON DELETE CASCADE,
                group_name TEXT NOT NULL,
                sender_role TEXT NOT NULL,
                sender_name TEXT NOT NULL,
                body TEXT NOT NULL,
                publication_id TEXT,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_stand_state (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_trace_logs (
                id TEXT PRIMARY KEY,
                owner_id TEXT NOT NULL DEFAULT 'demo-teacher',
                request_id TEXT NOT NULL,
                trace_id TEXT NOT NULL,
                tool_name TEXT NOT NULL,
                status TEXT NOT NULL,
                duration_ms INTEGER NOT NULL DEFAULT 0,
                source_refs_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_chat_sessions (
                id TEXT PRIMARY KEY,
                seq_id BIGSERIAL,
                owner_id TEXT NOT NULL DEFAULT 'demo-teacher',
                title TEXT NOT NULL DEFAULT 'Новый чат',
                model TEXT NOT NULL DEFAULT 'gigachat3',
                course_id TEXT,
                is_pinned INTEGER NOT NULL DEFAULT 0,
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_chat_messages (
                id TEXT PRIMARY KEY,
                seq_id BIGSERIAL,
                session_id TEXT NOT NULL REFERENCES ta_chat_sessions(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                model_label TEXT NOT NULL DEFAULT '',
                meta_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_work_projects (
                id TEXT PRIMARY KEY,
                seq_id BIGSERIAL,
                owner_id TEXT NOT NULL DEFAULT 'demo-teacher',
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                instructions TEXT NOT NULL DEFAULT '',
                course_id TEXT,
                color TEXT NOT NULL DEFAULT 'blue',
                source_mode TEXT NOT NULL DEFAULT 'courses',
                files_json TEXT NOT NULL DEFAULT '[]',
                remote_config_json TEXT NOT NULL DEFAULT '{}',
                is_pinned INTEGER NOT NULL DEFAULT 0,
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_remote_connections (
                owner_id TEXT NOT NULL,
                provider TEXT NOT NULL CHECK (provider IN ('gdrive', 'github')),
                account_label TEXT NOT NULL DEFAULT '',
                account_email TEXT NOT NULL DEFAULT '',
                access_token TEXT NOT NULL DEFAULT '',
                refresh_token TEXT NOT NULL DEFAULT '',
                scope TEXT NOT NULL DEFAULT '',
                expires_at BIGINT NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (owner_id, provider)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_work_sessions (
                id TEXT PRIMARY KEY,
                seq_id BIGSERIAL,
                owner_id TEXT NOT NULL DEFAULT 'demo-teacher',
                title TEXT NOT NULL DEFAULT 'Новая задача',
                status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'awaiting_approval', 'completed', 'archived')),
                perm_mode TEXT NOT NULL DEFAULT 'turbo' CHECK (perm_mode IN ('review', 'default', 'auto', 'turbo')),
                model TEXT NOT NULL DEFAULT 'gigachat3',
                course_id TEXT,
                active_draft_id TEXT,
                project_id TEXT REFERENCES ta_work_projects(id) ON DELETE SET NULL,
                is_pinned INTEGER NOT NULL DEFAULT 0,
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_work_messages (
                id TEXT PRIMARY KEY,
                seq_id BIGSERIAL,
                session_id TEXT NOT NULL REFERENCES ta_work_sessions(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                model_label TEXT NOT NULL DEFAULT '',
                tools_json TEXT NOT NULL DEFAULT '[]',
                sources_json TEXT NOT NULL DEFAULT '[]',
                meta_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_hw_submissions (
                id TEXT PRIMARY KEY,
                owner_id TEXT NOT NULL DEFAULT 'demo-teacher',
                course_id TEXT NOT NULL DEFAULT '',
                course_title TEXT NOT NULL DEFAULT '',
                subject TEXT NOT NULL DEFAULT '',
                lesson_id TEXT NOT NULL DEFAULT '',
                step_id TEXT NOT NULL DEFAULT '',
                assignment_title TEXT NOT NULL,
                assignment_prompt TEXT NOT NULL DEFAULT '',
                deliverable_format TEXT NOT NULL DEFAULT '',
                deadline TEXT,
                rubric_json TEXT NOT NULL DEFAULT '[]',
                max_score INTEGER NOT NULL DEFAULT 10,
                student_id TEXT NOT NULL DEFAULT '',
                student_name TEXT NOT NULL,
                group_name TEXT NOT NULL DEFAULT '',
                submission_text TEXT NOT NULL DEFAULT '',
                files_json TEXT NOT NULL DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'needs_revision', 'checked')),
                grade TEXT NOT NULL DEFAULT '',
                score INTEGER,
                teacher_comment TEXT NOT NULL DEFAULT '',
                criteria_scores_json TEXT NOT NULL DEFAULT '[]',
                ai_review_json TEXT,
                ai_model_id TEXT NOT NULL DEFAULT '',
                ai_model_label TEXT NOT NULL DEFAULT '',
                ai_checked_at TEXT,
                submitted_at TEXT NOT NULL,
                graded_at TEXT,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_usage_logs (
                id TEXT PRIMARY KEY,
                owner_id TEXT NOT NULL DEFAULT 'demo-teacher',
                session_id TEXT NOT NULL DEFAULT '',
                request_id TEXT NOT NULL DEFAULT '',
                agent_mode TEXT NOT NULL DEFAULT 'chat',
                provider TEXT NOT NULL DEFAULT '',
                model TEXT NOT NULL DEFAULT '',
                steps INTEGER NOT NULL DEFAULT 1,
                input_tokens INTEGER NOT NULL DEFAULT 0,
                cache_read_tokens INTEGER NOT NULL DEFAULT 0,
                cache_write_tokens INTEGER NOT NULL DEFAULT 0,
                output_tokens INTEGER NOT NULL DEFAULT 0,
                total_tokens INTEGER NOT NULL DEFAULT 0,
                cost_usd DOUBLE PRECISION NOT NULL DEFAULT 0.0,
                cost_rub DOUBLE PRECISION NOT NULL DEFAULT 0.0,
                duration_ms INTEGER NOT NULL DEFAULT 0,
                ttft_ms INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'ok',
                error_code TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_subscriptions (
                owner_id TEXT PRIMARY KEY,
                plan_id TEXT NOT NULL DEFAULT 'free',
                status TEXT NOT NULL DEFAULT 'active',
                provider TEXT NOT NULL DEFAULT 'free',
                price_rub INTEGER NOT NULL DEFAULT 0,
                started_at TEXT NOT NULL,
                expires_at TEXT,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_subscription_orders (
                order_id TEXT PRIMARY KEY,
                owner_id TEXT NOT NULL,
                plan_id TEXT NOT NULL,
                provider TEXT NOT NULL DEFAULT 'tbank',
                provider_payment_id TEXT,
                method TEXT NOT NULL DEFAULT 'sbp',
                amount_rub INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'pending',
                confirmation_url TEXT NOT NULL DEFAULT '',
                sbp_payload TEXT NOT NULL DEFAULT '',
                error_message TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                paid_at TEXT
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_subscription_reminders_sent (
                owner_id TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                kind TEXT NOT NULL CHECK (kind IN ('3d', '24h', 'expired')),
                channel TEXT NOT NULL DEFAULT 'telegram',
                chat_id TEXT NOT NULL DEFAULT '',
                plan_id TEXT NOT NULL DEFAULT '',
                sent_at TEXT NOT NULL,
                PRIMARY KEY (owner_id, expires_at, kind, channel)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_notification_rules (
                rule_id TEXT PRIMARY KEY,
                enabled INTEGER NOT NULL DEFAULT 1,
                lead_hours DOUBLE PRECISION NOT NULL DEFAULT 24.0,
                title_template TEXT NOT NULL DEFAULT '',
                body_template TEXT NOT NULL DEFAULT '',
                button_text TEXT NOT NULL DEFAULT '',
                button_url TEXT NOT NULL DEFAULT '',
                updated_by TEXT NOT NULL DEFAULT 'admin',
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_notification_campaigns (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL DEFAULT 'manual',
                channel TEXT NOT NULL DEFAULT 'telegram',
                audience TEXT NOT NULL DEFAULT 'self',
                title TEXT NOT NULL DEFAULT '',
                body TEXT NOT NULL DEFAULT '',
                button_text TEXT NOT NULL DEFAULT '',
                button_url TEXT NOT NULL DEFAULT '',
                recipients_total INTEGER NOT NULL DEFAULT 0,
                sent_count INTEGER NOT NULL DEFAULT 0,
                failed_count INTEGER NOT NULL DEFAULT 0,
                created_by TEXT NOT NULL DEFAULT 'admin',
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_ai_key_vault (
                id TEXT PRIMARY KEY,
                pool TEXT NOT NULL DEFAULT 'paid' CHECK (pool IN ('free', 'paid', 'decision')),
                label TEXT NOT NULL DEFAULT '',
                provider TEXT NOT NULL DEFAULT 'openai_compatible',
                base_url TEXT NOT NULL DEFAULT '',
                models_json TEXT NOT NULL DEFAULT '[]',
                key_hash TEXT NOT NULL,
                key_masked TEXT NOT NULL,
                key_encrypted TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'cooldown', 'trash')),
                trash_reason TEXT NOT NULL DEFAULT '',
                requests INTEGER NOT NULL DEFAULT 0,
                success_count INTEGER NOT NULL DEFAULT 0,
                error_count INTEGER NOT NULL DEFAULT 0,
                rate_limited_count INTEGER NOT NULL DEFAULT 0,
                consecutive_errors INTEGER NOT NULL DEFAULT 0,
                consecutive_429 INTEGER NOT NULL DEFAULT 0,
                cooldown_until DOUBLE PRECISION NOT NULL DEFAULT 0.0,
                last_error TEXT NOT NULL DEFAULT '',
                last_used_at TEXT,
                trashed_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_phone_subscriptions (
                phone_digits TEXT PRIMARY KEY,
                phone_display TEXT NOT NULL DEFAULT '',
                plan_id TEXT NOT NULL DEFAULT 'start',
                duration_days INTEGER NOT NULL DEFAULT 30,
                note TEXT NOT NULL DEFAULT '',
                added_by TEXT NOT NULL DEFAULT 'admin',
                status TEXT NOT NULL DEFAULT 'pending',
                claimed_by_user_id BIGINT,
                claimed_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_plan_limits (
                plan_id TEXT PRIMARY KEY,
                has_5h_limit INTEGER NOT NULL DEFAULT 1,
                limit_5h_tokens BIGINT NOT NULL DEFAULT 0,
                limit_7d_tokens BIGINT NOT NULL DEFAULT 0,
                limit_5h_rub DOUBLE PRECISION NOT NULL DEFAULT 0.0,
                limit_7d_rub DOUBLE PRECISION NOT NULL DEFAULT 0.0,
                base_weekly_norm_rub DOUBLE PRECISION,
                weekly_usage_pct DOUBLE PRECISION,
                window_5h_pct DOUBLE PRECISION,
                use_percent_mode INTEGER NOT NULL DEFAULT 0,
                cache_read_weight DOUBLE PRECISION NOT NULL DEFAULT 0.10,
                updated_by TEXT NOT NULL DEFAULT 'admin',
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_pricing_settings (
                id TEXT PRIMARY KEY,
                discount_pct DOUBLE PRECISION NOT NULL DEFAULT 0.0,
                usd_rub_rate DOUBLE PRECISION,
                rate_mode TEXT NOT NULL DEFAULT 'cbr',
                cbr_usd_rub_rate DOUBLE PRECISION,
                cbr_rate_date TEXT NOT NULL DEFAULT '',
                cbr_fetched_at TEXT NOT NULL DEFAULT '',
                updated_by TEXT NOT NULL DEFAULT 'admin',
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_user_quota_overrides (
                owner_id TEXT PRIMARY KEY,
                has_5h_limit INTEGER,
                limit_5h_rub DOUBLE PRECISION,
                limit_7d_rub DOUBLE PRECISION,
                quota_reset_at TEXT NOT NULL DEFAULT '',
                updated_by TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_model_prices (
                model_id TEXT PRIMARY KEY,
                input_rub DOUBLE PRECISION NOT NULL DEFAULT 0.0,
                cache_read_rub DOUBLE PRECISION NOT NULL DEFAULT 0.0,
                output_rub DOUBLE PRECISION NOT NULL DEFAULT 0.0,
                input_usd DOUBLE PRECISION,
                cache_read_usd DOUBLE PRECISION,
                output_usd DOUBLE PRECISION,
                price_currency TEXT NOT NULL DEFAULT 'rub',
                updated_by TEXT NOT NULL DEFAULT 'admin',
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_model_catalog (
                model_id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL DEFAULT '',
                api_model TEXT NOT NULL DEFAULT '',
                provider TEXT NOT NULL DEFAULT '',
                sub TEXT NOT NULL DEFAULT '',
                badge TEXT NOT NULL DEFAULT '',
                tone TEXT NOT NULL DEFAULT '',
                required_plan TEXT NOT NULL DEFAULT '',
                thinking_levels_json TEXT NOT NULL DEFAULT '',
                default_effort TEXT NOT NULL DEFAULT '',
                context_window INTEGER NOT NULL DEFAULT 0,
                base_url TEXT NOT NULL DEFAULT '',
                enabled INTEGER NOT NULL DEFAULT 1,
                recommended INTEGER,
                is_default INTEGER NOT NULL DEFAULT 0,
                sort_order INTEGER,
                source TEXT NOT NULL DEFAULT 'admin',
                updated_by TEXT NOT NULL DEFAULT 'admin',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_scheduled_tasks (
                id TEXT PRIMARY KEY,
                seq_id BIGSERIAL,
                owner_id TEXT NOT NULL DEFAULT 'demo-teacher',
                title TEXT NOT NULL,
                prompt TEXT NOT NULL,
                schedule_kind TEXT NOT NULL DEFAULT 'cron' CHECK (schedule_kind IN ('cron', 'once')),
                cron_expr TEXT NOT NULL DEFAULT '',
                tz_name TEXT NOT NULL DEFAULT 'Asia/Yakutsk',
                project_id TEXT,
                session_id TEXT,
                model_id TEXT NOT NULL DEFAULT '',
                perm_mode TEXT NOT NULL DEFAULT 'turbo',
                active INTEGER NOT NULL DEFAULT 1,
                next_run_at TEXT,
                last_run_at TEXT,
                last_job_id TEXT,
                last_status TEXT NOT NULL DEFAULT '',
                last_summary TEXT NOT NULL DEFAULT '',
                run_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_background_jobs (
                id TEXT PRIMARY KEY,
                seq_id BIGSERIAL,
                owner_id TEXT NOT NULL DEFAULT 'demo-teacher',
                schedule_id TEXT,
                title TEXT NOT NULL,
                prompt TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'manual' CHECK (kind IN ('manual', 'scheduled', 'agent')),
                status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'completed', 'failed', 'cancelled')),
                project_id TEXT,
                session_id TEXT,
                model_id TEXT NOT NULL DEFAULT '',
                perm_mode TEXT NOT NULL DEFAULT 'turbo',
                progress_label TEXT NOT NULL DEFAULT '',
                output_preview TEXT NOT NULL DEFAULT '',
                result_text TEXT NOT NULL DEFAULT '',
                error_text TEXT NOT NULL DEFAULT '',
                duration_ms INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                started_at TEXT,
                finished_at TEXT,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_mem0_vectors (
                id TEXT PRIMARY KEY,
                collection_name TEXT NOT NULL DEFAULT 'ta_memories',
                user_id TEXT NOT NULL DEFAULT '',
                agent_id TEXT NOT NULL DEFAULT '',
                run_id TEXT NOT NULL DEFAULT '',
                memory_text TEXT NOT NULL DEFAULT '',
                embedding DOUBLE PRECISION[],
                payload_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ta_user_memory_settings (
                owner_id TEXT PRIMARY KEY,
                memory_enabled INTEGER NOT NULL DEFAULT 1,
                custom_instructions TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_ta_mem0_vectors_user ON ta_mem0_vectors(collection_name, user_id, updated_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_ta_sched_tasks_owner ON ta_scheduled_tasks(owner_id, active DESC, updated_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_ta_sched_tasks_due ON ta_scheduled_tasks(active, next_run_at)",
            "CREATE INDEX IF NOT EXISTS idx_ta_bg_jobs_owner ON ta_background_jobs(owner_id, status, created_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_ta_courses_owner ON ta_courses(owner_id, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_ta_usage_owner_time ON ta_usage_logs(owner_id, created_at DESC)",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_ta_ai_key_vault_pool_hash ON ta_ai_key_vault(pool, key_hash)",
            "CREATE INDEX IF NOT EXISTS idx_ta_ai_key_vault_pool_status ON ta_ai_key_vault(pool, status, updated_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_ta_schedule_date ON ta_schedule(date_iso, start_time)",
            "CREATE INDEX IF NOT EXISTS idx_ta_schedule_course ON ta_schedule(course_id, date_iso, start_time)",
            "CREATE INDEX IF NOT EXISTS idx_ta_materials_course ON ta_materials(course_id, priority)",
            "CREATE INDEX IF NOT EXISTS idx_ta_drafts_course ON ta_drafts(course_id, updated_at)",
            "CREATE INDEX IF NOT EXISTS idx_ta_drafts_owner ON ta_drafts(owner_id, updated_at)",
            "CREATE INDEX IF NOT EXISTS idx_ta_publications_course ON ta_publications(course_id, published_at)",
            "CREATE INDEX IF NOT EXISTS idx_ta_publications_owner ON ta_publications(owner_id, published_at)",
            "CREATE INDEX IF NOT EXISTS idx_ta_presentations_course ON ta_presentations(course_id, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_ta_group_messages_cg ON ta_group_messages(course_id, group_name, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_ta_traces_req ON ta_trace_logs(created_at, trace_id)",
            "CREATE INDEX IF NOT EXISTS idx_ta_chat_sessions_owner ON ta_chat_sessions(owner_id, updated_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_ta_chat_messages_session ON ta_chat_messages(session_id, created_at ASC, id ASC)",
            "CREATE INDEX IF NOT EXISTS idx_ta_work_projects_owner ON ta_work_projects(owner_id, is_pinned DESC, updated_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_ta_work_sessions_owner ON ta_work_sessions(owner_id, updated_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_ta_work_messages_session ON ta_work_messages(session_id, created_at ASC, id ASC)",
            "CREATE INDEX IF NOT EXISTS idx_ta_hw_sub_owner ON ta_hw_submissions(owner_id, status, submitted_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_ta_sub_orders_provider_pid ON ta_subscription_orders(provider_payment_id)",
            "CREATE INDEX IF NOT EXISTS idx_ta_sub_orders_status_created ON ta_subscription_orders(status, created_at ASC)",
            "CREATE INDEX IF NOT EXISTS idx_ta_subscriptions_plan_expires ON ta_subscriptions(plan_id, expires_at)",
            "CREATE INDEX IF NOT EXISTS idx_ta_phone_subs_status ON ta_phone_subscriptions(status, updated_at)",
            "CREATE INDEX IF NOT EXISTS idx_ta_notification_campaigns_created ON ta_notification_campaigns(created_at DESC)",
        )
        with self.transaction() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (self._schema_lock_key,))
            for stmt in ddl_statements:
                conn.execute(stmt)
            self._ensure_column("ta_trace_logs", "owner_id", "TEXT NOT NULL DEFAULT 'demo-teacher'", conn=conn)
            self._ensure_column("ta_courses", "subject", "TEXT NOT NULL DEFAULT ''", conn=conn)
            self._ensure_column("ta_courses", "invite_code", "TEXT NOT NULL DEFAULT ''", conn=conn)
            self._ensure_column("ta_courses", "is_published", "INTEGER NOT NULL DEFAULT 1", conn=conn)
            self._ensure_column("ta_courses", "category_path", "TEXT NOT NULL DEFAULT ''", conn=conn)
            conn.execute(
                "UPDATE ta_courses SET category_path = %s WHERE id = 'db' AND (category_path = '' OR category_path IS NULL OR category_path = %s)",
                (self.DEFAULT_DB_CATEGORY_PATH, self._LEGACY_DB_CATEGORY_PATH),
            )
            conn.execute(
                "UPDATE ta_courses SET category_path = %s WHERE id = 'da' AND (category_path = '' OR category_path IS NULL OR category_path = %s)",
                (self.DEFAULT_DA_CATEGORY_PATH, self._LEGACY_DA_CATEGORY_PATH),
            )
            self._ensure_column("ta_chat_sessions", "is_pinned", "INTEGER NOT NULL DEFAULT 0", conn=conn)
            self._ensure_column("ta_chat_sessions", "sort_order", "INTEGER NOT NULL DEFAULT 0", conn=conn)
            self._ensure_column("ta_chat_sessions", "seq_id", "BIGSERIAL", conn=conn)
            self._ensure_column("ta_chat_messages", "seq_id", "BIGSERIAL", conn=conn)
            self._ensure_column("ta_work_projects", "source_mode", "TEXT NOT NULL DEFAULT 'courses'", conn=conn)
            self._ensure_column("ta_work_projects", "files_json", "TEXT NOT NULL DEFAULT '[]'", conn=conn)
            self._ensure_column("ta_work_projects", "remote_config_json", "TEXT NOT NULL DEFAULT '{}'", conn=conn)
            self._ensure_column("ta_work_projects", "sort_order", "INTEGER NOT NULL DEFAULT 0", conn=conn)
            self._ensure_column("ta_work_projects", "seq_id", "BIGSERIAL", conn=conn)
            self._ensure_column("ta_work_sessions", "project_id", "TEXT", conn=conn)
            self._ensure_column("ta_work_sessions", "is_pinned", "INTEGER NOT NULL DEFAULT 0", conn=conn)
            self._ensure_column("ta_work_sessions", "sort_order", "INTEGER NOT NULL DEFAULT 0", conn=conn)
            self._ensure_column("ta_work_sessions", "seq_id", "BIGSERIAL", conn=conn)
            self._ensure_column("ta_work_messages", "seq_id", "BIGSERIAL", conn=conn)
            self._ensure_column("ta_scheduled_tasks", "seq_id", "BIGSERIAL", conn=conn)
            self._ensure_column("ta_background_jobs", "seq_id", "BIGSERIAL", conn=conn)
            self._ensure_column("ta_hw_submissions", "grade", "TEXT NOT NULL DEFAULT ''", conn=conn)
            self._ensure_column("ta_hw_submissions", "subject", "TEXT NOT NULL DEFAULT ''", conn=conn)
            self._ensure_column("ta_publish_previews", "published_result_json", "TEXT NOT NULL DEFAULT ''", conn=conn)
            self._ensure_column("ta_usage_logs", "status", "TEXT NOT NULL DEFAULT 'ok'", conn=conn)
            self._ensure_column("ta_usage_logs", "error_code", "TEXT NOT NULL DEFAULT ''", conn=conn)
            self._ensure_column("ta_usage_logs", "ttft_ms", "INTEGER NOT NULL DEFAULT 0", conn=conn)
            self._ensure_column("ta_plan_limits", "base_weekly_norm_rub", "DOUBLE PRECISION", conn=conn)
            self._ensure_column("ta_plan_limits", "weekly_usage_pct", "DOUBLE PRECISION", conn=conn)
            self._ensure_column("ta_plan_limits", "window_5h_pct", "DOUBLE PRECISION", conn=conn)
            self._ensure_column("ta_plan_limits", "use_percent_mode", "INTEGER NOT NULL DEFAULT 0", conn=conn)
            self._ensure_column("ta_presentations", "size_bytes", "BIGINT NOT NULL DEFAULT 0", conn=conn)
            self._ensure_column("ta_presentations", "owner_id", "TEXT NOT NULL DEFAULT ''", conn=conn)
            fk_rows = conn.execute(
                """
                SELECT c.conname
                FROM pg_constraint c
                JOIN pg_class r ON r.oid = c.conrelid
                JOIN pg_namespace n ON n.oid = r.relnamespace
                WHERE n.nspname = current_schema()
                  AND r.relname = 'ta_presentations'
                  AND c.contype = 'f'
                """
            ).fetchall()
            for fk in fk_rows:
                cname = str(fk.get("conname") or "").strip()
                if cname and re.match(r"^[a-zA-Z0-9_]+$", cname):
                    conn.execute(f'ALTER TABLE ta_presentations DROP CONSTRAINT IF EXISTS "{cname}"')
            conn.execute(
                """
                UPDATE ta_presentations p
                SET owner_id = c.owner_id
                FROM ta_courses c
                WHERE p.course_id = c.id AND (p.owner_id = '' OR p.owner_id IS NULL)
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_ta_presentations_owner ON ta_presentations(owner_id, created_at DESC)"
            )
            for tbl in ("ta_presentations", "ta_pdf_documents", "ta_generated_files"):
                self._ensure_column(tbl, "s3_bucket", "TEXT NOT NULL DEFAULT ''", conn=conn)
                self._ensure_column(tbl, "s3_key", "TEXT NOT NULL DEFAULT ''", conn=conn)
                self._ensure_column(tbl, "storage_driver", "TEXT NOT NULL DEFAULT 'local'", conn=conn)
                self._ensure_column(tbl, "expires_at", "TEXT NOT NULL DEFAULT ''", conn=conn)
                self._ensure_column(tbl, "expired_at", "TEXT NOT NULL DEFAULT ''", conn=conn)
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_ta_presentations_expires "
                "ON ta_presentations(expires_at) WHERE expires_at != '' AND expired_at = ''"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_ta_pdf_docs_expires "
                "ON ta_pdf_documents(expires_at) WHERE expires_at != '' AND expired_at = ''"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_ta_gen_files_expires "
                "ON ta_generated_files(expires_at) WHERE expires_at != '' AND expired_at = ''"
            )
            for tbl in ("ta_presentations", "ta_pdf_documents", "ta_generated_files"):
                legacy_rows = conn.execute(
                    f"SELECT id, created_at FROM {tbl} WHERE expires_at = '' OR expires_at IS NULL"
                ).fetchall()
                for lrow in legacy_rows:
                    exp_iso = compute_expires_at(lrow.get("created_at"), DEFAULT_ARTIFACTS_RETENTION_DAYS)
                    conn.execute(
                        f"UPDATE {tbl} SET expires_at = %s WHERE id = %s",
                        (exp_iso, lrow["id"]),
                    )
            self._ensure_column("ta_pricing_settings", "rate_mode", "TEXT NOT NULL DEFAULT 'cbr'", conn=conn)
            self._ensure_column("ta_pricing_settings", "cbr_usd_rub_rate", "DOUBLE PRECISION", conn=conn)
            self._ensure_column("ta_pricing_settings", "cbr_rate_date", "TEXT NOT NULL DEFAULT ''", conn=conn)
            self._ensure_column("ta_pricing_settings", "cbr_fetched_at", "TEXT NOT NULL DEFAULT ''", conn=conn)
            ps_rate_meta = conn.execute(
                """
                SELECT is_nullable
                FROM information_schema.columns
                WHERE table_schema = %s AND table_name = 'ta_pricing_settings' AND column_name = 'usd_rub_rate'
                """,
                (self.schema,),
            ).fetchone()
            if ps_rate_meta and str(ps_rate_meta.get("is_nullable") or "").upper() == "NO":
                conn.execute("ALTER TABLE ta_pricing_settings ALTER COLUMN usd_rub_rate DROP NOT NULL")
            self._ensure_column("ta_model_prices", "input_usd", "DOUBLE PRECISION", conn=conn)
            self._ensure_column("ta_model_prices", "cache_read_usd", "DOUBLE PRECISION", conn=conn)
            self._ensure_column("ta_model_prices", "output_usd", "DOUBLE PRECISION", conn=conn)
            self._ensure_column("ta_model_prices", "price_currency", "TEXT NOT NULL DEFAULT 'rub'", conn=conn)
            for col_tbl, col_name in (
                ("ta_phone_subscriptions", "claimed_by_user_id"),
                ("ta_remote_connections", "expires_at"),
            ):
                col_meta = conn.execute(
                    """
                    SELECT data_type
                    FROM information_schema.columns
                    WHERE table_schema = %s AND table_name = %s AND column_name = %s
                    """,
                    (self.schema, col_tbl, col_name),
                ).fetchone()
                if col_meta and str(col_meta["data_type"]).lower() == "integer":
                    conn.execute(f"ALTER TABLE {col_tbl} ALTER COLUMN {col_name} TYPE BIGINT")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_ta_usage_created_model ON ta_usage_logs(created_at DESC, model)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_ta_traces_owner ON ta_trace_logs(owner_id, created_at)")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_ta_work_sessions_project ON ta_work_sessions(project_id, updated_at DESC)"
            )
            conn.execute(
                "UPDATE ta_courses SET invite_code = UPPER(TRIM(invite_code)) "
                "WHERE invite_code IS NOT NULL AND invite_code != UPPER(TRIM(invite_code))"
            )
            conn.execute("DROP INDEX IF EXISTS idx_ta_courses_invite")
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_ta_courses_invite_unique "
                "ON ta_courses(invite_code) WHERE invite_code != ''"
            )
            self._reload_code_registry_locked(conn=conn)
            missing = conn.execute(
                "SELECT id, title FROM ta_courses WHERE invite_code = '' OR invite_code IS NULL"
            ).fetchall()
            for row in missing:
                unified = self._generate_invite_code_locked(seed_hint=f"{row['id']}:{row['title']}", conn=conn)
                conn.execute(
                    "UPDATE ta_courses SET invite_code = %s, code = %s WHERE id = %s",
                    (unified, unified, row["id"]),
                )
            conn.execute(
                "UPDATE ta_courses SET code = invite_code WHERE invite_code != '' AND code != invite_code"
            )
            self._reload_code_registry_locked(conn=conn)

    @classmethod
    def _hash_course_code(cls, seed: str, nonce: bytes, length: int = 6) -> str:
        """Хеширует (seed, nonce) через SHA-256 в человекочитаемый код VK-... без неоднозначных символов."""
        digest = hashlib.sha256(seed.encode("utf-8") + b":" + nonce).digest()
        alphabet = cls._COURSE_CODE_ALPHABET
        num = int.from_bytes(digest[:8], "big")
        chars = [alphabet[(num >> (5 * i)) & 31] for i in range(length)]
        return "VK-" + "".join(chars)

    def _reload_code_registry_locked(self, *, conn: psycopg.Connection[Any] | None = None) -> None:
        """Перезагружает Python set всех занятых кодов курсов для O(1)-проверки коллизий."""
        if conn is None:
            with self.connection() as c:
                return self._reload_code_registry_locked(conn=c)
        rows = conn.execute("SELECT invite_code, code FROM ta_courses").fetchall()
        registry: set[str] = set()
        for r in rows:
            inv = str(r["invite_code"] or "").strip().upper()
            cod = str(r["code"] or "").strip().upper()
            if inv:
                registry.add(inv)
            if cod:
                registry.add(cod)
        with self._lock:
            self._code_registry = registry

    def _generate_invite_code_locked(
        self,
        *,
        seed_hint: str = "",
        exclude: set[str] | None = None,
        conn: psycopg.Connection[Any] | None = None,
    ) -> str:
        """Генерирует уникальный код курса через SHA-256 + Python set + проверку БД."""
        if conn is None:
            with self.connection() as c:
                return self._generate_invite_code_locked(seed_hint=seed_hint, exclude=exclude, conn=c)
        blocked = {str(x).strip().upper() for x in (exclude or set()) if str(x).strip()}
        for length, attempts in ((6, 64), (8, 32)):
            for _ in range(attempts):
                candidate = self._hash_course_code(seed_hint, secrets.token_bytes(16), length=length)
                with self._lock:
                    in_reg = candidate in self._code_registry
                if candidate in blocked or in_reg:
                    continue
                exists = conn.execute(
                    "SELECT 1 FROM ta_courses WHERE (invite_code = %s OR code = %s) AND invite_code != ''",
                    (candidate, candidate),
                ).fetchone()
                if not exists:
                    with self._lock:
                        self._code_registry.add(candidate)
                    return candidate
        fallback = "VK-" + secrets.token_hex(4).upper()
        with self._lock:
            self._code_registry.add(fallback)
        return fallback

    def _ensure_column(
        self,
        table: str,
        col: str,
        ddl: str,
        *,
        conn: psycopg.Connection[Any] | None = None,
    ) -> None:
        if not _SAFE_IDENT_RE.match(table) or not _SAFE_IDENT_RE.match(col):
            raise ValueError(f"Недопустимый идентификатор: {table}.{col}")
        if conn is None:
            with self.transaction() as c:
                return self._ensure_column(table, col, ddl, conn=c)
        conn.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {ddl}")

    def clear_all_tables(self) -> None:
        """Очищает все таблицы стенда перед повторным засевом."""
        with self.transaction() as conn:
            for tbl in (
                "ta_background_jobs",
                "ta_scheduled_tasks",
                "ta_publish_previews",
                "ta_generated_files",
                "ta_pdf_documents",
                "ta_chat_messages",
                "ta_chat_sessions",
                "ta_work_messages",
                "ta_work_sessions",
                "ta_work_projects",
                "ta_hw_submissions",
                "ta_trace_logs",
                "ta_group_messages",
                "ta_presentations",
                "ta_publications",
                "ta_drafts",
                "ta_materials",
                "ta_schedule",
                "ta_courses",
                "ta_stand_state",
            ):
                conn.execute(f"DELETE FROM {tbl}")
            with self._lock:
                self._code_registry.clear()

    def clear_owner_data(
        self,
        owner_id: str,
        *,
        include_account_data: bool = False,
        user_id: int | None = None,
        phone_digits: str | None = None,
    ) -> list[str]:
        """Очищает данные указанного владельца, возвращая пути удалённых локальных файлов.

        При ``include_account_data=False`` (сброс демо-стенда) сохраняются OAuth-подключения,
        логи расхода, подписки и заказы. При ``include_account_data=True`` (удаление аккаунта
        по 152-ФЗ) удаляются абсолютно все персональные записи владельца в схеме.
        """
        clean_owner = str(owner_id or "").strip()
        if not clean_owner:
            return []

        removed_paths: list[str] = []
        seen_paths: set[str] = set()

        def _collect_paths(rows: list[dict[str, Any]]) -> None:
            for row in rows:
                fp = str(row.get("file_path") or "").strip()
                if fp and fp not in seen_paths:
                    seen_paths.add(fp)
                    removed_paths.append(fp)

        with self.transaction() as conn:
            course_rows = conn.execute(
                "SELECT id FROM ta_courses WHERE owner_id = %s",
                (clean_owner,),
            ).fetchall()
            course_ids = [r["id"] for r in course_rows]
            if course_ids:
                ph = ",".join("%s" for _ in course_ids)
                pres_rows = conn.execute(
                    f"SELECT file_path FROM ta_presentations WHERE course_id IN ({ph})",
                    course_ids,
                ).fetchall()
                _collect_paths(pres_rows)
                for tbl in ("ta_group_messages", "ta_presentations", "ta_materials", "ta_schedule"):
                    conn.execute(f"DELETE FROM {tbl} WHERE course_id IN ({ph})", course_ids)

            own_pres_rows = conn.execute(
                "SELECT file_path FROM ta_presentations WHERE owner_id = %s",
                (clean_owner,),
            ).fetchall()
            _collect_paths(own_pres_rows)
            conn.execute("DELETE FROM ta_presentations WHERE owner_id = %s", (clean_owner,))

            pdf_rows = conn.execute(
                "SELECT file_path FROM ta_pdf_documents WHERE owner_id = %s",
                (clean_owner,),
            ).fetchall()
            _collect_paths(pdf_rows)

            gen_rows = conn.execute(
                "SELECT file_path FROM ta_generated_files WHERE owner_id = %s",
                (clean_owner,),
            ).fetchall()
            _collect_paths(gen_rows)

            conn.execute("DELETE FROM ta_pdf_documents WHERE owner_id = %s", (clean_owner,))
            conn.execute("DELETE FROM ta_generated_files WHERE owner_id = %s", (clean_owner,))
            conn.execute("DELETE FROM ta_background_jobs WHERE owner_id = %s", (clean_owner,))
            conn.execute("DELETE FROM ta_scheduled_tasks WHERE owner_id = %s", (clean_owner,))
            conn.execute(
                "DELETE FROM ta_chat_messages WHERE session_id IN (SELECT id FROM ta_chat_sessions WHERE owner_id = %s)",
                (clean_owner,),
            )
            conn.execute("DELETE FROM ta_chat_sessions WHERE owner_id = %s", (clean_owner,))
            conn.execute(
                "DELETE FROM ta_work_messages WHERE session_id IN (SELECT id FROM ta_work_sessions WHERE owner_id = %s)",
                (clean_owner,),
            )
            conn.execute("DELETE FROM ta_work_sessions WHERE owner_id = %s", (clean_owner,))
            conn.execute("DELETE FROM ta_work_projects WHERE owner_id = %s", (clean_owner,))
            conn.execute("DELETE FROM ta_hw_submissions WHERE owner_id = %s", (clean_owner,))
            conn.execute("DELETE FROM ta_trace_logs WHERE owner_id = %s", (clean_owner,))
            conn.execute("DELETE FROM ta_publications WHERE owner_id = %s", (clean_owner,))
            conn.execute("DELETE FROM ta_publish_previews WHERE owner_id = %s", (clean_owner,))
            conn.execute("DELETE FROM ta_drafts WHERE owner_id = %s", (clean_owner,))
            conn.execute("DELETE FROM ta_courses WHERE owner_id = %s", (clean_owner,))
            conn.execute(
                "DELETE FROM ta_stand_state WHERE key IN (%s, %s)",
                (f"schedule_outage:{clean_owner}", f"stand_now_iso:{clean_owner}"),
            )

            if include_account_data:
                conn.execute("DELETE FROM ta_remote_connections WHERE owner_id = %s", (clean_owner,))
                conn.execute("DELETE FROM ta_usage_logs WHERE owner_id = %s", (clean_owner,))
                conn.execute("DELETE FROM ta_subscriptions WHERE owner_id = %s", (clean_owner,))
                conn.execute("DELETE FROM ta_user_quota_overrides WHERE owner_id = %s", (clean_owner,))
                conn.execute("DELETE FROM ta_subscription_orders WHERE owner_id = %s", (clean_owner,))
                conn.execute("DELETE FROM ta_subscription_reminders_sent WHERE owner_id = %s", (clean_owner,))
                if user_id is not None and int(user_id) > 0:
                    conn.execute(
                        "DELETE FROM ta_phone_subscriptions WHERE claimed_by_user_id = %s",
                        (int(user_id),),
                    )
                if phone_digits:
                    clean_digits = re.sub(r"\D+", "", str(phone_digits))
                    if 7 <= len(clean_digits) <= 15:
                        conn.execute(
                            "DELETE FROM ta_phone_subscriptions WHERE phone_digits = %s",
                            (clean_digits,),
                        )
                escaped_owner = (
                    clean_owner.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                )
                conn.execute(
                    r"DELETE FROM ta_stand_state WHERE key LIKE %s ESCAPE '\'",
                    (f"%:{escaped_owner}",),
                )

            if clean_owner == "demo-teacher":
                conn.execute(
                    "DELETE FROM ta_stand_state WHERE key IN ('schedule_outage', 'pdf_conflict_enabled', 'prompt_injection_enabled', 'stand_now_iso', 'seeded_v1')"
                )
            self._reload_code_registry_locked(conn=conn)
        return removed_paths

    def collect_owner_artifact_refs(self, owner_id: str) -> list[dict[str, Any]]:
        """Возвращает ссылки на бинарные файлы/S3-объекты пользователя перед удалением аккаунта."""
        clean_owner = str(owner_id or "").strip()
        if not clean_owner:
            return []
        refs: list[dict[str, Any]] = []
        with self.connection() as conn:
            pres_rows = conn.execute(
                """
                SELECT p.id, p.s3_bucket, p.s3_key, p.file_path
                FROM ta_presentations p
                LEFT JOIN ta_courses c ON c.id = p.course_id
                WHERE COALESCE(NULLIF(p.owner_id, ''), c.owner_id) = %s
                """,
                (clean_owner,),
            ).fetchall()
            for r in pres_rows:
                refs.append({
                    "kind": "presentation",
                    "id": r["id"],
                    "s3Bucket": str(r.get("s3_bucket") or ""),
                    "s3Key": str(r.get("s3_key") or ""),
                    "filePath": str(r.get("file_path") or ""),
                })
            for kind, tbl in (("pdf", "ta_pdf_documents"), ("file", "ta_generated_files")):
                rows = conn.execute(
                    f"SELECT id, s3_bucket, s3_key, file_path FROM {tbl} WHERE owner_id = %s",
                    (clean_owner,),
                ).fetchall()
                for r in rows:
                    refs.append({
                        "kind": kind,
                        "id": r["id"],
                        "s3Bucket": str(r.get("s3_bucket") or ""),
                        "s3Key": str(r.get("s3_key") or ""),
                        "filePath": str(r.get("file_path") or ""),
                    })
        return refs

    def claim_initial_seed(self) -> bool:
        """Атомарно резервирует право первичного засева демо-стенда для мультиворкерного запуска."""
        with self.transaction() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM ta_courses WHERE owner_id = 'demo-teacher'"
            ).fetchone()
            if row and int(row["cnt"]) > 0:
                conn.execute(
                    "INSERT INTO ta_stand_state(key, value) VALUES ('seeded_v1', '1') ON CONFLICT (key) DO NOTHING"
                )
                return False
            cur = conn.execute(
                "INSERT INTO ta_stand_state(key, value) VALUES ('seeded_v1', '1') ON CONFLICT (key) DO NOTHING"
            )
            return int(cur.rowcount or 0) == 1
