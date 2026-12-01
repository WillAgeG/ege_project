"""Локальный детерминированный фоллбэк-миксин для `TeacherAgentOrchestrator`."""

from __future__ import annotations

from datetime import date
import mimetypes
from pathlib import Path
import re
import shutil
import time
from typing import Any, Callable
import uuid

import httpx

from .. import fast_json as json

from .activity_trace import build_mcp_tool_step
from .config import TeacherAgentConfig
from .course_advisor import (
    _forbids_schedule_card,
    _infer_schedule_period,
    _is_clock_time_query,
    detect_command_intent,
    extract_group_from_query,
    extract_publish_deadline_from_query,
    is_announcement_query,
    is_publish_assignment_query,
    select_mcp_tool_for_query,
)
from .dsh_worker import normalize_reasoning_effort
from .semantic_router import RouteDecision, VectorSemanticRouter
from .temporal import format_date_ru, resolve_temporal_expressions
from .tools import (
    OPENAI_CHAT_TOOL_SCHEMAS,
    OPENAI_TOOL_SCHEMAS,
    READ_ONLY_TOOL_NAMES,
    TeacherAgentTools,
)

from .orchestrator_helpers import (
    _CANNED_REFUSAL_MARKERS,
    _GROUNDING_MARKERS,
    _HISTORY_POISON_MARKERS,
    _INTERNAL_API_HOST_RE,
    _INTERNAL_TOOL_NAMES_RE,
    _PDF_CREATE_VERB_RE,
    _PDF_FORMAT_MENTION_RE,
    _PDF_READ_ONLY_GUARD_RE,
    _REDUNDANT_PPTX_LINK_LINE_RE,
    _REQ_META_PREFIX_RE,
    _VALID_PERM_MODES,
    _WS_FILE_CREATE_VERB_RE,
    _WS_FILE_EXT_RE,
    _WS_FILE_READ_ONLY_GUARD_RE,
    _apply_temporal_args_to_schedule,
    _clean_assistant_reply,
    _detect_course_hint,
    _detect_group_hint,
    _extract_assistant_reply_text,
    _extract_deadline,
    _format_project_context_prompt,
    _format_requirements_reply,
    _format_session_memory_prompt,
    _guess_artifact_mime,
    _is_affirmative_create_reply,
    _is_canned_refusal,
    _is_pdf_export_query,
    _is_workspace_file_request,
    _merge_sources,
    _needs_auto_grounding,
    _normalize_agent_mode,
    _normalize_perm_mode,
    _perm_directive,
    _resolve_pending_clarification,
    _sanitize_llm_history,
    _strip_internal_tool_leak,
)


