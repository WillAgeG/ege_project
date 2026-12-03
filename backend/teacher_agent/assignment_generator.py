"""Адаптивный многошаговый генератор практических заданий и черновиков ДЗ (Decision 1 + параллельные LLM-вызовы по темам)."""

from __future__ import annotations

import asyncio
import json
import os
import re
from typing import Any, Callable
import uuid

import httpx

from ..llm_gateway import (
    GATEWAY_TELEMETRY,
    DecisionKeyPool,
    post_chat_completions_same_model,
    post_decision_with_pool,
)
from .config import ModelEndpointSpec, TeacherAgentConfig
from .course_advisor import build_assignment_proposal
from .dsh_events import parse_raw_llm_usage
from .store import TeacherAgentStore


_DECISIONS_API_URL = "https://generativelanguage.googleapis.com/v1beta/decisions"

_MACRO_QUESTIONS: dict[str, dict[str, Any]] = {
    "topics_count": {
        "type": "choice",
        "instructions": "Choose how many distinct lesson/practice topics (blocks/stages) fit this teacher request and class duration.",
        "criteria": {
            "1": "Very short micro-task, single quick quiz, or narrow 10-20 minute exercise.",
            "2": "Compact 30-45 minute practice with two clear stages.",
            "3": "Focused 45-75 minute session with three balanced stages (theory, practice, check).",
            "4": "Standard 80-100 minute university class / seminar with four progressive stages.",
            "5": "Extended 105-140 minute intensive workshop with five stages.",
            "6": "Full multi-hour module or large multi-topic assignment with six stages.",
        },
    },
    "depth_level": {
        "type": "choice",
        "instructions": "Choose how detailed and thorough each generated topic and exercise should be.",
        "criteria": {
            "concise": "Short compact tasks/checklists requested explicitly to be brief.",
            "standard": "Clear university-level explanations, concrete examples, tasks, and mini-checks.",
            "deep": "Rich comprehensive materials with schemas, worked code/SQL, edge cases, and multi-step exercises.",
        },
    },
    "include_homework": {
        "type": "noul",
        "instructions": (
            "Should this assignment plan include a separate homework draft (ДЗ / задание на дом) with grading rubric and deliverable format? "
            "Answer YES for university classes, practices, or requests asking for assignments/plans/homework; answer NO only if the teacher explicitly says classwork only or quiz only with no homework."
        ),
    },
    "include_quizzes": {
        "type": "noul",
        "instructions": "Should interactive test/quiz questions (mini-checks) be included in the lesson plan?",
    },
    "include_code_practice": {
        "type": "noul",
        "instructions": "Does the topic involve coding, SQL queries, data tables, algorithms, or technical problem solving needing worked code/query examples and hands-on tasks?",
    },
    "include_case_analysis": {
        "type": "noul",
        "instructions": "Should the plan explicitly compare edge cases, common mistakes, or alternative approaches (e.g. INNER vs LEFT JOIN, NULL handling, edge inputs)?",
    },
}

_TOPIC_RECIPE_QUESTIONS: dict[str, dict[str, Any]] = {
    "steps_count": {
        "type": "choice",
        "instructions": "Choose how many learning steps this single topic/stage needs based on its allocated minutes and learning goal.",
        "criteria": {
            "1": "Brief warm-up, recap, or single quick check (under 10 minutes).",
            "2": "Compact stage (~10-20 minutes) with two steps (e.g. explanation + quick practice or check).",
            "3": "Core topic (~20-35 minutes) needing three steps (theory/example + hands-on task + check).",
            "4": "Heavy core practice (30+ minutes) needing four rich steps (theory + worked walkthrough + exercises + quiz).",
        },
    },
    "needs_theory": {
        "type": "noul",
        "instructions": "Does this topic need a structured theory/concept explanation block?",
    },
    "needs_worked_example": {
        "type": "noul",
        "instructions": "Does this topic benefit from a step-by-step worked example (table/schema/code walkthrough before tasks)?",
    },
    "needs_practice_task": {
        "type": "noul",
        "instructions": "Does this topic require hands-on exercises/problems for students to solve?",
    },
    "needs_mini_quiz": {
        "type": "noul",
        "instructions": "Should this topic end with a quick interactive multiple-choice quiz question to check understanding?",
    },
    "target_length": {
        "type": "choice",
        "instructions": "Choose the target detail level for this specific topic's text and exercises.",
        "criteria": {
            "short": "Short warm-up, wrap-up, or quick checkpoint.",
            "medium": "Balanced explanation and 1-2 concrete exercises.",
            "detailed": "Core practical stage with schemas/data, worked example, multiple tasks, and expected outcomes.",
        },
    },
}


def topics_look_rich(topics: Any) -> bool:
    """Проверяет, передала ли модель уже проработанный подробный план (>= 2 тем с развёрнутыми шагами)."""
    if not isinstance(topics, list) or len(topics) < 2:
        return False
    rich_count = 0
    for item in topics:
        if not isinstance(item, dict):
            continue
        steps = item.get("steps")
        if isinstance(steps, list) and len(steps) >= 2:
            chars = sum(
                len(str((s or {}).get("content_md") or (s or {}).get("contentMd") or (s or {}).get("prompt") or ""))
                for s in steps
                if isinstance(s, dict)
            )
            if chars >= 240:
                rich_count += 1
                continue
        md_len = len(str(item.get("content_md") or item.get("contentMd") or ""))
        if md_len >= 240:
            rich_count += 1
    return rich_count >= 2


