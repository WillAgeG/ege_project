# Контекст: Обзор системы, маршруты и карта 7 репозиториев

> Входы SPA, навигация ролей и карта экосистемы. Тарифы и СБП — в [`product/marketplace-payments.md`](product/marketplace-payments.md), админка — в [`infra/admin-ops.md`](infra/admin-ops.md), команды 7 репо — в [`REPOSITORIES.md`](../../REPOSITORIES.md).

## 1. Сайты и маршруты (`backend/shell.py` + `frontend/app.js`)

| Вход / Роль | Разделы и меню | Особенности |
|---|---|---|
| **Публичные** | `/landing`, `/market`, `/brandbook`, `/brandbook/{subsite}`, `/fees`, `/design` (`/studio`), `/privacy`, `/terms`, `/refunds` | `@vektor-ege/ui-kit` v1.2.0 (`27` карточек `/brandbook`, `56` иконок), сбор раскрывается на `/fees` |
| **Ученик (`/student`, `/`)** | `5` пунктов: `Общение` (`home`), `ИИ` (`teacher-agent`), `Поиск` (`market`), `Курсы` (`tutor-courses` + `tests/subject/topic/quiz/essay/plan/stats`), `Календарь` (`study`) + `profile` | Баланс в `#side-balance-slot` (desktop) / `#top-balance-slot` (mobile) |
| **Преподаватель (`/tutor`, `/teacher`, `/cabinet`, `/teacher-agent`)** | `8` пунктов: `Заявки`, `Календарь`, `Ученики`, `Общение`, `ИИ` (`/teacher-agent`), `Поиск`, `Курсы` (`/tutor-courses`), `Проверка` (`/tutor-homework`) + `tutor-profile` | Мобильный: `4` вкладки + «Ещё»; слоты `10:00–20:00` (`UTC+9` ↔ `UTC+3`) |
| **Админка (`:8501`)** | `admin_streamlit/app.py` (`6` разделов, поверх `/api/admin/*`) | SPA-вьюхи `/admin` (`views/admin.js`) нет |

## 2. Карта 7 репозиториев (`/Users/aleksej/Documents/vektor-super-app/`)

| № | Репозиторий | Порт / Режим | Назначение |
|---|---|---|---|
| 1 | `vektor-main` | `:8770` + `:8501` | SPA (`frontend/`), UI Kit (`ux-ui/`), Granian + FastAPI (`backend/`), PG17, `admin_streamlit/` |
| 2 | `vektor-api` | `:8771` | Чистый Headless FastAPI (`/api/*`, `/docs`, CORS, без статики) |
| 3 | `vektor-ui-kit` | `:8772` | Standalone `@vektor-ege/ui-kit` v1.2.0 и `/brandbook` (Zero-API) |
| 4 | `vektor-postgres` | `:5433` | PostgreSQL 17 (`vektor_ege`, `airflow_meta`). Порты `:5432` и `:55432` сторонние — не трогать! |
| 5 | `vektor-polars-engine` | Bare-metal CLI | Нативный Polars `arm64` + ZSTD Parquet + синк витрин в PG17 |
| 6 | `vektor-airflow` | `:8085` | Apache Airflow 3.4.0, DAG'и с логом в `gold.pipeline_runs` |
| 7 | `vektor-grafana` | `:3000` | Grafana, datasource `vektor-postgres`, `2` дашборда |

## 3. Запуск и проверка
```bash
bash scripts/sync_and_check.sh
./scripts/site_ctl.sh start && ./scripts/admin_ctl.sh start
DATABASE_URL="postgresql://postgres@127.0.0.1:5433/vektor_ege" \
  .venv/bin/python -m granian --interface asgi --host 127.0.0.1 --port 8770 --workers 1 --http auto --ws backend.main:app
```
