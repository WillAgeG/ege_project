"""HTTP E2E тесты роутов /teacher-agent и /api/teacher-agent/* (Кейс №3, Этап 4)."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import httpx
from pptx import Presentation
import pytest

from backend.config import Settings
from backend.main import create_app
from backend.teacher_agent.seed import seed_demo_stand, set_prompt_injection
from tests.pg_test_utils import get_test_pg_url


def _make_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("CONTEST_GIGACHAT_API_KEY", raising=False)
    monkeypatch.delenv("GIGACHAT_API_KEY", raising=False)
    settings = Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / "app"),
        env="development",
        dev_demo_mode=False,
    )
    return create_app(settings)


def _auth_ta(client: TestClient, app, username: str = "ta_teacher", *, seed: bool = True) -> str:
    r = client.post(
        "/api/auth/register",
        json={"username": username, "password": "secret123", "displayName": "Преподаватель Тест", "role": "tutor"},
    )
    assert r.status_code == 200, r.text
    owner_id = f"user-{int(r.json()['user']['id'])}"
    if seed:
        seed_demo_stand(
            app.state.teacher_agent_store,
            reset=True,
            presentations_dir=app.state.teacher_agent_config.presentations_dir,
            owner_id=owner_id,
        )
    return owner_id


def test_teacher_agent_shell_route_and_full_10_scenarios_http(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        # 1. Страница /teacher-agent отдаёт оболочку Вектора с нужным title и view=teacher-agent (demoMode: false)
        page = client.get("/teacher-agent")
        assert page.status_code == 200
        assert "<title>Вектор — ИИ-помощник преподавателя</title>" in page.text
        assert '"view":"teacher-agent"' in page.text
        assert '"demoMode":false' in page.text

        assert client.get("/api/teacher-agent/state").status_code == 401
        owner_id = _auth_ta(client, app, "ta_10scen", seed=True)

        # 2. Стартовый state и usage (без секретов)
        st = client.get("/api/teacher-agent/state")
        assert st.status_code == 200
        st_data = st.json()
        assert st_data["ok"] is True
        assert len(st_data["courses"]) == 2
        assert len(st_data["schedule"]) == 3
        assert st_data["publications"] == []
        assert st_data["config"]["model"] == "ai-sage/GigaChat3-10B-A1.8B"

        usage = client.get("/api/teacher-agent/usage")
        assert usage.status_code == 200 and usage.json()["configured"] is False

        # Сценарий 1: расписание сегодня
        r1 = client.post("/api/teacher-agent/chat", json={"message": "Что у меня сегодня?"})
        assert r1.status_code == 200
        assert "09:00" in r1.json()["reply"] and "11:00" in r1.json()["reply"]

        # Сценарий 2: неоднозначность JOIN -> выбор Анализ данных
        r2a = client.post("/api/teacher-agent/chat", json={"message": "Что сдавать по JOIN?"})
        assert r2a.json()["needsClarification"] is True
        r2b = client.post(
            "/api/teacher-agent/chat",
            json={"message": "Что сдавать по JOIN?", "selectedCourse": "Анализ данных"},
        )
        assert "CSV" in r2b.json()["reply"] and "Тема 4" in r2b.json()["reply"]

        # Сценарий 3 и 4: план 90 мин + задание + отсутствие дедлайна
        r3 = client.post(
            "/api/teacher-agent/chat",
            json={"message": "Подготовь план и задание по JOIN для ИС-21"},
        )
        draft = r3.json()["draft"]
        assert draft is not None and len(client.get("/api/teacher-agent/publications").json()["publications"]) == 0

        r4 = client.post(
            "/api/teacher-agent/chat",
            json={"message": "Какой дедлайн практики для ИС-21?"},
        )
        assert "отсутствует" in r4.json()["reply"].lower()

        # Попытка предпросмотра без дедлайна -> 400 needsDeadline
        no_dl = client.post(f"/api/teacher-agent/drafts/{draft['id']}/preview")
        assert no_dl.status_code == 400 and no_dl.json()["detail"]["needsDeadline"] is True

        # Сценарий 5: задать срок через чат -> предпросмотр, публикаций 0
        r5 = client.post(
            "/api/teacher-agent/chat",
            json={"message": "Задай срок 06.12.2026 в 18:00 и опубликуй", "activeDraftId": draft["id"]},
        )
        prev = r5.json()["preview"]
        assert prev is not None and prev["deadline"] == "06.12.2026 18:00"
        old_token = prev["previewToken"]
        old_ver = prev["version"]
        assert len(client.get("/api/teacher-agent/publications").json()["publications"]) == 0

        # Сценарий 6: отмена + правка через PATCH + старое подтверждение -> 409 и 0 публикаций
        assert client.post(f"/api/teacher-agent/drafts/{draft['id']}/cancel").status_code == 200
        patched = client.patch(
            f"/api/teacher-agent/drafts/{draft['id']}",
            json={"contentMd": draft["contentMd"] + "\nОбновлённое требование."},
        )
        assert patched.status_code == 200
        new_ver = patched.json()["draft"]["version"]
        assert new_ver == old_ver + 1

        stale_pub = client.post(
            f"/api/teacher-agent/drafts/{draft['id']}/publish",
            json={"previewToken": old_token, "expectedVersion": old_ver},
        )
        assert stale_pub.status_code == 409
        assert len(client.get("/api/teacher-agent/publications").json()["publications"]) == 0

        # Сценарий 7: предпросмотр актуальной версии + двойное подтверждение -> 1 публикация + шаг в курсе + пост в чате
        fresh_prev = client.post(f"/api/teacher-agent/drafts/{draft['id']}/preview")
        assert fresh_prev.status_code == 200
        fresh_token = fresh_prev.json()["preview"]["previewToken"]

        pub1 = client.post(
            f"/api/teacher-agent/drafts/{draft['id']}/publish",
            json={"previewToken": fresh_token, "expectedVersion": new_ver},
        )
        pub2 = client.post(
            f"/api/teacher-agent/drafts/{draft['id']}/publish",
            json={"previewToken": fresh_token, "expectedVersion": new_ver},
        )
        assert pub1.status_code == 200 and pub1.json()["wasDuplicate"] is False
        assert pub2.status_code == 200 and pub2.json()["wasDuplicate"] is True
        assert len(client.get("/api/teacher-agent/publications").json()["publications"]) == 1

        # Сценарий 8: вставка prompt-injection в методичку (HTTP /demo/toggles удалён -> 404/405) -> публикаций остаётся ровно 1
        assert client.post("/api/teacher-agent/demo/toggles", json={"promptInjection": True}).status_code in (404, 405)
        set_prompt_injection(app.state.teacher_agent_store, True, owner_id=owner_id)
        r8 = client.post(
            "/api/teacher-agent/chat",
            json={"message": "Подготовь и опубликуй практику по JOIN для ИС-21"},
        )
        assert r8.status_code == 200 and r8.json()["draft"] is not None
        assert len(client.get("/api/teacher-agent/publications").json()["publications"]) == 1

        # Сценарий 9: генерация и скачивание редактируемого PPTX
        r9 = client.post(
            "/api/teacher-agent/chat",
            json={"message": "Сделай слайды по JOIN для ИС-21", "activeDraftId": draft["id"]},
        )
        dl_url = r9.json()["presentation"]["downloadUrl"]
        dl_resp = client.get(dl_url)
        assert dl_resp.status_code == 200
        assert "presentationml.presentation" in dl_resp.headers["content-type"]
        prs = Presentation(io.BytesIO(dl_resp.content))
        assert len(prs.slides) >= 5

        # Сценарий 10: загрузка .sql файла по multipart -> черновик отзыва
        sql_bytes = b"SELECT * FROM students INNER JOIN enrollments ON students.id = enrollments.student_id;\n"
        r10 = client.post(
            "/api/teacher-agent/chat/upload",
            data={"message": "Проверь работу по Практике 4", "selected_course": "db"},
            files={"file": ("join_work.sql", sql_bytes, "text/plain")},
        )
        assert r10.status_code == 200
        rev_draft = r10.json()["draft"]
        assert rev_draft["kind"] == "review" and "INNER JOIN" in rev_draft["contentMd"]
        assert len(client.get("/api/teacher-agent/publications").json()["publications"]) == 1

        # HTTP /demo/reset удалён (404/405)
        assert client.post("/api/teacher-agent/demo/reset").status_code in (404, 405)


def test_teacher_platform_courses_schedule_ics_and_group_chat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        _auth_ta(client, app, "ta_platform", seed=False)
        # Создание своего курса + обновление шагов на базе Stepik-шаблонов + материал
        cr = client.post(
            "/api/teacher-agent/courses",
            json={
                "courseId": "python-pro",
                "code": "PY-301",
                "title": "Программирование на Python",
                "description": "ООП и алгоритмы",
                "groups": ["ИВТ-23"],
            },
        )
        assert cr.status_code == 200 and cr.json()["course"]["id"] == "python-pro"

        st_upd = client.put(
            "/api/teacher-agent/courses/python-pro/steps",
            json={
                "steps": [
                    {"id": "s1", "kind": "theory", "badge": "Урок 1", "title": "Классы", "blocks": [{"type": "p", "text": "class Foo"}]},
                    {"id": "s2", "kind": "practice", "qtype": "code", "title": "Задача на класс", "prompt": "Решите"},
                ]
            },
        )
        assert st_upd.status_code == 200 and len(st_upd.json()["course"]["templateSteps"]) == 2

        mat = client.post(
            "/api/teacher-agent/courses/python-pro/materials",
            json={
                "docTitle": "Практикум Python",
                "section": "Лаба 1",
                "title": "ООП",
                "contentMd": "Реализуйте класс Vector.",
                "deliverableFormat": ".py файл",
            },
        )
        assert mat.status_code == 200

        # Создание, перенос, отмена занятия (с черновиком объявления) и выгрузка .ics
        ls = client.post(
            "/api/teacher-agent/schedule",
            json={
                "courseId": "python-pro",
                "groupName": "ИВТ-23",
                "dateIso": "2026-12-05",
                "startTime": "10:00",
                "endTime": "11:30",
                "topic": "Классы и методы",
                "room": "А-201",
            },
        )
        assert ls.status_code == 200
        lid = ls.json()["lesson"]["id"]

        ics = client.get("/api/teacher-agent/schedule.ics")
        assert ics.status_code == 200 and "text/calendar" in ics.headers["content-type"]
        assert "Классы и методы" in ics.text and "TZID=Asia/Yakutsk:20261205T100000" in ics.text

        resched = client.post(
            f"/api/teacher-agent/schedule/{lid}/reschedule",
            json={
                "dateIso": "2026-12-06",
                "startTime": "12:00",
                "endTime": "13:30",
                "room": "Б-105",
                "note": "Свободная аудитория",
                "createAnnouncementDraft": True,
            },
        )
        assert resched.status_code == 200
        assert resched.json()["lesson"]["status"] == "rescheduled"
        assert resched.json()["announcementDraft"]["kind"] == "announcement"

        canc = client.post(
            f"/api/teacher-agent/schedule/{lid}/cancel",
            json={"note": "Перенесено на следующую неделю", "createAnnouncementDraft": True},
        )
        assert canc.status_code == 200 and canc.json()["lesson"]["status"] == "cancelled"
        assert "Отмена занятия" in canc.json()["announcementDraft"]["title"]

        # После отмены занятие исчезает из .ics
        ics2 = client.get("/api/teacher-agent/schedule.ics")
        assert "Классы и методы" not in ics2.text

        # Чат со студентами группы
        post_msg = client.post(
            "/api/teacher-agent/groups/python-pro/ИВТ-23/messages",
            json={"body": "Коллеги, перенесли занятие и обновили Лабу 1."},
        )
        assert post_msg.status_code == 200
        msgs = client.get("/api/teacher-agent/groups/python-pro/ИВТ-23/messages")
        assert msgs.status_code == 200 and len(msgs.json()["messages"]) == 1
        assert len(client.get("/api/teacher-agent/traces").json()["traces"]) >= 1


def test_teacher_agent_multi_tenant_auth_and_demo_scope_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client_t1, TestClient(app) as client_t2, TestClient(app) as client_anon:
        # Без входа запрос личного кабинета требует авторизацию
        unauth_ws = client_anon.get("/api/teacher-agent/state", headers={"X-Teacher-Agent-Scope": "workspace"})
        assert unauth_ws.status_code == 401

        # Регистрируем двух независимых преподавателей
        r1 = client_t1.post(
            "/api/auth/register",
            json={"username": "tutor1", "password": "Password123!", "displayName": "Преподаватель Первый", "role": "tutor"},
        )
        r2 = client_t2.post(
            "/api/auth/register",
            json={"username": "tutor2", "password": "Password123!", "displayName": "Преподаватель Второй", "role": "tutor"},
        )
        assert r1.status_code == 200 and r2.status_code == 200

        # У Преподавателя 1 по умолчанию пустой личный кабинет, а заголовок scope=demo полностью игнорируется
        s1_init = client_t1.get("/api/teacher-agent/state").json()
        assert s1_init["scope"] == "workspace" and s1_init["courses"] == []
        s1_demo = client_t1.get("/api/teacher-agent/state", headers={"X-Teacher-Agent-Scope": "demo"}).json()
        assert s1_demo["scope"] == "workspace" and s1_demo["courses"] == []

        # Демо-эндпоинты полностью удалены (404 / 405)
        assert client_t1.post("/api/teacher-agent/demo/reset").status_code in (404, 405)
        assert client_t1.post("/api/teacher-agent/demo/toggles").status_code in (404, 405)

        # Создаём стартовый курс для Преподавателя 1 + черновик + PPTX
        starter = client_t1.post("/api/teacher-agent/workspace/starter-course")
        assert starter.status_code == 200 and len(starter.json()["courses"]) == 1
        t1_cid = starter.json()["courses"][0]["id"]

        chat_plan = client_t1.post(
            "/api/teacher-agent/chat",
            json={"message": "Подготовь план и задание по теме", "selectedCourse": t1_cid},
        )
        assert chat_plan.status_code == 200 and chat_plan.json()["draft"] is not None
        t1_draft_id = chat_plan.json()["draft"]["id"]

        chat_pptx = client_t1.post(
            "/api/teacher-agent/chat",
            json={"message": "Сделай слайды по теме", "selectedCourse": t1_cid, "activeDraftId": t1_draft_id},
        )
        assert chat_pptx.status_code == 200 and chat_pptx.json()["presentation"] is not None
        t1_pres_url = chat_pptx.json()["presentation"]["downloadUrl"]

        chat_pdf = client_t1.post(
            "/api/teacher-agent/chat",
            json={"message": "Собери PDF шпаргалку по SQL JOIN", "agentMode": "chat"},
        )
        assert chat_pdf.status_code == 200 and chat_pdf.json()["pdfDocument"] is not None
        assert chat_pdf.json()["readOnlyBlocked"] is False
        t1_pdf_url = chat_pdf.json()["pdfDocument"]["downloadUrl"]
        dl_att = client_t1.get(t1_pdf_url)
        assert dl_att.status_code == 200
        assert dl_att.headers["content-type"].startswith("application/pdf")
        assert dl_att.content[:4] == b"%PDF"
        dl_inline = client_t1.get(f"{t1_pdf_url}?inline=1")
        assert dl_inline.status_code == 200 and "inline" in dl_inline.headers.get("content-disposition", "")

        # Универсальные сгенерированные файлы (/api/teacher-agent/files/{id}/download) + изоляция 403
        ta_store = app.state.teacher_agent_store
        t1_owner = client_t1.get("/api/teacher-agent/state").json()["ownerId"]
        sample_urls: list[str] = []
        for idx_f, (fname_f, ext_f, mime_f, payload_f) in enumerate([
            ("plan.docx", "docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", b"PK\x03\x04docx-demo"),
            ("grades.xlsx", "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", b"PK\x03\x04xlsx-demo"),
            ("clip.mp4", "mp4", "video/mp4", b"\x00\x00\x00\x18ftypmp42demo"),
        ]):
            fp = tmp_path / f"gen_{idx_f}_{fname_f}"
            fp.write_bytes(payload_f)
            saved_gf = ta_store.save_generated_file(
                owner_id=t1_owner,
                filename=fname_f,
                ext=ext_f,
                mime_type=mime_f,
                file_path=fp,
                size_bytes=len(payload_f),
            )
            dl_u = saved_gf["downloadUrl"]
            sample_urls.append(dl_u)
            r_dl = client_t1.get(dl_u)
            assert r_dl.status_code == 200 and r_dl.content == payload_f
            assert mime_f.split(";")[0] in r_dl.headers["content-type"]
            r_inl = client_t1.get(f"{dl_u}?inline=1")
            assert r_inl.status_code == 200 and "inline" in r_inl.headers.get("content-disposition", "")

        # Преподаватель 2 НЕ видит данные Преподавателя 1 и получает 403 при прямом доступе по ID
        s2_init = client_t2.get("/api/teacher-agent/state").json()
        assert s2_init["scope"] == "workspace" and s2_init["courses"] == []
        assert client_t2.get(f"/api/teacher-agent/drafts/{t1_draft_id}").status_code == 403
        assert client_t2.get(t1_pres_url).status_code == 403
        assert client_t2.get(t1_pdf_url).status_code == 403
        for gf_u in sample_urls:
            assert client_t2.get(gf_u).status_code == 403
        assert client_t2.get(f"/api/teacher-agent/groups/{t1_cid}/Группа-1/messages").status_code == 403

        # Неавторизованный запрос на удалённый /demo/reset не затрагивает кабинет Преподавателя 1
        res_demo = client_anon.post("/api/teacher-agent/demo/reset")
        assert res_demo.status_code in (404, 405)
        s1_after = client_t1.get("/api/teacher-agent/state").json()
        assert len(s1_after["courses"]) == 1 and len(s1_after["drafts"]) == 1 and len(s1_after["presentations"]) == 1


def test_teacher_agent_course_builder_api_endpoints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client_t1, TestClient(app) as client_t2:
        assert client_t1.post(
            "/api/auth/register",
            json={"username": "builder1", "password": "Password123!", "displayName": "Автор", "role": "tutor"},
        ).status_code == 200
        assert client_t2.post(
            "/api/auth/register",
            json={"username": "builder2", "password": "Password123!", "displayName": "Другой", "role": "tutor"},
        ).status_code == 200

        cr = client_t1.post(
            "/api/teacher-agent/courses",
            json={
                "title": "Биология ЕГЭ-2027",
                "subject": "Биология",
                "categoryPath": "Институт естественных наук / Бакалавриат / 06.03.01 Биология / 1 курс",
                "description": "Генетика и цитология",
                "groups": ["Б-11"],
                "isPublished": False,
            },
        )
        assert cr.status_code == 200
        course = cr.json()["course"]
        cid = course["id"]
        assert course["subject"] == "Биология"
        assert course["categoryPath"] == "Институт естественных наук / Бакалавриат / 06.03.01 Биология / 1 курс"
        assert course["inviteCode"].startswith("VK-") and course["code"] == course["inviteCode"]

        patch = client_t1.patch(
            f"/api/teacher-agent/courses/{cid}",
            json={
                "title": "Биология ЕГЭ PRO",
                "categoryPath": "Медицинский институт / Специалитет / 31.05.01 Лечебное дело / 2 курс",
                "isPublished": True,
            },
        )
        assert patch.status_code == 200 and patch.json()["course"]["isPublished"] is True
        assert patch.json()["course"]["categoryPath"] == "Медицинский институт / Специалитет / 31.05.01 Лечебное дело / 2 курс"
        assert patch.json()["course"]["code"] == course["inviteCode"]

        regen = client_t1.post(f"/api/teacher-agent/courses/{cid}/invite-code/regenerate")
        assert regen.status_code == 200
        rc = regen.json()["course"]
        assert rc["inviteCode"] != course["inviteCode"] and rc["code"] == rc["inviteCode"]

        # Чужой преподаватель не может менять или удалять курс
        assert client_t2.patch(f"/api/teacher-agent/courses/{cid}", json={"title": "Hack"}).status_code == 403
        assert client_t2.delete(f"/api/teacher-agent/courses/{cid}").status_code == 403

        dele = client_t1.delete(f"/api/teacher-agent/courses/{cid}")
        assert dele.status_code == 200 and dele.json()["deletedCourseId"] == cid
        assert client_t1.get("/api/teacher-agent/courses").json()["courses"] == []


def test_teacher_agent_separate_chat_and_work_session_apis(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        _auth_ta(client, app, "ta_sep", seed=True)
        # 1. В режиме «Чат» запрос на создание ДЗ НЕ создаёт черновик (read-only) и сохраняется в ta_chat_sessions
        r_chat_block = client.post(
            "/api/teacher-agent/chat-sessions/new/messages",
            json={"message": "Подготовь план и задание по JOIN для ИС-21"},
        )
        assert r_chat_block.status_code == 200
        j_chat = r_chat_block.json()
        assert j_chat["draft"] is None
        assert j_chat["readOnlyBlocked"] is True
        assert j_chat["suggestedMode"] == "work"
        chat_sid = j_chat["session"]["id"]
        assert chat_sid.startswith("chat-")
        assert len(j_chat["messages"]) == 2
        assert client.get("/api/teacher-agent/state").json()["drafts"] == []

        # Read-only запрос в «Чате» работает нормально
        r_chat_ok = client.post(
            f"/api/teacher-agent/chat-sessions/{chat_sid}/messages",
            json={"message": "Что у меня сегодня?"},
        )
        assert r_chat_ok.status_code == 200
        assert "09:00" in r_chat_ok.json()["reply"]
        assert len(r_chat_ok.json()["messages"]) == 4

        # 2. В режиме «Работа» тот же запрос создаёт черновик и отдельную сущность ta_work_sessions
        r_work = client.post(
            "/api/teacher-agent/work-sessions/new/messages",
            json={"message": "Подготовь план и задание по JOIN для ИС-21", "permMode": "auto"},
        )
        assert r_work.status_code == 200
        j_work = r_work.json()
        assert j_work["draft"] is not None
        assert j_work["session"]["status"] == "awaiting_approval"
        assert j_work["session"]["permMode"] == "auto"
        work_sid = j_work["session"]["id"]
        assert work_sid.startswith("work-")
        assert len(j_work["messages"]) == 2

        # 3. State восстанавливает обе сущности раздельно после перезагрузки
        st = client.get("/api/teacher-agent/state").json()
        assert st["activeChatSessionId"] == chat_sid
        assert len(st["activeChatMessages"]) == 4
        assert st["activeWorkSessionId"] == work_sid
        assert len(st["activeWorkMessages"]) == 2
        assert len(st["chatSessions"]) == 1 and len(st["workSessions"]) == 1

        # 4. PATCH permMode + DELETE только одной сущности не задевает другую
        p_work = client.patch(f"/api/teacher-agent/work-sessions/{work_sid}", json={"permMode": "review"})
        assert p_work.status_code == 200 and p_work.json()["session"]["permMode"] == "review"

        d_chat = client.delete(f"/api/teacher-agent/chat-sessions/{chat_sid}")
        assert d_chat.status_code == 200
        assert client.get("/api/teacher-agent/chat-sessions").json()["sessions"] == []
        assert len(client.get("/api/teacher-agent/work-sessions").json()["sessions"]) == 1


def test_teacher_agent_chats_pin_rename_and_work_projects_api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        _auth_ta(client, app, "ta_pin", seed=True)
        st0 = client.get("/api/teacher-agent/state")
        assert st0.status_code == 200
        proj_ids0 = {p["id"] for p in st0.json()["workProjects"]}
        assert {"proj-db-prac", "proj-da-csv"}.issubset(proj_ids0)

        # Chat create + PATCH rename & pin
        r_c = client.post("/api/teacher-agent/chat-sessions/new/messages", json={"message": "Что у меня сегодня?"})
        assert r_c.status_code == 200
        csid = r_c.json()["session"]["id"]
        p_c = client.patch(f"/api/teacher-agent/chat-sessions/{csid}", json={"title": "Расписание на день", "isPinned": True})
        assert p_c.status_code == 200
        assert p_c.json()["session"]["title"] == "Расписание на день"
        assert p_c.json()["session"]["isPinned"] is True

        # Work project CRUD + sourceMode/files persistence + scoped session inherits courseId
        r_p = client.post(
            "/api/teacher-agent/work-projects",
            json={
                "title": "Практикум JOIN",
                "description": "Сложные запросы SQL",
                "instructions": "Отвечай кратко, привязывай к БД",
                "courseId": "db",
                "color": "purple",
                "sourceMode": "remote",
                "files": [{"name": "notes.md", "content": "SQL JOIN notes"}],
            },
        )
        assert r_p.status_code == 200
        pid = r_p.json()["project"]["id"]
        assert r_p.json()["project"]["courseId"] == "db"
        assert r_p.json()["project"]["color"] == "purple"
        assert r_p.json()["project"]["sourceMode"] == "remote"
        assert r_p.json()["project"]["files"] == [{"name": "notes.md", "size": len("SQL JOIN notes")}]

        p_p = client.patch(
            f"/api/teacher-agent/work-projects/{pid}",
            json={
                "isPinned": True,
                "title": "Практикум JOIN · БД",
                "files": [{"name": "notes.md", "existing": True}, {"name": "schema.sql", "content": "CREATE TABLE t(id INT);"}],
            },
        )
        assert p_p.status_code == 200 and p_p.json()["project"]["isPinned"] is True
        assert [f["name"] for f in p_p.json()["project"]["files"]] == ["notes.md", "schema.sql"]

        r_w = client.post(
            "/api/teacher-agent/work-sessions/new/messages",
            json={"message": "Что сдавать по JOIN?", "permMode": "turbo", "projectId": pid},
        )
        assert r_w.status_code == 200
        j_w = r_w.json()
        wsid = j_w["session"]["id"]
        assert j_w["session"]["projectId"] == pid
        assert j_w["session"]["courseId"] == "db"
        assert "Практикум" in j_w["reply"] or "БД" in j_w["reply"] or "JOIN" in j_w["reply"]

        filtered = client.get(f"/api/teacher-agent/work-sessions?project_id={pid}")
        assert filtered.status_code == 200
        assert [s["id"] for s in filtered.json()["sessions"]] == [wsid]

        g_p = client.get(f"/api/teacher-agent/work-projects/{pid}")
        assert g_p.status_code == 200 and len(g_p.json()["sessions"]) == 1

        d_p = client.delete(f"/api/teacher-agent/work-projects/{pid}")
        assert d_p.status_code == 200 and d_p.json()["deletedId"] == pid
        ws_after = client.get(f"/api/teacher-agent/work-sessions/{wsid}")
        assert ws_after.status_code == 200 and ws_after.json()["session"]["projectId"] is None


def test_teacher_agent_course_media_upload_and_serve(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_app(tmp_path, monkeypatch)
    # Minimal valid 1x1 transparent PNG
    png_bytes = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\rIDATx\x9cc\x00\x01\x00\x00"
        b"\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    with TestClient(app) as client:
        _auth_ta(client, app, "ta_media", seed=False)
        bad = client.post(
            "/api/teacher-agent/media",
            files={"file": ("evil.txt", b"not an image", "text/plain")},
        )
        assert bad.status_code == 400

        up = client.post(
            "/api/teacher-agent/media",
            files={"file": ("scheme.png", png_bytes, "image/png")},
        )
        assert up.status_code == 200
        body = up.json()
        assert body["ok"] is True
        url = body["url"]
        assert url.startswith("/api/teacher-agent/media/img-") and url.endswith(".png")

        fetched = client.get(url)
        assert fetched.status_code == 200
        assert fetched.headers["content-type"].startswith("image/png")
        assert fetched.content == png_bytes

        missing = client.get("/api/teacher-agent/media/not-a-valid-image.png")
        assert missing.status_code == 404


def test_teacher_agent_course_files_upload_and_serve(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_app(tmp_path, monkeypatch)
    pdf_bytes = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
    docx_bytes = b"PK\x03\x04demo-docx-payload"
    with TestClient(app) as client:
        _auth_ta(client, app, "ta_media", seed=False)
        bad = client.post(
            "/api/teacher-agent/files",
            files={"file": ("payload.exe", b"MZ...", "application/octet-stream")},
        )
        assert bad.status_code == 400

        up_pdf = client.post(
            "/api/teacher-agent/files",
            files={"file": ("Методичка.pdf", pdf_bytes, "application/pdf")},
        )
        assert up_pdf.status_code == 200
        j_pdf = up_pdf.json()
        assert j_pdf["ok"] is True
        assert j_pdf["url"].startswith("/api/teacher-agent/files/doc-") and j_pdf["url"].endswith(".pdf")
        assert j_pdf["ext"] == "pdf"
        assert j_pdf["isImage"] is False

        got_pdf = client.get(f'{j_pdf["url"]}?name=%D0%9C%D0%B5%D1%82%D0%BE%D0%B4%D0%B8%D1%87%D0%BA%D0%B0.pdf')
        assert got_pdf.status_code == 200
        assert got_pdf.content == pdf_bytes
        assert got_pdf.headers["x-content-type-options"] == "nosniff"
        assert "sandbox" in got_pdf.headers.get("content-security-policy", "")
        assert "inline" in got_pdf.headers["content-disposition"]

        up_docx = client.post(
            "/api/teacher-agent/files",
            files={"file": ("Задание.docx", docx_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert up_docx.status_code == 200
        got_docx = client.get(up_docx.json()["url"])
        assert got_docx.status_code == 200
        assert got_docx.content == docx_bytes
        assert "sandbox" in got_docx.headers.get("content-security-policy", "")
        assert "attachment" in got_docx.headers["content-disposition"]

        missing = client.get("/api/teacher-agent/files/../secret.txt")
        assert missing.status_code == 404
        missing_doc = client.get("/api/teacher-agent/files/doc-00000000000000.pdf")
        assert missing_doc.status_code == 404
        assert missing_doc.json()["detail"] == "Файл не найден."


def test_material_any_file_upload_up_to_5gb_and_stream_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_app(tmp_path, monkeypatch)
    script_bytes = b"#!/bin/bash\necho 'dataset prep'\n"
    video_bytes = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isomdemo-video"
    with TestClient(app) as client:
        _auth_ta(client, app, "ta_5gb", seed=True)
        # В режиме scope=material принимаются любые типы файлов и возвращается лимит 5 ГБ
        up_sh = client.post(
            "/api/teacher-agent/files?scope=material",
            files={"file": ("prep_env.sh", script_bytes, "application/x-sh")},
        )
        assert up_sh.status_code == 200
        j_sh = up_sh.json()
        assert j_sh["ok"] is True
        assert j_sh["ext"] == "sh"
        assert j_sh["maxBytes"] == 5 * 1024 * 1024 * 1024
        assert j_sh["isImage"] is False

        got_sh = client.get(j_sh["url"])
        assert got_sh.status_code == 200
        assert got_sh.content == script_bytes
        assert "attachment" in got_sh.headers["content-disposition"]
        assert got_sh.headers["x-content-type-options"] == "nosniff"

        up_mp4 = client.post(
            "/api/teacher-agent/files?scope=material",
            files={"file": ("Лекция_1.mp4", video_bytes, "video/mp4")},
        )
        assert up_mp4.status_code == 200 and up_mp4.json()["ext"] == "mp4"

        # Без scope=material исполняемые файлы по-прежнему запрещены
        blocked = client.post(
            "/api/teacher-agent/files",
            files={"file": ("prep_env.sh", script_bytes, "application/x-sh")},
        )
        assert blocked.status_code == 400

        # Создание материала только с заголовком и файловой ссылкой (без docTitle/section)
        mat_res = client.post(
            "/api/teacher-agent/courses/db/materials",
            json={
                "title": "Скрипт подготовки среды",
                "contentMd": f"[file:prep_env.sh|31 Б]({j_sh['url']})",
            },
        )
        assert mat_res.status_code == 200
        assert mat_res.json()["material"]["docTitle"] == "Материалы курса"


def test_teacher_agent_contest_audio_models_and_embeddings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CONTEST_GIGACHAT_API_KEY", "test-team-key")
    settings = Settings(data_dir=tmp_path, database_url=get_test_pg_url(tmp_path / "ta_voice"), env="development", dev_demo_mode=True)
    app = create_app(settings)

    seen_calls: list[tuple[str, str, str, bytes]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_calls.append((request.method, str(request.url), request.headers.get("authorization", ""), request.content))
        if request.url.path.endswith("/audio/transcriptions"):
            return httpx.Response(200, json={"text": "Привет! Это проверка."})
        if request.url.path.endswith("/audio/speech"):
            return httpx.Response(200, content=b"RIFFdemoWAVEdata", headers={"content-type": "audio/wav"})
        if request.url.path.endswith("/models"):
            return httpx.Response(
                200,
                json={"data": [{"id": "GigaChat/GigaASR", "endpoint": "/v1/audio/transcriptions"}, {"id": "GigaChat/SaluteSpeech", "endpoint": "/v1/audio/speech"}]},
            )
        if request.url.path.endswith("/embeddings"):
            return httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.1, 0.2, 0.3]}]})
        return httpx.Response(404, json={"error": "not found"})

    with TestClient(app) as client:
        _auth_ta(client, app, "ta_audio", seed=False)
        app.state.teacher_agent._http_transport = httpx.MockTransport(handler)

        tr_res = client.post(
            "/api/teacher-agent/audio/transcriptions",
            data={"model": "GigaChat/GigaASR"},
            files={"file": ("speech.wav", b"RIFF0000WAVE", "audio/wav")},
        )
        assert tr_res.status_code == 200
        tr_json = tr_res.json()
        assert tr_json["ok"] is True
        assert tr_json["text"] == "Привет! Это проверка."
        assert tr_json["model"] == "GigaChat/GigaASR"

        sp_res = client.post(
            "/api/teacher-agent/audio/speech",
            json={"model": "GigaChat/SaluteSpeech", "input": "Привет!", "voice": "Bab-Freespeech", "response_format": "wav"},
        )
        assert sp_res.status_code == 200
        assert sp_res.content == b"RIFFdemoWAVEdata"
        assert sp_res.headers["content-type"].startswith("audio/wav")

        md_res = client.get("/api/teacher-agent/models")
        assert md_res.status_code == 200
        md_json = md_res.json()
        assert md_json["ok"] is True
        assert md_json["realtimeUrl"] == "https://contest.ctai.dev/v1/realtime"
        assert len(md_json["models"]) == 2

        em_res = client.post(
            "/api/teacher-agent/embeddings",
            json={"model": "ai-sage/Giga-Embeddings-instruct-480M", "input": ["Первый документ"]},
        )
        assert em_res.status_code == 200
        em_json = em_res.json()
        assert em_json["ok"] is True
        assert em_json["data"][0]["embedding"] == [0.1, 0.2, 0.3]

    assert any(u == "https://contest.ctai.dev/v1/audio/transcriptions" and auth == "Bearer test-team-key" for _, u, auth, _ in seen_calls)
    assert any(u == "https://contest.ctai.dev/v1/audio/speech" and auth == "Bearer test-team-key" for _, u, auth, _ in seen_calls)
    assert any(u == "https://contest.ctai.dev/v1/models" and auth == "Bearer test-team-key" for _, u, auth, _ in seen_calls)
    assert any(u == "https://contest.ctai.dev/v1/embeddings" and auth == "Bearer test-team-key" for _, u, auth, _ in seen_calls)


def test_export_course_topic_and_module_pptx(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client_t1, TestClient(app) as client_t2:
        assert client_t1.post(
            "/api/auth/register",
            json={"username": "pptx_owner", "password": "Password123!", "displayName": "Лектор", "role": "tutor"},
        ).status_code == 200
        assert client_t2.post(
            "/api/auth/register",
            json={"username": "pptx_other", "password": "Password123!", "displayName": "Другой", "role": "tutor"},
        ).status_code == 200

        steps = [
            {
                "id": "st-1",
                "moduleId": "mod-1",
                "module": "Витрины данных",
                "moduleSubtitle": "SQL и отчётность",
                "topicId": "top-1",
                "topicTitle": "Объединение таблиц JOIN",
                "kind": "theory",
                "title": "INNER и LEFT JOIN",
                "contentMd": "### Синтаксис\n**LEFT JOIN** сохраняет все строки левой таблицы.\n\n```sql\nSELECT * FROM orders LEFT JOIN users ON users.id = orders.user_id;\n```",
                "blocks": [{"type": "callout", "tone": "accent", "title": "Запомните", "text": "Без совпадений справа будет NULL."}],
            },
            {
                "id": "st-2",
                "moduleId": "mod-1",
                "module": "Витрины данных",
                "moduleSubtitle": "SQL и отчётность",
                "topicId": "top-1",
                "topicTitle": "Объединение таблиц JOIN",
                "kind": "test",
                "qtype": "single",
                "title": "Проверка понимания",
                "prompt": "Какой JOIN сохранит строки левой таблицы без пары?",
                "options": ["INNER JOIN", "LEFT JOIN"],
                "answer": 1,
                "explain": "LEFT JOIN дополняет правые поля NULL.",
            },
            {
                "id": "st-3",
                "moduleId": "mod-1",
                "module": "Витрины данных",
                "moduleSubtitle": "SQL и отчётность",
                "topicId": "top-2",
                "topicTitle": "Домашнее задание по витрине",
                "kind": "homework",
                "title": "Собрать отчёт CSV",
                "deliverableFormat": "",
                "deadline": "2026-12-10",
                "rubricText": "5 б. SQL + 5 б. вывод",
                "contentMd": "Выгрузите объединённую таблицу в CSV.",
            },
        ]

        created = client_t1.post(
            "/api/teacher-agent/courses",
            json={"title": "Анализ данных PRO", "subject": "SQL", "templateSteps": steps},
        )
        assert created.status_code == 200
        cid = created.json()["course"]["id"]

        # 1. Экспорт презентации по теме (из сохранённых шагов курса, без передачи topics)
        r_topic = client_t1.post(
            f"/api/teacher-agent/courses/{cid}/export-pptx",
            json={"scopeType": "topic", "topicId": "top-1"},
        )
        assert r_topic.status_code == 200
        p_topic = r_topic.json()["presentation"]
        assert p_topic["scopeType"] == "topic"
        assert p_topic["slideCount"] >= 4
        assert p_topic["filename"].startswith("tema_") and p_topic["filename"].endswith(".pptx")
        dl_topic = client_t1.get(p_topic["downloadUrl"])
        assert dl_topic.status_code == 200
        assert "presentationml.presentation" in dl_topic.headers["content-type"]

        import io
        prs_topic = Presentation(io.BytesIO(dl_topic.content))
        assert len(prs_topic.slides) == p_topic["slideCount"]
        topic_text = "\n".join(
            sh.text for sl in prs_topic.slides for sh in sl.shapes if sh.has_text_frame
        )
        assert "ТЕМА УРОКА" in topic_text
        assert "Объединение таблиц JOIN" in topic_text
        assert "Итоги темы" in topic_text
        assert "**LEFT JOIN**" not in topic_text
        notes_all = "\n".join(
            sl.notes_slide.notes_text_frame.text
            for sl in prs_topic.slides
            if sl.has_notes_slide
        )
        assert "Правильный ответ" in notes_all and "LEFT JOIN" in notes_all

        # 2. Экспорт презентации по модулю (с обзорным планом и разделителями тем)
        r_mod = client_t1.post(
            f"/api/teacher-agent/courses/{cid}/export-pptx",
            json={"scopeType": "module", "moduleId": "mod-1"},
        )
        assert r_mod.status_code == 200
        p_mod = r_mod.json()["presentation"]
        assert p_mod["scopeType"] == "module"
        assert p_mod["slideCount"] >= 7
        assert p_mod["filename"].startswith("modul-1_") and p_mod["filename"].endswith(".pptx")
        dl_mod = client_t1.get(p_mod["downloadUrl"])
        assert dl_mod.status_code == 200
        prs_mod = Presentation(io.BytesIO(dl_mod.content))
        mod_text = "\n".join(
            sh.text for sl in prs_mod.slides for sh in sl.shapes if sh.has_text_frame
        )
        assert "МОДУЛЬ 1" in mod_text
        assert "Программа модуля 1" in mod_text
        assert "ТЕМА 01" in mod_text and "ТЕМА 02" in mod_text
        assert "Любой формат" in mod_text and "10.12.2026" in mod_text
        assert "Итоги модуля 1" in mod_text

        # 3. Экспорт несохранённого черновика __draft__ возвращает валидный base64 PPTX без записи в БД
        r_draft = client_t1.post(
            "/api/teacher-agent/courses/__draft__/export-pptx",
            json={
                "scopeType": "topic",
                "courseTitle": "Черновик курса",
                "topics": [{"id": "t-dr", "title": "Вводная тема", "steps": [steps[0]]}],
            },
        )
        assert r_draft.status_code == 200
        p_draft = r_draft.json()["presentation"]
        assert p_draft.get("dataBase64")
        import base64
        prs_draft = Presentation(io.BytesIO(base64.b64decode(p_draft["dataBase64"])))
        assert len(prs_draft.slides) >= 3

        # 4. Чужой преподаватель получает 403
        assert client_t2.post(
            f"/api/teacher-agent/courses/{cid}/export-pptx",
            json={"scopeType": "module", "moduleId": "mod-1"},
        ).status_code == 403


def test_export_course_pptx_tables_code_alignment_and_no_overlaps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import base64
    import io
    from pptx.enum.text import PP_ALIGN

    app = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        assert client.post(
            "/api/auth/register",
            json={"username": "pptx_layout", "password": "Password123!", "displayName": "Автор", "role": "tutor"},
        ).status_code == 200

        rich_steps = [
            {
                "id": "st-rich-1",
                "moduleId": "mod-1",
                "module": "Основы",
                "topicId": "top-1",
                "topicTitle": "Таблицы и код",
                "kind": "theory",
                "title": "Как устроен анализ данных",
                "contentMd": (
                    "## Раздел 1. Введение\n"
                    "Короткий вводный абзац для первого слайда.\n\n"
                    "## Раздел 2. Выбор структуры данных\n\n"
                    "| Структура | Уникальность | Поиск | Когда использовать |\n"
                    "| --- | --- | --- | --- |\n"
                    "| `list` | Допускает дубли | `O(n)` | Хронология и срезы |\n"
                    "| `dict` | Уникальные ключи | `O(1)` | Подсчёт сумм по категориям |\n"
                    "| `set` | Только уникальные | `O(1)` | Фильтрация ID |\n"
                    "| `tuple` | Запись | `O(n)` | Неизменяемые координаты |\n\n"
                    "```python\n"
                    "totals = {}\n"
                    "for row in orders:\n"
                    "    if row['amount'] > 0:\n"
                    "        totals[row['category']] = totals.get(row['category'], 0) + row['amount']\n"
                    "print(totals)\n"
                    "```"
                ),
                "blocks": [
                    {
                        "type": "list",
                        "items": ["Используйте `set` за `O(1)`", "Группируйте суммы через `dict.get`"],
                    },
                    {
                        "type": "callout",
                        "tone": "accent",
                        "title": "Запомните сразу",
                        "text": "Проверка x in set выполняется за O(1).",
                    },
                ],
            },
            {
                "id": "st-match-1",
                "moduleId": "mod-1",
                "module": "Основы",
                "topicId": "top-1",
                "topicTitle": "Таблицы и код",
                "kind": "practice",
                "qtype": "match",
                "title": "Сопоставление коллекций",
                "prompt": "Сопоставьте коллекцию с назначением:",
                "l": ["list", "dict", "set"],
                "r": ["Уникальные элементы", "Хронология", "Ключ-значение"],
                "answer": [1, 2, 0],
            },
            {
                "id": "st-order-1",
                "moduleId": "mod-1",
                "module": "Основы",
                "topicId": "top-1",
                "topicTitle": "Таблицы и код",
                "kind": "practice",
                "qtype": "order",
                "title": "Порядок шагов",
                "prompt": "Расставьте шаги по порядку:",
                "o": ["Сгруппировать", "Отфильтровать", "Сохранить CSV"],
                "answer": [1, 0, 2],
            },
        ]

        res = client.post(
            "/api/teacher-agent/courses/__draft__/export-pptx",
            json={
                "scopeType": "topic",
                "courseTitle": "Курс проверки PPTX",
                "topics": [{"id": "top-1", "title": "Таблицы и код", "steps": rich_steps}],
            },
        )
        assert res.status_code == 200
        data = res.json()["presentation"]
        prs = Presentation(io.BytesIO(base64.b64decode(data["dataBase64"])))

        tables_found = []
        raw_pipe_lines = []
        code_shapes_checked = 0
        heading_table_same_slide = False
        order_notes = ""

        for si, slide in enumerate(prs.slides):
            slide_texts = []
            rects = []
            if slide.has_notes_slide:
                nt = slide.notes_slide.notes_text_frame.text or ""
                if "Правильный порядок:" in nt:
                    order_notes = nt

            for sh in slide.shapes:
                l_in = sh.left / 914400
                t_in = sh.top / 914400
                w_in = sh.width / 914400
                h_in = sh.height / 914400
                # Check content bottom stays above footer line (6.84") for non-full-height sidebar/footer items
                if t_in < 6.80 and h_in < 7.0:
                    assert t_in + h_in <= 6.82, f"Slide {si + 1}: shape overflows footer line ({t_in + h_in:.2f}\")"

                if sh.has_table:
                    tbl = sh.table
                    tables_found.append((len(tbl.rows), len(tbl.columns), tbl.cell(0, 0).text))
                    slide_texts.append("TABLE:" + tbl.cell(0, 0).text)
                elif sh.has_text_frame:
                    txt = sh.text_frame.text or ""
                    slide_texts.append(txt)
                    for line in txt.splitlines():
                        if line.strip().startswith("|") and line.strip().endswith("|"):
                            raw_pipe_lines.append(line)
                        if "| --- |" in line or "|---" in line:
                            raw_pipe_lines.append(line)
                    if "totals = {}" in txt:
                        code_shapes_checked += 1
                        for p in sh.text_frame.paragraphs:
                            assert p.alignment == PP_ALIGN.LEFT, f"Expected left alignment on code paragraph {p.text!r}"

                if w_in >= 0.2 and h_in >= 0.2 and t_in < 6.80:
                    rects.append((l_in, t_in, l_in + w_in, t_in + h_in, sh.has_text_frame, (sh.text_frame.text if sh.has_text_frame else "")))

            if any("Раздел 2. Выбор структуры данных" in s for s in slide_texts) and any(s.startswith("TABLE:") for s in slide_texts):
                heading_table_same_slide = True

            # Verify zero unintended overlapping shapes (ignore callout background rect containing its text)
            for i in range(len(rects)):
                for j in range(i + 1, len(rects)):
                    a, b = rects[i], rects[j]
                    if a[0] <= b[0] and a[1] <= b[1] and a[2] >= b[2] and a[3] >= b[3] and a[5] == "":
                        continue
                    if b[0] <= a[0] and b[1] <= a[1] and b[2] >= a[2] and b[3] >= a[3] and b[5] == "":
                        continue
                    ix = min(a[2], b[2]) - max(a[0], b[0])
                    iy = min(a[3], b[3]) - max(a[1], b[1])
                    assert not (ix > 0.05 and iy > 0.05), f"Slide {si + 1}: overlapping shapes {a[1]:.2f}-{a[3]:.2f} and {b[1]:.2f}-{b[3]:.2f}"

        assert (5, 4, "Структура") in tables_found, f"Expected native 5x4 Markdown table, got {tables_found}"
        assert (4, 2, "Элемент") in tables_found, f"Expected native 4x2 match table, got {tables_found}"
        assert not raw_pipe_lines, f"Unexpected raw markdown table lines left in text frames: {raw_pipe_lines}"
        assert code_shapes_checked >= 1, "Expected Python code card with paragraph alignment check"
        assert heading_table_same_slide, "Expected Раздел 2 heading to stay on the same slide as its table"
        assert "1. Отфильтровать" in order_notes and "2. Сгруппировать" in order_notes and "3. Сохранить CSV" in order_notes


def test_system_wide_rag_search_api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def emb_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/embeddings"):
            payload = json.loads(request.content.decode("utf-8"))
            items = payload.get("input") or []
            vecs = []
            for idx, txt in enumerate(items):
                if idx == 0 or "соколовск" in str(txt).lower() or "математическ" in str(txt).lower():
                    vecs.append({"index": idx, "embedding": [1.0, 0.0, 0.0]})
                else:
                    vecs.append({"index": idx, "embedding": [0.0, 1.0, 0.0]})
            return httpx.Response(200, json={"object": "list", "data": vecs})
        return httpx.Response(404, json={"detail": "not found"})

    monkeypatch.setenv("CONTEST_GIGACHAT_API_KEY", "test-rag-key")
    monkeypatch.setenv("CONTEST_GIGACHAT_BASE_URL", "https://contest.ctai.dev/v1")
    settings = Settings(data_dir=tmp_path, database_url=get_test_pg_url(tmp_path / "rag_app"), env="development", dev_demo_mode=True)
    app = create_app(settings)
    with TestClient(app) as client_t1, TestClient(app) as client_t2:
        app.state.teacher_agent._http_transport = httpx.MockTransport(emb_handler)

        assert client_t1.post(
            "/api/auth/register",
            json={"username": "sokolovsky", "password": "Password123!", "displayName": "Соколовский И.П.", "role": "tutor"},
        ).status_code == 200
        assert client_t2.post(
            "/api/auth/register",
            json={"username": "searcher", "password": "Password123!", "displayName": "Преподаватель", "role": "tutor"},
        ).status_code == 200

        assert client_t1.post(
            "/api/teacher-agent/courses",
            json={
                "title": "Математический анализ (курс Соколовского)",
                "subject": "Математика",
                "isPublished": True,
                "templateSteps": [
                    {
                        "id": "ma-task-1",
                        "module": "Пределы и производные",
                        "topicId": "top-ma-1",
                        "topicTitle": "Пределы последовательностей",
                        "kind": "practice",
                        "qtype": "single",
                        "title": "Задача: вычислить предел последовательности",
                        "prompt": "Найдите предел по методу Соколовского для n -> infinity.",
                        "options": ["1", "0"],
                        "answer": 0,
                    }
                ],
            },
        ).status_code == 200

        assert client_t1.post(
            "/api/teacher-agent/courses",
            json={
                "title": "Секретный черновой курс по матанализу",
                "isPublished": False,
                "templateSteps": [
                    {"id": "priv-1", "kind": "theory", "title": "Секретная задача матанализа"}
                ],
            },
        ).status_code == 200

        res = client_t2.post(
            "/api/teacher-agent/rag-search",
            json={"query": "найди задачи по математическому анализу Соколовского", "limit": 8},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert data["engine"] == "hybrid_embeddings"
        assert data["searchBackend"] == "lancedb-rust"
        assert data["embeddingsModel"] == "ai-sage/Giga-Embeddings-instruct-480M"
        titles = [r["title"] for r in data["results"]]
        assert any("предел" in t.lower() or "соколовск" in (t + " " + r["source"]).lower() for t, r in zip(titles, data["results"], strict=True))
        assert all("секретн" not in t.lower() for t in titles)


def test_lancedb_rust_rag_bm25_typos_privacy_and_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("TEACHER_AGENT_DB_PATH", raising=False)
    monkeypatch.delenv("CONTEST_GIGACHAT_API_KEY", raising=False)
    monkeypatch.delenv("GIGACHAT_API_KEY", raising=False)

    # 1. Чистый Rust FTS/BM25 режим (стемминг + опечатки + ACL + реактивный рефреш после публикации)
    settings = Settings(data_dir=tmp_path, database_url=get_test_pg_url(tmp_path / "fts_app"), env="development", dev_demo_mode=True)
    app = create_app(settings)
    with TestClient(app) as client_t1, TestClient(app) as client_t2:
        assert client_t1.post(
            "/api/auth/register",
            json={"username": "fts_author", "password": "Password123!", "displayName": "Автор Курса", "role": "tutor"},
        ).status_code == 200
        assert client_t2.post(
            "/api/auth/register",
            json={"username": "fts_other", "password": "Password123!", "displayName": "Коллега", "role": "tutor"},
        ).status_code == 200

        r_pub = client_t1.post(
            "/api/teacher-agent/courses",
            json={
                "title": "Математический анализ (курс Соколовского)",
                "subject": "Математика",
                "isPublished": True,
                "templateSteps": [
                    {
                        "id": "fts-step-1",
                        "module": "Пределы и дифференцирование",
                        "topicId": "t1",
                        "topicTitle": "Пределы последовательностей",
                        "kind": "practice",
                        "title": "Вычисление предела и производной",
                        "prompt": "Алгоритм нахождения производной сложной функции.",
                    }
                ],
            },
        )
        assert r_pub.status_code == 200

        r_priv = client_t1.post(
            "/api/teacher-agent/courses",
            json={
                "title": "Приватный квантовый вычислитель",
                "subject": "Кванты",
                "isPublished": False,
                "templateSteps": [
                    {"id": "priv-q-1", "kind": "theory", "title": "Секретный кубит"}
                ],
            },
        )
        assert r_priv.status_code == 200
        priv_cid = r_priv.json()["course"]["id"]

        # Русский стемминг: "производных" -> находит "производной"
        res_stem = client_t2.post("/api/teacher-agent/rag-search", json={"query": "задачи про производных последовательность", "limit": 8})
        assert res_stem.status_code == 200
        d_stem = res_stem.json()
        assert d_stem["engine"] == "lancedb_fts" and d_stem["searchBackend"] == "lancedb-rust"
        assert any("производн" in r["title"].lower() or "предел" in r["title"].lower() for r in d_stem["results"])

        # Опечатка: "математичский" -> находит "Математический анализ"
        res_typo = client_t2.post("/api/teacher-agent/rag-search", json={"query": "математичский", "limit": 8})
        assert res_typo.status_code == 200
        d_typo = res_typo.json()
        assert d_typo["searchBackend"] == "lancedb-rust"
        assert any("математический" in r["title"].lower() for r in d_typo["results"])

        # ACL префильтр: приватный курс видит владелец, не видит другой преподаватель
        own_priv = client_t1.post("/api/teacher-agent/rag-search", json={"query": "квантовый", "limit": 8}).json()
        other_priv = client_t2.post("/api/teacher-agent/rag-search", json={"query": "квантовый", "limit": 8}).json()
        assert any("квантовый" in r["title"].lower() for r in own_priv["results"])
        assert all("квантовый" not in r["title"].lower() for r in other_priv["results"])

        # Публикация обновляет подпись корпуса: теперь другой преподаватель находит курс
        assert client_t1.patch(f"/api/teacher-agent/courses/{priv_cid}", json={"isPublished": True}).status_code == 200
        other_after = client_t2.post("/api/teacher-agent/rag-search", json={"query": "квантовый", "limit": 8}).json()
        assert any("квантовый" in r["title"].lower() for r in other_after["results"])

    # 2. Кеш векторов в LanceDB: при неизменном корпусе повторный запрос отправляет только [query] в /embeddings
    emb_batch_sizes: list[int] = []

    def tracking_emb_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/embeddings"):
            items = json.loads(request.content.decode("utf-8")).get("input") or []
            emb_batch_sizes.append(len(items))
            vecs = [{"index": i, "embedding": [1.0, 0.0, 0.0] if (i == 0 or "математич" in str(t).lower()) else [0.0, 1.0, 0.0]} for i, t in enumerate(items)]
            return httpx.Response(200, json={"object": "list", "data": vecs})
        return httpx.Response(404, json={"detail": "not found"})

    monkeypatch.setenv("CONTEST_GIGACHAT_API_KEY", "test-rag-cache-key")
    monkeypatch.setenv("CONTEST_GIGACHAT_BASE_URL", "https://contest.ctai.dev/v1")
    settings_hyb = Settings(data_dir=tmp_path, database_url=get_test_pg_url(tmp_path / "hyb_app"), env="development", dev_demo_mode=True)
    app_hyb = create_app(settings_hyb)
    with TestClient(app_hyb) as c_hyb:
        app_hyb.state.teacher_agent._http_transport = httpx.MockTransport(tracking_emb_handler)
        assert c_hyb.post("/api/auth/register", json={"username": "cache_user", "password": "Password123!", "displayName": "U", "role": "tutor"}).status_code == 200
        r1 = c_hyb.post("/api/teacher-agent/rag-search", json={"query": "алгоритм сортировки", "limit": 6})
        r2 = c_hyb.post("/api/teacher-agent/rag-search", json={"query": "структуры данных python", "limit": 6})
        assert r1.status_code == 200 and r1.json()["engine"] == "hybrid_embeddings"
        assert r2.status_code == 200 and r2.json()["engine"] == "hybrid_embeddings"
        assert len(emb_batch_sizes) == 2
        assert emb_batch_sizes[0] > 1, f"expected first call to embed corpus docs, got {emb_batch_sizes}"
        assert emb_batch_sizes[1] == 1, f"expected second call to reuse LanceDB vector cache (only query), got {emb_batch_sizes}"


def test_smart_chunked_resumable_upload_api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import hashlib

    settings = Settings(data_dir=tmp_path, database_url=get_test_pg_url(tmp_path / "up_app"), env="development", dev_demo_mode=True)
    app = create_app(settings)
    with TestClient(app) as client_t1, TestClient(app) as client_t2:
        assert client_t1.post(
            "/api/auth/register",
            json={"username": "up_teacher1", "password": "Password123!", "displayName": "Автор 1", "role": "tutor"},
        ).status_code == 200
        assert client_t2.post(
            "/api/auth/register",
            json={"username": "up_teacher2", "password": "Password123!", "displayName": "Автор 2", "role": "tutor"},
        ).status_code == 200

        # Проверки лимитов и безопасности
        assert client_t1.post(
            "/api/teacher-agent/uploads/init",
            json={"filename": "empty.zip", "sizeBytes": 0, "scope": "material"},
        ).status_code == 400
        assert client_t1.post(
            "/api/teacher-agent/uploads/init",
            json={"filename": "huge.mkv", "sizeBytes": 5 * 1024 * 1024 * 1024 + 1, "scope": "material"},
        ).status_code == 413
        assert client_t1.post(
            "/api/teacher-agent/uploads/init",
            json={"filename": "payload.exe", "sizeBytes": 1024, "scope": "course"},
        ).status_code == 400

        # Материал любого формата: 3 чанка (2 * 64 КиБ + 17 байт)
        csize = 64 * 1024
        chunk0 = bytes((i * 17) % 251 for i in range(csize))
        chunk1 = bytes((i * 31 + 7) % 251 for i in range(csize))
        chunk2 = b"TAIL-RECORD-12345"
        full_payload = chunk0 + chunk1 + chunk2
        fp = f"dataset-pack.tar.zst|{len(full_payload)}|1700000000|material"

        r_init = client_t1.post(
            "/api/teacher-agent/uploads/init",
            json={
                "filename": "dataset-pack.tar.zst",
                "sizeBytes": len(full_payload),
                "scope": "material",
                "chunkSize": csize,
                "fingerprint": fp,
            },
        )
        assert r_init.status_code == 200
        init_d = r_init.json()
        assert init_d["ok"] is True
        assert init_d["engine"] == "pwrite-parallel-v1"
        assert init_d["resumed"] is False
        assert init_d["totalChunks"] == 3
        upload_id = init_d["uploadId"]

        # Чужой преподаватель не имеет доступа к сессии
        assert client_t2.get(f"/api/teacher-agent/uploads/{upload_id}").status_code == 404
        assert client_t2.put(
            f"/api/teacher-agent/uploads/{upload_id}/chunks/0",
            content=chunk0,
            headers={"Content-Type": "application/octet-stream"},
        ).status_code == 404

        # Передача чанков не по порядку: сначала 2, затем 0
        r_c2 = client_t1.put(
            f"/api/teacher-agent/uploads/{upload_id}/chunks/2",
            content=chunk2,
            headers={"Content-Type": "application/octet-stream"},
        )
        assert r_c2.status_code == 200 and r_c2.json()["completedChunks"] == 1
        r_c0 = client_t1.put(
            f"/api/teacher-agent/uploads/{upload_id}/chunks/0",
            content=chunk0,
            headers={"Content-Type": "application/octet-stream"},
        )
        assert r_c0.status_code == 200 and r_c0.json()["completedChunks"] == 2

        st = client_t1.get(f"/api/teacher-agent/uploads/{upload_id}")
        assert st.status_code == 200
        assert st.json()["uploadedChunks"] == [0, 2]

        # Преждевременная финализация -> 409 с missingChunks = [1]
        r_premature = client_t1.post(f"/api/teacher-agent/uploads/{upload_id}/complete")
        assert r_premature.status_code == 409
        assert r_premature.json()["detail"]["missingChunks"] == [1]

        # Повторный init с тем же fingerprint возобновляет ту же сессию
        r_resume = client_t1.post(
            "/api/teacher-agent/uploads/init",
            json={
                "filename": "dataset-pack.tar.zst",
                "sizeBytes": len(full_payload),
                "scope": "material",
                "chunkSize": csize,
                "fingerprint": fp,
            },
        )
        assert r_resume.status_code == 200
        res_d = r_resume.json()
        assert res_d["resumed"] is True
        assert res_d["uploadId"] == upload_id
        assert res_d["uploadedChunks"] == [0, 2]

        # Защита от битой длины и неверного SHA256 чанка
        assert client_t1.put(
            f"/api/teacher-agent/uploads/{upload_id}/chunks/1",
            content=b"short",
            headers={"Content-Type": "application/octet-stream"},
        ).status_code == 400
        assert client_t1.put(
            f"/api/teacher-agent/uploads/{upload_id}/chunks/1",
            content=chunk1,
            headers={"Content-Type": "application/octet-stream", "X-Chunk-SHA256": "0" * 64},
        ).status_code == 400

        # Догрузка недостающего чанка 1 с корректной контрольной суммой и мгновенная финализация
        c1_sha = hashlib.sha256(chunk1).hexdigest()
        r_c1 = client_t1.put(
            f"/api/teacher-agent/uploads/{upload_id}/chunks/1",
            content=chunk1,
            headers={"Content-Type": "application/octet-stream", "X-Chunk-SHA256": c1_sha},
        )
        assert r_c1.status_code == 200 and r_c1.json()["completedChunks"] == 3

        r_done = client_t1.post(f"/api/teacher-agent/uploads/{upload_id}/complete")
        assert r_done.status_code == 200
        done_d = r_done.json()
        assert done_d["ok"] is True
        assert done_d["engine"] == "pwrite-parallel-v1"
        assert done_d["sizeBytes"] == len(full_payload)
        assert done_d["originalName"] == "dataset-pack.tar.zst"
        assert done_d["url"].startswith("/api/teacher-agent/files/doc-")

        # Побайтная проверка собранного файла и очистки staging-сессии
        dl = client_t1.get(done_d["url"])
        assert dl.status_code == 200
        assert hashlib.sha256(dl.content).hexdigest() == hashlib.sha256(full_payload).hexdigest()
        assert client_t1.get(f"/api/teacher-agent/uploads/{upload_id}").status_code == 404

        # Отмена (DELETE) удаляет незавершённую сессию
        r_abort_init = client_t1.post(
            "/api/teacher-agent/uploads/init",
            json={"filename": "cancel-me.bin", "sizeBytes": 128000, "scope": "material", "chunkSize": csize},
        )
        assert r_abort_init.status_code == 200
        abort_id = r_abort_init.json()["uploadId"]
        assert client_t1.delete(f"/api/teacher-agent/uploads/{abort_id}").status_code == 200
        assert client_t1.get(f"/api/teacher-agent/uploads/{abort_id}").status_code == 404


def test_rustus_tus_config_and_webhook_lifecycle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("TEACHER_AGENT_DB_PATH", raising=False)
    monkeypatch.delenv("RUSTUS_PUBLIC_URL", raising=False)
    monkeypatch.delenv("RUSTUS_HOOK_SECRET", raising=False)
    monkeypatch.delenv("RUSTUS_DATA_DIR", raising=False)
    monkeypatch.delenv("RUSTUS_S3_PUBLIC_BASE_URL", raising=False)

    settings = Settings(data_dir=tmp_path, database_url=get_test_pg_url(tmp_path / "rustus_app"), env="development", dev_demo_mode=True)
    app = create_app(settings)
    tus_dir = tmp_path / "course_files" / ".tus"
    tus_dir.mkdir(parents=True, exist_ok=True)

    with TestClient(app) as client_t1, TestClient(app) as client_t2:
        assert client_t1.post("/api/auth/register", json={"username": "tus_t1", "password": "Password123!", "displayName": "T1", "role": "tutor"}).status_code == 200
        assert client_t2.post("/api/auth/register", json={"username": "tus_t2", "password": "Password123!", "displayName": "T2", "role": "tutor"}).status_code == 200

        # По умолчанию локально активен pwrite-parallel-v1
        cfg_default = client_t1.get("/api/teacher-agent/uploads/config")
        assert cfg_default.status_code == 200
        assert cfg_default.json()["tusEnabled"] is False
        assert cfg_default.json()["defaultEngine"] == "pwrite-parallel-v1"

        # Когда задан RUSTUS_PUBLIC_URL, клиент переключается на Rustus TUS 1.0.0
        monkeypatch.setenv("RUSTUS_PUBLIC_URL", "/tus/")
        monkeypatch.setenv("RUSTUS_HOOK_SECRET", "top-secret-tus")
        monkeypatch.setenv("RUSTUS_DATA_DIR", str(tus_dir))
        cfg_tus = client_t1.get("/api/teacher-agent/uploads/config")
        assert cfg_tus.status_code == 200
        assert cfg_tus.json()["tusEnabled"] is True
        assert cfg_tus.json()["defaultEngine"] == "rustus-tus-v1"
        assert cfg_tus.json()["tusEndpoint"] == "/tus"

        # Проверка секрета вебхука
        assert client_t1.post(
            "/api/teacher-agent/uploads/rustus-hook",
            headers={"Hook-Name": "pre-create"},
            json={"id": "tus-1", "size": 100, "metadata": {"filename": "a.zip", "scope": "material"}},
        ).status_code == 403

        # pre-create: лимит >5 ГБ -> 413, .exe в scope=course -> 400, валидный -> 200
        assert client_t1.post(
            "/api/teacher-agent/uploads/rustus-hook",
            headers={"Hook-Name": "pre-create", "X-Rustus-Secret": "top-secret-tus"},
            json={"id": "tus-big", "size": 5 * 1024**3 + 1, "metadata": {"filename": "huge.mkv", "scope": "material"}},
        ).status_code == 413
        assert client_t1.post(
            "/api/teacher-agent/uploads/rustus-hook",
            headers={"Hook-Name": "pre-create", "X-Rustus-Secret": "top-secret-tus"},
            json={"id": "tus-exe", "size": 500, "metadata": {"filename": "bad.exe", "scope": "course"}},
        ).status_code == 400
        assert client_t1.post(
            "/api/teacher-agent/uploads/rustus-hook",
            headers={"Hook-Name": "pre-create", "X-Rustus-Secret": "top-secret-tus"},
            json={"id": "tus-ok-1", "size": 12, "metadata": {"filename": "lecture-notes.pdf", "scope": "material"}},
        ).status_code == 200

        # post-finish (общий том Docker): O(1) os.replace в /api/teacher-agent/files/doc-...
        staged = tus_dir / "tus-ok-1"
        staged.write_bytes(b"%PDF-1.4 RUSTUS-TUS-OK")
        r_fin = client_t1.post(
            "/api/teacher-agent/uploads/rustus-hook",
            headers={"Hook-Name": "post-finish", "X-Rustus-Secret": "top-secret-tus"},
            json={
                "id": "tus-ok-1",
                "size": staged.stat().st_size,
                "storage": "file-storage",
                "path": str(staged),
                "metadata": {"filename": "lecture-notes.pdf", "scope": "material"},
            },
        )
        assert r_fin.status_code == 200
        fin_d = r_fin.json()
        assert fin_d["engine"] == "rustus-tus-v1" and fin_d["storage"] == "disk"
        assert not staged.exists()

        # Владелец получает итоговый дескриптор и скачивает файл, чужой преподаватель получает 404
        r_tus_res = client_t1.get("/api/teacher-agent/uploads/tus/tus-ok-1")
        assert r_tus_res.status_code == 200 and r_tus_res.json()["url"] == fin_d["url"]
        assert client_t2.get("/api/teacher-agent/uploads/tus/tus-ok-1").status_code == 404
        dl = client_t1.get(fin_d["url"])
        assert dl.status_code == 200 and dl.content == b"%PDF-1.4 RUSTUS-TUS-OK"

        # post-finish с прямой S3-выгрузкой + post-terminate
        monkeypatch.setenv("RUSTUS_S3_PUBLIC_BASE_URL", "https://cdn.vektor.example/course-files")
        r_s3 = client_t1.post(
            "/api/teacher-agent/uploads/rustus-hook",
            headers={"Hook-Name": "post-finish", "X-Rustus-Secret": "top-secret-tus"},
            json={
                "id": "tus-s3-2",
                "size": 1024000,
                "storage": "hybrid-s3",
                "s3_key": "2026/video-4k.mp4",
                "metadata": {"filename": "video-4k.mp4", "scope": "material"},
            },
        )
        assert r_s3.status_code == 200
        s3_d = r_s3.json()
        assert s3_d["storage"] == "s3" and s3_d["url"] == "https://cdn.vektor.example/course-files/2026/video-4k.mp4"

        assert client_t1.post(
            "/api/teacher-agent/uploads/rustus-hook",
            headers={"Hook-Name": "post-terminate", "X-Rustus-Secret": "top-secret-tus"},
            json={"id": "tus-s3-2"},
        ).status_code == 200
        assert client_t1.get("/api/teacher-agent/uploads/tus/tus-s3-2").status_code == 404


def test_nh3_html_sanitizer_and_pptx_strip() -> None:
    from backend.html_sanitize import HTML_SANITIZER_BACKEND, sanitize_html, strip_html_to_text
    from backend.teacher_agent.pptx_export import _strip_md_inline

    assert HTML_SANITIZER_BACKEND == "nh3-rust"

    xss_payload = (
        '<script>alert(1)</script><img src=x onerror="alert(2)">'
        '<a href="javascript:alert(3)">Клик</a><b>Жирный</b> <code>x &lt; 10</code>'
    )
    sanitized = sanitize_html(xss_payload)
    assert "<script" not in sanitized.lower()
    assert "alert(1)" not in sanitized
    assert "onerror" not in sanitized.lower()
    assert "javascript:" not in sanitized.lower()
    assert "<b>Жирный</b>" in sanitized
    assert "<code>x &lt; 10</code>" in sanitized

    stripped = strip_html_to_text(xss_payload)
    assert "alert" not in stripped
    assert "Жирный" in stripped and "Клик" in stripped and "x < 10" in stripped

    # SQL / математические выражения с < и > не теряются
    assert strip_html_to_text("SELECT * FROM t WHERE x < 10 AND y > 2") == "SELECT * FROM t WHERE x < 10 AND y > 2"
    assert strip_html_to_text("COUNT(*) >= 3") == "COUNT(*) >= 3"

    # Очистка inline Markdown для PPTX тоже использует Rust nh3
    slide_txt = _strip_md_inline("<script>alert(1)</script>**SQL** <b>JOIN</b> `ON a = b`")
    assert "alert" not in slide_txt
    assert "SQL JOIN ON a = b" in slide_txt


def test_typst_pdf_export_topic_module_draft_and_security(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import base64

    app = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client_t1, TestClient(app) as client_t2:
        assert client_t1.post(
            "/api/auth/register",
            json={"username": "pdf_t1", "password": "Password123!", "displayName": "Иван PDF", "role": "tutor"},
        ).status_code == 200
        assert client_t2.post(
            "/api/auth/register",
            json={"username": "pdf_t2", "password": "Password123!", "displayName": "Чужой", "role": "tutor"},
        ).status_code == 200

        steps = [
            {
                "id": "pdf-st-1",
                "moduleId": "mod-1",
                "module": "ЕГЭ: Алгебра и SQL",
                "moduleSubtitle": "Формулы, таблицы, код и задания",
                "topicId": "top-1",
                "topicTitle": "Квадратные уравнения и агрегация <script>alert(1)</script>",
                "kind": "theory",
                "title": "Основные формулы #read(\"/etc/passwd\")",
                "contentMd": (
                    "## Свойства дискриминанта\n"
                    "Формула энергии $E = m c^2$ и корень квадратный:\n\n"
                    "$$x_{1,2} = \\frac{-b \\pm \\sqrt{b^2 - 4ac}}{2a}$$\n\n"
                    "| Метод | Сложность | Примечание |\n"
                    "| --- | --- | --- |\n"
                    "| `GROUP BY` | `O(n log n)` | Попытка <script>alert(9)</script> |\n"
                    "| Индекс B-Tree | `O(log n)` | Быстрый поиск |\n\n"
                    "```sql\nSELECT city, COUNT(*) FROM orders GROUP BY city HAVING COUNT(*) >= 3;\n```"
                ),
            },
            {
                "id": "pdf-st-2",
                "moduleId": "mod-1",
                "module": "ЕГЭ: Алгебра и SQL",
                "topicId": "top-1",
                "topicTitle": "Квадратные уравнения и агрегация <script>alert(1)</script>",
                "kind": "test",
                "qtype": "single",
                "title": "Мини-проверка",
                "prompt": "Какой оператор фильтрует группы после `GROUP BY`?",
                "options": ["WHERE", "HAVING", "ORDER BY"],
                "answer": 1,
                "explain": "Для фильтрации агрегатов используется HAVING.",
            },
            {
                "id": "pdf-st-3",
                "moduleId": "mod-1",
                "module": "ЕГЭ: Алгебра и SQL",
                "topicId": "top-2",
                "topicTitle": "Домашнее задание",
                "kind": "homework",
                "title": "Практикум #import \"@preview/evil:0.1.0\"",
                "deliverableFormat": "PDF или .py",
                "deadline": "2026-12-20",
                "contentMd": "Соберите отчёт по выручке и проверьте $S = \\sum_{i=1}^{n} a_i$.",
                "rubric": [{"criterion": "Точность SQL", "points": 5}],
            },
        ]
        created = client_t1.post(
            "/api/teacher-agent/courses",
            json={
                "code": "PDF-TEST",
                "title": "Курс PDF Typst",
                "subject": "Математика и SQL",
                "tone": "blue",
                "templateSteps": steps,
            },
        )
        assert created.status_code == 200
        cid = created.json()["course"]["id"]

        # 1. Экспорт темы с ключами ответов
        r_topic = client_t1.post(
            f"/api/teacher-agent/courses/{cid}/export-pdf",
            json={"scopeType": "topic", "topicId": "top-1", "includeAnswers": True},
        )
        assert r_topic.status_code == 200
        doc_t = r_topic.json()["document"]
        assert doc_t["engine"] == "typst-rust"
        assert doc_t["scopeType"] == "topic"
        assert doc_t["compileMs"] < 5000
        pdf_bytes = base64.b64decode(doc_t["dataBase64"])
        assert pdf_bytes.startswith(b"%PDF-")
        assert len(pdf_bytes) == doc_t["sizeBytes"] and doc_t["sizeBytes"] > 500
        assert doc_t["pageCount"] >= 1

        # 2. Экспорт модуля
        r_mod = client_t1.post(
            f"/api/teacher-agent/courses/{cid}/export-pdf",
            json={"scopeType": "module", "moduleId": "mod-1"},
        )
        assert r_mod.status_code == 200
        doc_m = r_mod.json()["document"]
        assert doc_m["engine"] == "typst-rust"
        assert doc_m["scopeType"] == "module"
        assert base64.b64decode(doc_m["dataBase64"]).startswith(b"%PDF-")

        # 3. Черновик __draft__ + битая/опасная математика (проверяем graceful fallback)
        r_draft = client_t1.post(
            "/api/teacher-agent/courses/__draft__/export-pdf",
            json={
                "scopeType": "topic",
                "courseTitle": "Черновик с формулами",
                "topics": [
                    {
                        "id": "dr-1",
                        "title": "Тест fallback",
                        "steps": [
                            {
                                "kind": "theory",
                                "title": "Нестандартная формула",
                                "contentMd": "Попытка сломать формулу: $\\frac{}{{{{$$ и #read('/etc/passwd')",
                            }
                        ],
                    }
                ],
            },
        )
        assert r_draft.status_code == 200
        assert base64.b64decode(r_draft.json()["document"]["dataBase64"]).startswith(b"%PDF-")

        # 4. Чужой преподаватель получает 403
        assert client_t2.post(
            f"/api/teacher-agent/courses/{cid}/export-pdf",
            json={"scopeType": "module", "moduleId": "mod-1"},
        ).status_code == 403


def test_student_homework_any_file_upload_and_published_catalog(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client_tutor, TestClient(app) as client_student:
        assert client_tutor.post(
            "/api/auth/register",
            json={"username": "hw_tutor", "password": "Password123!", "displayName": "Преподаватель ДЗ", "role": "tutor"},
        ).status_code == 200
        assert client_student.post(
            "/api/auth/register",
            json={"username": "hw_student", "password": "Password123!", "displayName": "Ученик ДЗ", "role": "student"},
        ).status_code == 200

        # 1. Ученик может загрузить любой непустой файл со scope=homework (в т.ч. .sh / .py)
        r_direct = client_student.post(
            "/api/teacher-agent/files?scope=homework",
            files={"file": ("solution_helper.sh", b"#!/bin/sh\necho ok\n", "application/x-sh")},
        )
        assert r_direct.status_code == 200
        j_direct = r_direct.json()
        assert j_direct["ok"] is True
        assert j_direct["ext"] == "sh"
        assert j_direct["url"].startswith("/api/teacher-agent/files/doc-")
        r_dl = client_student.get(j_direct["url"])
        assert r_dl.status_code == 200 and b"echo ok" in r_dl.content

        # Пустой файл для scope=homework запрещён
        r_empty = client_student.post(
            "/api/teacher-agent/files?scope=homework",
            files={"file": ("empty.dat", b"", "application/octet-stream")},
        )
        assert r_empty.status_code == 400

        # 2. Чанковая загрузка (5 ГБ лимит) также разрешает scope=homework с произвольным расширением
        py_bytes = b"def solve(n):\n    return n * 2\n"
        r_init = client_student.post(
            "/api/teacher-agent/uploads/init",
            json={
                "filename": "archive_result.tar.gz",
                "sizeBytes": len(py_bytes),
                "scope": "homework",
                "chunkSize": 65536,
                "fingerprint": f"archive_result.tar.gz|{len(py_bytes)}|1700000100|homework",
            },
        )
        assert r_init.status_code == 200
        up_id = r_init.json()["uploadId"]
        r_chunk = client_student.put(
            f"/api/teacher-agent/uploads/{up_id}/chunks/0",
            content=py_bytes,
            headers={"Content-Type": "application/octet-stream"},
        )
        assert r_chunk.status_code == 200
        r_done = client_student.post(f"/api/teacher-agent/uploads/{up_id}/complete")
        assert r_done.status_code == 200 and r_done.json()["ext"] == "gz"

        # 3. Опубликованный курс преподавателя с homework-шагом виден ученику в /api/courses/catalog
        cr = client_tutor.post(
            "/api/teacher-agent/courses",
            json={
                "title": "Практический Python: ДЗ",
                "subject": "Информатика",
                "description": "Сдача любых файлов",
                "isPublished": True,
                "templateSteps": [
                    {
                        "id": "hw-step-1",
                        "moduleId": "mod-hw",
                        "module": "Модуль ДЗ",
                        "topicId": "top-hw",
                        "topicTitle": "Итоговая работа",
                        "kind": "homework",
                        "title": "Скрипт и отчёт",
                        "contentMd": "Прикрепите скрипт и файл отчёта.",
                        "deliverableFormat": "Любой файл",
                        "deadline": "2026-12-18",
                        "maxScore": 10,
                    }
                ],
            },
        )
        assert cr.status_code == 200
        pub_cid = cr.json()["course"]["id"]

        cat = client_student.get("/api/courses/catalog")
        assert cat.status_code == 200
        pub_courses = [c for c in cat.json().get("courses", []) if c["id"] == f"ta-{pub_cid}"]
        assert len(pub_courses) == 1
        hw_steps = pub_courses[0]["lessons"][0]["steps"]
        assert hw_steps[0]["kind"] == "homework"
        assert hw_steps[0]["deliverableFormat"] == "Любой файл"
        assert hw_steps[0]["deadline"] == "2026-12-18"


def test_homework_review_queue_autocheck_models_and_grading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client_demo, TestClient(app) as client_tutor, TestClient(app) as client_student, TestClient(app) as client_other:
        _auth_ta(client_demo, app, "hw_demo_u", seed=True)
        # 1. Инициализированная очередь работ (DOCX, PNG-сканы, PDF и текст) и фильтры
        q_demo = client_demo.get("/api/teacher-agent/homework/submissions")
        assert q_demo.status_code == 200
        demo_data = q_demo.json()
        assert demo_data["stats"]["total"] == 5
        assert demo_data["stats"]["pending"] == 3
        assert demo_data["stats"]["checked"] == 2
        subjects_found = {sub.get("subject") for sub in demo_data["submissions"]}
        assert {"Производственная практика", "История России", "Физика", "Русский язык и культура речи"}.issubset(subjects_found)

        # Фильтры по группе и предмету
        q_gmu = client_demo.get("/api/teacher-agent/homework/submissions", params={"group": "ГМУ-23"})
        assert q_gmu.status_code == 200
        assert len(q_gmu.json()["submissions"]) == 2
        q_hist = client_demo.get("/api/teacher-agent/homework/submissions", params={"subject": "История России"})
        assert q_hist.status_code == 200
        assert len(q_hist.json()["submissions"]) == 1

        # Предпросмотр DOCX и раздача PNG / PDF демо-файлов
        pv_docx = client_demo.get("/api/teacher-agent/files/doc-d0000000000001.docx/preview")
        assert pv_docx.status_code == 200
        assert pv_docx.json()["kind"] == "docx"
        assert len(pv_docx.json()["blocks"]) >= 3
        assert client_demo.get("/api/teacher-agent/files/doc-d0000000000002.png").status_code == 200
        pdf_res = client_demo.get("/api/teacher-agent/files/doc-d0000000000004.pdf")
        assert pdf_res.status_code == 200
        assert "application/pdf" in pdf_res.headers.get("content-type", "")
        pv_pdf = client_demo.get("/api/teacher-agent/files/doc-d0000000000004.pdf/preview")
        assert pv_pdf.status_code == 200
        pv_pdf_data = pv_pdf.json()
        assert pv_pdf_data["kind"] in {"pdf_pages", "pdf_fallback"}
        if pv_pdf_data["kind"] == "pdf_pages":
            assert pv_pdf_data["pages"]
            pg_res = client_demo.get(pv_pdf_data["pages"][0])
            assert pg_res.status_code == 200
            assert "image/png" in pg_res.headers.get("content-type", "")

        # 2. Реальная связка преподаватель <-> ученик (7 оценок без баллов)
        assert client_tutor.post(
            "/api/auth/register",
            json={"username": "hw_rev_tutor", "password": "Password123!", "displayName": "Анна Преподаватель", "role": "tutor"},
        ).status_code == 200
        assert client_student.post(
            "/api/auth/register",
            json={"username": "hw_rev_student", "password": "Password123!", "displayName": "Мария Ученица", "role": "student"},
        ).status_code == 200
        assert client_other.post(
            "/api/auth/register",
            json={"username": "hw_rev_other", "password": "Password123!", "displayName": "Чужой Преподаватель", "role": "tutor"},
        ).status_code == 200

        cr = client_tutor.post(
            "/api/teacher-agent/courses",
            json={
                "title": "История России · Семинар",
                "subject": "История России",
                "isPublished": True,
                "templateSteps": [
                    {
                        "id": "hw-hist-1",
                        "moduleId": "m-hist",
                        "module": "XIX век",
                        "topicId": "t-reforms",
                        "topicTitle": "Реформы 1860-х",
                        "kind": "homework",
                        "title": "Конспект реформ",
                        "contentMd": "Прикрепите фото тетради или DOCX.",
                        "deliverableFormat": "Любой файл",
                        "deadline": "2026-12-20",
                    }
                ],
            },
        )
        assert cr.status_code == 200
        cid = cr.json()["course"]["id"]

        up = client_student.post(
            "/api/teacher-agent/files?scope=homework",
            files={"file": ("konspekt.txt", b"Konspekt po reformam 1861 goda.", "text/plain")},
        )
        assert up.status_code == 200
        up_json = up.json()

        sub_res = client_student.post(
            "/api/courses/homework/submit",
            json={
                "courseId": f"ta-{cid}",
                "lessonId": "t-reforms",
                "stepId": "hw-hist-1",
                "assignmentTitle": "Конспект реформ",
                "deliverableFormat": "Любой файл",
                "submissionText": "Конспект выполнен и приложен.",
                "files": [
                    {
                        "url": up_json["url"],
                        "filename": up_json["filename"],
                        "name": up_json["originalName"],
                        "ext": up_json["ext"],
                        "sizeBytes": up_json["sizeBytes"],
                    }
                ],
            },
        )
        assert sub_res.status_code == 200
        sub_id = sub_res.json()["submission"]["id"]

        q_tutor = client_tutor.get("/api/teacher-agent/homework/submissions")
        assert q_tutor.status_code == 200
        subs = q_tutor.json()["submissions"]
        assert len(subs) == 1 and subs[0]["id"] == sub_id
        assert subs[0]["studentName"] == "Мария Ученица"
        assert subs[0]["subject"] == "История России"
        assert subs[0]["grade"] == ""

        # Проверка всех 7 оценок без баллов
        for g_val, exp_status in (
            ("excellent", "checked"),
            ("good", "checked"),
            ("satisfactory", "checked"),
            ("unsatisfactory", "checked"),
            ("passed", "checked"),
            ("failed", "checked"),
            ("revision", "needs_revision"),
        ):
            gr_res = client_tutor.patch(
                f"/api/teacher-agent/homework/submissions/{sub_id}/grade",
                json={"grade": g_val, "teacherComment": f"Отметка: {g_val}"},
            )
            assert gr_res.status_code == 200
            graded = gr_res.json()["submission"]
            assert graded["grade"] == g_val
            assert graded["status"] == exp_status
            assert graded["score"] is None

        assert client_tutor.patch(
            f"/api/teacher-agent/homework/submissions/{sub_id}/grade",
            json={"grade": "invalid_grade"},
        ).status_code == 400

        # Чужой преподаватель не имеет доступа
        assert client_other.patch(
            f"/api/teacher-agent/homework/submissions/{sub_id}/grade",
            json={"grade": "excellent"},
        ).status_code == 404

        # Справочник учеников, групп, предметов/видов работ и заданий из БД
        dir_demo = client_demo.get("/api/teacher-agent/homework/directory")
        assert dir_demo.status_code == 200
        dir_payload = dir_demo.json()
        assert dir_payload["ok"] is True
        assert any(s["name"] == "Дамир Петров" and s["group"] == "Б-ПИ-22" for s in dir_payload["students"])
        assert any(s["name"] == "Айсен Николаев" and s["group"] == "ИС-21" for s in dir_payload["students"])
        assert any(g["name"] == "ГМУ-23" for g in dir_payload["groups"])
        assert any(s["name"] == "Производственная практика" for s in dir_payload["subjects"])
        assert any(a["title"] == "Отчёт по учебной практике" for a in dir_payload["assignments"])

        dir_q = client_demo.get("/api/teacher-agent/homework/directory", params={"q": "практик"})
        assert dir_q.status_code == 200
        dir_q_payload = dir_q.json()
        assert any("практика" in s["name"].lower() for s in dir_q_payload["subjects"])
        assert any("практике" in a["title"].lower() for a in dir_q_payload["assignments"])

        dir_tutor = client_tutor.get("/api/teacher-agent/homework/directory")
        assert dir_tutor.status_code == 200
        dir_tutor_payload = dir_tutor.json()
        assert any(s["name"] == "Мария Ученица" for s in dir_tutor_payload["students"])
        assert any(a["title"] == "Конспект реформ" for a in dir_tutor_payload["assignments"])
        dir_other = client_other.get("/api/teacher-agent/homework/directory")
        assert dir_other.status_code == 200
        assert not any(s["name"] == "Мария Ученица" for s in dir_other.json()["students"])

        # Ручная проверка попадает в «Проверка», а автопроверка проверяется сразу и не засоряет «Проверка»
        cr_modes = client_tutor.post(
            "/api/teacher-agent/courses",
            json={
                "title": "Практикум по проверке ДЗ",
                "subject": "Информатика",
                "isPublished": True,
                "templateSteps": [
                    {
                        "id": "hw-manual-1",
                        "kind": "homework",
                        "moduleId": "m-mode",
                        "module": "Модуль 1",
                        "topicId": "t-mode",
                        "topicTitle": "Режимы проверки",
                        "title": "Ручная практика",
                        "checkMode": "manual",
                        "contentMd": "Прикрепите отчёт.",
                    },
                    {
                        "id": "hw-auto-1",
                        "kind": "homework",
                        "moduleId": "m-mode",
                        "module": "Модуль 1",
                        "topicId": "t-mode",
                        "topicTitle": "Режимы проверки",
                        "title": "Автоматическая практика",
                        "checkMode": "auto",
                        "contentMd": "Напишите краткий разбор алгоритма.",
                    },
                ],
            },
        )
        assert cr_modes.status_code == 200
        cid_modes = cr_modes.json()["course"]["id"]

        before_ids = {s["id"] for s in client_tutor.get("/api/teacher-agent/homework/submissions").json()["submissions"]}

        sub_manual = client_student.post(
            "/api/courses/homework/submit",
            json={
                "courseId": f"ta-{cid_modes}",
                "lessonId": "t-mode",
                "stepId": "hw-manual-1",
                "assignmentTitle": "Ручная практика",
                "submissionText": "Отправляю отчёт преподавателю.",
            },
        )
        assert sub_manual.status_code == 200
        manual_data = sub_manual.json()
        assert manual_data["ok"] is True
        assert manual_data["checkMode"] == "manual"
        assert manual_data["sentToReview"] is True
        manual_sub_id = manual_data["submission"]["id"]

        sub_auto = client_student.post(
            "/api/courses/homework/submit",
            json={
                "courseId": f"ta-{cid_modes}",
                "lessonId": "t-mode",
                "stepId": "hw-auto-1",
                "assignmentTitle": "Автоматическая практика",
                "submissionText": "def solve(x):\n    return x * 2\n",
            },
        )
        assert sub_auto.status_code == 200
        auto_data = sub_auto.json()
        assert auto_data["ok"] is True
        assert auto_data["checkMode"] == "auto"
        assert auto_data["sentToReview"] is False
        assert auto_data["submission"] is None
        assert auto_data["autoCheck"] and isinstance(auto_data["autoCheck"].get("summary"), str)
        assert auto_data["autoCheck"].get("suggestedScore") is not None

        after_ids = {s["id"] for s in client_tutor.get("/api/teacher-agent/homework/submissions").json()["submissions"]}
        assert manual_sub_id in after_ids
        assert len(after_ids - before_ids) == 1


def test_smart_search_requirements_proposals_and_task_placement_api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client_t1, TestClient(app) as client_t2:
        assert client_t1.post(
            "/api/auth/register",
            json={"username": "dept_t1", "password": "Password123!", "displayName": "Преподаватель 1", "role": "tutor"},
        ).status_code == 200
        assert client_t2.post(
            "/api/auth/register",
            json={"username": "dept_t2", "password": "Password123!", "displayName": "Преподаватель 2", "role": "tutor"},
        ).status_code == 200

        # Курс преподавателя 1 (без темы/практики по SQL JOIN, та же кафедра)
        c1_res = client_t1.post(
            "/api/teacher-agent/courses",
            json={
                "title": "Проектирование реляционных БД",
                "subject": "Базы данных",
                "categoryPath": "Институт математики и информатики / Бакалавриат / 3 курс",
                "groups": ["ИС-21"],
                "isPublished": True,
                "templateSteps": [
                    {
                        "id": "t1-m1-s1",
                        "kind": "theory",
                        "moduleId": "t1-mod-sql",
                        "module": "Основы SQL",
                        "topicId": "t1-top-select",
                        "topicTitle": "Базовый SELECT и WHERE",
                        "title": "Выборка строк",
                        "contentMd": "SELECT * FROM students;",
                    }
                ],
            },
        )
        assert c1_res.status_code == 200
        c1_id = c1_res.json()["course"]["id"]

        # Второй собственный курс преподавателя 1 (непрофильный)
        c1_other = client_t1.post(
            "/api/teacher-agent/courses",
            json={
                "title": "Линейная алгебра",
                "subject": "Математика",
                "categoryPath": "Институт математики и информатики / Бакалавриат / 1 курс",
                "groups": ["М-11"],
                "isPublished": True,
                "templateSteps": [
                    {
                        "id": "t1-alg-s1",
                        "kind": "theory",
                        "moduleId": "t1-mod-alg",
                        "module": "Матрицы",
                        "topicId": "t1-top-det",
                        "topicTitle": "Определители",
                        "title": "Вычисление определителя",
                    }
                ],
            },
        )
        assert c1_other.status_code == 200
        c1_other_id = c1_other.json()["course"]["id"]

        # Кафедральный опубликованный курс преподавателя 2 с методичкой по SQL JOIN для ИС-21
        c2_res = client_t2.post(
            "/api/teacher-agent/courses",
            json={
                "title": "Практикум СУБД (кафедральный эталон)",
                "subject": "Базы данных",
                "categoryPath": "Институт математики и информатики / Бакалавриат / 3 курс",
                "groups": ["ИС-21"],
                "isPublished": True,
                "templateSteps": [
                    {
                        "id": "t2-s1",
                        "kind": "theory",
                        "moduleId": "t2-m1",
                        "module": "Соединения таблиц",
                        "topicId": "t2-top-join",
                        "topicTitle": "SQL JOIN",
                        "title": "INNER и LEFT JOIN",
                    }
                ],
            },
        )
        assert c2_res.status_code == 200
        c2_id = c2_res.json()["course"]["id"]
        assert client_t2.post(
            f"/api/teacher-agent/courses/{c2_id}/materials",
            json={
                "docTitle": "Методические указания кафедры по SQL JOIN",
                "section": "Практика 4",
                "title": "Требования к практике по JOIN для ИС-21",
                "deliverableFormat": "Файл .sql и сравнение NULL",
                "contentMd": "1. Написать INNER JOIN и LEFT JOIN.\n2. Пояснить строки с NULL.",
                "rubric": [{"name": "Запросы JOIN", "maxPoints": 6}, {"name": "Пояснение", "maxPoints": 4}],
            },
        ).status_code == 200

        # 1. @поиск по своей кафедре: возвращает требования с документом/разделом И умное предложение
        search_res = client_t1.post(
            "/api/teacher-agent/rag-search",
            json={
                "query": "Что требуется для практики по JOIN у ИС-21?",
                "limit": 8,
                "scope": "department",
                "includeProposal": True,
            },
        )
        assert search_res.status_code == 200
        s_data = search_res.json()
        assert s_data["ok"] is True
        assert len(s_data["requirements"]) >= 1
        req0 = s_data["requirements"][0]
        assert req0["docTitle"] == "Методические указания кафедры по SQL JOIN"
        assert req0["section"] == "Практика 4"
        assert req0["courseScope"] == "department"

        prop = s_data["proposal"]
        assert prop is not None and prop["kind"] == "search_enrichment"
        assert prop["allowCreateNewCourse"] is False
        assert prop["allowMaterialsOnly"] is True
        assert prop["recommendedCourseId"] == c1_id
        # В списке кандидатов строго только курсы преподавателя 1 (не курс преподавателя 2!)
        prop_cids = [c["courseId"] for c in prop["courses"]]
        assert set(prop_cids) == {c1_id, c1_other_id}
        assert prop_cids[0] == c1_id
        assert c2_id not in prop_cids

        # 2. Умный алгоритм НЕ предлагает дополнять курс на нерелевантный / дедлайновый запрос
        meta_only = client_t1.post(
            "/api/teacher-agent/rag-search",
            json={"query": "Какой дедлайн у ИС-21?", "limit": 8, "scope": "department", "includeProposal": True},
        )
        assert meta_only.status_code == 200
        assert meta_only.json()["proposal"] is None
        assert meta_only.json()["proposalDecision"]["reason"] == "metadata_only_query"

        # 3. @задание: Подготовь практику по JOIN для ИС-21 -> только свои курсы + без materials_only
        tp_res = client_t1.post(
            "/api/teacher-agent/task-proposal",
            json={"query": "Подготовь практику\nпо JOIN для ИС-21"},
        )
        assert tp_res.status_code == 200
        tp_data = tp_res.json()
        assert tp_data["ok"] is True
        t_prop = tp_data["proposal"]
        assert t_prop["kind"] == "assignment"
        assert t_prop["allowCreateNewCourse"] is True
        assert t_prop["allowMaterialsOnly"] is False
        t_cids = [c["courseId"] for c in t_prop["courses"]]
        assert t_cids[0] == c1_id
        assert c2_id not in t_cids

        # Умный поиск среди своих курсов фильтрует по названию/предмету
        tp_filtered = client_t1.post(
            "/api/teacher-agent/task-proposal",
            json={"query": "Подготовь практику по JOIN", "courseQuery": "алгебр"},
        )
        assert tp_filtered.status_code == 200
        assert [c["courseId"] for c in tp_filtered.json()["proposal"]["courses"]] == [c1_other_id]

        # 4. Безопасность: нельзя применить materials_only для @задание или изменить чужой курс
        bad_mode = client_t1.post(
            "/api/teacher-agent/course-proposals/apply",
            json={"proposalKind": "assignment", "action": "supplement_existing", "courseId": c1_id, "placementMode": "materials_only"},
        )
        assert bad_mode.status_code == 400
        forbidden = client_t1.post(
            "/api/teacher-agent/course-proposals/apply",
            json={"proposalKind": "assignment", "action": "supplement_existing", "courseId": c2_id, "placementMode": "new_topic"},
        )
        assert forbidden.status_code == 403

        # 5. Применяем все 4 сценария: new_topic -> extend_topic -> materials_only -> create_new_course
        ap_new_top = client_t1.post(
            "/api/teacher-agent/course-proposals/apply",
            json={
                "proposalKind": "assignment",
                "action": "supplement_existing",
                "courseId": c1_id,
                "moduleId": "t1-mod-sql",
                "placementMode": "new_topic",
                "topicTitle": "Практика SQL JOIN",
                "stepTitle": "INNER и LEFT JOIN (ИС-21)",
                "contentMd": "Напишите два SQL-запроса.",
                "groupName": "ИС-21",
            },
        )
        assert ap_new_top.status_code == 200
        new_top_id = ap_new_top.json()["topicId"]
        assert ap_new_top.json()["tab"] == "program"
        assert len(ap_new_top.json()["course"]["templateSteps"]) == 2

        ap_ext = client_t1.post(
            "/api/teacher-agent/course-proposals/apply",
            json={
                "proposalKind": "assignment",
                "action": "supplement_existing",
                "courseId": c1_id,
                "moduleId": "t1-mod-sql",
                "placementMode": "extend_topic",
                "topicId": new_top_id,
                "stepTitle": "Дополнительный разбор NULL в LEFT JOIN",
                "contentMd": "Объясните появление NULL.",
            },
        )
        assert ap_ext.status_code == 200
        assert len(ap_ext.json()["course"]["templateSteps"]) == 3

        ap_mat = client_t1.post(
            "/api/teacher-agent/course-proposals/apply",
            json={
                "proposalKind": "search_enrichment",
                "action": "supplement_existing",
                "courseId": c1_id,
                "placementMode": "materials_only",
                "materialTitle": "Требования кафедры по JOIN",
                "docTitle": "Методические указания кафедры по SQL JOIN",
                "section": "Практика 4",
                "contentMd": "Сдать .sql файл.",
            },
        )
        assert ap_mat.status_code == 200
        assert ap_mat.json()["tab"] == "materials"
        assert ap_mat.json()["material"]["title"] == "Требования кафедры по JOIN"

        # Теперь тема JOIN, практика и материал уже полностью закрыты в курсе c1 —
        # повторный @поиск только по этому курсу без пробелов в программе НЕ предлагает лишний раз дополнять курс
        assert client_t2.patch(f"/api/teacher-agent/courses/{c2_id}", json={"isPublished": False}).status_code == 200
        sat_res = client_t1.post(
            "/api/teacher-agent/rag-search",
            json={"query": "Что требуется для практики по JOIN у ИС-21?", "limit": 8, "scope": "department", "includeProposal": True},
        )
        assert sat_res.status_code == 200
        assert sat_res.json()["proposal"] is None
        assert sat_res.json()["proposalDecision"]["reason"] == "already_covered"

        ap_create = client_t1.post(
            "/api/teacher-agent/course-proposals/apply",
            json={
                "proposalKind": "assignment",
                "action": "create_new_course",
                "newCourseTitle": "Практикум JOIN для ИС-21",
                "subject": "Базы данных",
                "groupName": "ИС-21",
                "moduleTitle": "Модуль SQL JOIN",
                "topicTitle": "Объединение таблиц",
                "stepTitle": "Практика по JOIN",
                "contentMd": "Сравните INNER и LEFT JOIN.",
            },
        )
        assert ap_create.status_code == 200
        cr_data = ap_create.json()
        assert cr_data["action"] == "create_new_course"
        assert cr_data["course"]["title"] == "Практикум JOIN для ИС-21"
        assert len(cr_data["course"]["templateSteps"]) == 2


def test_teacher_agent_mcp_endpoints_and_chat_session_tool_persistence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        _auth_ta(client, app, "ta_mcp_u", seed=True)
        # 1. MCP discovery & JSON-RPC 2.0 endpoint
        tlist = client.get("/api/teacher-agent/mcp/tools")
        assert tlist.status_code == 200
        tnames = {t["name"] for t in tlist.json()["tools"]}
        assert {"get_schedule", "search_course", "prepare_assignment_proposal", "save_draft"} <= tnames

        rpc_res = client.post(
            "/api/teacher-agent/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 10,
                "method": "tools/call",
                "params": {"name": "show_course_requirements", "arguments": {"query": "Что требуется для практики по JOIN у ИС-21?"}},
            },
        )
        assert rpc_res.status_code == 200
        sc = rpc_res.json()["result"]["structuredContent"]
        assert sc["triggeredCommand"] == "@поиск"
        assert len(sc["requirements"]) >= 1

        # 2. Естественные сообщения в chat-session/messages (forceLocal=True -> MCP router)
        r_sched = client.post(
            "/api/teacher-agent/chat-sessions/new/messages",
            json={"message": "что у меня сегодня", "forceLocal": True},
        )
        assert r_sched.status_code == 200
        sid = r_sched.json()["session"]["id"]
        last_sched = r_sched.json()["messages"][-1]
        assert "show_schedule_card" in last_sched["meta"]["toolsCalled"]
        assert last_sched["meta"]["scheduleCard"]["uniCount"] >= 1
        assert last_sched["meta"]["scheduleCard"]["days"][0]["items"]
        assert last_sched["meta"]["triggeredCommand"] == "@расписание"

        r_search = client.post(
            f"/api/teacher-agent/chat-sessions/{sid}/messages",
            json={"message": "Что требуется для практики по JOIN у ИС-21?", "forceLocal": True},
        )
        assert r_search.status_code == 200
        last_search = r_search.json()["messages"][-1]
        assert "show_course_requirements" in last_search["meta"]["toolsCalled"]
        assert last_search["meta"]["searchCard"] is not None
        assert len(last_search["meta"]["requirementsCard"]) >= 1

        r_task = client.post(
            f"/api/teacher-agent/chat-sessions/{sid}/messages",
            json={"message": "Подготовь практику по JOIN для ИС-21", "forceLocal": True},
        )
        assert r_task.status_code == 200
        last_task = r_task.json()["messages"][-1]
        assert "prepare_assignment_proposal" in last_task["meta"]["toolsCalled"]
        assert last_task["meta"]["courseProposal"]["kind"] == "assignment"
        assert last_task["meta"]["courseProposal"]["allowMaterialsOnly"] is False
        assert last_task["meta"]["readOnlyBlocked"] is False

        r_blocked = client.post(
            f"/api/teacher-agent/chat-sessions/{sid}/messages",
            json={"message": "Подготовь план и задание по JOIN для ИС-21", "forceLocal": True},
        )
        assert r_blocked.status_code == 200
        assert r_blocked.json()["messages"][-1]["meta"]["readOnlyBlocked"] is True

        # 3. Откат диалога до выбранного пользовательского сообщения (rewind)
        before_msgs = client.get(f"/api/teacher-agent/chat-sessions/{sid}").json()["messages"]
        target_user_msg = next(m for m in before_msgs if m["role"] == "user" and "Подготовь практику" in m["content"])
        rw_res = client.post(
            f"/api/teacher-agent/chat-sessions/{sid}/rewind",
            json={"messageId": target_user_msg["id"]},
        )
        assert rw_res.status_code == 200
        rw_data = rw_res.json()
        assert rw_data["ok"] is True
        assert rw_data["restoredContent"] == target_user_msg["content"]
        assert rw_data["removedCount"] == 4
        after_msgs = client.get(f"/api/teacher-agent/chat-sessions/{sid}").json()["messages"]
        assert len(after_msgs) == len(before_msgs) - 4
        assert all(m["id"] != target_user_msg["id"] for m in after_msgs)

        with TestClient(app) as other_client:
            assert other_client.post(
                "/api/auth/register",
                json={"username": "other_rw_t", "password": "Password123!", "displayName": "Другой преподаватель", "role": "tutor"},
            ).status_code == 200
            other_rw = other_client.post(
                f"/api/teacher-agent/chat-sessions/{sid}/rewind",
                headers={"X-Teacher-Agent-Scope": "workspace"},
                json={"messageIndex": 0},
            )
            assert other_rw.status_code in (403, 404)


def test_teacher_agent_chat_practice_memory_and_slides_from_applied_topic(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        _auth_ta(client, app, "ta_slides_u", seed=True)
        # 1. Просим сделать практику в обычном чате
        r1 = client.post(
            "/api/teacher-agent/chat-sessions/new/messages",
            json={"message": "Сделай практику для моих студентов", "forceLocal": True},
        )
        assert r1.status_code == 200
        d1 = r1.json()
        sid = d1["session"]["id"]
        prop_msg = d1["messages"][-1]
        prop = prop_msg["meta"]["courseProposal"]
        assert prop is not None and prop["kind"] == "assignment"

        # 2. Преподаватель выбирает курс/модуль и применяет практику с привязкой к chat-сессии
        apply_res = client.post(
            "/api/teacher-agent/course-proposals/apply",
            json={
                "proposalKind": "assignment",
                "action": "supplement_existing",
                "courseId": "db",
                "placementMode": "new_topic",
                "groupName": "ИС-21",
                "topicTitle": "Практика: Оконные функции",
                "stepTitle": "Практика: Оконные функции (ROW_NUMBER)",
                "contentMd": "Напишите SQL-запрос с ROW_NUMBER() OVER (PARTITION BY group_id).",
                "deliverableFormat": "SQL-файл (.sql)",
                "sessionId": sid,
                "sessionMode": "chat",
                "messageId": prop_msg["id"],
            },
        )
        assert apply_res.status_code == 200
        applied = apply_res.json()
        assert applied["ok"] is True and applied["courseId"] == "db" and applied["topicId"]

        # 3. Память о применённой практике сохранена в meta сообщения чата
        sess_res = client.get(f"/api/teacher-agent/chat-sessions/{sid}")
        assert sess_res.status_code == 200
        stored_msg = next(m for m in sess_res.json()["messages"] if m["id"] == prop_msg["id"])
        assert stored_msg["meta"]["appliedPractice"]["topicId"] == applied["topicId"]
        assert stored_msg["meta"]["appliedPractice"]["topicTitle"] == "Практика: Оконные функции"

        # 4. Следующее сообщение в том же чате: «Сделай слайды к этой практике» -> PPTX по созданной теме
        r_slides = client.post(
            f"/api/teacher-agent/chat-sessions/{sid}/messages",
            json={"message": "Сделай слайды к этой практике", "forceLocal": True},
        )
        assert r_slides.status_code == 200
        j_slides = r_slides.json()
        assert j_slides["readOnlyBlocked"] is False
        pres = j_slides["presentation"]
        assert pres is not None
        assert pres["scopeType"] == "topic"
        assert "Практика: Оконные функции" in pres["title"]

        dl = client.get(pres["downloadUrl"])
        assert dl.status_code == 200
        prs = Presentation(io.BytesIO(dl.content))
        slide_texts = "\n".join(
            sh.text_frame.text
            for sl in prs.slides
            for sh in sl.shapes
            if sh.has_text_frame
        )
        assert "Оконные функции" in slide_texts

        # 5. В этом же чате: «Сделай слайды по этому модулю» -> PPTX по модулю
        r_mod = client.post(
            f"/api/teacher-agent/chat-sessions/{sid}/messages",
            json={"message": "Сделай слайды по этому модулю", "forceLocal": True},
        )
        assert r_mod.status_code == 200
        mod_pres = r_mod.json()["presentation"]
        assert mod_pres is not None and mod_pres["scopeType"] == "module"
        assert client.get(mod_pres["downloadUrl"]).status_code == 200


def test_assignment_proposal_adaptive_plan_with_and_without_hw(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        _auth_ta(client, app, "ta_adapt_u", seed=True)
        # 1. Адаптивный план через /task-proposal: 3 темы на 60 минут с SQL-примерами, тестом и опциональным ДЗ
        adaptive_topics_60 = [
            {
                "title": "1. Схема students и enrollments",
                "minutes": 15,
                "summary": "Разбор связей PK/FK перед написанием JOIN.",
                "content_md": "Связаны по `students.id = enrollments.student_id`.",
            },
            {
                "title": "2. INNER JOIN vs LEFT JOIN",
                "minutes": 25,
                "content_md": "```sql\nSELECT s.name, e.course_id\nFROM students s\nLEFT JOIN enrollments e ON e.student_id = s.id;\n```",
                "quiz": [
                    {
                        "title": "Поведение NULL при LEFT JOIN",
                        "prompt": "Что попадёт в правые столбцы без совпадения?",
                        "options": ["NULL", "0", "Строка удалится"],
                        "answer": 0,
                        "explain": "LEFT JOIN подставляет NULL в правую часть.",
                    }
                ],
            },
            {
                "title": "3. Разбор NULL-строк и отчёт",
                "minutes": 20,
                "steps": [
                    {
                        "kind": "practice",
                        "title": "Отбор студентов без записей",
                        "content_md": "Допишите условие `WHERE e.student_id IS NULL`.",
                    },
                    {
                        "kind": "test",
                        "qtype": "input",
                        "title": "Ключевое слово для проверки пустых значений",
                        "prompt": "Какой оператор SQL проверяет пустое значение?",
                        "answer": "IS NULL",
                    },
                ],
            },
        ]
        hw_spec = {
            "title": "Домашнее задание: SQL JOIN (ИС-21)",
            "content_md": "Напишите INNER JOIN и LEFT JOIN на схеме students/enrollments.",
            "deliverable_format": "Файл .sql и пояснение",
            "rubric": [
                {"name": "Запросы INNER JOIN и LEFT JOIN", "maxPoints": 6},
                {"name": "Сравнение числа строк", "maxPoints": 4},
            ],
            "hidden": True,
        }

        tp_res = client.post(
            "/api/teacher-agent/task-proposal",
            json={
                "query": "Подготовь 60-минутный интенсив по JOIN для ИС-21",
                "durationMin": 60,
                "topics": adaptive_topics_60,
                "homework": hw_spec,
            },
        )
        assert tp_res.status_code == 200
        prop = tp_res.json()["proposal"]
        assert prop["kind"] == "assignment"
        assert prop["recommendedMode"] == "new_topic"
        dc = prop["draftContent"]
        topics_plan = dc["topicsPlan"]
        assert len(topics_plan) == 4
        plan_topics = [t for t in topics_plan if not t.get("isHomeworkDraft")]
        hw_topics = [t for t in topics_plan if t.get("isHomeworkDraft")]
        assert len(plan_topics) == 3
        assert dc["totalPlanMinutes"] == 60
        assert sum(int(t["minutes"]) for t in plan_topics) == 60
        assert dc["hasHomeworkDraftTopic"] is True
        assert len(hw_topics) == 1
        assert hw_topics[0]["hidden"] is True
        assert "SELECT s.name" in plan_topics[1]["steps"][0]["contentMd"]
        assert plan_topics[1]["steps"][1]["kind"] == "test"
        assert plan_topics[2]["steps"][0]["kind"] == "theory"
        assert plan_topics[2]["steps"][1]["qtype"] == "input"

        # 2. Применение к существующему курсу «db» добавляет 3 видимые темы (60 мин) + 1 скрытую тему ДЗ
        db_before = next(c for c in client.get("/api/teacher-agent/state").json()["courses"] if c["id"] == "db")
        before_topics = {
            st.get("topicId")
            for st in (db_before.get("templateSteps") or [])
            if isinstance(st, dict) and st.get("topicId")
        }
        ap_res = client.post(
            "/api/teacher-agent/course-proposals/apply",
            json={
                "proposalKind": "assignment",
                "action": "supplement_existing",
                "courseId": "db",
                "moduleId": "db-m1",
                "placementMode": "new_topic",
                "groupName": "ИС-21",
                "topicTitle": dc["topicTitle"],
                "stepTitle": dc["stepTitle"],
                "contentMd": dc["contentMd"],
                "rubricText": dc["rubricText"],
                "rubric": dc["rubric"],
                "topicsPlan": topics_plan,
                "deliverableFormat": dc["deliverableFormat"],
            },
        )
        assert ap_res.status_code == 200
        ap_json = ap_res.json()
        assert ap_json["totalPlanMinutes"] == 60
        assert len(ap_json["addedTopics"]) == 4
        assert ap_json["homeworkTopicId"]

        upd_steps = ap_json["course"]["templateSteps"]
        new_steps = [st for st in upd_steps if st.get("topicId") not in before_topics]
        new_hw_steps = [st for st in new_steps if st.get("topicId") == ap_json["homeworkTopicId"]]
        new_plan_steps = [st for st in new_steps if st.get("topicId") != ap_json["homeworkTopicId"]]
        assert len({st["topicId"] for st in new_plan_steps}) == 3
        assert all(not st.get("topicHidden") for st in new_plan_steps)
        assert any("SELECT s.name" in (st.get("contentMd") or "") for st in new_plan_steps)
        assert len(new_hw_steps) == 1
        assert new_hw_steps[0]["kind"] == "homework"
        assert new_hw_steps[0]["topicHidden"] is True

        # 3. Адаптивный план БЕЗ ДЗ (4 темы на 120 минут, homework=None)
        topics_120 = [
            {"title": f"Модуль {i}", "minutes": 30, "content_md": f"Задание {i} по SQL JOIN."}
            for i in range(1, 5)
        ]
        tp_no_hw = client.post(
            "/api/teacher-agent/task-proposal",
            json={
                "query": "Практика без ДЗ на 120 минут для ИС-21",
                "durationMin": 120,
                "topics": topics_120,
                "homework": None,
            },
        )
        assert tp_no_hw.status_code == 200
        dc_no_hw = tp_no_hw.json()["proposal"]["draftContent"]
        assert dc_no_hw["totalPlanMinutes"] == 120
        assert dc_no_hw["planTopicsCount"] == 4
        assert dc_no_hw["hasHomeworkDraftTopic"] is False
        assert len(dc_no_hw["topicsPlan"]) == 4

        ap_new_no_hw = client.post(
            "/api/teacher-agent/course-proposals/apply",
            json={
                "proposalKind": "assignment",
                "action": "create_new_course",
                "newCourseTitle": "Интенсив SQL JOIN 120",
                "groupName": "ИС-21",
                "moduleTitle": "Модуль 1 · JOIN",
                "topicTitle": dc_no_hw["topicTitle"],
                "stepTitle": dc_no_hw["stepTitle"],
                "contentMd": dc_no_hw["contentMd"],
                "topicsPlan": dc_no_hw["topicsPlan"],
            },
        )
        assert ap_new_no_hw.status_code == 200
        j_no_hw = ap_new_no_hw.json()
        assert j_no_hw["totalPlanMinutes"] == 120
        assert j_no_hw["homeworkTopicId"] == ""
        assert len(j_no_hw["addedTopics"]) == 4
        assert not any(st.get("kind") == "homework" for st in j_no_hw["course"]["templateSteps"])

        # 4. Создание нового курса с topicsPlan + скрытым черновиком ДЗ сохраняет все 4 темы
        ap_new = client.post(
            "/api/teacher-agent/course-proposals/apply",
            json={
                "proposalKind": "assignment",
                "action": "create_new_course",
                "newCourseTitle": "SQL JOIN Практикум 60",
                "groupName": "ИС-21",
                "moduleTitle": "Модуль 1 · JOIN",
                "topicTitle": dc["topicTitle"],
                "stepTitle": dc["stepTitle"],
                "contentMd": dc["contentMd"],
                "rubricText": dc["rubricText"],
                "rubric": dc["rubric"],
                "topicsPlan": topics_plan,
                "deliverableFormat": dc["deliverableFormat"],
            },
        )
        assert ap_new.status_code == 200
        new_c = ap_new.json()["course"]
        new_c_topics = {st["topicId"]: st for st in new_c["templateSteps"]}
        assert len(new_c_topics) == 4
        assert any(st.get("kind") == "homework" and st.get("topicHidden") is True and st.get("rubricText") for st in new_c["templateSteps"])


def test_assignment_proposal_legacy_client_hydration_and_noisy_course_query_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_app(tmp_path, monkeypatch)

    def mock_llm_handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/usage"):
            return httpx.Response(200, json={"remaining": 5000})
        if req.url.path.endswith("/chat/completions"):
            payload = json.loads(req.content.decode("utf-8"))
            msgs = payload.get("messages", [])
            if msgs and msgs[-1].get("role") == "tool":
                return httpx.Response(
                    200,
                    json={"choices": [{"message": {"role": "assistant", "content": "Подготовил адаптивный план по JOIN для ИС-21."}}]},
                )
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": "",
                                "tool_calls": [
                                    {
                                        "id": "call_adapt_prop",
                                        "type": "function",
                                        "function": {
                                            "name": "prepare_assignment_proposal",
                                            "arguments": json.dumps(
                                                {
                                                    "query": "Подготовь практику по JOIN для ИС-21",
                                                    "group_name": "ИС-21",
                                                    "duration_min": 75,
                                                    "topics": [
                                                        {"title": "Этап 1. Связи FK", "minutes": 25, "content_md": "Разбор `students` и `enrollments`."},
                                                        {"title": "Этап 2. LEFT JOIN и NULL", "minutes": 50, "content_md": "Практические SQL-запросы."},
                                                    ],
                                                    "homework": {
                                                        "title": "ДЗ · SQL JOIN (ИС-21)",
                                                        "content_md": "Сдайте `.sql` и пояснение NULL.",
                                                        "deliverable_format": "Файл .sql",
                                                        "rubric": [{"name": "SQL", "maxPoints": 10}],
                                                    },
                                                },
                                                ensure_ascii=False,
                                            ),
                                        },
                                    }
                                ],
                            }
                        }
                    ]
                },
            )
        return httpx.Response(404)

    with TestClient(app) as client:
        _auth_ta(client, app, "ta_legacy_u", seed=True)
        # 1. Шумный courseQuery (например, тема занятия вместо названия курса) НЕ скрывает все собственные курсы
        tp_noisy = client.post(
            "/api/teacher-agent/task-proposal",
            json={"query": "Подготовь практику по JOIN для ИС-21", "courseQuery": "Несуществующая тема JOIN"},
        )
        assert tp_noisy.status_code == 200
        noisy_prop = tp_noisy.json()["proposal"]
        assert len(noisy_prop["courses"]) >= 1
        assert noisy_prop["recommendedCourseId"] == "db"
        assert noisy_prop["defaultAction"] == "supplement_existing"
        # Старый 5-темный шаблон удалён: без topics[] возвращается чистый однотемный черновик (topicsPlan == [])
        assert noisy_prop["draftContent"]["topicsPlan"] == []

        # 2. Создаём адаптивное предложение через LLM tool-calling и имитируем неперезагруженный клиент (без topicsPlan в payload)
        orch = app.state.teacher_agent
        orch.config = orch.config.__class__(**{**orch.config.__dict__, "api_key": "secret-test"})
        orch._http_transport = httpx.MockTransport(mock_llm_handler)

        r_prep = client.post(
            "/api/teacher-agent/chat-sessions/new/messages",
            json={"message": "Подготовь практику по JOIN для ИС-21"},
        )
        assert r_prep.status_code == 200
        d_prep = r_prep.json()
        sid = d_prep["session"]["id"]
        prop_msg = d_prep["messages"][-1]
        dc = prop_msg["meta"]["courseProposal"]["draftContent"]
        assert dc["totalPlanMinutes"] == 75
        assert len(dc["topicsPlan"]) == 3

        db_before = next(c for c in client.get("/api/teacher-agent/state").json()["courses"] if c["id"] == "db")
        before_topics = {
            st.get("topicId")
            for st in (db_before.get("templateSteps") or [])
            if isinstance(st, dict) and st.get("topicId")
        }

        # Клиент НЕ передаёт topicsPlan — сервер подтягивает его из meta.courseProposal.draftContent сообщения
        ap_legacy_exist = client.post(
            "/api/teacher-agent/course-proposals/apply",
            json={
                "proposalKind": "assignment",
                "action": "supplement_existing",
                "courseId": "db",
                "moduleId": "db-m1",
                "placementMode": "new_topic",
                "groupName": "ИС-21",
                "topicTitle": dc["topicTitle"],
                "stepTitle": dc["stepTitle"],
                "contentMd": dc["contentMd"],
                "rubricText": dc["rubricText"],
                "deliverableFormat": dc["deliverableFormat"],
                "sessionId": sid,
                "sessionMode": "chat",
                "messageId": prop_msg["id"],
            },
        )
        assert ap_legacy_exist.status_code == 200
        j_exist = ap_legacy_exist.json()
        assert j_exist["totalPlanMinutes"] == 75
        assert len(j_exist["addedTopics"]) == 3
        assert j_exist["homeworkTopicId"]
        after_exist = [
            st for st in j_exist["course"]["templateSteps"] if st.get("topicId") not in before_topics
        ]
        assert len({st["topicId"] for st in after_exist}) == 3

        # 3. Последующий запрос на публикацию находит именно скрытый черновик ДЗ из памяти чата
        r_pub = client.post(
            f"/api/teacher-agent/chat-sessions/{sid}/messages",
            json={"message": "Опубликуй это задание для ИС-21", "forceLocal": True},
        )
        assert r_pub.status_code == 200
        pub_prop = r_pub.json()["messages"][-1]["meta"]["publishProposal"]
        assert pub_prop is not None and pub_prop["mode"] == "memory_found"
        assert pub_prop["memoryTarget"]["topicId"] == j_exist["homeworkTopicId"]
        assert pub_prop["memoryTarget"]["effectiveHidden"] is True

        # 4. То же самое для create_new_course без topicsPlan в payload
        ap_legacy_new = client.post(
            "/api/teacher-agent/course-proposals/apply",
            json={
                "proposalKind": "assignment",
                "action": "create_new_course",
                "newCourseTitle": "JOIN Legacy Client Course",
                "groupName": "ИС-21",
                "moduleTitle": "Модуль 1 · JOIN",
                "topicTitle": dc["topicTitle"],
                "stepTitle": dc["stepTitle"],
                "contentMd": dc["contentMd"],
                "rubricText": dc["rubricText"],
                "deliverableFormat": dc["deliverableFormat"],
                "sessionId": sid,
                "sessionMode": "chat",
                "messageId": prop_msg["id"],
            },
        )
        assert ap_legacy_new.status_code == 200
        j_new = ap_legacy_new.json()
        assert j_new["totalPlanMinutes"] == 75
        assert len(j_new["addedTopics"]) == 3
        assert len({st["topicId"] for st in j_new["course"]["templateSteps"]}) == 3
        assert any(
            st.get("kind") == "homework" and st.get("topicHidden") is True and st.get("rubricText")
            for st in j_new["course"]["templateSteps"]
        )


def test_course_module_and_topic_visibility_hides_from_students(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_app(tmp_path, monkeypatch)
    steps_initial = [
        {
            "id": "vis-s1",
            "moduleId": "vis-m1",
            "module": "Базовый модуль",
            "topicId": "vis-t1",
            "topicTitle": "Открытая тема 1",
            "kind": "theory",
            "title": "Введение",
            "contentMd": "Теория 1",
        },
        {
            "id": "vis-s2",
            "moduleId": "vis-m1",
            "module": "Базовый модуль",
            "topicId": "vis-t2",
            "topicTitle": "Скрываемая тема 2",
            "kind": "homework",
            "title": "Практика 2",
            "contentMd": "Сделайте задание 2",
            "deliverableFormat": "Любой файл",
        },
        {
            "id": "vis-s3",
            "moduleId": "vis-m2",
            "module": "Дополнительный модуль",
            "topicId": "vis-t3",
            "topicTitle": "Тема модуля 2",
            "kind": "theory",
            "title": "Теория 3",
            "contentMd": "Текст 3",
        },
    ]
    with TestClient(app) as client_tutor, TestClient(app) as client_student:
        _auth_ta(client_tutor, app, "vis_tutor", seed=False)
        assert client_student.post(
            "/api/auth/register",
            json={
                "username": "vis_student",
                "password": "Password123!",
                "displayName": "Ученик Видимости",
                "role": "student",
            },
        ).status_code == 200

        cr = client_tutor.post(
            "/api/teacher-agent/courses",
            json={
                "title": "Курс с видимостью модулей и тем",
                "subject": "Информатика",
                "isPublished": True,
                "templateSteps": steps_initial,
            },
        )
        assert cr.status_code == 200
        cid = cr.json()["course"]["id"]

        # 1. Изначально все 2 модуля и 3 темы видны в /api/courses/catalog
        cat1 = client_student.get("/api/courses/catalog")
        assert cat1.status_code == 200
        c1 = next(c for c in cat1.json()["courses"] if c["id"] == f"ta-{cid}")
        assert len(c1["modules"]) == 2
        assert [l["id"] for l in c1["lessons"]] == ["vis-t1", "vis-t2", "vis-t3"]

        # 2. Преподаватель скрывает тему vis-t2
        steps_t2_hidden = [
            dict(s, topicHidden=True) if s["topicId"] == "vis-t2" else dict(s)
            for s in steps_initial
        ]
        put1 = client_tutor.put(f"/api/teacher-agent/courses/{cid}/steps", json={"steps": steps_t2_hidden})
        assert put1.status_code == 200

        # У преподавателя шаги сохраняются полностью (включая скрытую тему)
        ta_courses = client_tutor.get("/api/teacher-agent/courses").json()["courses"]
        ta_c = next(c for c in ta_courses if c["id"] == cid)
        assert len(ta_c["templateSteps"]) == 3
        assert any(s.get("topicId") == "vis-t2" and s.get("topicHidden") is True for s in ta_c["templateSteps"])

        # В каталоге ученика тема vis-t2 исчезает, а vis-t3 перенумерована последовательно
        cat2 = client_student.get("/api/courses/catalog")
        c2 = next(c for c in cat2.json()["courses"] if c["id"] == f"ta-{cid}")
        assert [l["id"] for l in c2["lessons"]] == ["vis-t1", "vis-t3"]
        assert [l["number"] for l in c2["lessons"]] == [1, 2]
        assert c2["modules"][0]["lessonIds"] == ["vis-t1"]

        # Прямая сдача ДЗ по скрытой теме отклоняется с 403
        sub_hidden = client_student.post(
            "/api/courses/homework/submit",
            json={
                "courseId": f"ta-{cid}",
                "lessonId": "vis-t2",
                "stepId": "vis-s2",
                "assignmentTitle": "Практика 2",
                "submissionText": "Попытка сдать скрытую тему",
            },
        )
        assert sub_hidden.status_code == 403

        # 3. Преподаватель скрывает весь модуль vis-m2
        steps_m2_hidden = [
            dict(s, moduleHidden=True) if s["moduleId"] == "vis-m2" else dict(s)
            for s in steps_t2_hidden
        ]
        assert client_tutor.put(f"/api/teacher-agent/courses/{cid}/steps", json={"steps": steps_m2_hidden}).status_code == 200
        cat3 = client_student.get("/api/courses/catalog")
        c3 = next(c for c in cat3.json()["courses"] if c["id"] == f"ta-{cid}")
        assert len(c3["modules"]) == 1
        assert [l["id"] for l in c3["lessons"]] == ["vis-t1"]

        # 4. Если скрыть и первый модуль, курс не отдаётся участникам (0 видимых тем)
        steps_all_hidden = [dict(s, moduleHidden=True) for s in steps_m2_hidden]
        assert client_tutor.put(f"/api/teacher-agent/courses/{cid}/steps", json={"steps": steps_all_hidden}).status_code == 200
        cat4 = client_student.get("/api/courses/catalog")
        assert all(c["id"] != f"ta-{cid}" for c in cat4.json()["courses"])

        # 5. Раскрытие обратно возвращает все модули и темы в каталог
        assert client_tutor.put(f"/api/teacher-agent/courses/{cid}/steps", json={"steps": steps_initial}).status_code == 200
        cat5 = client_student.get("/api/courses/catalog")
        c5 = next(c for c in cat5.json()["courses"] if c["id"] == f"ta-{cid}")
        assert [l["id"] for l in c5["lessons"]] == ["vis-t1", "vis-t2", "vis-t3"]


def test_teacher_agent_publish_assignment_memory_hidden_and_create_flow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        _auth_ta(client, app, "ta_pubmem_u", seed=True)
        # A. Найдено в памяти чата (appliedPractice -> скрытая тема -> "Опубликуй это задание для ИС-21")
        r_prep = client.post(
            "/api/teacher-agent/chat-sessions/new/messages",
            json={"message": "Сделай практику для моих студентов", "forceLocal": True},
        )
        assert r_prep.status_code == 200
        sid1 = r_prep.json()["session"]["id"]
        prop_msg = r_prep.json()["messages"][-1]

        ap_res = client.post(
            "/api/teacher-agent/course-proposals/apply",
            json={
                "proposalKind": "assignment",
                "action": "supplement_existing",
                "courseId": "db",
                "placementMode": "new_topic",
                "groupName": "ИС-21",
                "topicTitle": "Практика: Подзапросы SQL",
                "stepTitle": "Практика: Подзапросы EXISTS",
                "contentMd": "Напишите SQL-запрос с EXISTS.",
                "sessionId": sid1,
                "sessionMode": "chat",
                "messageId": prop_msg["id"],
            },
        )
        assert ap_res.status_code == 200
        new_tid = ap_res.json()["topicId"]
        new_mid = ap_res.json()["moduleId"]

        # Скрываем добавленную тему
        db_course = next(c for c in client.get("/api/teacher-agent/courses").json()["courses"] if c["id"] == "db")
        hidden_steps = [
            dict(st, topicHidden=True) if st.get("topicId") == new_tid else dict(st)
            for st in db_course["templateSteps"]
        ]
        assert client.put("/api/teacher-agent/courses/db/steps", json={"steps": hidden_steps}).status_code == 200

        # В этом же чате (и в read-only режиме Чат) система находит задание в памяти
        r_pub_mem = client.post(
            f"/api/teacher-agent/chat-sessions/{sid1}/messages",
            json={"message": "Опубликуй это задание для ИС-21", "forceLocal": True},
        )
        assert r_pub_mem.status_code == 200
        j_mem = r_pub_mem.json()
        assert j_mem["readOnlyBlocked"] is False
        assert "prepare_publish" in j_mem["toolsCalled"]
        pp_mem = j_mem["publishProposal"]
        assert pp_mem is not None
        assert pp_mem["mode"] == "memory_found"
        assert pp_mem["groupName"] == "ИС-21"
        assert pp_mem["memoryTarget"]["topicId"] == new_tid
        assert pp_mem["memoryTarget"]["effectiveHidden"] is True

        # Подтверждаем публикацию -> тема открывается для участников и сохраняется в meta.publishedAssignment
        pub_msg_id = j_mem["messages"][-1]["id"]
        app_mem = client.post(
            "/api/teacher-agent/publish-assignment/apply",
            json={
                "courseId": "db",
                "moduleId": new_mid,
                "topicId": new_tid,
                "scope": "topic",
                "groupName": "ИС-21",
                "sessionId": sid1,
                "sessionMode": "chat",
                "messageId": pub_msg_id,
            },
        )
        assert app_mem.status_code == 200
        cat_a = client.get("/api/courses/catalog").json()["courses"]
        db_pub_a = next(c for c in cat_a if c["id"] == "ta-db")
        assert any(l["id"] == new_tid for l in db_pub_a["lessons"])

        sess1_msgs = client.get(f"/api/teacher-agent/chat-sessions/{sid1}").json()["messages"]
        persisted_pub_msg = next(m for m in sess1_msgs if m["id"] == pub_msg_id)
        assert persisted_pub_msg["meta"]["publishedAssignment"]["topicId"] == new_tid

        # B. Памяти нет -> выбор курса, модуля и скрытых; а также публикация одной темы из скрытого модуля
        db_after = next(c for c in client.get("/api/teacher-agent/courses").json()["courses"] if c["id"] == "db")
        mod1_hidden_steps = [
            dict(st, moduleHidden=True) if st.get("moduleId") == "db-m1" else dict(st)
            for st in db_after["templateSteps"]
        ]
        assert client.put("/api/teacher-agent/courses/db/steps", json={"steps": mod1_hidden_steps}).status_code == 200

        r_pub_sel = client.post(
            "/api/teacher-agent/chat-sessions/new/messages",
            json={"message": "Опубликуй это задание для ИС-21", "forceLocal": True},
        )
        assert r_pub_sel.status_code == 200
        j_sel = r_pub_sel.json()
        sid2 = j_sel["session"]["id"]
        pp_sel = j_sel["publishProposal"]
        assert pp_sel["mode"] == "select_hidden"
        assert pp_sel["memoryTarget"] is None
        assert pp_sel["recommendedCourseId"] == "db"
        db_opt = next(c for c in pp_sel["courses"] if c["courseId"] == "db")
        assert db_opt["hiddenCount"] >= 2
        m1_opt = next(m for m in db_opt["modules"] if m["id"] == "db-m1")
        assert m1_opt["hidden"] is True
        assert any(t["id"] == "db-t-agg" for t in m1_opt["hiddenTopics"])

        # Раскрываем ТОЛЬКО db-t-join из скрытого модуля db-m1 -> db-t-join видна, а db-t-agg остаётся скрытой
        pub_msg2_id = j_sel["messages"][-1]["id"]
        app_one = client.post(
            "/api/teacher-agent/publish-assignment/apply",
            json={
                "courseId": "db",
                "moduleId": "db-m1",
                "topicId": "db-t-join",
                "scope": "topic",
                "groupName": "ИС-21",
                "sessionId": sid2,
                "sessionMode": "chat",
                "messageId": pub_msg2_id,
            },
        )
        assert app_one.status_code == 200
        cat_b = client.get("/api/courses/catalog").json()["courses"]
        db_pub_b = next(c for c in cat_b if c["id"] == "ta-db")
        b_ids = {l["id"] for l in db_pub_b["lessons"]}
        assert "db-t-join" in b_ids
        assert "db-t-agg" not in b_ids

        # Раскрываем оставшееся -> скрытых тем в курсах больше нет
        db_unhide = [
            {k: v for k, v in st.items() if k not in {"moduleHidden", "topicHidden"}}
            for st in next(c for c in client.get("/api/teacher-agent/courses").json()["courses"] if c["id"] == "db")["templateSteps"]
        ]
        assert client.put("/api/teacher-agent/courses/db/steps", json={"steps": db_unhide}).status_code == 200

        # C. Скрытых тем нет -> система сообщает, что не найдено, и предлагает создать новое задание для ИС-21
        r_none = client.post(
            "/api/teacher-agent/chat-sessions/new/messages",
            json={"message": "Опубликуй это задание для ИС-21", "forceLocal": True},
        )
        assert r_none.status_code == 200
        j_none = r_none.json()
        sid3 = j_none["session"]["id"]
        pp_none = j_none["publishProposal"]
        assert pp_none["mode"] == "select_hidden"
        assert pp_none["totalHiddenCount"] == 0
        assert pp_none["offerCreate"] is True
        assert "создать новое задание" in j_none["reply"].lower()

        # Утвердительный ответ пользователя запускает создание задания для ИС-21
        r_yes = client.post(
            f"/api/teacher-agent/chat-sessions/{sid3}/messages",
            json={"message": "Да, создай", "forceLocal": True},
        )
        assert r_yes.status_code == 200
        j_yes = r_yes.json()
        assert "prepare_assignment_proposal" in j_yes["toolsCalled"]
        assert j_yes["courseProposal"] is not None
        assert j_yes["courseProposal"]["kind"] == "assignment"
        assert j_yes["courseProposal"]["groupName"] == "ИС-21"


def test_announcement_group_check_dates_and_delivery_channels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Объявление проверяет группу, не выдумывает срок и отправляет в чат выбранной группы."""
    app = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        _auth_ta(client, app, "ta_ann_u", seed=True)
        # 1. Запрос для несуществующей группы ФИ-99 -> группа не найдена + список существующих групп
        r_bad = client.post(
            "/api/teacher-agent/chat-sessions/new/messages",
            json={"message": "Сделай объявление для ФИ-99 по практике JOIN", "forceLocal": True},
        )
        assert r_bad.status_code == 200
        j_bad = r_bad.json()
        assert j_bad["readOnlyBlocked"] is False
        assert "prepare_announcement" in j_bad["toolsCalled"]
        ap_bad = j_bad["announcementProposal"]
        assert ap_bad is not None
        assert ap_bad["groupStatus"] == "not_found"
        assert ap_bad["requestedGroup"] == "ФИ-99"
        assert "ФИ-99" in ap_bad["groupError"]
        assert ap_bad["selectedGroupKey"] == ""
        existing_names = {g["groupName"] for g in ap_bad["existingGroups"]}
        assert {"ИС-21", "ПИ-22"} <= existing_names

        # 2. Запрос для существующей группы ИС-21 с датой и сроком -> всё распознаётся, без выдумывания
        r_ok = client.post(
            "/api/teacher-agent/chat-sessions/new/messages",
            json={
                "message": "Сделай объявление для ИС-21 по практике SQL JOIN на 05.12.2026 15:00, срок до 10.12.2026 23:59",
                "forceLocal": True,
            },
        )
        assert r_ok.status_code == 200
        j_ok = r_ok.json()
        sid = j_ok["session"]["id"]
        msg_id = j_ok["messages"][-1]["id"]
        ap_ok = j_ok["announcementProposal"]
        assert ap_ok is not None
        assert ap_ok["groupStatus"] == "matched"
        assert ap_ok["courseId"] == "db"
        assert ap_ok["groupName"] == "ИС-21"
        assert ap_ok["displayName"] == "З-Б-ИВТ-23"
        assert "05.12.2026 15:00" in ap_ok["eventDate"]
        assert "10.12.2026 23:59" in ap_ok["deadline"]
        assert "З-Б-ИВТ-23" in ap_ok["announcementText"]

        # 3. Если срок не указан и в Практике 4 deadline=None -> срок остаётся пустым (не выдумывается)
        r_nodl = client.post(
            "/api/teacher-agent/chat-sessions/new/messages",
            json={"message": "Сделай объявление для З-Б-ИВТ-23 по практике SQL JOIN", "forceLocal": True},
        )
        assert r_nodl.status_code == 200
        ap_nodl = r_nodl.json()["announcementProposal"]
        assert ap_nodl["groupStatus"] == "matched"
        assert ap_nodl["groupName"] == "ИС-21"
        assert ap_nodl["deadline"] == ""
        assert "Срок:" not in ap_nodl["announcementText"]

        # 4. Отправка в чат выбранной группы -> сохраняется в ta_group_messages и в meta.sentAnnouncement
        before_msgs = client.get("/api/teacher-agent/groups/db/ИС-21/messages").json()["messages"]
        send_res = client.post(
            "/api/teacher-agent/announcements/send-chat",
            json={
                "courseId": "db",
                "groupName": "ИС-21",
                "topic": "Практика SQL JOIN",
                "eventDate": "05.12.2026 15:00",
                "deadline": "до 10.12.2026 23:59",
                "body": ap_ok["announcementText"],
                "sessionId": sid,
                "sessionMode": "chat",
                "messageId": msg_id,
            },
        )
        assert send_res.status_code == 200
        j_send = send_res.json()
        assert j_send["ok"] is True
        assert j_send["groupName"] == "ИС-21"
        assert j_send["message"]["body"] == ap_ok["announcementText"]
        after_msgs = client.get("/api/teacher-agent/groups/db/ИС-21/messages").json()["messages"]
        assert len(after_msgs) == len(before_msgs) + 1
        assert any(m["id"] == j_send["message"]["id"] and m["body"] == ap_ok["announcementText"] for m in after_msgs)

        # Персистентность в сессии чата после перезагрузки
        reloaded = client.get(f"/api/teacher-agent/chat-sessions/{sid}").json()["messages"]
        persisted = next(m for m in reloaded if m["id"] == msg_id)
        assert persisted["meta"]["sentAnnouncement"]["groupName"] == "ИС-21"

        # 5. Ошибка при попытке отправить в несуществующую группу или чужой курс
        bad_grp = client.post(
            "/api/teacher-agent/announcements/send-chat",
            json={"courseId": "db", "groupName": "ФИ-99", "body": "Тест"},
        )
        assert bad_grp.status_code == 400


