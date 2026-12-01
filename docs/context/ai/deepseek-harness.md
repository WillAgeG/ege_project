# Контекст: Движок DeepSeek Harness (`deepseek-harness-sdk`)

> Изолированная песочница режима «Работа» для [`teacher-agent.md`](teacher-agent.md): прогретый пул сессий, мультимодальность, ревью-блокировки и инструменты агента.

## 1. Архитектура DSH (`backend/teacher_agent/`)

| Файл / Компонент | Роль |
|---|---|
| `dsh_worker.py` | Жизненный цикл демонов/пула сессий, запуск `Session.run`, трассировка шагов |
| `dsh_config.py` | Чтение ENV `DSH_*`, профили провайдеров, разрешения и патч-файлы |
| `dsh_workspace.py` | Проектная изоляция `workspace-write` (`./`), синхронизация файлов сессии |
| `dsh_events.py` | Нормализация стриминговых событий и трасс в UI-формат |
| `dsh_mcp_bridge.py` | Мост `mcp-vektor` (`streamable-http`) между песочницей DSH и `TeacherAgentTools` + dynamic tool gating (`allowed_tools` с авто-понижением `show_*` → data-only при необходимости) |
| `office_preview.py` | `office.render_images()` через LibreOffice Kit (`tool-office` + `skill-office`) для превью `.pptx/.pdf/.docx/.xlsx` прямо под ответом; системный кэш `DSH_RESOURCE_CACHE=/app/.dsh-cache` |

## 2. Интерактивные возможности и 8 тумблеров `#ta-perm-popover`
- **Мультимодальный ввод:** фото конспектов и заданий передаются через `Session.run(input=[...])` в ту же прогретую сессию с доступом к файлам проекта.
- **Режимы разрешений:** `Request Review` (честная блокировка `approval_requests=True` + карточка «Подтверждение команды · Ревью» через `/dsh-worker/approvals/*`), `Default`, `Auto`, `Turbo`.

| Тумблер в `#ta-perm-popover` | Флаги / Расширения DSH | Назначение |
|---|---|---|
| **Субагенты** | `tool-subagent`, `tool-subagent-control` | Параллельная проверка пачки работ |
| **Форк субагента** | `tool-subagent-fork` | Ответвление субагента с копией истории диалога |
| **Команда агентов** | `tool-agent-team`, `agent-team` | Общая доска задач для команды агентов |
| **Пайплайны** | `tool-workflow` (`workflow`) | Декларативные многошаговые сценарии (`pipeline`/`parallel`/`phase`) |
| **Навыки `SKILL.md`** | `tool-skill`, `skill-filesystem` | Динамические навыки (`skills/vektor-{practice-design,batch-grading}/SKILL.md`) |
| **Веб-источники** | `tool-web` | Поиск и загрузка актуальных материалов в сети |
| **Карточки уточнения** | `tool-ask-user` (`on_user_question`) | Нативные вопросы в UI (`/dsh-worker/questions/*`) перед действием |
| **Ресурсы MCP** | `mcp-resources` (`list/read_mcp_resource`) | Read-only каталог `vektor://` ([`mcp_resources.py`](../../../backend/teacher_agent/mcp_resources.py)) для «Чата» и «Работы» + UI `#ta-res-modal` |

## 3. Серверные расписания и фоновые задачи (вместо эфемерных песочниц)
- Нативные DSH-инструменты `tool-jobs` и `tool-schedule` намеренно отключены в `dsh_config.py`, так как при пуле демонов песочницы и перезапусках сервера их состояние теряется.
- Вместо них на уровне бэкенда реализованы [`cron_utils.py`](../../../backend/teacher_agent/cron_utils.py), [`store_automations.py`](../../../backend/teacher_agent/store_automations.py) и [`automation_runner.py`](../../../backend/teacher_agent/automation_runner.py) (подключены к `BackgroundScheduler` + lifespan API):
  - **7 MCP-инструментов `mcp-vektor`:** `create_scheduled_task`, `list_scheduled_tasks`, `update_scheduled_task`, `start_background_job`, `list_background_jobs`, `get_background_job`, `cancel_background_job`.
  - **UI-модалка «Автоматизация»** (`#ta-auto-toggle`, `#ta-auto-modal`) с вкладками **«Расписания (Cron)»** и **«Фоновые задачи»** и живым поллингом статусов.

## 4. Проверка
```bash
.venv/bin/python -m pytest tests/test_dsh_worker.py tests/test_teacher_agent_automations.py tests/test_teacher_agent_mcp_resources.py tests/test_teacher_agent_vision.py tests/test_teacher_agent_decision_and_ui_blocks.py -q
```
