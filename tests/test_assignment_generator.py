"""Тесты адаптивного генератора практических заданий (Decision 1 + параллельные LLM по темам + ДЗ)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx

from backend.teacher_agent.assignment_generator import (
    generate_adaptive_assignment_bundle,
    topics_look_rich,
)
from backend.teacher_agent.config import ModelEndpointSpec, TeacherAgentConfig
from backend.teacher_agent.course_advisor import build_assignment_proposal
from backend.teacher_agent.orchestrator import TeacherAgentOrchestrator
from backend.teacher_agent.seed import seed_demo_stand
from backend.teacher_agent.store import TeacherAgentStore
from backend.teacher_agent.tools import TeacherAgentTools
from tests.pg_test_utils import get_test_pg_url, track_closeable


def _cfg(tmp_path: Path, *, with_fallback: bool = True) -> TeacherAgentConfig:
    giga_spec = ModelEndpointSpec(
        id="gigachat3",
        name="GigaChat 3",
        sub="10B-A1.8B",
        badge="Бесплатно",
        provider="gigachat",
        api_model="ai-sage/GigaChat3-10B-A1.8B",
        base_url="https://contest.ctai.dev/v1",
        api_key="giga-test-key",
        tone="emerald",
    )
    gem_spec = ModelEndpointSpec(
        id="gemini-3.5-flash-lite",
        name="Gemini 3.5 Flash Lite",
        sub="Google",
        badge="",
        provider="gemini",
        api_model="gemini-3.5-flash-lite",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        api_key="gem-test-key",
        tone="violet",
    )
    specs = (giga_spec, gem_spec) if with_fallback else (giga_spec,)
    return TeacherAgentConfig(
        api_key="giga-test-key",
        base_url="https://contest.ctai.dev/v1",
        model="ai-sage/GigaChat3-10B-A1.8B",
        timeout_sec=10.0,
        stand_now_iso="2026-12-02T08:00:00+09:00",
        tz_name="Asia/Yakutsk",
        database_url=get_test_pg_url(tmp_path / "ag_test"),
        data_dir=tmp_path,
        presentations_dir=tmp_path / "ag_pres",
        model_specs=specs,
        default_model_id="gigachat3",
        gemini_api_key="gem-test-key",
        gemini_decision_model="gemini-decision-1",
        gemini_decision_enabled=True,
    )


def _seed_store(tmp_path: Path) -> TeacherAgentStore:
    store = TeacherAgentStore(get_test_pg_url(tmp_path / "ag_test"), data_dir=tmp_path)
    track_closeable(store)
    seed_demo_stand(store, reset=True, presentations_dir=tmp_path / "ag_pres")
    return store


def test_full_4stage_adaptive_pipeline_and_orchestrator_expansion(tmp_path: Path) -> None:
    store = _seed_store(tmp_path)
    cfg = _cfg(tmp_path)
    decision_calls: list[dict[str, Any]] = []
    llm_calls: list[dict[str, Any]] = []
    per_topic_steps = [2, 3, 4, 2]

    def decision_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        decision_calls.append(body)
        q_keys = set((body.get("questions") or {}).keys())
        if "topics_count" in q_keys:
            return httpx.Response(
                200,
                json={
                    "answers": {
                        "topics_count": {"choice": "4", "confidence": 0.94},
                        "depth_level": {"choice": "deep", "confidence": 0.90},
                        "include_homework": {"noul": 0.92},
                        "include_quizzes": {"noul": 0.88},
                        "include_code_practice": {"noul": 0.95},
                        "include_case_analysis": {"noul": 0.89},
                    }
                },
            )
        if "steps_count" in q_keys:
            inp = str(body.get("input") or "")
            if "Этап 1" in inp:
                sc, tl = "2", "short"
            elif "Этап 2" in inp:
                sc, tl = "3", "medium"
            elif "Этап 3" in inp:
                sc, tl = "4", "detailed"
            else:
                sc, tl = "2", "medium"
            return httpx.Response(
                200,
                json={
                    "answers": {
                        "steps_count": {"choice": sc, "confidence": 0.91},
                        "needs_theory": {"noul": 0.90},
                        "needs_worked_example": {"noul": 0.85},
                        "needs_practice_task": {"noul": 0.92},
                        "needs_mini_quiz": {"noul": 0.84},
                        "target_length": {"choice": tl, "confidence": 0.88},
                    }
                },
            )
        # Main orchestrator decision router
        return httpx.Response(
            200,
            json={
                "answers": {
                    "execution_mode": {"choice": "use_mcp_tools", "confidence": 0.99},
                    "allow_ui_cards": {"noul": 0.05},
                    "primary_intent": {"choice": "create_assignment", "confidence": 0.96},
                    "needs_assignment_tool": {"noul": 0.96},
                    "needs_course_data": {"noul": 0.90},
                    "needs_schedule_data": {"noul": 0.70},
                }
            },
        )

    def llm_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        llm_calls.append({"host": request.url.host, "body": body})
        msgs = body.get("messages") or []
        last_txt = str((msgs[-1] if msgs else {}).get("content") or "")

        if "Составляешь каркас" in last_txt or "каркас учебного занятия" in last_txt:
            out_json = {
                "topics": [
                    {"title": "Этап 1: Базовые связи таблиц (students и enrollments)", "minutes": 15, "focus": "ключи PK/FK", "learning_goal": "Понять модель связей"},
                    {"title": "Этап 2: INNER JOIN на схеме students/enrollments", "minutes": 25, "focus": "INNER JOIN", "learning_goal": "Сопоставить совпадающие строки"},
                    {"title": "Этап 3: LEFT JOIN и поиск NULL без записей", "minutes": 35, "focus": "LEFT JOIN и NULL", "learning_goal": "Найти студентов без курсов"},
                    {"title": "Этап 4: Сравнение результатов и самопроверка", "minutes": 15, "focus": "сравнение строк", "learning_goal": "Сравнить количество строк"},
                ]
            }
            return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": json.dumps(out_json, ensure_ascii=False)}}]})

        if "ДЛЯ ОДНОГО ЭТАПА #" in last_txt:
            m_idx = next((i for i in range(4) if f"ЭТАПА #{i + 1}" in last_txt), 0)
            n_steps = per_topic_steps[m_idx]
            steps = [
                {"kind": "theory", "badge": "Теория", "title": f"Разбор концепции этапа {m_idx + 1}", "content_md": f"Подробный разбор схемы `students` и `enrollments` для этапа {m_idx + 1} с примером SQL-запроса SELECT s.name FROM students s JOIN enrollments e ON e.student_id = s.id."},
                {"kind": "practice", "badge": "Практика", "title": f"SQL-задача этапа {m_idx + 1}", "content_md": f"Напишите два SQL-запроса (INNER JOIN и LEFT JOIN) на таблицах `students` и `enrollments` для этапа {m_idx + 1} и зафиксируйте число строк."},
                {"kind": "practice", "badge": "Анализ NULL", "title": f"Разбор NULL этапа {m_idx + 1}", "content_md": "Проверьте, в каких строках при LEFT JOIN появляется NULL и как отличить отсутствие записи от пустого значения."},
                {"kind": "test", "qtype": "single", "badge": "Мини-тест", "title": f"Проверка этапа {m_idx + 1}", "prompt": "Какой JOIN сохраняет всех студентов, даже без записей в enrollments?", "options": ["INNER JOIN", "LEFT JOIN", "CROSS JOIN", "SELF JOIN"], "correct_index": 1, "explain": "LEFT JOIN сохраняет все строки левой таблицы students и подставляет NULL справа."},
            ][:n_steps]
            topic_json = {"summary": f"Развёрнутый конспект и практика этапа {m_idx + 1}.", "steps": steps}
            return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": json.dumps(topic_json, ensure_ascii=False)}}]})

        if "ЧЕРНОВИК ДОМАШНЕГО ЗАДАНИЯ" in last_txt:
            hw_json = {
                "title": "Домашнее задание: SQL JOIN (ИС-21)",
                "content_md": "### Задача\n1. Выполните INNER JOIN и LEFT JOIN на `students` и `enrollments`.\n2. Сдайте `.sql` и пояснение NULL.\n\nШкала: 6 + 4 = 10 баллов.",
                "deliverable_format": "SQL-файл (.sql) и пояснение",
                "rubric_text": "6 баллов за запросы + 4 балла за пояснение (всего 10)",
                "deadline": "",
            }
            return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": json.dumps(hw_json, ensure_ascii=False)}}]})

        # Orchestrator main loop: first call returns tiny stub prepare_assignment_proposal without topics!
        has_tool_res = any(m.get("role") == "tool" for m in msgs)
        if not has_tool_res:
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
                                        "id": "call_assign_1",
                                        "type": "function",
                                        "function": {
                                            "name": "prepare_assignment_proposal",
                                            "arguments": json.dumps({"query": "Подготовь план и задание по JOIN для ИС-21"}, ensure_ascii=False),
                                        },
                                    }
                                ],
                            }
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={"choices": [{"message": {"role": "assistant", "content": "Готов подробный план занятия (90 минут) и черновик ДЗ."}}]},
        )

    try:
        dec_tr = httpx.MockTransport(decision_handler)
        llm_tr = httpx.MockTransport(llm_handler)
        events: list[dict[str, Any]] = []

        bundle = asyncio.run(
            generate_adaptive_assignment_bundle(
                store=store,
                config=cfg,
                owner_id="demo-teacher",
                query="Подготовь план и задание по JOIN для ИС-21",
                group_name="ИС-21",
                on_event=events.append,
                http_transport=llm_tr,
                decision_http_transport=dec_tr,
            )
        )
        assert bundle["duration_min"] == 90
        assert len(bundle["topics"]) == 4
        assert [len(t["steps"]) for t in bundle["topics"]] == per_topic_steps
        assert bundle["homework"] is not None
        assert ".sql" in bundle["homework"]["deliverable_format"]
        assert topics_look_rich(bundle["topics"]) is True
        # 1 macro decision + 4 per-topic decisions
        assert len(decision_calls) == 5
        # 1 outline + 4 topic LLM + 1 homework LLM = 6 calls
        assert len(llm_calls) == 6
        assert any(e.get("type") == "step" and e["step"].get("status") == "done" for e in events)

        prop_built = build_assignment_proposal(
            store=store,
            owner_id="demo-teacher",
            query="Подготовь план и задание по JOIN для ИС-21",
            duration_min=bundle["duration_min"],
            topics=bundle["topics"],
            homework=bundle["homework"],
        )
        dc = prop_built["proposal"]["draftContent"]
        assert dc["totalPlanMinutes"] == 90
        assert dc["planTopicsCount"] == 4
        assert dc["hasHomeworkDraftTopic"] is True
        assert "students" in dc["contentMd"] and "LEFT JOIN" in dc["contentMd"]
        assert "6" in dc["rubricText"] and "4" in dc["rubricText"]

        # Проверяем интеграцию в orchestrator при пустом вызове prepare_assignment_proposal от LLM
        decision_calls.clear()
        llm_calls.clear()
        tools = TeacherAgentTools(store, cfg)
        orch = TeacherAgentOrchestrator(
            tools,
            cfg,
            http_transport=llm_tr,
            enable_semantic_router=False,
            decision_http_transport=dec_tr,
            enable_assignment_generator=True,
        )
        res = asyncio.run(
            orch.handle_message(
                message="Подготовь план и задание по JOIN для ИС-21",
                owner_id="demo-teacher",
                agent_mode="work",
                model_id="gigachat3",
            )
        )
        assert res["ok"] is True
        assert res["courseProposal"] is not None
        orch_dc = res["courseProposal"]["draftContent"]
        assert orch_dc["planTopicsCount"] == 4
        assert orch_dc["totalPlanMinutes"] == 90
        assert orch_dc["hasHomeworkDraftTopic"] is True
    finally:
        store.close()


def test_same_model_gateway_retry_and_partial_topic_resilience(tmp_path: Path) -> None:
    store = _seed_store(tmp_path)
    gw_spec = ModelEndpointSpec(
        id="claude-sonnet-5-5",
        name="Claude Sonnet 5.5",
        sub="Anthropic",
        badge="",
        provider="anthropic",
        api_model="claude-sonnet-5-5",
        base_url="http://127.0.0.1:3000/v1",
        api_key="newapi-test-key",
        tone="amber",
        via_gateway=True,
    )
    cfg = TeacherAgentConfig(
        api_key="newapi-test-key",
        base_url="http://127.0.0.1:3000/v1",
        model="claude-sonnet-5-5",
        timeout_sec=10.0,
        stand_now_iso="2026-12-02T08:00:00+09:00",
        tz_name="Asia/Yakutsk",
        database_url=get_test_pg_url(tmp_path / "ag_test_gw"),
        data_dir=tmp_path,
        presentations_dir=tmp_path / "ag_pres",
        model_specs=(gw_spec,),
        default_model_id="claude-sonnet-5-5",
        gemini_api_key="gem-test-key",
        gemini_decision_model="gemini-decision-1",
        gemini_decision_enabled=True,
        new_api_base_url="http://127.0.0.1:3000/v1",
        new_api_api_key="newapi-test-key",
        new_api_retry_attempts=2,
    )
    calls: list[tuple[str, str]] = []
    outline_attempts = {"n": 0}

    def dec_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        q_keys = set((body.get("questions") or {}).keys())
        if "topics_count" in q_keys:
            return httpx.Response(
                200,
                json={
                    "answers": {
                        "topics_count": {"choice": "2", "confidence": 0.9},
                        "depth_level": {"choice": "standard", "confidence": 0.9},
                        "include_homework": {"noul": 0.1},
                        "include_quizzes": {"noul": 0.2},
                        "include_code_practice": {"noul": 0.9},
                        "include_case_analysis": {"noul": 0.5},
                    }
                },
            )
        return httpx.Response(
            200,
            json={
                "answers": {
                    "steps_count": {"choice": "2", "confidence": 0.9},
                    "needs_theory": {"noul": 0.9},
                    "needs_worked_example": {"noul": 0.2},
                    "needs_practice_task": {"noul": 0.9},
                    "needs_mini_quiz": {"noul": 0.1},
                    "target_length": {"choice": "short", "confidence": 0.9},
                }
            },
        )

    def gw_retry_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        calls.append((request.url.host, str(body.get("model") or "")))
        prompt = str((body.get("messages") or [{}])[-1].get("content") or "")
        if "каркас" in prompt:
            outline_attempts["n"] += 1
            if outline_attempts["n"] == 1:
                return httpx.Response(429, headers={"Retry-After": "0"}, json={"error": "channel rate limit"})
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": json.dumps(
                                    {
                                        "topics": [
                                            {"title": "Тема 1: Основы SQL JOIN", "minutes": 20, "focus": "INNER JOIN", "learning_goal": "Соединить таблицы"},
                                            {"title": "Тема 2: Битый ответ LLM", "minutes": 25, "focus": "LEFT JOIN", "learning_goal": "Обработать NULL"},
                                        ]
                                    },
                                    ensure_ascii=False,
                                ),
                            }
                        }
                    ]
                },
            )
        if "ЭТАПА #1" in prompt:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": json.dumps(
                                    {
                                        "summary": "Собранный строго на выбранной модели шаг.",
                                        "steps": [
                                            {"kind": "theory", "badge": "Теория", "title": "Синтаксис JOIN", "content_md": "Развёрнутый пример INNER JOIN между students и enrollments."},
                                            {"kind": "practice", "badge": "Практика", "title": "Запрос JOIN", "content_md": "Выполните SELECT с INNER JOIN и проверьте результат."},
                                        ],
                                    },
                                    ensure_ascii=False,
                                ),
                            }
                        }
                    ]
                },
            )
        # Симулируем сбой/невалидный JSON только для этапа #2
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "not json at all"}}]})

    try:
        bundle = asyncio.run(
            generate_adaptive_assignment_bundle(
                store=store,
                config=cfg,
                owner_id="demo-teacher",
                query="Короткая практика по JOIN без ДЗ",
                duration_min=45,
                model_id="claude-sonnet-5-5",
                http_transport=httpx.MockTransport(gw_retry_handler),
                decision_http_transport=httpx.MockTransport(dec_handler),
            )
        )
        assert outline_attempts["n"] == 2
        assert calls and all(host == "127.0.0.1" and mod == "claude-sonnet-5-5" for host, mod in calls)
        assert bundle["homework"] is None
        assert len(bundle["topics"]) == 2
        assert len(bundle["topics"][0]["steps"]) == 2
        # Второй этап не уронил генератор и получил аккуратный фолбэк-шаг
        assert len(bundle["topics"][1]["steps"]) >= 1
        assert "Обработать NULL" in bundle["topics"][1]["steps"][0]["content_md"]
    finally:
        store.close()
