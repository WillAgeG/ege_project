# Вектор ЕГЭ

Образовательная платформа подготовки к ОГЭ/ЕГЭ-2027, маркетплейс репетиторов с механикой торга `±50 ₽` и расписанием `10:00–20:00` (`UTC+9` ↔ `UTC+3`), конструктором интерактивных курсов, проверкой домашних заданий, мессенджером, живым брендбуком `/brandbook`, ИИ-помощником преподавателя `/teacher-agent` (DeepSeek Harness + GigaChat 3) и контуром аналитики **Polars / Sales ETL**.

## Структура проекта

> Подробная схема зависимостей и инвариантов — в [ARCHITECTURE.md](ARCHITECTURE.md) и `README.md` каждого слоя.

- **[`ux-ui/`](ux-ui/README.md)** — автономная дизайн-система `@vektor-ege/ui-kit` v1.2.0 (`/brandbook`, `/fees`): токены [`tokens.json`](ux-ui/tokens.json), 5 таблиц стилей [`ux-ui/styles/`](ux-ui/styles), `56` SVG-иконок и орнаментов [`icons.js`](ux-ui/components/icons.js) (`EGE.ui`), hh-компоненты [`hh-components.js`](ux-ui/components/hh-components.js) (`EGE.hh`), DataViz-графики [`charts.js`](ux-ui/components/charts.js) (`EGE.charts`), адаптивные таблицы 1..15+ колонок [`tables.js`](ux-ui/components/tables.js), UI-каталог из `27` карточек [`kit.js`](ux-ui/components/kit.js) (`EGE.kit`) и подсайты брендбука [`brandbook/`](ux-ui/brandbook).
- **[`frontend/`](frontend/README.md)** — zero-bundler SPA (HTML5 / CSS3 / ES6+ IIFE): [`index.html`](frontend/index.html), [`design-studio.html`](frontend/design-studio.html), оркестратор [`app.js`](frontend/app.js), клиентский движок банка [`bank-core.js`](frontend/bank-core.js), ядро [`core/`](frontend/core) (11 модулей, включая `EGE.api`, `EGE.realtime`, `phone-pay.js`), экраны [`views/`](frontend/views) (22 модуля: маркетплейс, кабинет преподавателя, конструктор курсов, 13 шаблонов заданий [`course-templates.js`](frontend/views/course-templates.js), проверка ДЗ, мессенджер и 7 модулей ИИ-помощника), стили [`styles/`](frontend/styles) (9 файлов), каталоги [`data/`](frontend/data) (4 файла) и банк заданий [`subjects/`](frontend/subjects) (39 файлов).
- **[`backend/`](backend/README.md)** — FastAPI ASGI-бэкенд (сервер **Granian** + `orjson`): точка входа [`main.py`](backend/main.py), SSR-оболочка [`shell.py`](backend/shell.py), конфигурация [`config.py`](backend/config.py), доменные роутеры [`api/`](backend/api) (`auth_docs`, `marketplace`, `payments`, `payouts`, `media`, `chat`, `courses` с Rust-песочницей `pydantic_monty`, `feedback`, `realtime_calendar`, `telegram`, `admin`, `ta_*`), ИИ-помощник [`teacher_agent/`](backend/teacher_agent) (DeepSeek Harness SDK, LibreOffice Kit, MCP, GigaChat 3 / OneKey / Gemini) и инфраструктурные сервисы (эквайринг ЮKassa / Pally, выплаты, чеки ФНС НПД, OTP, Telegram-бот, планировщик, мониторинг, бэкапы).
- **[`databases/`](databases/README.md)** — слой хранения данных (`auto | sqlite | dual | postgres`): модульный SQLite WAL [`sqlite/`](databases/sqlite) (12 файлов, 37 таблиц), PostgreSQL 17 Dual-Write с транзакционным аутбоксом `outbox.kafka_outbox` [`postgres/`](databases/postgres) (12 файлов), SQL-миграция [`001_initial_sqlite.sql`](databases/migrations/001_initial_sqlite.sql), 16 ревизий **Alembic** [`alembic/versions/`](databases/alembic/versions), проверка статуса [`migrations_status.py`](databases/migrations_status.py) и изолированная БД ИИ-агента `teacher_agent.db` (21 таблица `ta_*`).
- **[`admin_streamlit/`](admin_streamlit/README.md)** — отдельная операционная админ-панель на **Streamlit** (`:8501`) поверх Headless Admin REST API (`/api/admin/*`) с `6` разделами: «Главная», «Споры и возвраты», «Репетиторы», «Выплаты НПД», «Обратная связь», «Пользователи и система».
- **[`etl/`](etl/README.md)** — Big Data, **Polars (`LazyFrame`)**, источники и **Sales-аналитика**: [`sources/ykt_tg_max_schema.py`](etl/sources/ykt_tg_max_schema.py), пайплайн [`pipelines/tutors_polars_pipeline.py`](etl/pipelines/tutors_polars_pipeline.py), расчёт GMV и сплита `94% / 5% + 1% СБП` [`sales/sales_metrics.py`](etl/sales/sales_metrics.py), озеро [`warehouse/`](etl/warehouse) (`bronze/` → `silver/` → `gold/`) и [`requirements-etl.txt`](etl/requirements-etl.txt).
- **[`tests/`](tests)** — `28` pytest-сьютов (`test_server.py`, `test_teacher_agent_*.py`, `test_dsh_worker.py`, `test_payments`/`test_yookassa`/`test_pally`/`test_payouts_npd`, `test_dualwrite_pg.py`, `test_deploy_prod.py`, `test_etl.py`, `test_ctx_engine.py` и др.) + [`check_app.js`](tests/check_app.js).
- **[`tools/`](tools)**, **[`scripts/`](scripts)** и **[`bank/`](bank)** — структурно-полнотекстовый движок контекста [`tools/ctx.py`](tools/ctx.py) и MCP [`tools/ctx_mcp.py`](tools/ctx_mcp.py), редактор банка [`tools/bank.html`](tools/bank.html), управляющие скрипты [`scripts/site_ctl.sh`](scripts/site_ctl.sh), [`scripts/admin_ctl.sh`](scripts/admin_ctl.sh), [`scripts/sync_and_check.sh`](scripts/sync_and_check.sh) и E2E-проверка [`scripts/verify_contest_scenarios.py`](scripts/verify_contest_scenarios.py).