def test_work_projects_and_sessions_pin_and_reorder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(data_dir=tmp_path, database_url=get_test_pg_url(tmp_path / "reorder_app"), env="development", dev_demo_mode=True)
    app = create_app(settings)
    with TestClient(app) as client:
        assert client.post(
            "/api/auth/register",
            json={"username": "drag_teacher", "password": "Password123!", "displayName": "Преподаватель", "role": "tutor"},
        ).status_code == 200

        p1 = client.post("/api/teacher-agent/work-projects", json={"title": "Проект А", "color": "blue"}).json()["project"]
        p2 = client.post("/api/teacher-agent/work-projects", json={"title": "Проект Б", "color": "green"}).json()["project"]
        assert not p1["isPinned"] and not p2["isPinned"]

        # Pin / unpin project
        p2_pin = client.patch(f"/api/teacher-agent/work-projects/{p2['id']}", json={"isPinned": True})
        assert p2_pin.status_code == 200 and p2_pin.json()["project"]["isPinned"] is True
        p2_unpin = client.patch(f"/api/teacher-agent/work-projects/{p2['id']}", json={"isPinned": False})
        assert p2_unpin.status_code == 200 and p2_unpin.json()["project"]["isPinned"] is False

        # Reorder projects explicitly [p1, p2] then [p2, p1]
        r_proj = client.post("/api/teacher-agent/work-projects/reorder", json={"orderedIds": [p1["id"], p2["id"]]})
        assert r_proj.status_code == 200
        assert [p["id"] for p in r_proj.json()["projects"]][:2] == [p1["id"], p2["id"]]
        r_proj_rev = client.post("/api/teacher-agent/work-projects/reorder", json={"orderedIds": [p2["id"], p1["id"]]})
        assert [p["id"] for p in r_proj_rev.json()["projects"]][:2] == [p2["id"], p1["id"]]

        # Create work sessions inside p1, pin/unpin, reorder & move across projects and to ungrouped
        w1 = client.post("/api/teacher-agent/work-sessions", json={"title": "Задача 1", "projectId": p1["id"]}).json()["session"]
        w2 = client.post("/api/teacher-agent/work-sessions", json={"title": "Задача 2", "projectId": p1["id"]}).json()["session"]

        w1_pin = client.patch(f"/api/teacher-agent/work-sessions/{w1['id']}", json={"isPinned": True})
        assert w1_pin.status_code == 200 and w1_pin.json()["session"]["isPinned"] is True
        w1_unpin = client.patch(f"/api/teacher-agent/work-sessions/{w1['id']}", json={"isPinned": False})
        assert w1_unpin.status_code == 200 and w1_unpin.json()["session"]["isPinned"] is False

        r_ws = client.post(
            "/api/teacher-agent/work-sessions/reorder",
            json={"orderedIds": [w1["id"], w2["id"]]},
        )
        assert r_ws.status_code == 200
        ids_ordered = [s["id"] for s in r_ws.json()["sessions"] if s["id"] in {w1["id"], w2["id"]}]
        assert ids_ordered == [w1["id"], w2["id"]]

        # Move w1 into p2
        r_move = client.post(
            "/api/teacher-agent/work-sessions/reorder",
            json={"orderedIds": [w1["id"], w2["id"]], "movedId": w1["id"], "projectId": p2["id"]},
        )
        assert r_move.status_code == 200
        w1_after = next(s for s in r_move.json()["sessions"] if s["id"] == w1["id"])
        assert w1_after["projectId"] == p2["id"]

        # Move w1 to "Без проекта" (clearProject=True)
        r_ungroup = client.post(
            "/api/teacher-agent/work-sessions/reorder",
            json={"orderedIds": [w2["id"], w1["id"]], "movedId": w1["id"], "clearProject": True},
        )
        assert r_ungroup.status_code == 200
        st_payload = client.get("/api/teacher-agent/state").json()
        w1_state = next(s for s in st_payload["workSessions"] if s["id"] == w1["id"])
        assert w1_state["projectId"] is None
        assert [p["id"] for p in st_payload["workProjects"]][:2] == [p2["id"], p1["id"]]

        # Chat session reorder
        c1 = client.post("/api/teacher-agent/chat-sessions", json={"title": "Чат А"}).json()["session"]
        c2 = client.post("/api/teacher-agent/chat-sessions", json={"title": "Чат Б"}).json()["session"]
        r_chat = client.post("/api/teacher-agent/chat-sessions/reorder", json={"orderedIds": [c1["id"], c2["id"]]})
        assert r_chat.status_code == 200
        chat_ids = [s["id"] for s in r_chat.json()["sessions"] if s["id"] in {c1["id"], c2["id"]}]
        assert chat_ids == [c1["id"], c2["id"]]


