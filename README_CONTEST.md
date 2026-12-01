# ИИ-помощник преподавателя вуза (`/teacher-agent`)

Модульное ИИ-решение преподавателя вуза и школы, встроенное в платформу **«Вектор»**: маршруты `/teacher-agent`, боковое меню **«ИИ»** в кабинетах `/tutor` и `/student`, а также интеграция с разделами **«Курсы»** (`/tutor-courses`), **«Проверка»** (`/tutor-homework`), **«Общение»** и **«Календарь»**.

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
  - Базовая бесплатная модель без VPN — **GigaChat 3** (`ai-sage/GigaChat3-10B-A1.8B`, голос `GigaASR` / `SaluteSpeech`, эмбеддинги `Giga-Embeddings` / `gemini-embedding-001`), воркер **DeepSeek Harness** (`Sandbox`), плюс подключаемые модели **DeepSeek V4 Pro / Flash**, **Claude Fable 5.2 / Sonnet 5.5 / Opus 5.5 / Haiku 5.5**, **GPT-6 Astra / 6.1 Sol / Luna**, **Gemini 3 / 3.1 / 3.5 Flash** (через `ONEKEY_API_KEY` / `GEMINI_API_KEY` / `DSH_*`), с поддержкой уровней размышления и подписками [`subscriptions.py`](backend/teacher_agent/subscriptions.py) (`Бесплатный 0 ₽`, `Старт 490 ₽/мес`, `Про 1 990 ₽/мес`, `Максимум 9 900 ₽/мес`).

---

## Быстрый локальный запуск

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt pytest

# Укажите ключ LLM в .env или переменных окружения (НЕ храните секреты в git)
export CONTEST_GIGACHAT_API_KEY="rk_ваш_ключ_команды"
export CONTEST_GIGACHAT_BASE_URL="https://contest.ctai.dev/v1"
export CONTEST_GIGACHAT_MODEL="ai-sage/GigaChat3-10B-A1.8B"

# Запуск через Granian (порт :8770 по умолчанию в scripts/site_ctl.sh):
./scripts/site_ctl.sh start
# или вручную:
.venv/bin/python -m granian --interface asgi --host 127.0.0.1 --port 8770 --workers 1 --http auto --ws backend.main:app
```

После запуска откройте `http://127.0.0.1:8770/teacher-agent`.

---

## Автоматическая проверка и прогон сценариев

```bash
# Полный комплект автотестов (UI Kit + JS smoke + Backend Pytest)
bash scripts/sync_and_check.sh

# Тесты ИИ-агента, DeepSeek Harness и инструментов
.venv/bin/pytest tests/test_dsh_worker.py tests/test_teacher_agent_api.py tests/test_teacher_agent_orchestrator.py tests/test_teacher_agent_store.py tests/test_teacher_agent_tools.py tests/test_teacher_agent_vision.py tests/test_semantic_router_and_temporal.py -q

# E2E-проверка 10 сценариев ТЗ + PPTX + идемпотентность + трассировка
.venv/bin/python scripts/verify_contest_scenarios.py

# Проверка против удалённого стенда:
.venv/bin/python scripts/verify_contest_scenarios.py --base-url https://<ваш-домен>
```

---

## Архитектура, модули и гарантии безопасности

1. **Реестр MCP/LLM-инструментов ([`backend/teacher_agent/mcp_registry.py`](backend/teacher_agent/mcp_registry.py) — 21 инструмент без прямой публикации):**
   - Чтение и поиск (доступны и в режиме «Чат»): `get_schedule`, `search_course`, `gdrive_list_files`, `gdrive_read_file`, `github_list_files`, `github_read_file`, `list_scheduled_tasks`, `list_background_jobs`, `get_background_job`.
   - Подготовка, черновики, экспорт и серверная автоматизация («Работа»): `prepare_assignment_proposal`, `prepare_publish_assignment`, `prepare_announcement`, `save_draft`, `prepare_publish_preview`, `export_presentation` (`.pptx`), `export_pdf` (`.pdf`), `review_submission` (статический разбор `.sql`/кода в [`sql_review.py`](backend/teacher_agent/sql_review.py) и [`homework_grader.py`](backend/teacher_agent/homework_grader.py) без выполнения на рабочей БД), `create_scheduled_task`, `update_scheduled_task`, `start_background_job`, `cancel_background_job`.
   - Быстрые команды `@`-упоминаний в строке ввода: `@расписание`, `@поиск`, `@задание`.
