"""Тесты Vector Semantic Router, резолвера русских дат и честного горизонта расписания."""

from __future__ import annotations

import asyncio
from datetime import date
import json
from pathlib import Path
import re

import httpx
import numpy as np

from backend.teacher_agent import (
    TeacherAgentOrchestrator,
    TeacherAgentStore,
    TeacherAgentTools,
    VectorSemanticRouter,
    load_teacher_agent_config,
    resolve_temporal_expressions,
    seed_demo_stand,
)
from backend.teacher_agent.seed import DEMO_OWNER_ID
from backend.teacher_agent.orchestrator import _clean_assistant_reply, _sanitize_llm_history
from backend.teacher_agent.semantic_router import INTENT_ANCHORS, compute_softmax_routing
from tests.pg_test_utils import get_test_pg_url, track_closeable


def _make_tools(tmp_path: Path) -> tuple[TeacherAgentStore, TeacherAgentTools]:
    dsn = get_test_pg_url(tmp_path / "ta_sem")
    cfg = load_teacher_agent_config()
    cfg = cfg.__class__(
        api_key=None,
        base_url=cfg.base_url,
        model=cfg.model,
        timeout_sec=15.0,
        stand_now_iso="2026-12-02T08:00:00+09:00",
        tz_name="Asia/Yakutsk",
        database_url=dsn,
        data_dir=tmp_path,
        presentations_dir=tmp_path / "presentations",
    )
    store = TeacherAgentStore(dsn, data_dir=tmp_path)
    track_closeable(store)
    seed_demo_stand(store, reset=True, presentations_dir=cfg.presentations_dir)
    return store, TeacherAgentTools(store, cfg)


def test_softmax_routing_math_and_zones() -> None:
    classes = ["schedule", "search_course", "smalltalk"]
    labels = ["schedule", "schedule", "search_course", "search_course", "smalltalk", "smalltalk"]
    mat = np.array(
        [
            [1.0, 0.0, 0.0],
            [0.9, 0.1, 0.0],
            [0.0, 1.0, 0.0],
            [0.1, 0.9, 0.0],
            [0.0, 0.0, 1.0],
            [0.0, 0.1, 0.9],
        ],
        dtype=np.float32,
    )
    mat /= np.linalg.norm(mat, axis=1, keepdims=True)

    high = compute_softmax_routing(np.array([1.0, 0.05, 0.0]), mat, labels, classes, temperature=0.05)
    assert abs(sum(high.scores.values()) - 1.0) < 1e-6
    assert high.intent == "schedule"
    assert high.tool == "show_schedule_card"
    assert high.zone == "high"
    assert high.probability >= 0.9
    assert high.margin >= 0.8

    low = compute_softmax_routing(np.array([0.33, 0.33, 0.33]), mat, labels, classes, temperature=0.05)
    assert abs(sum(low.scores.values()) - 1.0) < 1e-6
    assert low.zone in ("low", "medium")
    assert low.margin < 0.25


def test_vector_semantic_router_caches_and_fallback(tmp_path: Path) -> None:
    cache_file = tmp_path / "router_cache.json"
    router = VectorSemanticRouter(cache_path=cache_file, embeddings_model="test-emb-v1")

    classes = list(INTENT_ANCHORS.keys())
    anchor_to_cls = {txt: cls for cls, samples in INTENT_ANCHORS.items() for txt in samples}
    embed_calls: list[list[str]] = []

    def _fake_vec(text: str) -> list[float]:
        vec = [0.05] * len(classes)
        cls_hit = anchor_to_cls.get(text)
        if cls_hit is None:
            low = text.lower()
            if any(k in low for k in ("расписан", "вчера", "завтра", "месяц", "дела", "недел", "недл", "будуш", "38 лет")):
                cls_hit = "schedule"
            elif any(k in low for k in ("привет", "молодец", "спасибо")):
                cls_hit = "smalltalk"
            else:
                cls_hit = "search_course"
        vec[classes.index(cls_hit)] = 1.0
        return vec

    async def mock_embed(texts: list[str]) -> list[list[float]]:
        embed_calls.append(list(texts))
        return [_fake_vec(t) for t in texts]

    d1 = asyncio.run(router.classify("Что у меня вчера?", embed_fn=mock_embed))
    assert d1.engine == "giga_embeddings"
    assert d1.intent == "schedule" and d1.zone == "high"
    assert cache_file.is_file()
    assert len(embed_calls) == 2  # 1) anchors batch, 2) query

    # Повторный точно такой же запрос — и якоря (mem/disk), и запрос (LRU) берутся из кеша
    d2 = asyncio.run(router.classify("что у меня вчера?", embed_fn=mock_embed))
    assert d2.intent == "schedule"
    assert len(embed_calls) == 2

    # Явная @-команда не тратит запрос к эмбеддингам
    d_cmd = asyncio.run(router.classify("@расписание завтра", embed_fn=mock_embed))
    assert d_cmd.engine == "explicit_command" and d_cmd.intent == "schedule"
    assert len(embed_calls) == 2

    # Ошибка эмбеддера -> прозрачный локальный фоллбэк
    async def broken_embed(texts: list[str]) -> list[list[float]] | None:
        raise RuntimeError("embeddings unavailable")

    router2 = VectorSemanticRouter(cache_path=tmp_path / "broken_cache.json", embeddings_model="broken-model")
    d_fb = asyncio.run(router2.classify("Какие дела у меня через 38 лет?", embed_fn=broken_embed))
    assert d_fb.engine == "lexical_fallback"
    assert d_fb.intent == "schedule" and d_fb.tool == "show_schedule_card"


