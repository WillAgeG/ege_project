# REPOSITORIES.md — Карта 7 независимых репозиториев экосистемы «Вектор ЕГЭ»

> [!NOTE]
> Вся платформа разделена на **7 независимых Git-репозиториев** в каталоге `/Users/aleksej/Documents/vektor-super-app/`: к пяти базовым сервисам (`vektor-main :8770`, `vektor-postgres :5432`, `vektor-polars-engine`, `vektor-airflow :8085`, `vektor-grafana :3000`) добавлены обособленный **Headless API сервер (`vektor-api :8771`)** и автономный **Zero-API UI Kit & Brandbook (`vektor-ui-kit :8772`)**. Основной веб-репозиторий (`vektor-main`) поддерживает как автономный запуск на SQLite WAL (`granian --workers 1`), так и **живой режим Dual-Write (`DB_MODE="dual"`) или PostgreSQL 17 (`vektor-postgres :5432`)** с транзакционным аутбоксом `outbox.kafka_outbox`, отдельной Streamlit-админкой (`admin_streamlit :8501`), Realtime-хабом (`SSE` / `WebSocket`), двусторонней синхронизацией календарей `.ics` / Google Calendar (`Asia/Yakutsk UTC+9` ↔ `Europe/Moscow UTC+3`) и встроенным ИИ-помощником `/teacher-agent` (DeepSeek Harness + GigaChat 3).

---

## 1. Сводный реестр 7 репозиториев