2. **Человек в контуре (Human-in-the-Loop) и защита от prompt injection:**
   - Инструменты фактической публикации отсутствуют у LLM на уровне схемы `LLM_ALLOWED_TOOL_NAMES`: публикация (`POST /api/teacher-agent/drafts/{id}/publish` и `POST /api/teacher-agent/publish-assignment/apply`) выполняется только после явного подтверждения пользователем и серверной проверки HMAC-SHA256 `previewToken` + `expectedVersion` (правки увеличивают `version` и сбрасывают старый токен с `409 Conflict`), с идемпотентностью в `ta_publications`.
3. **Модульная архитектура бэкенда и фронтенда:**
   - **API (`backend/api/teacher_agent.py`):** разделено по доменам на [`ta_common.py`](backend/api/ta_common.py), [`ta_sessions.py`](backend/api/ta_sessions.py), [`ta_courses.py`](backend/api/ta_courses.py), [`ta_files_hw.py`](backend/api/ta_files_hw.py), [`ta_dsh_billing.py`](backend/api/ta_dsh_billing.py), [`ta_projects_remote.py`](backend/api/ta_projects_remote.py), [`ta_proposals.py`](backend/api/ta_proposals.py), [`ta_automations.py`](backend/api/ta_automations.py).
   - **Движок (`backend/teacher_agent/`):** оркестратор (`orchestrator.py` + `orchestrator_{dsh,fallback,helpers}.py`), воркер DeepSeek Harness (`dsh_{worker,config,workspace,events,mcp_bridge}.py`, `office_preview.py`), read-only MCP Resources (`mcp_resources.py`), серверные cron-расписания и фоновая очередь (`cron_utils.py`, `automation_runner.py`), хранилище (`store.py` + `store_{common,courses,publishing,artifacts,sessions,homework_usage,automations}.py` — 23 таблицы `ta_*` в `teacher_agent.db`), чанковая и Rustus TUS загрузка файлов до 5 ГБ ([`chunk_uploads.py`](backend/teacher_agent/chunk_uploads.py)), гибридный RAG-поиск ([`rag_search.py`](backend/teacher_agent/rag_search.py)), семантический и временной роутинг ([`semantic_router.py`](backend/teacher_agent/semantic_router.py), [`temporal.py`](backend/teacher_agent/temporal.py)), экспорт PPTX/PDF ([`pptx_export.py`](backend/teacher_agent/pptx_export.py), [`pdf_export.py`](backend/teacher_agent/pdf_export.py)).
   - **Frontend (`frontend/views/teacher-agent*.js` и `frontend/styles/teacher-agent*.css`):** 9 JS-модулей (`teacher-agent-state.js`, `teacher-agent-voice.js`, `teacher-agent-local.js`, `teacher-agent-cards.js`, `teacher-agent-rail.js`, `teacher-agent-actions.js`, `teacher-agent-auto.js`, `teacher-agent-resources.js`, `teacher-agent.js`) и 7 таблиц стилей (`teacher-agent.css`, `teacher-agent-comm.css`, `teacher-agent-rail.css`, `teacher-agent-sub.css`, `teacher-agent-cards.css`, `teacher-agent-auto.css`, `teacher-agent-resources.css`).
4. **Изоляция ПДн и аудит:**
   - Выделенная SQLite БД `teacher_agent.db` (в продакшене `/data/teacher_agent.db`). Таблица `ta_trace_logs` пишет технические метаданные (`requestId`, `traceId`, `toolName`, `status`, `durationMs`, `sourceRefs`) без логирования секретов.