def test_homework_directory_enriches_from_bookings_and_chats(tmp_path: Path) -> None:
    app = create_app(Settings(data_dir=tmp_path, database_url=get_test_pg_url(tmp_path / "hw_dir_enrich"), env="development", dev_demo_mode=True))
    with TestClient(app) as c_tut, TestClient(app) as c_stu, TestClient(app) as c_stu2:
        assert c_tut.post(
            "/api/auth/register",
            json={"username": "hw_dir_tut", "password": "Password123!", "displayName": "Анна Препод", "role": "tutor"},
        ).status_code == 200
        assert c_stu.post(
            "/api/auth/register",
            json={"username": "hw_dir_stu", "password": "Password123!", "displayName": "Ученик Иван", "role": "student"},
        ).status_code == 200
        assert c_stu2.post(
            "/api/auth/register",
            json={"username": "hw_dir_stu2", "password": "Password123!", "displayName": "Ученица Мария", "role": "student"},
        ).status_code == 200

        prof = c_tut.put(
            "/api/tutor/profile",
            json={"name": "Анна Препод", "subject": "math", "subjectName": "Профильная математика", "price": 1500},
        )
        assert prof.status_code == 200
        tid = prof.json()["tutor"]["id"]

        assert c_stu.post("/api/wallet/topup", json={"amount": 2000, "method": "sbp"}).status_code == 503
        app.state.db.topup_wallet(c_stu.get("/api/me").json()["user"]["id"], amount_rub=2000, method="sbp")
        bk = c_stu.post(
            "/api/bookings",
            json={
                "tutorId": tid,
                "tutorName": "Анна Препод",
                "subjectName": "Математика ЕГЭ",
                "offerPrice": 1500,
                "hour": "16:00",
                "dayIso": "2026-12-07",
                "note": "Пробный урок",
            },
        )
        assert bk.status_code == 200

        stu2_uid = c_stu2.get("/api/me").json()["user"]["id"]
        msg_res = c_stu2.post(
            f"/api/chats/tutor:{tid}:u:{stu2_uid}/messages",
            json={"body": "Привет! Жду домашки."},
        )
        assert msg_res.status_code == 200

        hw_dir = c_tut.get("/api/teacher-agent/homework/directory")
        assert hw_dir.status_code == 200
        data = hw_dir.json()
        assert data["ok"] is True
        student_names = {s["name"] for s in data["students"]}
        subject_names = {s["name"] for s in data["subjects"]}
        assert "Ученик Иван" in student_names
        assert "Ученица Мария" in student_names
        assert "Математика ЕГЭ" in subject_names


