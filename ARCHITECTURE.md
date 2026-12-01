# Архитектура проекта «Вектор ЕГЭ»

> Компактный роутер контекста вынесен в [**GEMINI.md**](GEMINI.md), единое оглавление документации — в [**docs/README.md**](docs/README.md), карта 13 атомарных справок — в [**docs/context/README.md**](docs/context/README.md).

> **Коротко:** Проект организован в **6 независимых доменных слоёв** в корне репозитория `vektor-main` — `ux-ui/`, `frontend/`, `backend/` (включая `backend/teacher_agent/`), `databases/`, `admin_streamlit/`, `etl/` — чтобы дизайн-система, zero-bundler SPA, ASGI API, ИИ-движок DeepSeek Harness, базы данных, внутренняя админка и аналитика Polars масштабировались независимо.

---

## 1. Доменные слои: что где лежит и почему

| Слой | Папка / ключевые файлы | Технологический стек | Зачем вынесено отдельно |
| :--- | :--- | :--- | :--- |
| **1. UX/UI** | [`ux-ui/`](ux-ui/README.md) · [`tokens.json`](ux-ui/tokens.json) · [`styles/`](ux-ui/styles) · [`components/`](ux-ui/components) · [`brandbook/`](ux-ui/brandbook) | CSS Tokens (`#0070FF` / OLED `#000`), Inter / IBM Plex Mono, `56` SVG-иконок, DataViz `EGE.charts`, таблицы `1..15+` колонок | Единый контракт визуала в стиле **hh.ru**, `27` карточек `EGE.kit.CATALOG_ITEMS` и стенд `/brandbook` + `/fees` без единого API-вызова (`Zero-API`). |
| **2. Frontend** | [`frontend/`](frontend/README.md) · [`index.html`](frontend/index.html) · [`app.js`](frontend/app.js) · [`core/`](frontend/core) · [`views/`](frontend/views) · [`styles/`](frontend/styles) · [`data/`](frontend/data) · [`subjects/`](frontend/subjects) | Zero-bundler SPA (HTML5 / CSS3 / ES6+ IIFE под `EGE`), `localStorage` + `EGE.api` + SSE/WS, `@container` адаптив | Мгновенная загрузка и тестирование через `node` / `jsc`; банк заданий (`39` файлов), маркетплейс (`±50 ₽`), кабинет преподавателя, курсы (`13` форматов), проверка ДЗ, мессенджер и модули `/teacher-agent` (`7` JS + `5` CSS). |
| **3. Backend & Teacher Agent** | [`backend/`](backend/README.md) · [`main.py`](backend/main.py) · [`shell.py`](backend/shell.py) · [`api/`](backend/api) · [`teacher_agent/`](backend/teacher_agent/orchestrator.py) | Python 3.13, **Granian** (ASGI + HTTP/WS) + `FastAPI` + `orjson`, `httpx`, **DeepSeek Harness SDK**, LibreOffice Kit, `pydantic_monty` (Rust), ЮKassa / Pally, ФНС НПД | Модульные роутеры (`/api/auth/*`, `/api/docs*`, `/api/market/*`, `/api/payments/*`, `/api/payouts/*`, `/api/media/*`, `/api/chats/*`, `/api/courses/*`, `/api/feedback`, `/api/realtime/*`, `/api/calendar/*`, `/api/telegram/*`, `/api/admin/*`, `/api/teacher-agent/*`) и строгий allowlist статики. |
| **4. Databases** | [`databases/`](databases/README.md) · [`sqlite/`](databases/sqlite) · [`postgres/`](databases/postgres) · [`alembic/`](databases/alembic/versions) · [`analytics/`](databases/analytics) | **SQLite 3 WAL** (37 таблиц + `teacher_agent.db` 21 таблица) · **PostgreSQL 17 Dual-Write** + `outbox.kafka_outbox` + 16 ревизий Alembic | HTTP-роуты не содержат SQL напрямую: фабрика `create_store` поддерживает режимы `auto \| sqlite \| dual \| postgres`. |
| **5. Admin Panel** | [`admin_streamlit/`](admin_streamlit/README.md) · [`app.py`](admin_streamlit/app.py) | Python 3.13, **Streamlit** (`:8501`), `ADMIN_API_TOKEN` | Вся операционная модерация (6 разделов: KPI/система, споры и возвраты, репетиторы/дипломы, выплаты НПД/ЮKassa, обратная связь, планировщик/бэкапы) вынесена из публичного SPA. |
| **6. ETL & Big Data** | [`etl/`](etl/README.md) · [`sources/`](etl/sources) · [`pipelines/`](etl/pipelines) · [`sales/`](etl/sales) · [`warehouse/`](etl/warehouse) · [`requirements-etl.txt`](etl/requirements-etl.txt) | **Polars (`LazyFrame`)**, PyArrow / Parquet (Medallion `bronze → silver → gold`), DuckDB | Парсинг анкет **Доски Ykt / TG / WA / MAX** и расчёт Sales-аналитики (`94% / 5% + 1% СБП`, воронка тарифов) изолированы от web-образа Docker. |

---

## 2. Поток данных и HTTP-маршрутизация

