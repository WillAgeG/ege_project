# Контекст: База данных PostgreSQL 17 (`databases/` и `vektor-postgres`)

> [!CAUTION]
> Порт `127.0.0.1:5432` может принадлежать сторонним БД (`superset_db`) — не трогать! Локальный PostgreSQL 17 Вектора (`vektor-postgres/scripts/ctl.sh`): `127.0.0.1:5433` (`vektor_ege`, `airflow_meta`).

## 1. PostgreSQL 17 и хранилище

Фабрика `create_store(settings)` в [`databases/postgres/store.py`](../../databases/postgres/store.py) возвращает `PostgresDatabase` (пул `psycopg_pool`, модули `schema`, `auth_docs`, `calendar_realtime`, `marketplace`, `payments`, `payouts`, `media`, `chat`, `telegram`, `admin`). SQLite и `DualWriteDatabase` полностью удалены.

- **Схема `oltp.*`:** пользователи, `user_identities`, `oauth_states`, `sessions`, `rate_limit_hits`, `phone_otp_codes(_v2)`, `docs` (`JSONB`), `tutors`, `tutor_slots`, `lesson_requests`, `escrow_holds` (`94%/5%+1%`), `wallets`, `wallet_ledger`, `payment_intents`, `payment_refunds`, `npd_receipts`, `payout_requests`, `media_assets`, `tutor_verifications`, `feedback_tickets`, `feedback_attachments`, `chat_*`, `support_*`, `admin_phone_whitelist`, `user_blacklist`, `calendar_*`, `realtime_notifications`.
- **Схема `teacher_agent.*`:** 23 таблицы `ta_*` ИИ-помощника преподавателя ([`backend/teacher_agent/store.py`](../../backend/teacher_agent/store.py), [`ai/teacher-agent.md`](ai/teacher-agent.md)).
- **Схема `ctx_index.*`:** индекс символов, роутов и доков с GIN `TSVECTOR` ([`tools/ctx.py`](../../tools/ctx.py)).
- **`DOC_NAME_RE`:** `^(profile|plan|mocks|essays|market|tutor-cabinet|calendar-sync|courses|prog-[a-z]+|log-\d{4}-\d{2})$`.

## 2. Transactional Outbox и миграции Alembic

- **`outbox.kafka_outbox`:** транзакционный аутбокс (`PostgresDatabase._insert_outbox`, **Canonical Event Envelope v1**, `schema_version: "1.0.0"`, 6 топиков `vektor.{user.clickstream,market.bids,payments.ledger,study.attempts,tutors.raw,support.raw}.v1`).
- **`telemetry.*`, `bronze/silver/gold.*`:** события кликстрима и Medallion-витрины Polars/Airflow.
- **Миграции (`databases/alembic/versions/`):** `19` ревизий Alembic (`20261123_0001_baseline_schema` … `20261201_0019_user_blacklist`) + [`migrations_status.py`](../../databases/migrations_status.py).