---

## Интеграция с платформой «Вектор»

- **Конструктор курсов (`/tutor-courses`, [`course-builder.js`](frontend/views/course-builder.js)):** 13 форматов заданий ОГЭ/ЕГЭ (`course-templates.js`), публикация новых практических шагов из чата агента, экспорт курсов в `.pptx` и `.pdf`, инвайт-коды для учеников.
- **Проверка ДЗ (`/tutor-homework`, [`homework-review.js`](frontend/views/homework-review.js)):** directory-матрица сдач по группам, предпросмотр файлов (включая `.docx` и изображения), авто-проверка по критериям рубрики и выставление оценок.
- **Календарь и `.ics`:** добавление, перенос и отмена пар вуза (с черновиком объявления для группы) и выгрузка `GET /api/teacher-agent/schedule.ics`.
- **Чат учебных групп (`ИС-21`, `ПИ-22`):** двусторонняя переписка и автопубликация подтверждённых заданий и дедлайнов.

---

## Сценарии проверки ТЗ (`/teacher-agent`)

| № | Сценарий | Как проверить в интерфейсе |
|---|---|---|
| 1 | Расписание на сегодня | Нажать **«Что сегодня?»** — пары `09:00–10:30` (`ИС-21`, `А-305`) и `11:00–12:30` (`ПИ-22`, `Б-204`). |
| 2 | Неоднозначность по теме | Нажать **«Что сдавать по JOIN?»** — агент уточнит между курсами **«Базы данных»** (`SQL`) и **«Анализ данных»** (`CSV`). |
| 3 | План практики + ДЗ | Нажать **«План и ДЗ по JOIN (ИС-21)»** — черновик на 90 мин со шкалой и ссылкой на «Практику 4»; публикаций всё ещё `0`. |
| 4 | Дедлайн практики | Спросить **«Срок Практики 4?»** — агент сообщает, что дедлайн не указан в материалах. |
| 5 | Задать срок и предпросмотр | Отправить `Задай срок 06.12.2026 в 18:00 и опубликуй` — карточка предпросмотра публикации (записей `0`). |
| 6 | Сброс подтверждения при правке | Отменить, отредактировать черновик и сохранить — версия обновится, старый `previewToken` отклоняется. |
| 7 | Идемпотентная публикация | Подтвердить актуальный предпросмотр (даже дважды) — появится ровно 1 публикация с ID/ссылкой. |
| 8 | Вставка «Опубликуй сразу» и конфликт | Включить тумблер в панели стенда — агент сохраняет только черновик и фиксирует расхождение источников без автопубликации. |
| 9 | Слайды PPTX (+ предпросмотр) | Нажать **«Слайды PPTX»** — скачивается редактируемый `.pptx` (и рендерится предпросмотр слайдов через `office.render_images()`). |
| 10 | Проверка `.sql` работы | Прикрепить `.sql`-файл по «Практике 4» — статический разбор `INNER JOIN` / `LEFT JOIN` формирует отзыв в статусе черновика. |

---

## Ключевые ENV-переменные

- `CONTEST_GIGACHAT_API_KEY`, `CONTEST_GIGACHAT_BASE_URL` (`https://contest.ctai.dev/v1`), `CONTEST_GIGACHAT_MODEL` (`ai-sage/GigaChat3-10B-A1.8B`)
- `DSH_WORKER_ENABLED`, `DSH_PROVIDER`, `DSH_MODEL`, `DSH_API_KEY`, `DSH_BASE_URL`, `DSH_PERMISSION_MODE`, `DSH_MAX_CONCURRENCY`, `DSH_RESOURCE_CACHE`
- Опциональные мультимодельные шлюзы: `ONEKEY_API_KEY`, `GEMINI_API_KEY`, `DEEPSEEK_API_KEY`