def _try_parse_json_dict(candidate: str) -> dict[str, Any] | None:
    if not candidate:
        return None
    attempts = [candidate]
    sanitized = candidate.replace("\\'", "'")
    sanitized = re.sub(r'\\(?!["\\/bfnrtu])', r"\\\\", sanitized)
    if sanitized != candidate:
        attempts.append(sanitized)
    for variant in attempts:
        for strict_flag in (True, False):
            try:
                parsed = json.loads(variant, strict=strict_flag)
                if isinstance(parsed, dict):
                    return parsed
            except (TypeError, ValueError):
                continue
    return None


def _extract_json_obj(raw_text: str) -> dict[str, Any] | None:
    """Надёжно извлекает JSON-объект из ответа LLM (включая markdown-блоки ```json и неэкранированные SQL-кавычки)."""
    txt = str(raw_text or "").strip()
    if not txt:
        return None
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", txt, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        inner = fenced.group(1).strip()
        parsed = _try_parse_json_dict(inner)
        if parsed is not None:
            return parsed
    parsed = _try_parse_json_dict(txt)
    if parsed is not None:
        return parsed
    first = txt.find("{")
    last = txt.rfind("}")
    if first != -1 and last > first:
        return _try_parse_json_dict(txt[first : last + 1])
    return None


def _emit_step(
    on_event: Callable[[dict[str, Any]], None] | None,
    *,
    step_id: str,
    title: str,
    target: str = "",
    status: str = "running",
) -> None:
    if not callable(on_event):
        return
    try:
        on_event(
            {
                "type": "step",
                "step": {
                    "id": step_id,
                    "kind": "tool",
                    "toolName": "prepare_assignment_proposal",
                    "title": title,
                    "target": target,
                    "status": status,
                },
            }
        )
        if status == "running":
            on_event({"type": "status", "stage": "tool", "label": title, "toolName": "prepare_assignment_proposal"})
    except Exception:
        pass


def _format_req_context(requirements: list[dict[str, Any]]) -> str:
    if not requirements:
        return "No saved course methodology excerpts matched."
    parts: list[str] = []
    for r in requirements[:2]:
        rub_txt = str(r.get("rubricSummary") or "").strip()
        items_txt = "; ".join(str(x) for x in (r.get("items") or [])[:4])
        parts.append(
            f"- Document: {r.get('docTitle') or 'Course material'} | Section: {r.get('section') or '-'} | "
            f"Format: {r.get('deliverableFormat') or '-'} | Rubric: {rub_txt or '-'}\n"
            f"  Excerpt/Items: {items_txt or str(r.get('excerpt') or '')[:420]}"
        )
    return "\n".join(parts)


async def _call_decision_1(
    *,
    config: TeacherAgentConfig,
    input_text: str,
    questions: dict[str, dict[str, Any]],
    http_transport: httpx.AsyncBaseTransport | None = None,
    decision_key_pool: DecisionKeyPool | None = None,
) -> dict[str, Any] | None:
    if not config.gemini_decision_enabled:
        return None
    pool = decision_key_pool or DecisionKeyPool(config.effective_gemini_keys)
    pool.sync_keys(config.effective_gemini_keys)
    if not pool.keys:
        return None
    payload = {
        "model": config.gemini_decision_model or "gemini-decision-1",
        "input": input_text,
        "questions": questions,
    }
    data = await post_decision_with_pool(
        pool,
        url=_DECISIONS_API_URL,
        payload=payload,
        timeout=httpx.Timeout(6.0, connect=3.0),
        http_transport=http_transport,
        max_attempts=max(1, min(4, len(pool.keys))),
    )
    ans = data.get("answers") if isinstance(data, dict) else None
    return ans if isinstance(ans, dict) else None


_GIGACHAT_GATEWAY_RESERVE_ORDER = (
    "deepseek-flash",
    "gemini-3.5-flash-lite",
    "gemma-4-31b-it",
    "gpt-6-luna",
    "claude-haiku-5-5",
)


def _pick_gigachat_gateway_reserve_spec(config: TeacherAgentConfig) -> ModelEndpointSpec | None:
    """Подбирает быструю резервную модель через шлюз New-API (`via_gateway=True`), если прямой GigaChat недоступен."""
    specs = list(getattr(config, "model_specs", ()) or ())
    by_id: dict[str, ModelEndpointSpec] = {}
    gw_fallback: list[ModelEndpointSpec] = []
    for s in specs:
        if not bool(getattr(s, "via_gateway", False)):
            continue
        if not (getattr(s, "base_url", "") and getattr(s, "api_key", "")):
            continue
        sid = str(getattr(s, "id", "") or "").strip().lower()
        if not sid or sid == "gigachat3" or getattr(s, "provider", "") == "gigachat":
            continue
        by_id[sid] = s
        gw_fallback.append(s)
    for cid in _GIGACHAT_GATEWAY_RESERVE_ORDER:
        if cid in by_id:
            return by_id[cid]
    return gw_fallback[0] if gw_fallback else None


