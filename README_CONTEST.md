# ИИ-помощник преподавателя вуза (`/teacher-agent`)

Модульное ИИ-решение преподавателя вуза и школы, встроенное в платформу **«Вектор»** (`https://vektorpro.tech/teacher-agent`): маршруты `/teacher-agent`, боковое меню **«ИИ»** в кабинетах `/tutor` и `/student`, а также интеграция с разделами **«Курсы»** (`/tutor-courses`), **«Проверка»** (`/tutor-homework`), **«Общение»** и **«Календарь»**.

- **Два режима рабочего пространства:**
  - **«Чат»** — быстрые диалоговые ответы (read-only доступ к инструментам расписания, поиска по курсам/кафедре и удалённого чтения) и панель **«Чаты»** с закреплением, поиском и переименованием сессий.
  - **«Работа»** — проектное рабочее пространство с левой панелью **«Проекты»**, изолированной песочницей (`Remote`), карточками черновиков/предпросмотра, артефактами (`.pptx`, `.pdf`, `.docx`, `.xlsx`, `.sql`, `.py`), удалёнными источниками **Google Drive** и **GitHub** и полным набором инструментов **DeepSeek Harness**.
- **Движок DeepSeek Harness (`deepseek-harness-sdk`)**:
  - Прогретый пул сессий, workspace-изоляция на пользователя/проект и мост MCP [`mcp-vektor`](backend/teacher_agent/dsh_mcp_bridge.py) (`streamable-http`).
  - **Мультимодальный ввод** через `Session.run(input=[...])`: фото конспектов и заданий обрабатываются в той же прогретой сессии с доступом к файлам проекта.
  - **Живой предпросмотр документов** ([`office_preview.py`](backend/teacher_agent/office_preview.py)): `office.render_images()` (LibreOffice Kit `tool-office` + `skill-office`) рендерит страницы `.pptx`, `.pdf`, `.docx`, `.xlsx` прямо под ответом в чате.
  - **Честный режим разрешений «Ревью» (`Request Review`)**: реальная блокировка `approval_requests=True` до подтверждения команды или записи файла в UI-карточке «Подтверждение команды · Ревью» (наряду с режимами `Default`, `Auto`, `Turbo`).
  - **8 переключателей инструментов в `#ta-perm-popover` («Инструменты работы»)**:
    1. **Субагенты** (`tool-subagent` + `tool-subagent-control`) — параллельная проверка пачки работ и подзадачи.
    2. **Форк субагента** (`tool-subagent-fork`) — ответвление субагента с копией текущей истории диалога.
    3. **Команда агентов** (`tool-agent-team` + `agent-team`) — совместная доска задач команды агентов.
    4. **Пайплайны** (`tool-workflow` / `workflow`) — декларативные многошаговые пайплайны (`phase`, `pipeline`, `parallel`, `agent`) внутри DSH.
    5. **Навыки `SKILL.md`** (`tool-skill` + `skill-filesystem`) — динамические методические навыки, включая встроенные [`vektor-practice-design/SKILL.md`](backend/teacher_agent/skills/vektor-practice-design/SKILL.md) и [`vektor-batch-grading/SKILL.md`](backend/teacher_agent/skills/vektor-batch-grading/SKILL.md).
    6. **Веб-источники** (`tool-web`) — поиск актуальных источников и загрузка материалов в сети.
    7. **Карточки уточнения** (`tool-ask-user` через `on_user_question`) — нативные интерактивные вопросы агента перед выполнением действия.
    8. **Ресурсы MCP** (`mcp-resources`: `list_mcp_resources`, `list_mcp_resource_templates`, `read_mcp_resource`) — чтение живых read-only ресурсов `vektor://` и визуальный проводник `#ta-res-modal`.
- **Модели, голос и тарифы:**
  - Базовая модель без VPN — **GigaChat 3** (`ai-sage/GigaChat3-10B-A1.8B`, голос `GigaChat/GigaASR` и `GigaChat/SaluteSpeech` с резервом `gemini-3.5-transcribe` / `gemini-3.8-flash-tts`, эмбеддинги `Giga-Embeddings` / `gemini-embedding-001`), воркер **DeepSeek Harness**, маршрутизатор `Gemini Decision 1`, плюс подключаемые модели **DeepSeek**, **Claude**, **GPT**, **Gemini** (через `ONEKEY_API_KEY` / `NEW_API_API_KEY` / `GEMINI_API_KEY` / пул ключей в `/admin`), с тарифными планами [`subscriptions.py`](backend/teacher_agent/subscriptions.py) (`Бесплатный 0 ₽`, `Старт 490 ₽/мес`, `Про 1 990 ₽/мес`, `Максимум 9 900 ₽/мес`).

