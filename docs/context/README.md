# База контекста (`docs/context/`) — карта 13 атомарных шардов

Модульная библиотека справок (уровень 2) для точечного чтения через `python3 tools/ctx.py doc <топик>` или MCP `ctx_doc`. Полное оглавление документации проекта — [`docs/README.md`](../README.md).

## Карта шардов по 4 группам

| Группа | Топик `ctx.py doc` | Файл | Зона ответственности |
|---|---|---|---|
| **Платформа** | `overview` | [`overview.md`](overview.md) | Сайты, роли, меню Ученика/Преподавателя, 7 репо, запуск |
| **Платформа** | `ux-ui` | [`ux-ui.md`](ux-ui.md) | Дизайн-токены Light/OLED/Sakha, `5` CSS, `56` иконок, `27` карточек, Zero-API |
| **Платформа** | `frontend` | [`frontend.md`](frontend.md) | Порядок загрузки `index.html`, `core/api.js` (20 групп), `views/`, `app.js` |
| **Платформа** | `backend` | [`backend.md`](backend.md) | Granian + FastAPI, `shell.py`, карта 12 роутеров, ENV-переменные |
| **Продукт** | `marketplace` (`payments`) | [`product/marketplace-payments.md`](product/marketplace-payments.md) | Торг `±50 ₽`, слоты `UTC+9`/`UTC+3`, эскроу `94%/5%+1%`, ЮKassa/Pally, НПД |
| **Продукт** | `courses` (`homework`) | [`product/courses-homework.md`](product/courses-homework.md) | Конструктор курсов (`13` форматов), Rust Monty `/run-python`, проверка ДЗ |
| **ИИ и DSH** | `teacher-agent` (`agent`) | [`ai/teacher-agent.md`](ai/teacher-agent.md) | `/teacher-agent`, 14 MCP, защита HMAC, GigaChat 3/OneKey/Gemini, `ta_*` |
| **ИИ и DSH** | `dsh` (`deepseek-harness`) | [`ai/deepseek-harness.md`](ai/deepseek-harness.md) | DeepSeek Harness SDK, LibreOffice `render_images()`, `Request Review`, 7 тумблеров |
| **Данные и Инфра** | `databases` (`db`) | [`databases.md`](databases.md) | PostgreSQL 17 (`oltp.*`, `teacher_agent.*`), `outbox.kafka_outbox`, Alembic (`0001..0019`) |
| **Данные и Инфра** | `etl` | [`etl.md`](etl.md) | `vektor-main/etl/`, `vektor-polars-engine`, Airflow, Grafana, 5 топиков Kafka |
| **Данные и Инфра** | `admin` (`ops`) | [`infra/admin-ops.md`](infra/admin-ops.md) | `admin_streamlit` (`:8501`), планировщик, `rustic`-бэкапы, алерты, `/metrics` |
| **Данные и Инфра** | `deploy` (`security`) | [`infra/deploy-security.md`](infra/deploy-security.md) | Прод-стек РФ 152-ФЗ, Caddy/Nginx, Rustus TUS (`5 ГБ`), CSRF, OTP-шлюзы, S3 |
| **Данные и Инфра** | `token-economy` (`tokens`) | [`token-economy.md`](token-economy.md) | Устройство `tools/ctx.py`, команды CLI и stdio MCP `tools/ctx_mcp.py` |
