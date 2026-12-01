# Контекст: Экономия токенов и поисковой движок (`tools/ctx.py` и MCP)

> Трёхуровневая модель контекста: always-on [`GEMINI.md`](../../GEMINI.md) (`< 1.8 KB`, `> 95%` экономии vs `42 188 B`) → карта [`docs/context/README.md`](README.md) → **13 атомарных шардов** + точечное чтение кода через `tools/ctx.py`.

## 1. Поисковой движок (`tools/ctx.py`)
- **Zero-dependency SQLite + FTS5 BM25 (`unicode61`)** в `.local_data/ctx_index.db` с инкрементальным рефрешем `(repo, rel_path, mtime_ns, size)`.
- Исключает банк заданий (`frontend/subjects/*.js`, `bank/*`, `.venv`, `warehouse`) без `--include-bank`.
- Мультиязыковые парсеры (`start_line..end_line`): Python (`ast`, FastAPI `@router.*`), JS (`function`, `EGE.*`, `ACTIONS`/`FORMS`/`act ===`), CSS, SQL, Markdown.

## 2. Команды CLI и MCP (`tools/ctx_mcp.py`)

| Задача | Команда `tools/ctx.py` | MCP (`ctx_mcp.py`) |
|---|---|---|
| Индекс и экономия | `python3 tools/ctx.py index --all-repos` / `stats --all-repos` | `ctx_stats` |
| Поиск (`/api/*`, `.css`) | `python3 tools/ctx.py search "<q>" [--kind ...] [--module ...]` | `ctx_search` |
| Точный срез символа | `python3 tools/ctx.py symbol "<name>" --slice --max-lines 40` | `ctx_symbol` |
| Оглавление файла | `python3 tools/ctx.py outline frontend/app.js` | `ctx_outline` |
| Карта API и экшенов | `python3 tools/ctx.py routes` / `actions [substr]` | `ctx_routes`, `ctx_actions` |
| Шарды (`13` тем + карты) | `python3 tools/ctx.py doc [<topic>] [--section "<title>"]` | `ctx_doc` |

Темы `doc`: `index`, `overview`, `ux-ui`, `frontend`, `backend`, `marketplace`, `courses`, `teacher-agent`, `dsh`, `databases`, `etl`, `admin`, `deploy`, `token-economy`, `repositories`, `roadmap` (либо путь относительно `docs/context/`, например `ai/deepseek-harness`).