## Быстрый старт и тесты

### 1. Web-стек (Granian + FastAPI + Frontend + SQLite / PG17)

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt pytest
cp .env.example .env   # опционально: ИИ-ключи, ЮKassa/Pally, OAuth, PostgreSQL

# Локальный запуск Granian (по умолчанию на :8770 через скрипт или вручную на :8000):
./scripts/site_ctl.sh start
# либо вручную:
.venv/bin/python -m granian --interface asgi --host 127.0.0.1 --port 8770 --workers 1 --http auto --ws backend.main:app
```

Полный прогон тестов:

```bash
bash scripts/sync_and_check.sh   # UI Kit + JS smoke + pytest (28 сьютов)
# или по отдельности:
.venv/bin/pytest -q
node tests/check_app.js   # на macOS: /System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc tests/check_app.js
```

### 2. Streamlit-админка и редактор банка CSV

```bash
./scripts/admin_ctl.sh start          # http://127.0.0.1:8501
python3 .claude/serve.py              # http://localhost:8765/tools/bank.html — статический просмотр и экспорт bank/bank.csv
```

### 3. Data Engineering / ETL-контур (Polars + Parquet + DuckDB)

Зависимости аналитики изолированы в [`etl/requirements-etl.txt`](etl/requirements-etl.txt):

```bash
python3 -m venv .venv-etl
.venv-etl/bin/pip install -r etl/requirements-etl.txt pytest
.venv-etl/bin/pytest -v tests/test_etl.py
```

## Где хранится состояние пользователя (`docs` OLTP)

В [`databases/sqlite/auth_docs.py`](databases/sqlite/auth_docs.py) / [`databases/postgres/auth_docs.py`](databases/postgres/auth_docs.py) (`DOC_NAME_RE`, синхронизируется с `localStorage`):

| Документ | Что внутри |
|---|---|
| `profile` | имя, роль, целевые баллы, даты экзаменов |
| `prog-bio`, `prog-rus`, `prog-chem` | статистика ответов по вопросам и отметки прочитанных конспектов |
| `plan` | отметки плана поступления и пользовательские задачи |
| `mocks` | пробные варианты |
| `essays` | сохранённые сочинения Задания 27 и баллы ИИ К1–К10 |
| `market` | состояние витрины маркетплейса пользователя |
| `tutor-cabinet` | настройки кабинета, ставок и слотов преподавателя |
| `calendar-sync` | настройки и фид синхронизации календаря (`.ics` / Google Calendar) |
| `courses` | прогресс прохождения интерактивных курсов |
| `log-ГГГГ-ММ` | учебный журнал занятий |

## Деплой (РФ 152-ФЗ и Railway)

- **Прод-контур в РФ (`Selectel` / `Timeweb Cloud` / `Yandex Cloud`):** [`docker-compose.yml`](docker-compose.yml) поднимает связку `PostgreSQL 17` (в изолированной сети `backend_internal`), `migrate` (`alembic upgrade head`), `app` (Granian, `${WEB_CONCURRENCY:-2}` воркера), `admin` (Streamlit), `pg-backup`, `Caddy 2.9` с авто-HTTPS (либо профиль [`Nginx + Certbot`](deploy/nginx/docker-compose.nginx.yml)) и опциональные профили `rustus` (TUS 1.0.0 загрузка файлов до 5 ГБ) и `bot-polling`. Инструкция, preflight (`deploy/scripts/preflight_rf.sh`) и бэкапы (`deploy/scripts/backup_postgres.sh`) — в **[`docs/DEPLOY_RF_152FZ.md`](docs/DEPLOY_RF_152FZ.md)** и [`.env.prod.example`](.env.prod.example).
- [`Dockerfile`](Dockerfile) собирает non-root образ (Python 3.13 + **Granian** + **`rustic` 0.12.0** + `ffmpeg` + предзагруженный LibreOffice Kit в `DSH_RESOURCE_CACHE=/app/.dsh-cache` + `ux-ui/`, `frontend/`, `backend/`, `databases/`, `alembic.ini`).
- [`.github/workflows/ci.yml`](.github/workflows/ci.yml) на каждом push / PR запускает `pytest -q` и `node tests/check_app.js`.

## Документация

- **[`docs/README.md`](docs/README.md)** — единое оглавление всей документации проекта.
- **[`GEMINI.md`](GEMINI.md)** и **[`docs/context/README.md`](docs/context/README.md)** — компактный роутер контекста и `13` атомарных справок в `docs/context/` (`ai/`, `product/`, `infra/`, ядро).
- **[`README_CONTEST.md`](README_CONTEST.md)** — ИИ-помощник преподавателя `/teacher-agent` (DeepSeek Harness + GigaChat 3, 14 MCP-инструментов, режимы «Чат»/«Работа», 10 сценариев ТЗ).
- **[`docs/COURSE_TEMPLATES.md`](docs/COURSE_TEMPLATES.md)** — 13 интерактивных форматов ОГЭ/ЕГЭ в конструкторе курсов и Rust-песочница Python (`pydantic_monty`).
- **[`ARCHITECTURE.md`](ARCHITECTURE.md)**, **[`REPOSITORIES.md`](REPOSITORIES.md)**, **[`ROADMAP_UNCONNECTED.md`](ROADMAP_UNCONNECTED.md)** — схема слоёв, карта 7 репозиториев экосистемы и матрица контуров.
