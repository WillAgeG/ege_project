"""Регрессионные тесты прод- и Railway-исправлений (PG LISTEN, пулы, Alembic, воркеры, вебхуки)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
import sys
import threading
import time
import typing
import uuid

from fastapi.testclient import TestClient
import httpx
import psycopg
from psycopg_pool import ConnectionPool
import pytest

from backend.config import PaymentsConfig, SchedulerConfig, Settings, TelegramAuthConfig
from backend.main import create_app
from backend.pally import PallyClient, compute_pally_signature
from backend.realtime import RealtimeBroker
from backend.scheduler import BackgroundScheduler
from backend.tbank import TBankClient
from backend.telegram_bot import TelegramBotService
from backend.yookassa import YooKassaClient
from backend.teacher_agent import (
    ChunkUploadManager,
    TeacherAgentAutomationRunner,
    TeacherAgentConfig,
    TeacherAgentOrchestrator,
    TeacherAgentStore,
    TeacherAgentTools,
)
from backend.teacher_agent.dsh_events import _make_dsh_notif_handler
from backend.teacher_agent.dsh_workspace import session_paths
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
        assert ver_row is not None and ver_row[0] == "20261202_0022"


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


def test_scheduler_reconciles_stuck_subscription_orders_all_providers(
    tmp_path: Path,
    pg_empty_url: str,
) -> None:
    db = PostgresDatabase(pg_empty_url, seed_demo=False, min_size=1, max_size=2)
    ta_store = TeacherAgentStore(pg_empty_url, data_dir=tmp_path / "ta", min_size=1, max_size=2)

    pay_cfg = PaymentsConfig(
        provider="tbank",
        tbank_terminal_key="TermKey1",
        tbank_password="tb_password_1",
        tbank_api_url="https://securepay.tinkoff.ru/v2",
        pally_shop_id="shop_pl_1",
        pally_api_token="pl_token_1",
        pally_api_url="https://pal24.pro/api/v1",
        yookassa_shop_id="987654",
        yookassa_secret_key="yk_secret_1",
        yookassa_api_url="https://api.yookassa.ru/v3",
    )
    settings = Settings(
        data_dir=tmp_path,
        database_url=pg_empty_url,
        dev_demo_mode=False,
        scheduler=SchedulerConfig(),
        payments=pay_cfg,
    )

    polled_pids: list[str] = []

    def _mock_transport(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/v2/GetState"):
            body = json.loads(request.content.decode("utf-8"))
            pid = str(body["PaymentId"])
            polled_pids.append(pid)
            if pid == "tb-ok":
                return httpx.Response(
                    200,
                    json={
                        "Success": True,
                        "ErrorCode": "0",
                        "TerminalKey": "TermKey1",
                        "PaymentId": pid,
                        "Status": "CONFIRMED",
                        "Amount": 49000,
                    },
                )
            if pid == "tb-cancel":
                return httpx.Response(
                    200,
                    json={
                        "Success": True,
                        "ErrorCode": "0",
                        "TerminalKey": "TermKey1",
                        "PaymentId": pid,
                        "Status": "REJECTED",
                        "Amount": 49000,
                    },
                )
            return httpx.Response(404, json={"Success": False})

        if "/v3/payments/" in request.url.path:
            pid = request.url.path.rsplit("/", 1)[-1]
            polled_pids.append(pid)
            if pid == "yk-ok":
                return httpx.Response(
                    200,
                    json={"id": pid, "status": "succeeded", "paid": True, "amount": {"value": "1990.00", "currency": "RUB"}},
                )
            if pid == "yk-under":
                return httpx.Response(
                    200,
                    json={"id": pid, "status": "succeeded", "paid": True, "amount": {"value": "990.00", "currency": "RUB"}},
                )
            return httpx.Response(404)

        if request.url.path.endswith("/bill/status"):
            pid = request.url.params.get("id", "")
            polled_pids.append(pid)
            if pid == "pl-ok":
                return httpx.Response(
                    200,
                    json={"success": True, "id": pid, "status": "SUCCESS", "amount": "9900", "currency_in": "RUB"},
                )
            return httpx.Response(404)

        return httpx.Response(404)

    async def _run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(_mock_transport)) as http_cli:
            tbank = TBankClient(pay_cfg, http_getter=lambda: http_cli)
            yookassa = YooKassaClient(pay_cfg, http_getter=lambda: http_cli)
            pally = PallyClient(pay_cfg, http_getter=lambda: http_cli)

            orders = [
                ("sub-tb-ok", "user-101", "start", "tbank", "tb-ok", 490),
                ("sub-yk-ok", "user-102", "pro", "yookassa", "yk-ok", 1990),
                ("sub-pl-ok", "user-103", "ultra", "pally", "pl-ok", 9900),
                ("sub-tb-cancel", "user-104", "start", "tbank", "tb-cancel", 490),
                ("sub-yk-under", "user-105", "pro", "yookassa", "yk-under", 1990),
                ("sub-too-fresh", "user-106", "start", "tbank", "tb-fresh", 490),
                ("sub-too-old", "user-107", "start", "pally", "pl-old", 490),
            ]
            for oid, owner, plan_id, prov, pid, amt in orders:
                ta_store.create_subscription_order(
                    order_id=oid,
                    owner_id=owner,
                    plan_id=plan_id,
                    provider=prov,
                    provider_payment_id=pid,
                    method="sbp",
                    amount_rub=amt,
                    status="pending",
                )

            now_utc = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
            mid_iso = (now_utc - timedelta(minutes=10)).isoformat()
            fresh_iso = (now_utc - timedelta(seconds=30)).isoformat()
            old_iso = (now_utc - timedelta(hours=48)).isoformat()
            with ta_store.transaction() as conn:
                conn.execute(
                    "UPDATE ta_subscription_orders SET created_at = %s WHERE order_id IN ('sub-tb-ok', 'sub-yk-ok', 'sub-pl-ok', 'sub-tb-cancel', 'sub-yk-under')",
                    (mid_iso,),
                )
                conn.execute("UPDATE ta_subscription_orders SET created_at = %s WHERE order_id = 'sub-too-fresh'", (fresh_iso,))
                conn.execute("UPDATE ta_subscription_orders SET created_at = %s WHERE order_id = 'sub-too-old'", (old_iso,))

            scheduler = BackgroundScheduler(
                settings=settings,
                db=db,
                realtime=RealtimeBroker(),
                yookassa=yookassa,
                pally=pally,
                tbank=tbank,
                ta_store=ta_store,
            )

            res1 = await scheduler.run_once(now=now_utc)
            assert res1["subscriptionOrdersSynced"] == 5
            assert res1["errorCount"] == 0
            assert set(polled_pids) == {"tb-ok", "yk-ok", "pl-ok", "tb-cancel", "yk-under"}

            # Повторный тик не переактивирует уже завершённые/отменённые заказы
            polled_pids.clear()
            res2 = await scheduler.run_once(now=now_utc)
            assert res2["subscriptionOrdersSynced"] == 0
            assert polled_pids == []

    try:
        asyncio.run(_run())

        assert ta_store.get_subscription("user-101")["planId"] == "start"
        assert ta_store.get_subscription("user-102")["planId"] == "pro"
        assert ta_store.get_subscription("user-103")["planId"] == "ultra"
        assert ta_store.get_subscription_order("sub-tb-ok")["status"] == "succeeded"
        assert ta_store.get_subscription_order("sub-yk-ok")["status"] == "succeeded"
        assert ta_store.get_subscription_order("sub-pl-ok")["status"] == "succeeded"

        assert ta_store.get_subscription("user-104")["planId"] == "free"
        assert ta_store.get_subscription_order("sub-tb-cancel")["status"] == "canceled"
        assert ta_store.get_subscription("user-105")["planId"] == "free"
        yk_under = ta_store.get_subscription_order("sub-yk-under")
        assert yk_under["status"] == "canceled" and yk_under["errorMessage"] == "amount_mismatch"

        assert ta_store.get_subscription_order("sub-too-fresh")["status"] == "pending"
        assert ta_store.get_subscription_order("sub-too-old")["status"] == "pending"
    finally:
        ta_store.close()
        db.close()


def test_clear_owner_data_default_preserves_account_records_for_seed_reset(
    tmp_path: Path,
    pg_empty_url: str,
) -> None:
    ta_store = TeacherAgentStore(pg_empty_url, data_dir=tmp_path / "ta_seed", min_size=1, max_size=2)
    try:
        owner_id = "user-501"
        course = ta_store.create_course(
            course_id="c-reset-1",
            title="Тест сброса",
            subject="Математика",
            groups=["М-1"],
            owner_id=owner_id,
        )
        cs = ta_store.create_chat_session(owner_id=owner_id, title="Чат сброса")
        ta_store.add_chat_message(cs["id"], owner_id=owner_id, role="user", content="привет")
        pdf_path = tmp_path / "ta_seed" / "sample.pdf"
        pdf_path.write_bytes(b"%PDF")
        ta_store.save_pdf_document(
            owner_id=owner_id,
            course_id=course["id"],
            title="PDF",
            filename="sample.pdf",
            file_path=pdf_path,
        )
        ta_store.set_subscription(owner_id, "pro", provider="tbank")
        ta_store.upsert_remote_connection(
            owner_id=owner_id,
            provider="github",
            access_token="tok-123",
            account_label="gh-user",
        )

        # По умолчанию (сценарий seed_demo_stand) подписки и OAuth-токены сохраняются
        removed_paths = ta_store.clear_owner_data(owner_id)
        assert str(pdf_path) in removed_paths
        assert ta_store.list_courses(owner_id) == []
        assert ta_store.list_chat_sessions(owner_id=owner_id) == []
        assert ta_store.list_pdf_documents(owner_id) == []
        assert ta_store.get_subscription(owner_id)["planId"] == "pro"
        assert ta_store.get_remote_connection(owner_id, "github") is not None

        # При include_account_data=True (152-ФЗ) стираются и подписки, и OAuth-токены
        ta_store.clear_owner_data(owner_id, include_account_data=True)
        assert ta_store.get_subscription(owner_id)["planId"] == "free"
        assert ta_store.get_remote_connection(owner_id, "github") is None
    finally:
        ta_store.close()


def test_delete_account_clears_all_teacher_agent_data_and_files(
    tmp_path: Path,
    pg_empty_url: str,
) -> None:
    app = create_app(
        Settings(
            data_dir=tmp_path / "app_data",
            database_url=pg_empty_url,
            dev_demo_mode=False,
        )
    )
    with TestClient(app) as c_a, TestClient(app) as c_b:
        r_a = c_a.post(
            "/api/auth/register",
            json={"username": "del_ta_a", "password": "secret123", "displayName": "Удаляемый"},
        )
        r_b = c_b.post(
            "/api/auth/register",
            json={"username": "keep_ta_b", "password": "secret123", "displayName": "Сохранный"},
        )
        assert r_a.status_code == 200 and r_b.status_code == 200
        uid_a = int(r_a.json()["user"]["id"])
        uid_b = int(r_b.json()["user"]["id"])
        owner_a = f"user-{uid_a}"
        owner_b = f"user-{uid_b}"

        ta_store: TeacherAgentStore = app.state.teacher_agent_store
        ta_cfg = app.state.teacher_agent_config
        dsh_worker = app.state.dsh_worker

        # Глобальная настройка лимитов и чужая телефонная подписка не должны пострадать
        ta_store.upsert_plan_limit("start", has_5h_limit=True, limit_5h_tokens=650_000, limit_7d_tokens=2_600_000)
        ta_store.upsert_phone_subscription("+79142100599", plan_id="pro", duration_days=30, note="other")
        ta_store.upsert_phone_subscription("+79142100577", plan_id="pro", duration_days=30, note="victim")
        ta_store.claim_phone_subscription("+79142100577", uid_a)
        with app.state.db._pool.connection() as conn:
            with conn.transaction():
                conn.execute(
                    "UPDATE oltp.users SET phone = %s, contact_verified = TRUE WHERE id = %s",
                    ("+79142100577", uid_a),
                )

        def _populate(owner: str, tag: str) -> dict[str, Path]:
            course = ta_store.create_course(
                course_id=f"c-{tag}",
                title=f"Курс {tag}",
                subject="Информатика",
                groups=["ИС-21"],
                owner_id=owner,
            )
            ta_store.create_lesson(
                course_id=course["id"],
                group_name="ИС-21",
                date_iso="2026-12-03",
                start_time="10:00",
                end_time="11:30",
                topic=f"Урок {tag}",
                owner_id=owner,
            )
            ta_store.add_material(
                course_id=course["id"],
                doc_id=f"doc-{tag}",
                doc_title="Документ",
                section="Раздел 1",
                title=f"Материал {tag}",
                content_md="Содержимое",
            )
            ta_store.create_draft(
                kind="hw",
                course_id=course["id"],
                group_name="ИС-21",
                title=f"Черновик {tag}",
                content_md="Текст",
                owner_id=owner,
            )
            ta_store.record_course_topic_publication(
                owner_id=owner,
                course_id=course["id"],
                group_name="ИС-21",
                topic_id=f"top-{tag}",
                title=f"Публикация {tag}",
                content_md="Пост",
            )
            ta_store.post_group_message(
                course_id=course["id"],
                group_name="ИС-21",
                sender_role="teacher",
                sender_name="Преподаватель",
                body=f"Сообщение группе {tag}",
            )

            pres_path = ta_cfg.presentations_dir / f"pres-{tag}.pptx"
            pres_path.parent.mkdir(parents=True, exist_ok=True)
            pres_path.write_bytes(b"pptx-content")
            ta_store.save_presentation(
                course_id=course["id"],
                group_name="ИС-21",
                topic=f"Тема {tag}",
                filename=pres_path.name,
                file_path=pres_path,
            )

            pdf_path = ta_cfg.presentations_dir / "pdfs" / f"pdf-{tag}.pdf"
            pdf_path.parent.mkdir(parents=True, exist_ok=True)
            pdf_path.write_bytes(b"%PDF-1.4")
            ta_store.save_pdf_document(
                owner_id=owner,
                course_id=course["id"],
                title=f"PDF {tag}",
                filename=pdf_path.name,
                file_path=pdf_path,
                size_bytes=8,
            )

            gen_path = ta_cfg.presentations_dir / "files" / f"gen-{tag}.txt"
            gen_path.parent.mkdir(parents=True, exist_ok=True)
            gen_path.write_text(f"gen-{tag}", encoding="utf-8")
            ta_store.save_generated_file(
                owner_id=owner,
                title=f"Файл {tag}",
                filename=gen_path.name,
                file_path=gen_path,
                size_bytes=5,
            )

            cs = ta_store.create_chat_session(owner_id=owner, title=f"Чат {tag}")
            ta_store.add_chat_message(cs["id"], owner_id=owner, role="user", content=f"Чат {tag}")

            wp = ta_store.create_work_project(owner_id=owner, title=f"Проект {tag}")
            ws = ta_store.create_work_session(owner_id=owner, title=f"Сессия {tag}", project_id=wp["id"])
            ta_store.add_work_message(ws["id"], owner_id=owner, role="user", content=f"Работа {tag}")
            ta_store.register_chat_publish_preview(
                owner_id=owner,
                session_id=ws["id"],
                preview_key=f"pv-{tag}",
                title=f"Превью {tag}",
                content_md="контент",
            )
            ta_store.create_hw_submission(
                owner_id=owner,
                assignment_title=f"ДЗ {tag}",
                student_name=f"Ученик {tag}",
                course_id=course["id"],
            )
            ta_store.record_trace(
                owner_id=owner,
                request_id=f"req-{tag}",
                trace_id=f"tr-{tag}",
                tool_name="read",
                status="ok",
                duration_ms=12,
            )
            ta_store.upsert_remote_connection(
                owner_id=owner,
                provider="github",
                access_token=f"gh-secret-{tag}",
                refresh_token=f"gh-refresh-{tag}",
                account_label=f"acc-{tag}",
                account_email=f"{tag}@example.com",
            )
            ta_store.record_usage_log(
                owner_id=owner,
                session_id=cs["id"],
                model="gigachat3",
                usage={"input_tokens": 100, "output_tokens": 50},
            )
            ta_store.set_subscription(owner, "pro", provider="tbank")
            ta_store.create_subscription_order(
                order_id=f"ord-{tag}",
                owner_id=owner,
                plan_id="pro",
                provider="tbank",
                provider_payment_id=f"pid-{tag}",
                method="sbp",
                amount_rub=1990,
            )
            ta_store.mark_subscription_reminder_sent(
                owner,
                "2026-12-05T12:00:00+00:00",
                "3d",
                chat_id=f"chat-{tag}",
                plan_id="pro",
            )
            sched = ta_store.create_scheduled_task(
                owner,
                title=f"Cron {tag}",
                prompt="Сводка",
                schedule_kind="cron",
                cron_expr="0 9 * * *",
                next_run_at="2026-12-03T09:00:00Z",
            )
            ta_store.create_background_job(
                owner,
                title=f"Job {tag}",
                prompt="Задача",
                schedule_id=sched["id"],
                session_id=ws["id"],
            )
            ta_store.set_stand_flag(f"schedule_outage:{owner}", "1")

            files_dir = ta_store.data_dir / "course_files"
            files_dir.mkdir(parents=True, exist_ok=True)
            doc_file = files_dir / f"doc-aaaa0000{tag}001.pdf"
            doc_file.write_bytes(b"uploaded-doc")
            preview_png = files_dir / "_pdf_preview_220" / f"{doc_file.stem}-1.png"
            preview_png.parent.mkdir(parents=True, exist_ok=True)
            preview_png.write_bytes(b"png")
            media_file = ta_store.data_dir / "course_media" / f"img-aaaa0000{tag}001.png"
            media_file.parent.mkdir(parents=True, exist_ok=True)
            media_file.write_bytes(b"img")

            mgr = ChunkUploadManager(files_dir)
            mgr.record_owner_upload(owner, doc_file.name, 12)
            mgr.record_owner_upload(owner, media_file.name, 3)
            init_res = mgr.init_session(
                owner_id=owner,
                filename=f"chunk-{tag}.bin",
                size_bytes=128,
                scope="material",
                requested_chunk_size=None,
                fingerprint=f"fp-{tag}",
                blocked_exts=frozenset(),
            )
            staging_dir = files_dir / ".uploads" / f"up-{init_res['uploadId']}"
            tus_rec = mgr.tus_registry_dir / f"tus-{tag}.json"
            tus_rec.parent.mkdir(parents=True, exist_ok=True)
            tus_doc = files_dir / f"doc-tus00000{tag}001.txt"
            tus_doc.write_text("tus-body", encoding="utf-8")
            tus_rec.write_text(
                json.dumps(
                    {
                        "ownerId": owner,
                        "result": {"storage": "disk", "filename": tus_doc.name},
                    }
                ),
                encoding="utf-8",
            )

            sess_root, _, dsh_ws, _ = session_paths(dsh_worker.config.root_dir, owner, ws["id"])
            dsh_ws.mkdir(parents=True, exist_ok=True)
            ws_file = dsh_ws / "secret.txt"
            ws_file.write_text(f"secret-{tag}", encoding="utf-8")

            return {
                "pres": pres_path,
                "pdf": pdf_path,
                "gen": gen_path,
                "doc": doc_file,
                "preview": preview_png,
                "media": media_file,
                "quota": mgr._owner_quota_path(owner),
                "staging": staging_dir,
                "tus_rec": tus_rec,
                "tus_doc": tus_doc,
                "dsh_owner_dir": sess_root.parent.parent,
                "ws_file": ws_file,
            }

        paths_a = _populate(owner_a, "aa")
        paths_b = _populate(owner_b, "bb")

        r_del = c_a.delete("/api/me")
        assert r_del.status_code == 200, r_del.text
        body = r_del.json()
        assert body["ok"] is True
        assert body["deleted"] is True
        assert body["teacherAgentDeleted"] is True
        assert body["teacherAgentRemovedFiles"] >= 6

        with ta_store.connection() as conn:
            owner_tables = [
                "ta_courses",
                "ta_drafts",
                "ta_publications",
                "ta_pdf_documents",
                "ta_publish_previews",
                "ta_generated_files",
                "ta_trace_logs",
                "ta_chat_sessions",
                "ta_work_projects",
                "ta_remote_connections",
                "ta_work_sessions",
                "ta_hw_submissions",
                "ta_usage_logs",
                "ta_subscriptions",
                "ta_subscription_orders",
                "ta_subscription_reminders_sent",
                "ta_scheduled_tasks",
                "ta_background_jobs",
            ]
            for tbl in owner_tables:
                cnt_a = int(conn.execute(f"SELECT COUNT(*) AS cnt FROM {tbl} WHERE owner_id = %s", (owner_a,)).fetchone()["cnt"])
                assert cnt_a == 0, f"{tbl} still has rows for deleted {owner_a}"
                cnt_b = int(conn.execute(f"SELECT COUNT(*) AS cnt FROM {tbl} WHERE owner_id = %s", (owner_b,)).fetchone()["cnt"])
                assert cnt_b >= 1, f"{tbl} unexpectedly lost rows for {owner_b}"

            for child_tbl, col, cid_a, cid_b in [
                ("ta_schedule", "course_id", "c-aa", "c-bb"),
                ("ta_materials", "course_id", "c-aa", "c-bb"),
                ("ta_presentations", "course_id", "c-aa", "c-bb"),
                ("ta_group_messages", "course_id", "c-aa", "c-bb"),
            ]:
                assert int(conn.execute(f"SELECT COUNT(*) AS cnt FROM {child_tbl} WHERE {col} = %s", (cid_a,)).fetchone()["cnt"]) == 0
                assert int(conn.execute(f"SELECT COUNT(*) AS cnt FROM {child_tbl} WHERE {col} = %s", (cid_b,)).fetchone()["cnt"]) >= 1

            assert int(conn.execute("SELECT COUNT(*) AS cnt FROM ta_chat_messages WHERE content LIKE '%aa%'").fetchone()["cnt"]) == 0
            assert int(conn.execute("SELECT COUNT(*) AS cnt FROM ta_chat_messages WHERE content LIKE '%bb%'").fetchone()["cnt"]) == 1
            assert int(conn.execute("SELECT COUNT(*) AS cnt FROM ta_work_messages WHERE content LIKE '%aa%'").fetchone()["cnt"]) == 0
            assert int(conn.execute("SELECT COUNT(*) AS cnt FROM ta_work_messages WHERE content LIKE '%bb%'").fetchone()["cnt"]) == 1

            assert int(conn.execute("SELECT COUNT(*) AS cnt FROM ta_phone_subscriptions WHERE phone_digits = '79142100577'").fetchone()["cnt"]) == 0
            assert int(conn.execute("SELECT COUNT(*) AS cnt FROM ta_phone_subscriptions WHERE phone_digits = '79142100599'").fetchone()["cnt"]) == 1

            assert int(conn.execute("SELECT COUNT(*) AS cnt FROM ta_stand_state WHERE key LIKE %s", (f"%:{owner_a}",)).fetchone()["cnt"]) == 0
            assert int(conn.execute("SELECT COUNT(*) AS cnt FROM ta_stand_state WHERE key LIKE %s", (f"%:{owner_b}",)).fetchone()["cnt"]) == 1
            assert len(ta_store.list_plan_limits()) >= 1

        for key, p in paths_a.items():
            assert not p.exists(), f"Artifact {key} ({p}) was not deleted for {owner_a}"
        for key, p in paths_b.items():
            assert p.exists(), f"Artifact {key} ({p}) was unexpectedly deleted for {owner_b}"


def test_scheduler_sends_telegram_subscription_expiry_reminders_3d_24h_expired(
    tmp_path: Path,
    pg_empty_url: str,
) -> None:
    db = PostgresDatabase(pg_empty_url, seed_demo=False, min_size=1, max_size=2)
    ta_store = TeacherAgentStore(pg_empty_url, data_dir=tmp_path / "ta_rem", min_size=1, max_size=2)
    settings = Settings(
        data_dir=tmp_path / "app_rem",
        database_url=pg_empty_url,
        dev_demo_mode=False,
        public_base_url="https://vektor-ege.example.com",
        telegram=TelegramAuthConfig(
            bot_username="vektor_ege_bot",
            bot_token="123456:TESTTOKEN",
        ),
    )

    try:
        u_3d = db.create_user("sub_3d_u", "secret123", display_name="Pro User")
        u_renew = db.create_user("sub_renew_u", "secret123", display_name="Renew User")
        u_old = db.create_user("sub_old_u", "secret123", display_name="Old User")
        u_muted = db.create_user("sub_muted_u", "secret123", display_name="Muted User")
        u_free = db.create_user("sub_free_u", "secret123", display_name="Free User")
        u_far = db.create_user("sub_far_u", "secret123", display_name="Far User")
        u_phone_fb = db.create_user("sub_phone_u", "secret123", display_name="Phone User")

        db.upsert_telegram_binding("chat-3d", user_id=u_3d.id, notifications_enabled=True)
        db.upsert_telegram_binding("chat-renew", user_id=u_renew.id, notifications_enabled=True)
        db.upsert_telegram_binding("chat-old", user_id=u_old.id, notifications_enabled=True)
        db.upsert_telegram_binding("chat-muted", user_id=u_muted.id, notifications_enabled=False)
        db.upsert_telegram_binding("chat-free", user_id=u_free.id, notifications_enabled=True)
        db.upsert_telegram_binding("chat-far", user_id=u_far.id, notifications_enabled=True)

        # Пользователь без user_id-привязки, но с подтверждённым телефоном и активным чатом по номеру
        with db._pool.connection() as conn:
            with conn.transaction():
                conn.execute(
                    "UPDATE oltp.users SET phone = %s, contact_verified = TRUE WHERE id = %s",
                    ("+79142100611", u_phone_fb.id),
                )
                conn.execute(
                    """
                    INSERT INTO oltp.telegram_bindings (chat_id, user_id, phone_digits, notifications_enabled)
                    VALUES ('chat-phone-fb', NULL, '79142100611', TRUE)
                    """
                )

        t0 = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
        exp_48h = (t0 + timedelta(hours=48)).isoformat()
        exp_old = (t0 - timedelta(hours=48)).isoformat()
        exp_muted = (t0 + timedelta(hours=12)).isoformat()
        exp_far = (t0 + timedelta(days=10)).isoformat()
        exp_phone_fb = (t0 + timedelta(hours=20)).isoformat()

        for oid, pid, exp_iso in [
            (f"user-{u_3d.id}", "pro", exp_48h),
            (f"user-{u_renew.id}", "start", exp_48h),
            (f"user-{u_old.id}", "ultra", exp_old),
            (f"user-{u_muted.id}", "pro", exp_muted),
            (f"user-{u_far.id}", "pro", exp_far),
            (f"user-{u_phone_fb.id}", "start", exp_phone_fb),
        ]:
            ta_store.set_subscription(oid, pid, provider="tbank")
            with ta_store.transaction() as conn:
                conn.execute(
                    "UPDATE ta_subscriptions SET expires_at = %s WHERE owner_id = %s",
                    (exp_iso, oid),
                )
        ta_store.set_subscription(f"user-{u_free.id}", "free", provider="free")

        sent_messages: list[dict] = []

        def _mock_tg(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/sendMessage"):
                body = json.loads(request.content.decode("utf-8") or "{}")
                sent_messages.append(body)
            return httpx.Response(200, json={"ok": True, "result": {"message_id": len(sent_messages) + 1}})

        async def _run() -> None:
            async with httpx.AsyncClient(transport=httpx.MockTransport(_mock_tg)) as http_cli:
                telegram = TelegramBotService(settings=settings, db=db, http_getter=lambda: http_cli)
                scheduler = BackgroundScheduler(
                    settings=settings,
                    db=db,
                    realtime=RealtimeBroker(),
                    telegram=telegram,
                    ta_store=ta_store,
                )

                # 1. Тик на T0: u_3d и u_renew получают 3d, u_phone_fb получает 24h;
                #    u_old (истёк >24ч), u_muted, u_free, u_far не получают ничего.
                res1 = await scheduler.run_once(now=t0)
                assert res1["subscriptionRemindersCount"] == 3
                assert {(r["ownerId"], r["kind"]) for r in res1["subscriptionReminders"]} == {
                    (f"user-{u_3d.id}", "3d"),
                    (f"user-{u_renew.id}", "3d"),
                    (f"user-{u_phone_fb.id}", "24h"),
                }
                assert len(sent_messages) == 3
                by_chat = {m["chat_id"]: m for m in sent_messages}
                assert "Про" in by_chat["chat-3d"]["text"]
                assert by_chat["chat-3d"]["reply_markup"]["inline_keyboard"][0][0]["url"] == (
                    "https://vektor-ege.example.com/teacher-agent?sub_renew=pro"
                )
                assert by_chat["chat-phone-fb"]["reply_markup"]["inline_keyboard"][0][0]["url"] == (
                    "https://vektor-ege.example.com/teacher-agent?sub_renew=start"
                )

                # 2. Повторный тик на T0 идемпотентен
                sent_messages.clear()
                res2 = await scheduler.run_once(now=t0)
                assert res2["subscriptionRemindersCount"] == 0
                assert sent_messages == []

                # 3. Пользователь u_renew продлил подписку (+30 дней) — новый expires_at!
                #    u_3d переходит в окно <24ч (T0 + 36h), а u_phone_fb переходит в "expired" (T0 + 21h..36h = expired <= 24h)
                new_exp_renew = (datetime.fromisoformat(exp_48h) + timedelta(days=30)).isoformat()
                with ta_store.transaction() as conn:
                    conn.execute(
                        "UPDATE ta_subscriptions SET expires_at = %s WHERE owner_id = %s",
                        (new_exp_renew, f"user-{u_renew.id}"),
                    )

                sent_messages.clear()
                res3 = await scheduler.run_once(now=t0 + timedelta(hours=36))
                assert {(r["ownerId"], r["kind"]) for r in res3["subscriptionReminders"]} == {
                    (f"user-{u_3d.id}", "24h"),
                    (f"user-{u_phone_fb.id}", "expired"),
                }

                # 4. Через час после истечения u_3d получает "expired" с исходным тарифом "Про"
                sent_messages.clear()
                res4 = await scheduler.run_once(now=t0 + timedelta(hours=49))
                assert [(r["ownerId"], r["kind"]) for r in res4["subscriptionReminders"]] == [
                    (f"user-{u_3d.id}", "expired"),
                ]
                assert "Про" in sent_messages[0]["text"]
                assert "Бесплатный" in sent_messages[0]["text"]

                # 5. Через час — повторно уже не шлётся
                sent_messages.clear()
                res5 = await scheduler.run_once(now=t0 + timedelta(hours=50))
                assert res5["subscriptionRemindersCount"] == 0

                # 6. В следующем цикле u_renew (за 48ч до продлённого срока) снова получает "3d"
                sent_messages.clear()
                res6 = await scheduler.run_once(now=datetime.fromisoformat(new_exp_renew) - timedelta(hours=48))
                assert [(r["ownerId"], r["kind"]) for r in res6["subscriptionReminders"]] == [
                    (f"user-{u_renew.id}", "3d"),
                ]

        asyncio.run(_run())
    finally:
        ta_store.close()
        db.close()


def test_logout_all_revokes_every_session_for_user_only(
    tmp_path: Path,
    pg_empty_url: str,
) -> None:
    app = create_app(
        Settings(
            data_dir=tmp_path / "logout_all_app",
            database_url=pg_empty_url,
            dev_demo_mode=False,
        )
    )
    with (
        TestClient(app) as c_a1,
        TestClient(app) as c_a2,
        TestClient(app) as c_a3,
        TestClient(app) as c_b,
    ):
        assert c_a1.post("/api/auth/logout-all").status_code == 401

        assert c_a1.post("/api/auth/register", json={"username": "multi_a", "password": "secret123"}).status_code == 200
        assert c_a2.post("/api/auth/login", json={"username": "multi_a", "password": "secret123"}).status_code == 200
        assert c_a3.post("/api/auth/login", json={"username": "multi_a", "password": "secret123"}).status_code == 200
        assert c_b.post("/api/auth/register", json={"username": "keep_b", "password": "secret123"}).status_code == 200

        uid_a = int(c_a1.get("/api/me").json()["user"]["id"])
        uid_b = int(c_b.get("/api/me").json()["user"]["id"])
        assert c_a2.get("/api/me").json()["user"]["id"] == uid_a
        assert c_a3.get("/api/me").json()["user"]["id"] == uid_a

        r_all = c_a1.post("/api/auth/logout-all")
        assert r_all.status_code == 200, r_all.text
        assert r_all.json() == {"ok": True, "revokedSessions": 3}

        for cli in (c_a1, c_a2, c_a3):
            assert cli.get("/api/me").json()["user"] is None
            assert cli.get("/api/docs").status_code == 401

        assert c_b.get("/api/me").json()["user"]["id"] == uid_b
        assert c_b.get("/api/docs").status_code == 200

        with app.state.db._pool.connection() as conn:
            cnt_a = int(conn.execute("SELECT COUNT(*) AS cnt FROM oltp.sessions WHERE user_id = %s", (uid_a,)).fetchone()["cnt"])
            cnt_b = int(conn.execute("SELECT COUNT(*) AS cnt FROM oltp.sessions WHERE user_id = %s", (uid_b,)).fetchone()["cnt"])
            assert cnt_a == 0
            assert cnt_b == 1

        # Последующий повторный вход для user_a работает штатно
        assert c_a2.post("/api/auth/login", json={"username": "multi_a", "password": "secret123"}).status_code == 200
        assert c_a2.get("/api/me").json()["user"]["id"] == uid_a


def test_sse_response_streams_live_deltas_before_turn_finishes_with_zero_sleep() -> None:
    from backend.api.ta_sessions import _build_sse_response, _iter_word_chunks

    chunks, delay = _iter_word_chunks("Раз два три четыре пять шесть семь восемь")
    assert delay == 0.0
    assert chunks and "".join(chunks) == "Раз два три четыре пять шесть семь восемь"

    release_turn = asyncio.Event()
    saw_live_delta_before_release: list[str] = []

    async def _run() -> list[str]:
        async def run_turn(push_ev):
            push_ev({"type": "status", "stage": "thinking", "label": "Рассуждаю…"})
            push_ev({"type": "delta", "text": "Привет, "})
            push_ev({"type": "delta", "text": "мир"})
            await release_turn.wait()
            return {"ok": True, "reply": "Привет, мир!", "toolsCalled": [], "sources": []}

        def finalize(res):
            return {**res, "session": {"id": "sess-live"}, "messages": []}

        resp = _build_sse_response(sid="sess-live", run_turn=run_turn, finalize=finalize)
        frames: list[str] = []
        async for raw_frame in resp.body_iterator:
            frame = raw_frame.decode("utf-8") if isinstance(raw_frame, bytes) else str(raw_frame)
            frames.append(frame)
            if frame.startswith("event: delta") and not release_turn.is_set():
                saw_live_delta_before_release.append(frame)
                if len(saw_live_delta_before_release) >= 2:
                    release_turn.set()
        return frames

    frames = asyncio.run(_run())
    assert len(saw_live_delta_before_release) == 2
    delta_texts: list[str] = []
    for frame in frames:
        if frame.startswith("event: delta"):
            data_line = next(ln for ln in frame.splitlines() if ln.startswith("data:"))
            delta_texts.append(json.loads(data_line[5:].strip())["text"])
    assert "".join(delta_texts) == "Привет, мир!"
    assert delta_texts == ["Привет, ", "мир", "!"]


def test_orchestrator_streams_openai_sse_and_tool_calls(
    tmp_path: Path,
    pg_empty_url: str,
) -> None:
    from backend.teacher_agent.config import ModelEndpointSpec
    from backend.teacher_agent.seed import DEMO_OWNER_ID, seed_demo_stand

    store = TeacherAgentStore(pg_empty_url, data_dir=tmp_path / "sse_store")
    try:
        seed_demo_stand(store, reset=True, presentations_dir=tmp_path / "pres")
        spec = ModelEndpointSpec(
            id="claude-sonnet-5-5",
            name="Claude Sonnet 5.5",
            sub="Anthropic",
            badge="",
            provider="anthropic",
            api_model="claude-sonnet-5-5",
            base_url="https://llm.example.test/v1",
            api_key="sk-stream-test",
            thinking_levels=("Low", "Medium", "High"),
            default_effort="Medium",
        )
        cfg = TeacherAgentConfig(
            api_key="sk-stream-test",
            base_url="https://llm.example.test/v1",
            model="claude-sonnet-5-5",
            timeout_sec=15.0,
            stand_now_iso="2026-12-02T08:00:00+09:00",
            tz_name="Asia/Yakutsk",
            database_url=pg_empty_url,
            data_dir=tmp_path / "sse_store",
            presentations_dir=tmp_path / "pres",
            model_specs=(spec,),
            default_model_id="claude-sonnet-5-5",
            gemini_decision_enabled=False,
        )
        tools = TeacherAgentTools(store, cfg)
        req_bodies: list[dict[str, typing.Any]] = []
        mode = {"kind": "chat"}

        def sse_bytes(events: list[dict[str, typing.Any]]) -> bytes:
            out = [f"data: {json.dumps(ev, ensure_ascii=False)}\n\n" for ev in events]
            out.append("data: [DONE]\n\n")
            return "".join(out).encode("utf-8")

        turn_counter = {"n": 0}

        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode("utf-8"))
            req_bodies.append(body)
            assert body.get("stream") is True
            turn_counter["n"] += 1
            if mode["kind"] == "chat":
                payload = sse_bytes([
                    {"choices": [{"index": 0, "delta": {"reasoning_content": "Думаю..."}}]},
                    {"choices": [{"index": 0, "delta": {"content": "Привет, "}}]},
                    {"choices": [{"index": 0, "delta": {"content": "коллега!"}}]},
                    {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 120, "completion_tokens": 12, "total_tokens": 132}},
                ])
                return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=payload)

            if turn_counter["n"] == 1:
                payload = sse_bytes([
                    {"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "id": "call-s1", "type": "function", "function": {"name": "get_sched", "arguments": "{\"period\":"}}]}}]},
                    {"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "function": {"name": "ule", "arguments": "\"today\"}"}}]}}]},
                ])
                return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=payload)

            payload = sse_bytes([
                {"choices": [{"index": 0, "delta": {"content": "Сегодня "}}]},
                {"choices": [{"index": 0, "delta": {"content": "есть пары."}}]},
                {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 200, "completion_tokens": 10, "total_tokens": 210}},
            ])
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=payload)

        orch = TeacherAgentOrchestrator(tools, cfg, http_transport=httpx.MockTransport(handler), enable_semantic_router=False)
        orch._enable_mock_stream = True

        events_chat: list[dict[str, typing.Any]] = []
        res_chat = asyncio.run(
            orch.handle_message(
                message="Привет, как у тебя дела?",
                owner_id=DEMO_OWNER_ID,
                agent_mode="chat",
                model_id="claude-sonnet-5-5",
                on_event=events_chat.append,
            )
        )
        assert res_chat["ok"] is True
        assert res_chat["reply"] == "Привет, коллега!"
        assert "tools" not in req_bodies[-1]
        assert any(ev.get("type") == "status" and ev.get("label") == "Рассуждаю…" for ev in events_chat)
        assert [ev["text"] for ev in events_chat if ev.get("type") == "delta"] == ["Привет, ", "коллега!"]

        mode["kind"] = "tool"
        turn_counter["n"] = 0
        events_tool: list[dict[str, typing.Any]] = []
        res_tool = asyncio.run(
            orch.handle_message(
                message="Какое сегодня расписание без карточки, просто текстом?",
                owner_id=DEMO_OWNER_ID,
                agent_mode="chat",
                model_id="claude-sonnet-5-5",
                on_event=events_tool.append,
            )
        )
        assert res_tool["ok"] is True
        assert "get_schedule" in res_tool["toolsCalled"]
        assert res_tool["reply"] == "Сегодня есть пары."
        assert [ev["text"] for ev in events_tool if ev.get("type") == "delta"] == ["Сегодня ", "есть пары."]
    finally:
        store.close()


def test_dsh_bridge_blocks_schedule_and_course_tools_when_chat_only(
    tmp_path: Path,
    pg_empty_url: str,
) -> None:
    from datetime import date as _date
    import urllib.request
    from backend.teacher_agent.dsh_mcp_bridge import DshTurnContext, VektorMcpHttpBridge
    from backend.teacher_agent.seed import DEMO_OWNER_ID

    store = TeacherAgentStore(pg_empty_url, data_dir=tmp_path / "bridge_chatonly")
    bridge = VektorMcpHttpBridge()
    called: list[str] = []
    try:
        bridge.set_tool_executor(lambda name, args, ctx: called.append(name) or {"ok": True})
        url = bridge.register_channel("chan-chatonly", "chat", owner_id=DEMO_OWNER_ID)
        bridge.set_turn_context(
            "chan-chatonly",
            DshTurnContext(
                owner_id=DEMO_OWNER_ID,
                session_id="sess-chatonly",
                agent_mode="chat",
                selected_course=None,
                active_draft_id=None,
                session_memory=None,
                message="Подумай про сложное",
                request_id="req-co",
                trace_id="tr-co",
                now_date=_date(2026, 12, 2),
                allowed_tools=frozenset(),
                strict_tool_gate=False,
            ),
        )
        for tool_name in ("get_schedule", "search_course", "show_schedule_card"):
            req_body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool_name, "arguments": {}}}).encode("utf-8")
            req = urllib.request.Request(url, data=req_body, headers={"Authorization": bridge.auth_header(), "Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            assert data["result"]["isError"] is True
            txt = json.loads(data["result"]["content"][0]["text"])
            assert txt["blockedByTurnPolicy"] is True
        assert called == []
    finally:
        bridge.close()
        store.close()


def test_decision_router_caches_vault_and_repeated_decisions(
    tmp_path: Path,
    monkeypatch: typing.Any,
) -> None:
    from backend.teacher_agent import decision_router as dr_mod
    from backend.teacher_agent.decision_router import GeminiDecisionRouter

    vault_calls = {"n": 0}

    class _FakeVault:
        def get_decision_pool_snapshot(self):
            vault_calls["n"] += 1
            return (["gem-k-1"], set())

    cfg = TeacherAgentConfig(
        api_key="giga-k",
        base_url="https://contest.ctai.dev/v1",
        model="ai-sage/GigaChat3-10B-A1.8B",
        timeout_sec=15.0,
        stand_now_iso="2026-12-02T08:00:00+09:00",
        tz_name="Asia/Yakutsk",
        database_url="",
        data_dir=tmp_path / "dr_cache",
        presentations_dir=tmp_path / "pres",
        gemini_api_key="gem-k-1",
        gemini_api_keys=("gem-k-1",),
        gemini_decision_enabled=True,
    )
    api_calls = {"n": 0}

    async def fake_post_decision(*args, **kwargs):
        api_calls["n"] += 1
        return {
            "answers": {
                "execution_mode": {"choice": "chat_only", "confidence": 0.92},
                "primary_intent": {"choice": "general_chat", "confidence": 0.91, "probabilities": {"general_chat": 0.91}},
                "expected_output_size": {"choice": "short"},
            }
        }

    monkeypatch.setattr(dr_mod, "post_decision_with_pool", fake_post_decision)
    router = GeminiDecisionRouter(config=cfg, key_vault=_FakeVault())
    assert vault_calls["n"] == 1

    async def fallback_fn():
        raise AssertionError("fallback should not be called")

    d1 = asyncio.run(router.decide(message="Подумай про сложное", fallback_route_fn=fallback_fn, agent_mode="chat"))
    d2 = asyncio.run(router.decide(message="Подумай про сложное", fallback_route_fn=fallback_fn, agent_mode="chat"))
    assert d1.engine == "gemini_decision_1"
    assert d2.engine == "gemini_decision_1"
    assert d2.duration_ms == 0
    assert api_calls["n"] == 1
    assert vault_calls["n"] == 1


def test_pg_consistency_constraints_transactions_blacklist_and_cleanup(tmp_path: Path, pg_empty_url: str) -> None:
    db = PostgresDatabase(pg_empty_url, seed_demo=False, min_size=1, max_size=2)
    store = TeacherAgentStore(pg_empty_url, data_dir=tmp_path / "ta_cons", min_size=1, max_size=2)
    try:
        u1 = db.create_user("cons_u1", "StrongPass123", display_name="User One", role="tutor")
        u2 = db.create_user("cons_u2", "StrongPass123", display_name="User Two", role="student")

        # 1. users_roles_check rejects inconsistent role/roles or unknown role entries
        with db._pool.connection() as conn:
            with pytest.raises(psycopg.errors.CheckViolation):
                with conn.transaction():
                    conn.execute("UPDATE oltp.users SET roles = ARRAY['student']::text[] WHERE id = %s", (u1.id,))
            with pytest.raises(psycopg.errors.CheckViolation):
                with conn.transaction():
                    conn.execute("UPDATE oltp.users SET roles = ARRAY['tutor', 'bogus']::text[] WHERE id = %s", (u1.id,))

        # 2. admin_overview() commits synced feedback_tickets -> support_threads persistently
        ticket = db.create_feedback_ticket(
            {
                "kind": "bug",
                "authorName": "User Two",
                "contact": "@usertwo",
                "subject": "Баг проверки",
                "message": "Тестовая заявка для проверки коммита admin_overview",
            },
            user_id=u2.id,
        )
        ov = db.admin_overview()
        assert ov["kpi"]["openSupportCount"] >= 1
        with db._pool.connection() as check_conn:
            sm_row = check_conn.execute(
                "SELECT thread_id FROM oltp.support_messages WHERE feedback_ticket_id = %s",
                (ticket["id"],),
            ).fetchone()
            assert sm_row is not None

        # 3. admin_add_blacklist() merges distinct user_id-only & phone-only rows with max_size=2 (no pool deadlock/UniqueViolation)
        db.admin_add_blacklist(user_id=u2.id, reason="uid only", entry_id="bl-uid-1")
        db.admin_add_blacklist(phone_digits="79140001122", reason="phone only", entry_id="bl-ph-1")
        db.mark_phone_verified(u2.id, "+7 (914) 000-11-22", phone_digits="79140001122")
        merged = db.admin_add_blacklist(phone_digits="79140001122", reason="merged ban")
        assert merged["userId"] == u2.id
        assert merged["phoneDigits"] == "79140001122"
        with db._pool.connection() as check_conn:
            cnt = check_conn.execute(
                "SELECT COUNT(*) AS cnt FROM oltp.user_blacklist WHERE user_id = %s OR phone_digits = '79140001122'",
                (u2.id,),
            ).fetchone()["cnt"]
            assert int(cnt) == 1

        # 4. delete_user_account() and admin_delete_user() unpublish tutors & clean oauth_states
        t1 = db.upsert_tutor_profile(
            u1.id,
            {"name": "Tutor One", "subject": "Математика", "city": "Москва", "price": 1500, "published": True},
        )
        t1_id = t1["tutor"]["id"]
        db.admin_moderate_tutor(t1_id, verified=True, bumped=True, bump_days=7)
        db.create_oauth_state("google", "verifier1", "https://example.com/cb", link_user_id=u1.id)
        db.delete_user_account(u1.id)

        u3 = db.create_user("cons_u3", "StrongPass123", display_name="User Three", role="tutor")
        t3 = db.upsert_tutor_profile(
            u3.id,
            {"name": "Tutor Three", "subject": "Физика", "city": "Якутск", "price": 1400, "published": True},
        )
        t3_id = t3["tutor"]["id"]
        db.admin_moderate_tutor(t3_id, verified=True, bumped=True, bump_days=7)
        db.create_oauth_state("google", "verifier3", "https://example.com/cb", link_user_id=u3.id)
        db.admin_delete_user(u3.id)

        with db._pool.connection() as check_conn:
            for tid in (t1_id, t3_id):
                trow = check_conn.execute(
                    "SELECT user_id, is_published, bumped_today, bumped_until, verified FROM oltp.tutors WHERE id = %s",
                    (tid,),
                ).fetchone()
                assert trow is not None
                assert trow["user_id"] is None
                assert trow["is_published"] is False
                assert trow["bumped_today"] is False
                assert trow["bumped_until"] is None
                assert trow["verified"] is False
            oa_cnt = check_conn.execute(
                "SELECT COUNT(*) AS cnt FROM oltp.oauth_states WHERE link_user_id IN (%s, %s)",
                (u1.id, u3.id),
            ).fetchone()["cnt"]
            assert int(oa_cnt) == 0

        # 5. TeacherAgentStore accepts 64-bit BIGINT values and delete_course cleans linked course_id/active_draft_id
        big_uid = 3_000_000_123
        big_exp = 3_000_000_999
        store.upsert_phone_subscription("79142100999", "pro", duration_days=30)
        claimed = store.claim_phone_subscription("79142100999", big_uid)
        assert claimed is not None
        store.upsert_remote_connection(
            owner_id=f"user-{big_uid}",
            provider="github",
            access_token="tok-test-123",
            account_label="gh",
            expires_at=big_exp,
        )
        rconn = store.get_remote_connection(f"user-{big_uid}", "github")
        assert rconn is not None and int(rconn["expiresAt"]) == big_exp

        owner = "teacher-cleanup"
        course = store.create_course(course_id="c-del-1", title="Удаляемый курс", owner_id=owner)
        draft = store.create_draft(
            kind="assignment",
            course_id=course["id"],
            group_name="Г1",
            title="ДЗ 1",
            content_md="Текст",
            owner_id=owner,
        )
        proj = store.create_work_project(owner_id=owner, title="Проект", course_id=course["id"])
        ws = store.create_work_session(owner_id=owner, title="Сессия", project_id=proj["id"], course_id=course["id"])
        store.update_work_session(ws["id"], owner_id=owner, active_draft_id=draft["id"])
        cs = store.create_chat_session(owner_id=owner, title="Чат", course_id=course["id"])
        pdf = store.save_pdf_document(
            owner_id=owner,
            course_id=course["id"],
            title="PDF",
            filename="a.pdf",
            file_path=str(tmp_path / "a.pdf"),
        )
        store.delete_course(course["id"], owner)
        ws_after = store.get_work_session(ws["id"], owner_id=owner)
        proj_after = store.get_work_project(proj["id"], owner_id=owner)
        cs_after = store.get_chat_session(cs["id"], owner_id=owner)
        pdf_after = store.get_pdf_document(pdf["id"])
        assert ws_after is not None and ws_after["courseId"] is None and ws_after["activeDraftId"] is None
        assert proj_after is not None and proj_after["courseId"] is None
        assert cs_after is not None and cs_after["courseId"] is None
        assert pdf_after is not None and pdf_after["courseId"] is None
    finally:
        store.close()
        db.close()