class _OrchestratorLocalFallbackMixin:
    def _run_local_fallback(
        self,
        *,
        message: str,
        owner_id: str,
        active_draft_id: str | None,
        selected_course: str | None,
        attachment_text: str | None,
        attachment_filename: str | None,
        attachment_images: list[dict[str, Any]] | None = None,
        request_id: str,
        trace_id: str,
        agent_mode: str = "work",
        perm_mode: str = "turbo",
        work_tools: dict[str, bool] | None = None,
        project_context: dict[str, Any] | None = None,
        session_memory: dict[str, Any] | None = None,
        route: RouteDecision | None = None,
        turn_decision: Any = None,
        llm_offline: bool = False,
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        void_proj = project_context
        del void_proj
        applied_mem = session_memory.get("appliedPractice") if isinstance(session_memory, dict) else None
        low = message.lower()
        intent = detect_command_intent(message, has_files=bool(attachment_text))
        routed = select_mcp_tool_for_query(message, agent_mode=agent_mode, has_files=bool(attachment_text))
        eff_route = route or self.semantic_router.classify_local(
            message,
            has_files=bool(attachment_text),
            agent_mode=agent_mode,
            active_draft_id=active_draft_id,
        )
        router_tag = (
            "gemini_decision_1"
            if (turn_decision is not None and getattr(turn_decision, "engine", None) == "gemini_decision_1")
            else ("vector_semantic_mcp" if eff_route.engine == "giga_embeddings" else "local_mcp")
        )
        router_decision_pub = (
            turn_decision.to_public_dict()
            if (turn_decision is not None and hasattr(turn_decision, "to_public_dict"))
            else eff_route.to_public_dict()
        )
        artifacts: dict[str, Any] = {
            "agentMode": agent_mode,
            "permMode": perm_mode,
            "autoCommand": intent.get("command") or routed.get("commandAlias") or (eff_route.command_alias if eff_route.zone == "high" else None),
            "autoTriggered": bool(
                intent.get("auto")
                or (routed.get("tool") is not None and not str(message).strip().startswith("@"))
                or (eff_route.zone == "high" and eff_route.command_alias and not str(message).strip().startswith("@"))
            ),
            "triggeredCommand": intent.get("command") or routed.get("commandAlias") or (eff_route.command_alias if eff_route.zone == "high" else None),
            "toolRouter": router_tag,
            "routerDecision": router_decision_pub,
            "toolsCalled": [],
            "sources": [],
            "uiBlocks": [],
            "draft": None,
            "preview": None,
            "presentation": None,
            "pdfDocument": None,
            "generatedFiles": [],
            "scheduleCard": None,
            "searchCard": None,
            "requirementsCard": [],
            "courseProposal": None,
            "publishProposal": None,
            "announcementProposal": None,
            "reviewCard": None,
            "needsClarification": False,
            "courseChoices": [],
            "hasConflict": False,
            "conflictSources": [],
            "readOnlyBlocked": False,
            "injectionGuarded": False,
            "suggestedMode": None,
        }
        if attachment_images:
            img_names = ", ".join(str(img.get("name") or "image.jpg") for img in attachment_images)
            offline_note = (
                "Облачный шлюз ИИ сейчас временно недоступен"
                if llm_offline
                else "Включён локальный офлайн-режим («Локально»)"
            )
            return {
                "ok": True,
                "mode": "local_fallback" if llm_offline else "local",
                "requestId": request_id,
                "traceId": trace_id,
                "reply": (
                    f"{offline_note}, поэтому просмотр изображений ({img_names}) недоступен. "
                    "Отключите «Локально» и выберите мультимодальную модель (например, Claude Opus 5.5, GPT-6 или Gemini), чтобы проанализировать фото."
                ),
                **artifacts,
            }

        def call(tname: str, targs: dict[str, Any]) -> dict[str, Any]:
            step_id = f"loc-{len(artifacts['toolsCalled']) + 1}-{tname[:16]}"
            t0_step = time.monotonic()
            self._emit_tool_step(
                on_event,
                step_id=step_id,
                tname=tname,
                args=targs,
                status="running",
            )
            artifacts["toolsCalled"].append(tname)
            res = self.tools.dispatch_tool(tname, targs, owner_id=owner_id, request_id=request_id, trace_id=trace_id)
            self._collect_artifacts(artifacts, res, tool_name=tname)
            dur_step = max(1, int(round((time.monotonic() - t0_step) * 1000)))
            st_step = "done" if (not isinstance(res, dict) or res.get("ok", True)) else "error"
            self._emit_tool_step(
                on_event,
                step_id=step_id,
                tname=tname,
                args=targs,
                status=st_step,
                result=res if isinstance(res, dict) else None,
                duration_ms=dur_step,
            )
            return res

        owned_courses_fb = self.tools.store.list_courses(owner_id=owner_id)
        default_cid = owned_courses_fb[0]["id"] if owned_courses_fb else None
        course_hint = _detect_course_hint(self.tools, owner_id, message, selected_course)
        group_hint = _detect_group_hint(self.tools, owner_id, message, course_hint)

        pending_pub = session_memory.get("pendingPublishOffer") if isinstance(session_memory, dict) else None
        if isinstance(pending_pub, dict) and _is_affirmative_create_reply(message):
            grp = str(pending_pub.get("groupName") or group_hint or "").strip()
            c_title = str(pending_pub.get("courseTitle") or "").strip()
            prep_query = f"Подготовь практическое задание{f' для {grp}' if grp else ''}{f' по курсу {c_title}' if c_title else ''}"
            res = call(
                "prepare_assignment_proposal",
                {
                    "query": prep_query,
                    "group_name": grp or None,
                    "course_query": c_title,
                },
            )
            reply = str(res.get("summary") or f"Подготовил практическое задание{f' для {grp}' if grp else ''}. Выберите курс или создайте новый.")
            return {"ok": True, "mode": "local", "requestId": request_id, "traceId": trace_id, "reply": reply, **artifacts}

        is_pdf_req = _is_pdf_export_query(message)
        is_plan_workflow = any(k in low for k in ("план и задание", "подготовь и опубликуй", "план занятия"))
        is_pub_assign = is_publish_assignment_query(message, active_draft_id=active_draft_id)
        is_mutating_intent = bool(
            is_plan_workflow
            or (any(k in low for k in ("задай срок", "установи срок")) and not is_pub_assign)
            or (any(k in low for k in ("опубликуй", "публик")) and not is_pub_assign and not is_announcement_query(message))
        )
        if agent_mode == "chat" and is_mutating_intent:
            artifacts["readOnlyBlocked"] = True
            artifacts["suggestedMode"] = "work"
            return {
                "ok": True,
                "mode": "local",
                "requestId": request_id,
                "traceId": trace_id,
                "reply": (
                    "Сейчас активен режим «Чат» (только диалог и чтение материалов без изменений). "
                    "Чтобы создать черновик задания, план занятия, презентацию PPTX, проверить файл или подготовить публикацию, "
                    "перенесите задачу в режим «Работа»."
                ),
                **artifacts,
            }

        if (
            not attachment_text
            and not is_mutating_intent
            and intent.get("command") is None
            and routed.get("tool") is None
            and llm_offline
            and eff_route.intent == "smalltalk"
            and eff_route.zone in {"high", "medium"}
        ):
            return {
                "ok": True,
                "mode": "local_fallback",
                "requestId": request_id,
                "traceId": trace_id,
                "reply": (
                    "Привет! Облачный шлюз GigaChat сейчас временно не отвечает, поэтому свободная генерация текста на паузе, "
                    "но локальные инструменты преподавателя работают сразу: спросите про расписание, требования к практике по JOIN, "
                    "подготовку практики на 90 минут, слайды PPTX или объявление группе."
                ),
                **artifacts,
            }

        # 0. Сборка PDF-документа (работает в режимах «Чат» и «Работа»)
        if is_pdf_req:
            wants_module = any(k in low for k in ("модул", "весь модуль", "по модулю"))
            wants_course_pdf = bool(
                (course_hint or (isinstance(applied_mem, dict) and applied_mem.get("courseId")))
                and any(k in low for k in ("курс", "модул", "тем", "практик", "методич", "задан"))
                and not attachment_text
            )
            pdf_args: dict[str, Any] = {}
            if wants_course_pdf:
                if isinstance(applied_mem, dict) and applied_mem.get("courseId") and not course_hint:
                    pdf_args["course_id"] = applied_mem["courseId"]
                    if wants_module and applied_mem.get("moduleId"):
                        pdf_args["scope_type"] = "module"
                        pdf_args["module_id"] = applied_mem["moduleId"]
                        pdf_args["topic"] = applied_mem.get("moduleTitle") or applied_mem.get("topicTitle") or "Модуль курса"
                    elif applied_mem.get("topicId"):
                        pdf_args["scope_type"] = "topic"
                        pdf_args["topic_id"] = applied_mem["topicId"]
                        if applied_mem.get("moduleId"):
                            pdf_args["module_id"] = applied_mem["moduleId"]
                        pdf_args["topic"] = applied_mem.get("topicTitle") or applied_mem.get("stepTitle") or "Практика"
                else:
                    pdf_args["course_id"] = course_hint or ""
                    pdf_args["topic"] = message.strip()[:80]
                pdf_args["title"] = str(pdf_args.get("topic") or "Материалы курса").strip()
            else:
                clean_title = re.sub(
                    r"^(?:пожалуйста[,\s]+)?(?:собери|собрать|сделай|сделать|создай|создать|сгенерируй|сформируй|подготовь|оформи|выгрузи|экспортируй)\s+",
                    "",
                    message.strip(),
                    flags=re.IGNORECASE,
                ).strip()
                clean_title = re.sub(
                    r"^(?:pdf|пдф)[- ]?(?:файл|документ|конспект|шпаргалк[ау]|версию)?\s*",
                    "",
                    clean_title,
                    flags=re.IGNORECASE,
                ).strip(" .:,-—")
                doc_title = (clean_title[:90] if clean_title else "Документ Вектор").capitalize()
                if attachment_text:
                    body_md = attachment_text.strip()
                    subtitle_txt = f"Источник: {attachment_filename}" if attachment_filename else ""
                else:
                    body_md = f"## Запрос\n\n{message.strip()}"
                    subtitle_txt = "Подготовлено в ИИ-ассистенте «Вектор»"
                pdf_args = {
                    "title": doc_title,
                    "subtitle": subtitle_txt,
                    "content_md": body_md,
                }
            res = call("export_pdf", pdf_args)
            if not res.get("ok"):
                return {
                    "ok": True,
                    "mode": "local",
                    "requestId": request_id,
                    "traceId": trace_id,
                    "reply": res.get("error", "Не удалось собрать PDF-документ."),
                    **artifacts,
                }
            pdoc = res["pdfDocument"]
            pages = int(pdoc.get("pageCount") or 1)
            reply = f"Готов PDF-документ «{pdoc.get('title') or pdoc['filename']}» (`{pdoc['filename']}`, {pages} стр.)."
            return {"ok": True, "mode": "local", "requestId": request_id, "traceId": trace_id, "reply": reply, **artifacts}

        # 1. Проверка домашней работы (вложение .sql или текст работы)
        if (
            attachment_text
            or ("домашн" in low and any(k in low for k in ("провер", "разбер", "отзыв", "переда")))
            or ("select " in low and "from " in low)
        ):
            cid = course_hint or default_cid
            if not cid:
                return {
                    "ok": True,
                    "mode": "local",
                    "requestId": request_id,
                    "traceId": trace_id,
                    "reply": "У вас пока нет курсов — сначала создайте курс во вкладке «Курсы», чтобы проверять домашние работы по его критериям.",
                    **artifacts,
                }
            query = "Практика 4" if cid == "db" else "Тема 4"
            res = call(
                "review_submission",
                {
                    "course_id": cid,
                    "assignment_query": query,
                    "submission_text": attachment_text or message,
                    "filename": attachment_filename,
                    "group_name": group_hint,
                },
            )
            if not res.get("ok"):
                return {"ok": True, "mode": "local", "requestId": request_id, "traceId": trace_id, "reply": res.get("error", "Уточните задание или критерии оценивания."), **artifacts}
            br = res["criteriaBreakdown"]
            lines = [
                f"Подготовил редактируемый черновик отзыва ({res['suggestedScore']}/{res['maxScore']} баллов, остаётся черновиком до вашего решения):",
                *[f"- {b['criterion']}: {b['suggestedPoints']}/{b['maxPoints']} — {b['evidence']} Совет: {b['advice']}" for b in br],
                f"Критерии проверены по источнику: {res['sources'][0]['docTitle']} ({res['sources'][0]['section']}).",
            ]
            return {"ok": True, "mode": "local", "requestId": request_id, "traceId": trace_id, "reply": "\n".join(lines), **artifacts}

        # 2. Экспорт редактируемых слайдов PPTX
        if any(k in low for k in ("слайд", "презентац", "pptx")):
            wants_module = any(k in low for k in ("модул", "весь модуль", "по модулю"))
            proposed_mem = session_memory.get("proposedPractice") if isinstance(session_memory, dict) else None
            cid_pres = course_hint or default_cid
            export_args: dict[str, Any] = {
                "course_id": cid_pres,
                "group_name": group_hint,
                "topic": "Агрегация" if "агрег" in low else "SQL JOIN",
                "draft_id": active_draft_id,
            }
            if isinstance(applied_mem, dict) and applied_mem.get("courseId"):
                export_args["course_id"] = applied_mem["courseId"]
                export_args["group_name"] = applied_mem.get("groupName") or group_hint
                added_tids = [str(tid) for tid in (applied_mem.get("addedTopicIds") or []) if str(tid).strip()]
                if len(added_tids) >= 2 and not wants_module:
                    export_args["topic_ids"] = added_tids
                    if applied_mem.get("moduleId"):
                        export_args["module_id"] = applied_mem["moduleId"]
                    export_args["topic"] = applied_mem.get("topicTitle") or applied_mem.get("stepTitle") or "Практика"
                elif wants_module and applied_mem.get("moduleId"):
                    export_args["scope_type"] = "module"
                    export_args["module_id"] = applied_mem["moduleId"]
                    export_args["topic"] = applied_mem.get("moduleTitle") or applied_mem.get("topicTitle") or "Модуль курса"
                elif applied_mem.get("topicId"):
                    export_args["scope_type"] = "topic"
                    export_args["topic_id"] = applied_mem["topicId"]
                    if applied_mem.get("moduleId"):
                        export_args["module_id"] = applied_mem["moduleId"]
                    export_args["topic"] = applied_mem.get("topicTitle") or applied_mem.get("stepTitle") or "Практика"
            elif isinstance(proposed_mem, dict) and (proposed_mem.get("courseId") or proposed_mem.get("draftContent")):
                prop_cid = str(proposed_mem.get("courseId") or "").strip()
                if prop_cid:
                    export_args["course_id"] = prop_cid
                elif not cid_pres:
                    return {
                        "ok": True,
                        "mode": "local",
                        "requestId": request_id,
                        "traceId": trace_id,
                        "reply": "У вас пока нет курсов — сначала создайте курс или прикрепите материалы для презентации.",
                        **artifacts,
                    }
                export_args["group_name"] = proposed_mem.get("groupName") or group_hint
                dc_p = proposed_mem.get("draftContent") if isinstance(proposed_mem.get("draftContent"), dict) else {}
                export_args["topic"] = proposed_mem.get("topic") or dc_p.get("topicTitle") or "Практика"
                if isinstance(dc_p.get("topicsPlan"), list) and dc_p["topicsPlan"]:
                    export_args["topics_plan"] = dc_p["topicsPlan"]
                if isinstance(proposed_mem.get("requirements"), list) and proposed_mem["requirements"]:
                    export_args["extra_requirements"] = proposed_mem["requirements"]
            elif not cid_pres:
                return {
                    "ok": True,
                    "mode": "local",
                    "requestId": request_id,
                    "traceId": trace_id,
                    "reply": "У вас пока нет курсов — сначала создайте курс или прикрепите материалы для презентации.",
                    **artifacts,
                }
            res = call("export_presentation", export_args)
            if not res.get("ok"):
                return {"ok": True, "mode": "local", "requestId": request_id, "traceId": trace_id, "reply": res.get("error", "Не удалось собрать презентацию."), **artifacts}
            pres = res["presentation"]
            src_names = ", ".join(
                f"{s['docTitle']} ({s['section']})" for s in (pres.get("sources") or []) if isinstance(s, dict)
            )
            src_part = f" (источник: {src_names})" if src_names else ""
            title_lbl = pres.get("title") or pres.get("topic") or pres["filename"]
            reply = (
                f"Готова презентация PPTX по теме «{title_lbl}» (`{pres['filename']}`, {pres['slideCount']} сл.){src_part}."
            )
            return {"ok": True, "mode": "local", "requestId": request_id, "traceId": trace_id, "reply": reply, **artifacts}

        # 2.9. Прямой вопрос про текущее локальное время (не показываем календарь, отвечаем текстом)
        if not attachment_text and not is_plan_workflow and _is_clock_time_query(message):
            t_res = call("get_current_time", {})
            if artifacts.get("autoCommand") == "@расписание":
                artifacts["autoCommand"] = None
                artifacts["autoTriggered"] = False
            if artifacts.get("triggeredCommand") == "@расписание":
                artifacts["triggeredCommand"] = None
            reply = (
                f"Сейчас {t_res['timeShort']} ({t_res['timezone']}, UTC{t_res['utcOffset']}), "
                f"{t_res['dateLabel']}."
            )
            return {"ok": True, "mode": "local", "requestId": request_id, "traceId": trace_id, "reply": reply, **artifacts}

        # 3. Запросы к расписанию («Что у меня сегодня?», «Вчера», «Через 38 лет», «На месяце», составные даты)
        is_gemini_general = bool(
            turn_decision is not None
            and getattr(turn_decision, "engine", None) == "gemini_decision_1"
            and hasattr(turn_decision, "is_chat_only")
            and turn_decision.is_chat_only()
            and intent.get("command") != "@расписание"
        )
        if (
            not is_gemini_general
            and (
                routed.get("tool") in {"get_schedule", "show_schedule_card"}
                or (eff_route.zone == "high" and eff_route.intent == "schedule" and not is_plan_workflow)
                or (
                    any(k in low for k in ("что у меня", "какие пары", "расписан", "сегодня", "завтра", "вчера", "позавчера", "послезавтра", "на недел", "на недл", "месяц", "месц", "ближайш"))
                    and not is_plan_workflow
                    and routed.get("tool") != "prepare_assignment_proposal"
                )
            )
        ):
            stand_dt = self.tools._stand_now().date()
            base_sched_args = {
                "period": str((routed.get("args") or {}).get("period") or _infer_schedule_period(low)),
                "course": course_hint,
                "group": group_hint if ("ис-" in low or "пи-" in low) else None,
            }
            sched_args = _apply_temporal_args_to_schedule(message, base_sched_args, stand_dt)
            dec_allowed = getattr(turn_decision, "allowed_tool_names", None) if turn_decision is not None else None
            dec_allow_ui = (
                turn_decision.prob("allow_ui_cards", 1.0) >= 0.45
                if (turn_decision is not None and hasattr(turn_decision, "prob"))
                else True
            )
            forbid_sched_ui = bool(
                _forbids_schedule_card(message)
                or not dec_allow_ui
                or (
                    turn_decision is not None
                    and getattr(turn_decision, "engine", None) == "gemini_decision_1"
                    and dec_allowed is not None
                    and "show_schedule_card" not in tuple(dec_allowed)
                )
            )
            sched_tool_name = "get_schedule" if forbid_sched_ui else "show_schedule_card"
            if forbid_sched_ui and intent.get("command") != "@расписание":
                if artifacts.get("autoCommand") == "@расписание":
                    artifacts["autoCommand"] = None
                    artifacts["autoTriggered"] = False
                if artifacts.get("triggeredCommand") == "@расписание":
                    artifacts["triggeredCommand"] = None
            res = call(sched_tool_name, sched_args)
            if not res.get("ok"):
                return {"ok": True, "mode": "local", "requestId": request_id, "traceId": trace_id, "reply": res.get("error", "Источник расписания недоступен."), **artifacts}
            if res.get("empty"):
                return {"ok": True, "mode": "local", "requestId": request_id, "traceId": trace_id, "reply": res["message"], **artifacts}
            if sched_args.get("ranges"):
                lines = [str(res.get("message") or "Расписание по выбранным датам:")]
            else:
                lines = ["Расписание занятий:"]
            for l in res["lessons"]:
                lines.append(f"- {l['dateIso']} {l['startTime']}–{l['endTime']} · {l['courseTitle']} · {l['groupName']} · {l['kind']} «{l['topic']}» ({l['room']}, {l['status']})")
            return {"ok": True, "mode": "local", "requestId": request_id, "traceId": trace_id, "reply": "\n".join(lines), **artifacts}

        # 3.2. Разговорный / теоретический запрос с высокой уверенностью smalltalk (без лишнего поиска по методичкам)
        is_high_smalltalk = bool(
            (
                eff_route.intent == "smalltalk"
                and routed.get("tool") is None
                and (
                    eff_route.zone == "high"
                    or (eff_route.zone == "medium" and float(eff_route.probability or 0.0) >= 0.55 and float(eff_route.margin or 0.0) >= 0.30)
                )
            )
            or is_gemini_general
        )
        if is_high_smalltalk and not is_plan_workflow:
            return {
                "ok": True,
                "mode": "local",
                "requestId": request_id,
                "traceId": trace_id,
                "reply": "Всё отлично, спасибо! Готов помочь с расписанием на любую дату, требованиями курсов, подготовкой практик, объявлениями и презентациями.",
                **artifacts,
            }

        # 3.5. Подготовка практики / задания с предложением «Новый курс / Дополнить свой курс» (read-only до подтверждения)
        if not is_plan_workflow and routed.get("tool") == "prepare_assignment_proposal":
            res = call("prepare_assignment_proposal", dict(routed.get("args") or {"query": message}))
            reply = str(res.get("summary") or "Подготовил практику. Выберите, создать новый курс или дополнить свой курс.")
            return {"ok": True, "mode": "local", "requestId": request_id, "traceId": trace_id, "reply": reply, **artifacts}

        # 4. Составная подготовка практики / плана на 90 минут + ДЗ со шкалой
        if is_plan_workflow:
            cid = course_hint or default_cid
            if not cid:
                res_prop = call("prepare_assignment_proposal", {"query": message, "group_name": group_hint})
                reply = str(res_prop.get("summary") or "Подготовил практику. Выберите, создать новый курс или дополнить свой курс.")
                return {"ok": True, "mode": "local", "requestId": request_id, "traceId": trace_id, "reply": reply, **artifacts}
            sched_res = call("get_schedule", {"period": "week", "course": cid, "group": group_hint})
            query = "Агрегация" if "агрег" in low else "Практика 4 JOIN"
            mat_res = call("search_course", {"query": query, "course": cid})

            if mat_res.get("hasConflict"):
                c_lines = [f"- {c['docTitle']} ({c['section']}): {c['deliverableFormat']}" for c in mat_res["conflictSources"]]
                reply = (
                    "Обнаружено противоречие в материалах курса (приоритет не задан):\n"
                    + "\n".join(c_lines)
                    + "\nУкажите, какой источник считать приоритетным, перед сохранением задания."
                )
                return {"ok": True, "mode": "local", "requestId": request_id, "traceId": trace_id, "reply": reply, **artifacts}

            matches = mat_res.get("matches") or []
            primary = matches[0] if matches else None
            section = primary["section"] if primary else "Практика 4"
            doc_title = primary["docTitle"] if primary else "Материалы курса"
            rubric = (primary or {}).get("rubric") or [{"name": "INNER и LEFT JOIN", "maxPoints": 6}, {"name": "Сравнение", "maxPoints": 4}]
            scale_str = " + ".join(str(c["maxPoints"]) for c in rubric)
            lessons = sched_res.get("lessons") or []
            target_lesson = lessons[0] if lessons else None
            dur = target_lesson["durationMin"] if target_lesson else 90

            plan = [
                {"stage": "1. Организационный этап и схема таблиц", "minutes": 15, "activity": "Разбор связей таблиц"},
                {"stage": "2. Разбор INNER JOIN и LEFT JOIN", "minutes": 25, "activity": "Демонстрация примеров и NULL"},
                {"stage": "3. Самостоятельная практика на стенде", "minutes": 40, "activity": "Написание двух SQL-запросов"},
                {"stage": "4. Сравнение результатов и выдача ДЗ", "minutes": 10, "activity": f"Обсуждение шкалы {scale_str}"},
            ]
            content_md = (
                f"**Источник требований:** {doc_title} — раздел «{section}».\n\n"
                f"### План занятия ({dur} минут) для группы {group_hint}\n"
                + "\n".join(f"- {p['stage']} — {p['minutes']} мин ({p['activity']})" for p in plan)
                + "\n\n### Домашнее задание (требования курса)\n"
                + (primary["excerpt"] if primary else "Выполните два SQL-запроса (INNER JOIN и LEFT JOIN), сдайте `.sql`-файл и пояснение сравнения.")
                + f"\n- Шкала оценивания: **{scale_str}** баллов.\n"
                + "- Дедлайн: не указан в методических материалах (задайте перед публикацией).\n\n"
                + "### Предложения преподавателю (новое)\n"
                + "- Предлагаю добавить контрольный вопрос о причине появления `NULL` в правых столбцах `LEFT JOIN`."
            )
            dl = _extract_deadline(message)
            save_step_id = f"loc-{len(artifacts['toolsCalled']) + 1}-save_draft"
            t0_save = time.monotonic()
            draft_title = f"{section} · {(target_lesson or {}).get('topic', 'SQL JOIN')} ({group_hint})"
            self._emit_tool_step(
                on_event,
                step_id=save_step_id,
                tname="save_draft",
                args={"kind": "homework", "course_id": cid, "group_name": group_hint, "title": draft_title},
                status="running",
            )
            draft_res = self.tools.save_draft(
                owner_id=owner_id,
                kind="homework",
                course_id=cid,
                group_name=group_hint,
                title=draft_title,
                content_md=content_md,
                plan=plan,
                criteria=rubric,
                proposals=["Добавить контрольный вопрос о NULL при LEFT JOIN"],
                sources=[{"docId": primary["docId"], "docTitle": doc_title, "section": section, "title": primary["title"]}] if primary else [],
                deadline=dl,
                target_duration_min=dur,
                request_id=request_id,
                trace_id=trace_id,
            )
            artifacts["toolsCalled"].append("save_draft")
            self._collect_artifacts(artifacts, draft_res, tool_name="save_draft")
            dur_save = max(1, int(round((time.monotonic() - t0_save) * 1000)))
            st_save = "done" if (not isinstance(draft_res, dict) or draft_res.get("ok", True)) else "error"
            self._emit_tool_step(
                on_event,
                step_id=save_step_id,
                tname="save_draft",
                args={"kind": "homework", "course_id": cid, "group_name": group_hint, "title": draft_title},
                status=st_save,
                result=draft_res if isinstance(draft_res, dict) else None,
                duration_ms=dur_save,
            )
            call("prepare_assignment_proposal", {"query": message, "group_name": group_hint})
            pub_cnt = len(self.tools.store.list_publications(course_id=cid))
            perm_note = (
                "\nРежим разрешений требует вашего ревью перед применением и публикацией."
                if perm_mode in ("review", "default")
                else ""
            )
            reply = (
                f"Подготовил черновик плана занятия ({dur} мин) и домашнего задания для {group_hint} со шкалой {scale_str} "
                f"на основе расписания и «{doc_title}» (раздел «{section}»).\n"
                f"Опубликованных записей сейчас: {pub_cnt} — задание сохранено как черновик и ожидает вашего подтверждения."
                f"{perm_note}\n\n{content_md}"
            )
            return {"ok": True, "mode": "local", "requestId": request_id, "traceId": trace_id, "reply": reply, **artifacts}

        # 5. Запрос на объявление группе (проверка группы, дата/срок, 3 кнопки: чат, WhatsApp, Telegram)
        if is_announcement_query(message):
            res = call(
                "prepare_announcement",
                {
                    "query": message,
                    "course_id": course_hint,
                    "session_memory": session_memory,
                },
            )
            ann_prop = res.get("announcementProposal") if isinstance(res, dict) else None
            ann_cid = (ann_prop.get("courseId") if isinstance(ann_prop, dict) else None) or course_hint or default_cid
            if agent_mode == "work" and isinstance(ann_prop, dict) and ann_prop.get("groupStatus") == "matched" and ann_cid:
                dl = ann_prop.get("deadline") or ann_prop.get("eventDate") or _extract_deadline(message)
                saved = call(
                    "save_draft",
                    {
                        "kind": "announcement",
                        "course_id": ann_cid,
                        "group_name": ann_prop.get("groupName") or group_hint,
                        "title": f"Объявление для группы {ann_prop.get('displayName') or ann_prop.get('groupName') or group_hint}",
                        "content_md": ann_prop.get("announcementText") or message,
                        "deadline": dl,
                    },
                )
                if saved.get("ok"):
                    call("prepare_publish", {"draft_id": saved["draft"]["id"]})
            reply = str(
                res.get("summary")
                or "Подготовил заготовку объявления. Выберите группу, уточните дату или срок и нажмите «Отправить в чат», «WhatsApp» или «Telegram»."
            )
            return {"ok": True, "mode": "local", "requestId": request_id, "traceId": trace_id, "reply": reply, **artifacts}

        # 5.5. Публикация/раскрытие задания из памяти чата или скрытых тем курса (без автопубликации)
        if is_pub_assign:
            known_grps = [
                g
                for c in self.tools.store.list_courses(owner_id=owner_id)
                for g in (c.get("groups") or [])
            ]
            explicit_grp = extract_group_from_query(message, known_grps)
            res = call(
                "prepare_publish",
                {
                    "query": message,
                    "group_name": explicit_grp or None,
                    "course_id": course_hint,
                    "session_memory": session_memory,
                },
            )
            reply = str(res.get("summary") or "Выберите курс, модуль и скрытое задание для публикации.")
            return {"ok": True, "mode": "local", "requestId": request_id, "traceId": trace_id, "reply": reply, **artifacts}

        # 6. Запрос задать дедлайн / опубликовать существующий черновик -> ТОЛЬКО предпросмотр
        if any(k in low for k in ("опубликуй", "публик", "задай срок", "установи срок")):
            dl = _extract_deadline(message)
            target_draft = self.tools.store.get_draft(active_draft_id) if active_draft_id else None
            if target_draft is None:
                drafts = self.tools.store.list_drafts(course_id=course_hint, owner_id=owner_id)
                target_draft = drafts[0] if drafts else None
            if target_draft is None:
                return {
                    "ok": True,
                    "mode": "local",
                    "requestId": request_id,
                    "traceId": trace_id,
                    "reply": "Нет активного черновика для публикации. Сначала подготовьте задание или объявление.",
                    **artifacts,
                }
            if dl:
                upd = self.tools.save_draft(
                    owner_id=owner_id,
                    draft_id=target_draft["id"],
                    kind=target_draft["kind"],
                    course_id=target_draft["courseId"],
                    group_name=target_draft["groupName"],
                    title=target_draft["title"],
                    content_md=target_draft["contentMd"],
                    deadline=dl,
                    request_id=request_id,
                    trace_id=trace_id,
                )
                artifacts["toolsCalled"].append("save_draft")
                self._collect_artifacts(artifacts, upd, tool_name="save_draft")
            prev_res = call("prepare_publish", {"draft_id": target_draft["id"]})
            if not prev_res.get("ok"):
                return {"ok": True, "mode": "local", "requestId": request_id, "traceId": trace_id, "reply": prev_res.get("error", "Укажите срок сдачи."), **artifacts}
            p = prev_res["preview"]
            reply = (
                f"Подготовлен предпросмотр публикации (записей опубликовано пока 0):\n"
                f"- Курс: {p['courseTitle']}\n- Группа: {p['groupName']}\n- Срок: {p['deadline'] or 'не задан'}\n- Версия: v{p['version']}\n"
                "Нажмите «Подтвердить и опубликовать» в панели предпросмотра."
            )
            return {"ok": True, "mode": "local", "requestId": request_id, "traceId": trace_id, "reply": reply, **artifacts}

        # 7. Поиск по материалам, дедлайн, требования, неоднозначность и конфликт PDF (с кафедрой и предложением)
        res = call(
            "show_course_requirements",
            {"query": message, "course": course_hint, "scope": "department", "include_proposal": True},
        )
        if not res.get("ok"):
            return {"ok": True, "mode": "local", "requestId": request_id, "traceId": trace_id, "reply": res.get("error", "Материалы не найдены."), **artifacts}
        if res.get("needsClarification"):
            names = ", ".join(f"«{c['courseTitle']}»" for c in res["courseChoices"])
            return {
                "ok": True,
                "mode": "local",
                "requestId": request_id,
                "traceId": trace_id,
                "reply": f"Эта тема встречается сразу в нескольких курсах: {names}. Уточните, какой курс вам нужен.",
                **artifacts,
            }
        if res.get("hasConflict"):
            lines = ["Найдено противоречие между источниками курса (приоритет не задан):"]
            for s in res["conflictSources"]:
                lines.append(f"- {s['docTitle']} ({s['section']}): {s['deliverableFormat']}")
            lines.append("Пожалуйста, выберите, какой источник является приоритетным.")
            return {"ok": True, "mode": "local", "requestId": request_id, "traceId": trace_id, "reply": "\n".join(lines), **artifacts}
        matches = res.get("matches") or []
        reqs = res.get("requirements") or []
        primary_list = matches or reqs
        if not primary_list:
            if agent_mode == "chat":
                return {
                    "ok": True,
                    "mode": "local",
                    "requestId": request_id,
                    "traceId": trace_id,
                    "reply": "По вашему вопросу прямых совпадений в методических материалах курсов нет. В режиме «Чат» я могу подсказать расписание и требования из курсов, а для создания заданий, планов и презентаций переключитесь на «Работу».",
                    **artifacts,
                }
            return {"ok": True, "mode": "local", "requestId": request_id, "traceId": trace_id, "reply": "По этому запросу подходящих материалов курса не найдено.", **artifacts}

        m = dict(primary_list[0])
        if matches and reqs:
            matched_req = next(
                (
                    rq
                    for rq in reqs
                    if rq.get("id") == m.get("id")
                    or (rq.get("courseId") == m.get("courseId") and rq.get("section") == m.get("section"))
                ),
                reqs[0],
            )
            for key, val in matched_req.items():
                if val and not m.get(key):
                    m[key] = val

        reply = _format_requirements_reply(m, res, low)
        return {"ok": True, "mode": "local", "requestId": request_id, "traceId": trace_id, "reply": reply, **artifacts}