| № | Репозиторий | Абсолютный путь | Порт / Режим | Назначение, схемы и ключевой стек |
|---|---|---|---|---|
| **1** | **`vektor-main`**<br>*(SPA + ИИ-помощник + Full-Stack + Streamlit)* | `/Users/aleksej/Documents/vektor-super-app/vektor-main` | **`8770`** (Web/API/WS)<br>**`8501`** (Streamlit Admin) | Основная платформа «Вектор ЕГЭ»: SPA-оболочка на `window.EGE` (ученик `/student`, преподаватель `/tutor`, ИИ-помощник `/teacher-agent` на DeepSeek Harness SDK + GigaChat 3, конструктор курсов с 13 форматами и Rust-песочницей `pydantic_monty`, проверка ДЗ `/tutor-homework`, мессенджер), клиент `frontend/core/api.js` (`EGE.api`), FastAPI + Granian (`backend/main.py`, `backend/shell.py`, `backend/api/*`, `backend/teacher_agent/*`), эквайринг ЮKassa / Pally + выплаты НПД, хранилища SQLite WAL (37 таблиц + `teacher_agent.db` 21 таблица) + PG17 Dual-Write (`databases/`, 16 миграций Alembic), админка `admin_streamlit/` (`:8501`), тесты `tests/check_app.js` и 28 `pytest`-сьютов. |
| **2** | **`vektor-api`**<br>*(Headless FastAPI REST / SSE / WS / Admin API)* | `/Users/aleksej/Documents/vektor-super-app/vektor-api` | **`8771`**<br>(Headless JSON / SSE / WS) | Чистый headless API-сервер (`backend/api/{__init__,auth_docs,realtime_calendar,admin}.py`, `create_api_app`) без HTML и статики UI Kit: авторизация OAuth/scrypt, документы прогресса, Realtime SSE/WS, `.ics`/GCal синк, Admin API (`/api/admin/*`) и OpenAPI `/docs` с CORS для `:8770` и `:8772`. |
| **3** | **`vektor-ui-kit`**<br>*(Standalone Zero-API Design System & Brandbook)* | `/Users/aleksej/Documents/vektor-super-app/vektor-ui-kit` | **`8772`**<br>(Static / Brandbook стенд) | Обособленная дизайн-система `@vektor-ege/ui-kit` (`ux-ui/package.json` v1.2.0, zero `fetch`/`EventSource`/`WebSocket`/`EGE.api`): дизайн-токены (`tokens.json`), `56` иконок, `27` карточек каталога Brandbook, `5` пресетов `EGE.charts.dataTableHTML` (`1..15+` колонок), графики `monotoneCubicPath`, Admin UI Kit компоненты и стенд `tests/check_uikit.js`. |
| **4** | **`vektor-postgres`**<br>*(PostgreSQL 17 OLTP + Outbox + Gold Marts)* | `/Users/aleksej/Documents/vektor-super-app/vektor-postgres` | **`5432`**<br>(PostgreSQL 17, БД `vektor_ege` + `airflow_meta`) | Серверная реляционная СУБД PostgreSQL 17 со схемами: `oltp.*` (пользователи, сессии, `docs JSONB`, репетиторы, слоты `10:00–23:00`, заявки `±50 ₽`, эскроу `94% / 5% + 1% СБП`, выплаты, платежи, чаты), `telemetry.user_events`, `outbox.kafka_outbox` (конверты событий Kafka), `bronze.*`, `silver.*` и `gold.*` (аналитические витрины). |
| **5** | **`vektor-polars-engine`**<br>*(Bare-Metal Polars Lakehouse on Apple M4 Pro)* | `/Users/aleksej/Documents/vektor-super-app/vektor-polars-engine` | **Bare-metal CLI**<br>(`arm64`, без сетевого порта) | Нативный высокопроизводительный движок обработки данных на Apple M4 Pro (`polars` `LazyFrame` + `pyarrow` + `duckdb` + `psycopg`): слои `warehouse/bronze/*.parquet` → `warehouse/silver/*.parquet` → `warehouse/gold/*.parquet`, синхронизация витрин в PostgreSQL (`silver.*`, `gold.*`) и замер throughput в `gold.engine_benchmarks`. |
| **6** | **`vektor-airflow`**<br>*(Apache Airflow Orchestrator)* | `/Users/aleksej/Documents/vektor-super-app/vektor-airflow` | **`8085`**<br>(Airflow Webserver & Scheduler) | Оркестратор расписаний и DAG-пайплайнов (метабаза `airflow_meta` в PostgreSQL `:5432`): запуск bare-metal задач `vektor-polars-engine`, расчёт эскроу/выплат `94% / 5% + 1% СБП`, обработка очереди `outbox.kafka_outbox` и логирование запусков в `gold.pipeline_runs`. |
| **7** | **`vektor-grafana`**<br>*(Grafana BI & Data Platform Observability)* | `/Users/aleksej/Documents/vektor-super-app/vektor-grafana` | **`3000`**<br>(Grafana HTTP Server) | Провижининг datasource `vektor-postgres` (`127.0.0.1:5432`) и живых дашбордов (**«Вектор ЕГЭ · Бизнес и Clickstream аналитика»** `vektor_super_analytics.json` и **«Вектор ЕГЭ · Data Platform (Polars M4 Pro, Airflow, Kafka Outbox)»** `vektor_data_platform.json`). |

---

## 2. Сквозная схема потоков данных (ASCII Data Flow)

