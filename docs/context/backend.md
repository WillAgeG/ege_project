# Контекст: Backend FastAPI (`backend/` и `vektor-api`)

> Ядро **FastAPI + Granian + `orjson`** без зависимостей от HTML/UI-Kit (`:8770` `vektor-main`, `:8771` `vektor-api`). Детали доменов: [`ai/teacher-agent.md`](ai/teacher-agent.md), [`product/marketplace-payments.md`](product/marketplace-payments.md), [`product/courses-homework.md`](product/courses-homework.md), [`infra/admin-ops.md`](infra/admin-ops.md), [`infra/deploy-security.md`](infra/deploy-security.md).

## 1. Карта роутеров и модулей `backend/`

| Модуль (`backend/`) | Роль и префиксы маршрутов |
|---|---|
| `main.py`, `config.py`, `fast_json.py` | `create_app()`, `Settings` (`DATABASE_URL`, `DATA_DIR`), `FastORJSONResponse` |
| `shell.py`, `legal.py` | SSR SPA (`/`, `/student`, `/tutor`, `/teacher-agent`, `/landing`, `/market`, `/brandbook*`, `/fees`, `/design`), `/privacy`/`/terms`/`/refunds`, SEO и allowlist статики |
| `api/__init__.py` | `create_api_router`, `create_api_app`, `CsrfOriginMiddleware` |
| `api/auth_docs.py`, `ai.py` | `/api/health`, `/api/health/storage`, `/api/me*`, OTP, `scrypt` `/api/auth/*`, OAuth PKCE, `/api/docs*`, `/api/ai` (`50/ч`) |
| `api/{marketplace,payments,payouts}.py` | Витрина, ставки `±50 ₽`, эскроу `94%/5%+1%`, **ЮKassa** / **Pally**, возвраты, **ФНС НПД** |
| `api/{chat,realtime_calendar,telegram}.py` | Мессенджер `/api/chats*`, SSE/WS `/api/realtime/*`, `.ics`/GCal `/api/calendar/*`, бот `/api/telegram/*` |
| `api/courses.py` | Каталог курсов, ДЗ, Rust-песочница `pydantic_monty.Monty` (`/api/courses/run-python`) |
| `api/{media,feedback,admin}.py` | S3/локальные файлы WebP, фидбек, Admin REST `/api/admin/*` и `/metrics` |
| `api/teacher_agent.py` + `ta_*.py` (`8`) | ИИ-помощник `/api/teacher-agent/*` + `backend/teacher_agent/*` (`dsh_*`, `orchestrator*`, `store*`, `automation_runner.py`, `cron_utils.py`) |

## 2. Ключевые эндпоинты (`python3 tools/ctx.py routes`)
- `GET /api/health` → строго `{"ok": True, "db": "ok", "ai": ...}`; `GET /api/health/storage` → `mode` + `outboxPending`.
- Остальные эндпоинты разделены по `12` роутерам (см. таблицу выше и [`product/marketplace-payments.md`](product/marketplace-payments.md), [`ai/teacher-agent.md`](ai/teacher-agent.md), [`infra/admin-ops.md`](infra/admin-ops.md)).

## 3. ENV-переменные ([.env.example](../../.env.example))
- **БД и сервер:** `DATABASE_URL` (`postgresql://postgres@127.0.0.1:5433/vektor_ege`), `DATA_DIR` (по умолчанию `.local_data`), `WEB_CONCURRENCY` (`2+` воркеров)
- **Доступ и домен:** `ADMIN_REQUIRE_AUTH`, `ADMIN_API_TOKEN`, `METRICS_TOKEN`, `SESSION_DAYS`, `INVITE_CODE`, `PUBLIC_BASE_URL`, `CORS_ORIGINS`
- **ИИ-провайдеры:** `AI_PROVIDER`, `GEMINI_API_KEY` / `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `OPENROUTER_API_KEY`, `CONTEST_GIGACHAT_*`, `DSH_*`, `ONEKEY_API_KEY`
- **Платежи, медиа, боты, бэкапы:** `PAYMENTS_PROVIDER`, `YOOKASSA_*`, `PALLY_*`, `PAYOUTS_*`, `NPD_*`, `MEDIA_*`, `S3_*`, `TELEGRAM_*`, `WHATSAPP_*`, `SMS_*`, `BACKUP_*`, `RUSTUS_*`
