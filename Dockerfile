FROM python:3.13-slim AS rustic-fetcher

ARG RUSTIC_VERSION=0.12.0
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates tar \
    && arch="$(uname -m)" \
    && case "${arch}" in \
        x86_64) r_target="x86_64-unknown-linux-musl" ;; \
        aarch64|arm64) r_target="aarch64-unknown-linux-musl" ;; \
        *) echo "Unsupported arch: ${arch}" && exit 1 ;; \
       esac \
    && curl -fsSL "https://github.com/rustic-rs/rustic/releases/download/v${RUSTIC_VERSION}/rustic-v${RUSTIC_VERSION}-${r_target}.tar.gz" -o /tmp/rustic.tgz \
    && tar -xzf /tmp/rustic.tgz -C /usr/local/bin rustic \
    && chmod 0755 /usr/local/bin/rustic \
    && rm -f /tmp/rustic.tgz

FROM python:3.13-slim

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends openssl postgresql-client ffmpeg fonts-dejavu-core fonts-liberation \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 vektor \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin vektor \
    && mkdir -p /data /app/.dsh-cache \
    && chown -R vektor:vektor /app /data

ENV DSH_RESOURCE_CACHE=/app/.dsh-cache

COPY --from=rustic-fetcher /usr/local/bin/rustic /usr/local/bin/rustic

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && python -c "from deepseek_harness_runtime import download_office; download_office()" \
    && chown -R vektor:vektor /app/.dsh-cache

COPY --chown=vektor:vektor ux-ui ./ux-ui
COPY --chown=vektor:vektor frontend ./frontend
COPY --chown=vektor:vektor backend ./backend
COPY --chown=vektor:vektor databases ./databases
COPY --chown=vektor:vektor alembic.ini ./alembic.ini
COPY --chown=vektor:vektor preza ./preza

USER vektor

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8000 \
    WEB_CONCURRENCY=2 \
    FORWARDED_ALLOW_IPS="127.0.0.1,10.0.0.0/8,100.64.0.0/10,172.16.0.0/12,192.168.0.0/16"

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=35s --retries=3 \
  CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/api/health', timeout=3)"]

# Мультиворкерный режим безопасен: BackgroundScheduler берёт pg_try_advisory_lock, RealtimeBroker использует PG LISTEN/NOTIFY.
CMD ["sh", "-c", "if [ \"${RUN_MIGRATIONS_ON_START:-1}\" = \"1\" ] && [ -n \"${DATABASE_URL:-}\" ]; then alembic upgrade head; fi && exec granian --interface asgi --host 0.0.0.0 --port ${PORT:-8000} --workers ${WEB_CONCURRENCY:-2} --http auto --ws --respawn-failed-workers backend.main:app"]
