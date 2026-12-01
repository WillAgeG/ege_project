"""Тесты серверных cron-расписаний и фоновых задач (`tool-schedule` / `tool-jobs` в бэкенде)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
import threading
import time

from fastapi.testclient import TestClient
import pytest

from backend.config import load_settings
from backend.main import create_app
from backend.teacher_agent import (
    TeacherAgentAutomationRunner,
    TeacherAgentConfig,
    TeacherAgentOrchestrator,
    TeacherAgentStore,
    TeacherAgentTools,
    compute_next_cron_utc,
    describe_cron_ru,
    list_mcp_tools,
    parse_cron_expr,
)
from tests.pg_test_utils import get_test_pg_url


def _cfg(tmp_path: Path) -> TeacherAgentConfig:
    return TeacherAgentConfig(
        api_key=None,
        base_url="https://contest.ctai.dev/v1",
        model="ai-sage/GigaChat3-10B-A1.8B",
        timeout_sec=10.0,
        stand_now_iso="2026-12-02T08:00:00+09:00",
        tz_name="Asia/Yakutsk",
        database_url=get_test_pg_url(tmp_path / "ta_auto"),
        data_dir=tmp_path,
        presentations_dir=tmp_path / "presentations",
    )


def _utc(y: int, m: int, d: int, hh: int, mm: int) -> datetime:
    return datetime(y, m, d, hh, mm, tzinfo=timezone.utc)


def test_cron_parser_and_next_run_yakutsk() -> None:
    mins, hours, doms, months, dows, dom_wild, dow_wild = parse_cron_expr("30 8 * * 1-5")
    assert mins == frozenset({30})
    assert hours == frozenset({8})
    assert dows == frozenset({1, 2, 3, 4, 5})
    assert dom_wild is True
    assert dow_wild is False
    assert describe_cron_ru("30 8 * * 1-5") == "По будням в 08:30"
    assert describe_cron_ru("0 9 * * 1") == "По понедельникам в 09:00"
    assert describe_cron_ru("*/15 * * * *") == "Каждые 15 мин"

    # Суббота 2026-12-05 00:00 UTC (= 09:00 Yakutsk UTC+9): ближайший будний 08:30 YKT -> Пн 2026-12-07 08:30 YKT = 2026-12-06T23:30:00Z
    nxt = compute_next_cron_utc("30 8 * * 1-5", tz_name="Asia/Yakutsk", after_utc=_utc(2026, 12, 5, 0, 0))
    assert nxt == "2026-12-06T23:30:00Z"

    # Воскресенье 0 и 7 эквивалентны
    nxt_sun0 = compute_next_cron_utc("0 10 * * 0", tz_name="UTC", after_utc=_utc(2026, 12, 5, 12, 0))
    nxt_sun7 = compute_next_cron_utc("0 10 * * 7", tz_name="UTC", after_utc=_utc(2026, 12, 5, 12, 0))
    assert nxt_sun0 == nxt_sun7 == "2026-12-06T10:00:00Z"

    with pytest.raises(ValueError):
        parse_cron_expr("30 8 * *")
    with pytest.raises(ValueError):
        parse_cron_expr("99 8 * * *")
    with pytest.raises(ValueError):
        parse_cron_expr("0 */0 * * *")


def test_store_automations_owner_isolation_and_stale_recovery(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path)
    store = TeacherAgentStore(cfg.database_url, data_dir=cfg.data_dir)
    try:
        s_a = store.create_scheduled_task(
            "teacher-a",
            title="Утренний дайджест",
            prompt="Сводка дня",
            schedule_kind="cron",
            cron_expr="30 8 * * 1-5",
            next_run_at="2026-12-07T00:00:00Z",
        )
        assert s_a["ownerId"] == "teacher-a"
        assert s_a["cronHuman"] == "По будням в 08:30"

        with pytest.raises(PermissionError):
            store.get_scheduled_task("teacher-b", s_a["id"])
        with pytest.raises(PermissionError):
            store.delete_scheduled_task("teacher-b", s_a["id"])

        j_a = store.create_background_job(
            "teacher-a",
            title="Долгая проверка",
            prompt="Проверить работы",
            kind="manual",
        )
        store.update_background_job(j_a["id"], status="running", progress_label="Работаю…")
        recovered = store.fail_stale_running_jobs("Рестарт тестового сервера")
        assert recovered == 1

        j_after = store.get_background_job("teacher-a", j_a["id"])
        assert j_after is not None and j_after["status"] == "failed"
        assert "Рестарт" in j_after["errorText"]

        with pytest.raises(PermissionError):
            store.get_background_job("teacher-b", j_a["id"])
    finally:
        store.close()


def test_runner_async_job_cancellation_and_due_schedule_tick(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path)
    store = TeacherAgentStore(cfg.database_url, data_dir=cfg.data_dir)
    tools = TeacherAgentTools(store, cfg)
    orch = TeacherAgentOrchestrator(tools, cfg, enable_semantic_router=False)
    runner = TeacherAgentAutomationRunner(store, orch, cfg, max_concurrency=2)

    async def _scenario() -> None:
        runner.start()
        try:
            # 1. Ручной фоновый запуск (локальный фоллбэк) + создание рабочей сессии
            job = await runner.launch_job(
                "demo-teacher",
                title="План по SQL JOIN",
                prompt="Покажи расписание на сегодня",
                force_local=True,
            )
            done = await runner.wait_job(job["id"], timeout=10.0)
            assert done is not None
            assert done["status"] == "completed"
            assert done["sessionId"]
            msgs = store.list_work_messages(done["sessionId"], owner_id="demo-teacher")
            assert len(msgs) >= 2
            assert msgs[0]["role"] == "user"
            assert msgs[-1]["role"] == "assistant"

            # 2. Проверка отмены активной фоновой задачи
            orig_handle = orch.handle_message

            async def _slow_handle(**kwargs):
                await asyncio.sleep(3.0)
                return await orig_handle(**kwargs)

            orch.handle_message = _slow_handle  # type: ignore[method-assign]
            slow_job = await runner.launch_job(
                "demo-teacher",
                title="Медленная задача",
                prompt="Долгая задача",
                force_local=True,
            )
            await asyncio.sleep(0.05)
            cancelled = runner.cancel_job("demo-teacher", slow_job["id"])
            assert cancelled["status"] == "cancelled"
            await asyncio.sleep(0.05)
            orch.handle_message = orig_handle  # type: ignore[method-assign]

            # 3. Срабатывание просроченных cron и once-расписаний через tick_due_schedules
            past_now = _utc(2026, 12, 2, 0, 0)
            cron_s = runner.create_schedule(
                "demo-teacher",
                title="Ежечасный обзор",
                prompt="Покажи расписание на сегодня",
                cron_expr="0 * * * *",
                now_utc=past_now - timedelta(hours=2),
            )
            once_s = runner.create_schedule(
                "demo-teacher",
                title="Одноразовое напоминание",
                prompt="Покажи расписание на сегодня",
                delay_minutes=15,
                now_utc=past_now - timedelta(minutes=30),
            )

            tick1 = await runner.tick_due_schedules(now_utc=past_now, force_local=True)
            assert tick1["triggeredCount"] == 2
            for jid in tick1["jobIds"]:
                await runner.wait_job(jid, timeout=10.0)

            # Повторный тик в ту же минуту НЕ должен дублировать запуски
            tick2 = await runner.tick_due_schedules(now_utc=past_now, force_local=True)
            assert tick2["triggeredCount"] == 0

            cron_after = store.get_scheduled_task("demo-teacher", cron_s["id"])
            once_after = store.get_scheduled_task("demo-teacher", once_s["id"])
            assert cron_after is not None and cron_after["active"] is True
            assert cron_after["runCount"] == 1
            assert cron_after["nextRunAt"] > past_now.strftime("%Y-%m-%dT%H:%M:%SZ")

            assert once_after is not None and once_after["active"] is False
            assert once_after["nextRunAt"] is None
            assert once_after["runCount"] == 1
        finally:
            await runner.stop()

    try:
        asyncio.run(_scenario())
    finally:
        store.close()


def test_mcp_tools_mode_filter_and_threadsafe_dispatch(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path)
    store = TeacherAgentStore(cfg.database_url, data_dir=cfg.data_dir)
    tools = TeacherAgentTools(store, cfg)
    orch = TeacherAgentOrchestrator(tools, cfg, enable_semantic_router=False)
    runner = TeacherAgentAutomationRunner(store, orch, cfg)
    tools.attach_automation_runner(runner)

    try:
        work_names = {t["name"] for t in list_mcp_tools("work")}
        chat_names = {t["name"] for t in list_mcp_tools("chat")}
        assert {
            "create_scheduled_task",
            "list_scheduled_tasks",
            "update_scheduled_task",
            "start_background_job",
            "list_background_jobs",
            "get_background_job",
            "cancel_background_job",
        }.issubset(work_names)
        assert {"list_scheduled_tasks", "list_background_jobs", "get_background_job"}.issubset(chat_names)
        assert "create_scheduled_task" not in chat_names
        assert "start_background_job" not in chat_names

        # Эмулируем вызов MCP из фонового рабочего потока DSH bridge
        results: dict[str, dict] = {}

        def _worker_thread() -> None:
            results["sched"] = tools.dispatch_tool(
                "create_scheduled_task",
                {
                    "title": "Понедельник ДЗ",
                    "prompt": "Собери список долгов",
                    "cron_expr": "0 9 * * 1",
                    "tz_name": "Asia/Yakutsk",
                },
                owner_id="demo-teacher",
                request_id="req-t1",
                trace_id="tr-t1",
            )
            results["job"] = tools.dispatch_tool(
                "start_background_job",
                {
                    "title": "Фоновый аудит",
                    "prompt": "Покажи расписание на сегодня",
                },
                owner_id="demo-teacher",
                request_id="req-t2",
                trace_id="tr-t2",
            )

        th = threading.Thread(target=_worker_thread)
        th.start()
        th.join(timeout=5.0)
        assert results["sched"]["ok"] is True
        assert results["sched"]["automationsChanged"] is True
        assert results["job"]["ok"] is True
        job_id = results["job"]["backgroundJob"]["id"]

        listed = tools.dispatch_tool(
            "list_background_jobs",
            {},
            owner_id="demo-teacher",
            request_id="req-t3",
            trace_id="tr-t3",
        )
        assert listed["ok"] is True
        assert any(j["id"] == job_id for j in listed["jobs"])

        cancelled = tools.dispatch_tool(
            "cancel_background_job",
            {"job_id": job_id},
            owner_id="demo-teacher",
            request_id="req-t4",
            trace_id="tr-t4",
        )
        assert cancelled["ok"] is True
        assert cancelled["backgroundJob"]["status"] == "cancelled"
    finally:
        store.close()


def test_automations_rest_api_crud_run_and_cancel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dsn = get_test_pg_url(tmp_path / "auto_rest")
    monkeypatch.setenv("DATABASE_URL", dsn)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("TEACHER_AGENT_PRESENTATIONS_DIR", str(tmp_path / "presentations"))
    monkeypatch.setenv("DEV_DEMO_MODE", "1")
    monkeypatch.setenv("SCHEDULER_ENABLED", "0")
    monkeypatch.delenv("CONTEST_GIGACHAT_API_KEY", raising=False)

    app = create_app(load_settings())
    with TestClient(app) as client:
        assert client.get("/api/teacher-agent/state").status_code == 401
        assert (
            client.post(
                "/api/auth/register",
                json={"username": "ta_auto_user", "password": "secret123", "displayName": "Преподаватель Авто", "role": "tutor"},
            ).status_code
            == 200
        )

        # 1. Начальное состояние в /state содержит automationsSummary
        st_res = client.get("/api/teacher-agent/state")
        assert st_res.status_code == 200
        st_body = st_res.json()
        assert st_body["ok"] is True
        assert "automationsSummary" in st_body

        # 2. Некорректный cron даёт 400
        bad_res = client.post(
            "/api/teacher-agent/automations/schedules",
            json={"title": "Битый cron", "prompt": "Тест", "cronExpr": "not a cron"},
        )
        assert bad_res.status_code == 400

        # 3. Создание, пауза, возобновление, мгновенный запуск расписания
        cr_res = client.post(
            "/api/teacher-agent/automations/schedules",
            json={
                "title": "Утренняя сводка",
                "prompt": "Покажи расписание на сегодня",
                "cronExpr": "30 8 * * 1-5",
                "tzName": "Asia/Yakutsk",
            },
        )
        assert cr_res.status_code == 200
        sched = cr_res.json()["schedule"]
        assert sched["active"] is True
        assert sched["cronHuman"] == "По будням в 08:30"

        pause_res = client.patch(
            f"/api/teacher-agent/automations/schedules/{sched['id']}",
            json={"action": "pause"},
        )
        assert pause_res.status_code == 200
        assert pause_res.json()["schedule"]["active"] is False

        run_res = client.post(
            f"/api/teacher-agent/automations/schedules/{sched['id']}/run-now",
            json={"forceLocal": True},
        )
        assert run_res.status_code == 200
        run_job_id = run_res.json()["job"]["id"]

        # Ждём быстрого локального завершения задачи
        final_job = None
        for _ in range(30):
            jr = client.get(f"/api/teacher-agent/automations/jobs/{run_job_id}")
            assert jr.status_code == 200
            final_job = jr.json()["job"]
            if final_job["status"] in {"completed", "failed"}:
                break
            time.sleep(0.05)
        assert final_job is not None and final_job["status"] == "completed"
        assert final_job["sessionId"]

        # 4. Запуск и удаление задачи (удаление активной должно вернуть 409)
        orig_handle = app.state.teacher_agent.handle_message

        async def _slow(**kwargs):
            await asyncio.sleep(2.0)
            return await orig_handle(**kwargs)

        app.state.teacher_agent.handle_message = _slow
        j2_res = client.post(
            "/api/teacher-agent/automations/jobs",
            json={"title": "Долгая", "prompt": "Сделай сводку", "forceLocal": True},
        )
        assert j2_res.status_code == 200
        j2_id = j2_res.json()["job"]["id"]

        conflict_del = client.delete(f"/api/teacher-agent/automations/jobs/{j2_id}")
        assert conflict_del.status_code == 409

        cancel_res = client.post(f"/api/teacher-agent/automations/jobs/{j2_id}/cancel")
        assert cancel_res.status_code == 200
        assert cancel_res.json()["job"]["status"] == "cancelled"

        del_job_res = client.delete(f"/api/teacher-agent/automations/jobs/{j2_id}")
        assert del_job_res.status_code == 200

        del_sched_res = client.delete(f"/api/teacher-agent/automations/schedules/{sched['id']}")
        assert del_sched_res.status_code == 200
