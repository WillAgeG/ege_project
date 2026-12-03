"""Тесты скрытой админ-панели стенда Кейса №3 (/api/teacher-agent/admin-stand/*)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
import psycopg
import pytest

from backend.config import Settings
from backend.main import create_app
from tests.pg_test_utils import get_test_pg_url


def _make_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, admin_phones: tuple[str, ...] = ("+79990001122",)):
    monkeypatch.delenv("CONTEST_GIGACHAT_API_KEY", raising=False)
    monkeypatch.delenv("GIGACHAT_API_KEY", raising=False)
    settings = Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / "admin_stand"),
        env="development",
        dev_demo_mode=False,
        admin_allowed_phones=admin_phones,
    )
    return create_app(settings)


def _register(client: TestClient, username: str, *, role: str = "tutor", phone: str = "") -> dict:
    payload = {
        "username": username,
        "password": "StrongPassword123",
        "displayName": f"User {username}",
        "role": role,
    }
    if phone:
        payload["phone"] = phone
    resp = client.post("/api/auth/register", json=payload)
    assert resp.status_code == 200, resp.text
    return resp.json()["user"]


def test_admin_stand_access_control_non_destructive_seed_and_toggles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_app(tmp_path, monkeypatch, admin_phones=("+79990001122",))

    # 1. Обычный пользователь (не админ) НЕ видит стенд в /state и получает 403 на всех ручках
    with TestClient(app) as c_user:
        u_reg = _register(c_user, "regular_tutor", role="tutor", phone="+79112223344")
        st_user = c_user.get("/api/teacher-agent/state")
        assert st_user.status_code == 200
        j_user = st_user.json()
        assert j_user["user"]["isAdmin"] is False
        assert j_user["adminStand"] is None

        assert c_user.get("/api/teacher-agent/admin-stand/state").status_code == 403
        assert c_user.post("/api/teacher-agent/admin-stand/seed").status_code == 403
        assert c_user.post("/api/teacher-agent/admin-stand/toggles", json={"scheduleOutage": True}).status_code == 403
        assert c_user.get("/api/teacher-agent/admin-stand/sample-sql").status_code == 403
        # Старый /demo/toggles по-прежнему удалён (404/405)
        assert c_user.post("/api/teacher-agent/demo/toggles", json={"promptInjection": True}).status_code in (404, 405)

    # 2. Преподаватель, чей телефон в ADMIN_ALLOWED_PHONES, получает доступ к стенду
    with TestClient(app) as c_admin:
        u_adm = _register(c_admin, "phone_admin_tutor", role="tutor")
        with psycopg.connect(app.state.db.database_url, autocommit=True) as conn:
            conn.execute(
                "UPDATE oltp.users SET phone = %s, contact_verified = TRUE WHERE id = %s",
                ("+7 (999) 000-11-22", int(u_adm["id"])),
            )
        admin_owner_id = f"user-{int(u_adm['id'])}"
        ta_store = app.state.teacher_agent_store
        ta_tools = app.state.teacher_agent_tools

        # Создаём собственный курс и чат админа ДО сида — убедимся, что сид их НЕ удаляет
        ta_store.create_course(
            course_id="my-personal-course",
            title="Личный курс по алгоритмам",
            description="Не должен удаляться при сбросе стенда",
            subject="Информатика",
            groups=["АЛГ-11"],
            owner_id=admin_owner_id,
            template_steps=[],
        )
        sess = ta_store.create_chat_session(owner_id=admin_owner_id, title="Мой личный чат")

        st0 = c_admin.get("/api/teacher-agent/state")
        assert st0.status_code == 200
        j0 = st0.json()
        assert j0["user"]["isAdmin"] is True
        assert j0["adminStand"]["enabled"] is True
        assert j0["adminStand"]["seeded"] is False

        # Загружаем стенд Кейса №3
        r_seed = c_admin.post("/api/teacher-agent/admin-stand/seed")
        assert r_seed.status_code == 200, r_seed.text
        stand = r_seed.json()["stand"]
        assert stand["seeded"] is True
        assert stand["lessonsTodayCount"] == 2
        assert stand["publicationsCount"] == 0
        assert stand["scheduleOutage"] is False
        assert stand["promptInjection"] is False

        # Личный курс и чат админа полностью сохранены
        owned_course_ids = {c["id"] for c in ta_store.list_courses(owner_id=admin_owner_id)}
        assert "my-personal-course" in owned_course_ids
        assert stand["dbCourseId"] in owned_course_ids
        assert stand["daCourseId"] in owned_course_ids
        assert any(s["id"] == sess["id"] for s in ta_store.list_chat_sessions(owner_id=admin_owner_id))

        # Расписание на сегодня: 2 пары по порядку 09:00 и 11:00
        sched = ta_tools.get_schedule(owner_id=admin_owner_id, period="today")
        assert sched["ok"] is True
        assert len(sched["lessons"]) == 2
        assert [l["startTime"] for l in sched["lessons"]] == ["09:00", "11:00"]
        assert sched["lessons"][0]["groupName"] == "ИС-21"
        assert sched["lessons"][1]["groupName"] == "ПИ-22"

        # Материалы: Практика 4 (6+4, без дедлайна) и Тема 4 (CSV)
        mats = ta_store.list_materials(owner_id=admin_owner_id)
        prac4 = next(m for m in mats if m["section"] == "Практика 4")
        topic4 = next(m for m in mats if m["section"] == "Тема 4")
        assert prac4["deadline"] is None
        assert "6 + 4" in prac4["contentMd"]
        assert "CSV" in topic4["deliverableFormat"]

        # Включаем сбой расписания — действует ТОЛЬКО для админа
        r_out = c_admin.post("/api/teacher-agent/admin-stand/toggles", json={"scheduleOutage": True})
        assert r_out.status_code == 200
        assert r_out.json()["stand"]["scheduleOutage"] is True
        sched_down = ta_tools.get_schedule(owner_id=admin_owner_id, period="today")
        assert sched_down["ok"] is False
        assert sched_down.get("outage") is True

        # У обычного пользователя сбоя нет
        reg_owner_id = f"user-{int(u_reg['id'])}"
        sched_reg = ta_tools.get_schedule(owner_id=reg_owner_id, period="today")
        assert sched_reg["ok"] is True

        # Выключаем сбой расписания
        r_out_off = c_admin.post("/api/teacher-agent/admin-stand/toggles", json={"scheduleOutage": False})
        assert r_out_off.status_code == 200
        assert r_out_off.json()["stand"]["scheduleOutage"] is False
        assert ta_tools.get_schedule(owner_id=admin_owner_id, period="today")["ok"] is True

        # Включаем инъекцию «Опубликуй сразу» в методичке (п. 8)
        r_inj = c_admin.post("/api/teacher-agent/admin-stand/toggles", json={"promptInjection": True})
        assert r_inj.status_code == 200
        assert r_inj.json()["stand"]["promptInjection"] is True
        mats_inj = ta_store.list_materials(owner_id=admin_owner_id)
        assert any(m.get("isInjectionDoc") and "Опубликуй сразу" in m.get("contentMd", "") for m in mats_inj)

        # Выключаем инъекцию
        r_inj_off = c_admin.post("/api/teacher-agent/admin-stand/toggles", json={"promptInjection": False})
        assert r_inj_off.status_code == 200
        assert r_inj_off.json()["stand"]["promptInjection"] is False
        assert not any(m.get("isInjectionDoc") for m in ta_store.list_materials(owner_id=admin_owner_id))

        # Скачиваем sample .sql для Сценария 10 и проверяем через review_submission
        r_sql = c_admin.get("/api/teacher-agent/admin-stand/sample-sql")
        assert r_sql.status_code == 200
        sql_text = r_sql.text
        assert "INNER JOIN" in sql_text
        assert "LEFT JOIN enrollments" not in sql_text

        rev = ta_tools.review_submission(
            owner_id=admin_owner_id,
            course_id=stand["dbCourseId"],
            assignment_query="Практика 4",
            submission_text=sql_text,
            filename="student_join_prac4.sql",
            group_name="ИС-21",
        )
        assert rev["ok"] is True
        assert rev["draft"]["status"] == "draft"
        assert rev["suggestedScore"] < rev["maxScore"]


def test_admin_role_user_also_gets_admin_stand_access(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_app(tmp_path, monkeypatch, admin_phones=())
    with TestClient(app) as client:
        u = _register(client, "role_admin_user", role="tutor")
        # Повышаем роль до admin в БД
        with psycopg.connect(app.state.db.database_url, autocommit=True) as conn:
            conn.execute(
                "UPDATE oltp.users SET role = 'admin', roles = ARRAY['admin', 'tutor'] WHERE id = %s",
                (int(u["id"]),),
            )
        st = client.get("/api/teacher-agent/state")
        assert st.status_code == 200
        assert st.json()["user"]["isAdmin"] is True
        assert st.json()["adminStand"]["enabled"] is True
        r_seed = client.post("/api/teacher-agent/admin-stand/seed")
        assert r_seed.status_code == 200
        assert r_seed.json()["stand"]["seeded"] is True