```text
+-----------------------------------------------------------------------------------+
| 1. BROWSER / SPA SHELL (vektor-main :8770)  <-- UI-Kit & Brandbook (:8772)        |
|    - Vanilla JS SPA (window.EGE) + @vektor-ege/ui-kit (ux-ui/, 27 каталогов)      |
|    - Кабинеты /student, /tutor, /teacher-agent (DeepSeek Harness), /market, /fees |
|    - Централизованный HTTP-клиент EGE.api (frontend/core/api.js, 20 групп)        |
|    - Realtime-клиент (frontend/core/realtime.js): SSE + WebSocket + BroadcastChan |
|    - Отдельная Streamlit-админка: admin_streamlit/app.py (:8501, 6 разделов)      |
+-----------------------------------------+-----------------------------------------+
                                          |
                                          | HTTP / JSON / SSE / WS (/api/*)
                                          v
+-----------------------------------------------------------------------------------+
| 2. GRANIAN + FASTAPI BACKEND (vektor-main / vektor-api :8771)                     |
|    - backend/api/{auth_docs,marketplace,payments,payouts,media,chat,courses,      |
|      feedback,realtime_calendar,telegram,admin,ta_*}.py + orjson                  |
|    - teacher_agent/*: DeepSeek Harness SDK, LibreOffice Kit, MCP, GigaChat 3      |
|    - LIVE Admin REST (/api/admin/* с X-Admin-Token) + Prometheus /metrics         |
|    - LIVE DualWriteDatabase (databases/postgres/dual_write.py, DB_MODE="dual")    |
|      синхронно пишет в SQLite WAL (.local_data/app.db) И в PostgreSQL 17 (:5432)  |
+-----------------------------------------+-----------------------------------------+
                                          |
                                          | LIVE TCP 127.0.0.1:5432 (БД vektor_ege)
                                          v
+-----------------------------------------------------------------------------------+
| 3. POSTGRESQL 17 (vektor-postgres :5432)                                          |
|    - oltp.*               : users, user_identities, oauth_states, sessions,       |
|                             docs (JSONB), tutors, lesson_requests, escrow_holds   |
|                             (94%/5%+1% СБП), payment_intents, payout_requests     |
|    - outbox.kafka_outbox  : LIVE транзакционная очередь событий (Envelope v1)     |
|    - telemetry.user_events: сырые события кликстрима и логов пользователей        |
|    - bronze.* / silver.* / gold.* : витрины цен, GMV, воронки, бенчмарки и раны   |
+--------------------+-----------------------------------------+--------------------+
                     |                                         ^
                     | Outbox Relay / CDC                      | Запись витрин
                     v                                         | (silver.*, gold.*)
+----------------------------------------+                     |
| 4. [KAFKA / REDPANDA — FUTURE BUS]     |                     |
|    - vektor.user.clickstream.v1        |                     |
|    - vektor.market.bids.v1             |                     |
|    - vektor.payments.ledger.v1         |                     |
|    - vektor.study.attempts.v1          |                     |
|    - vektor.tutors.raw.v1              |                     |
+--------------------+-------------------+                     |
                     |                                         |
                     | Стримы и батчи событий                  |
                     v                                         |
+--------------------------------------------------------------+--------------------+
| 5. POLARS ON APPLE M4 PRO (vektor-polars-engine — Bare-Metal arm64 CLI / Parquet) |
|    - Оркестрация по расписанию из vektor-airflow (:8085 -> gold.pipeline_runs)    |
|    - Bronze Parquet : сырые дампы Ykt / TG / WA / MAX, кликстрим и ставки         |
|    - Silver Parquet : нормализация телефонов (+7), дедупликация в pl.LazyFrame    |
|    - Gold Parquet   : витрины GMV (94%/5%+1% СБП), Якутск vs Москва и метрики     |
+--------------------------------------------------------------+--------------------+
                                                               |
                                                               | SQL-запросы (:5432)
                                                               v
+-----------------------------------------------------------------------------------+
| 6. GRAFANA (vektor-grafana :3000, datasource uid: "vektor-postgres")              |
|    - Дашборд 1: Вектор ЕГЭ · Бизнес и Clickstream аналитика                       |
|    - Дашборд 2: Вектор ЕГЭ · Data Platform (Polars M4 Pro, Airflow, Kafka Outbox) |
+-----------------------------------------------------------------------------------+
```

---

## 3. Скрипты запуска и проверки каждого репозитория

### 3.1 `vektor-main` — Web SPA, ИИ-помощник, API & Streamlit Admin (`127.0.0.1:8770`, `:8501`)

