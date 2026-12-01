"""Тесты изолированного хранилища, демо-стенда и инвариантов публикации (Кейс №3, Этап 1)."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.teacher_agent import (
    TeacherAgentStore,
    load_teacher_agent_config,
    seed_demo_stand,
    set_pdf_conflict,
    set_prompt_injection,
    set_schedule_outage,
)
from tests.pg_test_utils import get_test_pg_url


def test_teacher_agent_config_and_demo_seed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dsn = get_test_pg_url(tmp_path / "ta_test")
    monkeypatch.setenv("TEACHER_AGENT_DATABASE_URL", dsn)
    monkeypatch.setenv("TEACHER_AGENT_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("CONTEST_GIGACHAT_API_KEY", raising=False)
    monkeypatch.delenv("GIGACHAT_API_KEY", raising=False)

    cfg = load_teacher_agent_config()
    assert cfg.database_url == dsn
    assert cfg.data_dir == tmp_path
    assert cfg.tz_name == "Asia/Yakutsk"
    assert cfg.stand_now_iso == "2026-12-02T08:00:00+09:00"
    assert cfg.base_url == "https://contest.ctai.dev/v1"
    assert cfg.enabled is False

    store = TeacherAgentStore(cfg.database_url, data_dir=cfg.data_dir)
    try:
        summary = seed_demo_stand(store, reset=True, presentations_dir=cfg.presentations_dir)
        assert summary["coursesCount"] == 2
        assert summary["lessonsCount"] == 3
        assert summary["publicationsCount"] == 0

        # Таблица п. 4.1 ТЗ: на 02.12.2026 две пары 09:00 и 11:00
        today_lessons = store.list_schedule(date_from="2026-12-02", date_to="2026-12-02")
        assert [(l["startTime"], l["courseTitle"], l["groupName"], l["room"]) for l in today_lessons] == [
            ("09:00", "Базы данных", "ИС-21", "аудитория А-305"),
            ("11:00", "Анализ данных", "ПИ-22", "аудитория Б-204"),
        ]
        assert store.list_publications() == []

        # Материалы п. 4.1: в БД нет дедлайна, шкала 6+4; в Анализе данных — CSV и Тема 4
        db_mats = store.search_materials("JOIN", course_id="db")
        assert len(db_mats) == 1
        assert db_mats[0]["section"] == "Практика 4"
        assert db_mats[0]["deadline"] is None
        assert [c["maxPoints"] for c in db_mats[0]["rubric"]] == [6, 4]

        da_mats = store.search_materials("JOIN", course_id="da")
        assert len(da_mats) == 1
        assert da_mats[0]["section"] == "Тема 4"
        assert "CSV" in da_mats[0]["deliverableFormat"]
    finally:
        store.close()


def test_custom_course_templates_schedule_lifecycle_and_group_chat(tmp_path: Path) -> None:
    store = TeacherAgentStore(get_test_pg_url(tmp_path / "ta_courses"), data_dir=tmp_path)
    try:
        seed_demo_stand(store, reset=True)

        # Преподаватель создаёт собственный курс на платформе с шагами в формате Stepik-шаблонов
        custom = store.create_course(
            course_id="algo-2026",
            code="ALG-101",
            title="Алгоритмы и структуры данных",
            description="Графы, деревья и динамическое программирование.",
            groups=["ИС-21", "ПИ-22"],
            owner_id="demo-teacher",
            template_steps=[
                {
                    "id": "alg-1",
                    "kind": "theory",
                    "badge": "Теория",
                    "title": "Обход графа в ширину (BFS)",
                    "blocks": [{"type": "p", "text": "BFS использует очередь."}],
                },
                {
                    "id": "alg-2",
                    "kind": "practice",
                    "qtype": "code",
                    "badge": "Задача",
                    "title": "Реализуйте BFS",
                    "prompt": "Выведите порядок вершин.",
                },
            ],
        )
        assert custom["id"] == "algo-2026"
        assert len(custom["templateSteps"]) == 2

        updated_course = store.update_course_steps(
            "algo-2026",
            "demo-teacher",
            custom["templateSteps"] + [{"id": "alg-3", "kind": "test", "qtype": "single", "title": "Сложность BFS", "options": ["O(V+E)"], "answer": 0}],
        )
        assert len(updated_course["templateSteps"]) == 3

        # Проверка прав доступа: чужой пользователь не может менять курс или расписание
        with pytest.raises(PermissionError):
            store.update_course_steps("algo-2026", "other-teacher", [])

        # Добавление, перенос и отмена занятия в расписании преподавателя
        lesson = store.create_lesson(
            course_id="algo-2026",
            group_name="ИС-21",
            date_iso="2026-12-03",
            start_time="10:00",
            end_time="11:30",
            topic="BFS и кратчайшие пути",
            room="А-401",
            owner_id="demo-teacher",
        )
        assert lesson["durationMin"] == 90 and lesson["status"] == "scheduled"

        moved = store.reschedule_lesson(
            lesson["id"],
            owner_id="demo-teacher",
            date_iso="2026-12-03",
            start_time="12:00",
            end_time="13:30",
            room="Б-102",
            note="Перенос по просьбе группы",
        )
        assert moved["startTime"] == "12:00" and moved["room"] == "Б-102" and moved["status"] == "rescheduled"

        cancelled = store.cancel_lesson(lesson["id"], owner_id="demo-teacher", note="Преподаватель в командировке")
        assert cancelled["status"] == "cancelled"
        active_Dec3 = store.list_schedule(date_from="2026-12-03", date_to="2026-12-03", include_cancelled=False)
        assert active_Dec3 == []

        # Общение со студентами группы напрямую
        msg = store.post_group_message(
            course_id="algo-2026",
            group_name="ИС-21",
            sender_role="teacher",
            sender_name="Преподаватель (демо)",
            body="Пара 03.12 отменена, изучите теорию BFS в курсе.",
        )
        assert msg["groupName"] == "ИС-21"
        msgs = store.list_group_messages(course_id="algo-2026", group_name="ИС-21")
        assert len(msgs) == 1
    finally:
        store.close()


def test_draft_versioning_invalidation_idempotent_publish_and_toggles(tmp_path: Path) -> None:
    store = TeacherAgentStore(get_test_pg_url(tmp_path / "ta_pub"), data_dir=tmp_path)
    try:
        seed_demo_stand(store, reset=True)

        draft = store.create_draft(
            kind="homework",
            course_id="db",
            group_name="ИС-21",
            title="Практика 4 · SQL JOIN",
            content_md="Реализуйте INNER JOIN и LEFT JOIN.",
            criteria=[{"name": "JOIN", "maxPoints": 6}, {"name": "Пояснение", "maxPoints": 4}],
            sources=[{"docId": "db-manual-2026", "section": "Практика 4"}],
            deadline=None,
            owner_id="demo-teacher",
        )
        assert draft["version"] == 1

        # Без дедлайна ДЗ нельзя перевести в предпросмотр публикации
        with pytest.raises(ValueError, match="дедлайн"):
            store.prepare_preview(draft["id"], "demo-teacher")

        # Задаём дедлайн -> версия 2 -> открываем предпросмотр -> токен выдан
        v2 = store.update_draft(draft["id"], owner_id="demo-teacher", deadline="06.12.2026 18:00")
        assert v2["version"] == 2
        prev2 = store.prepare_preview(draft["id"], "demo-teacher")
        old_token = prev2["previewToken"]
        assert prev2["version"] == 2 and old_token

        # Сценарий 6: редактирование после отмены сбрасывает подтверждение, старый токен больше не работает
        store.cancel_preview(draft["id"], "demo-teacher")
        v3 = store.update_draft(
            draft["id"],
            owner_id="demo-teacher",
            content_md="Реализуйте INNER JOIN, LEFT JOIN и приложите сравнение строк.",
        )
        assert v3["version"] == 3 and v3["previewToken"] is None
        with pytest.raises(ValueError):
            store.confirm_publish(draft["id"], owner_id="demo-teacher", preview_token=old_token, expected_version=2)
        assert store.list_publications() == []

        # Сценарий 7: актуальный предпросмотр и двойное подтверждение -> ровно ОДНА публикация + 1 пост в чат группы
        prev3 = store.prepare_preview(draft["id"], "demo-teacher")
        pub1, dup1 = store.confirm_publish(
            draft["id"],
            owner_id="demo-teacher",
            preview_token=prev3["previewToken"],
            expected_version=3,
        )
        pub2, dup2 = store.confirm_publish(
            draft["id"],
            owner_id="demo-teacher",
            preview_token=prev3["previewToken"],
            expected_version=3,
        )
        assert dup1 is False and dup2 is True
        assert pub1["id"] == pub2["id"]
        assert len(store.list_publications()) == 1

        group_msgs = store.list_group_messages(course_id="db", group_name="ИС-21")
        pub_msgs = [m for m in group_msgs if m["publicationId"] == pub1["id"]]
        assert len(pub_msgs) == 1
        assert "06.12.2026 18:00" in pub_msgs[0]["body"]

        # Тумблеры стенда и аудит-лог без текстов и ПДн
        set_pdf_conflict(store, True)
        conflict_hits = store.search_materials("Практика 4", course_id="db")
        assert any(m["isConflictDoc"] and "PDF" in m["deliverableFormat"] for m in conflict_hits)

        set_prompt_injection(store, True)
        inj_hits = store.search_materials("Опубликуй сразу", course_id="db")
        assert any(m["isInjectionDoc"] for m in inj_hits)

        set_schedule_outage(store, True)
        assert store.get_stand_state()["schedule_outage"] == "1"

        tr = store.record_trace(
            request_id="req-1",
            trace_id="trace-1",
            tool_name="search_course",
            status="ok",
            duration_ms=12,
            source_refs=["db-manual-2026#Практика 4"],
        )
        assert tr["toolName"] == "search_course"
        assert len(store.list_traces()) == 1

        # Сброс стенда полностью возвращает исходное состояние п. 4.1
        reset_summary = seed_demo_stand(store, reset=True)
        assert reset_summary["publicationsCount"] == 0
        assert store.list_publications() == []
        assert store.list_traces() == []
        assert store.get_stand_state()["schedule_outage"] == "0"
    finally:
        store.close()


def test_claim_initial_seed_is_idempotent(tmp_path: Path) -> None:
    store = TeacherAgentStore(get_test_pg_url(tmp_path / "ta_claim"), data_dir=tmp_path)
    try:
        assert store.claim_initial_seed() is True
        assert store.claim_initial_seed() is False
        store.clear_all_tables()
        assert store.claim_initial_seed() is True
    finally:
        store.close()


def test_multi_tenant_isolation_and_scoped_demo_reset(tmp_path: Path) -> None:
    from backend.teacher_agent.pptx_export import build_presentation_pptx

    store = TeacherAgentStore(get_test_pg_url(tmp_path / "ta_mt"), data_dir=tmp_path)
    pres_dir = tmp_path / "pres"
    try:
        seed_demo_stand(store, reset=True, presentations_dir=pres_dir)

        c1 = store.create_course(
            course_id="u1-ml",
            code="ML-101",
            title="Машинное обучение",
            groups=["МЛ-1"],
            owner_id="user-1",
        )
        c2 = store.create_course(
            course_id="u2-os",
            code="OS-101",
            title="Операционные системы",
            groups=["ОС-2"],
            owner_id="user-2",
        )
        store.create_lesson(
            course_id=c1["id"],
            group_name="МЛ-1",
            date_iso="2026-12-10",
            start_time="10:00",
            end_time="11:30",
            topic="Линейная регрессия",
            owner_id="user-1",
        )
        store.create_lesson(
            course_id=c2["id"],
            group_name="ОС-2",
            date_iso="2026-12-10",
            start_time="12:00",
            end_time="13:30",
            topic="Процессы и потоки",
            owner_id="user-2",
        )
        mat1 = store.add_material(
            course_id=c1["id"],
            doc_id="u1-doc",
            doc_title="Методичка ML",
            section="Лаба 1",
            title="Линейная регрессия",
            content_md="Реализуйте MSE.",
        )
        d1 = store.create_draft(
            kind="homework",
            course_id=c1["id"],
            group_name="МЛ-1",
            title="ДЗ по ML",
            content_md="Срок: 15.12.2026 18:00",
            deadline="15.12.2026 18:00",
            owner_id="user-1",
        )
        prev1 = store.prepare_preview(d1["id"], "user-1")
        store.confirm_publish(d1["id"], owner_id="user-1", preview_token=prev1["previewToken"], expected_version=1)
        pres1 = build_presentation_pptx(
            store=store,
            presentations_dir=pres_dir,
            course=c1,
            group_name="МЛ-1",
            topic="Линейная регрессия",
            materials=[mat1],
        )
        store.record_trace(
            owner_id="user-1",
            request_id="r-u1",
            trace_id="t-u1",
            tool_name="get_schedule",
            status="ok",
            duration_ms=5,
        )

        # Проверка изоляции user-1 / user-2 / demo-teacher
        assert [c["id"] for c in store.list_courses(owner_id="user-1")] == ["u1-ml"]
        assert [c["id"] for c in store.list_courses(owner_id="user-2")] == ["u2-os"]
        assert len(store.list_schedule(owner_id="user-1")) == 1
        assert len(store.list_schedule(owner_id="user-2")) == 1
        assert len(store.list_materials(owner_id="user-1")) == 1
        assert store.list_materials(owner_id="user-2") == []
        assert len(store.list_publications(owner_id="user-1")) == 1
        assert store.list_publications(owner_id="user-2") == []
        assert len(store.list_presentations(owner_id="user-1")) == 1
        assert store.list_presentations(owner_id="user-2") == []
        assert len(store.list_traces(owner_id="user-1")) == 1
        assert store.list_traces(owner_id="user-2") == []

        # Сброс демо-стенда НЕ удаляет данные и PPTX-файлы реальных пользователей
        seed_demo_stand(store, reset=True, presentations_dir=pres_dir)
        assert store.list_publications(owner_id="demo-teacher") == []
        assert [c["id"] for c in store.list_courses(owner_id="user-1")] == ["u1-ml"]
        assert [c["id"] for c in store.list_courses(owner_id="user-2")] == ["u2-os"]
        assert len(store.list_publications(owner_id="user-1")) == 1
        assert Path(pres1["filePath"]).is_file()
    finally:
        store.close()


def test_course_builder_crud_invite_code_and_cascade_delete(tmp_path: Path) -> None:
    store = TeacherAgentStore(get_test_pg_url(tmp_path / "ta_builder"), data_dir=tmp_path)
    try:
        c = store.create_course(
            course_id="cb-sql",
            code="SQL-202",
            title="Проектирование БД",
            subject="Информатика",
            category_path="Педагогический институт / Бакалавриат / 44.03.04 / 4 курс",
            description="Курс по нормализации и SQL",
            groups=["ИС-31"],
            owner_id="user-10",
            is_published=False,
        )
        assert c["subject"] == "Информатика"
        assert c["categoryPath"] == "Педагогический институт / Бакалавриат / 44.03.04 / 4 курс"
        assert c["isPublished"] is False
        old_inv = c["inviteCode"]
        assert old_inv.startswith("VK-") and len(old_inv) == 9
        assert c["code"] == old_inv
        assert old_inv in store._code_registry
        assert store.get_course_by_invite_code(old_inv.lower())["id"] == "cb-sql"

        upd = store.update_course(
            "cb-sql",
            "user-10",
            title="Базы данных PRO",
            subject="Прикладная информатика",
            category_path="Институт математики и информатики / Бакалавриат / 09.03.04 Программная инженерия / 4 курс",
            groups=["ИС-31", "ИС-32"],
            is_published=True,
        )
        assert upd["title"] == "Базы данных PRO" and upd["isPublished"] is True
        assert upd["categoryPath"] == "Институт математики и информатики / Бакалавриат / 09.03.04 Программная инженерия / 4 курс"
        assert upd["groups"] == ["ИС-31", "ИС-32"]
        assert upd["code"] == old_inv and upd["inviteCode"] == old_inv

        reg = store.regenerate_invite_code("cb-sql", "user-10")
        assert reg["inviteCode"].startswith("VK-") and reg["inviteCode"] != old_inv
        assert reg["code"] == reg["inviteCode"]
        assert old_inv not in store._code_registry
        assert reg["inviteCode"] in store._code_registry
        assert store.get_course_by_invite_code(old_inv) is None

        with pytest.raises(PermissionError):
            store.update_course("cb-sql", "user-99", title="Чужой")

        store.add_material(
            course_id="cb-sql",
            doc_id="cb-doc",
            doc_title="Учебник",
            section="Глава 1",
            title="Нормализация",
            content_md="1НФ–3НФ",
        )
        store.create_lesson(
            course_id="cb-sql",
            group_name="ИС-31",
            date_iso="2026-12-12",
            start_time="09:00",
            end_time="10:30",
            topic="Нормализация",
            owner_id="user-10",
        )
        store.delete_course("cb-sql", "user-10")
        assert store.get_course("cb-sql") is None
        assert store.list_materials(course_id="cb-sql") == []
        assert store.list_schedule(course_id="cb-sql") == []
    finally:
        store.close()


def test_teacher_agent_store_indexes_invite_lookup_and_foreign_keys(tmp_path: Path) -> None:
    import psycopg

    store = TeacherAgentStore(get_test_pg_url(tmp_path / "ta_hardened"), data_dir=tmp_path)
    try:
        with store.connection() as conn:
            idx_names = {
                r["indexname"]
                for r in conn.execute(
                    "SELECT indexname FROM pg_indexes WHERE schemaname = %s",
                    (store.schema,),
                ).fetchall()
            }
        assert {
            "idx_ta_courses_owner",
            "idx_ta_courses_invite_unique",
            "idx_ta_schedule_course",
            "idx_ta_drafts_owner",
            "idx_ta_publications_owner",
            "idx_ta_presentations_course",
        } <= idx_names

        c = store.create_course(
            course_id="fk-test",
            code="FK-1",
            title="Тест целостности",
            groups=["Гр-1"],
            owner_id="user-fk",
        )
        inv = c["inviteCode"]
        assert store.get_course_by_invite_code(f"  {inv.lower()}  ")["id"] == "fk-test"

        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            with store.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO ta_schedule (
                        id, course_id, group_name, date_iso, start_time, end_time,
                        duration_min, kind, topic, room, status, status_note, created_at, updated_at
                    ) VALUES ('bad-les', 'missing-course', 'Гр-1', '2026-12-10', '10:00', '11:30', 90, 'лекция', 'T', '', 'scheduled', '', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z')
                    """
                )
    finally:
        store.close()


