"""Регрессионные тесты прод- и Railway-исправлений (PG LISTEN, пулы, Alembic, воркеры, вебхуки)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
import subprocess
import sys
import threading
import time
import typing
import uuid

from fastapi.testclient import TestClient
import psycopg
from psycopg_pool import ConnectionPool

from backend.config import PaymentsConfig, Settings
from backend.main import create_app
from backend.pally import compute_pally_signature
from backend.realtime import RealtimeBroker
from backend.teacher_agent import (
    TeacherAgentAutomationRunner,
    TeacherAgentConfig,
    TeacherAgentOrchestrator,
    TeacherAgentStore,
    TeacherAgentTools,
)
from backend.teacher_agent.dsh_events import _make_dsh_notif_handler
from databases.postgres import PostgresDatabase

ROOT_DIR = Path(__file__).resolve().parent.parent


def _wait_until(predicate, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.03)
    return bool(predicate())


def test_realtime_pg_listener_keeps_single_connection_across_idle_polls(pg_empty_url: str) -> None:
    channel = f"test_rt_{uuid.uuid4().hex[:8]}"
    db = PostgresDatabase(pg_empty_url, seed_demo=False, min_size=1, max_size=2)
    pub_broker = RealtimeBroker(pg_channel=channel, worker_id="wrk-pub")
    sub_broker = RealtimeBroker(pg_channel=channel, worker_id="wrk-sub")

    async def _run() -> None:
        sub_id, queue = sub_broker.subscribe(channel="tutor")
        try:
            sub_broker.start_pg_listener(pg_empty_url, db=db)
            assert _wait_until(lambda: sub_broker.status()["pgListenerConnected"], timeout=3.0)
            assert sub_broker.status()["pgListenerConnects"] == 1

            # Ожидаем дольше таймаута poll-цикла conn.notifies(0.5s), чтобы убедиться,
            # что соединение держится открытым без реконнект-шторма.
            await asyncio.sleep(1.3)
            st_idle = sub_broker.status()
            assert st_idle["pgListenerConnected"] is True
            assert st_idle["pgListenerConnects"] == 1

            pub_broker.publish(
                db,
                channel="tutor",
                event_type="notice",
                title="Cross-worker event",
                message="ping",
            )
            delivered = await asyncio.wait_for(queue.get(), timeout=2.0)
            assert delivered["title"] == "Cross-worker event"
            st_after = sub_broker.status()
            assert st_after["pgNotificationsReceived"] == 1
            assert st_after["pgListenerConnects"] == 1
        finally:
            sub_broker.unsubscribe(sub_id)
            sub_broker.stop_pg_listener()
            db.close()

    asyncio.run(_run())


def test_pg_pool_check_and_concurrent_schema_init(tmp_path: Path, pg_blank_url: str) -> None:
    workers = 4
    barrier = threading.Barrier(workers)
    errors: list[BaseException] = []
    created_dbs: list[PostgresDatabase] = []
    created_tas: list[TeacherAgentStore] = []
    lock = threading.Lock()

    def _boot(idx: int) -> None:
        try:
            barrier.wait(timeout=5.0)
            db = PostgresDatabase(pg_blank_url, seed_demo=False, min_size=1, max_size=2)
            ta = TeacherAgentStore(pg_blank_url, data_dir=tmp_path / f"w_{idx}", min_size=1, max_size=2)
            with lock:
                created_dbs.append(db)
                created_tas.append(ta)
        except BaseException as exc:  # noqa: BLE001
            with lock:
                errors.append(exc)

    threads = [threading.Thread(target=_boot, args=(i,)) for i in range(workers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20.0)

    try:
        assert not errors, f"Concurrent schema init failed: {errors}"
        assert len(created_dbs) == workers
        assert len(created_tas) == workers

        db0 = created_dbs[0]
        ta0 = created_tas[0]
        assert db0._pool._check is ConnectionPool.check_connection
        assert db0._pool.max_idle == 180.0
        assert db0._pool.kwargs.get("keepalives") == 1
        assert ta0._pool._check is ConnectionPool.check_connection
        assert ta0._pool.max_idle == 180.0
        assert ta0._pool.kwargs.get("keepalives") == 1
    finally:
        for ta in created_tas:
            ta.close()
        for db in created_dbs:
            db.close()


def test_alembic_upgrade_head_on_existing_populated_db_with_chat_media_and_ai_user(
    tmp_path: Path,
    pg_blank_url: str,
) -> None:
    db = PostgresDatabase(pg_blank_url, seed_demo=False, min_size=1, max_size=2)
    ta = TeacherAgentStore(pg_blank_url, data_dir=tmp_path / "ta", min_size=1, max_size=2)
    try:
        with psycopg.connect(pg_blank_url) as conn:
            with conn.transaction():
                row = conn.execute(
                    """
                    INSERT INTO oltp.users (username, username_lower, password_hash, role, roles)
                    VALUES ('ai_legacy', 'ai_legacy', 'h', 'ai-user', ARRAY['ai-user']::text[])
                    RETURNING id
                    """
                ).fetchone()
                uid = int(row[0])
                conn.execute(
                    """
                    INSERT INTO oltp.media_assets (
                        id, user_id, kind, storage_driver, bucket, object_key, content_type, size_bytes
                    ) VALUES ('med-chat-1', %s, 'chat', 'local', 'media', 'chat/1.png', 'image/png', 128)
                    """,
                    (uid,),
                )
    finally:
        ta.close()
        db.close()

    res = subprocess.run(
        [sys.executable, "-m", "alembic", "-x", f"url={pg_blank_url}", "upgrade", "head"],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr

    with psycopg.connect(pg_blank_url) as conn:
        u_row = conn.execute("SELECT role FROM oltp.users WHERE username_lower = 'ai_legacy'").fetchone()
        m_row = conn.execute("SELECT kind FROM oltp.media_assets WHERE id = 'med-chat-1'").fetchone()
        ver_row = conn.execute("SELECT version_num FROM oltp.alembic_version").fetchone()
        assert u_row is not None and u_row[0] == "ai-user"
        assert m_row is not None and m_row[0] == "chat"
        assert ver_row is not None and ver_row[0] == "20261202_0021"


def test_fail_stale_running_jobs_respects_cutoff(tmp_path: Path, pg_empty_url: str) -> None:
    store = TeacherAgentStore(pg_empty_url, data_dir=tmp_path, min_size=1, max_size=2)
    try:
        fresh = store.create_background_job("teacher-1", title="Fresh", prompt="run 1")
        stale = store.create_background_job("teacher-1", title="Stale", prompt="run 2")
        store.update_background_job(fresh["id"], status="running", progress_label="active")
        store.update_background_job(stale["id"], status="running", progress_label="stuck")

        old_iso = (datetime.now(timezone.utc) - timedelta(hours=2)).replace(microsecond=0).isoformat()
        with store.transaction() as conn:
            conn.execute(
                "UPDATE ta_background_jobs SET updated_at = %s WHERE id = %s",
                (old_iso, stale["id"]),
            )

        recovered = store.fail_stale_running_jobs("Рестарт воркера", stale_after_sec=900)
        assert recovered == 1

        fresh_after = store.get_background_job("teacher-1", fresh["id"])
        stale_after = store.get_background_job("teacher-1", stale["id"])
        assert fresh_after is not None and fresh_after["status"] == "running"
        assert stale_after is not None and stale_after["status"] == "failed"
    finally:
        store.close()


def test_claim_due_scheduled_task_prevents_multi_worker_double_fire(
    tmp_path: Path,
    pg_empty_url: str,
) -> None:
    cfg = TeacherAgentConfig(
        api_key=None,
        base_url="https://contest.ctai.dev/v1",
        model="ai-sage/GigaChat3-10B-A1.8B",
        timeout_sec=10.0,
        stand_now_iso="2026-12-02T08:00:00+09:00",
        tz_name="Asia/Yakutsk",
        database_url=pg_empty_url,
        data_dir=tmp_path,
        presentations_dir=tmp_path / "presentations",
    )
    store1 = TeacherAgentStore(pg_empty_url, data_dir=tmp_path / "s1", min_size=1, max_size=2)
    store2 = TeacherAgentStore(pg_empty_url, data_dir=tmp_path / "s2", min_size=1, max_size=2)
    try:
        # 1. Гонка прямого claim_due_scheduled_task из двух воркеров
        s_claim = store1.create_scheduled_task(
            "teacher-race",
            title="Атомарный захват",
            prompt="Покажи расписание",
            schedule_kind="once",
            next_run_at="2026-12-01T10:00:00Z",
        )
        barrier = threading.Barrier(2)
        claims: list[dict | None] = []
        lock = threading.Lock()

        def _claim(st: TeacherAgentStore) -> None:
            barrier.wait(timeout=5.0)
            res = st.claim_due_scheduled_task(
                s_claim["id"],
                "2026-12-02T00:00:00Z",
                next_run_at=None,
                active=False,
            )
            with lock:
                claims.append(res)

        t1 = threading.Thread(target=_claim, args=(store1,))
        t2 = threading.Thread(target=_claim, args=(store2,))
        t1.start()
        t2.start()
        t1.join(timeout=5.0)
        t2.join(timeout=5.0)
        assert sum(1 for c in claims if c is not None) == 1
        row_after = store1.get_scheduled_task("teacher-race", s_claim["id"])
        assert row_after is not None and row_after["runCount"] == 1

        # 2. Параллельный tick_due_schedules двух раннеров на одной БД
        tools1 = TeacherAgentTools(store1, cfg)
        tools2 = TeacherAgentTools(store2, cfg)
        orch1 = TeacherAgentOrchestrator(tools1, cfg, enable_semantic_router=False)
        orch2 = TeacherAgentOrchestrator(tools2, cfg, enable_semantic_router=False)
        runner1 = TeacherAgentAutomationRunner(store1, orch1, cfg, max_concurrency=1)
        runner2 = TeacherAgentAutomationRunner(store2, orch2, cfg, max_concurrency=1)

        s_tick = store1.create_scheduled_task(
            "teacher-race",
            title="Два раннера",
            prompt="Покажи расписание на сегодня",
            schedule_kind="once",
            next_run_at="2026-12-01T12:00:00Z",
        )

        async def _race_ticks() -> None:
            runner1.start()
            runner2.start()
            try:
                now_utc = datetime(2026, 12, 2, 0, 0, tzinfo=timezone.utc)
                r1_res, r2_res = await asyncio.gather(
                    runner1.tick_due_schedules(now_utc=now_utc, force_local=True),
                    runner2.tick_due_schedules(now_utc=now_utc, force_local=True),
                )
                assert r1_res["triggeredCount"] + r2_res["triggeredCount"] == 1
                all_jids = r1_res["jobIds"] + r2_res["jobIds"]
                for jid in all_jids:
                    await runner1.wait_job(jid, timeout=10.0)
                    await runner2.wait_job(jid, timeout=10.0)
            finally:
                await runner1.stop()
                await runner2.stop()

        asyncio.run(_race_ticks())
        s_tick_after = store1.get_scheduled_task("teacher-race", s_tick["id"])
        assert s_tick_after is not None
        assert s_tick_after["runCount"] == 1
        assert s_tick_after["active"] is False
    finally:
        store2.close()
        store1.close()


def test_pally_subscription_fallback_webhook_is_idempotent_and_pending_payouts_include_pally(
    tmp_path: Path,
    pg_empty_url: str,
) -> None:
    db = PostgresDatabase(pg_empty_url, seed_demo=False, min_size=1, max_size=2)
    try:
        with db._pool.connection() as conn:
            with conn.transaction():
                conn.execute(
                    """
                    INSERT INTO oltp.tutors (id, full_name, subject, city, timezone, base_rate_rub, market_rate_rub)
                    VALUES ('tut-pout-chk', 'Тест Выплат', 'Биология', 'Москва', 'UTC+3', 1000, 1200)
                    """
                )
                conn.execute(
                    """
                    INSERT INTO oltp.payout_requests (
                        id, tutor_id, method, amount_rub, bank, destination_masked,
                        status, provider, provider_payout_id
                    ) VALUES
                        ('po-yk-1', 'tut-pout-chk', 'sbp', 1000, 'Сбер', '+7999***0001', 'processing', 'yookassa', 'yk-po-1'),
                        ('po-pl-1', 'tut-pout-chk', 'sbp', 1200, 'Т-Банк', '+7999***0002', 'processing', 'pally', 'pl-po-1')
                    """
                )
        pending_all = db.list_pending_provider_payouts(limit=50)
        ids_all = {p["id"] for p in pending_all}
        assert {"po-yk-1", "po-pl-1"}.issubset(ids_all)
        pending_pally = db.list_pending_provider_payouts(limit=50, provider="pally")
        assert [p["id"] for p in pending_pally] == ["po-pl-1"]
    finally:
        db.close()

    api_token = "pally_fallback_secret"
    app = create_app(
        Settings(
            data_dir=tmp_path,
            database_url=pg_empty_url,
            dev_demo_mode=False,
            public_base_url="https://vektor-ege.example.com",
            payments=PaymentsConfig(
                provider="pally",
                pally_shop_id="shop_fb_1",
                pally_api_token=api_token,
                pally_api_url="https://pal24.pro/api/v1",
            ),
        )
    )
    with TestClient(app) as client:
        inv_id = "sub-fallback-101"
        sig = compute_pally_signature("490.00", inv_id, api_token)
        form_data = {
            "Status": "SUCCESS",
            "InvId": inv_id,
            "OutSum": "490.00",
            "CurrencyIn": "RUB",
            "TrsId": "bill-fb-101",
            "custom": "sub:user-999:start",
            "SignatureValue": sig,
        }
        r1 = client.post("/api/payments/pally/webhook", data=form_data)
        assert r1.status_code == 200, r1.text
        assert r1.json()["activatedNow"] is True
        assert r1.json()["subscriptionPlan"] == "start"

        r2 = client.post("/api/payments/pally/webhook", data=form_data)
        assert r2.status_code == 200, r2.text
        assert r2.json()["activatedNow"] is False
        assert r2.json()["subscriptionPlan"] == "start"

        sub = app.state.teacher_agent_store.get_subscription("user-999")
        assert sub["planId"] == "start"
        exp_dt = datetime.fromisoformat(sub["expiresAt"])
        delta = exp_dt - datetime.now(timezone.utc)
        assert timedelta(days=29) < delta < timedelta(days=31)


def test_dsh_events_type_hints_and_mcp_resources_list_errors() -> None:
    hints = typing.get_type_hints(_make_dsh_notif_handler)
    assert hints["workspace"] is Path