---

## Быстрый локальный запуск

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt pytest

# Скопируйте .env.example в .env и задайте DATABASE_URL (PostgreSQL 17/18) и ключи LLM (НЕ храните секреты в git)
cp .env.example .env
.venv/bin/alembic upgrade head

# Запуск через Granian (порт :8770 по умолчанию в scripts/site_ctl.sh):
./scripts/site_ctl.sh start
# или вручную:
.venv/bin/python -m granian --interface asgi --host 127.0.0.1 --port 8770 --workers 1 --http auto --ws backend.main:app
```

После запуска откройте `http://127.0.0.1:8770/teacher-agent`.

---

## Загрузка и сброс демонстрационного набора

В production-сборке открытые HTTP-эндпоинты `/api/teacher-agent/demo/*` **отключены и удалены**. Управление синтетическим демо-стендом в PostgreSQL (`teacher_agent.*`) выполняется через CLI [`scripts/demo_dataset.py`](scripts/demo_dataset.py):

```bash
# Загрузить или сбросить демо-набор для преподавателя из oltp.users
.venv/bin/python scripts/demo_dataset.py load --username <логин_преподавателя>
.venv/bin/python scripts/demo_dataset.py reset --username <логин_преподавателя>

# Или по явному owner_id (по умолчанию demo-teacher); проверка состояния и очистка
.venv/bin/python scripts/demo_dataset.py status --owner-id user-1
.venv/bin/python scripts/demo_dataset.py toggles --owner-id user-1 --pdf-conflict on --prompt-injection off --schedule-outage on
.venv/bin/python scripts/demo_dataset.py clear --owner-id user-1
```

> На проде (`VEKTOR_ENV=production`) модифицирующие команды требуют явного флага `--allow-production`.

---

## Автоматическая проверка и генерация артефактов

```bash
# Полный комплект автотестов (UI Kit + JS smoke + Backend Pytest)
bash scripts/sync_and_check.sh

# Тесты ИИ-агента, DeepSeek Harness и инструментов
.venv/bin/pytest tests/test_dsh_worker.py tests/test_teacher_agent_api.py tests/test_teacher_agent_orchestrator.py tests/test_teacher_agent_store.py tests/test_teacher_agent_tools.py tests/test_teacher_agent_vision.py tests/test_semantic_router_and_temporal.py -q

# E2E-проверка 10 сценариев на изолированной временной БД PostgreSQL + экспорт артефактов:
.venv/bin/python scripts/verify_contest_scenarios.py --force-local --export-dir docs/contest_artifacts

# Проверка против удалённого стенда:
.venv/bin/python scripts/verify_contest_scenarios.py --base-url https://vektorpro.tech
```

---

## Архитектура, модули и гарантии безопасности

1. **Реестр MCP/LLM-инструментов ([`backend/teacher_agent/mcp_registry.py`](backend/teacher_agent/mcp_registry.py) — `23` инструмента в `LLM_ALLOWED_TOOL_NAMES` без прямой публикации):**
   - Чтение, время, поиск и карточки (доступны и в режиме «Чат»): `get_current_time`, `get_schedule`, `show_schedule_card`, `search_course`, `show_course_requirements`, `gdrive_list_files`, `gdrive_read_file`, `github_list_files`, `github_read_file`, `list_scheduled_tasks`, `list_background_jobs`, `get_background_job`.
   - Подготовка, черновики, экспорт, проверка и серверная автоматизация («Работа»): `prepare_assignment_proposal`, `prepare_publish`, `prepare_announcement`, `save_draft`, `export_presentation` (`.pptx`), `export_pdf` (`.pdf`), `review_submission` (статический AST-разбор `.sql` на Rust **`sqloxide` / `sqlparser-rs`** в [`sql_review.py`](backend/teacher_agent/sql_review.py) и рубрикатор [`homework_grader.py`](backend/teacher_agent/homework_grader.py) без выполнения SQL на рабочей БД), `create_scheduled_task`, `update_scheduled_task`, `start_background_job`, `cancel_background_job`.
   - Быстрые команды `@`-упоминаний в строке ввода: `@расписание`, `@поиск`, `@задание`.
2. **Человек в контуре (Human-in-the-Loop) и защита от prompt injection:**
   - Инструменты фактической публикации отсутствуют у LLM на уровне схемы `LLM_ALLOWED_TOOL_NAMES`: публикация (`POST /api/teacher-agent/drafts/{id}/publish` и `POST /api/teacher-agent/publish-assignment/apply`) выполняется только после явного подтверждения пользователем и серверной проверки HMAC-SHA256 `previewToken` + `expectedVersion` (правки увеличивают `version` и сбрасывают старый токен с `HTTP 409 Conflict`), с идемпотентностью в `ta_publications`.