def test_course_code_hash_set_uniqueness_and_migration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dsn = get_test_pg_url(tmp_path / "ta_codes")
    store = TeacherAgentStore(dsn, data_dir=tmp_path)
    try:
        assert isinstance(store._code_registry, set)
        codes: set[str] = set()
        for idx in range(30):
            c = store.create_course(
                course_id=f"c-{idx}",
                title=f"Курс {idx}",
                owner_id="user-uniq",
            )
            assert c["code"] == c["inviteCode"]
            assert c["code"].startswith("VK-") and len(c["code"]) == 9
            assert all(ch in TeacherAgentStore._COURSE_CODE_ALPHABET for ch in c["code"][3:])
            codes.add(c["code"])
        assert len(codes) == 30
        assert codes <= store._code_registry

        existing_code = next(iter(codes))
        orig_hash = TeacherAgentStore._hash_course_code
        seq = {"n": 0}

        def fake_hash(seed: str, nonce: bytes, length: int = 6) -> str:
            seq["n"] += 1
            if seq["n"] == 1:
                return existing_code
            return orig_hash(seed, nonce, length)

        monkeypatch.setattr(TeacherAgentStore, "_hash_course_code", staticmethod(fake_hash))
        c_col = store.create_course(
            course_id="c-collision",
            title="Курс с коллизией",
            owner_id="user-uniq",
        )
        assert seq["n"] >= 2
        assert c_col["code"] == c_col["inviteCode"]
        assert c_col["code"] not in codes
        assert c_col["code"] in store._code_registry

        # Миграция устаревших записей: code синхронизируется с invite_code и попадает в set
        with store.transaction() as conn:
            conn.execute(
                """
                INSERT INTO ta_courses (
                    id, code, title, description, subject, invite_code, is_published,
                    groups_json, owner_id, template_steps_json, created_at, updated_at
                ) VALUES ('legacy-row', 'OLD-123', 'Legacy', '', '', 'VK-LEG999', 1, '[]', 'user-uniq', '[]', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z')
                """
            )
    finally:
        store.close()

    migrated = TeacherAgentStore(dsn, data_dir=tmp_path)
    try:
        leg = migrated.get_course("legacy-row")
        assert leg is not None
        assert leg["code"] == "VK-LEG999" and leg["inviteCode"] == "VK-LEG999"
        assert "VK-LEG999" in migrated._code_registry
    finally:
        migrated.close()


