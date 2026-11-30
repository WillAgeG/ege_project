# GEMINI.md — Вектор ЕГЭ (роутер контекста)

Платформа ЕГЭ-2027 + маркетплейс (`±100 ₽`, `10:00–20:00`). Порты: `:8770` Web/API, `:8771` `vektor-api`, `:8772` `vektor-ui-kit`, `:5432` PG17, `:8085` Airflow, `:3000` Grafana. **Порт `55432` (PID `9188`) не трогать!**

## Экономия токенов (обязательно)
Файлы > 200 строк не читать целиком. Искать через [`tools/ctx.py`](tools/ctx.py), читать только `StartLine..EndLine`:
- `python3 tools/ctx.py search "<q>"` / `symbol "<name>" --slice` / `outline <file>`
- `python3 tools/ctx.py routes` / `actions [q]` / `doc <topic>`

## Доменные справки (`docs/context/`)
- [`overview.md`](docs/context/overview.md) — роли, экраны `VIEWS`, карта 7 репо
- [`ux-ui.md`](docs/context/ux-ui.md) — UI Kit `ux-ui/`, `vektor-ui-kit`, токены, `EGE.kit`/`charts`
- [`frontend.md`](docs/context/frontend.md) — SPA `frontend/`, `EGE.api`, таблицы вьюх, `/admin`
- [`backend.md`](docs/context/backend.md) — `backend/api/*`, `shell.py`, `vektor-api`, SSE/WS/`.ics`
- [`databases.md`](docs/context/databases.md) — SQLite WAL, PG17 Dual-Write, `outbox.kafka_outbox`
- [`etl.md`](docs/context/etl.md) — `etl/`, `Polars M4 Pro`, Airflow, Grafana, 5 Kafka-топиков
- [`token-economy.md`](docs/context/token-economy.md) — `tools/ctx.py` и MCP [`tools/ctx_mcp.py`](tools/ctx_mcp.py)
- [`REPOSITORIES.md`](REPOSITORIES.md) / [`ROADMAP_UNCONNECTED.md`](ROADMAP_UNCONNECTED.md)
- СБП (`docs/business/`): `390 / 990 / 2 190 / 4 590 / 8 900 ₽`, `PRO 1 490 ₽/мес`.

## Выбор готовых библиотек
Перед нетривиальной функцией проверь готовый аналог (PyPI/CLI/Docker): **Rust** (`arm64`+`x86_64`) — внедряй сразу; **не Rust**, если ускорит разработку — сначала спроси пользователя.

## Жёсткие инварианты
1. В `ux-ui/` запрещены `fetch(`, `EventSource`, `WebSocket`, `EGE.api`, `EGE.tutors`.
2. Единая формула: `95%/5%`.
3. `GET /api/health` строго `{"ok": True, "db": "ok", "ai": ...}`; сервер `granian` (`--workers 1` SQLite / `${WEB_CONCURRENCY:-2}` PG).
4. Allowlist статики: `backend/shell.py` + `tests/test_server.py`.

## Проверка
```bash
bash scripts/sync_and_check.sh
```
