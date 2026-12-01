# Контекст: Деплой (152-ФЗ), безопасность, OTP и S3-медиа

> Топология Docker Compose для РФ (`Selectel`/`Timeweb`/`Yandex Cloud`), защита HTTP, доставка OTP и объектное хранилище. Пошаговое руководство: [`docs/DEPLOY_RF_152FZ.md`](../../DEPLOY_RF_152FZ.md).

## 1. Docker-топология (`Dockerfile` + `docker-compose.yml`)

| Сервис / Профиль | Стек и сеть | Назначение |
|---|---|---|
| `postgres` / `migrate` | `postgres:17-alpine`, `alembic upgrade head` (`backend_internal`) | Изолированная БД без публичного `:5432` и одноразовый сервис миграций |
| `app` (`Dockerfile`) | Python 3.13 + **Granian** (`--workers ${WEB_CONCURRENCY:-2}`), `orjson`, **`rustic` 0.12.0**, `ffmpeg`, кэш **LibreOffice Kit** (`DSH_RESOURCE_CACHE=/app/.dsh-cache`) | Веб/API/ИИ-агент с non-root `USER vektor` |
| `admin`, `caddy` / `nginx`, `pg-backup` | Streamlit (`edge`), Caddy 2.9 / Nginx + Certbot (`80/443`), sidecar дампа | Basic Auth на `admin.<домен>`, авто-TLS, шифрованные ночные дампы PG17 |
| `--profile rustus`, `--profile bot-polling` | `ghcr.io/s3rius/rustus` (`/tus*`, до **`5 ГБ`** → `/api/teacher-agent/uploads/rustus-hook`), `backend.telegram_bot` | Прямой приём больших файлов и опциональный polling Telegram-бота |

## 2. Безопасность, OTP, Telegram, медиа и правовые страницы

| Контур | Модули и меры защиты |
|---|---|
| **HTTP и прокси** | [`backend/api/__init__.py`](../../../backend/api/__init__.py) (`CsrfOriginMiddleware`), `TrustedProxyHeadersMiddleware`, CSP + `Strict-Transport-Security`, allowlist в [`shell.py`](../../../backend/shell.py), allowlist IP webhook ЮKassa |
| **OTP-доставка** | [`backend/otp_delivery.py`](../../../backend/otp_delivery.py): Telegram Gateway (`/sendVerificationMessage`), WhatsApp Business Cloud API / webhook, **SMS.ru** / **SMSC.ru** с авто-SMS фоллбэком (`OTP_SMS_FALLBACK=1`) |
| **Telegram-бот** | [`backend/telegram_bot.py`](../../../backend/telegram_bot.py), [`backend/api/telegram.py`](../../../backend/api/telegram.py) (`/api/telegram/webhook`, авторизация, уведомления) |
| **Медиа и дипломы** | [`backend/media_storage.py`](../../../backend/media_storage.py), [`backend/api/media.py`](../../../backend/api/media.py): `local` + S3 SigV4 РФ, авто-EXIF + WebP (`<= 512 px`), `307`-редирект CDN/presigned |
| **Юридические страницы** | [`backend/legal.py`](../../../backend/legal.py): `/privacy` (152-ФЗ, cookie-согласие Метрики), `/terms` (`/offer`), `/refunds` (`/escrow`) |

## 3. Проверка
```bash
bash deploy/scripts/preflight_rf.sh .env.prod
.venv/bin/pytest tests/test_deploy_prod.py tests/test_prod_hardening.py tests/test_otp_delivery.py tests/test_media_verification.py tests/test_telegram_bot.py -q
```
