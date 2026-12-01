# GEMINI.md — Вектор ЕГЭ (роутер)

ЕГЭ-2027, маркетплейс (`±50 ₽`), курсы и ИИ `/teacher-agent` (`vektor-main :8770`, `admin :8501`, `api :8771`, `ui-kit :8772`, `PG17 :5432`, `airflow :8085`, `grafana :3000`). **Порт `55432` (PID `9188`) не трогать!**

## Роутер контекста
| Группа | Шарды `docs/context/` |
|---|---|
| Платформа | `overview`, `ux-ui`, `frontend`, `backend` |
| Продукт | `product/marketplace-payments`, `product/courses-homework` |
| ИИ и DSH | `ai/teacher-agent`, `ai/deepseek-harness` |
| Данные/Инфра | `databases`, `etl`, `infra/admin-ops`, `infra/deploy-security`, `token-economy` |

Карты: [`docs/README.md`](docs/README.md) · [`docs/context/README.md`](docs/context/README.md) · [`REPOSITORIES.md`](REPOSITORIES.md)

## Поиск (`tools/ctx.py`)
Файлы `> 200` L читать срезами `StartLine..EndLine`:
`python3 tools/ctx.py search|symbol|outline|routes|actions|doc ...`

## Инварианты
1. В `ux-ui/` запрещены `fetch(`, `EventSource`, `WebSocket`, `EGE.api`, `EGE.tutors`.
2. Сплит: `94%` (`5%` сервис + `1%` СБП), свои `98%` (`1%+1%`), шаг `±50 ₽`.
3. `/api/health` → `{"ok": True, "db": "ok", "ai": ...}`; `granian` (`--workers 1` SQLite / `${WEB_CONCURRENCY:-2}` PG); `views/admin.js` нет.
4. Статика: `backend/shell.py` + `Dockerfile` + `tests/test_server.py`.

## Проверка
```bash
bash scripts/sync_and_check.sh
```