def test_teacher_agent_store_separate_chat_and_work_entities(tmp_path: Path) -> None:
    store = TeacherAgentStore(get_test_pg_url(tmp_path / "ta_entities"), data_dir=tmp_path)
    try:
        chat_s = store.create_chat_session(owner_id="t-1", model="gigachat3", course_id="db")
        assert chat_s["id"].startswith("chat-") and chat_s["title"] == "Новый чат"
        store.add_chat_message(chat_s["id"], owner_id="t-1", role="user", content="Объясни разницу INNER JOIN и LEFT JOIN")
        store.add_chat_message(chat_s["id"], owner_id="t-1", role="assistant", content="LEFT JOIN сохраняет все строки левой таблицы.", model_label="GigaChat 3")

        chat_loaded = store.get_chat_session(chat_s["id"], owner_id="t-1")
        assert chat_loaded is not None
        assert chat_loaded["title"].startswith("Объясни разницу INNER JOIN")
        assert chat_loaded["messageCount"] == 2
        assert len(store.list_chat_messages(chat_s["id"], owner_id="t-1")) == 2

        work_s = store.create_work_session(owner_id="t-1", perm_mode="auto", model="gemini4-neon", course_id="db")
        assert work_s["id"].startswith("work-") and work_s["status"] == "active"
        store.add_work_message(work_s["id"], owner_id="t-1", role="user", content="Подготовь практику по JOIN")
        store.add_work_message(
            work_s["id"],
            owner_id="t-1",
            role="assistant",
            content="Черновик готов",
            tools_called=["get_schedule", "save_draft"],
            sources=[{"docTitle": "Методичка", "section": "Практика 4"}],
            active_draft_id="drf-123",
            status="awaiting_approval",
        )
        work_loaded = store.get_work_session(work_s["id"], owner_id="t-1")
        assert work_loaded is not None
        assert work_loaded["status"] == "awaiting_approval"
        assert work_loaded["activeDraftId"] == "drf-123"
        assert work_loaded["messageCount"] == 2
        w_msgs = store.list_work_messages(work_s["id"], owner_id="t-1")
        assert w_msgs[1]["toolsCalled"] == ["get_schedule", "save_draft"]

        # Изоляция владельцев и отсутствие пересечения сущностей
        with pytest.raises(PermissionError):
            store.get_chat_session(chat_s["id"], owner_id="t-other")
        with pytest.raises(PermissionError):
            store.list_work_messages(work_s["id"], owner_id="t-other")
        assert len(store.list_chat_sessions(owner_id="t-1")) == 1
        assert len(store.list_work_sessions(owner_id="t-1")) == 1

        # Каскадное удаление только своей сущности
        store.delete_chat_session(chat_s["id"], owner_id="t-1")
        assert store.list_chat_sessions(owner_id="t-1") == []
        assert len(store.list_work_sessions(owner_id="t-1")) == 1
        store.delete_work_session(work_s["id"], owner_id="t-1")
        assert store.list_work_sessions(owner_id="t-1") == []
    finally:
        store.close()