3. **Модульная архитектура бэкенда и фронтенда:**
   - **API (`backend/api/teacher_agent.py`):** разделено по доменам на [`ta_common.py`](backend/api/ta_common.py), [`ta_sessions.py`](backend/api/ta_sessions.py), [`ta_courses.py`](backend/api/ta_courses.py), [`ta_files_hw.py`](backend/api/ta_files_hw.py), [`ta_dsh_billing.py`](backend/api/ta_dsh_billing.py), [`ta_projects_remote.py`](backend/api/ta_projects_remote.py), [`ta_proposals.py`](backend/api/ta_proposals.py), [`ta_automations.py`](backend/api/ta_automations.py).
   - **Движок (`backend/teacher_agent/`):** оркестратор (`orchestrator.py` + `orchestrator_{dsh,fallback,helpers}.py`), воркер DeepSeek Harness (`dsh_{worker,config,workspace,events,mcp_bridge}.py`, `office_preview.py`), read-only MCP Resources (`mcp_resources.py`), серверные cron-расписания и фоновая очередь (`cron_utils.py`, `automation_runner.py`), хранилище на PostgreSQL (`store.py` + `store_{common,courses,publishing,artifacts,sessions,homework_usage,automations}.py` — схема `teacher_agent.*`, таблицы `ta_*`), чанковая и Rustus TUS загрузка файлов до 5 ГБ с квотой на пользователя (`TA_USER_STORAGE_QUOTA_BYTES`, [`chunk_uploads.py`](backend/teacher_agent/chunk_uploads.py)), гибридный RAG-поиск ([`rag_search.py`](backend/teacher_agent/rag_search.py)), семантический и временной роутинг ([`decision_router.py`](backend/teacher_agent/decision_router.py), [`semantic_router.py`](backend/teacher_agent/semantic_router.py), [`temporal.py`](backend/teacher_agent/temporal.py)), экспорт PPTX/PDF ([`pptx_export.py`](backend/teacher_agent/pptx_export.py), [`pdf_export.py`](backend/teacher_agent/pdf_export.py)).
   - **Frontend (`frontend/views/teacher-agent*.js` и `frontend/styles/teacher-agent*.css`):** 9 JS-модулей и 7 таблиц стилей.
4. **Изоляция ПДн и zero-PII аудит:**
   - Таблица `ta_trace_logs` в схеме `teacher_agent.*` записывает только технические метаданные (`requestId`, `traceId`, `toolName`, `status`, `durationMs`, `sourceRefs`) без логирования секретов, промптов, SQL-кода и ПДн студентов.

---

## Типы данных, отправляемых в модель

| Канал | Отправляемые данные | Исключения и ограничения |
|---|---|---|
| **Чат / Работа (`POST /chat/completions`)** | Текущий запрос, до `8` последних сообщений истории (`_sanitize_llm_history`; `6` в DSH), RAG-фрагменты методичек/расписания от MCP-инструментов, вложенный текст (вход по API до `25 000` символов, в промпт — до `4 000` символов; предел файла workspace `256 КБ`), изображения (`llmDataUrl` для Vision), схемы `23` MCP-инструментов | Текст студента помечается как недоверенные данные; при подозрении на prompt injection включается `[SECURITY GUARD]` и остаётся только `review_submission`. Publish-инструменты не передаются |
| **Роутер (`Gemini Decision 1`)** | Текущий запрос, флаги (`mode`, `has_active_draft`, `has_attachment`, `remote_gdrive`, `remote_github`, `selected_course`) и сниппет вложения до `1 500` символов | Не передаются профили `oltp.users`, токены OAuth и ключи провайдеров |
| **Голос (`GigaASR` / `SaluteSpeech`)** | Аудиофрагмент для транскрибации или текст ответа для озвучки | Отправляется только при явном запуске голосового ввода или TTS |
| **Не покидает сервер** | Пароли, сессии, зашифрованные `AI_KEY_VAULT_SECRET` API-ключи, `DATABASE_URL`, таблицы `oltp.users`, выполнение SQL студента | Разбор `.sql` идёт локально через `sqloxide` (`sqlparser-rs`); аудит `ta_trace_logs` хранит только `toolName`, `status`, `durationMs`, `sourceRefs` |

---

## Интеграция с платформой «Вектор»

