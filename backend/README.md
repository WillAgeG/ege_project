# Backend — Python API, ИИ-помощник и сервисы «Вектор»

Серверный слой на **FastAPI + Granian** с модульным разделением API (`backend/api/`), ИИ-помощника преподавателя (`backend/teacher_agent/`), платёжных/коммуникационных сервисов и слоя хранения (`databases/`).

## Технологический стек

- **Web / ASGI:** Python 3.13, **Granian** (`--interface asgi --workers 1` под SQLite WAL или `--workers ${WEB_CONCURRENCY:-2}` под PostgreSQL 17), `FastAPI >= 0.115`, **`orjson`** ([`fast_json.py`](fast_json.py)).
- **HTTP-клиент и Realtime:** `httpx`, SSE / WebSocket (`RealtimeBroker` в [`realtime.py`](realtime.py) с поддержкой PostgreSQL `LISTEN/NOTIFY`).
- **Аутентификация:** `scrypt`-хеширование паролей (`databases/`), HTTP-only cookie `pvm_session`, OTP (Telegram Gateway / WABA / SMS РФ в [`otp_delivery.py`](otp_delivery.py)) + Google / GitHub OAuth 2.0 (PKCE).
- **ИИ и песочницы:** GigaChat 3, Gemini, OpenAI, Anthropic, OpenRouter ([`ai.py`](ai.py)); **DeepSeek Harness SDK**, LibreOffice Kit (`office_preview.py`), `python-pptx` и `reportlab`/PDF в [`teacher_agent/`](teacher_agent/orchestrator.py); **Rust-песочница Pydantic Monty (`pydantic_monty`)** для проверки Python-кода в [`api/courses.py`](api/courses.py).
- **Платежи и эксплуатация:** эквайринг **ЮKassa API v3** ([`yookassa.py`](yookassa.py)) и **Pally** ([`pally.py`](pally.py)), выплаты Б2С ([`payouts.py`](payouts.py)) и чеки **ФНС НПД** ([`npd_fns.py`](npd_fns.py)), S3/локальное медиа ([`media_storage.py`](media_storage.py)), Telegram-бот ([`telegram_bot.py`](telegram_bot.py)), планировщик ([`scheduler.py`](scheduler.py)), бэкапы `rustic`/AES-256 ([`backups.py`](backups.py)), алерты и `/metrics` ([`monitoring.py`](monitoring.py), [`observability.py`](observability.py)).

## Структура `backend/`

| Путь | Роль |
| :--- | :--- |
| [`main.py`](main.py) | Точка входа `create_app()` / `app`: композиция `create_api_app` + `register_shell_routes`. |
| [`shell.py`](shell.py) | SSR-оболочка SPA (`/`, `/student`, `/tutor`, `/teacher-agent`, `/landing`, `/market`, `/brandbook`, `/fees`, `/design`, `/privacy`, `/terms`, `/refunds`) и строгий `static_assets` allowlist для `frontend/` и `ux-ui/`. |
| [`config.py`](config.py) | Загрузка `Settings` (БД, ИИ, OAuth, ЮKassa/Pally, НПД, S3, OTP, планировщик, аналитика); `DB_PATH` по умолчанию `.local_data/app.db` или `/data/app.db`. |
| [`api/`](api/__init__.py) | `12` доменных роутеров: `auth_docs.py`, `marketplace.py`, `payments.py`, `payouts.py`, `media.py`, `chat.py`, `courses.py`, `feedback.py`, `realtime_calendar.py`, `telegram.py`, `admin.py`, а также модульный роутер ИИ-помощника `teacher_agent.py` (`ta_common.py`, `ta_sessions.py`, `ta_courses.py`, `ta_files_hw.py`, `ta_dsh_billing.py`, `ta_projects_remote.py`, `ta_proposals.py`). |
| [`teacher_agent/`](teacher_agent/orchestrator.py) | Оркестратор (`orchestrator*.py`), движок **DeepSeek Harness** (`dsh_*.py`, `office_preview.py`, `skills/*/SKILL.md`), 14 MCP-инструментов без прямой публикации (`mcp_registry.py`, `tools.py`), хранилище `store*.py` (`teacher_agent.db`), RAG/роутинг/экспорт PPTX & PDF/проверка ДЗ/биллинг. |

## Запуск

```bash
# Из корня репозитория (рекомендуется):
./scripts/site_ctl.sh start

# Либо вручную на нужном порту:
.venv/bin/python -m granian --interface asgi --host 127.0.0.1 --port 8770 --workers 1 --http auto --ws backend.main:app
```

> Доменный справочник Backend FastAPI: [`../docs/context/backend.md`](../docs/context/backend.md) (роутер: [`../GEMINI.md`](../GEMINI.md)).
