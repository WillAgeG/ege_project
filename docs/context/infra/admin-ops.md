# Контекст: Streamlit-админка и эксплуатация (`admin_streamlit`, Scheduler, Ops)

> Внутренняя операционная панель [`admin_streamlit/`](../../../admin_streamlit/README.md) (`:8501`) и фоновые подсистемы. В публичном SPA маршрута `/admin` и `views/admin.js` нет.

## 1. Streamlit-админка (`admin_streamlit/app.py`, `6` разделов)
Работает поверх Headless Admin REST (`/api/admin/*`, авторизация по `ADMIN_API_TOKEN` / `X-Admin-Token`):

| Раздел | Функционал |
|---|---|
| `📊 Главная` | KPI (GMV, 5% сервис, 1% СБП, выплаты 94%, споры), дневная динамика |
| `⚖️ Споры и возвраты` | Разбор открытых споров (`100%` возврат / отказ), CSV, журнал уроков |
| `🧑‍🏫 Репетиторы` | Модерация каталога (`verified`), лиды с `/landing`, проверка приватных дипломов |
| `💸 Выплаты НПД` | Выплаты НПД (ЮKassa/Pally), сверка пополнений и возвратов ЮKassa |
| `💬 Обратная связь` | Тикеты *«Сообщить о баге»* и *«Сотрудничество»* (`/api/feedback`, вложения до `20 МБ`) |
| `👥 Пользователи и система` | Смена ролей, статус БД, `outbox`, ручной запуск планировщика, бэкапов и тестового алерта |

## 2. Планировщик, бэкапы и наблюдаемость

| Модуль | Ответственность |
|---|---|
| [`backend/api/admin.py`](../../../backend/api/admin.py), [`api/feedback.py`](../../../backend/api/feedback.py) | `23` Admin REST роута, `/metrics`, приём и просмотр тикетов фидбека |
| [`backend/scheduler.py`](../../../backend/scheduler.py) | Координация мультиворкеров через `pg_try_advisory_lock`; автозавершение эскроу, отмена просроченных заявок, напоминания `24 ч / 1 ч` и чат-алерты |
| [`backend/backups.py`](../../../backend/backups.py) | Дампы SQLite/PG (`BACKUP_ENGINE=auto \| rustic`, бинарник `rustic 0.12.0` + AES-256 + выгрузка SigV4 в S3 РФ) |
| [`backend/monitoring.py`](../../../backend/monitoring.py), [`observability.py`](../../../backend/observability.py) | Перехват `5xx` (маскирование ПДн, cooldown, алерты TG/Sentry), JSON-логи, `X-Request-ID`, Prometheus `GET /metrics` (`METRICS_TOKEN`) |

## 3. Запуск и проверка
```bash
./scripts/admin_ctl.sh start   # http://127.0.0.1:8501
.venv/bin/pytest tests/test_admin_api.py tests/test_admin_streamlit_client.py tests/test_scheduler.py tests/test_ops_monitoring.py tests/test_feedback.py -q
```