```text
Браузер
  ├── GET /, /student, /tutor, /teacher-agent, /landing, /market, /brandbook, /fees ──► backend/shell.py ──► frontend/index.html (+ EGE_HOST)
  ├── GET /design, /studio ──► frontend/design-studio.html; /privacy, /terms, /refunds ──► backend/legal.py
  ├── GET /ux-ui/{styles,components,brandbook,assets}/* ──► ux-ui/... (строгий allowlist)
  ├── GET /app.js, /bank-core.js, /styles/*, /core/*, /views/*, /data/*, /subjects/*, /assets/* ──► frontend/...
  ├── POST /tus/* ──► (прод профиль) rustus TUS 1.0.0 ──► /api/teacher-agent/uploads/rustus-hook
  └── /api/* (кроме teacher-agent) ──► backend/api/* ──► databases/{sqlite,postgres}/store.py (SQLite WAL / PG17 + outbox.kafka_outbox)
  └── /api/teacher-agent/* ──► backend/api/ta_*.py ──► backend/teacher_agent/{orchestrator,dsh_worker,store}.py (teacher_agent.db + DSH + MCP)

Операционная панель (внутренняя)
  admin_streamlit/app.py (:8501) ──► GET/POST /api/admin/* (X-Admin-Token)

Аналитика (вне web-рантайма)
  Источники (Доска Ykt / TG / WA / MAX)
     └──► etl/sources/ykt_tg_max_schema.py
            └──► warehouse/bronze/
                   └──► etl/pipelines/tutors_polars_pipeline.py (Polars LazyFrame)
                          └──► warehouse/silver/ ──► warehouse/gold/*.parquet
                                                        └──► etl/sales/sales_metrics.py & databases/analytics/
```

Обращения к `/backend/*`, `/databases/*`, `/etl/*`, `/tools/*`, `/docs/*`, `/GEMINI.md`, `/.env` и path traversal `../` через HTTP жёстко режутся статусом `404` в [`backend/shell.py`](backend/shell.py).

---

## 3. Важные инварианты (что нельзя ломать при правках)

1. **Порядок `<script>` в [`frontend/index.html`](frontend/index.html):** все модули (`subjects/*`, `data/*`, `bank-core.js`, `core/*`, `ux-ui/*`, `views/*`, включая модули `teacher-agent-*`, `course-builder*`, `homework-review`) подключаются **до** `<script src="app.js"></script>`. `frontend/views/admin.js` отсутствует в `index.html` (проверяется [`tests/check_app.js`](tests/check_app.js)).
2. **Allowlist и [`Dockerfile`](Dockerfile) при добавлении директорий:** новые папки клиентской статики синхронно добавляются в [`backend/shell.py`](backend/shell.py), [`Dockerfile`](Dockerfile) (`COPY ...`) и [`tests/test_server.py`](tests/test_server.py).
3. **Zero-API в `ux-ui/`:** внутри `ux-ui/` запрещены `fetch(`, `EventSource`, `WebSocket`, `EGE.api`, `EGE.tutors`.
4. **Инварианты дизайн-системы ([`ux-ui/tokens.json`](ux-ui/tokens.json)):**
   - В inline `<style>` внутри [`frontend/index.html`](frontend/index.html) остаются `--accent: #0070ff` (Light) и `--accent: #1d7bff` (Dark).
   - Уведомления строго оранжевые (`#F97316` / `#FB923C`), профи-ставка выше рынка — фиолетовая (`#7C3AED` / `#A78BFA`), зелёный (`#16A34A` / `#22C55E`) — статус подтверждения/успеха.
   - Шаг торга на маркетплейсе — **`±50 ₽`**; комиссия (`94%` репетитору / `5%` сервис + `1%` шлюз СБП с учеников площадки; `98%` со своих учеников) скрыта на карточке подбора и раскрывается на `/fees` и в [`etl/sales/sales_metrics.py`](etl/sales/sales_metrics.py).
5. **Безопасный JS без вложенных backticks:** внутри template literals не используйте символ `` ` `` (заменяйте на `<code>...</code>` в HTML).
6. **Охрана публикации ИИ-агента:** в `LLM_ALLOWED_TOOL_NAMES` ([`mcp_registry.py`](backend/teacher_agent/mcp_registry.py)) не должно быть инструментов прямой публикации — подтверждение идёт только по кнопке пользователя с HMAC `previewToken`.

---

## 4. Команды проверки

```bash
# Полная проверка (UI-Kit + JS smoke + pytest)
bash scripts/sync_and_check.sh

# По отдельности:
.venv/bin/python -m pytest -q
node tests/check_app.js
/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc tests/check_app.js
```

## 5. Стек и DataViz-модуль

- **Отдельный UI Kit ([`ux-ui/`](ux-ui/README.md))**: визуальные компоненты (`EGE.ui`, `EGE.hh`, `EGE.charts`, `EGE.kit`) полностью изолированы от бизнес-данных `frontend/data/*` и `frontend/views/*`. Модуль [`ux-ui/components/charts.js`](ux-ui/components/charts.js) отвечает за DataViz (6 стилей графиков, сплайн Фрича–Карлсона `monotoneCubicPath`, `multiLineChartHTML`, `donutChartHTML`), а [`ux-ui/components/tables.js`](ux-ui/components/tables.js) — за `dataTableHTML` (`1..15+` колонок).
- Компактный справочник по всем слоям и маршрутам — в [`GEMINI.md`](GEMINI.md) и `docs/context/*.md`.