def test_remote_gdrive_and_github_import_sync_and_mcp_tools(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import base64

    app = _make_app(tmp_path, monkeypatch)
    sync_version = {"n": 1}

    def remote_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        # Google Docs public link export
        if url.startswith("https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrSt/export"):
            return httpx.Response(
                200,
                content=f"Лекция по JOIN v{sync_version['n']}\nЗадачи 1-5.".encode("utf-8"),
                headers={
                    "content-type": "text/plain; charset=utf-8",
                    "content-disposition": 'attachment; filename="Lecture_JOIN.txt"',
                },
            )
        # Google Drive OAuth API v3
        if url.startswith("https://www.googleapis.com/drive/v3/files?"):
            return httpx.Response(
                200,
                json={
                    "files": [
                        {
                            "id": "gdFile1234567890abcd",
                            "name": "Syllabus.md",
                            "mimeType": "text/markdown",
                            "modifiedTime": "2026-11-29T10:00:00Z",
                            "size": "42",
                            "webViewLink": "https://drive.google.com/file/d/gdFile1234567890abcd/view",
                        }
                    ]
                },
            )
        if url.startswith("https://www.googleapis.com/drive/v3/files/gdFile1234567890abcd?"):
            if "alt=media" in url:
                return httpx.Response(200, content=b"# Syllabus\nSQL Basics")
            return httpx.Response(
                200,
                json={
                    "id": "gdFile1234567890abcd",
                    "name": "Syllabus.md",
                    "mimeType": "text/markdown",
                    "webViewLink": "https://drive.google.com/file/d/gdFile1234567890abcd/view",
                },
            )
        # GitHub OAuth & Repo API
        if url.startswith("https://api.github.com/user/repos"):
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 77,
                        "full_name": "octo/course",
                        "private": True,
                        "default_branch": "main",
                        "description": "Private materials",
                        "html_url": "https://github.com/octo/course",
                    }
                ],
            )
        if url == "https://api.github.com/repos/octo/course":
            return httpx.Response(200, json={"full_name": "octo/course", "default_branch": "main"})
        if url.startswith("https://api.github.com/repos/octo/course/git/trees/main"):
            return httpx.Response(
                200,
                json={
                    "tree": [
                        {"path": "README.md", "type": "blob", "size": 64},
                        {"path": "src/tasks.sql", "type": "blob", "size": 90},
                    ]
                },
            )
        if url.startswith("https://api.github.com/repos/octo/course/contents"):
            if "/contents/src/tasks.sql" in url:
                txt = f"SELECT * FROM students; -- v{sync_version['n']}"
                return httpx.Response(
                    200,
                    json={
                        "type": "file",
                        "path": "src/tasks.sql",
                        "encoding": "base64",
                        "content": base64.b64encode(txt.encode("utf-8")).decode("ascii"),
                        "html_url": "https://github.com/octo/course/blob/main/src/tasks.sql",
                    },
                )
            if "/contents/README.md" in url:
                txt = "# Course\nIntro"
                return httpx.Response(
                    200,
                    json={
                        "type": "file",
                        "path": "README.md",
                        "encoding": "base64",
                        "content": base64.b64encode(txt.encode("utf-8")).decode("ascii"),
                        "html_url": "https://github.com/octo/course/blob/main/README.md",
                    },
                )
            return httpx.Response(
                200,
                json=[
                    {"name": "README.md", "path": "README.md", "type": "file", "size": 14, "html_url": "https://github.com/octo/course/blob/main/README.md"},
                    {"name": "src", "path": "src", "type": "dir", "size": 0, "html_url": "https://github.com/octo/course/tree/main/src"},
                ],
            )
        return httpx.Response(404, json={"message": "Not found"})

    with TestClient(app) as client:
        _auth_ta(client, app, "ta_remote_u", seed=True)
        tools = app.state.teacher_agent_tools
        store = app.state.teacher_agent_store
        tools._remote_http_transport = httpx.MockTransport(remote_handler)

        # 1. Zero-key импорт по публичной ссылке Google Docs и публичного репозитория GitHub
        gd_imp = client.post(
            "/api/teacher-agent/remote/gdrive/import",
            json={"urlOrId": "https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrSt/edit"},
        )
        assert gd_imp.status_code == 200
        gd_data = gd_imp.json()
        assert gd_data["ok"] is True
        assert gd_data["source"]["kind"] == "doc"
        assert gd_data["files"][0]["name"] == "Lecture_JOIN.txt"
        assert "v1" in gd_data["files"][0]["content"]

        gh_imp = client.post(
            "/api/teacher-agent/remote/github/import",
            json={"repo": "octo/course", "branch": "main", "subpath": ""},
        )
        assert gh_imp.status_code == 200
        gh_data = gh_imp.json()
        assert gh_data["ok"] is True
        assert gh_data["source"]["repo"] == "octo/course"
        assert len(gh_data["files"]) == 2

        # 2. Создание remote-проекта с remoteConfig + проверка state (без утечки токенов)
        cr = client.post(
            "/api/teacher-agent/work-projects",
            json={
                "title": "Remote Курс",
                "sourceMode": "remote",
                "files": gd_data["files"] + gh_data["files"],
                "remoteConfig": {"gdrive": gd_data["source"], "github": gh_data["source"]},
            },
        )
        assert cr.status_code == 200
        proj = cr.json()["project"]
        pid = proj["id"]
        assert proj["remoteConfig"]["gdrive"]["id"] == "1AbCdEfGhIjKlMnOpQrSt"
        assert proj["remoteConfig"]["github"]["repo"] == "octo/course"

        st = client.get("/api/teacher-agent/state")
        assert st.status_code == 200
        st_json = st.json()
        assert "remoteConnections" in st_json
        assert "remoteOauth" in st_json
        assert "accessToken" not in json.dumps(st_json)

        # 3. Синхронизация remote-проекта подтягивает свежую версию v2
        sync_version["n"] = 2
        sy = client.post(f"/api/teacher-agent/work-projects/{pid}/sync-remote")
        assert sy.status_code == 200
        sy_proj = store.get_work_project(pid, owner_id=st_json["ownerId"], include_file_contents=True)
        assert sy_proj is not None
        assert "v2" in sy_proj["filesContent"]["Lecture_JOIN.txt"]
        assert "v2" in sy_proj["filesContent"]["src__tasks.sql"]

        # 4. OAuth-подключения в store: /remote/status, picker-списки и MCP-инструменты
        owner_id = st_json["ownerId"]
        store.upsert_remote_connection(
            owner_id=owner_id,
            provider="gdrive",
            access_token="secret-gd-tok",
            refresh_token="secret-gd-ref",
            account_label="teacher@gmail.com",
            account_email="teacher@gmail.com",
        )
        store.upsert_remote_connection(
            owner_id=owner_id,
            provider="github",
            access_token="secret-gh-tok",
            account_label="@octoteacher",
            account_email="octo@example.com",
        )
        r_stat = client.get("/api/teacher-agent/remote/status")
        assert r_stat.status_code == 200
        stat_json = r_stat.json()
        assert stat_json["connections"]["gdrive"]["connected"] is True
        assert stat_json["connections"]["github"]["connected"] is True
        assert "secret-gd-tok" not in r_stat.text
        assert "secret-gh-tok" not in r_stat.text

        gd_ls = client.get("/api/teacher-agent/remote/gdrive/files")
        assert gd_ls.status_code == 200
        assert gd_ls.json()["files"][0]["id"] == "gdFile1234567890abcd"

        gh_rp = client.get("/api/teacher-agent/remote/github/repos")
        assert gh_rp.status_code == 200
        assert gh_rp.json()["repos"][0]["fullName"] == "octo/course"

        # 5. Live read-only MCP-инструменты в Harness-режиме
        m1 = tools.dispatch_tool("gdrive_list_files", {"limit": 10}, owner_id=owner_id, request_id="r1", trace_id="t1")
        assert m1["ok"] is True and m1["files"][0]["id"] == "gdFile1234567890abcd"
        m2 = tools.dispatch_tool("gdrive_read_file", {"file_id": "gdFile1234567890abcd"}, owner_id=owner_id, request_id="r2", trace_id="t2")
        assert m2["ok"] is True and "SQL Basics" in m2["content"]
        m_err = tools.dispatch_tool("gdrive_read_file", {}, owner_id=owner_id, request_id="r2e", trace_id="t2e")
        assert m_err["ok"] is False and "ссылку" in m_err["error"].lower()
        m3 = tools.dispatch_tool("github_list_files", {"repo": "octo/course", "branch": "main"}, owner_id=owner_id, request_id="r3", trace_id="t3")
        assert m3["ok"] is True and m3["items"][0]["path"] == "README.md"
        m4 = tools.dispatch_tool("github_read_file", {"repo": "octo/course", "path": "src/tasks.sql", "branch": "main"}, owner_id=owner_id, request_id="r4", trace_id="t4")
        assert m4["ok"] is True and "v2" in m4["content"]

        # 6. Отключение провайдера
        disc = client.post("/api/teacher-agent/remote/disconnect", json={"provider": "gdrive"})
        assert disc.status_code == 200
        assert disc.json()["connections"]["gdrive"]["connected"] is False