def test_resolve_temporal_expressions_and_honest_schedule_horizons(tmp_path: Path) -> None:
    now_d = date(2026, 12, 2)

    s_yest = resolve_temporal_expressions("Что у меня вчера?", now_d)
    assert len(s_yest) == 1
    assert s_yest[0].date_from == "2026-12-01" and s_yest[0].horizon == "past"
    assert s_yest[0].allow_weekly_mirror is False

    s_day_before = resolve_temporal_expressions("Что было позавчера?", now_d)
    assert s_day_before[0].date_from == "2026-11-30" and s_day_before[0].horizon == "past"

    s_fut_tmr = resolve_temporal_expressions("Какое у меня будушее завтра?", now_d)
    assert len(s_fut_tmr) == 1 and s_fut_tmr[0].period == "tomorrow" and s_fut_tmr[0].date_from == "2026-12-03"

    s_after = resolve_temporal_expressions("Что у меня послезавтра?", now_d)
    assert s_after[0].date_from == "2026-12-04" and s_after[0].horizon == "current_semester"

    s_wk_typo = resolve_temporal_expressions("Что у меня на недле?", now_d)
    assert len(s_wk_typo) == 1 and s_wk_typo[0].period == "two_weeks"

    s_prev_wk = resolve_temporal_expressions("Что было на прошлой неделе?", now_d)
    assert s_prev_wk[0].date_from == "2026-11-23" and s_prev_wk[0].date_to == "2026-11-29"
    assert s_prev_wk[0].horizon == "past" and s_prev_wk[0].allow_weekly_mirror is False

    s_next_wk = resolve_temporal_expressions("Пары на следующей неделе", now_d)
    assert s_next_wk[0].date_from == "2026-12-07" and s_next_wk[0].date_to == "2026-12-13"
    assert s_next_wk[0].allow_weekly_mirror is True

    s_prev_m = resolve_temporal_expressions("Расписание за прошлый месяц", now_d)
    assert s_prev_m[0].date_from == "2026-11-01" and s_prev_m[0].date_to == "2026-11-30"
    assert s_prev_m[0].horizon == "past"

    s_yr = resolve_temporal_expressions("Какие дела у меня через год?", now_d)
    assert s_yr[0].date_from == "2027-12-02" and s_yr[0].horizon == "far_future"

    s_38 = resolve_temporal_expressions("Какие дела у меня через 38 лет?", now_d)
    assert s_38[0].date_from == "2064-12-02" and s_38[0].horizon == "far_future"

    s_2030 = resolve_temporal_expressions("Что у меня в 2030 году?", now_d)
    assert s_2030[0].date_from == "2030-01-01" and s_2030[0].date_to == "2030-12-31" and s_2030[0].horizon == "far_future"

    s_huge = resolve_temporal_expressions("Что мне делать через 10000 лет?", now_d)
    assert len(s_huge) == 1 and s_huge[0].out_of_range is True and s_huge[0].horizon == "far_future"

    s_dec5 = resolve_temporal_expressions("Покажи пары на 5 декабря", now_d)
    assert s_dec5[0].date_from == "2026-12-05"

    s_fri = resolve_temporal_expressions("А что в пятницу?", now_d)
    assert s_fri[0].date_from == "2026-12-04"

    s_multi = resolve_temporal_expressions("Какие дела у меня сегодня, завтра, через год, через 38 лет?", now_d)
    assert [sp.label for sp in s_multi] == ["Сегодня", "Завтра", "Через 1 год", "Через 38 лет"]

    # Проверяем show_schedule_card (UI) и data-only get_schedule по этим горизонтам
    store, tools = _make_tools(tmp_path)
    try:
        data_only = tools.get_schedule(
            owner_id=DEMO_OWNER_ID,
            **s_yest[0].to_tool_dict(),
        )
        assert "scheduleCard" not in data_only and "uiBlock" not in data_only

        yest_res = tools.show_schedule_card(
            owner_id=DEMO_OWNER_ID,
            **s_yest[0].to_tool_dict(),
        )
        assert yest_res["empty"] is True
        assert yest_res["horizon"] == "past"
        assert "занятий в расписании не было" in yest_res["message"].lower()
        assert "1 дек." in yest_res["scheduleCard"]["weeks"][0]["rangeLabel"]
        assert "2 дек." not in yest_res["scheduleCard"]["weeks"][0]["rangeLabel"]

        fut38_res = tools.show_schedule_card(
            owner_id=DEMO_OWNER_ID,
            **s_38[0].to_tool_dict(),
        )
        assert fut38_res["empty"] is True and fut38_res["lessons"] == []
        assert fut38_res["horizon"] == "far_future"
        assert "2064" in fut38_res["message"]

        huge_res = tools.show_schedule_card(
            owner_id=DEMO_OWNER_ID,
            **s_huge[0].to_tool_dict(),
        )
        assert huge_res["empty"] is True and huge_res["horizon"] == "far_future"

        multi_res = tools.show_schedule_card(
            owner_id=DEMO_OWNER_ID,
            period="custom",
            ranges=[sp.to_tool_dict() for sp in s_multi],
            range_label="Выбранные даты",
        )
        assert multi_res["ok"] is True and multi_res["empty"] is False
        assert len(multi_res["lessons"]) == 2  # только Сегодня (2026-12-02)
        wks = multi_res["scheduleCard"]["weeks"]
        assert [w["label"] for w in wks] == ["Сегодня", "Завтра", "Через 1 год", "Через 38 лет"]
        assert wks[0]["uniCount"] == 2
        assert wks[1]["uniCount"] == 0 and wks[2]["uniCount"] == 0 and wks[3]["uniCount"] == 0
    finally:
        store.close()


