"""Тесты PostgreSQL 17 хранилища (`PostgresDatabase`, `create_store`) и Transactional Outbox."""

from pathlib import Path
import uuid

import psycopg
from psycopg.rows import dict_row
import pytest

from backend.config import Settings, load_settings
from databases.common import StorageError, hash_token
from databases.postgres.store import PostgresDatabase, create_store
from tests.pg_test_utils import get_test_pg_url

ENVELOPE_KEYS = {
    "event_id",
    "event_type",
    "occurred_at",
    "user_id",
    "session_id",
    "role",
    "view",
    "payload",
    "schema_version",
}


def test_settings_and_create_store_postgres_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pg_url: str
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr("backend.config._read_local_dotenv", lambda: {})
    s_default = load_settings()
    assert s_default.database_url is None

    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        create_store(Settings(data_dir=tmp_path, database_url=None))

    monkeypatch.setenv("DATABASE_URL", pg_url)
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "env_data"))
    s_env = load_settings()
    assert s_env.database_url == pg_url
    assert s_env.data_dir == tmp_path / "env_data"

    store_pg = create_store(s_env)
    try:
        assert isinstance(store_pg, PostgresDatabase)
        health = store_pg.storage_health()
        assert health["ok"] is True
        assert health["mode"] == "postgres"
        assert health["postgres"] == "ok"
        assert "sqlite" not in health
        assert isinstance(health["outboxPending"], int)
    finally:
        store_pg.close()


def test_postgres_calendar_realtime_and_extended_docs(tmp_path: Path, pg_url: str) -> None:
    db = PostgresDatabase(pg_url, min_size=1, max_size=4)
    try:
        u = db.create_user("pg_tutor_doc", "secret123")
        db.patch_doc(u.id, "tutor-cabinet", {"city": "Якутск", "rate": 1600}, 65536)
        db.patch_doc(u.id, "calendar-sync", {"gcalConnected": True}, 65536)
        docs = db.get_docs(u.id)
        assert docs["tutor-cabinet"] == {"city": "Якутск", "rate": 1600}
        assert docs["calendar-sync"] == {"gcalConnected": True}
        with pytest.raises(StorageError) as exc_info:
            db.patch_doc(u.id, "forbidden-doc", {"x": 1}, 65536)
        assert exc_info.value.code == "invalid_doc"

        cal1 = db.upsert_calendar_sync(
            tutor_slug="pg-tutor-doc-1",
            user_id=u.id,
            tutor_name="Саргылана",
            city="Якутск",
            timezone="UTC+9",
            open_slots={"1": ["16:00", "17:00"]},
            events=[
                {
                    "uid": "ev-pg-doc-1",
                    "studentName": "Айана",
                    "subject": "bio",
                    "dow": 1,
                    "slotDate": "2026-11-16",
                    "hour": "16:00",
                    "priceRub": 1600,
                    "status": "accepted",
                }
            ],
            busy_slots=[
                {
                    "uid": "gcal-1",
                    "dow": 1,
                    "slotDate": "2026-11-16",
                    "hour": "18:00",
                    "summary": "Занято",
                    "sourceTz": "UTC",
                }
            ],
            gcal_connected=True,
        )
        token = cal1["feedToken"]
        assert token
        assert len(cal1["events"]) == 1
        assert len(cal1["busySlots"]) == 1

        cal2 = db.upsert_calendar_sync(tutor_slug="pg-tutor-doc-1", open_slots={"1": ["16:00"]})
        assert cal2["feedToken"] == token
        assert db.get_calendar_by_token(token)["tutorSlug"] == "pg-tutor-doc-1"
        assert db.get_calendar_by_slug("pg-tutor-doc-1")["feedToken"] == token

        e1 = db.record_realtime_event(
            event_id="rt-pg-doc-1",
            channel="tutor",
            event_type="market.bid.created",
            title="Новая заявка",
            tutor_slug="pg-tutor-doc-1",
            payload={"price": 1700},
        )
        e1_dup = db.record_realtime_event(
            event_id="rt-pg-doc-1",
            channel="tutor",
            event_type="market.bid.created",
            title="Новая заявка",
            tutor_slug="pg-tutor-doc-1",
        )
        assert e1_dup["id"] == e1["id"]

        e2 = db.record_realtime_event(
            event_id="rt-pg-doc-2",
            channel="tutor",
            event_type="calendar.synced",
            title="Календарь обновлён",
            tutor_slug="pg-tutor-doc-1",
        )
        e3 = db.record_realtime_event(
            event_id="rt-pg-doc-3",
            channel="student",
            event_type="market.bid.accepted",
            title="Принято",
            tutor_slug="pg-tutor-doc-1",
        )
        assert e2["id"] > e1["id"]
        recent_tutor = db.list_realtime_events(channel="tutor", tutor_slug="pg-tutor-doc-1", limit=10)
        assert [ev["eventId"] for ev in recent_tutor] == ["rt-pg-doc-1", "rt-pg-doc-2"]
        since = db.list_realtime_events(channel="tutor", tutor_slug="pg-tutor-doc-1", since_id=e1["id"])
        assert [ev["eventId"] for ev in since] == ["rt-pg-doc-2"]
        assert e3["channel"] == "student"
    finally:
        db.close()


