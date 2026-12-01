# Контекст: OLAP, ETL, Polars M4 Pro, Airflow и Grafana (`etl/`)

> Web-образ [`Dockerfile`](../../Dockerfile) ставит только [requirements.txt](../../requirements.txt); тяжёлые data-пакеты изолированы в [etl/requirements-etl.txt](../../etl/requirements-etl.txt) и bare-metal репо `vektor-polars-engine`.

## 1. Модули в `vektor-main/etl/`

| Модуль | Ключевые функции и правила |
|---|---|
| `etl/sources/ykt_tg_max_schema.py` | `VALID_SOURCES` (`doska_ykt`, `telegram`, `whatsapp`, `max`), `RawTutorListing`, `normalize_listing()` (телефоны `+7`, `10:00–20:00`) |
| `etl/pipelines/tutors_polars_pipeline.py` | `build_silver_tutors()`, `build_gold_subject_mart()`, `write_gold_parquet()` на `polars.LazyFrame` + zero-dep Python fallback |
| `etl/sales/sales_metrics.py` | `commission_split(price_rub)` (`94%` преподавателю / `5%` сервис + `1%` СБП — синхронно с `EGE.tutors.commissionSplit`), `summarize_sales()` |

## 2. Внешние Data-репозитории и 5 топиков Kafka

| Компонент / Репо | Адрес / Путь | Роль |
|---|---|---|
| `vektor-polars-engine` | `/Users/aleksej/Documents/vektor-super-app/vektor-polars-engine` | Native `arm64` Polars + ZSTD Parquet (`bronze/silver/gold`), синк витрин PG17, `gold.engine_benchmarks` |
| `vektor-airflow` | `http://127.0.0.1:8085` (метабаза `:5432/airflow_meta`) | DAG'и: `vektor_tutors_medallion_etl`, `vektor_sales_escrow_elt`, `vektor_clickstream_kafka_pipeline` |
| `vektor-grafana` | `http://127.0.0.1:3000` (`uid: vektor-postgres`) | `2` дашборда: `vektor-super-analytics` и `vektor-data-platform` |

**5 целевых топиков Kafka (Canonical Envelope v1):** `vektor.user.clickstream.v1` (`session_id`), `vektor.market.bids.v1` (`tutor_id`, ставки `±50 ₽`), `vektor.payments.ledger.v1` (`user_id`, эскроу/выводы `>= 500 ₽`/НПД), `vektor.study.attempts.v1` (`user_id`, ФИПИ/К1–К10), `vektor.tutors.raw.v1` (`source_listing_id`).