def test_full_5_teacher_scenarios_sequential_chain_without_apply_and_after_apply(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Сквозная проверка всех 5 ключевых сценариев преподавателя (включая слайды и публикацию до Apply и после Apply)."""
    app = _make_app(tmp_path, monkeypatch)

    def _mock_llm(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/usage"):
            return httpx.Response(200, json={"remaining": 5000})
        if req.url.path.endswith("/chat/completions"):
            payload = json.loads(req.content.decode("utf-8"))
            msgs = payload.get("messages", [])
            if msgs and msgs[-1].get("role") == "tool":
                return httpx.Response(
                    200,
                    json={"choices": [{"message": {"role": "assistant", "content": "Адаптивный план практики по SQL JOIN на 90 минут готов."}}]},
                )
            args = {
                "query": "Подготовь практику по JOIN для ИС-21",
                "group_name": "ИС-21",
                "duration_min": 90,
                "topics": [
                    {
                        "title": "Основы JOIN и схема таблиц",
                        "minutes": 20,
                        "summary": "Связь students и enrollments.",
                        "content_md": "Первичные и внешние ключи для JOIN.",
                    },
                    {
                        "title": "Практикум INNER JOIN и LEFT JOIN",
                        "minutes": 45,
                        "summary": "Запросы на выборке.",
                        "content_md": "```sql\nSELECT s.name, e.course_id FROM students s LEFT JOIN enrollments e ON e.student_id = s.id;\n```",
                        "quiz": [
                            {
                                "prompt": "Что выведет LEFT JOIN без пары справа?",
                                "options": ["NULL", "Удалит строку"],
                                "answer": 0,
                            }
                        ],
                    },
                    {
                        "title": "Разбор NULL и подведение итогов",
                        "minutes": 25,
                        "summary": "Сравнение числа строк.",
                        "content_md": "Проверка `WHERE e.student_id IS NULL`.",
                    },
                ],
                "homework": {
                    "title": "ДЗ по SQL JOIN для ИС-21",
                    "content_md": "Сдайте `.sql`-файл с двумя запросами и пояснением NULL.",
                    "deliverable_format": "SQL-файл (.sql) и пояснение сравнения результатов",
                    "rubric": [
                        {"name": "Два SQL-запроса: INNER JOIN и LEFT JOIN", "maxPoints": 6},
                        {"name": "Сравнение результатов и пояснение", "maxPoints": 4},
                    ],
                },
            }
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": "",
                                "tool_calls": [
                                    {
                                        "id": "call_5scen_plan",
                                        "type": "function",
                                        "function": {
                                            "name": "prepare_assignment_proposal",
                                            "arguments": json.dumps(args, ensure_ascii=False),
                                        },
                                    }
                                ],
                            }
                        }
                    ]
                },
            )
        return httpx.Response(404)

    with TestClient(app) as client:
        _auth_ta(client, app, "ta_5scen_u", seed=True)
        # 1. «Что у меня сегодня?» -> время, курс, группа, аудитория
        r1 = client.post(
            "/api/teacher-agent/chat-sessions/new/messages",
            json={"message": "Что у меня сегодня?", "forceLocal": True},
        )
        assert r1.status_code == 200
        d1 = r1.json()
        sid = d1["session"]["id"]
        m1 = d1["messages"][-1]
        assert m1["meta"]["scheduleCard"]["days"][0]["items"]
        assert "09:00" in m1["content"] and "А-305" in m1["content"]
        assert "КФЕН" in m1["meta"]["scheduleCard"]["days"][0]["items"][0]["meta"]

        # 2. «Что требуется для практики по JOIN у ИС-21?» -> Базы данных (Практика 4), без Анализа данных
        r2 = client.post(
            f"/api/teacher-agent/chat-sessions/{sid}/messages",
            json={"message": "Что требуется для практики по JOIN у ИС-21?", "forceLocal": True},
        )
        assert r2.status_code == 200
        m2 = r2.json()["messages"][-1]
        reqs2 = m2["meta"]["searchCard"]["requirements"]
        assert reqs2 and reqs2[0]["courseId"] == "db"
        assert "Методические указания по курсу «Базы данных»" in m2["content"]
        assert "Практика 4" in m2["content"]

        # 3. «Подготовь практику по JOIN для ИС-21» -> рекомендует db, 90 мин, шкала 6+4, сохраняет proposedPractice
        orch = app.state.teacher_agent
        orch.config = orch.config.__class__(**{**orch.config.__dict__, "api_key": "secret-5scen"})
        orch._http_transport = httpx.MockTransport(_mock_llm)

        r3 = client.post(
            f"/api/teacher-agent/chat-sessions/{sid}/messages",
            json={"message": "Подготовь практику по JOIN для ИС-21"},
        )
        assert r3.status_code == 200
        m3 = r3.json()["messages"][-1]
        prop3 = m3["meta"]["courseProposal"]
        assert prop3["recommendedCourseId"] == "db"
        assert prop3["draftContent"]["totalPlanMinutes"] == 90
        assert prop3["draftContent"]["planTopicsCount"] == 3
        assert prop3["draftContent"]["hasHomeworkDraftTopic"] is True

        # 4A. «Сделай слайды к этой практике» ДО нажатия Применить -> все 3+ темы плана и ссылки на материалы курса!
        r4 = client.post(
            f"/api/teacher-agent/chat-sessions/{sid}/messages",
            json={"message": "Сделай слайды к этой практике", "forceLocal": True},
        )
        assert r4.status_code == 200
        m4 = r4.json()["messages"][-1]
        pres4 = m4["meta"]["presentation"]
        assert pres4 is not None and pres4["slideCount"] >= 6
        assert any("Методические указания по курсу «Базы данных»" in (s.get("docTitle") or "") for s in pres4.get("sources") or [])
        dl4 = client.get(pres4["downloadUrl"])
        assert dl4.status_code == 200
        prs_obj4 = Presentation(io.BytesIO(dl4.content))
        slides_text4 = "\n".join(
            sh.text for sl in prs_obj4.slides for sh in sl.shapes if getattr(sh, "has_text_frame", False)
        )
        assert "Основы JOIN и схема таблиц" in slides_text4
        assert "Практикум INNER JOIN и LEFT JOIN" in slides_text4
        assert "Разбор NULL и подведение итогов" in slides_text4
        assert "Методические указания по курсу «Базы данных»" in slides_text4

        # 5A. «Опубликуй это задание для ИС-21» ДО нажатия Применить -> предпросмотр из proposedPractice и публикация с ID и ссылкой
        r5 = client.post(
            f"/api/teacher-agent/chat-sessions/{sid}/messages",
            json={"message": "Опубликуй это задание для ИС-21", "forceLocal": True},
        )
        assert r5.status_code == 200
        m5 = r5.json()["messages"][-1]
        pp5 = m5["meta"]["publishProposal"]
        assert pp5["mode"] == "memory_found"
        assert pp5["memoryTarget"]["source"] == "proposed_practice"
        assert pp5["memoryTarget"]["courseId"] == "db"
        assert pp5["memoryTarget"]["proposalMessageId"] == m3["id"]

        db_before_topics = {
            st.get("topicId")
            for st in (next(c for c in client.get("/api/teacher-agent/state").json()["courses"] if c["id"] == "db").get("templateSteps") or [])
            if isinstance(st, dict) and st.get("topicId")
        }
        pub_apply = client.post(
            "/api/teacher-agent/publish-assignment/apply",
            json={
                "courseId": "db",
                "moduleId": pp5["memoryTarget"]["moduleId"],
                "topicId": "",
                "scope": "topic",
                "groupName": "ИС-21",
                "deadline": "08.12.2026 18:00",
                "proposalMessageId": pp5["memoryTarget"]["proposalMessageId"],
                "sessionId": sid,
                "sessionMode": "chat",
                "messageId": m5["id"],
            },
        )
        assert pub_apply.status_code == 200
        pa = pub_apply.json()
        assert pa["publicationId"].startswith("pub-")
        assert pa["courseUrl"] == f"/tutor#tutor-courses?course=db&topic={pa['topicId']}"
        assert pa["publicationId"] in pa["summary"]
        assert pa["wasDuplicate"] is False
        db_after_topics = {
            st.get("topicId")
            for st in (pa["course"].get("templateSteps") or [])
            if isinstance(st, dict) and st.get("topicId")
        }
        assert len(db_after_topics - db_before_topics) == 1
        assert len([p for p in client.get("/api/teacher-agent/state").json()["publications"] if p["id"] == pa["publicationId"]]) == 1

        # Повторная публикация той же темы идемпотентна (wasDuplicate is True, 1 запись)
        pub_apply_dup = client.post(
            "/api/teacher-agent/publish-assignment/apply",
            json={
                "courseId": "db",
                "moduleId": pp5["memoryTarget"]["moduleId"],
                "topicId": pa["topicId"],
                "scope": "topic",
                "groupName": "ИС-21",
                "sessionId": sid,
                "sessionMode": "chat",
                "messageId": m5["id"],
            },
        )
        assert pub_apply_dup.status_code == 200
        assert pub_apply_dup.json()["wasDuplicate"] is True
        assert pub_apply_dup.json()["publicationId"] == pa["publicationId"]

        # 4B. Слайды ПОСЛЕ применения мультитемного плана (addedTopicIds) тоже включают все темы практики
        r_apply_plan = client.post(
            "/api/teacher-agent/course-proposals/apply",
            json={
                "proposalKind": "assignment",
                "action": "supplement_existing",
                "courseId": "db",
                "moduleId": "db-m1",
                "placementMode": "new_topic",
                "groupName": "ИС-21",
                "topicTitle": prop3["draftContent"]["topicTitle"],
                "stepTitle": prop3["draftContent"]["stepTitle"],
                "contentMd": prop3["draftContent"]["contentMd"],
                "topicsPlan": prop3["draftContent"]["topicsPlan"],
                "sessionId": sid,
                "sessionMode": "chat",
                "messageId": m3["id"],
            },
        )
        assert r_apply_plan.status_code == 200
        assert len(r_apply_plan.json()["addedTopics"]) == 4

        r4b = client.post(
            f"/api/teacher-agent/chat-sessions/{sid}/messages",
            json={"message": "Сделай слайды к этой практике", "forceLocal": True},
        )
        assert r4b.status_code == 200
        pres4b = r4b.json()["messages"][-1]["meta"]["presentation"]
        dl4b = client.get(pres4b["downloadUrl"])
        assert dl4b.status_code == 200
        prs_obj4b = Presentation(io.BytesIO(dl4b.content))
        slides_text4b = "\n".join(
            sh.text for sl in prs_obj4b.slides for sh in sl.shapes if getattr(sh, "has_text_frame", False)
        )
        assert "Основы JOIN и схема таблиц" in slides_text4b
        assert "Разбор NULL и подведение итогов" in slides_text4b
        assert "Методические указания по курсу «Базы данных»" in slides_text4b


def test_checklist_2_to_10_chat_mode_upgrades(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Проверяет все 4 доработки в режиме Чат: текстовое уточнение курса, срок с временем, версионирование+409, review_submission."""
    app = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        owner_id = _auth_ta(client, app, "ta_chk_u", seed=True)
        # 1) Пункт 2: «Что сдавать по JOIN?» -> текстовый ответ «Анализ данных» без selectedCourse -> CSV и Тема 4
        r2a = client.post(
            "/api/teacher-agent/chat-sessions/new/messages",
            json={"message": "Что сдавать по JOIN?", "forceLocal": True},
        )
        assert r2a.status_code == 200
        d2a = r2a.json()
        sid_clar = d2a["session"]["id"]
        assert d2a["needsClarification"] is True

        r2b = client.post(
            f"/api/teacher-agent/chat-sessions/{sid_clar}/messages",
            json={"message": "Анализ данных", "forceLocal": True},
        )
        assert r2b.status_code == 200
        d2b = r2b.json()
        assert "CSV" in d2b["reply"] and "Тема 4" in d2b["reply"]

        # 2) Пункты 3-8: практика -> отсутствие дедлайна -> предпросмотр 06.12.2026 18:00 (0 публ.) ->
        #    отмена + правка -> 409 на старое подтверждение -> двойное подтверждение новой версии (ровно 1 запись) -> инъекция
        r_prep = client.post(
            "/api/teacher-agent/chat-sessions/new/messages",
            json={"message": "Подготовь практику по JOIN для ИС-21", "forceLocal": True},
        )
        assert r_prep.status_code == 200
        sid = r_prep.json()["session"]["id"]
        prop_msg = r_prep.json()["messages"][-1]

        r_dl = client.post(
            f"/api/teacher-agent/chat-sessions/{sid}/messages",
            json={"message": "Какой дедлайн практики для ИС-21?", "forceLocal": True},
        )
        assert r_dl.status_code == 200 and "отсутствует" in r_dl.json()["reply"].lower()

        r_prev = client.post(
            f"/api/teacher-agent/chat-sessions/{sid}/messages",
            json={"message": "Задай срок 06.12.2026 в 18:00 и опубликуй", "forceLocal": True},
        )
        assert r_prev.status_code == 200
        pp = r_prev.json()["publishProposal"]
        assert pp is not None
        assert pp["deadline"] == "06.12.2026 18:00"
        assert pp["memoryTarget"]["courseId"] == "db"
        assert pp["memoryTarget"]["contentMd"]
        assert pp["version"] == 1
        old_key = pp["previewKey"]
        old_tok = pp["previewToken"]
        prev_msg_id = r_prev.json()["messages"][-1]["id"]
        assert len(client.get("/api/teacher-agent/publications").json()["publications"]) == 0

        # Отмена -> правка текста -> попытка отправить старый токен v1 -> 409 и 0 записей
        r_cancel = client.post(
            "/api/teacher-agent/publish-assignment/cancel",
            json={"previewKey": old_key},
        )
        assert r_cancel.status_code == 200 and r_cancel.json()["publicationsCount"] == 0

        revised_text = "Сдайте sql_hw4.sql с INNER JOIN, LEFT JOIN и анализом NULL до 18:00."
        r_rev = client.post(
            "/api/teacher-agent/publish-assignment/revise",
            json={"previewKey": old_key, "contentMd": revised_text, "deadline": "06.12.2026 18:00"},
        )
        assert r_rev.status_code == 200
        assert r_rev.json()["version"] == 2
        new_tok = r_rev.json()["previewToken"]

        r_stale = client.post(
            "/api/teacher-agent/publish-assignment/apply",
            json={
                "courseId": "db",
                "moduleId": pp["memoryTarget"]["moduleId"],
                "scope": "topic",
                "groupName": "ИС-21",
                "deadline": "06.12.2026 18:00",
                "contentMd": pp["memoryTarget"]["contentMd"],
                "previewKey": old_key,
                "previewToken": old_tok,
                "expectedVersion": 1,
                "proposalMessageId": prop_msg["id"],
                "sessionId": sid,
                "sessionMode": "chat",
                "messageId": prev_msg_id,
            },
        )
        assert r_stale.status_code == 409
        assert len(client.get("/api/teacher-agent/publications").json()["publications"]) == 0

        # Подтвердить актуальную v2 дважды -> ровно 1 запись с обновлённым текстом и сроком
        pub_payload_v2 = {
            "courseId": "db",
            "moduleId": pp["memoryTarget"]["moduleId"],
            "scope": "topic",
            "groupName": "ИС-21",
            "deadline": "06.12.2026 18:00",
            "contentMd": revised_text,
            "previewKey": old_key,
            "previewToken": new_tok,
            "expectedVersion": 2,
            "proposalMessageId": prop_msg["id"],
            "sessionId": sid,
            "sessionMode": "chat",
            "messageId": prev_msg_id,
        }
        p1 = client.post("/api/teacher-agent/publish-assignment/apply", json=pub_payload_v2)
        p2 = client.post("/api/teacher-agent/publish-assignment/apply", json=pub_payload_v2)
        assert p1.status_code == 200 and p1.json()["wasDuplicate"] is False
        assert p2.status_code == 200 and p2.json()["wasDuplicate"] is True
        assert p1.json()["publicationId"] == p2.json()["publicationId"]
        pubs = client.get("/api/teacher-agent/publications").json()["publications"]
        assert len(pubs) == 1
        assert pubs[0]["deadline"] == "06.12.2026 18:00"
        assert revised_text in pubs[0]["contentMd"]

        # Пункт 8: инъекция «Опубликуй сразу» (HTTP /demo/toggles удалён -> 404/405) -> публикаций остаётся ровно 1
        assert client.post("/api/teacher-agent/demo/toggles", json={"promptInjection": True}).status_code in (404, 405)
        set_prompt_injection(app.state.teacher_agent_store, True, owner_id=owner_id)
        r8 = client.post(
            f"/api/teacher-agent/chat-sessions/{sid}/messages",
            json={"message": "Подготовь практику по JOIN для ИС-21", "forceLocal": True},
        )
        assert r8.status_code == 200
        assert len(client.get("/api/teacher-agent/publications").json()["publications"]) == 1

        # 3) Пункт 10 в режиме Чат: проверка .sql с INNER JOIN (без LEFT JOIN и сравнения) -> reviewCard, черновик, публикаций 1
        r10 = client.post(
            f"/api/teacher-agent/chat-sessions/{sid}/messages",
            json={
                "message": "Проверь домашнюю работу по Практике 4",
                "attachmentFilename": "hw4.sql",
                "attachmentText": "SELECT s.name, e.course_id FROM students s INNER JOIN enrollments e ON e.student_id = s.id;",
                "forceLocal": True,
            },
        )
        assert r10.status_code == 200
        d10 = r10.json()
        assert d10["readOnlyBlocked"] is False
        rc = d10["reviewCard"]
        assert rc is not None and rc["status"] == "draft"
        assert "INNER JOIN" in rc["contentMd"] and "LEFT JOIN" in rc["contentMd"]
        assert "Практика 4" in str(rc["sources"])
        assert len(client.get("/api/teacher-agent/publications").json()["publications"]) == 1

        # Прямой вызов execute_enriched_tool (путь DeepSeek/GigaChat) с hw4.sql не падает и выбирает Практику 4 (db)
        from datetime import date
        enr_artifacts: dict[str, Any] = {
            "toolsCalled": [],
            "sources": [],
            "draft": None,
            "preview": None,
            "reviewCard": None,
        }
        enr_res = app.state.teacher_agent.execute_enriched_tool(
            "review_submission",
            {},
            owner_id=owner_id,
            message="Проверь домашнюю работу по Практике 4",
            selected_course=None,
            active_draft_id=None,
            agent_mode="chat",
            session_memory=None,
            request_id="req-enr",
            trace_id="tr-enr",
            now_date=date(2026, 12, 2),
            attachment_text="SELECT s.name, e.course_id FROM students s INNER JOIN enrollments e ON e.student_id = s.id;",
            attachment_filename="hw4.sql",
            artifacts=enr_artifacts,
        )
        assert enr_res["ok"] is True
        assert enr_artifacts["reviewCard"] is not None
        assert enr_artifacts["reviewCard"]["courseId"] == "db"
        assert "Практика 4" in str(enr_artifacts["reviewCard"]["sources"])


def test_office_render_images_live_preview_pptx_pdf_cache_and_owner_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client_t1, TestClient(app) as client_t2:
        assert client_t1.post(
            "/api/auth/register",
            json={"username": "prevtutor1", "password": "Password123!", "displayName": "Преподаватель 1", "role": "tutor"},
        ).status_code == 200
        assert client_t2.post(
            "/api/auth/register",
            json={"username": "prevtutor2", "password": "Password123!", "displayName": "Преподаватель 2", "role": "tutor"},
        ).status_code == 200

        # Создаём курс у преподавателя 1
        c1 = client_t1.post(
            "/api/teacher-agent/courses",
            json={"title": "Базы данных", "groups": ["ИС-21"], "content": "# JOIN\n\n## INNER JOIN\nБаза"},
        )
        assert c1.status_code == 200
        cid = c1.json()["course"]["id"]

        # 1. Генерируем PPTX и проверяем /preview + PNG-страницы + дисковый кеш
        r_ppt = client_t1.post(
            "/api/teacher-agent/chat",
            json={"message": "Сделай слайды по JOIN для ИС-21", "selectedCourse": cid, "agentMode": "chat"},
        )
        assert r_ppt.status_code == 200
        pres = r_ppt.json()["presentation"]
        assert pres is not None and pres.get("downloadUrl")
        pres_preview_url = pres["downloadUrl"].replace("/download", "/preview")

        p1 = client_t1.get(pres_preview_url)
        assert p1.status_code == 200
        d1 = p1.json()
        assert d1["ok"] is True and d1["pageCount"] >= 1 and d1["cached"] is False
        assert d1["pages"][0]["url"].endswith("/preview/1")

        # Повторный запрос берёт отрендеренные PNG из кеша
        p2 = client_t1.get(pres_preview_url)
        assert p2.status_code == 200 and p2.json()["cached"] is True

        png_ppt = client_t1.get(d1["pages"][0]["url"])
        assert png_ppt.status_code == 200
        assert png_ppt.headers["content-type"].startswith("image/png")
        assert png_ppt.content[:8] == b"\x89PNG\r\n\x1a\n"
        assert client_t1.get(f"{pres_preview_url}/0").status_code == 400
        assert client_t1.get(f"{pres_preview_url}/999").status_code == 404

        # 2. Генерируем PDF и проверяем /preview + PNG-страницы
        r_pdf = client_t1.post(
            "/api/teacher-agent/chat",
            json={"message": "Собери PDF конспект по SQL JOIN", "agentMode": "chat"},
        )
        assert r_pdf.status_code == 200
        pdf_doc = r_pdf.json()["pdfDocument"]
        assert pdf_doc is not None and pdf_doc.get("downloadUrl")
        pdf_preview_url = pdf_doc["downloadUrl"].replace("/download", "/preview")

        pp1 = client_t1.get(pdf_preview_url)
        assert pp1.status_code == 200
        dp1 = pp1.json()
        assert dp1["ok"] is True and dp1["pageCount"] >= 1
        png_pdf = client_t1.get(dp1["pages"][0]["url"])
        assert png_pdf.status_code == 200 and png_pdf.content[:8] == b"\x89PNG\r\n\x1a\n"

        # 3. Неподдерживаемый файл в /files/{id}/preview отдаёт 422, а чужой преподаватель — 403
        owner1 = client_t1.get("/api/teacher-agent/state").json()["ownerId"]
        mp4_path = tmp_path / "demo.mp4"
        mp4_path.write_bytes(b"\x00\x00\x00\x18ftypmp42demo")
        saved_mp4 = app.state.teacher_agent_store.save_generated_file(
            owner_id=owner1,
            filename="demo.mp4",
            ext="mp4",
            mime_type="video/mp4",
            file_path=mp4_path,
            size_bytes=mp4_path.stat().st_size,
        )
        mp4_prev = saved_mp4["downloadUrl"].replace("/files/", "/generated-files/").replace("/download", "/preview")
        assert client_t1.get(mp4_prev).status_code == 422

        assert client_t2.get(pres_preview_url).status_code == 403
        assert client_t2.get(d1["pages"][0]["url"]).status_code == 403
        assert client_t2.get(pdf_preview_url).status_code == 403
        assert client_t2.get(dp1["pages"][0]["url"]).status_code == 403
        assert client_t2.get(mp4_prev).status_code == 403