def test_postgres_users_oauth_docs_and_outbox(tmp_path: Path, pg_url: str) -> None:
    suffix = uuid.uuid4().hex[:10]
    uname_local = f"pg_local_{suffix}"
    uname_oauth = f"pg_oauth_{suffix}"
    slug = f"pg-tutor-{suffix}"
    rt_event_id = f"rt-pg-{suffix}"

    store = create_store(Settings(data_dir=tmp_path, database_url=pg_url))
    assert isinstance(store, PostgresDatabase)
    try:
        health = store.storage_health()
        assert health["ok"] is True
        assert health["mode"] == "postgres"
        assert health["postgres"] == "ok"
        assert isinstance(health["outboxPending"], int)

        u = store.create_user(
            uname_local,
            "secret123",
            email=f"{uname_local}@example.com",
            display_name="PostgreSQL Юзер",
        )
        assert store.authenticate(uname_local, "secret123").id == u.id
        assert store.authenticate(f"{uname_local}@example.com", "secret123").id == u.id
        assert store.authenticate(uname_local, "wrong") is None

        token = store.create_session(u.id, 3600)
        assert store.get_user_by_token(token).username == uname_local

        st = store.create_oauth_state("google", "ver-123", "https://ege.example/cb", role="tutor", next_url="/tutor")
        assert store.consume_oauth_state(st, "google") == ("ver-123", "https://ege.example/cb", "tutor", "/tutor")
        oauth_u = store.upsert_oauth_user(
            "google",
            f"sub-{suffix}",
            email=f"{uname_oauth}@gmail.com",
            email_verified=True,
            display_name="Google Ученик",
        )
        assert oauth_u.id != u.id

        store.patch_doc(u.id, "profile", {"name": "Айана", "targets": {"bio": 85, "chem": 70}}, 65536)
        store.patch_doc(u.id, "profile", {"targets": {"chem": None, "rus": 90}}, 65536)
        store.replace_doc(u.id, "mocks", {"list": [{"id": "m1", "score": 82}]}, 65536)
        store.patch_doc(u.id, "tutor-cabinet", {"city": "Якутск", "tz": "UTC+9"}, 65536)
        assert store.get_docs(u.id)["profile"] == {"name": "Айана", "targets": {"bio": 85, "rus": 90}}

        with pytest.raises(StorageError) as quota_err:
            store.replace_doc(u.id, "plan", {"huge": "a" * 5000}, 512)
        assert quota_err.value.code == "quota_exceeded"

        cal = store.upsert_calendar_sync(
            tutor_slug=slug,
            user_id=u.id,
            tutor_name="Тест Репетитор",
            city="Якутск",
            timezone="UTC+9",
            open_slots={"2": ["15:00", "16:00"]},
            events=[
                {
                    "uid": f"ev-{suffix}",
                    "studentName": "Тимур",
                    "subject": "chem",
                    "dow": 2,
                    "slotDate": "2026-11-17",
                    "hour": "16:00",
                    "priceRub": 1800,
                    "status": "accepted",
                }
            ],
            busy_slots=[
                {
                    "uid": f"gcal-{suffix}",
                    "dow": 2,
                    "slotDate": "2026-11-17",
                    "hour": "17:00",
                    "summary": "GCal Busy",
                    "sourceTz": "UTC",
                }
            ],
            gcal_connected=True,
        )
        rt = store.record_realtime_event(
            event_id=rt_event_id,
            channel="tutor",
            event_type="market.bid.created",
            title="Ставка +100 ₽",
            message="Тимур предложил 1 800 ₽",
            tutor_slug=slug,
            payload={"priceRub": 1800},
        )
        assert rt["eventId"] == rt_event_id

        with psycopg.connect(pg_url, row_factory=dict_row) as pg_conn:
            pg_sess = pg_conn.execute(
                "SELECT user_id FROM oltp.sessions WHERE token_hash = %s",
                (hash_token(token),),
            ).fetchone()
            assert pg_sess is not None and int(pg_sess["user_id"]) == u.id

            pg_docs = pg_conn.execute(
                "SELECT name, data FROM oltp.docs WHERE user_id = %s",
                (u.id,),
            ).fetchall()
            docs_map = {r["name"]: r["data"] for r in pg_docs}
            assert docs_map["profile"] == {"name": "Айана", "targets": {"bio": 85, "rus": 90}}
            assert docs_map["mocks"] == {"list": [{"id": "m1", "score": 82}]}
            assert docs_map["tutor-cabinet"] == {"city": "Якутск", "tz": "UTC+9"}

            pg_cal = pg_conn.execute(
                "SELECT feed_token, user_id, gcal_connected FROM oltp.calendar_sync_tokens WHERE tutor_slug = %s",
                (slug,),
            ).fetchone()
            assert pg_cal is not None
            assert pg_cal["feed_token"] == cal["feedToken"]
            assert int(pg_cal["user_id"]) == u.id
            assert pg_cal["gcal_connected"] is True

            outbox_user = pg_conn.execute(
                "SELECT topic, payload FROM outbox.kafka_outbox WHERE partition_key = %s ORDER BY id ASC",
                (str(u.id),),
            ).fetchall()
            topics_user = [r["topic"] for r in outbox_user]
            assert "vektor.user.clickstream.v1" in topics_user
            assert "vektor.study.attempts.v1" in topics_user
            assert "vektor.market.bids.v1" in topics_user
            for row in outbox_user:
                env = row["payload"]
                assert ENVELOPE_KEYS.issubset(set(env.keys()))
                assert env["schema_version"] == "1.0.0"

            outbox_cal = pg_conn.execute(
                "SELECT topic, payload FROM outbox.kafka_outbox WHERE partition_key = %s ORDER BY id ASC",
                (slug,),
            ).fetchall()
            assert len(outbox_cal) >= 2
            assert all(r["topic"] == "vektor.market.bids.v1" for r in outbox_cal)
            assert any(r["payload"]["event_type"] == "calendar.synced" for r in outbox_cal)
            assert any(r["payload"]["event_type"] == "market.bid.created" for r in outbox_cal)

        store.delete_session(token)
        assert store.get_user_by_token(token) is None
    finally:
        store.close()