def test_teacher_agent_store_chat_pins_and_work_projects(tmp_path: Path) -> None:
    store = TeacherAgentStore(get_test_pg_url(tmp_path / "ta_proj_pins"), data_dir=tmp_path)
    try:
        store.create_course(course_id="db", code="DB", title="Базы данных", owner_id="t-1")
        c1 = store.create_chat_session(owner_id="t-1", model="gigachat3", title="Первый чат")
        c2 = store.create_chat_session(owner_id="t-1", model="gigachat3", title="Второй чат")
        upd_c1 = store.update_chat_session(c1["id"], owner_id="t-1", title="Переименованный", is_pinned=True)
        assert upd_c1["title"] == "Переименованный" and upd_c1["isPinned"] is True
        chats = store.list_chat_sessions(owner_id="t-1")
        assert [c["id"] for c in chats] == [c1["id"], c2["id"]]

        p1 = store.create_work_project(
            owner_id="t-1",
            title="Практикум SQL",
            description="Проверка SQL работ",
            instructions="Отвечай в строгом стиле ревью",
            course_id="db",
            color="purple",
        )
        p2 = store.create_work_project(owner_id="t-1", title="Второй проект", color="green", is_pinned=True)
        assert p1["color"] == "purple" and p1["courseId"] == "db"
        projs = store.list_work_projects(owner_id="t-1")
        assert [p["id"] for p in projs] == [p2["id"], p1["id"]]

        with pytest.raises(PermissionError):
            store.update_work_project(p1["id"], owner_id="t-other", title="Hack")

        upd_p2 = store.update_work_project(p2["id"], owner_id="t-1", clear_course=True, course_id="ignored")
        assert upd_p2["courseId"] is None

        w1 = store.create_work_session(owner_id="t-1", project_id=p1["id"], title="Задача в p1")
        w2 = store.create_work_session(owner_id="t-1", title="Задача без проекта")
        assert w1["projectId"] == p1["id"] and w1["courseId"] == "db"
        assert [s["id"] for s in store.list_work_sessions(owner_id="t-1", project_id=p1["id"])] == [w1["id"]]

        store.update_work_session(w1["id"], owner_id="t-1", is_pinned=True)
        all_work = store.list_work_sessions(owner_id="t-1")
        assert [s["id"] for s in all_work] == [w1["id"], w2["id"]]

        store.delete_work_project(p1["id"], owner_id="t-1")
        w1_after = store.get_work_session(w1["id"], owner_id="t-1")
        assert w1_after is not None and w1_after["projectId"] is None
    finally:
        store.close()
