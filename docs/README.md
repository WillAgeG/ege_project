# Документация проекта «Вектор ЕГЭ»

Единое оглавление технической и продуктовой документации репозитория `vektor-main` (трёхуровневая структура: [`GEMINI.md`](../GEMINI.md) → карты → атомарные шарды).

## 1. Корневая документация
| Документ | Назначение |
|---|---|
| [`README.md`](../README.md) | Обзор платформы, структура слоёв, быстрый старт Granian/ETL и деплой |
| [`ARCHITECTURE.md`](../ARCHITECTURE.md) | 6 доменных слоёв, потоки HTTP/данных, жёсткие инварианты и проверка |
| [`README_CONTEST.md`](../README_CONTEST.md) | ИИ-помощник преподавателя `/teacher-agent`, DeepSeek Harness и 10 сценариев ТЗ |
| [`REPOSITORIES.md`](../REPOSITORIES.md) | Карта 7 независимых репозиториев экосистемы `/Users/aleksej/Documents/vektor-super-app/` |
| [`ROADMAP_UNCONNECTED.md`](../ROADMAP_UNCONNECTED.md) | Матрица 12 базовых контуров (LIVE / частично / backlog), Event Envelope и 5 топиков Kafka |
| [`GEMINI.md`](../GEMINI.md) | Компактный always-on роутер контекста (`<= 1 900 B`) |

## 2. Документация слоёв репозитория
| Слой | Файл | Область |
|---|---|---|
| Дизайн-система | [`ux-ui/README.md`](../ux-ui/README.md) | `@vektor-ege/ui-kit` v1.2.0, токены, `56` иконок, `27` карточек, Zero-API |
| Клиент SPA | [`frontend/README.md`](../frontend/README.md) | Zero-bundler SPA, `index.html`, `22` view-модуля, `39` файлов банка |
| Сервер API | [`backend/README.md`](../backend/README.md) | FastAPI + Granian, `12` доменных роутеров, `teacher_agent/*`, сервисы |
| Хранилища | [`databases/README.md`](../databases/README.md) | SQLite 3 WAL (`37` таблиц), PostgreSQL 17 Dual-Write, `16` миграций Alembic |
| Админка | [`admin_streamlit/README.md`](../admin_streamlit/README.md) | Streamlit-панель (`:8501`, `6` разделов поверх `/api/admin/*`) |
| Аналитика | [`etl/README.md`](../etl/README.md) | Medallion `bronze/silver/gold`, Polars `LazyFrame`, Sales-метрики |

## 3. Специализированные гайды и презентации
| Документ | Назначение |
|---|---|
| [`docs/COURSE_TEMPLATES.md`](COURSE_TEMPLATES.md) | `13` интерактивных форматов ОГЭ/ЕГЭ и Rust-песочница Python (`pydantic_monty`) |
| [`docs/DEPLOY_RF_152FZ.md`](DEPLOY_RF_152FZ.md) | Прод-контур РФ (152-ФЗ): Docker Compose, Caddy/Nginx, PG17, S3, ЮKassa/Pally, НПД |
| [`docs/business/`](business) | Грантовые и бизнес-документы (PDF/DOCX/XLSX) |
| [`presentation/README.md`](../presentation/README.md) | Тексты слайдов и генераторы презентаций |

## 4. Модульная база контекста (`docs/context/`)
Для быстрой навигации агентов с минимальным расходом токенов архитектура вынесена в **13 атомарных шардов**: см. оглавление [`docs/context/README.md`](context/README.md) или `python3 tools/ctx.py doc`.
