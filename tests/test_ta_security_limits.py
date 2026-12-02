"""Тесты rate-limit, лимита параллельных SSE-стримов и тарифной/квотной защиты dsh-worker/run."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest

from backend.config import Settings
from backend.main import create_app
from backend.teacher_agent.dsh_worker import DshSandboxWorker, DshWorkerConfig
from tests.pg_test_utils import get_test_pg_url


def _make_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("TEACHER_AGENT_DATABASE_URL", raising=False)
    monkeypatch.delenv("DSH_WORKER_ENABLED", raising=False)
    monkeypatch.setenv("CONTEST_GIGACHAT_API_KEY", "k-test")
    settings = Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / "sec_app"),
        env="development",
        dev_demo_mode=False,
    )
    return create_app(settings)


def _register_and_auth(client: TestClient, username: str) -> str:
    r = client.post(
        "/api/auth/register",
        json={"username": username, "password": "secret123", "displayName": username, "role": "tutor"},
    )
    assert r.status_code == 200, r.text
    return f"user-{int(r.json()['user']['id'])}"


def test_dsh_worker_run_enforces_subscription_quota_rate_limit_and_logs_usage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TA_ENFORCE_SUBSCRIPTION", "1")
    monkeypatch.setenv("TA_DSH_RATE_LIMIT", "10")
    monkeypatch.setenv("TA_DSH_RATE_WINDOW_SEC", "60")
    app = _make_app(tmp_path, monkeypatch)

    def fake_runner(**kwargs: Any) -> dict[str, Any]:
        return {
            "ok": True,
            "finishReason": "completed",
            "finalResponse": "OK from sandbox",
            "eventsCount": 2,
            "durationMs": 45,
            "error": "",
            "usage": {"inputTokens": 200_000, "outputTokens": 300_000, "totalTokens": 500_000},
            "costUsd": 1.10,
            "costRub": 103.46,
        }

    with TestClient(app) as client:
        owner_id = _register_and_auth(client, "sec_dsh_user")
        app.state.dsh_worker = DshSandboxWorker(
            DshWorkerConfig(
                enabled=True,
                root_dir=tmp_path / "dsh_worker",
                profile="sdk",
                provider="vektor-openai",
                model="deepseek-v4-pro",
                base_url="http://127.0.0.1:9/v1",
                api_key="test-key",
            ),
            runner_fn=fake_runner,
        )

        # 1. На тарифе Free /dsh-worker/run запрещён (402)
        r_free = client.post("/api/teacher-agent/dsh-worker/run", json={"prompt": "2+2"})
        assert r_free.status_code == 402
        assert r_free.json()["detail"]["code"] == "subscription_required"

        # 2. Переключаем на Start (лимит 5ч = 80 ₽): 1-й запуск проходит и списывает 90 ₽ в ta_usage_logs,
        # 2-й запуск сразу упирается в квоту (429 quota_exceeded)
        store = app.state.teacher_agent_store
        store.set_subscription(owner_id, "start")

        r_ok = client.post("/api/teacher-agent/dsh-worker/run", json={"prompt": "print(1)", "sessionId": "dsh-sec-1"})
        assert r_ok.status_code == 200, r_ok.text
        assert r_ok.json()["ok"] is True

        with store.connection() as conn:
            row = conn.execute(
                "SELECT total_tokens, cost_rub FROM ta_usage_logs WHERE owner_id = %s ORDER BY created_at DESC LIMIT 1",
                (owner_id,),
            ).fetchone()
        assert row is not None and int(row["total_tokens"]) == 500_000
        assert float(row["cost_rub"]) >= 80.0

        r_quota = client.post("/api/teacher-agent/dsh-worker/run", json={"prompt": "print(2)"})
        assert r_quota.status_code == 429
        assert r_quota.json()["detail"]["code"] == "quota_exceeded"

        # 3. Проверяем sliding-window rate-limit по TA_DSH_RATE_LIMIT
        monkeypatch.setenv("TA_DSH_RATE_LIMIT", "2")
        owner_rl = _register_and_auth(client, "sec_dsh_rl")
        store.set_subscription(owner_rl, "ultra")
        assert client.post("/api/teacher-agent/dsh-worker/run", json={"prompt": "a"}).status_code == 200
        assert client.post("/api/teacher-agent/dsh-worker/run", json={"prompt": "b"}).status_code == 200
        r_rl = client.post("/api/teacher-agent/dsh-worker/run", json={"prompt": "c"})
        assert r_rl.status_code == 429
        assert r_rl.json()["detail"]["code"] == "rate_limited"


def test_ta_chat_and_stream_rate_limit_on_free_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TA_CHAT_RATE_LIMIT", "3")
    monkeypatch.setenv("TA_CHAT_RATE_WINDOW_SEC", "60")
    app = _make_app(tmp_path, monkeypatch)

    with TestClient(app) as client:
        _register_and_auth(client, "sec_chat_spammer")

        r1 = client.post("/api/teacher-agent/chat", json={"message": "Привет 1", "forceLocal": True})
        assert r1.status_code == 200
        r2 = client.post(
            "/api/teacher-agent/chat-sessions/new/messages",
            json={"message": "Привет 2", "forceLocal": True},
        )
        assert r2.status_code == 200
        r3 = client.post(
            "/api/teacher-agent/chat-sessions/new/messages/stream",
            json={"message": "Привет 3", "forceLocal": True},
        )
        assert r3.status_code == 200

        # 4-й запрос (даже на бесплатной модели / стриме) режется с 429 rate_limited
        r4 = client.post(
            "/api/teacher-agent/chat-sessions/new/messages/stream",
            json={"message": "Спам 4", "forceLocal": True},
        )
        assert r4.status_code == 429
        assert r4.json()["detail"]["code"] == "rate_limited"

        # Другой пользователь не затронут лимитом первого
        _register_and_auth(client, "sec_chat_other")
        r_other = client.post("/api/teacher-agent/chat", json={"message": "Привет", "forceLocal": True})
        assert r_other.status_code == 200


def test_ta_concurrent_sse_stream_limit_and_slot_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TA_MAX_CONCURRENT_STREAMS", "1")
    monkeypatch.setenv("TA_CHAT_RATE_LIMIT", "20")
    app = _make_app(tmp_path, monkeypatch)

    with TestClient(app) as client:
        owner_id = _register_and_auth(client, "sec_inflight_user")
        from backend.api.ta_common import TaInflightLimiter

        inflight = TaInflightLimiter()
        app.state.ta_inflight_limiter = inflight
        inflight.acquire(owner_id, bucket="chat", max_concurrent=1)

        # Пока 1 активный стрим уже идёт, параллельный stream-запрос сразу получает 429
        r_chat_busy = client.post(
            "/api/teacher-agent/chat-sessions/new/messages/stream",
            json={"message": "Параллельный стрим 1", "forceLocal": True},
        )
        assert r_chat_busy.status_code == 429
        assert r_chat_busy.json()["detail"]["code"] == "too_many_concurrent_requests"

        r_work_busy = client.post(
            "/api/teacher-agent/work-sessions/new/messages/stream",
            json={"message": "Параллельный стрим 2", "forceLocal": True},
        )
        assert r_work_busy.status_code == 429
        assert r_work_busy.json()["detail"]["code"] == "too_many_concurrent_requests"
        # Отклонённые запросы не должны создавать мусорные сессии в БД
        assert client.get("/api/teacher-agent/chat-sessions").json()["sessions"] == []

        # После освобождения слота новый стрим проходит, а слот автоматически очищается
        inflight.release(owner_id, bucket="chat")
        r_ok = client.post(
            "/api/teacher-agent/chat-sessions/new/messages/stream",
            json={"message": "Нормальный стрим", "forceLocal": True},
        )
        assert r_ok.status_code == 200
        assert inflight._active == {}

        # Даже при ошибке внутри handle_message слот SSE гарантированно освобождается
        orig_handle = app.state.teacher_agent.handle_message

        async def broken_handle(**kwargs: Any) -> dict[str, Any]:
            raise RuntimeError("boom inside stream")

        app.state.teacher_agent.handle_message = broken_handle
        r_err = client.post(
            "/api/teacher-agent/chat-sessions/new/messages/stream",
            json={"message": "Сбойный стрим"},
        )
        assert r_err.status_code == 200
        assert "event: error" in r_err.text
        assert inflight._active == {}

        app.state.teacher_agent.handle_message = orig_handle
        r_after_err = client.post(
            "/api/teacher-agent/chat-sessions/new/messages/stream",
            json={"message": "После ошибки", "forceLocal": True},
        )
        assert r_after_err.status_code == 200
        assert inflight._active == {}


def test_csrf_middleware_protects_admin_session_cookie_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        client.cookies.set("pvm_admin_session", "fake-admin-cookie-value")
        r_bad_origin = client.post(
            "/api/admin/auth/logout",
            headers={"Origin": "https://evil.example"},
        )
        assert r_bad_origin.status_code == 403
        assert r_bad_origin.json()["detail"]["code"] == "csrf_origin_forbidden"

        r_cross_site = client.post(
            "/api/admin/auth/logout",
            headers={"Sec-Fetch-Site": "cross-site"},
        )
        assert r_cross_site.status_code == 403
        assert r_cross_site.json()["detail"]["code"] == "csrf_origin_forbidden"

        r_ok = client.post(
            "/api/admin/auth/logout",
            headers={"Origin": "http://testserver", "Sec-Fetch-Site": "same-origin"},
        )
        assert r_ok.status_code == 200