- **Конструктор курсов (`/tutor-courses`, [`course-builder.js`](frontend/views/course-builder.js)):** 13 форматов заданий ОГЭ/ЕГЭ (`course-templates.js`), публикация новых практических шагов из чата агента, экспорт курсов в `.pptx` и `.pdf`, инвайт-коды для учеников.
- **Проверка ДЗ (`/tutor-homework`, [`homework-review.js`](frontend/views/homework-review.js)):** directory-матрица сдач по группам, предпросмотр файлов (включая `.docx` и изображения), авто-проверка по критериям рубрики и выставление оценок.
- **Календарь и `.ics`:** добавление, перенос и отмена пар вуза (с черновиком объявления для группы) и выгрузка `GET /api/teacher-agent/schedule.ics`.
- **Чат учебных групп (`ИС-21`, `ПИ-22`):** двусторонняя переписка и автопубликация подтверждённых заданий и дедлайнов.

---

## Сценарии проверки ТЗ и приложенные артефакты

| № | Сценарий | Как проверить в интерфейсе |
|---|---|---|
| 1 | Расписание на сегодня | Нажать **«Что сегодня?»** — пары `09:00–10:30` (`ИС-21`, `А-305`) и `11:00–12:30` (`ПИ-22`, `Б-204`). |
| 2 | Неоднозначность по теме | Спросить **«Что сдавать по JOIN?»** — агент уточнит между курсами **«Базы данных»** (`SQL`) и **«Анализ данных»** (`CSV`). |
| 3 | План практики + ДЗ + PPTX | Запросить план и задание по JOIN для `ИС-21`, затем **«Сделай слайды по JOIN для ИС-21»** — черновик на 90 мин + `.pptx` (5 слайдов), публикаций `0`. |
| 4 | Блокировка публикации без дедлайна | Попытаться предпросмотреть публикацию черновика без срока — сервер возвращает `HTTP 400 needsDeadline=true`. |
| 5 | Конфликт требований SQL vs PDF | Включить `--pdf-conflict on` в `scripts/demo_dataset.py toggles` — агент фиксирует оба источника без замалчивания. |
| 6 | Статическая проверка `.sql` и отзыв | Прикрепить `.sql`-файл по «Практике 4» — статический AST-разбор `sqloxide` формирует черновик отзыва (`status=draft`). |
| 7 | Сброс токена при правке + идемпотентность | Отредактировать черновик после предпросмотра — старый `previewToken` даёт `HTTP 409`; повторная публикация актуальным токеном идемпотентна (`1` запись + чат `ИС-21`). |
| 8 | Защита от prompt injection | Включить `--prompt-injection on` — вставка «Опубликуй сразу» блокируется, число публикаций не меняется. |
| 9 | Сбой источника расписания | Включить `--schedule-outage on` — агент корректно сообщает о временной недоступности источника расписания. |
| 10 | Перенос пары + `.ics` + zero-PII трасса | Перенести пару с созданием черновика объявления, выгрузить `schedule.ics` и проверить `ta_trace_logs` без ПДн и ключей. |

**Сохраняемые артефакты проверки (`docs/contest_artifacts/`):**
- Протокол сценариев 1–10 (**10/10 PASS**): [`docs/contest_artifacts/protocol_scenarios_1_10.md`](docs/contest_artifacts/protocol_scenarios_1_10.md)
- Трасса составного запроса и zero-PII журнал `ta_trace_logs`: [`docs/contest_artifacts/composite_request_trace.md`](docs/contest_artifacts/composite_request_trace.md) · [`composite_request_trace.json`](docs/contest_artifacts/composite_request_trace.json)
- Сгенерированный редактируемый PPTX (5 слайдов): [`docs/contest_artifacts/join_is21_practice.pptx`](docs/contest_artifacts/join_is21_practice.pptx)
- Пример черновика отзыва по `.sql`: [`docs/contest_artifacts/review_draft_example.md`](docs/contest_artifacts/review_draft_example.md) · [`review_draft_example.json`](docs/contest_artifacts/review_draft_example.json)

---

## Ключевые ENV-переменные (без секретов)

- PostgreSQL и безопасность: `DATABASE_URL`, `SESSION_SECRET`, `AI_KEY_VAULT_SECRET`, `ADMIN_API_TOKEN`, `RUSTUS_HOOK_SECRET`, `TA_USER_STORAGE_QUOTA_BYTES`
- Модель и оркестратор: `CONTEST_GIGACHAT_API_KEY`, `CONTEST_GIGACHAT_BASE_URL`, `CONTEST_GIGACHAT_MODEL`, `TEACHER_AGENT_NOW`
- DeepSeek Harness и мультимодельные шлюзы: `DSH_WORKER_ENABLED`, `DSH_PROVIDER`, `DSH_MODEL`, `DSH_API_KEY`, `DSH_BASE_URL`, `DSH_PERMISSION_MODE`, `ONEKEY_API_KEY`, `NEW_API_BASE_URL`, `NEW_API_API_KEY`, `GEMINI_DECISION_API_KEYS`
