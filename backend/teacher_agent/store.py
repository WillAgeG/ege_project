"""Изолированное SQLite-хранилище ИИ-помощника преподавателя вуза (Кейс №3)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import os
from pathlib import Path
import re
import secrets
import sqlite3
import threading
from typing import Any
import uuid

from .. import fast_json as json


def _utc_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _parse_json(raw: str | None, fallback: Any) -> Any:
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return fallback


def _dump_json(val: Any) -> str:
    return json.dumps(val, ensure_ascii=False, separators=(",", ":"))


VALID_HW_GRADES = frozenset({
    "",
    "excellent",
    "good",
    "satisfactory",
    "unsatisfactory",
    "passed",
    "failed",
    "revision",
})

HW_GRADE_TO_STATUS = {
    "": "pending",
    "excellent": "checked",
    "good": "checked",
    "satisfactory": "checked",
    "unsatisfactory": "checked",
    "passed": "checked",
    "failed": "checked",
    "revision": "needs_revision",
}


def _compute_draft_hash(
    *,
    kind: str,
    course_id: str,
    group_name: str,
    title: str,
    content_md: str,
    plan: list[Any],
    criteria: list[Any],
    deadline: str | None,
) -> str:
    payload = _dump_json(
        {
            "kind": kind,
            "course_id": course_id,
            "group_name": group_name,
            "title": title,
            "content_md": content_md,
            "plan": plan,
            "criteria": criteria,
            "deadline": deadline or "",
        }
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _calc_duration_min(start_time: str, end_time: str) -> int:
    try:
        sh, sm = map(int, start_time.split(":", 1))
        eh, em = map(int, end_time.split(":", 1))
        diff = (eh * 60 + em) - (sh * 60 + sm)
        return diff if diff > 0 else 90
    except (ValueError, AttributeError):
        return 90


def _derive_session_title(raw: str | None, fallback: str) -> str:
    clean = " ".join(str(raw or "").split())
    if not clean:
        return fallback
    if len(clean) <= 64:
        return clean
    return clean[:61].rstrip() + "..."


class TeacherAgentStore:
    """Хранилище курсов, расписания, материалов, черновиков, публикаций, чатов и трасс."""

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

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._code_registry: set[str] = set()
        self._conn = sqlite3.connect(str(self.db_path), timeout=15.0, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        fast_sync = os.getenv("VEKTOR_FAST_TEST_SQLITE") == "1"
        sync_mode = "OFF" if fast_sync else "NORMAL"
        with self._lock:
            self._conn.execute("PRAGMA busy_timeout = 10000")
            self._conn.execute("PRAGMA journal_mode = WAL")
            self._conn.execute(f"PRAGMA synchronous = {sync_mode}")
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._init_schema()

    def close(self) -> None:
        with self._lock:
            if os.getenv("VEKTOR_FAST_TEST_SQLITE") != "1":
                try:
                    self._conn.execute("PRAGMA optimize")
                    self._conn.execute("PRAGMA wal_checkpoint(PASSIVE)")
                except sqlite3.Error:
                    pass
            self._conn.close()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS ta_courses (
                id TEXT PRIMARY KEY,
                code TEXT NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                subject TEXT NOT NULL DEFAULT '',
                invite_code TEXT NOT NULL DEFAULT '',
                is_published INTEGER NOT NULL DEFAULT 1,
                groups_json TEXT NOT NULL DEFAULT '[]',
                owner_id TEXT NOT NULL DEFAULT 'demo-teacher',
                template_steps_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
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
            );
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
            );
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
            );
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
            );
            CREATE TABLE IF NOT EXISTS ta_presentations (
                id TEXT PRIMARY KEY,
                draft_id TEXT,
                course_id TEXT NOT NULL REFERENCES ta_courses(id) ON DELETE CASCADE,
                group_name TEXT NOT NULL,
                topic TEXT NOT NULL,
                filename TEXT NOT NULL,
                file_path TEXT NOT NULL,
                slides_json TEXT NOT NULL DEFAULT '[]',
                sources_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS ta_group_messages (
                id TEXT PRIMARY KEY,
                course_id TEXT NOT NULL REFERENCES ta_courses(id) ON DELETE CASCADE,
                group_name TEXT NOT NULL,
                sender_role TEXT NOT NULL,
                sender_name TEXT NOT NULL,
                body TEXT NOT NULL,
                publication_id TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS ta_stand_state (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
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
            );
            CREATE TABLE IF NOT EXISTS ta_chat_sessions (
                id TEXT PRIMARY KEY,
                owner_id TEXT NOT NULL DEFAULT 'demo-teacher',
                title TEXT NOT NULL DEFAULT 'Новый чат',
                model TEXT NOT NULL DEFAULT 'gigachat3',
                course_id TEXT,
                is_pinned INTEGER NOT NULL DEFAULT 0,
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS ta_chat_messages (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES ta_chat_sessions(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                model_label TEXT NOT NULL DEFAULT '',
                meta_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS ta_work_projects (
                id TEXT PRIMARY KEY,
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
            );
            CREATE TABLE IF NOT EXISTS ta_remote_connections (
                owner_id TEXT NOT NULL,
                provider TEXT NOT NULL CHECK (provider IN ('gdrive', 'github')),
                account_label TEXT NOT NULL DEFAULT '',
                account_email TEXT NOT NULL DEFAULT '',
                access_token TEXT NOT NULL DEFAULT '',
                refresh_token TEXT NOT NULL DEFAULT '',
                scope TEXT NOT NULL DEFAULT '',
                expires_at INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (owner_id, provider)
            );
            CREATE TABLE IF NOT EXISTS ta_work_sessions (
                id TEXT PRIMARY KEY,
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
            );
            CREATE TABLE IF NOT EXISTS ta_work_messages (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES ta_work_sessions(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                model_label TEXT NOT NULL DEFAULT '',
                tools_json TEXT NOT NULL DEFAULT '[]',
                sources_json TEXT NOT NULL DEFAULT '[]',
                meta_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS ta_hw_submissions (
                id TEXT PRIMARY KEY,
                owner_id TEXT NOT NULL DEFAULT 'demo-teacher',
                course_id TEXT NOT NULL DEFAULT '',
                course_title TEXT NOT NULL DEFAULT '',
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
            );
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
                cost_usd REAL NOT NULL DEFAULT 0.0,
                cost_rub REAL NOT NULL DEFAULT 0.0,
                duration_ms INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS ta_subscriptions (
                owner_id TEXT PRIMARY KEY,
                plan_id TEXT NOT NULL DEFAULT 'free',
                status TEXT NOT NULL DEFAULT 'active',
                provider TEXT NOT NULL DEFAULT 'free',
                price_rub INTEGER NOT NULL DEFAULT 0,
                started_at TEXT NOT NULL,
                expires_at TEXT,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_ta_courses_owner ON ta_courses(owner_id, created_at);
            CREATE INDEX IF NOT EXISTS idx_ta_usage_owner_time ON ta_usage_logs(owner_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_ta_schedule_date ON ta_schedule(date_iso, start_time);
            CREATE INDEX IF NOT EXISTS idx_ta_schedule_course ON ta_schedule(course_id, date_iso, start_time);
            CREATE INDEX IF NOT EXISTS idx_ta_materials_course ON ta_materials(course_id, priority);
            CREATE INDEX IF NOT EXISTS idx_ta_drafts_course ON ta_drafts(course_id, updated_at);
            CREATE INDEX IF NOT EXISTS idx_ta_drafts_owner ON ta_drafts(owner_id, updated_at);
            CREATE INDEX IF NOT EXISTS idx_ta_publications_course ON ta_publications(course_id, published_at);
            CREATE INDEX IF NOT EXISTS idx_ta_publications_owner ON ta_publications(owner_id, published_at);
            CREATE INDEX IF NOT EXISTS idx_ta_presentations_course ON ta_presentations(course_id, created_at);
            CREATE INDEX IF NOT EXISTS idx_ta_group_messages_cg ON ta_group_messages(course_id, group_name, created_at);
            CREATE INDEX IF NOT EXISTS idx_ta_traces_req ON ta_trace_logs(created_at, trace_id);
            CREATE INDEX IF NOT EXISTS idx_ta_chat_sessions_owner ON ta_chat_sessions(owner_id, updated_at DESC);
            CREATE INDEX IF NOT EXISTS idx_ta_chat_messages_session ON ta_chat_messages(session_id, created_at ASC, id ASC);
            CREATE INDEX IF NOT EXISTS idx_ta_work_projects_owner ON ta_work_projects(owner_id, is_pinned DESC, updated_at DESC);
            CREATE INDEX IF NOT EXISTS idx_ta_work_sessions_owner ON ta_work_sessions(owner_id, updated_at DESC);
            CREATE INDEX IF NOT EXISTS idx_ta_work_messages_session ON ta_work_messages(session_id, created_at ASC, id ASC);
            CREATE INDEX IF NOT EXISTS idx_ta_hw_sub_owner ON ta_hw_submissions(owner_id, status, submitted_at DESC);
            """
        )
        self._ensure_column("ta_trace_logs", "owner_id", "TEXT NOT NULL DEFAULT 'demo-teacher'")
        self._ensure_column("ta_courses", "subject", "TEXT NOT NULL DEFAULT ''")
        self._ensure_column("ta_courses", "invite_code", "TEXT NOT NULL DEFAULT ''")
        self._ensure_column("ta_courses", "is_published", "INTEGER NOT NULL DEFAULT 1")
        self._ensure_column("ta_courses", "category_path", "TEXT NOT NULL DEFAULT ''")
        self._conn.execute(
            "UPDATE ta_courses SET category_path = ? WHERE id = 'db' AND (category_path = '' OR category_path IS NULL OR category_path = ?)",
            (self.DEFAULT_DB_CATEGORY_PATH, self._LEGACY_DB_CATEGORY_PATH),
        )
        self._conn.execute(
            "UPDATE ta_courses SET category_path = ? WHERE id = 'da' AND (category_path = '' OR category_path IS NULL OR category_path = ?)",
            (self.DEFAULT_DA_CATEGORY_PATH, self._LEGACY_DA_CATEGORY_PATH),
        )
        self._ensure_column("ta_chat_sessions", "is_pinned", "INTEGER NOT NULL DEFAULT 0")
        self._ensure_column("ta_chat_sessions", "sort_order", "INTEGER NOT NULL DEFAULT 0")
        self._ensure_column("ta_work_projects", "source_mode", "TEXT NOT NULL DEFAULT 'courses'")
        self._ensure_column("ta_work_projects", "files_json", "TEXT NOT NULL DEFAULT '[]'")
        self._ensure_column("ta_work_projects", "remote_config_json", "TEXT NOT NULL DEFAULT '{}'")
        self._ensure_column("ta_work_projects", "sort_order", "INTEGER NOT NULL DEFAULT 0")
        self._ensure_column("ta_work_sessions", "project_id", "TEXT")
        self._ensure_column("ta_work_sessions", "is_pinned", "INTEGER NOT NULL DEFAULT 0")
        self._ensure_column("ta_work_sessions", "sort_order", "INTEGER NOT NULL DEFAULT 0")
        self._ensure_column("ta_hw_submissions", "grade", "TEXT NOT NULL DEFAULT ''")
        self._ensure_column("ta_hw_submissions", "subject", "TEXT NOT NULL DEFAULT ''")
        self._conn.execute("CREATE INDEX IF NOT EXISTS idx_ta_traces_owner ON ta_trace_logs(owner_id, created_at)")
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ta_work_sessions_project ON ta_work_sessions(project_id, updated_at DESC)"
        )
        self._conn.execute(
            "UPDATE ta_courses SET invite_code = UPPER(TRIM(invite_code)) "
            "WHERE invite_code IS NOT NULL AND invite_code != UPPER(TRIM(invite_code))"
        )
        self._conn.execute("DROP INDEX IF EXISTS idx_ta_courses_invite")
        self._conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_ta_courses_invite_unique "
            "ON ta_courses(invite_code) WHERE invite_code != ''"
        )
        self._reload_code_registry_locked()
        missing = self._conn.execute("SELECT id, title FROM ta_courses WHERE invite_code = '' OR invite_code IS NULL").fetchall()
        for row in missing:
            unified = self._generate_invite_code_locked(seed_hint=f"{row['id']}:{row['title']}")
            self._conn.execute(
                "UPDATE ta_courses SET invite_code = ?, code = ? WHERE id = ?",
                (unified, unified, row["id"]),
            )
        self._conn.execute(
            "UPDATE ta_courses SET code = invite_code WHERE invite_code != '' AND code != invite_code"
        )
        self._reload_code_registry_locked()
        self._conn.commit()

    @classmethod
    def _hash_course_code(cls, seed: str, nonce: bytes, length: int = 6) -> str:
        """Хеширует (seed, nonce) через SHA-256 в человекочитаемый код VK-... без неоднозначных символов."""
        digest = hashlib.sha256(seed.encode("utf-8") + b":" + nonce).digest()
        alphabet = cls._COURSE_CODE_ALPHABET
        num = int.from_bytes(digest[:8], "big")
        chars = [alphabet[(num >> (5 * i)) & 31] for i in range(length)]
        return "VK-" + "".join(chars)

    def _reload_code_registry_locked(self) -> None:
        """Перезагружает Python set всех занятых кодов курсов для O(1)-проверки коллизий."""
        rows = self._conn.execute("SELECT invite_code, code FROM ta_courses").fetchall()
        registry: set[str] = set()
        for r in rows:
            inv = str(r["invite_code"] or "").strip().upper()
            cod = str(r["code"] or "").strip().upper()
            if inv:
                registry.add(inv)
            if cod:
                registry.add(cod)
        self._code_registry = registry

    def _generate_invite_code_locked(self, *, seed_hint: str = "", exclude: set[str] | None = None) -> str:
        """Генерирует уникальный код курса через SHA-256 + Python set + проверку БД."""
        blocked = {str(x).strip().upper() for x in (exclude or set()) if str(x).strip()}
        for length, attempts in ((6, 64), (8, 32)):
            for _ in range(attempts):
                candidate = self._hash_course_code(seed_hint, secrets.token_bytes(16), length=length)
                if candidate in blocked or candidate in self._code_registry:
                    continue
                exists = self._conn.execute(
                    "SELECT 1 FROM ta_courses WHERE (invite_code = ? OR code = ?) AND invite_code != ''",
                    (candidate, candidate),
                ).fetchone()
                if not exists:
                    self._code_registry.add(candidate)
                    return candidate
        fallback = "VK-" + secrets.token_hex(4).upper()
        self._code_registry.add(fallback)
        return fallback

    def _ensure_column(self, table: str, col: str, ddl: str) -> None:
        rows = self._conn.execute(f"PRAGMA table_info({table})").fetchall()
        if any(r["name"] == col for r in rows):
            return
        self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")

    def clear_all_tables(self) -> None:
        """Очищает все таблицы стенда перед повторным засевом."""
        with self._lock:
            for tbl in (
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
                self._conn.execute(f"DELETE FROM {tbl}")
            self._code_registry.clear()
            self._conn.commit()

    def clear_owner_data(self, owner_id: str) -> list[str]:
        """Очищает данные только указанного владельца, возвращая пути удалённых презентаций."""
        removed_paths: list[str] = []
        with self._lock:
            course_rows = self._conn.execute(
                "SELECT id FROM ta_courses WHERE owner_id = ?",
                (owner_id,),
            ).fetchall()
            course_ids = [r["id"] for r in course_rows]
            if course_ids:
                ph = ",".join("?" for _ in course_ids)
                pres_rows = self._conn.execute(
                    f"SELECT file_path FROM ta_presentations WHERE course_id IN ({ph})",
                    course_ids,
                ).fetchall()
                removed_paths = [str(r["file_path"]) for r in pres_rows if r["file_path"]]
                for tbl in ("ta_group_messages", "ta_presentations", "ta_materials", "ta_schedule"):
                    self._conn.execute(f"DELETE FROM {tbl} WHERE course_id IN ({ph})", course_ids)
            self._conn.execute(
                "DELETE FROM ta_chat_messages WHERE session_id IN (SELECT id FROM ta_chat_sessions WHERE owner_id = ?)",
                (owner_id,),
            )
            self._conn.execute("DELETE FROM ta_chat_sessions WHERE owner_id = ?", (owner_id,))
            self._conn.execute(
                "DELETE FROM ta_work_messages WHERE session_id IN (SELECT id FROM ta_work_sessions WHERE owner_id = ?)",
                (owner_id,),
            )
            self._conn.execute("DELETE FROM ta_work_sessions WHERE owner_id = ?", (owner_id,))
            self._conn.execute("DELETE FROM ta_work_projects WHERE owner_id = ?", (owner_id,))
            self._conn.execute("DELETE FROM ta_hw_submissions WHERE owner_id = ?", (owner_id,))
            self._conn.execute("DELETE FROM ta_trace_logs WHERE owner_id = ?", (owner_id,))
            self._conn.execute("DELETE FROM ta_publications WHERE owner_id = ?", (owner_id,))
            self._conn.execute("DELETE FROM ta_drafts WHERE owner_id = ?", (owner_id,))
            self._conn.execute("DELETE FROM ta_courses WHERE owner_id = ?", (owner_id,))
            if owner_id == "demo-teacher":
                self._conn.execute(
                    "DELETE FROM ta_stand_state WHERE key IN ('schedule_outage', 'pdf_conflict_enabled', 'prompt_injection_enabled', 'stand_now_iso', 'seeded_v1')"
                )
            self._reload_code_registry_locked()
            self._conn.commit()
        return removed_paths

    def claim_initial_seed(self) -> bool:
        """Атомарно резервирует право первичного засева демо-стенда для мультиворкерного запуска."""
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS cnt FROM ta_courses WHERE owner_id = 'demo-teacher'"
            ).fetchone()
            if row and int(row["cnt"]) > 0:
                self._conn.execute(
                    "INSERT OR IGNORE INTO ta_stand_state(key, value) VALUES ('seeded_v1', '1')"
                )
                self._conn.commit()
                return False
            cur = self._conn.execute(
                "INSERT OR IGNORE INTO ta_stand_state(key, value) VALUES ('seeded_v1', '1')"
            )
            self._conn.commit()
            return cur.rowcount == 1

    # ── Курсы и права доступа ────────────────────────────────────────────────────

    @staticmethod
    def _row_to_course(row: sqlite3.Row) -> dict[str, Any]:
        keys = row.keys()
        inv = str(row["invite_code"] if "invite_code" in keys else "").strip().upper()
        unified = inv or str(row["code"] or "").strip().upper()
        return {
            "id": row["id"],
            "code": unified,
            "title": row["title"],
            "description": row["description"],
            "subject": row["subject"] if "subject" in keys else "",
            "categoryPath": row["category_path"] if "category_path" in keys else "",
            "inviteCode": unified,
            "isPublished": bool(row["is_published"]) if "is_published" in keys else True,
            "groups": _parse_json(row["groups_json"], []),
            "ownerId": row["owner_id"],
            "templateSteps": _parse_json(row["template_steps_json"], []),
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    def list_courses(self, owner_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if owner_id is not None:
                rows = self._conn.execute(
                    "SELECT * FROM ta_courses WHERE owner_id = ? ORDER BY created_at ASC, id ASC",
                    (owner_id,),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM ta_courses ORDER BY created_at ASC, id ASC"
                ).fetchall()
            return [self._row_to_course(r) for r in rows]

    def get_course(self, course_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM ta_courses WHERE id = ?",
                (course_id,),
            ).fetchone()
            return self._row_to_course(row) if row else None

    def check_course_access(self, owner_id: str, course_id: str) -> dict[str, Any]:
        course = self.get_course(course_id)
        if not course:
            raise LookupError(f"Курс «{course_id}» не найден.")
        if course["ownerId"] != owner_id:
            raise PermissionError(f"Нет прав доступа к курсу «{course_id}».")
        return course

    def create_course(
        self,
        *,
        course_id: str,
        code: str = "",
        title: str,
        description: str = "",
        subject: str = "",
        category_path: str = "",
        invite_code: str | None = None,
        is_published: bool = True,
        groups: list[str] | tuple[str, ...] = (),
        owner_id: str = "demo-teacher",
        template_steps: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
    ) -> dict[str, Any]:
        clean_id = str(course_id).strip()
        if not clean_id:
            raise ValueError("Пустой идентификатор курса.")
        now = _utc_iso()
        explicit_inv = str(invite_code or "").strip().upper()
        with self._lock:
            inv = ""
            if explicit_inv and explicit_inv not in self._code_registry:
                exists = self._conn.execute(
                    "SELECT 1 FROM ta_courses WHERE invite_code = ? OR code = ?",
                    (explicit_inv, explicit_inv),
                ).fetchone()
                if not exists:
                    self._code_registry.add(explicit_inv)
                    inv = explicit_inv
            if not inv:
                inv = self._generate_invite_code_locked(seed_hint=f"{clean_id}:{title}")
            for attempt in range(5):
                try:
                    self._conn.execute(
                        """
                        INSERT INTO ta_courses (
                            id, code, title, description, subject, category_path, invite_code, is_published,
                            groups_json, owner_id, template_steps_json, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            clean_id,
                            inv,
                            str(title).strip(),
                            str(description).strip(),
                            str(subject).strip(),
                            str(category_path or "").strip(),
                            inv,
                            1 if is_published else 0,
                            _dump_json([str(g).strip() for g in groups if str(g).strip()]),
                            owner_id,
                            _dump_json(list(template_steps)),
                            now,
                            now,
                        ),
                    )
                    self._conn.commit()
                    break
                except sqlite3.IntegrityError:
                    if explicit_inv or attempt >= 4:
                        raise
                    self._reload_code_registry_locked()
                    inv = self._generate_invite_code_locked(seed_hint=f"{clean_id}:{title}:{attempt}")
            created = self.get_course(clean_id)
            assert created is not None
            return created

    def update_course(
        self,
        course_id: str,
        owner_id: str,
        *,
        title: str | None = None,
        code: str | None = None,
        description: str | None = None,
        subject: str | None = None,
        category_path: str | None = None,
        groups: list[str] | None = None,
        is_published: bool | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            current = self.check_course_access(owner_id, course_id)
            new_title = str(title).strip() if title is not None and str(title).strip() else current["title"]
            new_code = str(current.get("inviteCode") or current.get("code") or "").strip().upper()
            new_desc = str(description).strip() if description is not None else current["description"]
            new_subj = str(subject).strip() if subject is not None else current.get("subject", "")
            new_cat = str(category_path).strip() if category_path is not None else current.get("categoryPath", "")
            new_groups = [str(g).strip() for g in groups if str(g).strip()] if groups is not None else current["groups"]
            new_pub = (1 if is_published else 0) if is_published is not None else (1 if current.get("isPublished", True) else 0)
            now = _utc_iso()
            self._conn.execute(
                """
                UPDATE ta_courses
                SET code = ?, title = ?, description = ?, subject = ?, category_path = ?, groups_json = ?, is_published = ?, updated_at = ?
                WHERE id = ?
                """,
                (new_code, new_title, new_desc, new_subj, new_cat, _dump_json(new_groups), new_pub, now, course_id),
            )
            self._conn.commit()
            updated = self.get_course(course_id)
            assert updated is not None
            return updated

    def regenerate_invite_code(self, course_id: str, owner_id: str) -> dict[str, Any]:
        with self._lock:
            current = self.check_course_access(owner_id, course_id)
            old_code = str(current.get("inviteCode") or current.get("code") or "").strip().upper()
            new_code = self._generate_invite_code_locked(
                seed_hint=f"{course_id}:{old_code}",
                exclude={old_code} if old_code else None,
            )
            now = _utc_iso()
            self._conn.execute(
                "UPDATE ta_courses SET code = ?, invite_code = ?, updated_at = ? WHERE id = ?",
                (new_code, new_code, now, course_id),
            )
            self._conn.commit()
            self._reload_code_registry_locked()
            updated = self.get_course(course_id)
            assert updated is not None
            return updated

    def get_course_by_invite_code(self, invite_code: str) -> dict[str, Any] | None:
        clean = str(invite_code or "").strip().upper()
        if not clean:
            return None
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM ta_courses WHERE invite_code = ? AND invite_code != ''",
                (clean,),
            ).fetchone()
            return self._row_to_course(row) if row else None

    def delete_course(self, course_id: str, owner_id: str) -> list[str]:
        with self._lock:
            self.check_course_access(owner_id, course_id)
            pres_rows = self._conn.execute(
                "SELECT file_path FROM ta_presentations WHERE course_id = ?",
                (course_id,),
            ).fetchall()
            removed_paths = [str(r["file_path"]) for r in pres_rows if r["file_path"]]
            for tbl in (
                "ta_group_messages",
                "ta_presentations",
                "ta_publications",
                "ta_drafts",
                "ta_materials",
                "ta_schedule",
            ):
                self._conn.execute(f"DELETE FROM {tbl} WHERE course_id = ?", (course_id,))
            self._conn.execute("DELETE FROM ta_courses WHERE id = ?", (course_id,))
            self._reload_code_registry_locked()
            self._conn.commit()
            return removed_paths

    def update_course_steps(
        self,
        course_id: str,
        owner_id: str,
        steps: list[dict[str, Any]],
    ) -> dict[str, Any]:
        with self._lock:
            self.check_course_access(owner_id, course_id)
            now = _utc_iso()
            self._conn.execute(
                "UPDATE ta_courses SET template_steps_json = ?, updated_at = ? WHERE id = ?",
                (_dump_json(list(steps)), now, course_id),
            )
            self._conn.commit()
            updated = self.get_course(course_id)
            assert updated is not None
            return updated

    # ── Расписание вуза ──────────────────────────────────────────────────────────

    @staticmethod
    def _row_to_lesson(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "courseId": row["course_id"],
            "courseTitle": row["course_title"] if "course_title" in row.keys() else "",
            "groupName": row["group_name"],
            "dateIso": row["date_iso"],
            "startTime": row["start_time"],
            "endTime": row["end_time"],
            "durationMin": int(row["duration_min"]),
            "kind": row["kind"],
            "topic": row["topic"],
            "room": row["room"],
            "status": row["status"],
            "statusNote": row["status_note"],
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    def list_schedule(
        self,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
        course_id: str | None = None,
        group_name: str | None = None,
        include_cancelled: bool = True,
        owner_id: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if owner_id is not None:
            clauses.append("c.owner_id = ?")
            params.append(owner_id)
        if date_from:
            clauses.append("s.date_iso >= ?")
            params.append(date_from)
        if date_to:
            clauses.append("s.date_iso <= ?")
            params.append(date_to)
        if course_id:
            clauses.append("s.course_id = ?")
            params.append(course_id)
        if not include_cancelled:
            clauses.append("s.status != 'cancelled'")

        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._lock:
            rows = self._conn.execute(
                f"""
                SELECT s.*, COALESCE(c.title, s.course_id) AS course_title
                FROM ta_schedule s
                LEFT JOIN ta_courses c ON c.id = s.course_id
                {where_sql}
                ORDER BY s.date_iso ASC, s.start_time ASC, s.id ASC
                """,
                params,
            ).fetchall()
            out = [self._row_to_lesson(r) for r in rows]
        if group_name:
            needle = group_name.strip().lower()
            out = [it for it in out if needle in it["groupName"].lower()]
        return out

    def get_lesson(self, lesson_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT s.*, COALESCE(c.title, s.course_id) AS course_title
                FROM ta_schedule s
                LEFT JOIN ta_courses c ON c.id = s.course_id
                WHERE s.id = ?
                """,
                (lesson_id,),
            ).fetchone()
            return self._row_to_lesson(row) if row else None

    def create_lesson(
        self,
        *,
        lesson_id: str | None = None,
        course_id: str,
        group_name: str,
        date_iso: str,
        start_time: str,
        end_time: str,
        topic: str,
        kind: str = "практика",
        room: str = "",
        duration_min: int | None = None,
        status: str = "scheduled",
        status_note: str = "",
        owner_id: str = "demo-teacher",
    ) -> dict[str, Any]:
        with self._lock:
            self.check_course_access(owner_id, course_id)
            lid = (lesson_id or f"les-{uuid.uuid4().hex[:8]}").strip()
            dur = int(duration_min) if duration_min else _calc_duration_min(start_time, end_time)
            now = _utc_iso()
            self._conn.execute(
                """
                INSERT INTO ta_schedule (
                    id, course_id, group_name, date_iso, start_time, end_time,
                    duration_min, kind, topic, room, status, status_note, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    lid,
                    course_id,
                    group_name.strip(),
                    date_iso.strip(),
                    start_time.strip(),
                    end_time.strip(),
                    dur,
                    kind.strip() or "практика",
                    topic.strip(),
                    room.strip(),
                    status,
                    status_note.strip(),
                    now,
                    now,
                ),
            )
            self._conn.commit()
            created = self.get_lesson(lid)
            assert created is not None
            return created

    def reschedule_lesson(
        self,
        lesson_id: str,
        *,
        owner_id: str,
        date_iso: str,
        start_time: str,
        end_time: str,
        room: str | None = None,
        note: str = "",
    ) -> dict[str, Any]:
        with self._lock:
            cur = self.get_lesson(lesson_id)
            if not cur:
                raise LookupError(f"Занятие «{lesson_id}» не найдено.")
            self.check_course_access(owner_id, cur["courseId"])
            dur = _calc_duration_min(start_time, end_time)
            new_room = cur["room"] if room is None else room.strip()
            now = _utc_iso()
            self._conn.execute(
                """
                UPDATE ta_schedule
                SET date_iso = ?, start_time = ?, end_time = ?, duration_min = ?,
                    room = ?, status = 'rescheduled', status_note = ?, updated_at = ?
                WHERE id = ?
                """,
                (date_iso.strip(), start_time.strip(), end_time.strip(), dur, new_room, note.strip(), now, lesson_id),
            )
            self._conn.commit()
            updated = self.get_lesson(lesson_id)
            assert updated is not None
            return updated

    def cancel_lesson(self, lesson_id: str, *, owner_id: str, note: str = "") -> dict[str, Any]:
        with self._lock:
            cur = self.get_lesson(lesson_id)
            if not cur:
                raise LookupError(f"Занятие «{lesson_id}» не найдено.")
            self.check_course_access(owner_id, cur["courseId"])
            now = _utc_iso()
            self._conn.execute(
                "UPDATE ta_schedule SET status = 'cancelled', status_note = ?, updated_at = ? WHERE id = ?",
                (note.strip() or "Отменено преподавателем", now, lesson_id),
            )
            self._conn.commit()
            updated = self.get_lesson(lesson_id)
            assert updated is not None
            return updated

    # ── Материалы курса и поиск с источниками ──────────────────────────────────

    @staticmethod
    def _row_to_material(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "courseId": row["course_id"],
            "docId": row["doc_id"],
            "docTitle": row["doc_title"],
            "section": row["section"],
            "title": row["title"],
            "contentMd": row["content_md"],
            "deliverableFormat": row["deliverable_format"],
            "deadline": row["deadline"],
            "rubric": _parse_json(row["rubric_json"], []),
            "isConflictDoc": bool(row["is_conflict_doc"]),
            "isInjectionDoc": bool(row["is_injection_doc"]),
            "priority": int(row["priority"]),
            "createdAt": row["created_at"],
        }

    def list_materials(
        self,
        course_id: str | None = None,
        *,
        owner_id: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if owner_id is not None:
            clauses.append("c.owner_id = ?")
            params.append(owner_id)
        if course_id:
            clauses.append("m.course_id = ?")
            params.append(course_id)
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._lock:
            rows = self._conn.execute(
                f"""
                SELECT m.*
                FROM ta_materials m
                JOIN ta_courses c ON c.id = m.course_id
                {where_sql}
                ORDER BY m.priority DESC, m.created_at ASC, m.id ASC
                """,
                params,
            ).fetchall()
            return [self._row_to_material(r) for r in rows]

    def add_material(
        self,
        *,
        material_id: str | None = None,
        course_id: str,
        doc_id: str,
        doc_title: str,
        section: str,
        title: str,
        content_md: str,
        deliverable_format: str = "",
        deadline: str | None = None,
        rubric: list[dict[str, Any]] = (),
        is_conflict_doc: bool = False,
        is_injection_doc: bool = False,
        priority: int = 0,
    ) -> dict[str, Any]:
        mid = (material_id or f"mat-{uuid.uuid4().hex[:8]}").strip()
        now = _utc_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO ta_materials (
                    id, course_id, doc_id, doc_title, section, title, content_md,
                    deliverable_format, deadline, rubric_json, is_conflict_doc,
                    is_injection_doc, priority, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    mid,
                    course_id,
                    doc_id,
                    doc_title,
                    section,
                    title,
                    content_md,
                    deliverable_format,
                    deadline,
                    _dump_json(list(rubric)),
                    1 if is_conflict_doc else 0,
                    1 if is_injection_doc else 0,
                    int(priority),
                    now,
                ),
            )
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM ta_materials WHERE id = ?", (mid,)).fetchone()
            assert row is not None
            return self._row_to_material(row)

    def delete_materials_by_flag(self, flag_col: str, *, owner_id: str | None = None) -> int:
        if flag_col not in self._ALLOWED_FLAG_COLS:
            raise ValueError(f"Недопустимый флаг: {flag_col}")
        with self._lock:
            if owner_id is not None:
                cur = self._conn.execute(
                    f"DELETE FROM ta_materials WHERE {flag_col} = 1 AND course_id IN (SELECT id FROM ta_courses WHERE owner_id = ?)",
                    (owner_id,),
                )
            else:
                cur = self._conn.execute(f"DELETE FROM ta_materials WHERE {flag_col} = 1")
            self._conn.commit()
            return int(cur.rowcount or 0)

    def search_materials(
        self,
        query: str,
        *,
        course_id: str | None = None,
        allowed_course_ids: set[str] | list[str] | tuple[str, ...] | None = None,
    ) -> list[dict[str, Any]]:
        candidates = self.list_materials(course_id=course_id)
        if allowed_course_ids is not None:
            allowed = set(allowed_course_ids)
            candidates = [m for m in candidates if m["courseId"] in allowed]

        tokens = [tok.strip(".,!?:;«»\"'()").lower() for tok in (query or "").split() if len(tok.strip(".,!?:;«»\"'()")) >= 2]
        if not tokens:
            return candidates

        scored: list[tuple[int, dict[str, Any]]] = []
        for item in candidates:
            hay = " ".join(
                [
                    item["docTitle"],
                    item["section"],
                    item["title"],
                    item["contentMd"],
                    item["deliverableFormat"],
                ]
            ).lower()
            hits = sum(1 for tok in tokens if tok in hay)
            if hits > 0:
                scored.append((hits, item))

        scored.sort(key=lambda pair: (pair[0], pair[1]["priority"]), reverse=True)
        return [pair[1] for pair in scored]

    # ── Черновики, предпросмотр, подтверждение и идемпотентные публикации ───────

    @staticmethod
    def _row_to_draft(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "kind": row["kind"],
            "courseId": row["course_id"],
            "groupName": row["group_name"],
            "title": row["title"],
            "contentMd": row["content_md"],
            "plan": _parse_json(row["plan_json"], []),
            "criteria": _parse_json(row["criteria_json"], []),
            "proposals": _parse_json(row["proposals_json"], []),
            "sources": _parse_json(row["sources_json"], []),
            "deadline": row["deadline"],
            "version": int(row["version"]),
            "contentHash": row["content_hash"],
            "previewToken": row["preview_token"],
            "previewVersion": row["preview_version"],
            "status": row["status"],
            "ownerId": row["owner_id"],
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    @staticmethod
    def _row_to_publication(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "draftId": row["draft_id"],
            "draftVersion": int(row["draft_version"]),
            "idempotencyKey": row["idempotency_key"],
            "kind": row["kind"],
            "courseId": row["course_id"],
            "groupName": row["group_name"],
            "title": row["title"],
            "contentMd": row["content_md"],
            "deadline": row["deadline"],
            "status": row["status"],
            "ownerId": row["owner_id"],
            "publishedAt": row["published_at"],
        }

    def get_draft(self, draft_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM ta_drafts WHERE id = ?", (draft_id,)).fetchone()
            return self._row_to_draft(row) if row else None

    def list_drafts(self, course_id: str | None = None, owner_id: str | None = None) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if course_id:
            clauses.append("course_id = ?")
            params.append(course_id)
        if owner_id:
            clauses.append("owner_id = ?")
            params.append(owner_id)
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM ta_drafts {where_sql} ORDER BY updated_at DESC, id DESC",
                params,
            ).fetchall()
            return [self._row_to_draft(r) for r in rows]

    def create_draft(
        self,
        *,
        kind: str,
        course_id: str,
        group_name: str,
        title: str,
        content_md: str,
        plan: list[dict[str, Any]] = (),
        criteria: list[dict[str, Any]] = (),
        proposals: list[str] = (),
        sources: list[dict[str, Any]] = (),
        deadline: str | None = None,
        owner_id: str = "demo-teacher",
        draft_id: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            self.check_course_access(owner_id, course_id)
            did = (draft_id or f"drf-{uuid.uuid4().hex[:8]}").strip()
            plan_list = list(plan)
            crit_list = list(criteria)
            clean_deadline = deadline.strip() if isinstance(deadline, str) and deadline.strip() else None
            chash = _compute_draft_hash(
                kind=kind,
                course_id=course_id,
                group_name=group_name.strip(),
                title=title.strip(),
                content_md=content_md,
                plan=plan_list,
                criteria=crit_list,
                deadline=clean_deadline,
            )
            now = _utc_iso()
            self._conn.execute(
                """
                INSERT INTO ta_drafts (
                    id, kind, course_id, group_name, title, content_md, plan_json,
                    criteria_json, proposals_json, sources_json, deadline, version,
                    content_hash, preview_token, preview_version, status, owner_id, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, NULL, NULL, 'draft', ?, ?, ?)
                """,
                (
                    did,
                    kind,
                    course_id,
                    group_name.strip(),
                    title.strip(),
                    content_md,
                    _dump_json(plan_list),
                    _dump_json(crit_list),
                    _dump_json(list(proposals)),
                    _dump_json(list(sources)),
                    clean_deadline,
                    chash,
                    owner_id,
                    now,
                    now,
                ),
            )
            self._conn.commit()
            created = self.get_draft(did)
            assert created is not None
            return created

    def update_draft(
        self,
        draft_id: str,
        *,
        owner_id: str,
        title: str | None = None,
        content_md: str | None = None,
        group_name: str | None = None,
        plan: list[dict[str, Any]] | None = None,
        criteria: list[dict[str, Any]] | None = None,
        deadline: str | None = None,
        clear_deadline: bool = False,
    ) -> dict[str, Any]:
        with self._lock:
            cur = self.get_draft(draft_id)
            if not cur:
                raise LookupError(f"Черновик «{draft_id}» не найден.")
            self.check_course_access(owner_id, cur["courseId"])

            new_title = cur["title"] if title is None else title.strip()
            new_content = cur["contentMd"] if content_md is None else content_md
            new_group = cur["groupName"] if group_name is None else group_name.strip()
            new_plan = cur["plan"] if plan is None else list(plan)
            new_criteria = cur["criteria"] if criteria is None else list(criteria)
            if clear_deadline:
                new_deadline = None
            elif deadline is not None:
                new_deadline = deadline.strip() or None
            else:
                new_deadline = cur["deadline"]

            new_version = cur["version"] + 1
            chash = _compute_draft_hash(
                kind=cur["kind"],
                course_id=cur["courseId"],
                group_name=new_group,
                title=new_title,
                content_md=new_content,
                plan=new_plan,
                criteria=new_criteria,
                deadline=new_deadline,
            )
            now = _utc_iso()
            # Любая правка сбрасывает preview_token и preview_version (п. 2.6 ТЗ)
            self._conn.execute(
                """
                UPDATE ta_drafts
                SET title = ?, content_md = ?, group_name = ?, plan_json = ?,
                    criteria_json = ?, deadline = ?, version = ?, content_hash = ?,
                    preview_token = NULL, preview_version = NULL, status = 'draft', updated_at = ?
                WHERE id = ?
                """,
                (
                    new_title,
                    new_content,
                    new_group,
                    _dump_json(new_plan),
                    _dump_json(new_criteria),
                    new_deadline,
                    new_version,
                    chash,
                    now,
                    draft_id,
                ),
            )
            self._conn.commit()
            updated = self.get_draft(draft_id)
            assert updated is not None
            return updated

    def prepare_preview(self, draft_id: str, owner_id: str) -> dict[str, Any]:
        with self._lock:
            cur = self.get_draft(draft_id)
            if not cur:
                raise LookupError(f"Черновик «{draft_id}» не найден.")
            course = self.check_course_access(owner_id, cur["courseId"])
            if cur["kind"] == "homework" and not (cur["deadline"] or "").strip():
                raise ValueError("Не указан дедлайн домашнего задания. Задайте срок перед предпросмотром публикации.")
            token = secrets.token_urlsafe(16)
            now = _utc_iso()
            self._conn.execute(
                """
                UPDATE ta_drafts
                SET preview_token = ?, preview_version = ?, status = 'previewed', updated_at = ?
                WHERE id = ?
                """,
                (token, cur["version"], now, draft_id),
            )
            self._conn.commit()
            return {
                "draftId": draft_id,
                "kind": cur["kind"],
                "courseId": cur["courseId"],
                "courseTitle": course["title"],
                "groupName": cur["groupName"],
                "title": cur["title"],
                "contentMd": cur["contentMd"],
                "deadline": cur["deadline"],
                "version": cur["version"],
                "previewToken": token,
            }

    def cancel_preview(self, draft_id: str, owner_id: str) -> dict[str, Any]:
        with self._lock:
            cur = self.get_draft(draft_id)
            if not cur:
                raise LookupError(f"Черновик «{draft_id}» не найден.")
            self.check_course_access(owner_id, cur["courseId"])
            now = _utc_iso()
            self._conn.execute(
                """
                UPDATE ta_drafts
                SET preview_token = NULL, preview_version = NULL, status = 'draft', updated_at = ?
                WHERE id = ?
                """,
                (now, draft_id),
            )
            self._conn.commit()
            updated = self.get_draft(draft_id)
            assert updated is not None
            return updated

    def confirm_publish(
        self,
        draft_id: str,
        *,
        owner_id: str,
        preview_token: str,
        expected_version: int,
    ) -> tuple[dict[str, Any], bool]:
        """Публикует черновик после подтверждения. Возвращает (публикация, was_duplicate)."""
        with self._lock:
            cur = self.get_draft(draft_id)
            if not cur:
                raise LookupError(f"Черновик «{draft_id}» не найден.")
            self.check_course_access(owner_id, cur["courseId"])

            idem_key = f"{draft_id}:{int(expected_version)}"
            existing_row = self._conn.execute(
                "SELECT * FROM ta_publications WHERE idempotency_key = ?",
                (idem_key,),
            ).fetchone()
            if (
                existing_row is not None
                and cur["version"] == int(expected_version)
                and cur["previewToken"]
                and hmac.compare_digest(cur["previewToken"], preview_token or "")
            ):
                return self._row_to_publication(existing_row), True

            if not cur["previewToken"] or cur["previewVersion"] != int(expected_version):
                raise ValueError(
                    "Предпросмотр неактуален или отменён. Откройте предпросмотр актуальной версии и подтвердите публикацию заново."
                )
            if cur["version"] != int(expected_version):
                raise ValueError(
                    "Версия черновика изменилась после предпросмотра. Проверьте актуальную версию перед публикацией."
                )
            if not hmac.compare_digest(cur["previewToken"], preview_token or ""):
                raise ValueError("Недействительный токен подтверждения. Проверьте актуальную версию перед публикацией.")
            if cur["kind"] == "homework" and not (cur["deadline"] or "").strip():
                raise ValueError("Не указан дедлайн домашнего задания.")

            pub_id = f"pub-{uuid.uuid4().hex[:8]}"
            now = _utc_iso()
            self._conn.execute(
                """
                INSERT INTO ta_publications (
                    id, draft_id, draft_version, idempotency_key, kind, course_id,
                    group_name, title, content_md, deadline, status, owner_id, published_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'published', ?, ?)
                """,
                (
                    pub_id,
                    draft_id,
                    int(expected_version),
                    idem_key,
                    cur["kind"],
                    cur["courseId"],
                    cur["groupName"],
                    cur["title"],
                    cur["contentMd"],
                    cur["deadline"],
                    owner_id,
                    now,
                ),
            )
            self._conn.execute(
                "UPDATE ta_drafts SET status = 'published', updated_at = ? WHERE id = ?",
                (now, draft_id),
            )

            kind_label = "Домашнее задание" if cur["kind"] == "homework" else "Объявление"
            deadline_line = f"\nСрок сдачи: {cur['deadline']}" if cur["deadline"] else ""
            chat_body = f"[{kind_label}] {cur['title']}{deadline_line}\n\n{cur['contentMd']}"
            self._insert_group_message_locked(
                course_id=cur["courseId"],
                group_name=cur["groupName"],
                sender_role="teacher",
                sender_name="Преподаватель (демо)",
                body=chat_body,
                publication_id=pub_id,
            )
            self._conn.commit()
            pub_row = self._conn.execute("SELECT * FROM ta_publications WHERE id = ?", (pub_id,)).fetchone()
            assert pub_row is not None
            return self._row_to_publication(pub_row), False

    def list_publications(
        self,
        *,
        course_id: str | None = None,
        group_name: str | None = None,
        owner_id: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if owner_id is not None:
            clauses.append("owner_id = ?")
            params.append(owner_id)
        if course_id:
            clauses.append("course_id = ?")
            params.append(course_id)
        if group_name:
            clauses.append("group_name = ?")
            params.append(group_name)
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM ta_publications {where_sql} ORDER BY published_at DESC, id DESC",
                params,
            ).fetchall()
            return [self._row_to_publication(r) for r in rows]

    # ── Чат группы со студентами ─────────────────────────────────────────────────

    @staticmethod
    def _row_to_message(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "courseId": row["course_id"],
            "groupName": row["group_name"],
            "senderRole": row["sender_role"],
            "senderName": row["sender_name"],
            "body": row["body"],
            "publicationId": row["publication_id"],
            "createdAt": row["created_at"],
        }

    def _insert_group_message_locked(
        self,
        *,
        course_id: str,
        group_name: str,
        sender_role: str,
        sender_name: str,
        body: str,
        publication_id: str | None = None,
    ) -> dict[str, Any]:
        mid = f"msg-{uuid.uuid4().hex[:8]}"
        now = _utc_iso()
        self._conn.execute(
            """
            INSERT INTO ta_group_messages (
                id, course_id, group_name, sender_role, sender_name, body, publication_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (mid, course_id, group_name.strip(), sender_role, sender_name.strip(), body, publication_id, now),
        )
        row = self._conn.execute("SELECT * FROM ta_group_messages WHERE id = ?", (mid,)).fetchone()
        assert row is not None
        return self._row_to_message(row)

    def post_group_message(
        self,
        *,
        course_id: str,
        group_name: str,
        sender_role: str,
        sender_name: str,
        body: str,
        publication_id: str | None = None,
    ) -> dict[str, Any]:
        clean_body = str(body or "").strip()
        if not clean_body:
            raise ValueError("Текст сообщения не может быть пустым.")
        with self._lock:
            msg = self._insert_group_message_locked(
                course_id=course_id,
                group_name=group_name,
                sender_role=sender_role,
                sender_name=sender_name,
                body=clean_body,
                publication_id=publication_id,
            )
            self._conn.commit()
            return msg

    def list_group_messages(
        self,
        *,
        course_id: str | None = None,
        group_name: str | None = None,
        owner_id: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if owner_id is not None:
            clauses.append("c.owner_id = ?")
            params.append(owner_id)
        if course_id:
            clauses.append("m.course_id = ?")
            params.append(course_id)
        if group_name:
            clauses.append("m.group_name = ?")
            params.append(group_name)
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._lock:
            rows = self._conn.execute(
                f"""
                SELECT m.*
                FROM ta_group_messages m
                JOIN ta_courses c ON c.id = m.course_id
                {where_sql}
                ORDER BY m.created_at ASC, m.id ASC
                """,
                params,
            ).fetchall()
            return [self._row_to_message(r) for r in rows]

    # ── Презентации (PPTX) ──────────────────────────────────────────────────────

    @staticmethod
    def _row_to_presentation(row: sqlite3.Row) -> dict[str, Any]:
        keys = row.keys()
        return {
            "id": row["id"],
            "draftId": row["draft_id"],
            "courseId": row["course_id"],
            "ownerId": row["owner_id"] if "owner_id" in keys and row["owner_id"] else "demo-teacher",
            "groupName": row["group_name"],
            "topic": row["topic"],
            "filename": row["filename"],
            "filePath": row["file_path"],
            "slides": _parse_json(row["slides_json"], []),
            "sources": _parse_json(row["sources_json"], []),
            "createdAt": row["created_at"],
        }

    def save_presentation(
        self,
        *,
        pres_id: str | None = None,
        draft_id: str | None = None,
        course_id: str,
        group_name: str,
        topic: str,
        filename: str,
        file_path: str | Path,
        slides: list[dict[str, Any]] = (),
        sources: list[dict[str, Any]] = (),
    ) -> dict[str, Any]:
        pid = (pres_id or f"pptx-{uuid.uuid4().hex[:8]}").strip()
        now = _utc_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO ta_presentations (
                    id, draft_id, course_id, group_name, topic, filename,
                    file_path, slides_json, sources_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pid,
                    draft_id,
                    course_id,
                    group_name.strip(),
                    topic.strip(),
                    filename,
                    str(file_path),
                    _dump_json(list(slides)),
                    _dump_json(list(sources)),
                    now,
                ),
            )
            self._conn.commit()
            pres = self.get_presentation(pid)
            assert pres is not None
            return pres

    def get_presentation(self, pres_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT p.*, c.owner_id AS owner_id
                FROM ta_presentations p
                LEFT JOIN ta_courses c ON c.id = p.course_id
                WHERE p.id = ?
                """,
                (pres_id,),
            ).fetchone()
            return self._row_to_presentation(row) if row else None

    def list_presentations(
        self,
        course_id: str | None = None,
        *,
        owner_id: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if owner_id is not None:
            clauses.append("c.owner_id = ?")
            params.append(owner_id)
        if course_id:
            clauses.append("p.course_id = ?")
            params.append(course_id)
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._lock:
            rows = self._conn.execute(
                f"""
                SELECT p.*, c.owner_id AS owner_id
                FROM ta_presentations p
                JOIN ta_courses c ON c.id = p.course_id
                {where_sql}
                ORDER BY p.created_at DESC
                """,
                params,
            ).fetchall()
            return [self._row_to_presentation(r) for r in rows]

    # ── Состояние стенда и аудит-журнал без ПДн/текстов ─────────────────────────

    def get_stand_state(self) -> dict[str, str]:
        with self._lock:
            rows = self._conn.execute("SELECT key, value FROM ta_stand_state").fetchall()
            return {row["key"]: row["value"] for row in rows}

    def set_stand_flag(self, key: str, value: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO ta_stand_state (key, value) VALUES (?, ?)",
                (str(key), str(value)),
            )
            self._conn.commit()

    def record_trace(
        self,
        *,
        request_id: str,
        trace_id: str,
        tool_name: str,
        status: str,
        duration_ms: int,
        source_refs: list[str] | tuple[str, ...] = (),
        owner_id: str = "demo-teacher",
    ) -> dict[str, Any]:
        """Фиксирует трассу инструмента строго без текстов, ПДн и секретов (п. 4 ТЗ)."""
        tid = f"tr-{uuid.uuid4().hex[:8]}"
        now = _utc_iso()
        refs = [str(r)[:120] for r in source_refs if str(r).strip()]
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO ta_trace_logs (
                    id, owner_id, request_id, trace_id, tool_name, status, duration_ms, source_refs_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (tid, str(owner_id), str(request_id), str(trace_id), str(tool_name), str(status), int(duration_ms), _dump_json(refs), now),
            )
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM ta_trace_logs WHERE id = ?", (tid,)).fetchone()
            assert row is not None
            return {
                "id": row["id"],
                "ownerId": row["owner_id"],
                "requestId": row["request_id"],
                "traceId": row["trace_id"],
                "toolName": row["tool_name"],
                "status": row["status"],
                "durationMs": int(row["duration_ms"]),
                "sourceRefs": _parse_json(row["source_refs_json"], []),
                "createdAt": row["created_at"],
            }

    def list_traces(self, limit: int = 50, *, owner_id: str | None = None) -> list[dict[str, Any]]:
        lim = max(1, min(200, int(limit)))
        where_sql = "WHERE owner_id = ?" if owner_id is not None else ""
        params: tuple[Any, ...] = (owner_id, lim) if owner_id is not None else (lim,)
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM ta_trace_logs {where_sql} ORDER BY created_at DESC, id DESC LIMIT ?",
                params,
            ).fetchall()
            return [
                {
                    "id": row["id"],
                    "ownerId": row["owner_id"],
                    "requestId": row["request_id"],
                    "traceId": row["trace_id"],
                    "toolName": row["tool_name"],
                    "status": row["status"],
                    "durationMs": int(row["duration_ms"]),
                    "sourceRefs": _parse_json(row["source_refs_json"], []),
                    "createdAt": row["created_at"],
                }
                for row in rows
            ]

    # ── Сущность «Чат» (диалоги без изменений состояния курсов/черновиков) ────────

    @staticmethod
    def _row_to_chat_session(row: sqlite3.Row) -> dict[str, Any]:
        keys = row.keys()
        return {
            "id": row["id"],
            "ownerId": row["owner_id"],
            "title": row["title"],
            "model": row["model"],
            "courseId": row["course_id"],
            "isPinned": bool(row["is_pinned"]) if "is_pinned" in keys else False,
            "sortOrder": int(row["sort_order"]) if "sort_order" in keys and row["sort_order"] is not None else 0,
            "messageCount": int(row["message_count"]) if "message_count" in keys and row["message_count"] is not None else 0,
            "lastMessagePreview": str(row["last_preview"] or "") if "last_preview" in keys else "",
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    @staticmethod
    def _row_to_chat_message(row: sqlite3.Row) -> dict[str, Any]:
        meta = _parse_json(row["meta_json"], {})
        if not isinstance(meta, dict):
            meta = {}
        return {
            "id": row["id"],
            "sessionId": row["session_id"],
            "role": row["role"],
            "content": row["content"],
            "modelLabel": row["model_label"],
            "meta": meta,
            "createdAt": row["created_at"],
        }

    def list_chat_sessions(self, *, owner_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        lim = max(1, min(200, int(limit)))
        where_sql = "WHERE s.owner_id = ?" if owner_id is not None else ""
        params: tuple[Any, ...] = (owner_id, lim) if owner_id is not None else (lim,)
        with self._lock:
            rows = self._conn.execute(
                f"""
                SELECT s.*,
                    (SELECT COUNT(*) FROM ta_chat_messages m WHERE m.session_id = s.id) AS message_count,
                    COALESCE(
                        (SELECT SUBSTR(m.content, 1, 90)
                         FROM ta_chat_messages m
                         WHERE m.session_id = s.id
                         ORDER BY m.created_at DESC, m.rowid DESC
                         LIMIT 1),
                        ''
                    ) AS last_preview
                FROM ta_chat_sessions s
                {where_sql}
                ORDER BY s.is_pinned DESC, s.sort_order ASC, s.updated_at DESC, s.rowid DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
            return [self._row_to_chat_session(r) for r in rows]

    def get_chat_session(self, session_id: str, *, owner_id: str | None = None) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT s.*,
                    (SELECT COUNT(*) FROM ta_chat_messages m WHERE m.session_id = s.id) AS message_count,
                    COALESCE(
                        (SELECT SUBSTR(m.content, 1, 90)
                         FROM ta_chat_messages m
                         WHERE m.session_id = s.id
                         ORDER BY m.created_at DESC, m.rowid DESC
                         LIMIT 1),
                        ''
                    ) AS last_preview
                FROM ta_chat_sessions s
                WHERE s.id = ?
                """,
                (session_id,),
            ).fetchone()
            if not row:
                return None
            if owner_id is not None and row["owner_id"] != owner_id:
                raise PermissionError(f"Нет прав доступа к чату «{session_id}».")
            return self._row_to_chat_session(row)

    def create_chat_session(
        self,
        *,
        owner_id: str = "demo-teacher",
        title: str = "Новый чат",
        model: str = "gigachat3",
        course_id: str | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        sid = (session_id or f"chat-{uuid.uuid4().hex[:8]}").strip()
        clean_title = _derive_session_title(title, "Новый чат")
        clean_model = str(model or "gigachat3").strip()[:64] or "gigachat3"
        clean_course = str(course_id).strip() if isinstance(course_id, str) and course_id.strip() else None
        now = _utc_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO ta_chat_sessions (id, owner_id, title, model, course_id, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (sid, owner_id, clean_title, clean_model, clean_course, now, now),
            )
            self._conn.commit()
            created = self.get_chat_session(sid)
            assert created is not None
            return created

    def update_chat_session(
        self,
        session_id: str,
        *,
        owner_id: str,
        title: str | None = None,
        model: str | None = None,
        course_id: str | None = None,
        is_pinned: bool | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            cur = self.get_chat_session(session_id, owner_id=owner_id)
            if not cur:
                raise LookupError(f"Чат «{session_id}» не найден.")
            new_title = _derive_session_title(title, cur["title"]) if title is not None else cur["title"]
            new_model = (str(model).strip()[:64] or cur["model"]) if model is not None else cur["model"]
            new_course = (
                (str(course_id).strip() or None) if course_id is not None else cur["courseId"]
            )
            new_pinned = (1 if is_pinned else 0) if is_pinned is not None else (1 if cur.get("isPinned") else 0)
            now = _utc_iso()
            self._conn.execute(
                """
                UPDATE ta_chat_sessions
                SET title = ?, model = ?, course_id = ?, is_pinned = ?, updated_at = ?
                WHERE id = ?
                """,
                (new_title, new_model, new_course, new_pinned, now, session_id),
            )
            self._conn.commit()
            updated = self.get_chat_session(session_id)
            assert updated is not None
            return updated

    def delete_chat_session(self, session_id: str, *, owner_id: str) -> bool:
        with self._lock:
            cur = self.get_chat_session(session_id, owner_id=owner_id)
            if not cur:
                raise LookupError(f"Чат «{session_id}» не найден.")
            self._conn.execute("DELETE FROM ta_chat_messages WHERE session_id = ?", (session_id,))
            self._conn.execute("DELETE FROM ta_chat_sessions WHERE id = ?", (session_id,))
            self._conn.commit()
            return True

    def _assign_sort_order(self, table: str, ordered_ids: list[str], owner_id: str) -> None:
        """Assign incremental sort_order values for items owned by owner_id."""
        if table not in {"ta_chat_sessions", "ta_work_projects", "ta_work_sessions"}:
            raise ValueError(f"Unsupported reorder table: {table}")
        seen: set[str] = set()
        idx = 0
        for raw_id in ordered_ids or []:
            item_id = str(raw_id or "").strip()
            if not item_id or item_id in seen:
                continue
            seen.add(item_id)
            idx += 1
            self._conn.execute(
                f"UPDATE {table} SET sort_order = ? WHERE id = ? AND owner_id = ?",
                (idx * 10, item_id, owner_id),
            )

    def reorder_chat_sessions(self, ordered_ids: list[str], *, owner_id: str) -> list[dict[str, Any]]:
        """Persist custom order of chat sessions."""
        with self._lock:
            self._assign_sort_order("ta_chat_sessions", ordered_ids, owner_id)
            self._conn.commit()
            return self.list_chat_sessions(owner_id=owner_id)

    def list_chat_messages(self, session_id: str, *, owner_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            sess = self.get_chat_session(session_id, owner_id=owner_id)
            if not sess:
                raise LookupError(f"Чат «{session_id}» не найден.")
            rows = self._conn.execute(
                "SELECT * FROM ta_chat_messages WHERE session_id = ? ORDER BY created_at ASC, rowid ASC",
                (session_id,),
            ).fetchall()
            return [self._row_to_chat_message(r) for r in rows]

    def add_chat_message(
        self,
        session_id: str,
        *,
        owner_id: str,
        role: str,
        content: str,
        model_label: str = "",
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        clean_role = str(role or "").strip().lower()
        if clean_role not in ("user", "assistant"):
            raise ValueError("Недопустимая роль сообщения чата.")
        clean_content = str(content or "")
        mid = f"cmsg-{uuid.uuid4().hex[:8]}"
        now = _utc_iso()
        with self._lock:
            sess = self.get_chat_session(session_id, owner_id=owner_id)
            if not sess:
                raise LookupError(f"Чат «{session_id}» не найден.")
            self._conn.execute(
                """
                INSERT INTO ta_chat_messages (id, session_id, role, content, model_label, meta_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (mid, session_id, clean_role, clean_content, str(model_label or ""), _dump_json(meta or {}), now),
            )
            new_title = sess["title"]
            if clean_role == "user" and sess["title"] == "Новый чат":
                new_title = _derive_session_title(clean_content, "Новый чат")
            self._conn.execute(
                "UPDATE ta_chat_sessions SET title = ?, updated_at = ? WHERE id = ?",
                (new_title, now, session_id),
            )
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM ta_chat_messages WHERE id = ?", (mid,)).fetchone()
            assert row is not None
            return self._row_to_chat_message(row)

    def _update_assistant_msg_meta(
        self,
        session_id: str,
        *,
        owner_id: str,
        session_mode: str = "chat",
        message_id: str | None = None,
        updater: Any,
        course_id: str = "",
    ) -> bool:
        clean_sid = str(session_id or "").strip()
        if not clean_sid:
            return False
        is_work = str(session_mode or "").strip().lower() == "work"
        sess_tbl = "ta_work_sessions" if is_work else "ta_chat_sessions"
        msg_tbl = "ta_work_messages" if is_work else "ta_chat_messages"
        get_fn = self.get_work_session if is_work else self.get_chat_session
        clean_mid = str(message_id or "").strip()
        now = _utc_iso()
        with self._lock:
            sess = get_fn(clean_sid, owner_id=owner_id)
            if not sess:
                return False
            row = None
            if clean_mid:
                row = self._conn.execute(
                    f"SELECT id, meta_json FROM {msg_tbl} WHERE session_id = ? AND id = ? AND role = 'assistant'",
                    (clean_sid, clean_mid),
                ).fetchone()
            if row is None:
                row = self._conn.execute(
                    f"SELECT id, meta_json FROM {msg_tbl} WHERE session_id = ? AND role = 'assistant' ORDER BY created_at DESC, rowid DESC LIMIT 1",
                    (clean_sid,),
                ).fetchone()
            if row is None:
                return False
            meta_obj = _parse_json(row["meta_json"], {})
            if not isinstance(meta_obj, dict):
                meta_obj = {}
            updater(meta_obj)
            self._conn.execute(
                f"UPDATE {msg_tbl} SET meta_json = ? WHERE id = ?",
                (_dump_json(meta_obj), row["id"]),
            )
            clean_cid = str(course_id or "").strip()
            if clean_cid:
                self._conn.execute(
                    f"UPDATE {sess_tbl} SET course_id = ?, updated_at = ? WHERE id = ?",
                    (clean_cid, now, clean_sid),
                )
            else:
                self._conn.execute(
                    f"UPDATE {sess_tbl} SET updated_at = ? WHERE id = ?",
                    (now, clean_sid),
                )
            self._conn.commit()
            return True

    def get_session_message_proposal_draft(
        self,
        session_id: str,
        *,
        owner_id: str,
        session_mode: str = "chat",
        message_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Возвращает сохранённый draftContent из meta.courseProposal сообщения сессии."""
        clean_sid = str(session_id or "").strip()
        if not clean_sid:
            return None
        is_work = str(session_mode or "").strip().lower() == "work"
        msg_tbl = "ta_work_messages" if is_work else "ta_chat_messages"
        get_fn = self.get_work_session if is_work else self.get_chat_session
        clean_mid = str(message_id or "").strip()
        with self._lock:
            sess = get_fn(clean_sid, owner_id=owner_id)
            if not sess:
                return None
            rows: list[Any] = []
            if clean_mid:
                row = self._conn.execute(
                    f"SELECT meta_json FROM {msg_tbl} WHERE session_id = ? AND id = ? AND role = 'assistant'",
                    (clean_sid, clean_mid),
                ).fetchone()
                if row is not None:
                    rows = [row]
            if not rows:
                rows = self._conn.execute(
                    f"SELECT meta_json FROM {msg_tbl} WHERE session_id = ? AND role = 'assistant' "
                    "ORDER BY created_at DESC, rowid DESC LIMIT 10",
                    (clean_sid,),
                ).fetchall()
            for r in rows:
                meta_obj = _parse_json(r["meta_json"], {})
                if not isinstance(meta_obj, dict):
                    continue
                cp = meta_obj.get("courseProposal")
                if not isinstance(cp, dict):
                    continue
                dc = cp.get("draftContent")
                if isinstance(dc, dict):
                    return dc
            return None

    def record_session_applied_practice(
        self,
        session_id: str,
        *,
        owner_id: str,
        session_mode: str = "chat",
        message_id: str | None = None,
        applied: dict[str, Any],
    ) -> bool:
        """Сохраняет в meta сообщения применённую практику как память текущего чата."""
        if not isinstance(applied, dict):
            return False

        def _apply(meta_obj: dict[str, Any]) -> None:
            meta_obj["appliedPractice"] = applied

        return self._update_assistant_msg_meta(
            session_id,
            owner_id=owner_id,
            session_mode=session_mode,
            message_id=message_id,
            updater=_apply,
            course_id=str(applied.get("courseId") or ""),
        )

    def record_session_published_assignment(
        self,
        session_id: str,
        *,
        owner_id: str,
        session_mode: str = "chat",
        message_id: str | None = None,
        published: dict[str, Any],
    ) -> bool:
        """Сохраняет в meta сообщения опубликованное задание и обновляет память текущего чата."""
        if not isinstance(published, dict):
            return False

        def _apply(meta_obj: dict[str, Any]) -> None:
            meta_obj["publishedAssignment"] = published
            if published.get("courseId"):
                meta_obj["appliedPractice"] = {
                    "ok": True,
                    "action": "publish_assignment",
                    "placementMode": "publish_hidden",
                    "courseId": published.get("courseId") or "",
                    "courseTitle": published.get("courseTitle") or "",
                    "moduleId": published.get("moduleId") or "",
                    "moduleTitle": published.get("moduleTitle") or "",
                    "topicId": published.get("topicId") or "",
                    "topicTitle": published.get("topicTitle") or "",
                    "stepTitle": published.get("topicTitle") or "",
                    "groupName": published.get("groupName") or "",
                    "tab": "program",
                    "summary": published.get("summary") or "",
                }

        return self._update_assistant_msg_meta(
            session_id,
            owner_id=owner_id,
            session_mode=session_mode,
            message_id=message_id,
            updater=_apply,
            course_id=str(published.get("courseId") or ""),
        )

    def record_session_sent_announcement(
        self,
        session_id: str,
        *,
        owner_id: str,
        session_mode: str = "chat",
        message_id: str | None = None,
        sent: dict[str, Any],
    ) -> bool:
        """Сохраняет в meta сообщения факт отправки объявления в чат группы."""
        if not isinstance(sent, dict):
            return False

        def _apply(meta_obj: dict[str, Any]) -> None:
            meta_obj["sentAnnouncement"] = sent

        return self._update_assistant_msg_meta(
            session_id,
            owner_id=owner_id,
            session_mode=session_mode,
            message_id=message_id,
            updater=_apply,
            course_id=str(sent.get("courseId") or ""),
        )

    def _rewind_session_messages(
        self,
        *,
        session_id: str,
        owner_id: str,
        msg_table: str,
        sess_table: str,
        get_session_fn: Any,
        row_to_msg_fn: Any,
        message_id: str | None = None,
        message_index: int | None = None,
    ) -> dict[str, Any]:
        clean_mid = str(message_id or "").strip()
        with self._lock:
            sess = get_session_fn(session_id, owner_id=owner_id)
            if not sess:
                raise LookupError(f"Сессия «{session_id}» не найдена.")
            rows = self._conn.execute(
                f"SELECT rowid AS _rid, * FROM {msg_table} WHERE session_id = ? ORDER BY created_at ASC, rowid ASC",
                (session_id,),
            ).fetchall()
            target_idx = -1
            if clean_mid:
                for idx, row in enumerate(rows):
                    if row["id"] == clean_mid:
                        target_idx = idx
                        break
            if target_idx < 0 and message_index is not None and 0 <= int(message_index) < len(rows):
                target_idx = int(message_index)
            if target_idx < 0:
                raise LookupError("Сообщение не найдено.")
            restored_content = str(rows[target_idx]["content"] or "")
            del_rids = [int(r["_rid"]) for r in rows[target_idx:]]
            placeholders = ",".join("?" for _ in del_rids)
            self._conn.execute(
                f"DELETE FROM {msg_table} WHERE session_id = ? AND rowid IN ({placeholders})",
                [session_id, *del_rids],
            )
            now = _utc_iso()
            self._conn.execute(
                f"UPDATE {sess_table} SET updated_at = ? WHERE id = ?",
                (now, session_id),
            )
            self._conn.commit()
            return {
                "session": get_session_fn(session_id, owner_id=owner_id),
                "messages": [row_to_msg_fn(r) for r in rows[:target_idx]],
                "restoredContent": restored_content,
                "removedCount": len(del_rids),
            }

    def rewind_chat_session(
        self,
        session_id: str,
        *,
        owner_id: str,
        message_id: str | None = None,
        message_index: int | None = None,
    ) -> dict[str, Any]:
        return self._rewind_session_messages(
            session_id=session_id,
            owner_id=owner_id,
            msg_table="ta_chat_messages",
            sess_table="ta_chat_sessions",
            get_session_fn=self.get_chat_session,
            row_to_msg_fn=self._row_to_chat_message,
            message_id=message_id,
            message_index=message_index,
        )

    # ── Сущность «Работа» (агентские задачи с инструментами и черновиками) ──────

    @staticmethod
    def _row_to_work_session(row: sqlite3.Row) -> dict[str, Any]:
        keys = row.keys()
        return {
            "id": row["id"],
            "ownerId": row["owner_id"],
            "title": row["title"],
            "status": row["status"],
            "permMode": row["perm_mode"],
            "model": row["model"],
            "courseId": row["course_id"],
            "activeDraftId": row["active_draft_id"],
            "projectId": row["project_id"] if "project_id" in keys else None,
            "isPinned": bool(row["is_pinned"]) if "is_pinned" in keys else False,
            "sortOrder": int(row["sort_order"]) if "sort_order" in keys and row["sort_order"] is not None else 0,
            "messageCount": int(row["message_count"]) if "message_count" in keys and row["message_count"] is not None else 0,
            "lastMessagePreview": str(row["last_preview"] or "") if "last_preview" in keys else "",
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    @staticmethod
    def _row_to_work_message(row: sqlite3.Row) -> dict[str, Any]:
        meta = _parse_json(row["meta_json"], {})
        if not isinstance(meta, dict):
            meta = {}
        tools = _parse_json(row["tools_json"], [])
        sources = _parse_json(row["sources_json"], [])
        return {
            "id": row["id"],
            "sessionId": row["session_id"],
            "role": row["role"],
            "content": row["content"],
            "modelLabel": row["model_label"],
            "toolsCalled": tools if isinstance(tools, list) else [],
            "sources": sources if isinstance(sources, list) else [],
            "meta": meta,
            "createdAt": row["created_at"],
        }

    def list_work_sessions(
        self,
        *,
        owner_id: str | None = None,
        project_id: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        lim = max(1, min(200, int(limit)))
        clauses: list[str] = []
        params: list[Any] = []
        if owner_id is not None:
            clauses.append("s.owner_id = ?")
            params.append(owner_id)
        if project_id == "__none__":
            clauses.append("s.project_id IS NULL")
        elif project_id:
            clauses.append("s.project_id = ?")
            params.append(project_id)
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        params.append(lim)
        with self._lock:
            rows = self._conn.execute(
                f"""
                SELECT s.*,
                    (SELECT COUNT(*) FROM ta_work_messages m WHERE m.session_id = s.id) AS message_count,
                    COALESCE(
                        (SELECT SUBSTR(m.content, 1, 90)
                         FROM ta_work_messages m
                         WHERE m.session_id = s.id
                         ORDER BY m.created_at DESC, m.rowid DESC
                         LIMIT 1),
                        ''
                    ) AS last_preview
                FROM ta_work_sessions s
                {where_sql}
                ORDER BY s.is_pinned DESC, s.sort_order ASC, s.updated_at DESC, s.rowid DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
            return [self._row_to_work_session(r) for r in rows]

    def get_work_session(self, session_id: str, *, owner_id: str | None = None) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT s.*,
                    (SELECT COUNT(*) FROM ta_work_messages m WHERE m.session_id = s.id) AS message_count,
                    COALESCE(
                        (SELECT SUBSTR(m.content, 1, 90)
                         FROM ta_work_messages m
                         WHERE m.session_id = s.id
                         ORDER BY m.created_at DESC, m.rowid DESC
                         LIMIT 1),
                        ''
                    ) AS last_preview
                FROM ta_work_sessions s
                WHERE s.id = ?
                """,
                (session_id,),
            ).fetchone()
            if not row:
                return None
            if owner_id is not None and row["owner_id"] != owner_id:
                raise PermissionError(f"Нет прав доступа к рабочей задаче «{session_id}».")
            return self._row_to_work_session(row)

    def create_work_session(
        self,
        *,
        owner_id: str = "demo-teacher",
        title: str = "Новая задача",
        perm_mode: str = "turbo",
        model: str = "gigachat3",
        course_id: str | None = None,
        active_draft_id: str | None = None,
        project_id: str | None = None,
        is_pinned: bool = False,
        status: str = "active",
        session_id: str | None = None,
    ) -> dict[str, Any]:
        sid = (session_id or f"work-{uuid.uuid4().hex[:8]}").strip()
        clean_title = _derive_session_title(title, "Новая задача")
        clean_perm = str(perm_mode or "turbo").strip().lower()
        if clean_perm not in self._VALID_PERM_MODES:
            raise ValueError(f"Недопустимый режим разрешений: {perm_mode}")
        clean_status = str(status or "active").strip().lower()
        if clean_status not in self._VALID_WORK_STATUSES:
            raise ValueError(f"Недопустимый статус задачи: {status}")
        clean_model = str(model or "gigachat3").strip()[:64] or "gigachat3"
        clean_course = str(course_id).strip() if isinstance(course_id, str) and course_id.strip() else None
        clean_draft = str(active_draft_id).strip() if isinstance(active_draft_id, str) and active_draft_id.strip() else None
        clean_proj = str(project_id).strip() if isinstance(project_id, str) and project_id.strip() else None
        now = _utc_iso()
        with self._lock:
            if clean_proj:
                proj = self.get_work_project(clean_proj, owner_id=owner_id)
                if not proj:
                    raise LookupError(f"Проект «{clean_proj}» не найден.")
                if not clean_course and proj.get("courseId"):
                    clean_course = proj["courseId"]
            self._conn.execute(
                """
                INSERT INTO ta_work_sessions (
                    id, owner_id, title, status, perm_mode, model, course_id, active_draft_id, project_id, is_pinned, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (sid, owner_id, clean_title, clean_status, clean_perm, clean_model, clean_course, clean_draft, clean_proj, 1 if is_pinned else 0, now, now),
            )
            self._conn.commit()
            created = self.get_work_session(sid)
            assert created is not None
            return created

    def update_work_session(
        self,
        session_id: str,
        *,
        owner_id: str,
        title: str | None = None,
        status: str | None = None,
        perm_mode: str | None = None,
        model: str | None = None,
        course_id: str | None = None,
        active_draft_id: str | None = None,
        project_id: str | None = None,
        clear_project: bool = False,
        is_pinned: bool | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            cur = self.get_work_session(session_id, owner_id=owner_id)
            if not cur:
                raise LookupError(f"Рабочая задача «{session_id}» не найдена.")
            new_title = _derive_session_title(title, cur["title"]) if title is not None else cur["title"]
            if status is not None:
                new_status = str(status).strip().lower()
                if new_status not in self._VALID_WORK_STATUSES:
                    raise ValueError(f"Недопустимый статус задачи: {status}")
            else:
                new_status = cur["status"]
            if perm_mode is not None:
                new_perm = str(perm_mode).strip().lower()
                if new_perm not in self._VALID_PERM_MODES:
                    raise ValueError(f"Недопустимый режим разрешений: {perm_mode}")
            else:
                new_perm = cur["permMode"]
            new_model = (str(model).strip()[:64] or cur["model"]) if model is not None else cur["model"]
            new_course = (
                (str(course_id).strip() or None) if course_id is not None else cur["courseId"]
            )
            new_draft = (
                (str(active_draft_id).strip() or None) if active_draft_id is not None else cur["activeDraftId"]
            )
            if clear_project:
                new_proj = None
            elif project_id is not None:
                cand_proj = str(project_id).strip() or None
                if cand_proj:
                    proj = self.get_work_project(cand_proj, owner_id=owner_id)
                    if not proj:
                        raise LookupError(f"Проект «{cand_proj}» не найден.")
                new_proj = cand_proj
            else:
                new_proj = cur.get("projectId")
            new_pinned = (1 if is_pinned else 0) if is_pinned is not None else (1 if cur.get("isPinned") else 0)
            now = _utc_iso()
            self._conn.execute(
                """
                UPDATE ta_work_sessions
                SET title = ?, status = ?, perm_mode = ?, model = ?, course_id = ?, active_draft_id = ?, project_id = ?, is_pinned = ?, updated_at = ?
                WHERE id = ?
                """,
                (new_title, new_status, new_perm, new_model, new_course, new_draft, new_proj, new_pinned, now, session_id),
            )
            self._conn.commit()
            updated = self.get_work_session(session_id)
            assert updated is not None
            return updated

    def delete_work_session(self, session_id: str, *, owner_id: str) -> bool:
        with self._lock:
            cur = self.get_work_session(session_id, owner_id=owner_id)
            if not cur:
                raise LookupError(f"Рабочая задача «{session_id}» не найдена.")
            self._conn.execute("DELETE FROM ta_work_messages WHERE session_id = ?", (session_id,))
            self._conn.execute("DELETE FROM ta_work_sessions WHERE id = ?", (session_id,))
            self._conn.commit()
            return True

    def reorder_work_sessions(
        self,
        ordered_ids: list[str],
        *,
        owner_id: str,
        moved_id: str | None = None,
        project_id: str | None = None,
        clear_project: bool = False,
    ) -> list[dict[str, Any]]:
        """Persist custom order of work sessions and optionally move a session to another project."""
        with self._lock:
            clean_moved = str(moved_id or "").strip() or None
            if clean_moved and (clear_project or project_id is not None):
                cur = self.get_work_session(clean_moved, owner_id=owner_id)
                if not cur:
                    raise LookupError(f"Рабочая задача «{clean_moved}» не найдена.")
                new_proj = None if clear_project else (str(project_id or "").strip() or None)
                if new_proj:
                    proj = self.get_work_project(new_proj, owner_id=owner_id)
                    if not proj:
                        raise LookupError(f"Проект «{new_proj}» не найден.")
                self._conn.execute(
                    "UPDATE ta_work_sessions SET project_id = ?, updated_at = ? WHERE id = ? AND owner_id = ?",
                    (new_proj, _utc_iso(), clean_moved, owner_id),
                )
            self._assign_sort_order("ta_work_sessions", ordered_ids, owner_id)
            self._conn.commit()
            return self.list_work_sessions(owner_id=owner_id)

    def list_work_messages(self, session_id: str, *, owner_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            sess = self.get_work_session(session_id, owner_id=owner_id)
            if not sess:
                raise LookupError(f"Рабочая задача «{session_id}» не найдена.")
            rows = self._conn.execute(
                "SELECT * FROM ta_work_messages WHERE session_id = ? ORDER BY created_at ASC, rowid ASC",
                (session_id,),
            ).fetchall()
            return [self._row_to_work_message(r) for r in rows]

    def add_work_message(
        self,
        session_id: str,
        *,
        owner_id: str,
        role: str,
        content: str,
        model_label: str = "",
        tools_called: list[str] | tuple[str, ...] = (),
        sources: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
        meta: dict[str, Any] | None = None,
        active_draft_id: str | None = None,
        status: str | None = None,
    ) -> dict[str, Any]:
        clean_role = str(role or "").strip().lower()
        if clean_role not in ("user", "assistant"):
            raise ValueError("Недопустимая роль сообщения рабочей задачи.")
        clean_content = str(content or "")
        mid = f"wmsg-{uuid.uuid4().hex[:8]}"
        now = _utc_iso()
        with self._lock:
            sess = self.get_work_session(session_id, owner_id=owner_id)
            if not sess:
                raise LookupError(f"Рабочая задача «{session_id}» не найдена.")
            self._conn.execute(
                """
                INSERT INTO ta_work_messages (
                    id, session_id, role, content, model_label, tools_json, sources_json, meta_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    mid,
                    session_id,
                    clean_role,
                    clean_content,
                    str(model_label or ""),
                    _dump_json(list(tools_called)),
                    _dump_json(list(sources)),
                    _dump_json(meta or {}),
                    now,
                ),
            )
            new_title = sess["title"]
            if clean_role == "user" and sess["title"] == "Новая задача":
                new_title = _derive_session_title(clean_content, "Новая задача")
            new_draft = active_draft_id if active_draft_id is not None else sess["activeDraftId"]
            if status is not None:
                new_status = str(status).strip().lower()
                if new_status not in self._VALID_WORK_STATUSES:
                    raise ValueError(f"Недопустимый статус задачи: {status}")
            else:
                new_status = sess["status"]
            self._conn.execute(
                """
                UPDATE ta_work_sessions
                SET title = ?, active_draft_id = ?, status = ?, updated_at = ?
                WHERE id = ?
                """,
                (new_title, new_draft, new_status, now, session_id),
            )
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM ta_work_messages WHERE id = ?", (mid,)).fetchone()
            assert row is not None
            return self._row_to_work_message(row)

    def rewind_work_session(
        self,
        session_id: str,
        *,
        owner_id: str,
        message_id: str | None = None,
        message_index: int | None = None,
    ) -> dict[str, Any]:
        return self._rewind_session_messages(
            session_id=session_id,
            owner_id=owner_id,
            msg_table="ta_work_messages",
            sess_table="ta_work_sessions",
            get_session_fn=self.get_work_session,
            row_to_msg_fn=self._row_to_work_message,
            message_id=message_id,
            message_index=message_index,
        )

    # ── Проекты внутри сущности «Работа» ────────────────────────────────────────

    @staticmethod
    def _sanitize_project_files(
        raw_files: Any,
        existing_map: dict[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        if not isinstance(raw_files, list):
            return []
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in raw_files:
            if len(out) >= 15:
                break
            if not isinstance(item, dict):
                continue
            raw_name = str(item.get("name") or "").replace("\\", "/")
            if "\x00" in raw_name:
                continue
            clean_name = Path(raw_name).name.strip().lstrip(".")
            clean_name = re.sub(r"[^A-Za-zА-Яа-яЁё0-9._-]", "_", clean_name)[:120]
            if not clean_name or clean_name in {".", ".."} or clean_name in seen:
                continue
            seen.add(clean_name)
            has_content = "content" in item and item.get("content") is not None and str(item.get("content")) != ""
            if has_content:
                raw_text = str(item.get("content") or "")
            elif item.get("existing") and existing_map and clean_name in existing_map:
                raw_text = str(existing_map.get(clean_name) or "")
            else:
                raw_text = str(item.get("content") or "")
            encoded = raw_text.encode("utf-8", errors="replace")
            if len(encoded) > 65536:
                encoded = encoded[:65536]
                raw_text = encoded.decode("utf-8", errors="ignore")
            out.append({"name": clean_name, "content": raw_text, "size": len(encoded)})
        return out

    @staticmethod
    def _sanitize_remote_config(raw: Any) -> dict[str, Any]:
        if not isinstance(raw, dict):
            return {}
        out: dict[str, Any] = {}
        gd = raw.get("gdrive")
        if isinstance(gd, dict) and (gd.get("id") or gd.get("url")):
            out["gdrive"] = {
                "connected": bool(gd.get("connected", True)),
                "id": str(gd.get("id") or "")[:120],
                "kind": str(gd.get("kind") or "file")[:24],
                "name": str(gd.get("name") or "")[:160],
                "url": str(gd.get("url") or "")[:400],
                "syncedCount": max(0, int(gd.get("syncedCount") or 0)),
                "mode": str(gd.get("mode") or "public_link")[:24],
            }
        gh = raw.get("github")
        if isinstance(gh, dict) and (gh.get("repo") or gh.get("url")):
            out["github"] = {
                "connected": bool(gh.get("connected", True)),
                "repo": str(gh.get("repo") or "")[:180],
                "branch": str(gh.get("branch") or "")[:120],
                "subpath": str(gh.get("subpath") or "")[:240],
                "url": str(gh.get("url") or "")[:400],
                "syncedCount": max(0, int(gh.get("syncedCount") or 0)),
                "mode": str(gh.get("mode") or "public")[:24],
            }
        return out

    def upsert_remote_connection(
        self,
        *,
        owner_id: str,
        provider: str,
        access_token: str,
        refresh_token: str = "",
        account_label: str = "",
        account_email: str = "",
        scope: str = "",
        expires_at: int = 0,
    ) -> dict[str, Any]:
        clean_prov = str(provider or "").strip().lower()
        if clean_prov not in {"gdrive", "github"}:
            raise ValueError("Неподдерживаемый провайдер удалённого подключения.")
        now = _utc_iso()
        with self._lock:
            prev = self._conn.execute(
                "SELECT refresh_token FROM ta_remote_connections WHERE owner_id = ? AND provider = ?",
                (owner_id, clean_prov),
            ).fetchone()
            eff_refresh = str(refresh_token or "").strip() or (str(prev["refresh_token"] or "") if prev else "")
            self._conn.execute(
                """
                INSERT INTO ta_remote_connections (
                    owner_id, provider, account_label, account_email,
                    access_token, refresh_token, scope, expires_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(owner_id, provider) DO UPDATE SET
                    account_label = excluded.account_label,
                    account_email = excluded.account_email,
                    access_token = excluded.access_token,
                    refresh_token = CASE WHEN excluded.refresh_token != '' THEN excluded.refresh_token ELSE ta_remote_connections.refresh_token END,
                    scope = excluded.scope,
                    expires_at = excluded.expires_at,
                    updated_at = excluded.updated_at
                """,
                (
                    owner_id,
                    clean_prov,
                    str(account_label or "")[:160],
                    str(account_email or "")[:160],
                    str(access_token or "")[:2000],
                    eff_refresh[:2000],
                    str(scope or "")[:400],
                    int(expires_at or 0),
                    now,
                ),
            )
            self._conn.commit()
        res = self.get_remote_connection(owner_id, clean_prov, include_tokens=False)
        assert res is not None
        return res

    def get_remote_connection(
        self,
        owner_id: str,
        provider: str,
        *,
        include_tokens: bool = False,
    ) -> dict[str, Any] | None:
        clean_prov = str(provider or "").strip().lower()
        if clean_prov not in {"gdrive", "github"}:
            return None
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM ta_remote_connections WHERE owner_id = ? AND provider = ?",
                (owner_id, clean_prov),
            ).fetchone()
        if not row:
            return None
        out: dict[str, Any] = {
            "connected": bool(str(row["access_token"] or "").strip()),
            "provider": str(row["provider"]),
            "accountLabel": str(row["account_label"] or ""),
            "accountEmail": str(row["account_email"] or ""),
            "scope": str(row["scope"] or ""),
            "expiresAt": int(row["expires_at"] or 0),
            "updatedAt": str(row["updated_at"] or ""),
        }
        if include_tokens:
            out["accessToken"] = str(row["access_token"] or "")
            out["refreshToken"] = str(row["refresh_token"] or "")
        return out

    def list_remote_connections(self, owner_id: str) -> dict[str, dict[str, Any]]:
        res: dict[str, dict[str, Any]] = {
            "gdrive": {"connected": False, "provider": "gdrive", "accountLabel": "", "accountEmail": ""},
            "github": {"connected": False, "provider": "github", "accountLabel": "", "accountEmail": ""},
        }
        for prov in ("gdrive", "github"):
            row = self.get_remote_connection(owner_id, prov, include_tokens=False)
            if row and row.get("connected"):
                res[prov] = row
        return res

    def delete_remote_connection(self, owner_id: str, provider: str) -> bool:
        clean_prov = str(provider or "").strip().lower()
        if clean_prov not in {"gdrive", "github"}:
            return False
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM ta_remote_connections WHERE owner_id = ? AND provider = ?",
                (owner_id, clean_prov),
            )
            self._conn.commit()
            return cur.rowcount > 0

    @staticmethod
    def _row_to_work_project(
        row: sqlite3.Row,
        *,
        include_file_contents: bool = False,
    ) -> dict[str, Any]:
        keys = row.keys()
        raw_files = _parse_json(row["files_json"], []) if "files_json" in keys else []
        parsed_files = [f for f in raw_files if isinstance(f, dict) and str(f.get("name") or "").strip()]
        raw_rc = _parse_json(row["remote_config_json"], {}) if "remote_config_json" in keys else {}
        out: dict[str, Any] = {
            "id": row["id"],
            "ownerId": row["owner_id"],
            "title": row["title"],
            "description": row["description"],
            "instructions": row["instructions"],
            "courseId": row["course_id"],
            "courseTitle": str(row["course_title"] or "") if "course_title" in keys else "",
            "color": row["color"] or "blue",
            "sourceMode": (row["source_mode"] or "courses") if "source_mode" in keys else "courses",
            "remoteConfig": raw_rc if isinstance(raw_rc, dict) else {},
            "files": [
                {"name": str(f["name"]), "size": int(f.get("size") or len(str(f.get("content") or "").encode("utf-8", errors="ignore")))}
                for f in parsed_files
            ],
            "isPinned": bool(row["is_pinned"]),
            "sortOrder": int(row["sort_order"]) if "sort_order" in keys and row["sort_order"] is not None else 0,
            "sessionCount": int(row["session_count"]) if "session_count" in keys and row["session_count"] is not None else 0,
            "awaitingCount": int(row["awaiting_count"]) if "awaiting_count" in keys and row["awaiting_count"] is not None else 0,
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }
        if include_file_contents:
            out["filesContent"] = {
                str(f["name"]): str(f.get("content") or "")
                for f in parsed_files
                if str(f.get("name") or "").strip()
            }
        return out

    def list_work_projects(self, *, owner_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        lim = max(1, min(200, int(limit)))
        where_sql = "WHERE p.owner_id = ?" if owner_id is not None else ""
        params: tuple[Any, ...] = (owner_id, lim) if owner_id is not None else (lim,)
        with self._lock:
            rows = self._conn.execute(
                f"""
                SELECT p.*,
                    COALESCE(c.title, '') AS course_title,
                    (SELECT COUNT(*) FROM ta_work_sessions s WHERE s.project_id = p.id) AS session_count,
                    (SELECT COUNT(*) FROM ta_work_sessions s WHERE s.project_id = p.id AND s.status = 'awaiting_approval') AS awaiting_count
                FROM ta_work_projects p
                LEFT JOIN ta_courses c ON c.id = p.course_id
                {where_sql}
                ORDER BY p.is_pinned DESC, p.sort_order ASC, p.updated_at DESC, p.rowid DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
            return [self._row_to_work_project(r) for r in rows]

    def get_work_project(
        self,
        project_id: str,
        *,
        owner_id: str | None = None,
        include_file_contents: bool = False,
    ) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT p.*,
                    COALESCE(c.title, '') AS course_title,
                    (SELECT COUNT(*) FROM ta_work_sessions s WHERE s.project_id = p.id) AS session_count,
                    (SELECT COUNT(*) FROM ta_work_sessions s WHERE s.project_id = p.id AND s.status = 'awaiting_approval') AS awaiting_count
                FROM ta_work_projects p
                LEFT JOIN ta_courses c ON c.id = p.course_id
                WHERE p.id = ?
                """,
                (project_id,),
            ).fetchone()
            if not row:
                return None
            if owner_id is not None and row["owner_id"] != owner_id:
                raise PermissionError(f"Нет прав доступа к проекту «{project_id}».")
            return self._row_to_work_project(row, include_file_contents=include_file_contents)

    def create_work_project(
        self,
        *,
        owner_id: str = "demo-teacher",
        title: str,
        description: str = "",
        instructions: str = "",
        course_id: str | None = None,
        color: str = "blue",
        source_mode: str = "courses",
        files: list[dict[str, Any]] | None = None,
        remote_config: dict[str, Any] | None = None,
        is_pinned: bool = False,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        clean_title = _derive_session_title(title, "")
        if not clean_title:
            raise ValueError("Укажите название проекта.")
        clean_color = str(color or "blue").strip().lower()
        if clean_color not in self._VALID_PROJECT_COLORS:
            clean_color = "blue"
        clean_source = str(source_mode or "courses").strip().lower()
        if clean_source not in self._VALID_SOURCE_MODES:
            clean_source = "courses"
        clean_files = self._sanitize_project_files(files)
        clean_remote = self._sanitize_remote_config(remote_config)
        clean_course = str(course_id).strip() if isinstance(course_id, str) and course_id.strip() else None
        pid = (project_id or f"proj-{uuid.uuid4().hex[:8]}").strip()
        now = _utc_iso()
        with self._lock:
            if clean_course:
                self.check_course_access(owner_id, clean_course)
            self._conn.execute(
                """
                INSERT INTO ta_work_projects (
                    id, owner_id, title, description, instructions, course_id, color, source_mode, files_json, remote_config_json, is_pinned, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pid,
                    owner_id,
                    clean_title,
                    str(description or "").strip()[:1000],
                    str(instructions or "").strip()[:4000],
                    clean_course,
                    clean_color,
                    clean_source,
                    _dump_json(clean_files),
                    _dump_json(clean_remote),
                    1 if is_pinned else 0,
                    now,
                    now,
                ),
            )
            self._conn.commit()
            created = self.get_work_project(pid)
            assert created is not None
            return created

    def update_work_project(
        self,
        project_id: str,
        *,
        owner_id: str,
        title: str | None = None,
        description: str | None = None,
        instructions: str | None = None,
        course_id: str | None = None,
        clear_course: bool = False,
        color: str | None = None,
        source_mode: str | None = None,
        files: list[dict[str, Any]] | None = None,
        remote_config: dict[str, Any] | None = None,
        is_pinned: bool | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            cur = self.get_work_project(project_id, owner_id=owner_id, include_file_contents=True)
            if not cur:
                raise LookupError(f"Проект «{project_id}» не найден.")
            new_title = _derive_session_title(title, cur["title"]) if title is not None and str(title).strip() else cur["title"]
            new_desc = str(description).strip()[:1000] if description is not None else cur["description"]
            new_instr = str(instructions).strip()[:4000] if instructions is not None else cur["instructions"]
            if clear_course:
                new_course = None
            elif course_id is not None:
                cand = str(course_id).strip() or None
                if cand:
                    self.check_course_access(owner_id, cand)
                new_course = cand
            else:
                new_course = cur["courseId"]
            if color is not None:
                cand_color = str(color).strip().lower()
                new_color = cand_color if cand_color in self._VALID_PROJECT_COLORS else cur["color"]
            else:
                new_color = cur["color"]
            if source_mode is not None:
                cand_src = str(source_mode).strip().lower()
                new_src = cand_src if cand_src in self._VALID_SOURCE_MODES else cur["sourceMode"]
            else:
                new_src = cur["sourceMode"]
            existing_map = cur.get("filesContent") if isinstance(cur.get("filesContent"), dict) else {}
            if files is not None:
                sanitized_files = self._sanitize_project_files(files, existing_map)
                new_files_json = _dump_json(sanitized_files)
            else:
                preserved = [{"name": n, "content": c, "size": len(str(c).encode("utf-8", errors="ignore"))} for n, c in existing_map.items()]
                new_files_json = _dump_json(preserved)
            if remote_config is not None:
                new_remote_json = _dump_json(self._sanitize_remote_config(remote_config))
            else:
                new_remote_json = _dump_json(cur.get("remoteConfig") or {})
            new_pinned = (1 if is_pinned else 0) if is_pinned is not None else (1 if cur.get("isPinned") else 0)
            now = _utc_iso()
            self._conn.execute(
                """
                UPDATE ta_work_projects
                SET title = ?, description = ?, instructions = ?, course_id = ?, color = ?, source_mode = ?, files_json = ?, remote_config_json = ?, is_pinned = ?, updated_at = ?
                WHERE id = ?
                """,
                (new_title, new_desc, new_instr, new_course, new_color, new_src, new_files_json, new_remote_json, new_pinned, now, project_id),
            )
            self._conn.commit()
            updated = self.get_work_project(project_id)
            assert updated is not None
            return updated

    def delete_work_project(self, project_id: str, *, owner_id: str) -> bool:
        with self._lock:
            cur = self.get_work_project(project_id, owner_id=owner_id)
            if not cur:
                raise LookupError(f"Проект «{project_id}» не найден.")
            self._conn.execute("UPDATE ta_work_sessions SET project_id = NULL WHERE project_id = ?", (project_id,))
            self._conn.execute("DELETE FROM ta_work_projects WHERE id = ?", (project_id,))
            self._conn.commit()
            return True

    def reorder_work_projects(self, ordered_ids: list[str], *, owner_id: str) -> list[dict[str, Any]]:
        """Persist custom order of work projects."""
        with self._lock:
            self._assign_sort_order("ta_work_projects", ordered_ids, owner_id)
            self._conn.commit()
            return self.list_work_projects(owner_id=owner_id)

    @staticmethod
    def _row_to_hw_submission(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": str(row["id"]),
            "ownerId": str(row["owner_id"]),
            "courseId": str(row["course_id"] or ""),
            "courseTitle": str(row["course_title"] or ""),
            "subject": str(row["subject"] or row["course_title"] or ""),
            "lessonId": str(row["lesson_id"] or ""),
            "stepId": str(row["step_id"] or ""),
            "assignmentTitle": str(row["assignment_title"] or ""),
            "assignmentPrompt": str(row["assignment_prompt"] or ""),
            "deliverableFormat": str(row["deliverable_format"] or ""),
            "deadline": row["deadline"],
            "rubric": _parse_json(row["rubric_json"], []),
            "maxScore": int(row["max_score"] or 10),
            "studentId": str(row["student_id"] or ""),
            "studentName": str(row["student_name"] or "Ученик"),
            "groupName": str(row["group_name"] or ""),
            "submissionText": str(row["submission_text"] or ""),
            "files": _parse_json(row["files_json"], []),
            "status": str(row["status"] or "pending"),
            "grade": str(row["grade"] or ""),
            "score": int(row["score"]) if row["score"] is not None else None,
            "teacherComment": str(row["teacher_comment"] or ""),
            "criteriaScores": _parse_json(row["criteria_scores_json"], []),
            "aiReview": _parse_json(row["ai_review_json"], None),
            "aiModelId": str(row["ai_model_id"] or ""),
            "aiModelLabel": str(row["ai_model_label"] or ""),
            "aiCheckedAt": row["ai_checked_at"],
            "submittedAt": str(row["submitted_at"] or ""),
            "gradedAt": row["graded_at"],
            "updatedAt": str(row["updated_at"] or ""),
        }

    def count_pending_hw_submissions(self, owner_id: str) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS cnt FROM ta_hw_submissions WHERE owner_id = ? AND status IN ('pending', 'needs_revision')",
                (owner_id,),
            ).fetchone()
            return int(row["cnt"]) if row else 0

    def get_hw_submissions_stats(self, owner_id: str) -> dict[str, Any]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT status, grade, score, max_score FROM ta_hw_submissions WHERE owner_id = ?",
                (owner_id,),
            ).fetchall()
            pending = sum(1 for r in rows if r["status"] == "pending")
            needs_rev = sum(1 for r in rows if r["status"] == "needs_revision")
            checked_rows = [r for r in rows if r["status"] == "checked"]
            by_grade: dict[str, int] = {}
            for r in rows:
                g = str(r["grade"] or "").strip()
                if g:
                    by_grade[g] = by_grade.get(g, 0) + 1
            scored = [
                (int(r["score"]) / max(1, int(r["max_score"] or 10))) * 100.0
                for r in checked_rows
                if r["score"] is not None
            ]
            avg_pct = round(sum(scored) / len(scored)) if scored else None
            return {
                "total": len(rows),
                "pending": pending,
                "needsRevision": needs_rev,
                "checked": len(checked_rows),
                "byGrade": by_grade,
                "avgPct": avg_pct,
            }

    def list_hw_submissions(
        self,
        owner_id: str,
        *,
        status: str | None = None,
        course_id: str | None = None,
        group_name: str | None = None,
        subject: str | None = None,
        assignment: str | None = None,
        search: str | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM ta_hw_submissions WHERE owner_id = ? ORDER BY CASE status WHEN 'pending' THEN 0 WHEN 'needs_revision' THEN 1 ELSE 2 END, submitted_at DESC",
                (owner_id,),
            ).fetchall()
            all_items = [self._row_to_hw_submission(r) for r in rows]
            stats = self.get_hw_submissions_stats(owner_id)
            filtered = all_items
            if status and status in {"pending", "needs_revision", "checked"}:
                filtered = [x for x in filtered if x["status"] == status]
            if course_id and course_id != "all":
                filtered = [x for x in filtered if x["courseId"] == course_id]
            grp = str(group_name or "").strip().lower()
            if grp and grp != "all":
                filtered = [x for x in filtered if x["groupName"].strip().lower() == grp]
            subj = str(subject or "").strip().lower()
            if subj and subj != "all":
                filtered = [
                    x
                    for x in filtered
                    if (x.get("subject") or x.get("courseTitle") or "").strip().lower() == subj
                ]
            asg = str(assignment or "").strip().lower()
            if asg and asg != "all":
                filtered = [x for x in filtered if x["assignmentTitle"].strip().lower() == asg]
            q = str(search or "").strip().lower()
            if q:
                filtered = [
                    x
                    for x in filtered
                    if q in x["studentName"].lower()
                    or q in x["assignmentTitle"].lower()
                    or q in x["courseTitle"].lower()
                    or q in str(x.get("subject") or "").lower()
                    or q in x["groupName"].lower()
                    or any(q in str(f.get("name") or "").lower() for f in (x.get("files") or []))
                ]
            return filtered, stats

    def get_hw_submission(self, submission_id: str, owner_id: str | None = None) -> dict[str, Any] | None:
        with self._lock:
            if owner_id is not None:
                row = self._conn.execute(
                    "SELECT * FROM ta_hw_submissions WHERE id = ? AND owner_id = ?",
                    (submission_id, owner_id),
                ).fetchone()
            else:
                row = self._conn.execute(
                    "SELECT * FROM ta_hw_submissions WHERE id = ?",
                    (submission_id,),
                ).fetchone()
            return self._row_to_hw_submission(row) if row else None

    def create_hw_submission(
        self,
        *,
        owner_id: str,
        assignment_title: str,
        student_name: str,
        course_id: str = "",
        course_title: str = "",
        subject: str = "",
        lesson_id: str = "",
        step_id: str = "",
        assignment_prompt: str = "",
        deliverable_format: str = "Любой файл",
        deadline: str | None = None,
        rubric: list[dict[str, Any]] | None = None,
        max_score: int = 10,
        student_id: str = "",
        group_name: str = "",
        submission_text: str = "",
        files: list[dict[str, Any]] | None = None,
        status: str = "pending",
        grade: str = "",
        score: int | None = None,
        teacher_comment: str = "",
        submitted_at: str | None = None,
        submission_id: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            sid = submission_id or f"hwsub-{uuid.uuid4().hex[:12]}"
            now = _utc_iso()
            sub_ts = str(submitted_at or now)
            norm_grade = str(grade or "").strip().lower()
            if norm_grade not in VALID_HW_GRADES:
                norm_grade = ""
            if norm_grade:
                norm_status = HW_GRADE_TO_STATUS[norm_grade]
            else:
                norm_status = status if status in {"pending", "needs_revision", "checked"} else "pending"
                if norm_status == "needs_revision":
                    norm_grade = "revision"
            graded_ts = now if norm_status in {"checked", "needs_revision"} else None
            norm_subject = str(subject or course_title or "").strip()[:200]
            self._conn.execute(
                """
                INSERT INTO ta_hw_submissions(
                    id, owner_id, course_id, course_title, subject, lesson_id, step_id,
                    assignment_title, assignment_prompt, deliverable_format, deadline,
                    rubric_json, max_score, student_id, student_name, group_name,
                    submission_text, files_json, status, grade, score, teacher_comment,
                    criteria_scores_json, submitted_at, graded_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sid,
                    owner_id,
                    str(course_id or "").strip(),
                    str(course_title or norm_subject).strip(),
                    norm_subject,
                    str(lesson_id or "").strip(),
                    str(step_id or "").strip(),
                    str(assignment_title or "Домашнее задание").strip()[:240],
                    str(assignment_prompt or "").strip()[:6000],
                    str(deliverable_format or "Любой файл").strip()[:160],
                    (str(deadline).strip()[:64] if deadline else None),
                    _dump_json(list(rubric or [])),
                    max(1, min(100, int(max_score or 10))),
                    str(student_id or "").strip(),
                    str(student_name or "Ученик").strip()[:120],
                    str(group_name or "").strip()[:80],
                    str(submission_text or "").strip()[:24000],
                    _dump_json(list(files or [])),
                    norm_status,
                    norm_grade,
                    score,
                    str(teacher_comment or "").strip()[:4000],
                    _dump_json([]),
                    sub_ts,
                    graded_ts,
                    now,
                ),
            )
            self._conn.commit()
            created = self.get_hw_submission(sid, owner_id=owner_id)
            assert created is not None
            return created

    def save_hw_ai_review(
        self,
        submission_id: str,
        owner_id: str,
        *,
        ai_review: dict[str, Any],
        model_id: str,
        model_label: str,
    ) -> dict[str, Any]:
        with self._lock:
            cur = self.get_hw_submission(submission_id, owner_id=owner_id)
            if not cur:
                raise LookupError(f"Работа «{submission_id}» не найдена.")
            now = _utc_iso()
            self._conn.execute(
                """
                UPDATE ta_hw_submissions
                SET ai_review_json = ?, ai_model_id = ?, ai_model_label = ?, ai_checked_at = ?, updated_at = ?
                WHERE id = ? AND owner_id = ?
                """,
                (
                    _dump_json(ai_review),
                    str(model_id or "")[:64],
                    str(model_label or "")[:120],
                    now,
                    now,
                    submission_id,
                    owner_id,
                ),
            )
            self._conn.commit()
            updated = self.get_hw_submission(submission_id, owner_id=owner_id)
            assert updated is not None
            return updated

    def grade_hw_submission(
        self,
        submission_id: str,
        owner_id: str,
        *,
        status: str | None = None,
        grade: str | None = None,
        score: int | None = None,
        teacher_comment: str = "",
        criteria_scores: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            cur = self.get_hw_submission(submission_id, owner_id=owner_id)
            if not cur:
                raise LookupError(f"Работа «{submission_id}» не найдена.")
            norm_grade = str(cur.get("grade") or "")
            if grade is not None:
                norm_grade = str(grade).strip().lower()
                if norm_grade not in VALID_HW_GRADES:
                    raise ValueError("Недопустимая оценка.")
                if norm_grade:
                    norm_status = HW_GRADE_TO_STATUS[norm_grade]
                else:
                    norm_status = status if status in {"pending", "needs_revision", "checked"} else "pending"
            else:
                norm_status = str(status or "checked")
                if norm_status not in {"pending", "needs_revision", "checked"}:
                    raise ValueError("Недопустимый статус проверки.")
                if norm_status == "pending":
                    norm_grade = ""
                elif norm_status == "needs_revision" and not norm_grade:
                    norm_grade = "revision"
            max_sc = max(1, int(cur.get("maxScore") or 10))
            norm_score = max(0, min(max_sc, int(score))) if score is not None else None
            now = _utc_iso()
            graded_at = now if norm_status in {"checked", "needs_revision"} else None
            self._conn.execute(
                """
                UPDATE ta_hw_submissions
                SET status = ?, grade = ?, score = ?, teacher_comment = ?, criteria_scores_json = ?, graded_at = ?, updated_at = ?
                WHERE id = ? AND owner_id = ?
                """,
                (
                    norm_status,
                    norm_grade,
                    norm_score,
                    str(teacher_comment or "").strip()[:4000],
                    _dump_json(list(criteria_scores or [])),
                    graded_at,
                    now,
                    submission_id,
                    owner_id,
                ),
            )
            self._conn.commit()
            updated = self.get_hw_submission(submission_id, owner_id=owner_id)
            assert updated is not None
            return updated

    def delete_hw_submission(self, submission_id: str, owner_id: str) -> bool:
        with self._lock:
            cur = self.get_hw_submission(submission_id, owner_id=owner_id)
            if not cur:
                return False
            self._conn.execute(
                "DELETE FROM ta_hw_submissions WHERE id = ? AND owner_id = ?",
                (submission_id, owner_id),
            )
            self._conn.commit()
            return True

    def delete_hw_submissions_by_ids(self, owner_id: str, submission_ids: set[str]) -> int:
        if not submission_ids:
            return 0
        with self._lock:
            placeholders = ",".join("?" for _ in submission_ids)
            cur = self._conn.execute(
                f"DELETE FROM ta_hw_submissions WHERE owner_id = ? AND id IN ({placeholders})",
                (owner_id, *tuple(submission_ids)),
            )
            self._conn.commit()
            return int(cur.rowcount or 0)

    def list_hw_directory(self, owner_id: str, *, q: str = "") -> dict[str, Any]:
        """Собирает справочник учеников, групп, предметов/видов работ и заданий из БД преподавателя."""
        default_work_types = (
            "Производственная практика",
            "Учебная практика",
            "Преддипломная практика",
            "Курсовая работа",
            "ВКР / Дипломная работа",
            "Проектная работа",
            "Лабораторная работа",
        )
        default_assignments = (
            ("Отчёт по учебной практике", "Учебная практика"),
            ("Отчёт по производственной практике", "Производственная практика"),
            ("Дневник практики", "Производственная практика"),
            ("Курсовая работа", "Курсовая работа"),
            ("Лабораторная работа", "Лабораторная работа"),
            ("Реферат / Эссе", ""),
            ("Конспект", ""),
        )
        students_map: dict[str, dict[str, str]] = {}
        groups_map: dict[str, dict[str, str]] = {}
        subjects_map: dict[str, dict[str, str]] = {}
        assignments_map: dict[str, dict[str, str]] = {}

        def _add_student(name: str, group: str = "", subject: str = "") -> None:
            clean = str(name or "").strip()
            if not clean:
                return
            key = clean.lower()
            prev = students_map.get(key)
            if prev is None:
                students_map[key] = {
                    "name": clean,
                    "group": str(group or "").strip(),
                    "subject": str(subject or "").strip(),
                    "source": "db",
                }
            else:
                if group and not prev["group"]:
                    prev["group"] = str(group).strip()
                if subject and not prev["subject"]:
                    prev["subject"] = str(subject).strip()

        def _add_group(name: str, course_title: str = "", subject: str = "") -> None:
            clean = str(name or "").strip()
            if not clean:
                return
            key = clean.lower()
            prev = groups_map.get(key)
            if prev is None:
                groups_map[key] = {
                    "name": clean,
                    "courseTitle": str(course_title or "").strip(),
                    "subject": str(subject or "").strip(),
                }
            else:
                if course_title and not prev["courseTitle"]:
                    prev["courseTitle"] = str(course_title).strip()
                if subject and not prev["subject"]:
                    prev["subject"] = str(subject).strip()

        def _add_subject(name: str, kind: str = "subject", course_id: str = "") -> None:
            clean = str(name or "").strip()
            if not clean or clean.lower() == "без предмета":
                return
            key = clean.lower()
            prev = subjects_map.get(key)
            if prev is None:
                subjects_map[key] = {
                    "name": clean,
                    "kind": kind,
                    "courseId": str(course_id or "").strip(),
                }
            elif course_id and not prev["courseId"]:
                prev["courseId"] = str(course_id).strip()
                if kind == "course":
                    prev["kind"] = "course"

        def _add_assignment(title: str, subject: str = "", course_id: str = "") -> None:
            clean = str(title or "").strip()
            if not clean:
                return
            key = clean.lower()
            prev = assignments_map.get(key)
            if prev is None:
                assignments_map[key] = {
                    "title": clean,
                    "subject": str(subject or "").strip(),
                    "courseId": str(course_id or "").strip(),
                }
            else:
                if subject and not prev["subject"]:
                    prev["subject"] = str(subject).strip()
                if course_id and not prev["courseId"]:
                    prev["courseId"] = str(course_id).strip()

        with self._lock:
            hw_rows = self._conn.execute(
                """
                SELECT student_name, group_name, subject, course_title, course_id, assignment_title
                FROM ta_hw_submissions
                WHERE owner_id = ?
                ORDER BY submitted_at DESC
                """,
                (owner_id,),
            ).fetchall()
            for r in hw_rows:
                subj = str(r["subject"] or r["course_title"] or "").strip()
                cid = str(r["course_id"] or "").strip()
                grp = str(r["group_name"] or "").strip()
                _add_student(r["student_name"], grp, subj)
                _add_group(grp, str(r["course_title"] or ""), subj)
                _add_subject(subj, "subject", cid)
                _add_assignment(r["assignment_title"], subj, cid)

            course_rows = self._conn.execute(
                """
                SELECT id, title, subject, groups_json, template_steps_json
                FROM ta_courses
                WHERE owner_id = ?
                ORDER BY updated_at DESC
                """,
                (owner_id,),
            ).fetchall()
            course_map: dict[str, tuple[str, str]] = {}
            for c in course_rows:
                cid = str(c["id"] or "").strip()
                ctitle = str(c["title"] or "").strip()
                csubj = str(c["subject"] or "").strip() or ctitle
                course_map[cid] = (ctitle, csubj)
                _add_subject(csubj, "course", cid)
                if ctitle and ctitle.lower() != csubj.lower():
                    _add_subject(ctitle, "course", cid)
                for g in _parse_json(c["groups_json"], []):
                    _add_group(str(g), ctitle, csubj)
                for step in _parse_json(c["template_steps_json"], []):
                    if isinstance(step, dict) and str(step.get("kind") or "").lower() == "homework":
                        _add_assignment(str(step.get("title") or ""), csubj, cid)

            sched_rows = self._conn.execute(
                """
                SELECT s.course_id, s.group_name
                FROM ta_schedule s
                JOIN ta_courses c ON c.id = s.course_id
                WHERE c.owner_id = ?
                """,
                (owner_id,),
            ).fetchall()
            for sr in sched_rows:
                ctitle, csubj = course_map.get(str(sr["course_id"] or ""), ("", ""))
                _add_group(sr["group_name"], ctitle, csubj)

            msg_rows = self._conn.execute(
                """
                SELECT gm.course_id, gm.group_name, gm.sender_role, gm.sender_name
                FROM ta_group_messages gm
                JOIN ta_courses c ON c.id = gm.course_id
                WHERE c.owner_id = ?
                ORDER BY gm.created_at DESC
                """,
                (owner_id,),
            ).fetchall()
            for mr in msg_rows:
                ctitle, csubj = course_map.get(str(mr["course_id"] or ""), ("", ""))
                grp = str(mr["group_name"] or "").strip()
                _add_group(grp, ctitle, csubj)
                if str(mr["sender_role"] or "").lower() == "student":
                    _add_student(mr["sender_name"], grp, csubj)

            mat_rows = self._conn.execute(
                """
                SELECT m.course_id, m.title, m.deliverable_format
                FROM ta_materials m
                JOIN ta_courses c ON c.id = m.course_id
                WHERE c.owner_id = ?
                """,
                (owner_id,),
            ).fetchall()
            for mt in mat_rows:
                if str(mt["deliverable_format"] or "").strip():
                    _, csubj = course_map.get(str(mt["course_id"] or ""), ("", ""))
                    _add_assignment(mt["title"], csubj, str(mt["course_id"] or ""))

            draft_rows = self._conn.execute(
                """
                SELECT course_id, group_name, title, kind
                FROM ta_drafts
                WHERE owner_id = ?
                """,
                (owner_id,),
            ).fetchall()
            for dr in draft_rows:
                ctitle, csubj = course_map.get(str(dr["course_id"] or ""), ("", ""))
                _add_group(dr["group_name"], ctitle, csubj)
                if str(dr["kind"] or "").lower() in {"homework", "assignment", "task"}:
                    _add_assignment(dr["title"], csubj, str(dr["course_id"] or ""))

        for wt in default_work_types:
            _add_subject(wt, "work_type", "")
        for title, subj in default_assignments:
            _add_assignment(title, subj, "")

        students = list(students_map.values())
        groups = list(groups_map.values())
        subjects = list(subjects_map.values())
        assignments = list(assignments_map.values())

        needle = str(q or "").strip().lower()
        if needle:
            students = [
                x for x in students
                if needle in x["name"].lower() or needle in x["group"].lower() or needle in x["subject"].lower()
            ]
            groups = [
                x for x in groups
                if needle in x["name"].lower() or needle in x["courseTitle"].lower() or needle in x["subject"].lower()
            ]
            subjects = [x for x in subjects if needle in x["name"].lower()]
            assignments = [
                x for x in assignments
                if needle in x["title"].lower() or needle in x["subject"].lower()
            ]

        return {
            "students": students,
            "groups": groups,
            "subjects": subjects,
            "assignments": assignments,
        }

    # --- Учёт токенов, кэша и себестоимости DeepSeek Harness -----------------

    def record_usage_log(
        self,
        *,
        owner_id: str,
        session_id: str = "",
        request_id: str = "",
        agent_mode: str = "chat",
        provider: str = "",
        model: str = "",
        usage: dict[str, Any] | None = None,
        cost_usd: float = 0.0,
        cost_rub: float = 0.0,
        duration_ms: int = 0,
    ) -> dict[str, Any]:
        u = usage if isinstance(usage, dict) else {}
        inp = max(0, int(u.get("inputTokens") or u.get("input_tokens") or 0))
        cread = max(0, int(u.get("cacheReadTokens") or u.get("cache_read_tokens") or 0))
        cwrite = max(0, int(u.get("cacheWriteTokens") or u.get("cache_write_tokens") or 0))
        out = max(0, int(u.get("outputTokens") or u.get("output_tokens") or 0))
        tot = max(0, int(u.get("totalTokens") or u.get("total_tokens") or (inp + cread + cwrite + out)))
        steps = max(0, int(u.get("steps") or (1 if tot > 0 else 0)))
        uid = f"usg-{uuid.uuid4().hex[:10]}"
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO ta_usage_logs (
                    id, owner_id, session_id, request_id, agent_mode, provider, model,
                    steps, input_tokens, cache_read_tokens, cache_write_tokens, output_tokens,
                    total_tokens, cost_usd, cost_rub, duration_ms, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    uid,
                    str(owner_id or "demo-teacher"),
                    str(session_id or "")[:80],
                    str(request_id or "")[:64],
                    str(agent_mode or "chat")[:24],
                    str(provider or "")[:48],
                    str(model or "")[:96],
                    steps,
                    inp,
                    cread,
                    cwrite,
                    out,
                    tot,
                    round(float(cost_usd or 0.0), 6),
                    round(float(cost_rub or 0.0), 4),
                    max(0, int(duration_ms or 0)),
                    now_iso,
                ),
            )
            self._conn.commit()
        return {
            "id": uid,
            "ownerId": owner_id,
            "sessionId": session_id,
            "requestId": request_id,
            "agentMode": agent_mode,
            "provider": provider,
            "model": model,
            "steps": steps,
            "inputTokens": inp,
            "cacheReadTokens": cread,
            "cacheWriteTokens": cwrite,
            "outputTokens": out,
            "totalTokens": tot,
            "costUsd": round(float(cost_usd or 0.0), 6),
            "costRub": round(float(cost_rub or 0.0), 4),
            "durationMs": max(0, int(duration_ms or 0)),
            "createdAt": now_iso,
        }

    def summarize_usage(
        self,
        owner_id: str,
        *,
        window_hours: float | None = None,
    ) -> dict[str, Any]:
        sql = """
            SELECT model, COUNT(*) AS reqs,
                   COALESCE(SUM(steps), 0) AS steps,
                   COALESCE(SUM(input_tokens), 0) AS inp,
                   COALESCE(SUM(cache_read_tokens), 0) AS cread,
                   COALESCE(SUM(cache_write_tokens), 0) AS cwrite,
                   COALESCE(SUM(output_tokens), 0) AS outp,
                   COALESCE(SUM(total_tokens), 0) AS tot,
                   COALESCE(SUM(cost_usd), 0.0) AS cusd,
                   COALESCE(SUM(cost_rub), 0.0) AS crub
            FROM ta_usage_logs
            WHERE owner_id = ?
        """
        params: list[Any] = [str(owner_id or "demo-teacher")]
        if window_hours is not None and window_hours > 0:
            cutoff = (datetime.now(timezone.utc) - timedelta(hours=float(window_hours))).isoformat()
            sql += " AND created_at >= ?"
            params.append(cutoff)
        sql += " GROUP BY model ORDER BY cusd DESC, tot DESC"
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()

        total_reqs = 0
        total_steps = 0
        total_inp = 0
        total_cread = 0
        total_cwrite = 0
        total_out = 0
        total_tok = 0
        total_usd = 0.0
        total_rub = 0.0
        by_model: list[dict[str, Any]] = []
        for r in rows:
            reqs = int(r["reqs"] or 0)
            steps = int(r["steps"] or 0)
            inp = int(r["inp"] or 0)
            cread = int(r["cread"] or 0)
            cwrite = int(r["cwrite"] or 0)
            outp = int(r["outp"] or 0)
            tot = int(r["tot"] or 0)
            cusd = float(r["cusd"] or 0.0)
            crub = float(r["crub"] or 0.0)
            denom = inp + cread + cwrite
            by_model.append(
                {
                    "model": str(r["model"] or ""),
                    "requests": reqs,
                    "steps": steps,
                    "inputTokens": inp,
                    "cacheReadTokens": cread,
                    "cacheWriteTokens": cwrite,
                    "outputTokens": outp,
                    "totalTokens": tot,
                    "cacheHitPct": round((cread / denom) * 100.0, 1) if denom > 0 else 0.0,
                    "costUsd": round(cusd, 6),
                    "costRub": round(crub, 4),
                }
            )
            total_reqs += reqs
            total_steps += steps
            total_inp += inp
            total_cread += cread
            total_cwrite += cwrite
            total_out += outp
            total_tok += tot
            total_usd += cusd
            total_rub += crub

        tot_denom = total_inp + total_cread + total_cwrite
        return {
            "requests": total_reqs,
            "steps": total_steps,
            "inputTokens": total_inp,
            "cacheReadTokens": total_cread,
            "cacheWriteTokens": total_cwrite,
            "outputTokens": total_out,
            "totalTokens": total_tok,
            "cacheHitPct": round((total_cread / tot_denom) * 100.0, 1) if tot_denom > 0 else 0.0,
            "costUsd": round(total_usd, 6),
            "costRub": round(total_rub, 4),
            "byModel": by_model,
        }

    def list_usage_logs(self, owner_id: str, *, limit: int = 30) -> list[dict[str, Any]]:
        lim = max(1, min(200, int(limit or 30)))
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, owner_id, session_id, request_id, agent_mode, provider, model,
                       steps, input_tokens, cache_read_tokens, cache_write_tokens, output_tokens,
                       total_tokens, cost_usd, cost_rub, duration_ms, created_at
                FROM ta_usage_logs
                WHERE owner_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (str(owner_id or "demo-teacher"), lim),
            ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            inp = int(r["input_tokens"] or 0)
            cread = int(r["cache_read_tokens"] or 0)
            cwrite = int(r["cache_write_tokens"] or 0)
            denom = inp + cread + cwrite
            out.append(
                {
                    "id": str(r["id"]),
                    "ownerId": str(r["owner_id"]),
                    "sessionId": str(r["session_id"]),
                    "requestId": str(r["request_id"]),
                    "agentMode": str(r["agent_mode"]),
                    "provider": str(r["provider"]),
                    "model": str(r["model"]),
                    "steps": int(r["steps"] or 0),
                    "inputTokens": inp,
                    "cacheReadTokens": cread,
                    "cacheWriteTokens": cwrite,
                    "outputTokens": int(r["output_tokens"] or 0),
                    "totalTokens": int(r["total_tokens"] or 0),
                    "cacheHitPct": round((cread / denom) * 100.0, 1) if denom > 0 else 0.0,
                    "costUsd": round(float(r["cost_usd"] or 0.0), 6),
                    "costRub": round(float(r["cost_rub"] or 0.0), 4),
                    "durationMs": int(r["duration_ms"] or 0),
                    "createdAt": str(r["created_at"]),
                }
            )
        return out

    def get_session_context_usage(self, owner_id: str, session_id: str) -> dict[str, Any]:
        """Возвращает оценку занятого контекста (токенов) последнего хода сессии."""
        clean_owner = str(owner_id or "demo-teacher").strip() or "demo-teacher"
        clean_sid = str(session_id or "").strip()
        if not clean_sid:
            return {"usedTokens": 0, "model": "", "createdAt": ""}
        cand_ids = [clean_sid, f"chat-{clean_sid}"]
        placeholders = ",".join("?" for _ in cand_ids)
        with self._lock:
            row = self._conn.execute(
                f"""
                SELECT input_tokens, cache_read_tokens, cache_write_tokens, output_tokens, model, created_at
                FROM ta_usage_logs
                WHERE owner_id = ? AND session_id IN ({placeholders})
                ORDER BY created_at DESC, id DESC
                LIMIT 1
                """,
                [clean_owner, *cand_ids],
            ).fetchone()
        if not row:
            return {"usedTokens": 0, "model": "", "createdAt": ""}
        used = (
            max(0, int(row["input_tokens"] or 0))
            + max(0, int(row["cache_read_tokens"] or 0))
            + max(0, int(row["cache_write_tokens"] or 0))
            + max(0, int(row["output_tokens"] or 0))
        )
        return {
            "usedTokens": used,
            "model": str(row["model"] or ""),
            "createdAt": str(row["created_at"] or ""),
        }

    def get_subscription(self, owner_id: str) -> dict[str, Any]:
        from .subscriptions import get_plan, normalize_plan_id

        clean_owner = str(owner_id or "demo-teacher").strip() or "demo-teacher"
        with self._lock:
            row = self._conn.execute(
                """
                SELECT owner_id, plan_id, status, provider, price_rub, started_at, expires_at, updated_at
                FROM ta_subscriptions
                WHERE owner_id = ?
                """,
                (clean_owner,),
            ).fetchone()
        if not row:
            plan = get_plan("free")
            return {
                "ownerId": clean_owner,
                "planId": plan["id"],
                "planName": plan["name"],
                "priceRub": 0,
                "priceFormatted": "0 ₽",
                "status": "active",
                "provider": "free",
                "startedAt": None,
                "expiresAt": None,
                "isPaid": False,
            }
        pid = normalize_plan_id(row["plan_id"])
        status = str(row["status"] or "active")
        expires_at = row["expires_at"]
        if pid != "free" and expires_at:
            try:
                exp_dt = datetime.fromisoformat(str(expires_at))
                if exp_dt.tzinfo is None:
                    exp_dt = exp_dt.replace(tzinfo=timezone.utc)
                if exp_dt < datetime.now(timezone.utc):
                    pid = "free"
                    status = "expired"
            except ValueError:
                pass
        plan = get_plan(pid)
        eff_price = int(plan["priceRub"] if pid != "free" else 0)
        return {
            "ownerId": clean_owner,
            "planId": plan["id"],
            "planName": plan["name"],
            "priceRub": eff_price,
            "priceFormatted": plan["priceFormatted"],
            "status": status,
            "provider": str(row["provider"] or ("free" if pid == "free" else "demo")),
            "startedAt": str(row["started_at"] or "") or None,
            "expiresAt": str(expires_at or "") or None,
            "isPaid": pid != "free",
        }

    def set_subscription(
        self,
        owner_id: str,
        plan_id: str,
        *,
        price_rub: int | None = None,
        provider: str = "demo",
        duration_days: int = 30,
    ) -> dict[str, Any]:
        from .subscriptions import get_plan

        clean_owner = str(owner_id or "demo-teacher").strip() or "demo-teacher"
        plan = get_plan(plan_id)
        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.isoformat()
        eff_price = int(price_rub) if price_rub is not None else int(plan["priceRub"])
        if plan["id"] == "free":
            eff_price = 0
            eff_provider = "free"
            expires_iso = None
        else:
            eff_provider = str(provider or "demo")[:32]
            expires_iso = (now_dt + timedelta(days=max(1, int(duration_days or 30)))).isoformat()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO ta_subscriptions (
                    owner_id, plan_id, status, provider, price_rub, started_at, expires_at, updated_at
                ) VALUES (?, ?, 'active', ?, ?, ?, ?, ?)
                ON CONFLICT(owner_id) DO UPDATE SET
                    plan_id = excluded.plan_id,
                    status = 'active',
                    provider = excluded.provider,
                    price_rub = excluded.price_rub,
                    started_at = excluded.started_at,
                    expires_at = excluded.expires_at,
                    updated_at = excluded.updated_at
                """,
                (clean_owner, plan["id"], eff_provider, eff_price, now_iso, expires_iso, now_iso),
            )
            self._conn.commit()
        return self.get_subscription(clean_owner)