async def _call_json_llm(
    *,
    config: TeacherAgentConfig,
    model_id: str | None,
    user_prompt: str,
    max_tokens: int = 2200,
    timeout_sec: float = 35.0,
    http_transport: httpx.AsyncBaseTransport | None = None,
    usage_sink: list[dict[str, int]] | None = None,
    allow_gateway_reserve: bool = True,
) -> dict[str, Any] | None:
    """Вызывает выбранную модель (с повторами в пуле New-API и резервом через New-API при падении прямого GigaChat)."""
    base_url, api_key, api_model, _ = config.resolve_model_endpoint(model_id)
    if not base_url or not api_key:
        return None

    spec = config.resolve_model_spec(model_id)
    via_gw = bool(spec and getattr(spec, "via_gateway", False))
    is_direct_gigachat = bool((spec is None or spec.provider == "gigachat") and not via_gw)
    max_retries = max(0, int(getattr(config, "new_api_retry_attempts", 2))) if via_gw else 1

    async def _try_reserve() -> dict[str, Any] | None:
        if not (is_direct_gigachat and allow_gateway_reserve):
            return None
        reserve = _pick_gigachat_gateway_reserve_spec(config)
        if reserve is None:
            return None
        return await _call_json_llm(
            config=config,
            model_id=reserve.id,
            user_prompt=user_prompt,
            max_tokens=max_tokens,
            timeout_sec=timeout_sec,
            http_transport=http_transport,
            usage_sink=usage_sink,
            allow_gateway_reserve=False,
        )

    client_kw: dict[str, Any] = {"timeout": httpx.Timeout(timeout_sec, connect=4.0)}
    if http_transport is not None:
        client_kw["transport"] = http_transport
    else:
        verify_env = os.environ.get("CONTEST_GIGACHAT_CA_BUNDLE") or os.environ.get("SSL_CERT_FILE")
        if verify_env:
            client_kw["verify"] = verify_env

    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    body: dict[str, Any] = {
        "model": api_model,
        "messages": [{"role": "user", "content": user_prompt}],
        "temperature": 0.35,
        "max_tokens": max_tokens,
    }
    use_json_mode = (
        "generativelanguage.googleapis.com" in str(base_url).lower()
        or (spec is not None and spec.provider in {"gemini", "openai"} and via_gw)
    )
    if use_json_mode:
        body["response_format"] = {"type": "json_object"}

    try:
        async with httpx.AsyncClient(**client_kw) as client:
            resp = await post_chat_completions_same_model(
                client,
                url=f"{base_url.rstrip('/')}/chat/completions",
                headers=headers,
                payload=body,
                max_retries=max_retries,
                telemetry=GATEWAY_TELEMETRY,
            )
            if resp.status_code == 400 and "response_format" in body:
                body_no_rf = {k: v for k, v in body.items() if k != "response_format"}
                resp = await post_chat_completions_same_model(
                    client,
                    url=f"{base_url.rstrip('/')}/chat/completions",
                    headers=headers,
                    payload=body_no_rf,
                    max_retries=max_retries,
                    telemetry=GATEWAY_TELEMETRY,
                )
        if resp.status_code >= 500:
            return await _try_reserve()
        if resp.status_code != 200:
            return None
        payload = resp.json()
        choices = payload.get("choices") if isinstance(payload, dict) else None
        if not isinstance(choices, list) or not choices:
            return None
        msg = choices[0].get("message") if isinstance(choices[0], dict) else {}
        content = str((msg or {}).get("content") or "")
        if usage_sink is not None:
            parsed_u = parse_raw_llm_usage(payload.get("usage") if isinstance(payload, dict) else None)
            if parsed_u["totalTokens"] <= 0 and (user_prompt or content):
                est_in = max(1, len(str(user_prompt or "")) // 4)
                est_out = max(1, len(content) // 4)
                parsed_u = {
                    "inputTokens": est_in,
                    "cacheReadTokens": 0,
                    "cacheWriteTokens": 0,
                    "outputTokens": est_out,
                    "totalTokens": est_in + est_out,
                }
            usage_sink.append(parsed_u)
        return _extract_json_obj(content)
    except httpx.HTTPError:
        return await _try_reserve()
    except ValueError:
        return None


def _default_macro_plan(duration_min: int) -> dict[str, Any]:
    cnt = 2 if duration_min <= 35 else (4 if duration_min <= 105 else 5)
    return {
        "topics_count": cnt,
        "depth_level": "standard",
        "include_homework": True,
        "include_quizzes": True,
        "include_code_practice": True,
        "include_case_analysis": True,
        "decision_engine": "heuristic",
    }


async def _decide_macro_plan(
    *,
    config: TeacherAgentConfig,
    query: str,
    topic: str,
    group_name: str,
    duration_min: int,
    requirements: list[dict[str, Any]],
    decision_http_transport: httpx.AsyncBaseTransport | None = None,
    decision_key_pool: DecisionKeyPool | None = None,
) -> dict[str, Any]:
    input_text = (
        f"Teacher request: {query}\n"
        f"Topic hint: {topic or '-'}\n"
        f"Group: {group_name or '-'}\n"
        f"Class duration_min: {duration_min}\n"
        f"Methodology materials:\n{_format_req_context(requirements)}"
    )
    ans = await _call_decision_1(
        config=config,
        input_text=input_text,
        questions=_MACRO_QUESTIONS,
        http_transport=decision_http_transport,
        decision_key_pool=decision_key_pool,
    )
    fallback = _default_macro_plan(duration_min)
    if not ans:
        return fallback

    raw_cnt = str(((ans.get("topics_count") or {}).get("choice")) or "").strip()
    topics_cnt = int(raw_cnt) if raw_cnt in {"1", "2", "3", "4", "5", "6"} else fallback["topics_count"]
    raw_depth = str(((ans.get("depth_level") or {}).get("choice")) or "").strip()
    depth = raw_depth if raw_depth in {"concise", "standard", "deep"} else fallback["depth_level"]

    def _noul(name: str, default: bool) -> bool:
        val = (ans.get(name) or {}).get("noul")
        return float(val) >= 0.45 if isinstance(val, (int, float)) else default

    return {
        "topics_count": topics_cnt,
        "depth_level": depth,
        "include_homework": _noul("include_homework", True),
        "include_quizzes": _noul("include_quizzes", True),
        "include_code_practice": _noul("include_code_practice", True),
        "include_case_analysis": _noul("include_case_analysis", True),
        "decision_engine": "gemini_decision_1",
    }


def _rebalance_minutes(topics: list[dict[str, Any]], target_min: int) -> list[dict[str, Any]]:
    if not topics or target_min <= 0:
        return topics
    total = sum(max(0, int(t.get("minutes") or 0)) for t in topics)
    if total == target_min:
        return topics
    base, rem = divmod(target_min, len(topics))
    out: list[dict[str, Any]] = []
    for idx, item in enumerate(topics):
        copy = dict(item)
        copy["minutes"] = base + (1 if idx < rem else 0)
        out.append(copy)
    return out


def _fallback_outline(topic: str, topics_count: int, duration_min: int, group_name: str) -> list[dict[str, Any]]:
    templates = [
        ("Введение и разбор базовых понятий", "Понять ключевые концепции и постановку задачи"),
        ("Разбор типового примера и синтаксиса", "Увидеть пошаговый разбор на конкретных данных"),
        ("Практикум: решение задач", f"Выполнить практические задания по теме «{topic}»" + (f" ({group_name})" if group_name else "")),
        ("Анализ граничных случаев и проверка понимания", "Сравнить подходы, разобрать типичные ошибки и пройти мини-тест"),
        ("Итоговый разбор и перенос на домашнее задание", "Проверить критерии оценивания и подготовить решение"),
        ("Дополнительное углубление по теме", "Решить задачу повышенного уровня"),
    ]
    raw = [
        {"title": f"{templates[i][0]} · {topic}", "minutes": 0, "focus": topic, "learning_goal": templates[i][1]}
        for i in range(max(1, min(6, topics_count)))
    ]
    return _rebalance_minutes(raw, duration_min)


async def _generate_outline(
    *,
    config: TeacherAgentConfig,
    model_id: str | None,
    query: str,
    topic: str,
    group_name: str,
    duration_min: int,
    macro: dict[str, Any],
    requirements: list[dict[str, Any]],
    http_transport: httpx.AsyncBaseTransport | None = None,
    usage_sink: list[dict[str, int]] | None = None,
) -> list[dict[str, Any]]:
    cnt = int(macro["topics_count"])
    prompt = (
        "Ты составляешь каркас учебного занятия для преподавателя вуза на русском языке.\n"
        f"Запрос преподавателя: {query}\n"
        f"Тема: {topic or query}\n"
        f"Группа: {group_name or 'не указана'}\n"
        f"Общая длительность: {duration_min} мин.\n"
        f"Глубина: {macro['depth_level']} | Мини-тесты: {macro['include_quizzes']} | Практика/код: {macro['include_code_practice']} | Разбор граничных случаев: {macro['include_case_analysis']}\n"
        f"Методические материалы:\n{_format_req_context(requirements)}\n\n"
        f"Верни СТРОГО валидный JSON-объект (без markdown-текста вокруг) с массивом topics РОВНО из {cnt} тем-этапов:\n"
        '{"topics": [{"title": "Краткое название темы", "minutes": 20, "focus": "Ключевые концепции/конструкции", "learning_goal": "Что студент должен освоить на этом этапе"}]}\n'
        f"Сумма поля minutes по всем {cnt} темам должна быть равна {duration_min}. Темы не должны дублировать друг друга."
    )
    parsed = await _call_json_llm(
        config=config,
        model_id=model_id,
        user_prompt=prompt,
        max_tokens=900,
        timeout_sec=25.0,
        http_transport=http_transport,
        usage_sink=usage_sink,
    )
    raw_topics = parsed.get("topics") if isinstance(parsed, dict) else None
    if not isinstance(raw_topics, list) or not raw_topics:
        return _fallback_outline(topic, cnt, duration_min, group_name)

    cleaned: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_topics[:cnt]):
        if not isinstance(item, dict):
            continue
        ttl = str(item.get("title") or "").strip() or f"Этап {idx + 1}: {topic}"
        try:
            mins = max(0, int(item.get("minutes") or 0))
        except (TypeError, ValueError):
            mins = 0
        cleaned.append(
            {
                "title": ttl,
                "minutes": mins,
                "focus": str(item.get("focus") or topic).strip(),
                "learning_goal": str(item.get("learning_goal") or "").strip(),
            }
        )
    if len(cleaned) < cnt:
        fb = _fallback_outline(topic, cnt, duration_min, group_name)
        cleaned.extend(fb[len(cleaned) : cnt])
    return _rebalance_minutes(cleaned, duration_min)


def _default_topic_recipe(outline_item: dict[str, Any], macro: dict[str, Any]) -> dict[str, Any]:
    mins = int(outline_item.get("minutes") or 20)
    steps_cnt = 2 if mins <= 15 else (3 if mins <= 30 else 4)
    if macro.get("depth_level") == "concise":
        steps_cnt = min(steps_cnt, 2)
    return {
        "steps_count": steps_cnt,
        "needs_theory": True,
        "needs_worked_example": steps_cnt >= 3,
        "needs_practice_task": bool(macro.get("include_code_practice", True)) or steps_cnt >= 2,
        "needs_mini_quiz": bool(macro.get("include_quizzes", True)) and steps_cnt >= 3,
        "target_length": "short" if mins <= 15 else ("detailed" if mins >= 25 else "medium"),
        "decision_engine": "heuristic",
    }


async def _decide_topic_recipe(
    *,
    config: TeacherAgentConfig,
    query: str,
    outline_item: dict[str, Any],
    macro: dict[str, Any],
    decision_http_transport: httpx.AsyncBaseTransport | None = None,
    decision_key_pool: DecisionKeyPool | None = None,
) -> dict[str, Any]:
    input_text = (
        f"Overall request: {query} (depth={macro['depth_level']}, quizzes={macro['include_quizzes']}, code={macro['include_code_practice']})\n"
        f"Topic title: {outline_item['title']}\n"
        f"Allocated minutes: {outline_item.get('minutes', 20)}\n"
        f"Focus: {outline_item.get('focus', '')}\n"
        f"Learning goal: {outline_item.get('learning_goal', '')}"
    )
    ans = await _call_decision_1(
        config=config,
        input_text=input_text,
        questions=_TOPIC_RECIPE_QUESTIONS,
        http_transport=decision_http_transport,
        decision_key_pool=decision_key_pool,
    )
    fallback = _default_topic_recipe(outline_item, macro)
    if not ans:
        return fallback

    raw_sc = str(((ans.get("steps_count") or {}).get("choice")) or "").strip()
    steps_cnt = int(raw_sc) if raw_sc in {"1", "2", "3", "4"} else fallback["steps_count"]
    raw_len = str(((ans.get("target_length") or {}).get("choice")) or "").strip()
    tgt_len = raw_len if raw_len in {"short", "medium", "detailed"} else fallback["target_length"]

    def _noul(name: str, default: bool) -> bool:
        val = (ans.get(name) or {}).get("noul")
        return float(val) >= 0.45 if isinstance(val, (int, float)) else default

    return {
        "steps_count": steps_cnt,
        "needs_theory": _noul("needs_theory", True),
        "needs_worked_example": _noul("needs_worked_example", fallback["needs_worked_example"]),
        "needs_practice_task": _noul("needs_practice_task", fallback["needs_practice_task"]),
        "needs_mini_quiz": _noul("needs_mini_quiz", fallback["needs_mini_quiz"]),
        "target_length": tgt_len,
        "decision_engine": "gemini_decision_1",
    }


def _normalize_generated_step(raw: dict[str, Any], default_title: str, default_badge: str) -> dict[str, Any]:
    step = dict(raw)
    if "answer" not in step and "correct_index" in step:
        step["answer"] = step.pop("correct_index")
    if "kind" not in step:
        step["kind"] = "test" if isinstance(step.get("options"), list) and len(step["options"]) >= 2 else "theory"
    if not str(step.get("title") or "").strip():
        step["title"] = default_title
    if not str(step.get("badge") or "").strip():
        step["badge"] = default_badge
    return step


async def _generate_topic_content(
    *,
    sem: asyncio.Semaphore,
    idx: int,
    config: TeacherAgentConfig,
    model_id: str | None,
    query: str,
    group_name: str,
    outline_item: dict[str, Any],
    recipe: dict[str, Any],
    macro: dict[str, Any],
    requirements: list[dict[str, Any]],
    http_transport: httpx.AsyncBaseTransport | None = None,
    usage_sink: list[dict[str, int]] | None = None,
) -> dict[str, Any]:
    async with sem:
        t_title = outline_item["title"]
        t_mins = int(outline_item.get("minutes") or 0)
        steps_cnt = int(recipe["steps_count"])
        detail_hint = {
            "short": "краткие, но содержательные объяснения и минимум 1 конкретная задача/пример",
            "medium": "подробный учебный разбор с примерами кода/SQL и практическими заданиями",
            "detailed": "максимально проработанный материал с таблицами/схемами, пошаговыми примерами, 2-3 практическими задачами и проверочным вопросом",
        }[recipe["target_length"]]
        req_blocks = []
        if recipe["needs_theory"]:
            req_blocks.append("theory (структурированная теория)")
        if recipe["needs_worked_example"]:
            req_blocks.append("theory с разобранным примером (вход -> запрос/код -> результат)")
        if recipe["needs_practice_task"]:
            req_blocks.append("practice (конкретные задания для самостоятельного выполнения студентами)")
        if recipe["needs_mini_quiz"]:
            req_blocks.append("test (мини-тест с 4 вариантами, answer-индексом 0..3 и explain)")

        prompt = (
            f"Ты методист и преподаватель. Сгенерируй ПОДРОБНОЕ содержание ДЛЯ ОДНОГО ЭТАПА #{idx + 1} занятия на русском языке.\n"
            f"Общий запрос: {query} (группа: {group_name or 'не указана'})\n"
            f"Этап: {t_title} ({t_mins} мин)\n"
            f"Фокус: {outline_item.get('focus', '')}\n"
            f"Учебная цель: {outline_item.get('learning_goal', '')}\n"
            f"Методические материалы (привязывайся к ним строго, НЕ выдумывай дедлайны):\n{_format_req_context(requirements)}\n\n"
            f"Адаптивный рецепт от Decision 1:\n"
            f"- Число шагов: РОВНО {steps_cnt}\n"
            f"- Нужные типы шагов: {', '.join(req_blocks) or 'theory, practice'}\n"
            f"- Объём: {recipe['target_length']} ({detail_hint})\n"
            f"- Разбор граничных случаев: {macro['include_case_analysis']}\n\n"
            "Верни СТРОГО валидный JSON-объект:\n"
            "{\n"
            '  "summary": "2-3 содержательных предложения: что изучаем и какой результат получаем на этом этапе.",\n'
            '  "steps": [\n'
            '    {"kind": "theory", "badge": "Теория", "title": "...", "content_md": "Подробный Markdown: определения, схемы/таблицы, примеры SQL/кода"},\n'
            '    {"kind": "practice", "badge": "Практика", "title": "...", "content_md": "Подробная постановка задач по пунктам, исходные данные/схема таблиц и ожидаемый результат"},\n'
            '    {"kind": "test", "qtype": "single", "badge": "Мини-тест", "title": "...", "prompt": "Вопрос", "options": ["A", "B", "C", "D"], "answer": 0, "explain": "Почему этот вариант верный"}\n'
            "  ]\n"
            "}"
        )
        parsed = await _call_json_llm(
            config=config,
            model_id=model_id,
            user_prompt=prompt,
            max_tokens=2600,
            timeout_sec=35.0,
            http_transport=http_transport,
            usage_sink=usage_sink,
        )

    steps_out: list[dict[str, Any]] = []
    summary = str((parsed or {}).get("summary") or outline_item.get("learning_goal") or "").strip()
    raw_steps = (parsed or {}).get("steps") if isinstance(parsed, dict) else None
    if isinstance(raw_steps, list):
        for s_idx, s_raw in enumerate(raw_steps[: max(steps_cnt, 4)]):
            if isinstance(s_raw, dict):
                steps_out.append(
                    _normalize_generated_step(
                        s_raw,
                        default_title=t_title if s_idx == 0 else f"Шаг {s_idx + 1} · {t_title}",
                        default_badge=f"Этап {idx + 1}" if s_idx == 0 else "Практика",
                    )
                )

    if not steps_out:
        fb_md = (
            f"### {t_title}\n\n"
            f"**Цель этапа:** {outline_item.get('learning_goal') or outline_item.get('focus') or t_title}\n\n"
            f"**Задание:** проработайте ключевые приёмы по разделу «{outline_item.get('focus') or t_title}» и выполните контрольную проверку результата."
        )
        steps_out.append(
            {"kind": "theory", "badge": f"Этап {idx + 1}", "title": t_title, "content_md": fb_md}
        )

    return {
        "title": t_title,
        "minutes": t_mins,
        "summary": summary,
        "steps": steps_out,
    }


async def _generate_homework_draft(
    *,
    sem: asyncio.Semaphore,
    config: TeacherAgentConfig,
    model_id: str | None,
    query: str,
    topic: str,
    group_name: str,
    outline: list[dict[str, Any]],
    requirements: list[dict[str, Any]],
    http_transport: httpx.AsyncBaseTransport | None = None,
    usage_sink: list[dict[str, int]] | None = None,
) -> dict[str, Any]:
    primary = requirements[0] if requirements else {}
    doc_title = str(primary.get("docTitle") or "Материалы курса и кафедры")
    section = str(primary.get("section") or topic or "Практика")
    fmt = str(primary.get("deliverableFormat") or "Файл решения и пояснение")
    rub = list(primary.get("rubric") or [])
    rub_txt = str(primary.get("rubricSummary") or "").strip()

    async with sem:
        stages_list = "\n".join(f"- {t['title']} ({t['minutes']} мин)" for t in outline)
        prompt = (
            "Ты методист. Составь полноценный развёрнутый ЧЕРНОВИК ДОМАШНЕГО ЗАДАНИЯ на русском языке.\n"
            f"Запрос: {query} (группа: {group_name or 'не указана'})\n"
            f"Тема: {topic or query}\n"
            f"План занятия:\n{stages_list}\n"
            f"Обязательные требования методички (соблюдай формат и баллы ТОЧНО):\n{_format_req_context(requirements)}\n\n"
            "Верни СТРОГО валидный JSON-объект:\n"
            "{\n"
            '  "title": "Домашнее задание: ...",\n'
            '  "content_md": "Полное задание в Markdown: 1) Цель, 2) Исходная схема/данные, 3) Пошаговые задачи для сдачи, 4) Что сдать и в каком формате, 5) Критерии оценивания и чек-лист самопроверки, 6) Источник (без выдуманного дедлайна)",\n'
            f'  "deliverable_format": "{fmt}",\n'
            f'  "rubric_text": "{rub_txt}",\n'
            '  "deadline": ""\n'
            "}"
        )
        parsed = await _call_json_llm(
            config=config,
            model_id=model_id,
            user_prompt=prompt,
            max_tokens=1800,
            timeout_sec=30.0,
            http_transport=http_transport,
            usage_sink=usage_sink,
        )

    hw_title = str((parsed or {}).get("title") or f"Домашнее задание: {topic or query}").strip()
    hw_md = str((parsed or {}).get("content_md") or "").strip()
    if len(hw_md) < 80:
        hw_lines = [
            f"### {hw_title}",
            "",
            f"**Источник требований:** {doc_title} ({section})",
            f"**Формат сдачи:** {fmt}",
        ]
        if rub_txt:
            hw_lines.append(f"**Шкала оценивания:** {rub_txt}")
        hw_lines.append("**Дедлайн:** не задан (укажите перед публикацией)")
        hw_md = "\n".join(hw_lines)

    out: dict[str, Any] = {
        "title": hw_title,
        "content_md": hw_md,
        "deliverable_format": str((parsed or {}).get("deliverable_format") or fmt).strip() or fmt,
        "rubric_text": rub_txt or str((parsed or {}).get("rubric_text") or "").strip(),
        "rubric": rub or (parsed or {}).get("rubric") or [],
        "deadline": "",
        "hidden": True,
    }
    return out


async def generate_adaptive_assignment_bundle(
    *,
    store: TeacherAgentStore,
    config: TeacherAgentConfig,
    owner_id: str,
    query: str,
    topic: str | None = None,
    group_name: str | None = None,
    course_query: str = "",
    duration_min: int | None = None,
    model_id: str | None = None,
    canonical_model_id: str | None = None,
    provider: str = "",
    on_event: Callable[[dict[str, Any]], None] | None = None,
    http_transport: httpx.AsyncBaseTransport | None = None,
    decision_http_transport: httpx.AsyncBaseTransport | None = None,
    decision_key_pool: DecisionKeyPool | None = None,
) -> dict[str, Any]:
    """Строит полноценный адаптивный план по каждой теме через Decision 1 + параллельные LLM-вызовы."""
    parts = [str(query or "").strip()]
    if topic and str(topic).strip().lower() not in str(query or "").lower():
        parts.append(str(topic).strip())
    if group_name and str(group_name).strip().lower() not in str(query or "").lower():
        parts.append(f"для {str(group_name).strip()}")
    eff_query = " ".join(p for p in parts if p).strip() or "Подготовь практику"

    # Этап 0: быстрое чтение методички и расписания из SQLite (без LLM)
    base_probe = build_assignment_proposal(
        store=store,
        owner_id=owner_id,
        query=eff_query,
        course_query=str(course_query or "").strip(),
    )
    requirements = list(base_probe.get("requirements") or [])
    matched_lesson = base_probe.get("matchedLesson")
    prop_obj = base_probe.get("proposal") if isinstance(base_probe.get("proposal"), dict) else {}
    eff_topic = str(topic or prop_obj.get("topic") or query or "Практика").strip()
    eff_group = str(group_name or prop_obj.get("groupName") or "").strip()

    try:
        explicit_dur = int(duration_min or 0)
    except (TypeError, ValueError):
        explicit_dur = 0
    lesson_dur = int((matched_lesson or {}).get("durationMin") or 0) if isinstance(matched_lesson, dict) else 0
    eff_duration = explicit_dur if explicit_dur > 0 else (lesson_dur if lesson_dur > 0 else 90)

    eff_pool = decision_key_pool or DecisionKeyPool(config.effective_gemini_keys)
    eff_pool.sync_keys(config.effective_gemini_keys)

    # Этап 1: макро-решение через Gemini Decision 1
    _emit_step(
        on_event,
        step_id="ag-macro",
        title="Определяю структуру и объём занятия (Decision 1)",
        target=eff_topic,
        status="running",
    )
    macro = await _decide_macro_plan(
        config=config,
        query=eff_query,
        topic=eff_topic,
        group_name=eff_group,
        duration_min=eff_duration,
        requirements=requirements,
        decision_http_transport=decision_http_transport,
        decision_key_pool=eff_pool,
    )
    _emit_step(
        on_event,
        step_id="ag-macro",
        title="Определяю структуру и объём занятия (Decision 1)",
        target=f"{macro['topics_count']} тем · {macro['depth_level']}",
        status="done",
    )

    # Этап 2: каркас плана из N тем
    usage_sink: list[dict[str, int]] = []
    _emit_step(
        on_event,
        step_id="ag-outline",
        title=f"Составляю каркас из {macro['topics_count']} тем ({eff_duration} мин)",
        target=eff_topic,
        status="running",
    )
    outline = await _generate_outline(
        config=config,
        model_id=model_id,
        query=eff_query,
        topic=eff_topic,
        group_name=eff_group,
        duration_min=eff_duration,
        macro=macro,
        requirements=requirements,
        http_transport=http_transport,
        usage_sink=usage_sink,
    )
    _emit_step(
        on_event,
        step_id="ag-outline",
        title=f"Составляю каркас из {len(outline)} тем ({eff_duration} мин)",
        target=", ".join(t["title"][:28] for t in outline[:3]),
        status="done",
    )

    # Этап 3: per-topic адаптивное решение через Gemini Decision 1 (параллельно по каждой теме)
    _emit_step(
        on_event,
        step_id="ag-gen",
        title=f"Генерирую {len(outline)} тем{' + ДЗ' if macro['include_homework'] else ''} параллельно",
        target=eff_topic,
        status="running",
    )
    recipes = await asyncio.gather(
        *[
            _decide_topic_recipe(
                config=config,
                query=eff_query,
                outline_item=item,
                macro=macro,
                decision_http_transport=decision_http_transport,
                decision_key_pool=eff_pool,
            )
            for item in outline
        ]
    )

    # Этап 4: параллельная генерация каждой темы и ДЗ отдельными вызовами LLM
    sem = asyncio.Semaphore(6)
    topic_coros = [
        _generate_topic_content(
            sem=sem,
            idx=idx,
            config=config,
            model_id=model_id,
            query=eff_query,
            group_name=eff_group,
            outline_item=item,
            recipe=recipes[idx],
            macro=macro,
            requirements=requirements,
            http_transport=http_transport,
            usage_sink=usage_sink,
        )
        for idx, item in enumerate(outline)
    ]
    if macro["include_homework"]:
        results = await asyncio.gather(
            *topic_coros,
            _generate_homework_draft(
                sem=sem,
                config=config,
                model_id=model_id,
                query=eff_query,
                topic=eff_topic,
                group_name=eff_group,
                outline=outline,
                requirements=requirements,
                http_transport=http_transport,
                usage_sink=usage_sink,
            ),
        )
        generated_topics = list(results[:-1])
        generated_homework: dict[str, Any] | None = results[-1]
    else:
        generated_topics = list(await asyncio.gather(*topic_coros))
        generated_homework = None

    if usage_sink and store is not None and hasattr(store, "record_usage_log"):
        try:
            spec = config.resolve_model_spec(canonical_model_id or model_id) if hasattr(config, "resolve_model_spec") else None
            _, _, ep_model, _ = config.resolve_model_endpoint(model_id)
            log_model = (
                canonical_model_id
                or (spec.id if spec is not None and getattr(spec, "id", None) else None)
                or ep_model
                or model_id
                or "gigachat3"
            )
            log_prov = provider or (str(spec.provider) if spec is not None and getattr(spec, "provider", None) else "gigachat")
            store.record_usage_log(
                owner_id=owner_id,
                session_id="",
                request_id=f"ag-{uuid.uuid4().hex[:10]}",
                agent_mode="assignment_gen",
                provider=log_prov,
                model=str(log_model),
                usage={
                    "steps": len(usage_sink),
                    "inputTokens": sum(int(u.get("inputTokens") or 0) for u in usage_sink),
                    "cacheReadTokens": sum(int(u.get("cacheReadTokens") or 0) for u in usage_sink),
                    "cacheWriteTokens": sum(int(u.get("cacheWriteTokens") or 0) for u in usage_sink),
                    "outputTokens": sum(int(u.get("outputTokens") or 0) for u in usage_sink),
                    "totalTokens": sum(int(u.get("totalTokens") or 0) for u in usage_sink),
                },
                status="ok",
            )
        except Exception:
            pass

    _emit_step(
        on_event,
        step_id="ag-gen",
        title=f"Сгенерировано {len(generated_topics)} тем{' + ДЗ' if generated_homework else ''}",
        target=eff_topic,
        status="done",
    )

    return {
        "duration_min": eff_duration,
        "topics": generated_topics,
        "homework": generated_homework,
        "meta": {
            "engine": "adaptive_per_topic",
            "decisionEngine": macro["decision_engine"],
            "topicsCount": len(generated_topics),
            "depthLevel": macro["depth_level"],
            "includeHomework": bool(generated_homework),
            "topicDecisions": [
                {
                    "title": outline[i]["title"],
                    "minutes": outline[i]["minutes"],
                    "stepsCount": recipes[i]["steps_count"],
                    "targetLength": recipes[i]["target_length"],
                    "decisionEngine": recipes[i]["decision_engine"],
                }
                for i in range(len(outline))
            ],
        },
    }
