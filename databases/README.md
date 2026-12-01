# Databases — Слой баз данных и миграций «Вектор»

Единое операционное хранилище платформы — **PostgreSQL 17** (`oltp.*`, `outbox.kafka_outbox`, `teacher_agent.*`, `ctx_index.*`) под управлением **Alembic** и задел под аналитику DuckDB.

## Актуальная структура

| Папка / файл | Статус | Назначение |
| :--- | :--- | :--- |
| [`common.py`](common.py) | **В проде** | Общие типы (`User`, `StorageError`), `scrypt`-криптография, валидаторы, расчёт комиссий `94%/5%+1%`, утилиты телефонного белого списка. |
| [`postgres/`](postgres/store.py) | **В проде (PG 17 only)** | Модульный коннектор **PostgreSQL 17** (`schema`, `auth_docs`, `calendar_realtime`, `marketplace`, `payments`, `payouts`, `media`, `chat`, `telegram`, `admin`, `store.py`) с фабрикой `create_store(settings)`, пулом `psycopg_pool` и транзакционным аутбоксом `outbox.kafka_outbox` (`Canonical Event Envelope v1`). |
| [`alembic/versions/`](alembic/versions) & [`migrations_status.py`](migrations_status.py) | **Актуально (`0001..0019`)** | 19 версионированных миграций Alembic (`20261123_0001_baseline_schema` … `20261201_0019_user_blacklist`) и диагностический хелпер статуса схемы. |
| [`analytics/`](analytics) | **Задел под Big Data** | Каталог под локальное/облачное аналитическое хранилище (**DuckDB** поверх Parquet-витрин `etl/warehouse/gold/`). |

> ИИ-помощник преподавателя `/teacher-agent` использует схему `teacher_agent` в той же PostgreSQL 17 БД (`23` таблицы `ta_*`, модули [`backend/teacher_agent/store.py`](../backend/teacher_agent/store.py)).

## Принципы работы со слоем БД

1. Никаких прямых `psycopg.connect(...)` внутри роутов `backend/api/` — эндпоинты работают через `PostgresDatabase`, возвращаемый `create_store(settings)`.
2. Дампы и временные артефакты (`.dump`, `.wal`) не коммитятся в Git (в `.gitignore`).
3. Подробная схема PostgreSQL 17 (`oltp.*`, `outbox.kafka_outbox`, `teacher_agent.*`): [`../docs/context/databases.md`](../docs/context/databases.md).