def test_orchestrator_semantic_router_forced_tool_choice_and_fallback(tmp_path: Path) -> None:
    classes = list(INTENT_ANCHORS.keys())
    anchor_to_cls = {txt: cls for cls, samples in INTENT_ANCHORS.items() for txt in samples}

    def _emb_for_texts(texts: list[str]) -> list[dict]:
        out = []
        for idx, t in enumerate(texts):
            v = [0.05] * len(classes)
            cls_hit = anchor_to_cls.get(t)
            if cls_hit is None:
                low = t.lower()
                if any(k in low for k in ("расписан", "вчера", "завтра", "месяц", "недел", "38 лет")) or re.search(r"\bдела\b", low):
                    cls_hit = "schedule"
                elif any(k in low for k in ("привет", "молодец", "спасибо", "индексация", "резюме")):
                    cls_hit = "smalltalk"
                elif "непонятная общая просьба" in low:
                    vec = [0.2] * len(classes)
                    vec[classes.index("smalltalk")] = 0.42
                    vec[classes.index("create_assignment")] = 0.40
                    out.append({"index": idx, "embedding": vec})
                    continue
                else:
                    cls_hit = "search_course"
            v[classes.index(cls_hit)] = 1.0
            out.append({"index": idx, "embedding": v})
        return out

    seen_tool_choices: list = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/embeddings"):
            body = json.loads(req.content.decode("utf-8"))
            inputs = body.get("input") or []
            if isinstance(inputs, str):
                inputs = [inputs]
            return httpx.Response(200, json={"data": _emb_for_texts(inputs)})

        if req.url.path.endswith("/chat/completions"):
            body = json.loads(req.content.decode("utf-8"))
            tc = body.get("tool_choice")
            seen_tool_choices.append(tc)
            msgs = body.get("messages") or []
            last = msgs[-1]
            if last.get("role") == "user":
                u_low = str(last.get("content") or "").lower()
                if "привет" in u_low:
                    assert tc is None and "tools" not in body
                    return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "Привет! Чем помочь с занятиями?"}}]})
                if "резюме" in u_low:
                    assert tc is None and "tools" not in body
                    assert all("не могу помочь" not in str(m.get("content") or "").lower() for m in msgs)
                    return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "Конечно, помогу составить резюме! Укажите вашу профессию и опыт."}}]})
                if "непонятная общая просьба" in u_low:
                    if body.get("tools"):
                        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "Не могу помочь с этим запросом."}}]})
                    return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "Вот полезный структурированный ответ без отказа."}}]})
                if "вчера" in u_low:
                    # Имитируем 400 на первый forced tool_choice, проверяя фоллбэк к "auto"
                    if isinstance(tc, dict):
                        return httpx.Response(400, json={"error": "tool_choice object unsupported"})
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
                                                "id": "call-yest",
                                                "type": "function",
                                                "function": {"name": "show_schedule_card", "arguments": json.dumps({"period": "today"})},
                                            }
                                        ],
                                    }
                                }
                            ]
                        },
                    )
                if "38 лет" in u_low:
                    assert tc == {"type": "function", "function": {"name": "show_schedule_card"}}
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
                                                "id": "call-38",
                                                "type": "function",
                                                "function": {"name": "show_schedule_card", "arguments": json.dumps({"period": "today"})},
                                            }
                                        ],
                                    }
                                }
                            ]
                        },
                    )
            return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "Готово, проверил расписание."}}]})
        return httpx.Response(404)

    dsn = get_test_pg_url(tmp_path / "ta_sem_orch")
    cfg = load_teacher_agent_config().__class__(
        api_key="rk_test",
        base_url="https://contest.ctai.dev/v1",
        model="ai-sage/GigaChat3-10B-A1.8B",
        timeout_sec=15.0,
        stand_now_iso="2026-12-02T08:00:00+09:00",
        tz_name="Asia/Yakutsk",
        database_url=dsn,
        data_dir=tmp_path,
        presentations_dir=tmp_path / "pres",
        embeddings_model="test-orch-emb-v2",
    )
    store = TeacherAgentStore(dsn, data_dir=tmp_path)
    track_closeable(store)
    seed_demo_stand(store, reset=True, presentations_dir=cfg.presentations_dir)
    tools = TeacherAgentTools(store, cfg)
    orch = TeacherAgentOrchestrator(tools, cfg, http_transport=httpx.MockTransport(handler), enable_semantic_router=True)
    try:
        r_38 = asyncio.run(orch.handle_message(message="Какие дела у меня через 38 лет?", agent_mode="chat", owner_id=DEMO_OWNER_ID))
        assert r_38["ok"] is True
        assert r_38["toolRouter"] == "vector_semantic_mcp"
        assert r_38["routerDecision"]["intent"] == "schedule"
        assert r_38["routerDecision"]["zone"] == "high"
        assert r_38["routerDecision"]["probability"] >= 0.72
        assert "show_schedule_card" in r_38["toolsCalled"]
        assert r_38["scheduleCard"]["weeks"][0]["uniCount"] == 0
        assert "2064" in r_38["scheduleCard"]["weeks"][0]["emptyMessage"]

        r_yest = asyncio.run(orch.handle_message(message="Что у меня вчера?", agent_mode="chat", owner_id=DEMO_OWNER_ID))
        assert r_yest["ok"] is True and "show_schedule_card" in r_yest["toolsCalled"]
        assert "занятий в расписании не было" in r_yest["scheduleCard"]["weeks"][0]["emptyMessage"].lower()

        r_hi = asyncio.run(orch.handle_message(message="Привет, как у тебя дела?", agent_mode="chat", owner_id=DEMO_OWNER_ID))
        assert r_hi["ok"] is True
        assert r_hi["toolsCalled"] == []
        assert r_hi["scheduleCard"] is None
        assert r_hi["routerDecision"]["intent"] == "smalltalk"

        poisoned_history = [
            {"role": "user", "content": "Что у меня сегодня?"},
            {"role": "assistant", "content": "Расписание на сегодня готово."},
            {"role": "user", "content": "Помоги сделать что-нибудь"},
            {"role": "assistant", "content": "Не могу помочь с этим запросом."},
        ]
        sanitized = _sanitize_llm_history(poisoned_history)
        assert sanitized == [
            {"role": "user", "content": "Что у меня сегодня?"},
            {"role": "assistant", "content": "Расписание на сегодня готово."},
        ]

        r_cv = asyncio.run(
            orch.handle_message(
                message="Помоги мне сделать резюме сделай",
                history=poisoned_history,
                agent_mode="chat",
                owner_id=DEMO_OWNER_ID,
            )
        )
        assert r_cv["ok"] is True and r_cv["toolsCalled"] == []
        assert "резюме" in r_cv["reply"].lower()

        r_retry = asyncio.run(
            orch.handle_message(
                message="непонятная общая просьба",
                agent_mode="chat",
                owner_id=DEMO_OWNER_ID,
            )
        )
        assert r_retry["ok"] is True
        assert "полезный структурированный ответ" in r_retry["reply"].lower()

        raw_pptx_reply = (
            "Вот готовая презентация:\n\n"
            "- **Тема:** SQL JOIN\n"
            "- **Ссылка на презентацию:** [скачать](https://vektor-super-app.com/api/teacher-agent/presentations/pptx-123/download)\n"
        )
        cleaned_pptx = _clean_assistant_reply(raw_pptx_reply, {"presentation": {"presentationId": "pptx-123"}})
        assert "vektor-super-app.com" not in cleaned_pptx
        assert "Ссылка на презентацию" not in cleaned_pptx
        assert "**Тема:** SQL JOIN" in cleaned_pptx

        normalized_no_pres = _clean_assistant_reply(
            "Скачать файл: [тут](https://vektor-super-app.com/api/teacher-agent/presentations/pptx-123/download)",
            {},
        )
        assert normalized_no_pres == "Скачать файл: [тут](/api/teacher-agent/presentations/pptx-123/download)"

        pres_res = tools.export_presentation(
            owner_id=DEMO_OWNER_ID,
            course_id="db",
            group_name="ИС-21",
            topic="SQL JOIN",
        )
        assert pres_res["ok"] is True
        assert pres_res["presentation"]["courseTitle"] == "Базы данных"

        leaked_reply = (
            "План практики по SQL JOIN для ИС-21 готов. Вот 5 тем занятия на 90 минут:\n"
            "1. Вводный разбор (15 мин)\n\n"
            "Если нужно опубликовать практику для группы ИС-21, используйте `prepare_publish_assignment` "
            "с запросом «Подготовь практику по JOIN для ИС-21»."
        )
        cleaned_leak = _clean_assistant_reply(leaked_reply, {})
        assert "prepare_publish_assignment" not in cleaned_leak
        assert "1. Вводный разбор (15 мин)" in cleaned_leak

        # Локальный smalltalk / приветствия (не должны проваливаться в пустой RAG-поиск)
        for greet_q in ("привет", "Привет, как дела?", "спасибо"):
            r_loc = asyncio.run(
                orch.handle_message(
                    message=greet_q,
                    agent_mode="chat",
                    force_local=True,
                    owner_id=DEMO_OWNER_ID,
                )
            )
            assert r_loc["ok"] is True
            assert r_loc["toolsCalled"] == []
            assert r_loc["searchCard"] is None
            assert "прямых совпадений в методических материалах" not in r_loc["reply"].lower()

        # Имитация сетевого ConnectTimeout от облака -> естественный ответ на "привет" без RAG
        async def _timeout_post(*args, **kwargs):
            raise httpx.ConnectTimeout("simulated TLS handshake timeout")

        orch_net = TeacherAgentOrchestrator(tools, cfg)
        old_post = httpx.AsyncClient.post
        httpx.AsyncClient.post = _timeout_post  # type: ignore[assignment]
        try:
            r_net_hi = asyncio.run(
                orch_net.handle_message(
                    message="привет",
                    agent_mode="chat",
                    owner_id=DEMO_OWNER_ID,
                )
            )
            assert r_net_hi["ok"] is True
            assert r_net_hi["toolsCalled"] == []
            assert r_net_hi["searchCard"] is None
            assert "привет" in r_net_hi["reply"].lower()
        finally:
            httpx.AsyncClient.post = old_post  # type: ignore[assignment]
    finally:
        store.close()
