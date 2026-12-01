# Контекст: ИИ-помощник `/teacher-agent`

> ИИ-агент преподавателя (`/teacher-agent`), модели, подписки и MCP-защита. Стек **DeepSeek Harness** вынесен в [`deepseek-harness.md`](deepseek-harness.md), ТЗ и сценарии — в [`README_CONTEST.md`](../../../README_CONTEST.md).

## 1. Режимы, MCP и модели

| Аспект | Реализация |
|---|---|
| **Режимы** | **Чат** (read-only поиск и расписание, панель «Чаты») · **Работа** (проекты, песочница, артефакты, Google Drive/GitHub) · `@расписание`, `@поиск`, `@задание` |
| **MCP (`mcp_registry.py`)** | `22` инструмента без прямой публикации: data-only чтение (`get_schedule`, `search_course`), UI-карточки (`show_schedule_card`, `show_course_requirements`), единый `prepare_publish` (превью черновика / публикация темы), `prepare_assignment_proposal` (с `save_as_draft`), `prepare_announcement`, `save_draft`, `export_{presentation,pdf}`, `review_submission`, `gdrive_*`, `github_*`, `create/list/update_scheduled_task`, `start/list/get/cancel_background_job` |
| **Human-in-the-Loop** | Публикация (`/drafts/{id}/publish`, `/publish-assignment/apply`) только по клику пользователя с HMAC-SHA256 `previewToken` + `expectedVersion` (`409` при правке) |
| **Модели и тарифы** | Бесплатно без VPN: **GigaChat 3** (`GigaASR` / `SaluteSpeech` / `Giga-Embeddings`); опц. `ONEKEY_API_KEY` / `GEMINI_API_KEY` (`gemini-3.6-flash`, `gemini-3.5-flash`, `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-3-flash-preview`, `gemma-4-31b-it`, `gemini-embedding-2`), авто-fallback с недоступного GigaChat → Gemini Flash, резервный голос `gemini-3.5-transcribe` / `gemini-3.8-flash-tts` + роутер **`Gemini Decision 1`** (`gemini-decision-1` → `/v1beta/decisions`); подписки `0 / 490 / 1 990 / 9 900 ₽` ([`subscriptions.py`](../../../backend/teacher_agent/subscriptions.py)) |

## 2. Модульная структура и БД (`PostgreSQL 17`, схема `teacher_agent`)

| Слой | Модули |
|---|---|
| **API (`backend/api/`)** | [`teacher_agent.py`](../../../backend/api/teacher_agent.py) + `8` модулей: `ta_common`, `ta_sessions`, `ta_courses`, `ta_files_hw`, `ta_dsh_billing`, `ta_projects_remote`, `ta_proposals`, `ta_automations` |
| **Ядро (`backend/teacher_agent/`)** | `orchestrator.py` + `orchestrator_{dsh,fallback,helpers}.py` + `decision_router.py` (`Gemini Decision 1` + per-turn dynamic tool gating) + `ui_blocks.py` (типизированные `uiBlocks[]`, разделение data vs UI без regex-эвристик); `mcp_resources.py`, `automation_runner.py`, `cron_utils.py`, `tools.py`, `course_advisor.py`, `rag_search.py`, `semantic_router.py`, `temporal.py`, `pptx_export.py`, `pdf_export.py`, `chunk_uploads.py`, `remote_sources.py`, `config.py`, `seed.py` |
| **PostgreSQL (`teacher_agent.*`)** | `store.py` + `store_{common,courses,publishing,artifacts,sessions,homework_usage,automations}.py` (`23` таблицы `ta_*`) |
| **Frontend (`frontend/`)** | `views/teacher-agent-{state,voice,local,cards,rail,actions,auto,resources}.js` + `teacher-agent.js` (`resolveDisplayArtifacts` по `uiBlocks[]`); `styles/teacher-agent{,-comm,-rail,-sub,-cards,-auto,-resources}.css` |

## 3. Проверка
```bash
.venv/bin/python -m pytest tests/test_teacher_agent_*.py tests/test_semantic_router_and_temporal.py -q
.venv/bin/python scripts/verify_contest_scenarios.py
```
