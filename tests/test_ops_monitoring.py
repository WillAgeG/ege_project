"""Тесты Alembic-миграций, автобэкапов БД, 5xx-алертов (TG/Sentry), pg-backup и Яндекс Метрики."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from fastapi.testclient import TestClient
import httpx
import psycopg
from psycopg.rows import dict_row
import pytest
import yaml

from backend.api import create_api_app
from backend.backups import BackupManager
from backend.config import (
    AIConfig,
    AnalyticsConfig,
    BackupConfig,
    GoogleOAuthConfig,
    MonitoringConfig,
    ROOT_DIR,
    SchedulerConfig,
    Settings,
    TelegramAuthConfig,
    load_settings,
)
from backend.main import create_app
from databases.migrations_status import get_migration_status
from databases.postgres.store import PostgresDatabase
from tests.pg_test_utils import get_test_pg_url


def test_alembic_upgrade_downgrade_and_status(tmp_path: Path, pg_blank_url: str, pg_empty_url: str) -> None:
    alembic_cmd = [sys.executable, "-m", "alembic"]
    db_url = pg_blank_url

    r_up = subprocess.run(
        [*alembic_cmd, "-x", f"url={db_url}", "upgrade", "head"],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_up.returncode == 0, r_up.stderr

    settings = Settings(data_dir=tmp_path, database_url=db_url)
    st_head = get_migration_status(settings)
    assert st_head["configured"] is True
    assert st_head["dialect"] == "postgresql"
    assert st_head["headRevision"] == "20261203_0023"
    assert st_head["currentRevision"] == "20261203_0023"
    assert st_head["upToDate"] is True
    assert st_head["revisionsCount"] >= 23

    fresh_parity_db = PostgresDatabase(pg_empty_url, seed_demo=False, min_size=1, max_size=2)
    try:
        with psycopg.connect(db_url, row_factory=dict_row) as conn:
            with fresh_parity_db._pool.connection() as fconn:
                idx_names = {
                    r["indexname"]
                    for r in conn.execute(
                        "SELECT indexname FROM pg_indexes WHERE schemaname IN ('oltp', 'outbox')"
                    ).fetchall()
                }
                assert "idx_oltp_escrow_holds_request" in idx_names
                assert "idx_oltp_lesson_requests_student_created" in idx_names
                assert "idx_oltp_lesson_requests_tutor_status_created" in idx_names
                assert "idx_oltp_sessions_expires" in idx_names
                assert "idx_oltp_oauth_states_expires" in idx_names
                assert "idx_oltp_telegram_link_tokens_expires" in idx_names
                assert "idx_oltp_realtime_notifications_created" in idx_names
                assert "idx_oltp_payout_requests_status_created" in idx_names
                assert "idx_oltp_media_assets_user_kind" in idx_names
                assert "idx_oltp_tutor_verifications_status" in idx_names
                assert "idx_oltp_payment_intents_user_created" in idx_names
                assert "idx_oltp_npd_receipts_tutor_created" in idx_names
                assert "idx_oltp_tutor_applications_status_created" in idx_names
                assert "idx_oltp_rate_limit_hits_key_created" in idx_names
                assert "idx_oltp_phone_otp_codes_expires" in idx_names
                assert "idx_oltp_feedback_tickets_status_created" in idx_names
                assert "idx_oltp_feedback_attachments_ticket" in idx_names
                assert "idx_oltp_payment_refunds_status_created" in idx_names
                assert "idx_oltp_chat_messages_thread_created" in idx_names
                assert "idx_oltp_chat_msg_attachments_message" in idx_names
                assert "idx_oltp_chat_unanswered_notif_sent" in idx_names
                assert "idx_oltp_support_threads_last_msg" in idx_names
                assert "idx_oltp_support_messages_thread_created" in idx_names
                assert "idx_oltp_support_msg_attachments_message" in idx_names
                assert "idx_oltp_user_blacklist_created" in idx_names
                assert "idx_oltp_user_blacklist_phone" in idx_names
                assert "idx_oltp_user_blacklist_user" in idx_names
                assert "idx_oltp_tutors_user" in idx_names
                assert "idx_oltp_escrow_holds_tutor" in idx_names
                assert "idx_oltp_escrow_holds_student" in idx_names
                assert "idx_oltp_payout_requests_tutor" in idx_names
                assert "idx_oltp_student_leads_student" in idx_names
                assert "idx_oltp_tutor_reviews_student" in idx_names
                assert "idx_oltp_tutor_reviews_tutor" in idx_names
                assert "idx_oltp_lesson_disputes_student" in idx_names
                assert "idx_oltp_calendar_sync_tokens_user" in idx_names
                assert "idx_oltp_tutor_applications_user" in idx_names
                assert "idx_oltp_feedback_tickets_user" in idx_names
                assert "idx_oltp_feedback_attachments_asset" in idx_names
                assert "idx_oltp_chat_messages_sender" in idx_names
                assert "idx_oltp_chat_msg_attachments_asset" in idx_names
                assert "idx_oltp_support_messages_sender" in idx_names
                assert "idx_oltp_support_msg_attachments_asset" in idx_names
                assert "idx_oltp_telegram_link_tokens_user" in idx_names
                assert "idx_oltp_tutor_verifications_asset" in idx_names

                alembic_tables = {
                    (r["table_schema"], r["table_name"])
                    for r in conn.execute(
                        "SELECT table_schema, table_name FROM information_schema.tables WHERE table_schema IN ('oltp', 'outbox') AND table_type = 'BASE TABLE'"
                    ).fetchall()
                } - {("oltp", "alembic_version")}
                fresh_tables = {
                    (r["table_schema"], r["table_name"])
                    for r in fconn.execute(
                        "SELECT table_schema, table_name FROM information_schema.tables WHERE table_schema IN ('oltp', 'outbox') AND table_type = 'BASE TABLE'"
                    ).fetchall()
                }
                assert alembic_tables == fresh_tables

                for sch, tbl in sorted(alembic_tables):
                    a_cols = {
                        r["column_name"]: r["data_type"]
                        for r in conn.execute(
                            "SELECT column_name, data_type FROM information_schema.columns WHERE table_schema = %s AND table_name = %s",
                            (sch, tbl),
                        ).fetchall()
                    }
                    f_cols = {
                        r["column_name"]: r["data_type"]
                        for r in fconn.execute(
                            "SELECT column_name, data_type FROM information_schema.columns WHERE table_schema = %s AND table_name = %s",
                            (sch, tbl),
                        ).fetchall()
                    }
                    assert a_cols == f_cols, f"Column mismatch in {sch}.{tbl}: {a_cols} vs {f_cols}"

                f_idxs = {
                    r["indexname"]
                    for r in fconn.execute(
                        "SELECT indexname FROM pg_indexes WHERE schemaname IN ('oltp', 'outbox')"
                    ).fetchall()
                }
                assert idx_names - {"alembic_version_pkc"} == f_idxs

                def _fetch_checks(c: psycopg.Connection) -> set[tuple[str, str, str, str]]:
                    rows_chk = c.execute(
                        """
                        SELECT n.nspname, cl.relname, con.conname, pg_get_constraintdef(con.oid) AS def
                        FROM pg_constraint con
                        JOIN pg_class cl ON cl.oid = con.conrelid
                        JOIN pg_namespace n ON n.oid = cl.relnamespace
                        WHERE n.nspname IN ('oltp', 'outbox') AND con.contype = 'c'
                        """
                    ).fetchall()
                    return {(r["nspname"], r["relname"], r["conname"], r["def"]) for r in rows_chk}

                def _fetch_defaults(c: psycopg.Connection) -> dict[tuple[str, str, str], str | None]:
                    rows_def = c.execute(
                        """
                        SELECT table_schema, table_name, column_name, column_default
                        FROM information_schema.columns
                        WHERE table_schema IN ('oltp', 'outbox')
                          AND table_name <> 'alembic_version'
                        """
                    ).fetchall()
                    return {(r["table_schema"], r["table_name"], r["column_name"]): r["column_default"] for r in rows_def}

                assert _fetch_checks(conn) == _fetch_checks(fconn)
                assert _fetch_defaults(conn) == _fetch_defaults(fconn)

                # Проверяем, что channel='sms' разрешён после миграции 20261123_0009
                with conn.transaction():
                    conn.execute(
                        """
                        INSERT INTO oltp.phone_otp_codes (
                            phone_digits, code_hash, channel, mode, invite_ok, attempts, created_at, expires_at
                        ) VALUES ('79140000001', 'h', 'sms', 'login', TRUE, 0, 1.0, 9999999999.0)
                        """
                    )
    finally:
        fresh_parity_db.close()

    def _pg_tables() -> set[str]:
        with psycopg.connect(db_url, row_factory=dict_row) as c:
            return {
                r["table_name"]
                for r in c.execute(
                    "SELECT table_name FROM information_schema.tables WHERE table_schema IN ('oltp', 'outbox')"
                ).fetchall()
            }

    def _pg_cols(tbl: str) -> set[str]:
        with psycopg.connect(db_url, row_factory=dict_row) as c:
            return {
                r["column_name"]
                for r in c.execute(
                    "SELECT column_name FROM information_schema.columns WHERE table_schema = 'oltp' AND table_name = %s",
                    (tbl,),
                ).fetchall()
            }

    r_down_23 = subprocess.run(
        [*alembic_cmd, "-x", f"url={db_url}", "downgrade", "-1"],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_down_23.returncode == 0, r_down_23.stderr
    assert get_migration_status(settings)["currentRevision"] == "20261202_0022"
    assert "notifications_muted_until" not in _pg_cols("telegram_bindings")

    r_down_22 = subprocess.run(
        [*alembic_cmd, "-x", f"url={db_url}", "downgrade", "-1"],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_down_22.returncode == 0, r_down_22.stderr
    assert get_migration_status(settings)["currentRevision"] == "20261202_0021"
    with psycopg.connect(db_url, row_factory=dict_row) as conn_d22:
        idx_d22 = {
            r["indexname"]
            for r in conn_d22.execute(
                "SELECT indexname FROM pg_indexes WHERE schemaname IN ('oltp', 'outbox')"
            ).fetchall()
        }
        assert "idx_oltp_tutors_user" not in idx_d22
        chk_d22 = conn_d22.execute(
            "SELECT 1 FROM pg_constraint WHERE conrelid = 'oltp.users'::regclass AND conname = 'users_roles_check'"
        ).fetchone()
        assert chk_d22 is None

    r_down_21 = subprocess.run(
        [*alembic_cmd, "-x", f"url={db_url}", "downgrade", "-1"],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_down_21.returncode == 0, r_down_21.stderr
    assert get_migration_status(settings)["currentRevision"] == "20261201_0020"

    r_down_20 = subprocess.run(
        [*alembic_cmd, "-x", f"url={db_url}", "downgrade", "-1"],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_down_20.returncode == 0, r_down_20.stderr
    assert get_migration_status(settings)["currentRevision"] == "20261201_0019"
    assert "bumped_until" not in _pg_cols("tutors")
    assert {"roles", "verified", "bumped_until"}.isdisjoint(_pg_cols("users"))

    r_down_19 = subprocess.run(
        [*alembic_cmd, "-x", f"url={db_url}", "downgrade", "-1"],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_down_19.returncode == 0, r_down_19.stderr
    assert get_migration_status(settings)["currentRevision"] == "20261201_0018"
    assert "user_blacklist" not in _pg_tables()

    r_down_18 = subprocess.run(
        [*alembic_cmd, "-x", f"url={db_url}", "downgrade", "-1"],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_down_18.returncode == 0, r_down_18.stderr
    assert get_migration_status(settings)["currentRevision"] == "20261201_0017"
    tbls_down_18 = _pg_tables()
    assert "support_threads" not in tbls_down_18
    assert "support_messages" not in tbls_down_18
    assert "support_message_attachments" not in tbls_down_18

    r_down_17 = subprocess.run(
        [*alembic_cmd, "-x", f"url={db_url}", "downgrade", "-1"],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_down_17.returncode == 0, r_down_17.stderr
    assert get_migration_status(settings)["currentRevision"] == "20261128_0016"
    assert "admin_phone_whitelist" not in _pg_tables()

    r_down_16 = subprocess.run(
        [*alembic_cmd, "-x", f"url={db_url}", "downgrade", "-1"],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_down_16.returncode == 0, r_down_16.stderr
    assert get_migration_status(settings)["currentRevision"] == "20261126_0015"
    assert "chat_unanswered_notifications" not in _pg_tables()
    assert not ({"is_published", "custom_badges_json", "min_fair_rub"} & _pg_cols("tutors"))

    r_down = subprocess.run(
        [*alembic_cmd, "-x", f"url={db_url}", "downgrade", "-1"],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_down.returncode == 0, r_down.stderr
    assert get_migration_status(settings)["currentRevision"] == "20261126_0014"
    assert get_migration_status(settings)["upToDate"] is False
    assert "link_user_id" not in _pg_cols("oauth_states")

    r_down2 = subprocess.run(
        [*alembic_cmd, "-x", f"url={db_url}", "downgrade", "-1"],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_down2.returncode == 0, r_down2.stderr
    assert get_migration_status(settings)["currentRevision"] == "20261124_0013"
    with psycopg.connect(db_url, row_factory=dict_row) as conn_down:
        idx_down = {
            r["indexname"]
            for r in conn_down.execute(
                "SELECT indexname FROM pg_indexes WHERE schemaname IN ('oltp', 'outbox')"
            ).fetchall()
        }
        for dropped_idx in (
            "idx_oltp_lesson_requests_student_created",
            "idx_oltp_lesson_requests_tutor_status_created",
            "idx_oltp_sessions_expires",
            "idx_oltp_oauth_states_expires",
            "idx_oltp_telegram_link_tokens_expires",
            "idx_oltp_realtime_notifications_created",
        ):
            assert dropped_idx not in idx_down

    r_reup = subprocess.run(
        [*alembic_cmd, "-x", f"url={db_url}", "upgrade", "head"],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_reup.returncode == 0, r_reup.stderr
    assert get_migration_status(settings)["upToDate"] is True


def test_backup_manager_postgres_dump_sha256_retention_and_api(
    tmp_path: Path, pg_url: str, pg_blank_url: str
) -> None:
    if not shutil.which("pg_dump") or not shutil.which("pg_restore"):
        pytest.skip("pg_dump/pg_restore недоступны в PATH")
    backup_dir = tmp_path / "backups"
    db = PostgresDatabase(pg_url, min_size=1, max_size=2)
    user = db.create_user("backup_student", "StrongPass123", display_name="Бэкап Тест")
    db.close()

    # Создаём устаревший файл (> 14 дней), чтобы проверить ретенцию
    backup_dir.mkdir(parents=True, exist_ok=True)
    stale_dump = backup_dir / "vektor_pg_20000101T000000Z.dump"
    stale_sha = backup_dir / "vektor_pg_20000101T000000Z.dump.sha256"
    stale_dump.write_bytes(b"old-backup")
    stale_sha.write_text("old-sha\n", encoding="utf-8")
    old_ts = datetime(2020, 1, 1, tzinfo=timezone.utc).timestamp()
    os.utime(stale_dump, (old_ts, old_ts))
    os.utime(stale_sha, (old_ts, old_ts))

    settings = Settings(
        data_dir=tmp_path,
        database_url=pg_url,
        admin_api_token="ops-bak-secret",
        backup=BackupConfig(enabled=True, interval_hours=24, retention_days=14, backup_dir=backup_dir, engine="legacy"),
    )
    mgr = BackupManager(settings)
    assert mgr.should_run_scheduled() is True

    res = mgr.run_backup()
    assert res["ok"] is True
    assert res["prunedCount"] >= 1
    assert not stale_dump.exists()
    assert len(res["created"]) == 1

    created = res["created"][0]
    assert created["engine"] == "postgres"
    dump_path = Path(created["path"])
    sha_path = Path(f"{dump_path}.sha256")
    assert dump_path.is_file() and sha_path.is_file()
    assert dump_path.read_bytes().startswith(b"PGDMP")

    expected_sha = hashlib.sha256(dump_path.read_bytes()).hexdigest()
    assert expected_sha == created["sha256"]
    assert sha_path.read_text(encoding="utf-8").startswith(expected_sha)

    # Восстанавливаем PG-дамп в чистую БД и проверяем целостность данных
    r_rest = subprocess.run(
        ["pg_restore", "--no-owner", "--dbname", pg_blank_url, str(dump_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_rest.returncode == 0, r_rest.stderr
    with psycopg.connect(pg_blank_url, row_factory=dict_row) as rconn:
        row = rconn.execute("SELECT username FROM oltp.users WHERE id = %s", (user.id,)).fetchone()
        assert row is not None and row["username"] == "backup_student"

    assert mgr.should_run_scheduled() is False

    # Проверка ручного бэкапа через Admin API
    app = create_api_app(settings)
    with TestClient(app) as client:
        assert client.get("/api/admin/ops").status_code == 401
        adm_hdr = {"X-Admin-Token": "ops-bak-secret"}
        r_ops = client.get("/api/admin/ops", headers=adm_hdr)
        assert r_ops.status_code == 200
        assert r_ops.json()["backups"]["filesCount"] >= 1

        r_run = client.post("/api/admin/backups/run", headers=adm_hdr)
        assert r_run.status_code == 200
        b_json = r_run.json()
        assert b_json["ok"] is True
        assert b_json["backup"]["ok"] is True
        created_items = b_json["backup"]["created"]
        assert {it["engine"] for it in created_items} == {"postgres"}


def test_5xx_monitoring_tg_sentry_scrubbing_and_cooldown(tmp_path: Path) -> None:
    sent_tg: list[dict] = []
    sent_sentry: list[tuple[dict, dict]] = []

    def _mock_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        body = json.loads(request.content.decode("utf-8"))
        if "api.telegram.org" in url:
            sent_tg.append(body)
            return httpx.Response(200, json={"ok": True, "result": {"message_id": 101}})
        if "sentry.example.ru/api/42/store/" in url:
            sent_sentry.append((dict(request.headers), body))
            return httpx.Response(200, json={"id": body.get("event_id")})
        return httpx.Response(404)

    settings = Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / "mon", seed_demo=False),
        env="production",
        dev_demo_mode=False,
        admin_require_auth=True,
        admin_api_token="adm-tok-123",
        telegram=TelegramAuthConfig(bot_username="vektor_bot", bot_token="123:ABC", admin_chat_id="-100777888"),
        monitoring=MonitoringConfig(
            alert_5xx_enabled=True,
            alert_cooldown_sec=300,
            sentry_dsn="https://pub999@sentry.example.ru/42",
        ),
        scheduler=SchedulerConfig(enabled=False),
        ai=AIConfig(None, None, None, None, None),
        google=GoogleOAuthConfig(None, None),
    )
    app = create_api_app(settings)

    @app.get("/api/test-boom")
    async def boom_route() -> dict:
        raise RuntimeError("Crash for student@example.com +79141234567")

    with TestClient(app) as client:
        # Подменяем AsyncClient на mock-транспорт
        client.portal.call(app.state.http.aclose)
        app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_handler))

        r1 = client.get(
            "/api/test-boom?secret=super_secret_val&token=abc",
            headers={"Cookie": "pvm_session=very_secret_cookie"},
        )
        assert r1.status_code == 500
        j1 = r1.json()
        assert j1["code"] == "internal_error"
        assert j1["incidentId"].startswith("inc-")
        assert r1.headers.get("x-content-type-options") == "nosniff"

        # Проверяем дедупликацию при повторном одинаковом падении в пределах cooldown
        r2 = client.get("/api/test-boom?secret=other_val")
        assert r2.status_code == 500

        assert len(sent_tg) == 1
        tg_txt = sent_tg[0]["text"]
        assert "student@example.com" not in tg_txt
        assert "+79141234567" not in tg_txt
        assert "super_secret_val" not in tg_txt
        assert "[email]" in tg_txt
        assert "[phone]" in tg_txt
        assert "secret" in tg_txt

        assert len(sent_sentry) == 1
        s_hdrs, s_body = sent_sentry[0]
        assert "sentry_key=pub999" in s_hdrs.get("x-sentry-auth", "")
        s_dump = json.dumps(s_body)
        assert "student@example.com" not in s_dump
        assert "+79141234567" not in s_dump
        assert "super_secret_val" not in s_dump
        assert "very_secret_cookie" not in s_dump
        assert s_body["request"]["query_keys"] == ["secret", "token"]

        r_ops = client.get("/api/admin/ops", headers={"X-Admin-Token": "adm-tok-123"})
        assert r_ops.status_code == 200
        mon = r_ops.json()["monitoring"]
        assert mon["total5xx"] == 2
        assert mon["alertsSent"] == 1
        assert mon["alertsSuppressed"] == 1
        assert len(mon["recentErrors"]) == 2

        r_test = client.post("/api/admin/monitoring/test-alert", headers={"X-Admin-Token": "adm-tok-123"})
        assert r_test.status_code == 200
        tjson = r_test.json()
        assert tjson["telegramSent"] is True
        assert tjson["sentrySent"] is True


def test_yandex_metrika_host_injection_and_dynamic_csp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("YANDEX_METRIKA_ID", "not-digits<script>")
    bad_loaded = load_settings()
    assert bad_loaded.analytics.enabled is False
    assert bad_loaded.analytics.yandex_metrika_id is None

    # Без счётчика ни ymId, ни mc.yandex.ru в CSP не отдаются
    app_off = create_app(Settings(data_dir=tmp_path, database_url=get_test_pg_url(tmp_path / "ym_off"), scheduler=SchedulerConfig(enabled=False)))
    with TestClient(app_off) as c_off:
        r_off = c_off.get("/landing")
        assert r_off.status_code == 200
        assert "ymId" not in r_off.text
        assert "mc.yandex.ru" not in (r_off.headers.get("content-security-policy") or "")

    # С числовым счётчиком отдаётся только конфиг EGE_HOST.ymId (без прямой загрузки tag.js) и расширенный CSP
    app_on = create_app(
        Settings(
            data_dir=tmp_path,
            database_url=get_test_pg_url(tmp_path / "ym_on"),
            analytics=AnalyticsConfig(yandex_metrika_id="98765432", yandex_metrika_webvisor=True),
            scheduler=SchedulerConfig(enabled=False),
        )
    )
    with TestClient(app_on) as c_on:
        for route in ("/landing", "/fees"):
            r_on = c_on.get(route)
            assert r_on.status_code == 200
            assert '"ymId":"98765432"' in r_on.text
            assert '"ymWebvisor":true' in r_on.text
            assert "https://mc.yandex.ru/metrika/tag.js" not in r_on.text
            csp = r_on.headers.get("content-security-policy") or ""
            assert "https://mc.yandex.ru" in csp
            assert "wss://mc.yandex.ru" in csp


def test_compose_pg_backup_sidecar_and_loop_script() -> None:
    compose = yaml.safe_load((ROOT_DIR / "docker-compose.yml").read_text(encoding="utf-8"))
    services = compose["services"]
    assert "pg-backup" in services
    pgb = services["pg-backup"]
    assert pgb["image"] == "postgres:17-alpine"
    assert "ports" not in pgb
    assert pgb["networks"] == ["backend_internal"]
    assert "pg_backups" in compose["volumes"]

    loop_sh = ROOT_DIR / "deploy/scripts/pg_backup_loop.sh"
    assert loop_sh.is_file()
    r_sh = subprocess.run(["sh", "-n", str(loop_sh)], capture_output=True, text=True, check=False)
    assert r_sh.returncode == 0, r_sh.stderr

    docker_bin = shutil.which("docker")
    if docker_bin:
        r_cfg = subprocess.run(
            [docker_bin, "compose", "--env-file", ".env.prod.example", "config", "--quiet"],
            cwd=ROOT_DIR,
            capture_output=True,
            text=True,
            check=False,
        )
        assert r_cfg.returncode == 0, r_cfg.stderr


def test_p2_encrypted_backup_s3_upload_and_decrypt_roundtrip(
    tmp_path: Path, pg_url: str, pg_blank_url: str
) -> None:
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from backend.backups import decrypt_file_aes256
    from backend.media_storage import STORAGE_ENGINE_NAME

    if not shutil.which("pg_dump") or not shutil.which("pg_restore"):
        pytest.skip("pg_dump/pg_restore недоступны в PATH")

    backup_dir = tmp_path / "enc_backups"
    db = PostgresDatabase(pg_url, min_size=1, max_size=2)
    user = db.create_user("enc_student", "StrongPass123", display_name="Шифр Тест")
    db.close()

    s3_puts: dict[str, tuple[bytes, dict[str, str]]] = {}

    class _BackupS3Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: object) -> None:
            return

        def do_PUT(self) -> None:
            te = (self.headers.get("Transfer-Encoding") or "").lower()
            if "chunked" in te:
                buf = bytearray()
                while True:
                    line = self.rfile.readline().strip()
                    sz = int(line.split(b";")[0], 16)
                    if sz == 0:
                        while self.rfile.readline().strip():
                            pass
                        break
                    buf.extend(self.rfile.read(sz))
                    self.rfile.read(2)
                body = bytes(buf)
            else:
                clen = int(self.headers.get("Content-Length") or "0")
                body = self.rfile.read(clen) if clen else b""
            hdrs = {k.lower(): v for k, v in self.headers.items()}
            s3_puts[self.path] = (body, hdrs)
            self.send_response(200)
            self.send_header("ETag", '"bak1"')
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_HEAD(self) -> None:
            self.send_response(404)
            self.end_headers()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), _BackupS3Handler)
    port = srv.server_address[1]
    srv_thread = threading.Thread(target=srv.serve_forever, daemon=True)
    srv_thread.start()

    try:
        endpoint = f"http://127.0.0.1:{port}"
        # 1) s3_require_encryption=True без BACKUP_ENCRYPTION_KEY блокирует незашифрованную выгрузку в S3
        settings_no_key = Settings(
            data_dir=tmp_path,
            database_url=pg_url,
            backup=BackupConfig(
                enabled=True,
                backup_dir=backup_dir / "plain",
                s3_bucket="vektor-backups",
                s3_prefix="db-prod",
                s3_endpoint_url=endpoint,
                s3_region="ru-1",
                s3_access_key_id="ak_bak",
                s3_secret_access_key="sk_bak",
                s3_require_encryption=True,
                engine="legacy",
            ),
        )
        mgr_no_key = BackupManager(settings_no_key)
        res_fail = mgr_no_key.run_backup()
        assert res_fail["ok"] is False
        assert res_fail["s3UploadedCount"] == 0
        assert any("backup_encryption_key_required" in err for err in res_fail["errors"])
        assert not s3_puts

        # 2) С ключом шифрования создаётся .dump.enc + .sha256 и оба файла загружаются в S3 через OpenDAL
        secret_key = "test-backup-secret-2026-strong"
        settings_enc = Settings(
            data_dir=tmp_path,
            database_url=pg_url,
            backup=BackupConfig(
                enabled=True,
                backup_dir=backup_dir / "enc",
                encryption_key=secret_key,
                s3_bucket="vektor-backups",
                s3_prefix="db-prod",
                s3_endpoint_url=endpoint,
                s3_region="ru-1",
                s3_access_key_id="ak_bak",
                s3_secret_access_key="sk_bak",
                s3_require_encryption=True,
                engine="legacy",
            ),
        )
        mgr_enc = BackupManager(settings_enc)
        res_ok = mgr_enc.run_backup()
        assert res_ok["ok"] is True, res_ok
        assert res_ok["s3UploadedCount"] == 1
        item = res_ok["created"][0]
        assert item["encrypted"] is True
        assert item["file"].endswith(".dump.enc")
        assert item["s3Uploaded"] is True
        assert item["s3Engine"] == STORAGE_ENGINE_NAME
        assert item["s3Bucket"] == "vektor-backups"
        assert item["s3Key"].startswith("db-prod/vektor_pg_") and item["s3Key"].endswith(".dump.enc")

        enc_path = Path(item["path"])
        assert enc_path.is_file()
        enc_bytes = enc_path.read_bytes()
        assert enc_bytes.startswith(b"Salted__")
        assert b"PGDMP" not in enc_bytes

        s3_art_path = f"/vektor-backups/{item['s3Key']}"
        s3_sha_path = f"/vektor-backups/{item['s3ShaKey']}"
        assert s3_art_path in s3_puts and s3_sha_path in s3_puts
        assert s3_puts[s3_art_path][0] == enc_bytes
        assert "AWS4-HMAC-SHA256" in s3_puts[s3_art_path][1].get("authorization", "")

        # Проверяем полный round-trip: decrypt -> pg_restore -> SELECT из PostgreSQL
        dec_dump = tmp_path / "decrypted.dump"
        decrypt_file_aes256(enc_path, dec_dump, secret_key)
        assert dec_dump.read_bytes().startswith(b"PGDMP")
        r_rest = subprocess.run(
            ["pg_restore", "--no-owner", "--dbname", pg_blank_url, str(dec_dump)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert r_rest.returncode == 0, r_rest.stderr
        with psycopg.connect(pg_blank_url, row_factory=dict_row) as rconn:
            row = rconn.execute("SELECT username FROM oltp.users WHERE id = %s", (user.id,)).fetchone()
            assert row is not None and row["username"] == "enc_student"

        st = mgr_enc.status()
        assert st["encryptionEnabled"] is True
        assert st["s3Configured"] is True
        assert st["s3Engine"] == STORAGE_ENGINE_NAME
        assert st["s3UploadsTotal"] == 1
    finally:
        srv.shutdown()
        srv.server_close()


def test_p2_request_id_json_logs_and_prometheus_metrics(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    import logging

    from backend.observability import JsonLogFormatter

    # 1) JsonLogFormatter формирует валидный JSON с request_id и структурными полями
    formatter = JsonLogFormatter()
    rec = logging.LogRecord(
        name="vektor.http",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="GET /api/tutors -> 200",
        args=(),
        exc_info=None,
    )
    rec.request_id = "trace-abc-123"
    rec.method = "GET"
    rec.status = 200
    rec.duration_ms = 12.34
    parsed_log = json.loads(formatter.format(rec))
    assert parsed_log["request_id"] == "trace-abc-123"
    assert parsed_log["method"] == "GET"
    assert parsed_log["status"] == 200
    assert parsed_log["duration_ms"] == 12.34

    # 2) X-Request-ID прокидывается/генерируется, access-лог пишется, /metrics отдаёт Prometheus 0.0.4
    app_dev = create_api_app(
        Settings(
            data_dir=tmp_path,
            database_url=get_test_pg_url(tmp_path / "obs_dev"),
            admin_api_token="dev-adm-metrics",
            monitoring=MonitoringConfig(json_logs=True, log_level="INFO", metrics_enabled=True),
            scheduler=SchedulerConfig(enabled=False),
        )
    )
    with TestClient(app_dev) as c_dev:
        with caplog.at_level(logging.INFO, logger="vektor.http"):
            r1 = c_dev.get("/api/tutors", headers={"X-Request-ID": "client-trace-42"})
            assert r1.status_code == 200
            assert r1.headers.get("x-request-id") == "client-trace-42"

            r2 = c_dev.get("/api/tutors", headers={"X-Request-ID": "bad\nvalue with spaces"})
            assert r2.status_code == 200
            gen_id = r2.headers.get("x-request-id") or ""
            assert gen_id.startswith("req-") and len(gen_id) > 8

        http_records = [r for r in caplog.records if r.name == "vektor.http"]
        assert any(getattr(r, "request_id", None) == "client-trace-42" for r in http_records)

        assert c_dev.get("/metrics").status_code == 401
        r_met = c_dev.get("/metrics", headers={"X-Admin-Token": "dev-adm-metrics"})
        assert r_met.status_code == 200
        assert "text/plain" in (r_met.headers.get("content-type") or "")
        body = r_met.text
        assert "vektor_http_requests_total{" in body
        assert 'route="/api/tutors"' in body
        assert "vektor_http_request_duration_seconds_bucket{" in body
        assert "vektor_http_requests_in_flight" in body
        assert "vektor_scheduler_ticks_total" in body
        assert "vektor_realtime_subscribers" in body

    # 3) В prod /metrics защищён METRICS_TOKEN или админ-авторизацией
    app_prod = create_api_app(
        Settings(
            data_dir=tmp_path,
            database_url=get_test_pg_url(tmp_path / "obs_prod", seed_demo=False),
            env="production",
            dev_demo_mode=False,
            admin_require_auth=True,
            admin_api_token="adm-tok-999",
            monitoring=MonitoringConfig(metrics_enabled=True, metrics_token="prom-secret-77"),
            scheduler=SchedulerConfig(enabled=False),
        )
    )
    with TestClient(app_prod) as c_prod:
        assert c_prod.get("/metrics").status_code == 403
        assert c_prod.get("/metrics", headers={"Authorization": "Bearer wrong"}).status_code == 403
        assert c_prod.get("/metrics", headers={"Authorization": "Bearer prom-secret-77"}).status_code == 200
        assert c_prod.get("/metrics", headers={"X-Metrics-Token": "prom-secret-77"}).status_code == 200


def test_p2_scheduler_pg_advisory_lock_prevents_duplicate_worker_runs(tmp_path: Path) -> None:
    import asyncio
    from contextlib import contextmanager

    from backend.scheduler import BackgroundScheduler
    from databases.postgres.schema import PgSchemaMixin

    # 1) Проверяем SQL вызовы pg_try_advisory_lock / pg_advisory_unlock на PgSchemaMixin
    sql_calls: list[tuple[str, tuple]] = []

    class _FakeConn:
        def __init__(self, lock_res: bool) -> None:
            self.autocommit = False
            self._lock_res = lock_res

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def execute(self, sql: str, params: tuple = ()):
            sql_calls.append((sql, params))

            class _R:
                def __init__(self, val: bool) -> None:
                    self._val = val

                def fetchone(self):
                    return {"locked": self._val}

            return _R(self._lock_res)

    class _FakePool:
        def __init__(self, lock_res: bool) -> None:
            self._lock_res = lock_res

        def connection(self):
            return _FakeConn(self._lock_res)

    class _FakePg(PgSchemaMixin):
        def __init__(self, lock_res: bool) -> None:
            self._pool = _FakePool(lock_res)

    with _FakePg(True).advisory_lock(12345) as acq1:
        assert acq1 is True
    assert ("SELECT pg_try_advisory_lock(%s) AS locked", (12345,)) in sql_calls
    assert ("SELECT pg_advisory_unlock(%s)", (12345,)) in sql_calls

    sql_calls.clear()
    with _FakePg(False).advisory_lock(999) as acq2:
        assert acq2 is False
    assert ("SELECT pg_try_advisory_lock(%s) AS locked", (999,)) in sql_calls
    assert all("pg_advisory_unlock" not in q for q, _ in sql_calls)

    # 2) BackgroundScheduler пропускает цикл, если другой воркер уже держит advisory lock
    class _LockedDb:
        def __init__(self) -> None:
            self.list_called = 0

        @contextmanager
        def advisory_lock(self, _key: int):
            yield False

        def list_scheduler_bookings(self, **_kw):
            self.list_called += 1
            return []

    locked_db = _LockedDb()
    sched = BackgroundScheduler(
        settings=Settings(data_dir=tmp_path, scheduler=SchedulerConfig(advisory_lock_enabled=True)),
        db=locked_db,
    )
    res_skip = asyncio.run(sched.run_once())
    assert res_skip["ok"] is True
    assert res_skip["skipped"] is True
    assert res_skip["reason"] == "advisory_lock_held"
    assert locked_db.list_called == 0
    assert sched.status()["totals"]["lockSkipped"] == 1
    assert sched.status()["distributedLock"] == "pg_advisory"


def test_p2_realtime_pg_listen_notify_cross_worker_fanout() -> None:
    import asyncio

    from backend.realtime import RealtimeBroker

    notified_wires: list[tuple[str, str]] = []
    stored_events: dict[int, dict] = {}
    seq = 0

    class _FakeNotifyDb:
        def record_realtime_event(self, **kw):
            nonlocal seq
            seq += 1
            evt = {
                "id": seq,
                "eventId": kw["event_id"],
                "channel": kw["channel"],
                "eventType": kw["event_type"],
                "title": kw["title"],
                "message": kw["message"],
                "tutorSlug": kw["tutor_slug"],
                "payload": kw["payload"],
                "createdAt": "2026-11-26T00:00:00Z",
            }
            stored_events[seq] = evt
            return evt

        def notify_realtime_event(self, pg_channel: str, payload_json: str) -> None:
            notified_wires.append((pg_channel, payload_json))

        def get_realtime_event(self, event_row_id: int):
            return stored_events.get(int(event_row_id))

    db = _FakeNotifyDb()
    worker_a = RealtimeBroker(worker_id="wrk-a")
    worker_b = RealtimeBroker(worker_id="wrk-b")

    async def _run_fanout() -> None:
        sub_id, queue_b = worker_b.subscribe(channel="all")
        try:
            # 1) Обычное событие с worker_a уходит в PG NOTIFY и доставляется в worker_b, но игнорируется worker_a
            evt1 = worker_a.publish(
                db,
                channel="tutor",
                event_type="market.bid.created",
                title="Новая ставка",
                message="Математика",
                tutor_slug="tut-1",
                payload={"bookingId": "req-1"},
            )
            assert len(notified_wires) == 1
            pg_ch, wire1 = notified_wires[-1]
            assert pg_ch == "vektor_realtime_events"
            assert worker_a.handle_pg_notification(wire1, db=db) is False
            assert worker_b.handle_pg_notification(wire1, db=db) is True

            got1 = await asyncio.wait_for(queue_b.get(), timeout=1.0)
            assert got1["eventId"] == evt1["eventId"]
            assert got1["title"] == "Новая ставка"

            # 2) Крупный payload (>7500 Б) уходит в компактном формате {workerId, eventId} и гидратируется через db.get_realtime_event
            big_blob = "X" * 8000
            evt2 = worker_a.publish(
                db,
                channel="tutor",
                event_type="notice",
                title="Большое событие",
                message="short",
                tutor_slug="tut-1",
                payload={"blob": big_blob},
            )
            _, wire2 = notified_wires[-1]
            parsed_wire2 = json.loads(wire2)
            assert "event" not in parsed_wire2 and parsed_wire2["eventId"] == evt2["id"]
            assert worker_b.handle_pg_notification(wire2, db=db) is True
            got2 = await asyncio.wait_for(queue_b.get(), timeout=1.0)
            assert got2["eventId"] == evt2["eventId"]
            assert got2["payload"]["blob"] == big_blob
        finally:
            worker_b.unsubscribe(sub_id)

    asyncio.run(_run_fanout())
    assert worker_a.status()["pgNotificationsSent"] == 2
    assert worker_b.status()["pgNotificationsReceived"] == 2


def test_rustic_incremental_dedup_encrypted_snapshots_local_and_s3(
    tmp_path: Path, pg_url: str, pg_db_factory
) -> None:
    import random
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import parse_qs, urlsplit
    from xml.sax.saxutils import escape as xml_escape

    from backend.backups import RUSTIC_ENGINE_NAME, resolve_rustic_binary

    if not resolve_rustic_binary():
        pytest.skip("rustic CLI не установлен")
    if not shutil.which("pg_dump") or not shutil.which("pg_restore"):
        pytest.skip("pg_dump/pg_restore недоступны в PATH")

    # Создаём ~11 МБ таблицу в PostgreSQL со случайными строками (> max chunk 8 МБ), чтобы CDC-чанки гарантированно делились
    db = PostgresDatabase(pg_url, min_size=1, max_size=2)
    user1 = db.create_user("rustic_base", "StrongPass123", display_name="Базовый")
    rng = random.Random(2026)
    with db._pool.connection() as con:
        with con.transaction():
            con.execute("CREATE TABLE IF NOT EXISTS _pad (id BIGSERIAL PRIMARY KEY, blob TEXT)")
            with con.cursor() as cur:
                cur.executemany(
                    "INSERT INTO _pad (blob) VALUES (%s)",
                    [(f"{i:05d}-" + rng.randbytes(400).hex(),) for i in range(14000)],
                )
    db.close()

    # Часть A: локальный шифрованный дедуплицированный репозиторий rustic (engine=auto + encryption_key)
    local_bak_dir = tmp_path / "rustic_local_bak"
    s_local = Settings(
        data_dir=tmp_path,
        database_url=pg_url,
        admin_api_token="rustic-adm-secret",
        backup=BackupConfig(
            enabled=True,
            backup_dir=local_bak_dir,
            encryption_key="rustic-local-secret-2026",
            retention_days=14,
            engine="auto",
        ),
    )
    mgr_local = BackupManager(s_local)
    assert mgr_local._use_rustic() is True

    snap1 = mgr_local.run_backup()
    assert snap1["ok"] is True, snap1
    assert snap1["backupEngine"] == RUSTIC_ENGINE_NAME
    assert snap1["encrypted"] is True and snap1["deduplicated"] is True
    assert snap1["totalBytes"] > 800_000

    # В файлах репозитория rustic нет открытых PG-дамп байтов
    repo_files = [p for p in (local_bak_dir / "rustic-repo").rglob("*") if p.is_file()]
    assert repo_files
    assert not any(b"PGDMP" in p.read_bytes() for p in repo_files)

    # Добавляем 1 пользователя и делаем 2-й инкрементальный снапшот
    db2 = PostgresDatabase(pg_url, min_size=1, max_size=2)
    user2 = db2.create_user("rustic_inc_user", "StrongPass123", display_name="Инкремент")
    db2.close()

    snap2 = mgr_local.run_backup()
    assert snap2["ok"] is True, snap2
    assert snap2["parentSnapshotId"] == snap1["snapshotId"]
    assert snap2["dataAddedBytes"] < snap1["totalBytes"]

    snaps = mgr_local.list_snapshots()
    assert len(snaps) == 2

    restore_local = tmp_path / "restore_local"
    r_local = mgr_local.restore_snapshot("latest", restore_local)
    assert r_local["ok"] is True
    restored_dump = next(restore_local.rglob("postgres.dump"))
    assert restored_dump.read_bytes().startswith(b"PGDMP")
    restore_dsn1 = pg_db_factory(blank=True)
    r_p1 = subprocess.run(
        ["pg_restore", "--no-owner", "--dbname", restore_dsn1, str(restored_dump)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_p1.returncode == 0, r_p1.stderr
    with psycopg.connect(restore_dsn1, row_factory=dict_row) as rcon:
        rows = {r["username"] for r in rcon.execute("SELECT username FROM oltp.users").fetchall()}
        assert user1.username in rows and user2.username in rows

    st_local = mgr_local.status()
    assert st_local["backupEngine"] == RUSTIC_ENGINE_NAME
    assert st_local["snapshotsCount"] == 2

    # Admin API: /api/admin/backups/snapshots возвращает оба снапшота
    app = create_api_app(s_local)
    with TestClient(app) as client:
        client.app.state.backups = mgr_local
        assert client.get("/api/admin/backups/snapshots").status_code == 401
        r_api = client.get("/api/admin/backups/snapshots", headers={"X-Admin-Token": "rustic-adm-secret"})
        assert r_api.status_code == 200
        d_api = r_api.json()
        assert d_api["backupEngine"] == RUSTIC_ENGINE_NAME
        assert len(d_api["snapshots"]) == 2

    # Часть B: прямые инкрементальные шифрованные снапшоты Rustic в S3 (opendal:s3)
    s3_objects: dict[str, bytes] = {}
    s3_auth_headers: list[str] = []

    class _RusticS3Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args: object) -> None:
            return

        def _read_body(self) -> bytes:
            te = (self.headers.get("Transfer-Encoding") or "").lower()
            if "chunked" in te:
                buf = bytearray()
                while True:
                    line = self.rfile.readline().strip()
                    sz = int(line.split(b";")[0], 16)
                    if sz == 0:
                        while self.rfile.readline().strip():
                            pass
                        break
                    buf.extend(self.rfile.read(sz))
                    self.rfile.read(2)
                return bytes(buf)
            clen = int(self.headers.get("Content-Length") or "0")
            return self.rfile.read(clen) if clen else b""

        def do_PUT(self) -> None:
            sp = urlsplit(self.path)
            body = self._read_body()
            auth = self.headers.get("Authorization", "")
            if auth:
                s3_auth_headers.append(auth)
            s3_objects[sp.path] = body
            self.send_response(200)
            self.send_header("ETag", '"rs1"')
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_HEAD(self) -> None:
            sp = urlsplit(self.path)
            if sp.path not in s3_objects:
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(s3_objects[sp.path])))
            self.end_headers()

        def do_DELETE(self) -> None:
            sp = urlsplit(self.path)
            s3_objects.pop(sp.path, None)
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self) -> None:
            sp = urlsplit(self.path)
            qs = parse_qs(sp.query)
            if sp.path in ("/vektor-rustic-bak", "/vektor-rustic-bak/"):
                prefix = (qs.get("prefix") or [""])[0]
                bpref = "/vektor-rustic-bak/"
                keys = sorted(
                    k[len(bpref) :]
                    for k in s3_objects
                    if k.startswith(bpref) and k[len(bpref) :].startswith(prefix)
                )
                contents = "".join(
                    f"<Contents><Key>{xml_escape(k)}</Key><Size>{len(s3_objects[bpref + k])}</Size>"
                    "<LastModified>2026-11-28T13:30:00Z</LastModified><ETag>\"rs1\"</ETag></Contents>"
                    for k in keys
                )
                xml = (
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
                    f"<Name>vektor-rustic-bak</Name><Prefix>{xml_escape(prefix)}</Prefix>"
                    f"<KeyCount>{len(keys)}</KeyCount><MaxKeys>1000</MaxKeys><IsTruncated>false</IsTruncated>"
                    f"{contents}</ListBucketResult>"
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/xml")
                self.send_header("Content-Length", str(len(xml)))
                self.end_headers()
                self.wfile.write(xml)
                return

            if sp.path not in s3_objects:
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            data = s3_objects[sp.path]
            rng = self.headers.get("Range")
            if rng and rng.startswith("bytes="):
                spec = rng[6:].split(",")[0].strip()
                s_s, e_s = spec.split("-", 1)
                start = int(s_s) if s_s else 0
                end = int(e_s) if e_s else len(data) - 1
                sub = data[start : end + 1]
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
                self.send_header("Content-Length", str(len(sub)))
                self.end_headers()
                self.wfile.write(sub)
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), _RusticS3Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        endpoint = f"http://127.0.0.1:{port}"
        # Без BACKUP_ENCRYPTION_KEY в режиме rustic возвращается понятная ошибка
        mgr_nokey = BackupManager(
            Settings(
                data_dir=tmp_path,
                database_url=pg_url,
                backup=BackupConfig(
                    enabled=True,
                    backup_dir=tmp_path / "s3_nokey",
                    engine="rustic",
                    s3_bucket="vektor-rustic-bak",
                    s3_prefix="db-prod",
                    s3_endpoint_url=endpoint,
                    s3_region="ru-1",
                    s3_access_key_id="ak_rs",
                    s3_secret_access_key="sk_rs",
                ),
            )
        )
        fail_res = mgr_nokey.run_backup()
        assert fail_res["ok"] is False
        assert any("backup_encryption_key_required" in e for e in fail_res["errors"])

        mgr_s3 = BackupManager(
            Settings(
                data_dir=tmp_path,
                database_url=pg_url,
                backup=BackupConfig(
                    enabled=True,
                    backup_dir=tmp_path / "s3_bak",
                    encryption_key="rustic-s3-secret-2026",
                    engine="rustic",
                    s3_bucket="vektor-rustic-bak",
                    s3_prefix="db-prod",
                    s3_endpoint_url=endpoint,
                    s3_region="ru-1",
                    s3_access_key_id="ak_rs",
                    s3_secret_access_key="sk_rs",
                    retention_days=14,
                ),
            )
        )
        s3_r1 = mgr_s3.run_backup()
        assert s3_r1["ok"] is True, s3_r1
        assert s3_r1["s3UploadedCount"] == 1

        db3 = PostgresDatabase(pg_url, min_size=1, max_size=2)
        user3 = db3.create_user("s3_rustic_user", "StrongPass123", display_name="S3 Инкремент")
        db3.close()

        s3_r2 = mgr_s3.run_backup()
        assert s3_r2["ok"] is True, s3_r2
        assert s3_r2["parentSnapshotId"] == s3_r1["snapshotId"]
        assert s3_r2["dataAddedBytes"] < s3_r1["totalBytes"]
        assert mgr_s3.status()["s3UploadsTotal"] == 2

        assert s3_auth_headers and all(a.startswith("AWS4-HMAC-SHA256 ") for a in s3_auth_headers)
        assert not any(b"PGDMP" in blob for blob in s3_objects.values())
        assert len(mgr_s3.list_snapshots()) == 2

        restore_s3 = tmp_path / "restore_s3"
        mgr_s3.restore_snapshot("latest", restore_s3)
        restored_s3_dump = next(restore_s3.rglob("postgres.dump"))
        restore_dsn2 = pg_db_factory(blank=True)
        r_p2 = subprocess.run(
            ["pg_restore", "--no-owner", "--dbname", restore_dsn2, str(restored_s3_dump)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert r_p2.returncode == 0, r_p2.stderr
        with psycopg.connect(restore_dsn2, row_factory=dict_row) as rcon:
            rows = {r["username"] for r in rcon.execute("SELECT username FROM oltp.users").fetchall()}
            assert user3.username in rows
    finally:
        srv.shutdown()
        srv.server_close()