```bash
cd /Users/aleksej/Documents/vektor-super-app/vektor-main

# Вариант А: Автономный zero-config запуск (SQLite WAL, Granian на :8770)
./scripts/site_ctl.sh start
./scripts/admin_ctl.sh start

# Вариант Б: Боевой запуск в режиме Dual-Write (SQLite WAL + PostgreSQL 17 + outbox.kafka_outbox)
DATABASE_URL="postgresql://postgres@127.0.0.1:5432/vektor_ege" DB_MODE="dual" \
  .venv/bin/python -m granian --interface asgi --host 127.0.0.1 --port 8770 --workers 1 --http auto --ws backend.main:app

# Проверка статуса хранилища и полный прогон тестов
curl -sf http://127.0.0.1:8770/api/health/storage
bash scripts/sync_and_check.sh
```

### 3.1a `vektor-api` — Headless FastAPI (`127.0.0.1:8771`)

```bash
cd /Users/aleksej/Documents/vektor-super-app/vektor-api
./scripts/api_ctl.sh start
curl -sf http://127.0.0.1:8771/api/admin/architecture
/Users/aleksej/Documents/vektor-super-app/vektor-main/.venv/bin/pytest -q
```

### 3.1b `vektor-ui-kit` — Standalone UI Kit & Brandbook (`127.0.0.1:8772`)

```bash
cd /Users/aleksej/Documents/vektor-super-app/vektor-ui-kit
./scripts/uikit_ctl.sh start
curl -sf http://127.0.0.1:8772/ | head -n 5
/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc tests/check_uikit.js
```

### 3.2 `vektor-postgres` — PostgreSQL 17 (`127.0.0.1:5432`)

```bash
cd /Users/aleksej/Documents/vektor-super-app/vektor-postgres

# Инициализация/запуск кластера PostgreSQL 17 на 127.0.0.1:5432, накатка DDL и сидов
./scripts/ctl.sh init && ./scripts/ctl.sh start && ./scripts/ctl.sh migrate && ./scripts/ctl.sh seed

# Проверка готовности и автотестов схемы
/opt/homebrew/opt/postgresql@17/bin/pg_isready -h 127.0.0.1 -p 5432 -U postgres -d vektor_ege
.venv/bin/pytest -q
```

### 3.3 `vektor-polars-engine` — Bare-Metal Polars на Apple M4 Pro (CLI / Parquet)

```bash
cd /Users/aleksej/Documents/vektor-super-app/vektor-polars-engine

# Запуск пайплайна Bronze -> Silver -> Gold Parquet и синхронизации витрин с PostgreSQL 17
.venv/bin/python -m vektor_polars.cli run-all --db-url postgresql://postgres@127.0.0.1:5432/vektor_ege
.venv/bin/python -m vektor_polars.cli benchmark --rows 250000 --db-url postgresql://postgres@127.0.0.1:5432/vektor_ege

# Проверка arm64 Polars и тестов витрин
.venv/bin/pytest -q
```

### 3.4 `vektor-airflow` — Оркестратор DAG-пайплайнов (`127.0.0.1:8085`)

```bash
cd /Users/aleksej/Documents/vektor-super-app/vektor-airflow

# Запуск Airflow на порту 8085 (метабаза airflow_meta в PostgreSQL 127.0.0.1:5432)
./scripts/airflow_ctl.sh start

# Проверка здоровья и автотестов DAG
curl -sf http://127.0.0.1:8085/api/v2/monitor/health
.venv/bin/pytest -q
```

### 3.5 `vektor-grafana` — BI-дашборды и мониторинг платформы (`127.0.0.1:3000`)

```bash
cd /Users/aleksej/Documents/vektor-super-app/vektor-grafana

# Запуск локального grafana-server на 127.0.0.1:3000 с provisioning из ./provisioning
./scripts/grafana_ctl.sh start

# Проверка API здоровья, наличия обоих дашбордов и тестов провижининга
curl -sf http://127.0.0.1:3000/api/health
/Users/aleksej/Documents/vektor-super-app/vektor-main/.venv/bin/pytest -q
```
