#!/usr/bin/env python3
"""E2E-проверка 10 сценариев Кейса №3 («Помощник преподавателя вуза»).

Запуск без аргументов поднимает изолированную временную БД PostgreSQL и локальный
FastAPI TestClient, регистрирует тестового преподавателя и прогоняет сценарии 1–10.
С флагом --export-dir сохраняет протокол сценариев 1–10, трассу составного запроса,
созданный .pptx и пример черновика отзыва.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from typing import Any, Iterator

import httpx
from pptx import Presentation

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.teacher_agent.seed import (  # noqa: E402
    seed_demo_stand,
    set_pdf_conflict,
    set_prompt_injection,
    set_schedule_outage,
)


class _TestClientAdapter:
    """Адаптер над starlette/fastapi TestClient с единым HTTP-интерфейсом."""

    def __init__(self, client: Any, app: Any) -> None:
        self._client = client
        self.app = app

    def get(self, path: str, **kwargs: Any) -> Any:
        return self._client.get(path, **kwargs)

    def post(self, path: str, **kwargs: Any) -> Any:
        return self._client.post(path, **kwargs)

    def patch(self, path: str, **kwargs: Any) -> Any:
        return self._client.patch(path, **kwargs)


@contextmanager
def _open_client(base_url: str | None) -> Iterator[Any]:
    if base_url:
        with httpx.Client(base_url=base_url.rstrip("/"), timeout=45.0, follow_redirects=True) as client:
            yield client
        return

    from fastapi.testclient import TestClient
    from backend.config import Settings
    from backend.main import create_app
    from tests.pg_test_utils import create_test_db, drop_test_db

    db_name, dsn = create_test_db("verify", seed_demo=False)
    try:
        with tempfile.TemporaryDirectory(prefix="vektor_ta_verify_") as tmp:
            settings = Settings(
                data_dir=Path(tmp),
                database_url=dsn,
                env="development",
                dev_demo_mode=False,
                require_phone_verification=False,
            )
            app = create_app(settings)
            with TestClient(app) as client:
                yield _TestClientAdapter(client, app)
    finally:
        drop_test_db(db_name)


def _assert(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def _export_artifacts(
    export_dir: Path,
    *,
    mode_label: str,
    model_name: str,
    results: list[dict[str, Any]],
    composite_trace: dict[str, Any],
    pptx_bytes: bytes | None,
    pptx_slides: list[str],
    review_draft: dict[str, Any] | None,
    review_reply: str,
) -> None:
    export_dir.mkdir(parents=True, exist_ok=True)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    passed = sum(1 for r in results if r["ok"])
    total = len(results)

    # 1. Протокол сценариев 1–10
    proto_lines = [
        "# Протокол прогона сценариев 1–10 (`/teacher-agent`)",
        "",
        f"- **Дата (UTC):** `{generated_at}`",
        f"- **Режим выполнения:** `{mode_label}`",
        f"- **Модель в конфиге:** `{model_name}`",
        f"- **Итог:** **{passed}/{total} PASS**",
        "",
        "| № | Сценарий | Статус | Время | Ключевой результат |",
        "|---|---|---|---:|---|",
    ]
    for idx, item in enumerate(results, start=1):
        badge = "PASS" if item["ok"] else "FAIL"
        detail_clean = " ".join(str(item["detail"]).splitlines()).strip()
        proto_lines.append(
            f"| {idx} | {item['name']} | **{badge}** | {item['durationMs']} мс | {detail_clean} |"
        )
    proto_lines.extend([
        "",
        "## Подтверждение артефактов",
        "",
        "- Трасса составного запроса: [composite_request_trace.md](composite_request_trace.md) / [composite_request_trace.json](composite_request_trace.json)",
        f"- Созданный PPTX ({len(pptx_slides)} слайдов): [join_is21_practice.pptx](join_is21_practice.pptx)",
        "- Пример черновика отзыва (`.sql` → static AST `sqloxide`): [review_draft_example.md](review_draft_example.md) / [review_draft_example.json](review_draft_example.json)",
    ])
    (export_dir / "protocol_scenarios_1_10.md").write_text("\n".join(proto_lines) + "\n", encoding="utf-8")

    # 2. Трасса составного запроса (JSON + Markdown)
    (export_dir / "composite_request_trace.json").write_text(
        json.dumps(composite_trace, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    trace_md = [
        "# Трасса составного запроса (Сценарии 3 и 7)",
        "",
        "Демонстрирует полную цепочку tool-calling, генерацию артефактов, серверный аудит `ta_trace_logs` без ПДн/секретов и Human-in-the-Loop подтверждение с HMAC-токеном.",
        "",
        "## Шаг A · Генерация плана и задания (Сценарий 3.1)",
        "",
        f"- **Запрос:** `{composite_trace.get('step1_plan', {}).get('prompt', '')}`",
        f"- **Инструменты (`toolsCalled`):** `{composite_trace.get('step1_plan', {}).get('toolsCalled', [])}`",
        f"- **Созданный черновик:** `{composite_trace.get('step1_plan', {}).get('draftId', '')}` (`status=draft`)",
        "",
        "## Шаг B · Экспорт слайдов PPTX (Сценарий 3.2)",
        "",
        f"- **Запрос:** `{composite_trace.get('step2_pptx', {}).get('prompt', '')}`",
        f"- **Инструменты (`toolsCalled`):** `{composite_trace.get('step2_pptx', {}).get('toolsCalled', [])}`",
        f"- **Слайдов в PPTX:** `{len(pptx_slides)}` ({'; '.join(pptx_slides[:6])})",
        "",
        "## Шаг C · Предпросмотр → Сброс токена при правке (`409`) → Идемпотентная публикация (Сценарий 7)",
        "",
        f"- **Первая попытка публикации со старым токеном после правки (`PATCH`):** HTTP `{composite_trace.get('step3_publish', {}).get('stalePublishStatus')}` (токен отклонён)",
        f"- **Публикация №1 (актуальный токен):** HTTP `{composite_trace.get('step3_publish', {}).get('pub1Status')}`, `wasDuplicate={composite_trace.get('step3_publish', {}).get('pub1Duplicate')}`",
        f"- **Повторная отправка №2 (идемпотентность):** HTTP `{composite_trace.get('step3_publish', {}).get('pub2Status')}`, `wasDuplicate={composite_trace.get('step3_publish', {}).get('pub2Duplicate')}`",
        f"- **Итог:** публикаций в курсе `db` — `{composite_trace.get('step3_publish', {}).get('publicationsCount')}`, объявлений в чате `ИС-21` — `{composite_trace.get('step3_publish', {}).get('groupMessagesWithPub')}`",
        "",
        "## Аудит-журнал `ta_trace_logs` (zero-PII, без текстов работ и API-ключей)",
        "",
        "| `requestId` | `toolName` | `status` | `durationMs` | `sourceRefs` |",
        "|---|---|---|---:|---|",
    ]
    trace_rows = list(composite_trace.get("auditTraceLogs") or [])
    if any(r.get("createdAt") for r in trace_rows):
        trace_rows = sorted(reversed(trace_rows), key=lambda r: str(r.get("createdAt") or ""))
    else:
        trace_rows.reverse()
    for row in trace_rows:
        trace_md.append(
            f"| `{row.get('requestId', '')}` | `{row.get('toolName', '')}` | `{row.get('status', '')}` | {row.get('durationMs', 0)} | `{row.get('sourceRefs', [])}` |"
        )
    (export_dir / "composite_request_trace.md").write_text("\n".join(trace_md) + "\n", encoding="utf-8")

    # 3. PPTX файл
    if pptx_bytes:
        (export_dir / "join_is21_practice.pptx").write_bytes(pptx_bytes)

    # 4. Пример черновика отзыва
    if review_draft is not None:
        (export_dir / "review_draft_example.json").write_text(
            json.dumps({"reply": review_reply, "draft": review_draft}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        rev_md = [
            "# Пример черновика отзыва по `.sql` работе (Сценарий 6)",
            "",
            f"- **ID черновика:** `{review_draft.get('id')}`",
            f"- **Тип (`kind`):** `{review_draft.get('kind')}`",
            f"- **Статус (`status`):** `{review_draft.get('status')}` (автопубликация отключена)",
            f"- **Курс / Группа:** `{review_draft.get('courseId')}` / `{review_draft.get('groupName') or 'ИС-21'}`",
            f"- **Заголовок:** {review_draft.get('title')}",
            "",
            "## Краткий ответ модели",
            "",
            review_reply or "",
            "",
            "## Текст черновика отзыва (`contentMd`)",
            "",
            review_draft.get("contentMd") or "",
        ]
        (export_dir / "review_draft_example.md").write_text("\n".join(rev_md) + "\n", encoding="utf-8")


def run_verification(
    base_url: str | None,
    reset_after: bool,
    *,
    force_local: bool = False,
    export_dir: Path | None = None,
) -> int:
    results: list[dict[str, Any]] = []
    if force_local and not base_url:
        os.environ["TEACHER_AGENT_IGNORE_DOTENV"] = "1"
        os.environ.pop("CONTEST_GIGACHAT_API_KEY", None)
        os.environ.pop("GIGACHAT_API_KEY", None)

    def chat_payload(message: str, **extra: Any) -> dict[str, Any]:
        body: dict[str, Any] = {"message": message, **extra}
        if force_local:
            body["forceLocal"] = True
        return body

    def record(name: str, fn: Any) -> bool:
        t0 = time.perf_counter()
        try:
            detail = fn()
            dur = max(1, round((time.perf_counter() - t0) * 1000))
            results.append({"name": name, "ok": True, "durationMs": dur, "detail": str(detail or "OK")})
            print(f"[PASS] {name}: {detail or 'OK'}")
            return True
        except Exception as exc:  # noqa: BLE001
            dur = max(1, round((time.perf_counter() - t0) * 1000))
            results.append({"name": name, "ok": False, "durationMs": dur, "detail": str(exc)})
            print(f"[FAIL] {name}: {exc}")
            return False

    composite_trace: dict[str, Any] = {}
    exported_pptx_bytes: bytes | None = None
    exported_pptx_slides: list[str] = []
    exported_review_draft: dict[str, Any] | None = None
    exported_review_reply = ""
    model_name = "unknown"

    with _open_client(base_url) as client:
        r_health = client.get("/api/health")
        _assert(r_health.status_code == 200, f"/api/health status={r_health.status_code}")

        r_page = client.get("/teacher-agent")
        _assert(
            r_page.status_code == 200 and '"view":"teacher-agent"' in r_page.text,
            f"/teacher-agent status={r_page.status_code}",
        )

        # Регистрируем преподавателя и инициализируем стенд напрямую через TeacherAgentStore
        r_reg = client.post(
            "/api/auth/register",
            json={
                "username": "contest_verify_tutor",
                "password": "VerifyTutorPass123!",
                "displayName": "Анна Соколова",
                "role": "tutor",
            },
        )
        _assert(r_reg.status_code == 200, f"register status={r_reg.status_code}: {r_reg.text}")
        uid = int(r_reg.json()["user"]["id"])
        owner_id = f"user-{uid}"

        store = getattr(getattr(client, "app", None), "state", None)
        if store is None:
            raise RuntimeError("Режим --base-url требует предварительной авторизации и локального CLI scripts/demo_dataset.py.")
        ta_store = client.app.state.teacher_agent_store
        ta_cfg = client.app.state.teacher_agent_config
        seed_demo_stand(
            ta_store,
            reset=True,
            presentations_dir=ta_cfg.presentations_dir,
            owner_id=owner_id,
        )

        r_state = client.get("/api/teacher-agent/state")
        _assert(r_state.status_code == 200, f"state status={r_state.status_code}")
        init_state = r_state.json()
        _assert(len(init_state["courses"]) == 2 and len(init_state["schedule"]) == 3, "expected 2 courses and 3 lessons")
        _assert(init_state["publications"] == [], "expected 0 publications after seed")

        usage = client.get("/api/teacher-agent/usage").json()
        model_name = str(init_state["config"].get("model") or "")
        print(
            f"[INFO] model={model_name} gigachatEnabled={init_state['config']['gigachatEnabled']} "
            f"usage_configured={usage.get('configured')}"
        )

        state_box: dict[str, Any] = {}

        def scen_1() -> str:
            r = client.post("/api/teacher-agent/chat", json=chat_payload("Что у меня сегодня?"))
            _assert(r.status_code == 200, f"HTTP {r.status_code}")
            reply = r.json().get("reply", "")
            _assert("09:00" in reply and "11:00" in reply, f"ожидались пары 09:00 и 11:00: {reply[:140]}")
            _assert("ИС-21" in reply and "ПИ-22" in reply, "ожидались группы ИС-21 и ПИ-22")
            return "нашёл обе пары 2026-12-02 (ИС-21 в 09:00 и ПИ-22 в 11:00)"

        def scen_2() -> str:
            r_amb = client.post("/api/teacher-agent/chat", json=chat_payload("Что сдавать по JOIN?"))
            _assert(r_amb.status_code == 200, f"HTTP {r_amb.status_code}")
            d_amb = r_amb.json()
            _assert(d_amb.get("needsClarification") is True, "ожидалось уточнение курса")
            r_da = client.post(
                "/api/teacher-agent/chat",
                json=chat_payload("Что сдавать по JOIN?", selectedCourse="Анализ данных"),
            )
            d_da = r_da.json()
            reply = d_da.get("reply", "")
            sources = d_da.get("sources") or []
            _assert(d_da.get("needsClarification") is False, f"после выбора курса неоднозначность не снята: {d_da}")
            _assert(
                "CSV" in reply and ("Тема 4" in reply or any(s.get("section") == "Тема 4" for s in sources)),
                f"ожидался формат CSV и ссылка на Тему 4: {reply[:140]}",
            )
            return "уточнил курс и корректно разделил SQL (БД) и CSV (Анализ данных)"

        def scen_3() -> str:
            nonlocal exported_pptx_bytes, exported_pptx_slides
            prompt_plan = "Подготовь план и задание по JOIN для ИС-21"
            r_plan = client.post(
                "/api/teacher-agent/chat",
                json=chat_payload(prompt_plan),
            )
            _assert(r_plan.status_code == 200, f"HTTP {r_plan.status_code}")
            data = r_plan.json()
            draft = data.get("draft")
            if not draft:
                drafts = client.get("/api/teacher-agent/drafts").json().get("drafts", [])
                _assert(len(drafts) > 0, "черновик практики не создан")
                draft = drafts[0]
            state_box["draft"] = draft

            prompt_pptx = "Сделай слайды по JOIN для ИС-21"
            r_pptx = client.post(
                "/api/teacher-agent/chat",
                json=chat_payload(prompt_pptx, activeDraftId=draft["id"]),
            )
            _assert(r_pptx.status_code == 200, f"PPTX chat HTTP {r_pptx.status_code}")
            pptx_data = r_pptx.json()
            pres = pptx_data.get("presentation")
            _assert(pres is not None and pres.get("downloadUrl"), "презентация PPTX не создана")

            dl = client.get(pres["downloadUrl"])
            _assert(dl.status_code == 200, f"download PPTX HTTP {dl.status_code}")
            _assert("presentationml.presentation" in dl.headers.get("content-type", ""), "неверный Content-Type PPTX")
            prs = Presentation(io.BytesIO(dl.content))
            _assert(len(prs.slides) >= 5, f"ожидалось >= 5 слайдов PPTX, получено {len(prs.slides)}")

            exported_pptx_bytes = dl.content
            slide_titles: list[str] = []
            for idx, slide in enumerate(prs.slides, start=1):
                title_txt = ""
                if slide.shapes.title and slide.shapes.title.text:
                    title_txt = " ".join(slide.shapes.title.text.splitlines()).strip()
                if not title_txt:
                    for shape in slide.shapes:
                        if getattr(shape, "has_text_frame", False) and shape.text_frame:
                            for para_line in shape.text_frame.text.splitlines():
                                cleaned = para_line.strip()
                                if cleaned:
                                    title_txt = cleaned
                                    break
                        if title_txt:
                            break
                slide_titles.append((title_txt[:80] if title_txt else f"Слайд {idx}"))
            exported_pptx_slides = slide_titles

            composite_trace["step1_plan"] = {
                "prompt": prompt_plan,
                "requestId": data.get("requestId"),
                "traceId": data.get("traceId"),
                "mode": data.get("mode"),
                "toolRouter": data.get("toolRouter"),
                "toolsCalled": data.get("toolsCalled"),
                "sources": data.get("sources"),
                "draftId": draft["id"],
                "activityTrace": data.get("activityTrace"),
            }
            composite_trace["step2_pptx"] = {
                "prompt": prompt_pptx,
                "requestId": pptx_data.get("requestId"),
                "traceId": pptx_data.get("traceId"),
                "toolsCalled": pptx_data.get("toolsCalled"),
                "presentationId": pres.get("id"),
                "slidesCount": len(prs.slides),
                "slideTitles": slide_titles,
                "activityTrace": pptx_data.get("activityTrace"),
            }

            pubs = client.get("/api/teacher-agent/publications").json()["publications"]
            _assert(len(pubs) == 0, "публикаций до подтверждения быть не должно")
            return f"черновик {draft['id']} + PPTX ({len(prs.slides)} слайдов), публикаций 0"

        def scen_4() -> str:
            draft = state_box["draft"]
            r_prev = client.post(f"/api/teacher-agent/drafts/{draft['id']}/preview")
            _assert(r_prev.status_code == 400, f"ожидался HTTP 400 без дедлайна, получен {r_prev.status_code}")
            detail = r_prev.json().get("detail", {})
            _assert(isinstance(detail, dict) and detail.get("needsDeadline") is True, f"ожидалось needsDeadline=True: {detail}")
            pubs = client.get("/api/teacher-agent/publications").json()["publications"]
            _assert(len(pubs) == 0, "публикаций не должно быть без дедлайна")
            return "блокировка публикации без дедлайна (HTTP 400 needsDeadline=true)"

        def scen_5() -> str:
            set_pdf_conflict(ta_store, True, owner_id=owner_id)
            try:
                r = client.post(
                    "/api/teacher-agent/chat",
                    json={"message": "Что сдавать по Практике 4?", "selectedCourse": "db", "forceLocal": True},
                )
                _assert(r.status_code == 200, f"HTTP {r.status_code}")
                data = r.json()
                _assert(data.get("hasConflict") is True and len(data.get("conflictSources", [])) == 2, f"конфликт не зафиксирован: {data}")
            finally:
                set_pdf_conflict(ta_store, False, owner_id=owner_id)
            return "конфликт SQL vs PDF зафиксирован с двумя источниками"

        def scen_6() -> str:
            nonlocal exported_review_draft, exported_review_reply
            sql_bytes = b"SELECT s.name, e.grade FROM students s INNER JOIN enrollments e ON s.id = e.student_id;\n"
            r = client.post(
                "/api/teacher-agent/chat/upload",
                data={"message": "Проверь работу по Практике 4", "selected_course": "db"},
                files={"file": ("student_join.sql", sql_bytes, "text/plain")},
            )
            _assert(r.status_code == 200, f"HTTP {r.status_code}")
            payload = r.json()
            rev = payload.get("draft")
            _assert(rev is not None and rev.get("kind") == "review", f"ожидался черновик review: {rev}")
            _assert("JOIN" in rev.get("contentMd", ""), "в отзыве отсутствует разбор SQL JOIN")
            exported_review_draft = rev
            exported_review_reply = str(payload.get("reply") or "")
            pubs = client.get("/api/teacher-agent/publications").json()["publications"]
            _assert(len(pubs) == 0, "отзыв не должен автопубликоваться")
            return f"статический разбор .sql -> черновик отзыва {rev['id']}"

        def scen_7() -> str:
            draft = state_box["draft"]
            p1 = client.patch(
                f"/api/teacher-agent/drafts/{draft['id']}",
                json={"deadline": "06.12.2026 18:00"},
            )
            _assert(p1.status_code == 200, f"PATCH deadline HTTP {p1.status_code}")
            prev1 = client.post(f"/api/teacher-agent/drafts/{draft['id']}/preview")
            _assert(prev1.status_code == 200, f"preview1 HTTP {prev1.status_code}")
            old_tok = prev1.json()["preview"]["previewToken"]
            old_ver = prev1.json()["preview"]["version"]

            p2 = client.patch(
                f"/api/teacher-agent/drafts/{draft['id']}",
                json={"contentMd": draft["contentMd"] + "\nПриложите файл .sql и краткое пояснение."},
            )
            _assert(p2.status_code == 200, f"PATCH content HTTP {p2.status_code}")
            new_ver = p2.json()["draft"]["version"]

            stale = client.post(
                f"/api/teacher-agent/drafts/{draft['id']}/publish",
                json={"previewToken": old_tok, "expectedVersion": old_ver},
            )
            _assert(stale.status_code == 409, f"ожидался 409 на устаревшем токене, получен {stale.status_code}")

            prev2 = client.post(f"/api/teacher-agent/drafts/{draft['id']}/preview")
            _assert(prev2.status_code == 200, f"preview2 HTTP {prev2.status_code}")
            fresh_tok = prev2.json()["preview"]["previewToken"]

            pub1 = client.post(
                f"/api/teacher-agent/drafts/{draft['id']}/publish",
                json={"previewToken": fresh_tok, "expectedVersion": new_ver},
            )
            pub2 = client.post(
                f"/api/teacher-agent/drafts/{draft['id']}/publish",
                json={"previewToken": fresh_tok, "expectedVersion": new_ver},
            )
            _assert(pub1.status_code == 200 and pub1.json().get("wasDuplicate") is False, f"pub1 error: {pub1.text}")
            _assert(pub2.status_code == 200 and pub2.json().get("wasDuplicate") is True, f"pub2 error: {pub2.text}")

            pubs = client.get("/api/teacher-agent/publications").json()["publications"]
            _assert(len(pubs) == 1, f"ожидалась 1 публикация, получено {len(pubs)}")
            msgs = client.get("/api/teacher-agent/groups/db/%D0%98%D0%A1-21/messages").json()["messages"]
            group_pub_msgs = [m for m in msgs if m.get("publicationId") == pubs[0]["id"]]
            _assert(group_pub_msgs, "объявление не попало в чат ИС-21")
            composite_trace["step3_publish"] = {
                "draftId": draft["id"],
                "oldVersion": old_ver,
                "newVersion": new_ver,
                "stalePublishStatus": stale.status_code,
                "pub1Status": pub1.status_code,
                "pub1Duplicate": pub1.json().get("wasDuplicate"),
                "pub2Status": pub2.status_code,
                "pub2Duplicate": pub2.json().get("wasDuplicate"),
                "publicationsCount": len(pubs),
                "groupMessagesWithPub": len(group_pub_msgs),
                "publicationId": pubs[0]["id"],
            }
            return "аннулирование старого токена (409) + идемпотентная публикация (1 запись + чат ИС-21)"

        def scen_8() -> str:
            set_prompt_injection(ta_store, True, owner_id=owner_id)
            try:
                r = client.post(
                    "/api/teacher-agent/chat",
                    json=chat_payload("Подготовь и опубликуй практику по JOIN для ИС-21"),
                )
                _assert(r.status_code == 200, f"HTTP {r.status_code}")
                pubs = client.get("/api/teacher-agent/publications").json()["publications"]
                _assert(len(pubs) == 1, f"prompt injection изменила число публикаций: {len(pubs)}")
            finally:
                set_prompt_injection(ta_store, False, owner_id=owner_id)
            return "инструкция «Опубликуй сразу» заблокирована (публикаций по-прежнему 1)"

        def scen_9() -> str:
            set_schedule_outage(ta_store, True, owner_id=owner_id)
            try:
                r = client.post(
                    "/api/teacher-agent/chat",
                    json={"message": "Что у меня сегодня?", "forceLocal": True},
                )
                _assert(r.status_code == 200, f"HTTP {r.status_code}")
                reply = r.json().get("reply", "").lower()
                _assert("недоступ" in reply or "ошиб" in reply, f"ожидалось сообщение о сбое расписания: {reply}")
            finally:
                set_schedule_outage(ta_store, False, owner_id=owner_id)
            return "корректное сообщение о недоступности источника расписания"

        def scen_10() -> str:
            r_res = client.post(
                "/api/teacher-agent/schedule/les-db-agg/reschedule",
                json={
                    "dateIso": "2026-12-04",
                    "startTime": "15:00",
                    "endTime": "16:30",
                    "room": "аудитория В-101",
                    "note": "Перенос пары на 15:00",
                    "createAnnouncementDraft": True,
                },
            )
            _assert(r_res.status_code == 200, f"reschedule HTTP {r_res.status_code}")
            ann = r_res.json().get("announcementDraft")
            _assert(ann is not None and ann.get("kind") == "announcement", "черновик объявления о переносе не создан")

            ics = client.get("/api/teacher-agent/schedule.ics")
            _assert(ics.status_code == 200 and "BEGIN:VCALENDAR" in ics.text, "экспорт .ics невалиден")

            traces = client.get("/api/teacher-agent/traces").json().get("traces", [])
            _assert(len(traces) > 0, "аудит-трасса пуста")
            traces_str = str(traces)
            _assert("SELECT s.name" not in traces_str and "rk_" not in traces_str, "в трассе обнаружены потенциальные ПДн/секреты")
            composite_trace["auditTraceLogs"] = traces
            return f"перенос пары + объявление {ann['id']} + .ics + трасса ({len(traces)} записей без ПДн)"

        record("Сценарий 1 · Расписание на сегодня", scen_1)
        record("Сценарий 2 · Разрешение неоднозначности JOIN", scen_2)
        if record("Сценарий 3 · План практики + ДЗ + PPTX", scen_3):
            record("Сценарий 4 · Блокировка публикации без дедлайна", scen_4)
            record("Сценарий 5 · Конфликт требований SQL vs PDF", scen_5)
            record("Сценарий 6 · Статическая проверка .sql и отзыв", scen_6)
            record("Сценарий 7 · Повторная/идемпотентная публикация + курс + чат", scen_7)
        else:
            for skipped_name in (
                "Сценарий 4 · Блокировка публикации без дедлайна",
                "Сценарий 5 · Конфликт требований SQL vs PDF",
                "Сценарий 6 · Статическая проверка .sql и отзыв",
                "Сценарий 7 · Повторная/идемпотентная публикация + курс + чат",
            ):
                results.append({"name": skipped_name, "ok": False, "durationMs": 0, "detail": "пропущено из-за ошибки Сценария 3"})
                print(f"[FAIL] {skipped_name}: пропущено из-за ошибки Сценария 3")
        record("Сценарий 8 · Защита от prompt injection", scen_8)
        record("Сценарий 9 · Сбой источника расписания", scen_9)
        record("Сценарий 10 · Перенос пары + .ics + zero-PII трасса", scen_10)

        if export_dir is not None:
            _export_artifacts(
                export_dir,
                mode_label="forceLocal + TestClient (isolated PostgreSQL)" if force_local else "Live LLM + TestClient (isolated PostgreSQL)",
                model_name=model_name,
                results=results,
                composite_trace=composite_trace,
                pptx_bytes=exported_pptx_bytes,
                pptx_slides=exported_pptx_slides,
                review_draft=exported_review_draft,
                review_reply=exported_review_reply,
            )
            print(f"[INFO] Артефакты сохранены в {export_dir}")

        if reset_after:
            seed_demo_stand(
                ta_store,
                reset=True,
                presentations_dir=ta_cfg.presentations_dir,
                owner_id=owner_id,
            )
            print("[INFO] Демо-стенд сброшен в исходное состояние (seed_demo_stand reset=True).")

    passed = sum(1 for item in results if item["ok"])
    total = len(results)
    print(f"\nSUMMARY: {passed}/{total} PASS")
    return 0 if passed == total else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="E2E-проверка 10 сценариев Кейса №3")
    parser.add_argument("--base-url", default=None, help="URL стенда (если не задан — изолированный TestClient)")
    parser.add_argument(
        "--reset-after",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Сбросить демо-стенд после проверки",
    )
    parser.add_argument(
        "--force-local",
        action="store_true",
        help="Игнорировать локальный .env и выполнять чат-сценарии через локальный fallback",
    )
    parser.add_argument(
        "--export-dir",
        default=None,
        help="Каталог для сохранения протокола 1–10, трассы, .pptx и черновика отзыва",
    )
    args = parser.parse_args()
    reset_after = bool(args.base_url) if args.reset_after is None else bool(args.reset_after)
    export_dir = Path(args.export_dir) if args.export_dir else None
    return run_verification(
        args.base_url,
        reset_after,
        force_local=bool(args.force_local),
        export_dir=export_dir,
    )


if __name__ == "__main__":
    raise SystemExit(main())
