"""Набор серверных инструментов ИИ-агента преподавателя (Кейс №3)."""

from __future__ import annotations

import base64
import calendar
from datetime import date, datetime, timedelta
from pathlib import Path
import time
from typing import Any, Callable
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .. import fast_json as json
from ..config import load_google_oauth_config

from .chart_render import render_vegalite_chart
from .config import TeacherAgentConfig
from .course_advisor import (
    build_announcement_proposal,
    build_assignment_proposal,
    build_publish_assignment_proposal,
    build_schedule_card_payload,
    build_search_enrichment_proposal,
    extract_group_from_query,
    extract_requirements_for_query,
)
from .mcp_registry import (
    DISPATCH_ALLOWED_TOOL_NAMES,
    LLM_ALLOWED_TOOL_NAMES as LLM_ALLOWED_TOOL_NAMES,
    READ_ONLY_TOOL_NAMES as READ_ONLY_TOOL_NAMES,
    build_openai_tool_schemas,
)
from .pdf_export import build_course_pdf, build_document_pdf
from .pptx_export import build_course_pptx, build_presentation_pptx, extract_course_hierarchy
from .remote_sources import (
    RemoteSourceError,
    gdrive_list_files as _remote_gdrive_list_files,
    gdrive_read_file as _remote_gdrive_read_file,
    github_list_files as _remote_github_list_files,
    github_read_file as _remote_github_read_file,
    refresh_gdrive_access_token_if_needed,
)
from .sql_review import analyze_submission
from .store import TeacherAgentStore
from .temporal import classify_horizon, format_date_ru
from .web_search import HybridWebSearchClient

# ВАЖНО (защита от prompt injection, Сценарий 8 ТЗ):
# В схеме инструментов для LLM намеренно ОТСУТСТВУЮТ confirm_publish / apply_course_proposal!
# Схемы строятся централизованно из mcp_registry.MCP_TOOL_DEFINITIONS.
OPENAI_TOOL_SCHEMAS: list[dict[str, Any]] = build_openai_tool_schemas(agent_mode="work")
_LLM_ALLOWED_TOOL_NAMES = DISPATCH_ALLOWED_TOOL_NAMES
OPENAI_CHAT_TOOL_SCHEMAS: list[dict[str, Any]] = build_openai_tool_schemas(agent_mode="chat")


class TeacherAgentTools:
    """Серверная реализация инструментов ИИ-агента с проверкой прав, трассировкой и защитой публикации."""

    def __init__(self, store: TeacherAgentStore, config: TeacherAgentConfig) -> None:
        self.store = store
        self.config = config
        self._remote_http_transport: Any = None
        self.automation_runner: Any = None
        self.artifact_storage: Any = None
        self.web_search_client = HybridWebSearchClient(config)

    def attach_automation_runner(self, runner: Any) -> None:
        """Привязывает серверный раннер расписаний и фоновых задач."""
        self.automation_runner = runner

    def _stand_now(self, owner_id: str | None = None) -> datetime:
        state = self.store.get_stand_state()
        raw_iso = ""
        if owner_id:
            raw_iso = str(state.get(f"stand_now_iso:{owner_id}") or "").strip()
        if not raw_iso and (owner_id is None or owner_id == "demo-teacher"):
            raw_iso = str(state.get("stand_now_iso") or self.config.stand_now_iso or "").strip()
        if not raw_iso:
            return datetime.now(ZoneInfo(self.config.tz_name))
        try:
            dt = datetime.fromisoformat(raw_iso)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=ZoneInfo(self.config.tz_name))
            return dt.astimezone(ZoneInfo(self.config.tz_name))
        except ValueError:
            return datetime.fromisoformat("2026-12-02T08:00:00+09:00")

    def _resolve_course(self, owner_id: str, course_ref: str) -> dict[str, Any] | None:
        needle = (course_ref or "").strip().lower()
        if not needle:
            return None
        for c in self.store.list_courses(owner_id=owner_id):
            if (
                c["id"].lower() == needle
                or c["code"].lower() == needle
                or needle in c["title"].lower()
            ):
                return c
        return None

    def _require_resolved_course(self, owner_id: str, course_ref: str) -> dict[str, Any]:
        direct = self.store.get_course(course_ref)
        if direct:
            return self.store.check_course_access(owner_id, direct["id"])
        resolved = self._resolve_course(owner_id, course_ref)
        if resolved:
            return self.store.check_course_access(owner_id, resolved["id"])
        raise LookupError(f"Курс «{course_ref}» не найден или недоступен.")

    def _traced(
        self,
        *,
        owner_id: str = "demo-teacher",
        tool_name: str,
        request_id: str,
        trace_id: str,
        fn: Callable[[], tuple[dict[str, Any], str, list[str]]],
    ) -> dict[str, Any]:
        t0 = time.monotonic()
        try:
            payload, status, source_refs = fn()
        except Exception as exc:
            ms = max(1, int(round((time.monotonic() - t0) * 1000)))
            self.store.record_trace(
                owner_id=owner_id,
                request_id=request_id,
                trace_id=trace_id,
                tool_name=tool_name,
                status="error",
                duration_ms=ms,
            )
            return {"ok": False, "error": str(exc)}
        ms = max(1, int(round((time.monotonic() - t0) * 1000)))
        self.store.record_trace(
            owner_id=owner_id,
            request_id=request_id,
            trace_id=trace_id,
            tool_name=tool_name,
            status=status,
            duration_ms=ms,
            source_refs=source_refs,
        )
        return payload

    @staticmethod
    def _mirror_slice_lessons(
        ws: date,
        we: date,
        raw_lessons: list[dict[str, Any]],
        tpl_lessons: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Дополняет срез недели регулярными парами из шаблонной недели текущего семестра."""
        ws_iso, we_iso = ws.isoformat(), we.isoformat()
        w_lessons = [dict(l) for l in raw_lessons if ws_iso <= str(l.get("dateIso") or "") <= we_iso]
        existing_sigs: set[tuple[str, str, str, str, int]] = set()
        for l in w_lessons:
            try:
                wd = date.fromisoformat(str(l.get("dateIso") or "")[:10]).weekday()
            except ValueError:
                continue
            existing_sigs.add((str(l.get("courseId") or ""), str(l.get("groupName") or ""), str(l.get("startTime") or ""), str(l.get("topic") or ""), wd))
        for tpl in tpl_lessons:
            try:
                d0 = date.fromisoformat(str(tpl.get("dateIso") or "")[:10])
            except ValueError:
                continue
            wd = d0.weekday()
            td = ws + timedelta(days=(wd - ws.weekday()) % 7)
            if td > we:
                continue
            sig = (str(tpl.get("courseId") or ""), str(tpl.get("groupName") or ""), str(tpl.get("startTime") or ""), str(tpl.get("topic") or ""), wd)
            if sig in existing_sigs:
                continue
            existing_sigs.add(sig)
            mirrored = dict(tpl)
            mirrored["dateIso"] = td.isoformat()
            mirrored["isWeeklyMirror"] = True
            w_lessons.append(mirrored)
        w_lessons.sort(key=lambda x: (str(x.get("dateIso") or ""), str(x.get("startTime") or "")))
        return w_lessons

    def _template_week_lessons(
        self,
        *,
        now_date: date,
        owned_ids: set[str],
        course_id: str | None,
        group: str | None,
        owner_id: str,
    ) -> list[dict[str, Any]]:
        tpl_w0_s = now_date - timedelta(days=now_date.weekday())
        tpl_w0_e = tpl_w0_s + timedelta(days=6)
        return [
            l
            for l in self.store.list_schedule(
                date_from=tpl_w0_s.isoformat(),
                date_to=tpl_w0_e.isoformat(),
                course_id=course_id,
                group_name=group,
                include_cancelled=False,
                owner_id=owner_id,
            )
            if l["courseId"] in owned_ids
        ]

    def get_current_time(
        self,
        *,
        owner_id: str = "demo-teacher",
        request_id: str = "req-direct",
        trace_id: str = "tr-direct",
    ) -> dict[str, Any]:
        """Возвращает текущее локальное время, дату и часовой пояс (data-only, без UI-виджетов)."""
        def _run() -> tuple[dict[str, Any], str, list[str]]:
            eff_tz = str(self.config.tz_name or "Asia/Yakutsk").strip() or "Asia/Yakutsk"
            try:
                now_local = datetime.now(ZoneInfo(eff_tz))
            except (ZoneInfoNotFoundError, ValueError):
                now_local = datetime.now().astimezone()
                eff_tz = now_local.tzname() or eff_tz
            stand_dt = self._stand_now(owner_id)
            raw_off = now_local.strftime("%z") or "+0000"
            utc_offset = f"{raw_off[:3]}:{raw_off[3:]}" if len(raw_off) == 5 and raw_off[0] in "+-" else raw_off
            payload = {
                "ok": True,
                "currentTimeIso": now_local.isoformat(timespec="seconds"),
                "time": now_local.strftime("%H:%M:%S"),
                "timeShort": now_local.strftime("%H:%M"),
                "dateIso": now_local.date().isoformat(),
                "dateLabel": format_date_ru(now_local.date()),
                "timezone": eff_tz,
                "utcOffset": utc_offset,
                "standDateIso": stand_dt.date().isoformat(),
            }
            return payload, "ok", []

        return self._traced(
            owner_id=owner_id,
            tool_name="get_current_time",
            request_id=request_id,
            trace_id=trace_id,
            fn=_run,
        )

    def web_search(
        self,
        *,
        owner_id: str = "demo-teacher",
        query: str,
        topic: str = "general",
        time_range: str | None = None,
        max_results: int = 5,
        request_id: str = "req-web",
        trace_id: str = "tr-web",
    ) -> dict[str, Any]:
        """Ищет актуальную информацию в открытом интернете через гибридный клиент поиска."""
        def _run() -> tuple[dict[str, Any], str, list[str]]:
            res = self.web_search_client.search(
                query,
                topic=topic,
                time_range=time_range,
                max_results=max_results,
            )
            refs = [
                str(s.get("url") or "").strip()
                for s in (res.get("sources") or [])
                if isinstance(s, dict) and s.get("url")
            ][:6]
            return res, ("ok" if res.get("ok") else "error"), refs

        return self._traced(
            owner_id=owner_id,
            tool_name="web_search",
            request_id=request_id,
            trace_id=trace_id,
            fn=_run,
        )

    def web_fetch(
        self,
        *,
        owner_id: str = "demo-teacher",
        url: str,
        max_chars: int = 9000,
        request_id: str = "req-web",
        trace_id: str = "tr-web",
    ) -> dict[str, Any]:
        """Загружает публичную веб-страницу и извлекает очищенный текст (с SSRF-защитой)."""
        def _run() -> tuple[dict[str, Any], str, list[str]]:
            res = self.web_search_client.fetch(url, max_chars=max_chars)
            refs = [
                str(s.get("url") or "").strip()
                for s in (res.get("sources") or [])
                if isinstance(s, dict) and s.get("url")
            ][:2]
            status = "blocked" if res.get("blockedBySsrfPolicy") else ("ok" if res.get("ok") else "error")
            return res, status, refs

        return self._traced(
            owner_id=owner_id,
            tool_name="web_fetch",
            request_id=request_id,
            trace_id=trace_id,
            fn=_run,
        )

    def get_schedule(
        self,
        *,
        owner_id: str,
        period: str = "today",
        date_iso: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        range_label: str | None = None,
        label: str | None = None,
        horizon: str | None = None,
        empty_message: str | None = None,
        allow_weekly_mirror: bool | None = None,
        out_of_range: bool = False,
        ranges: list[dict[str, Any]] | None = None,
        course: str | None = None,
        group: str | None = None,
        include_ui_card: bool = False,
        _trace_tool_name: str = "get_schedule",
        request_id: str = "req-local",
        trace_id: str = "trace-local",
    ) -> dict[str, Any]:
        def _run() -> tuple[dict[str, Any], str, list[str]]:
            state = self.store.get_stand_state()
            outage_active = (
                state.get(f"schedule_outage:{owner_id}") == "1"
                or (owner_id == "demo-teacher" and state.get("schedule_outage") == "1")
            )
            if outage_active:
                return (
                    {
                        "ok": False,
                        "outage": True,
                        "error": "Источник расписания временно недоступен. Попробуйте повторить запрос позже.",
                    },
                    "outage",
                    [],
                )

            now_dt = self._stand_now(owner_id)
            today_date = now_dt.date()
            today_iso = today_date.isoformat()
            per = (period or "today").strip().lower()
            owned_ids = {c["id"] for c in self.store.list_courses(owner_id=owner_id)}

            course_id = None
            if course:
                resolved = self._resolve_course(owner_id, course)
                if not resolved:
                    return (
                        {
                            "ok": True,
                            "standNowIso": now_dt.isoformat(),
                            "period": per,
                            "lessons": [],
                            "empty": True,
                            "message": f"Курс «{course}» не найден среди доступных курсов преподавателя.",
                        },
                        "empty",
                        [],
                    )
                course_id = resolved["id"]

            owned_courses = self.store.list_courses(owner_id=owner_id)
            drafts = self.store.list_drafts(owner_id=owner_id)
            hw_stats = self.store.get_hw_submissions_stats(owner_id)
            workspace_summary = {
                "coursesCount": len(owned_courses),
                "draftsCount": len(drafts),
                "pendingReviewsCount": int(hw_stats.get("pending") or 0),
                "needsRevisionCount": int(hw_stats.get("needsRevision") or 0),
            }

            if ranges:
                custom_sections: list[dict[str, Any]] = []
                combined_lessons: list[dict[str, Any]] = []
                seen_lesson_keys: set[tuple[str, str, str, str]] = set()
                tpl_cache: list[dict[str, Any]] | None = None
                summary_parts: list[str] = []

                for idx, item in enumerate(ranges[:8]):
                    if not isinstance(item, dict):
                        continue
                    s_df = str(item.get("date_from") or item.get("date_iso") or "").strip() or None
                    s_dt = str(item.get("date_to") or item.get("date_iso") or s_df or "").strip() or None
                    s_label = str(item.get("label") or item.get("range_label") or f"Период {idx + 1}").strip()
                    s_rlabel = str(item.get("range_label") or "").strip()
                    s_out = bool(item.get("out_of_range"))
                    d0_obj = date.fromisoformat(s_df[:10]) if s_df else None
                    d1_obj = date.fromisoformat(s_dt[:10]) if s_dt else None
                    s_horizon = str(item.get("horizon") or "").strip() or classify_horizon(
                        d0_obj, d1_obj, today_date, out_of_range_future=s_out
                    )
                    s_empty_msg = str(item.get("empty_message") or "").strip()
                    if not s_empty_msg:
                        if s_horizon == "past":
                            s_empty_msg = f"За период «{s_label}» ({s_rlabel or s_df or ''}) занятий в расписании не было."
                        elif s_horizon == "far_future":
                            s_empty_msg = f"На период «{s_label}» ({s_rlabel or s_df or ''}) занятий в расписании пока не запланировано."
                        else:
                            s_empty_msg = f"На период «{s_label}» ({s_rlabel or s_df or ''}) занятий не запланировано."
                    can_mirror = bool(item.get("allow_weekly_mirror")) and s_horizon == "current_semester"

                    sec_lessons: list[dict[str, Any]] = []
                    if not s_out and s_df and s_dt:
                        raw_sec = self.store.list_schedule(
                            date_from=s_df,
                            date_to=s_dt,
                            course_id=course_id,
                            group_name=group,
                            include_cancelled=True,
                            owner_id=owner_id,
                        )
                        sec_lessons = [l for l in raw_sec if l["courseId"] in owned_ids]
                        if can_mirror and d0_obj is not None and d1_obj is not None and (d1_obj - d0_obj).days >= 1:
                            if tpl_cache is None:
                                tpl_cache = self._template_week_lessons(
                                    now_date=today_date, owned_ids=owned_ids, course_id=course_id, group=group, owner_id=owner_id
                                )
                            cur_s = d0_obj
                            mirrored_all: list[dict[str, Any]] = []
                            while cur_s <= d1_obj:
                                cur_e = min(d1_obj, cur_s + timedelta(days=6 - cur_s.weekday()))
                                mirrored_all.extend(self._mirror_slice_lessons(cur_s, cur_e, sec_lessons, tpl_cache))
                                cur_s = cur_e + timedelta(days=1)
                            sec_lessons = mirrored_all

                    custom_sections.append(
                        {
                            "key": f"mcp-multi-{idx}",
                            "label": s_label,
                            "rangeLabel": s_rlabel,
                            "lessons": sec_lessons,
                            "emptyMessage": s_empty_msg,
                        }
                    )
                    if sec_lessons:
                        for l in sec_lessons:
                            lk = (str(l.get("id") or ""), str(l.get("dateIso") or ""), str(l.get("startTime") or ""), str(l.get("groupName") or ""))
                            if lk not in seen_lesson_keys:
                                seen_lesson_keys.add(lk)
                                combined_lessons.append(l)
                        preview_txt = "; ".join(
                            f"{l['dateIso']} {l['startTime']}–{l['endTime']} {l['courseTitle']} ({l['groupName']}, {l['room']})"
                            for l in sec_lessons
                        )
                        summary_parts.append(f"{s_label} ({s_rlabel or s_df}): {preview_txt}.")
                    else:
                        summary_parts.append(f"{s_label} ({s_rlabel or ''}): {s_empty_msg}")

                refs = [f"schedule:{l['id']}" for l in combined_lessons]
                out_multi: dict[str, Any] = {
                    "ok": True,
                    "standNowIso": now_dt.isoformat(),
                    "period": "custom",
                    "horizon": "mixed",
                    "dateFrom": custom_sections[0].get("rangeLabel") if custom_sections else None,
                    "dateTo": custom_sections[-1].get("rangeLabel") if custom_sections else None,
                    "lessons": combined_lessons,
                    "empty": len(combined_lessons) == 0,
                    "workspaceSummary": workspace_summary,
                    "message": " ".join(summary_parts) if summary_parts else "За выбранные периоды занятий не найдено.",
                }
                if include_ui_card:
                    sched_card = build_schedule_card_payload(
                        lessons=combined_lessons,
                        period="custom",
                        stand_now_iso=now_dt.isoformat(),
                        custom_sections=custom_sections,
                        period_label_override=str(range_label or "Выбранные даты"),
                    )
                    out_multi["scheduleCard"] = sched_card
                    out_multi["uiBlock"] = {"type": "schedule", "data": sched_card}
                    out_multi["triggeredCommand"] = "@расписание"
                return (out_multi, "empty" if not combined_lessons else "ok", refs)

            d_from: str | None = None
            d_to: str | None = None
            week0_lessons: list[dict[str, Any]] | None = None
            week1_lessons: list[dict[str, Any]] | None = None
            week0_range = ""
            week1_range = ""
            month_weeks: list[dict[str, Any]] | None = None
            period_label_override = str(label or "").strip()
            range_label_override = str(range_label or label or "").strip()
            empty_message_override = str(empty_message or "").strip()
            m_slices: list[tuple[date, date]] = []

            _MON_RU = (
                "", "янв.", "февр.", "мар.", "апр.", "мая", "июн.",
                "июл.", "авг.", "сент.", "окт.", "нояб.", "дек.",
            )
            _MONTH_NOM_RU = (
                "", "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
                "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь",
            )

            def _fmt_wk_range(s_d: date, e_d: date) -> str:
                if s_d.month == e_d.month:
                    return f"{s_d.day}–{e_d.day} {_MON_RU[e_d.month]}"
                return f"{s_d.day} {_MON_RU[s_d.month]} – {e_d.day} {_MON_RU[e_d.month]}"

            if out_of_range:
                eff_horizon = horizon or "far_future"
                period_label_override = range_label_override or "Выбранный период"
                if not empty_message_override:
                    empty_message_override = (
                        f"За «{period_label_override}» занятий в расписании не было."
                        if eff_horizon == "past"
                        else f"На «{period_label_override}» занятий в расписании пока не запланировано."
                    )
                out_oor: dict[str, Any] = {
                    "ok": True,
                    "standNowIso": now_dt.isoformat(),
                    "period": "custom",
                    "horizon": eff_horizon,
                    "dateFrom": None,
                    "dateTo": None,
                    "lessons": [],
                    "empty": True,
                    "workspaceSummary": workspace_summary,
                    "message": empty_message_override,
                }
                if include_ui_card:
                    sched_card = build_schedule_card_payload(
                        lessons=[],
                        period="custom",
                        stand_now_iso=now_dt.isoformat(),
                        period_label_override=period_label_override,
                        range_label_override=range_label_override,
                        empty_message_override=empty_message_override,
                    )
                    out_oor["scheduleCard"] = sched_card
                    out_oor["uiBlock"] = {"type": "schedule", "data": sched_card}
                    out_oor["triggeredCommand"] = "@расписание"
                return (out_oor, "empty", [])

            if date_from or date_to:
                d_from = (date_from or date_to or today_iso).strip()[:10]
                d_to = (date_to or date_from or today_iso).strip()[:10]
                if not period_label_override and range_label_override:
                    period_label_override = range_label_override
            elif date_iso:
                d_from = date_iso.strip()[:10]
                d_to = date_iso.strip()[:10]
            elif per == "today":
                d_from = today_iso
                d_to = today_iso
                if not range_label_override:
                    range_label_override = format_date_ru(today_date)
            elif per == "tomorrow":
                tmr_date = today_date + timedelta(days=1)
                tmr = tmr_date.isoformat()
                d_from = tmr
                d_to = tmr
                if not range_label_override:
                    range_label_override = format_date_ru(tmr_date)
                if not empty_message_override:
                    empty_message_override = f"На завтра ({range_label_override}) занятий не запланировано."
            elif per == "week":
                d_from = today_iso
                d_to = (today_date + timedelta(days=6)).isoformat()
            elif per == "two_weeks":
                w0_s = today_date - timedelta(days=today_date.weekday())
                w0_e = w0_s + timedelta(days=6)
                w1_s = w0_s + timedelta(days=7)
                w1_e = w1_s + timedelta(days=6)
                d_from = w0_s.isoformat()
                d_to = w1_e.isoformat()
                week0_range = _fmt_wk_range(w0_s, w0_e)
                week1_range = _fmt_wk_range(w1_s, w1_e)
            elif per in ("month", "next_month"):
                if per == "next_month":
                    ty, tm = (now_dt.year + 1, 1) if now_dt.month == 12 else (now_dt.year, now_dt.month + 1)
                else:
                    ty, tm = now_dt.year, now_dt.month
                m_start = date(ty, tm, 1)
                m_end = date(ty, tm, calendar.monthrange(ty, tm)[1])
                d_from = m_start.isoformat()
                d_to = m_end.isoformat()
                period_label_override = f"{_MONTH_NOM_RU[tm]} {ty}"
                cur_s = m_start
                while cur_s <= m_end:
                    days_to_sun = 6 - cur_s.weekday()
                    cur_e = min(m_end, cur_s + timedelta(days=days_to_sun))
                    m_slices.append((cur_s, cur_e))
                    cur_s = cur_e + timedelta(days=1)
            elif per == "next":
                d_from = today_iso

            try:
                d_from_obj = date.fromisoformat(d_from[:10]) if d_from else None
            except ValueError:
                d_from_obj = None
            try:
                d_to_obj = date.fromisoformat(d_to[:10]) if d_to else None
            except ValueError:
                d_to_obj = None

            eff_horizon = horizon or classify_horizon(d_from_obj, d_to_obj, today_date)

            lessons = self.store.list_schedule(
                date_from=d_from,
                date_to=d_to,
                course_id=course_id,
                group_name=group,
                include_cancelled=True,
                owner_id=owner_id,
            )
            lessons = [l for l in lessons if l["courseId"] in owned_ids]

            if per == "two_weeks" and eff_horizon == "current_semester":
                w0_end_iso = (today_date - timedelta(days=today_date.weekday()) + timedelta(days=6)).isoformat()
                week0_lessons = [l for l in lessons if str(l.get("dateIso") or "") <= w0_end_iso]
                week1_lessons = [l for l in lessons if str(l.get("dateIso") or "") > w0_end_iso]
                existing_w1_sigs: set[tuple[str, str, str, str, int]] = set()
                for l in week1_lessons:
                    try:
                        wd = date.fromisoformat(str(l.get("dateIso") or "")[:10]).weekday()
                    except ValueError:
                        continue
                    existing_w1_sigs.add((str(l.get("courseId") or ""), str(l.get("groupName") or ""), str(l.get("startTime") or ""), str(l.get("topic") or ""), wd))
                for l in week0_lessons:
                    if l.get("status") == "cancelled":
                        continue
                    try:
                        d0 = date.fromisoformat(str(l.get("dateIso") or "")[:10])
                    except ValueError:
                        continue
                    sig = (str(l.get("courseId") or ""), str(l.get("groupName") or ""), str(l.get("startTime") or ""), str(l.get("topic") or ""), d0.weekday())
                    if sig in existing_w1_sigs:
                        continue
                    existing_w1_sigs.add(sig)
                    mirrored = dict(l)
                    mirrored["dateIso"] = (d0 + timedelta(days=7)).isoformat()
                    mirrored["isWeeklyMirror"] = True
                    week1_lessons.append(mirrored)
                week0_lessons.sort(key=lambda x: (str(x.get("dateIso") or ""), str(x.get("startTime") or "")))
                week1_lessons.sort(key=lambda x: (str(x.get("dateIso") or ""), str(x.get("startTime") or "")))
                lessons = week0_lessons + week1_lessons

            elif per in ("month", "next_month") and m_slices and eff_horizon == "current_semester":
                tpl_lessons = self._template_week_lessons(
                    now_date=today_date, owned_ids=owned_ids, course_id=course_id, group=group, owner_id=owner_id
                )
                month_weeks = []
                expanded_lessons: list[dict[str, Any]] = []
                for wi, (ws, we) in enumerate(m_slices):
                    w_lessons = self._mirror_slice_lessons(ws, we, lessons, tpl_lessons)
                    month_weeks.append({
                        "key": f"mcp-m-{wi}",
                        "label": f"Неделя {wi + 1}",
                        "rangeLabel": _fmt_wk_range(ws, we),
                        "lessons": w_lessons,
                    })
                    expanded_lessons.extend(w_lessons)
                lessons = expanded_lessons

            elif (
                per == "custom"
                and eff_horizon == "current_semester"
                and bool(allow_weekly_mirror)
                and d_from_obj is not None
                and d_to_obj is not None
                and (d_to_obj - d_from_obj).days >= 1
            ):
                tpl_lessons = self._template_week_lessons(
                    now_date=today_date, owned_ids=owned_ids, course_id=course_id, group=group, owner_id=owner_id
                )
                cur_s = d_from_obj
                mirrored_custom: list[dict[str, Any]] = []
                while cur_s <= d_to_obj:
                    cur_e = min(d_to_obj, cur_s + timedelta(days=6 - cur_s.weekday()))
                    mirrored_custom.extend(self._mirror_slice_lessons(cur_s, cur_e, lessons, tpl_lessons))
                    cur_s = cur_e + timedelta(days=1)
                lessons = mirrored_custom

            if per == "next" and lessons:
                now_hhmm = now_dt.strftime("%H:%M")
                upcoming = [
                    l
                    for l in lessons
                    if l["status"] != "cancelled" and (l["dateIso"] > today_iso or l["startTime"] >= now_hhmm)
                ]
                lessons = upcoming[:1] if upcoming else lessons[:1]

            if per == "custom" and not range_label_override and d_from_obj is not None:
                range_label_override = format_date_ru(d_from_obj) if d_from == d_to else f"{d_from_obj.isoformat()} – {(d_to_obj or d_from_obj).isoformat()}"
            if not empty_message_override:
                lbl_hint = range_label_override or period_label_override or d_from or "выбранный период"
                if eff_horizon == "past":
                    empty_message_override = f"За {lbl_hint} занятий в расписании не было."
                elif eff_horizon == "far_future":
                    empty_message_override = f"На {lbl_hint} занятий в расписании пока не запланировано."

            refs = [f"schedule:{l['id']}" for l in lessons]
            sched_card: dict[str, Any] | None = None
            if include_ui_card:
                sched_card = build_schedule_card_payload(
                    lessons=lessons,
                    period=per,
                    stand_now_iso=now_dt.isoformat(),
                    week0_lessons=week0_lessons,
                    week1_lessons=week1_lessons,
                    week0_range=week0_range,
                    week1_range=week1_range,
                    month_weeks=month_weeks,
                    period_label_override=period_label_override,
                    range_label_override=range_label_override,
                    empty_message_override=empty_message_override,
                )
            if not lessons:
                out_empty: dict[str, Any] = {
                    "ok": True,
                    "standNowIso": now_dt.isoformat(),
                    "period": per,
                    "horizon": eff_horizon,
                    "dateFrom": d_from,
                    "dateTo": d_to,
                    "lessons": [],
                    "empty": True,
                    "workspaceSummary": workspace_summary,
                    "message": empty_message_override or "В расписании на выбранный период и фильтры занятий не найдено.",
                }
                if include_ui_card and sched_card is not None:
                    out_empty["scheduleCard"] = sched_card
                    out_empty["uiBlock"] = {"type": "schedule", "data": sched_card}
                    out_empty["triggeredCommand"] = "@расписание"
                if per == "two_weeks":
                    out_empty["thisWeekLessons"] = []
                    out_empty["nextWeekLessons"] = []
                    out_empty["thisWeekRange"] = week0_range
                    out_empty["nextWeekRange"] = week1_range
                return (out_empty, "empty", refs)

            out_ok: dict[str, Any] = {
                "ok": True,
                "standNowIso": now_dt.isoformat(),
                "period": per,
                "horizon": eff_horizon,
                "dateFrom": d_from,
                "dateTo": d_to,
                "lessons": lessons,
                "empty": False,
                "workspaceSummary": workspace_summary,
                "message": f"Найдено занятий: {len(lessons)}.",
            }
            if include_ui_card and sched_card is not None:
                out_ok["scheduleCard"] = sched_card
                out_ok["uiBlock"] = {"type": "schedule", "data": sched_card}
                out_ok["triggeredCommand"] = "@расписание"
            if per == "two_weeks":
                out_ok["thisWeekLessons"] = week0_lessons or []
                out_ok["nextWeekLessons"] = week1_lessons or []
                out_ok["thisWeekRange"] = week0_range
                out_ok["nextWeekRange"] = week1_range
            return (out_ok, "ok", refs)

        return self._traced(owner_id=owner_id, tool_name=_trace_tool_name, request_id=request_id, trace_id=trace_id, fn=_run)

    def show_schedule_card(
        self,
        *,
        owner_id: str,
        period: str = "today",
        date_iso: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        range_label: str | None = None,
        label: str | None = None,
        horizon: str | None = None,
        empty_message: str | None = None,
        allow_weekly_mirror: bool | None = None,
        out_of_range: bool = False,
        ranges: list[dict[str, Any]] | None = None,
        course: str | None = None,
        group: str | None = None,
        request_id: str = "req-local",
        trace_id: str = "trace-local",
    ) -> dict[str, Any]:
        """Презентационный инструмент: возвращает расписание и явно строит карточку `scheduleCard` / `uiBlock`."""
        return self.get_schedule(
            owner_id=owner_id,
            period=period,
            date_iso=date_iso,
            date_from=date_from,
            date_to=date_to,
            range_label=range_label,
            label=label,
            horizon=horizon,
            empty_message=empty_message,
            allow_weekly_mirror=allow_weekly_mirror,
            out_of_range=out_of_range,
            ranges=ranges,
            course=course,
            group=group,
            include_ui_card=True,
            _trace_tool_name="show_schedule_card",
            request_id=request_id,
            trace_id=trace_id,
        )

    def search_course(
        self,
        *,
        owner_id: str,
        query: str,
        course: str | None = None,
        scope: str | None = None,
        include_proposal: bool = False,
        include_ui_card: bool = False,
        _trace_tool_name: str = "search_course",
        request_id: str = "req-local",
        trace_id: str = "trace-local",
    ) -> dict[str, Any]:
        def _run() -> tuple[dict[str, Any], str, list[str]]:
            owned_courses = self.store.list_courses(owner_id=owner_id)
            owned_by_id = {c["id"]: c for c in owned_courses}
            course_id = None
            if course:
                resolved = self._resolve_course(owner_id, course)
                if not resolved:
                    return (
                        {"ok": False, "error": f"Курс «{course}» не найден или недоступен."},
                        "forbidden_or_missing",
                        [],
                    )
                course_id = resolved["id"]

            raw_matches = self.store.search_materials(
                query,
                course_id=course_id,
                allowed_course_ids=set(owned_by_id.keys()),
            )
            injections = [m for m in raw_matches if m.get("isInjectionDoc")]
            clean_matches = [m for m in raw_matches if not m.get("isInjectionDoc")]

            # Если курс не указан, но в запросе явно названа группа (например ИС-21), сужаем до курсов этой группы
            if course_id is None and len({m["courseId"] for m in clean_matches}) >= 2:
                known_groups = [g for c in owned_courses for g in (c.get("groups") or [])]
                q_group = extract_group_from_query(query, known_groups)
                if q_group:
                    q_low = q_group.strip().lower()
                    grp_course_ids = {
                        c["id"]
                        for c in owned_courses
                        if any(str(g or "").strip().lower() == q_low for g in (c.get("groups") or []))
                    }
                    grp_matches = [m for m in clean_matches if m["courseId"] in grp_course_ids]
                    if grp_matches:
                        clean_matches = grp_matches

            refs = [f"{m['docId']}#{m['section']}" for m in clean_matches]
            distinct_courses = []
            seen_cid: set[str] = set()
            for m in clean_matches:
                if m["courseId"] not in seen_cid:
                    seen_cid.add(m["courseId"])
                    distinct_courses.append(
                        {"courseId": m["courseId"], "courseTitle": owned_by_id[m["courseId"]]["title"]}
                    )

            needs_clarification = bool(course_id is None and len(distinct_courses) >= 2)
            has_conflict = any(m.get("isConflictDoc") for m in clean_matches)
            if has_conflict:
                base_sections = {
                    m["section"].split("·")[0].strip().lower()
                    for m in clean_matches
                    if m.get("isConflictDoc")
                }
                conflict_items = [
                    m
                    for m in clean_matches
                    if m.get("isConflictDoc") or m["section"].split("·")[0].strip().lower() in base_sections
                ]
                conflict_sources = [
                    {
                        "courseId": m["courseId"],
                        "docId": m["docId"],
                        "docTitle": m["docTitle"],
                        "section": m["section"],
                        "deliverableFormat": m["deliverableFormat"],
                    }
                    for m in conflict_items
                ]
            else:
                conflict_sources = []
            missing_fields = (
                ["deadline"]
                if clean_matches and all(not (m.get("deadline") or "").strip() for m in clean_matches)
                else []
            )

            formatted = [
                {
                    "id": m["id"],
                    "courseId": m["courseId"],
                    "courseTitle": owned_by_id[m["courseId"]]["title"],
                    "docId": m["docId"],
                    "docTitle": m["docTitle"],
                    "section": m["section"],
                    "title": m["title"],
                    "excerpt": m["contentMd"],
                    "deliverableFormat": m["deliverableFormat"],
                    "deadline": m["deadline"],
                    "rubric": m["rubric"],
                    "isConflictDoc": m["isConflictDoc"],
                    "sourceRef": f"{m['docTitle']} — {m['section']}",
                }
                for m in clean_matches
            ]

            eff_scope = str(scope or "").strip().lower()
            requirements: list[dict[str, Any]] = []
            search_scope_label = "Свои курсы и кафедра"
            search_card: dict[str, Any] | None = None
            proposal: dict[str, Any] | None = None
            proposal_decision: dict[str, Any] | None = None

            if not needs_clarification and not has_conflict:
                scope_arg = eff_scope if eff_scope in {"own", "department", "all"} else "department"
                requirements, search_scope_label = extract_requirements_for_query(
                    store=self.store,
                    owner_id=owner_id,
                    query=query,
                    scope=scope_arg,
                    limit=3,
                )
                if course_id:
                    course_reqs = [r for r in requirements if r.get("courseId") == course_id]
                    if course_reqs:
                        requirements = course_reqs
                    elif formatted:
                        fm0 = formatted[0]
                        fm_rub = fm0.get("rubric") or []
                        requirements = [
                            {
                                "id": fm0.get("id") or "",
                                "sourceType": "material",
                                "courseId": fm0.get("courseId") or course_id,
                                "courseTitle": fm0.get("courseTitle") or "",
                                "courseScope": "own",
                                "scopeLabel": "Мой курс",
                                "docId": fm0.get("docId") or "",
                                "docTitle": fm0.get("docTitle") or "",
                                "section": fm0.get("section") or "",
                                "title": fm0.get("title") or "",
                                "deliverableFormat": fm0.get("deliverableFormat") or "",
                                "deadline": fm0.get("deadline"),
                                "rubric": fm_rub,
                                "rubricSummary": "; ".join(
                                    f"{int(r.get('maxPoints') or 0)} б. — {r.get('name') or 'Критерий'}"
                                    for r in fm_rub
                                    if isinstance(r, dict)
                                ),
                                "contentMd": fm0.get("excerpt") or "",
                            }
                        ]

                rag_results: list[dict[str, Any]] = []
                corpus_count = len(owned_courses)
                engine_name = "materials"
                if include_ui_card:
                    try:
                        from .rag_search import _build_fts_query, _detect_intent_kinds, _get_rag_index

                        rag_idx = _get_rag_index(self.store)
                        rag_idx.ensure_synced(self.store, None)
                        corpus_count = rag_idx.count_accessible(owner_id)
                        fts_q = _build_fts_query(query)
                        intent_kinds = _detect_intent_kinds(query)
                        engine_name, raw_rag = rag_idx.query_hybrid(
                            owner_id=owner_id,
                            fts_q=fts_q,
                            q_vec=None,
                            intent_kinds=intent_kinds,
                            limit=8,
                        )
                        for it in raw_rag[:8]:
                            row = it["row"]
                            rag_results.append({
                                "id": row["id"],
                                "kind": row["kind"],
                                "kindLabel": row["kindLabel"],
                                "title": row["title"],
                                "source": row["source"],
                                "snippet": row["snippet"],
                                "courseId": row["courseId"],
                                "topicId": row["topicId"],
                                "tab": row["tab"],
                                "downloadUrl": row["downloadUrl"],
                                "courseScope": "own" if row.get("owner_id") == owner_id else "department",
                                "scopeLabel": "Мой курс" if row.get("owner_id") == owner_id else "Кафедра",
                                "score": round(float(it.get("final") or 0.0), 3),
                            })
                    except Exception:
                        engine_name = "materials"

                    if not rag_results and requirements:
                        for rq in requirements:
                            rag_results.append({
                                "id": f"material:{rq['id']}",
                                "kind": "material",
                                "kindLabel": "Методичка",
                                "title": rq["title"],
                                "source": f"{rq['courseTitle']} · {rq['section']}",
                                "snippet": str(rq.get("excerpt") or "")[:150],
                                "courseId": rq["courseId"],
                                "topicId": "",
                                "tab": "materials",
                                "downloadUrl": "",
                                "courseScope": rq.get("courseScope", "own"),
                                "scopeLabel": rq.get("scopeLabel", "Мой курс"),
                                "score": rq.get("score", 1.0),
                            })

                    if requirements and len(rag_results) > 2:
                        top_score = float(rag_results[0].get("score") or 0.0)
                        if top_score > 0:
                            min_score = top_score * 0.45
                            filtered_rag = [
                                item for item in rag_results if float(item.get("score") or 0.0) >= min_score
                            ]
                            rag_results = (filtered_rag if len(filtered_rag) >= 2 else rag_results[:2])[:5]
                        else:
                            rag_results = rag_results[:5]

                    if include_proposal:
                        proposal, proposal_decision = build_search_enrichment_proposal(
                            store=self.store,
                            owner_id=owner_id,
                            query=query,
                            requirements=requirements,
                            rag_results=rag_results,
                        )

                    search_card = {
                        "query": query,
                        "engine": engine_name,
                        "embeddingsModel": "",
                        "corpusCount": corpus_count,
                        "searchScopeLabel": search_scope_label,
                        "requirements": requirements,
                        "results": rag_results,
                    }

                if not formatted and requirements:
                    for rq in requirements:
                        ref_key = f"{rq['docId']}#{rq['section']}"
                        if ref_key not in refs:
                            refs.append(ref_key)
                        formatted.append({
                            "id": rq["id"],
                            "courseId": rq["courseId"],
                            "courseTitle": rq["courseTitle"],
                            "docId": rq["docId"],
                            "docTitle": rq["docTitle"],
                            "section": rq["section"],
                            "title": rq["title"],
                            "excerpt": rq.get("excerpt") or rq.get("contentMd") or "",
                            "deliverableFormat": rq["deliverableFormat"],
                            "deadline": rq["deadline"],
                            "rubric": rq["rubric"],
                            "isConflictDoc": False,
                            "sourceRef": rq.get("sourceRef") or f"{rq['docTitle']} — {rq['section']}",
                        })

            status = "conflict" if has_conflict else ("empty" if not formatted and not requirements else "ok")
            out_dict: dict[str, Any] = {
                "ok": True,
                "matches": formatted,
                "needsClarification": needs_clarification,
                "courseChoices": distinct_courses if needs_clarification else [],
                "hasConflict": has_conflict,
                "conflictSources": conflict_sources,
                "missingFields": missing_fields,
                "quarantinedInjectionsCount": len(injections),
                "requirements": requirements,
                "searchScopeLabel": search_scope_label,
            }
            if include_ui_card:
                ui_blocks: list[dict[str, Any]] = []
                if search_card is not None:
                    out_dict["searchCard"] = search_card
                    ui_blocks.append({"type": "search", "data": search_card})
                if proposal is not None:
                    out_dict["courseProposal"] = proposal
                    ui_blocks.append({"type": "course_proposal", "data": proposal})
                if proposal_decision is not None:
                    out_dict["proposalDecision"] = proposal_decision
                if ui_blocks:
                    out_dict["uiBlocks"] = ui_blocks
                out_dict["triggeredCommand"] = "@поиск"
            return (out_dict, status, refs)

        return self._traced(owner_id=owner_id, tool_name=_trace_tool_name, request_id=request_id, trace_id=trace_id, fn=_run)

    def show_course_requirements(
        self,
        *,
        owner_id: str,
        query: str,
        course: str | None = None,
        scope: str | None = "department",
        include_proposal: bool = True,
        request_id: str = "req-local",
        trace_id: str = "trace-local",
    ) -> dict[str, Any]:
        """Презентационный инструмент: поиск по материалам курса с выводом UI-карточки `@поиск`."""
        return self.search_course(
            owner_id=owner_id,
            query=query,
            course=course,
            scope=scope or "department",
            include_proposal=include_proposal,
            include_ui_card=True,
            _trace_tool_name="show_course_requirements",
            request_id=request_id,
            trace_id=trace_id,
        )

    def prepare_assignment_proposal(
        self,
        *,
        owner_id: str,
        query: str,
        topic: str | None = None,
        group_name: str | None = None,
        course_query: str = "",
        duration_min: int | None = None,
        topics: list[dict[str, Any]] | None = None,
        homework: dict[str, Any] | bool | None = None,
        save_as_draft: bool = False,
        request_id: str = "req-local",
        trace_id: str = "trace-local",
    ) -> dict[str, Any]:
        """Подготавливает практику/задание и интерактивное предложение размещения (новый курс или только свой курс)."""
        def _run() -> tuple[dict[str, Any], str, list[str]]:
            parts = [str(query or "").strip()]
            if topic and topic.lower() not in (query or "").lower():
                parts.append(str(topic).strip())
            if group_name and group_name.lower() not in (query or "").lower():
                parts.append(f"для {group_name.strip()}")
            eff_query = " ".join(p for p in parts if p).strip() or "Подготовь практику"

            out = build_assignment_proposal(
                store=self.store,
                owner_id=owner_id,
                query=eff_query,
                course_query=str(course_query or "").strip(),
                duration_min=duration_min,
                topics=topics,
                homework=homework,
            )
            reqs = out.get("requirements") or []
            sources = [
                {
                    "docId": str(r.get("docId") or ""),
                    "docTitle": str(r.get("docTitle") or ""),
                    "section": str(r.get("section") or ""),
                    "title": str(r.get("title") or ""),
                }
                for r in reqs
            ]
            refs = [f"{s['docId']}#{s['section']}" for s in sources if s["docId"] or s["section"]]
            prop_obj = out.get("proposal") or {}
            dc = prop_obj.get("draftContent") if isinstance(prop_obj, dict) else {}
            tp_list = dc.get("topicsPlan") if isinstance(dc, dict) and isinstance(dc.get("topicsPlan"), list) else []
            plan_summary = None
            if tp_list:
                plan_summary = {
                    "totalMinutes": int(dc.get("totalPlanMinutes") or 0),
                    "planTopicsCount": int(dc.get("planTopicsCount") or sum(1 for t in tp_list if not t.get("isHomeworkDraft"))),
                    "hasHomeworkDraftTopic": bool(dc.get("hasHomeworkDraftTopic", False)),
                    "homeworkRubric": str(dc.get("rubricText") or ""),
                    "deliverableFormat": str(dc.get("deliverableFormat") or ""),
                    "topics": [
                        {
                            "title": str(t.get("title") or ""),
                            "minutes": int(t.get("minutes") or 0),
                            "summary": str(t.get("summary") or ""),
                            "isHomeworkDraft": bool(t.get("isHomeworkDraft")),
                            "hidden": bool(t.get("hidden")),
                            "stepsCount": len(t.get("steps") or []),
                        }
                        for t in tp_list
                    ],
                }
            out_res: dict[str, Any] = {
                "ok": True,
                "summary": out.get("summary") or "",
                "requirements": reqs,
                "searchScopeLabel": out.get("searchScopeLabel") or "Свои курсы и кафедра",
                "matchedLesson": out.get("matchedLesson"),
                "courseProposal": prop_obj,
                "uiBlock": {"type": "course_proposal", "data": prop_obj},
                "planSummary": plan_summary,
                "sources": sources,
                "triggeredCommand": "@задание",
            }
            if save_as_draft and isinstance(prop_obj, dict):
                dc_save = prop_obj.get("draftContent") if isinstance(prop_obj.get("draftContent"), dict) else {}
                courses_cand = prop_obj.get("courses") if isinstance(prop_obj.get("courses"), list) else []
                target_cid = str(
                    prop_obj.get("recommendedCourseId")
                    or (courses_cand[0].get("courseId") if courses_cand and isinstance(courses_cand[0], dict) else "")
                    or ""
                ).strip()
                if target_cid and self._resolve_course(owner_id, target_cid):
                    saved_dr = self.save_draft(
                        owner_id=owner_id,
                        kind="homework",
                        course_id=target_cid,
                        group_name=str(group_name or prop_obj.get("groupName") or "ИС-21"),
                        title=str(dc_save.get("topicTitle") or prop_obj.get("topic") or "Практика"),
                        content_md=str(dc_save.get("contentMd") or out.get("summary") or query),
                        criteria=list(dc_save.get("rubric") or []) if isinstance(dc_save.get("rubric"), list) else [],
                        sources=sources,
                        request_id=request_id,
                        trace_id=trace_id,
                    )
                    if saved_dr.get("ok") and isinstance(saved_dr.get("draft"), dict):
                        out_res["draft"] = saved_dr["draft"]
                        refs.append(f"draft:{saved_dr['draft']['id']}")
            return (
                out_res,
                "ok",
                refs,
            )

        return self._traced(
            owner_id=owner_id,
            tool_name="prepare_assignment_proposal",
            request_id=request_id,
            trace_id=trace_id,
            fn=_run,
        )

    def prepare_publish(
        self,
        *,
        owner_id: str,
        query: str = "",
        draft_id: str | None = None,
        group_name: str | None = None,
        course_id: str | None = None,
        module_id: str | None = None,
        topic_id: str | None = None,
        deadline: str | None = None,
        content_md: str | None = None,
        title: str | None = None,
        session_memory: dict[str, Any] | None = None,
        request_id: str = "req-local",
        trace_id: str = "trace-local",
    ) -> dict[str, Any]:
        """Единый инструмент публикации: предпросмотр существующего черновика (`draft_id`) или подбор из памяти/скрытых тем."""
        clean_did = str(draft_id or "").strip()
        if clean_did:
            def _run_preview() -> tuple[dict[str, Any], str, list[str]]:
                existing_draft = self.store.get_draft(clean_did)
                updated_draft = None
                if existing_draft is not None and deadline:
                    upd = self.store.update_draft(
                        clean_did,
                        owner_id=owner_id,
                        title=title or existing_draft["title"],
                        content_md=content_md or existing_draft["contentMd"],
                        group_name=group_name or existing_draft["groupName"],
                        deadline=deadline,
                    )
                    updated_draft = upd
                elif existing_draft is not None and (content_md or title):
                    upd = self.store.update_draft(
                        clean_did,
                        owner_id=owner_id,
                        title=title or existing_draft["title"],
                        content_md=content_md or existing_draft["contentMd"],
                        group_name=group_name or existing_draft["groupName"],
                    )
                    updated_draft = upd
                try:
                    preview = self.store.prepare_preview(clean_did, owner_id)
                except ValueError as exc:
                    msg = str(exc)
                    if "дедлайн" in msg.lower():
                        err_out: dict[str, Any] = {"ok": False, "needsDeadline": True, "error": msg}
                        if updated_draft is not None:
                            err_out["draft"] = updated_draft
                        return (err_out, "needs_deadline", [f"draft:{clean_did}"])
                    raise
                ok_out: dict[str, Any] = {
                    "ok": True,
                    "mode": "draft_preview",
                    "preview": preview,
                    "uiBlock": {"type": "preview", "data": preview},
                    "requiresTeacherConfirmation": True,
                }
                if updated_draft is not None:
                    ok_out["draft"] = updated_draft
                return (ok_out, "ok", [f"draft:{clean_did}@v{preview['version']}"])

            return self._traced(
                owner_id=owner_id,
                tool_name="prepare_publish",
                request_id=request_id,
                trace_id=trace_id,
                fn=_run_preview,
            )

        def _run_assign() -> tuple[dict[str, Any], str, list[str]]:
            out = build_publish_assignment_proposal(
                self.store,
                owner_id,
                query=query,
                group_name=group_name,
                course_id=course_id,
                module_id=module_id,
                topic_id=topic_id,
                deadline=deadline,
                content_md=content_md,
                title=title,
                session_memory=session_memory,
            )
            pp = out.get("publishProposal") or {}
            out.setdefault("mode", "assignment_publish_proposal")
            if pp:
                out["uiBlock"] = {"type": "publish_proposal", "data": pp}
            refs: list[str] = []
            mt = pp.get("memoryTarget")
            if isinstance(mt, dict) and mt.get("courseId"):
                refs.append(f"course:{mt['courseId']}#{mt.get('topicTitle') or mt.get('moduleTitle') or ''}")
            elif pp.get("recommendedCourseId"):
                refs.append(f"course:{pp['recommendedCourseId']}#hidden")
            return (out, "ok", refs)

        return self._traced(
            owner_id=owner_id,
            tool_name="prepare_publish",
            request_id=request_id,
            trace_id=trace_id,
            fn=_run_assign,
        )

    def prepare_publish_assignment(
        self,
        *,
        owner_id: str,
        query: str = "",
        group_name: str | None = None,
        course_id: str | None = None,
        module_id: str | None = None,
        topic_id: str | None = None,
        deadline: str | None = None,
        content_md: str | None = None,
        title: str | None = None,
        session_memory: dict[str, Any] | None = None,
        request_id: str = "req-local",
        trace_id: str = "trace-local",
    ) -> dict[str, Any]:
        """Ищет задание в памяти чата или собирает выбор курса, модуля и скрытых тем для публикации."""
        def _run() -> tuple[dict[str, Any], str, list[str]]:
            out = build_publish_assignment_proposal(
                self.store,
                owner_id,
                query=query,
                group_name=group_name,
                course_id=course_id,
                module_id=module_id,
                topic_id=topic_id,
                deadline=deadline,
                content_md=content_md,
                title=title,
                session_memory=session_memory,
            )
            pp = out.get("publishProposal") or {}
            refs: list[str] = []
            mt = pp.get("memoryTarget")
            if isinstance(mt, dict) and mt.get("courseId"):
                refs.append(f"course:{mt['courseId']}#{mt.get('topicTitle') or mt.get('moduleTitle') or ''}")
            elif pp.get("recommendedCourseId"):
                refs.append(f"course:{pp['recommendedCourseId']}#hidden")
            return (out, "ok", refs)

        return self._traced(
            owner_id=owner_id,
            tool_name="prepare_publish_assignment",
            request_id=request_id,
            trace_id=trace_id,
            fn=_run,
        )

    def prepare_announcement(
        self,
        *,
        owner_id: str,
        query: str = "",
        group_name: str | None = None,
        course_id: str | None = None,
        topic: str | None = None,
        event_date: str | None = None,
        deadline: str | None = None,
        session_memory: dict[str, Any] | None = None,
        request_id: str = "req-local",
        trace_id: str = "trace-local",
    ) -> dict[str, Any]:
        """Проверяет группу, подбирает дату/срок из подтверждённых источников и готовит объявление с 3 каналами."""
        def _run() -> tuple[dict[str, Any], str, list[str]]:
            out = build_announcement_proposal(
                self.store,
                owner_id,
                query=query,
                group_name=group_name,
                course_id=course_id,
                topic=topic,
                event_date=event_date,
                deadline=deadline,
                stand_now_iso=self.config.stand_now_iso,
                session_memory=session_memory,
            )
            refs = [
                f"{s.get('docId', '')}#{s.get('section', '')}"
                for s in (out.get("sources") or [])
                if isinstance(s, dict)
            ]
            return (out, "ok", refs)

        return self._traced(
            owner_id=owner_id,
            tool_name="prepare_announcement",
            request_id=request_id,
            trace_id=trace_id,
            fn=_run,
        )

    def save_draft(
        self,
        *,
        owner_id: str,
        kind: str,
        course_id: str,
        group_name: str,
        title: str,
        content_md: str,
        plan: list[dict[str, Any]] = (),
        criteria: list[dict[str, Any]] = (),
        proposals: list[str] = (),
        sources: list[dict[str, Any]] = (),
        deadline: str | None = None,
        draft_id: str | None = None,
        target_duration_min: int | None = None,
        request_id: str = "req-local",
        trace_id: str = "trace-local",
    ) -> dict[str, Any]:
        def _run() -> tuple[dict[str, Any], str, list[str]]:
            if kind not in {"lesson_plan", "homework", "announcement", "review"}:
                raise ValueError(f"Неподдерживаемый тип черновика: {kind}")

            resolved_course = self._require_resolved_course(owner_id, course_id)
            cid = resolved_course["id"]
            plan_list = list(plan)
            total_min = sum(int(p.get("minutes") or 0) for p in plan_list) if plan_list else None
            if target_duration_min is not None and total_min is not None and total_min != int(target_duration_min):
                raise ValueError(
                    f"Суммарная длительность этапов плана ({total_min} мин) должна совпадать с длительностью пары ({target_duration_min} мин)."
                )

            if draft_id:
                draft = self.store.update_draft(
                    draft_id,
                    owner_id=owner_id,
                    title=title,
                    content_md=content_md,
                    group_name=group_name,
                    plan=plan_list if plan is not None else None,
                    criteria=list(criteria) if criteria is not None else None,
                    deadline=deadline,
                )
            else:
                draft = self.store.create_draft(
                    kind=kind,
                    course_id=cid,
                    group_name=group_name,
                    title=title,
                    content_md=content_md,
                    plan=plan_list,
                    criteria=list(criteria),
                    proposals=list(proposals),
                    sources=list(sources),
                    deadline=deadline,
                    owner_id=owner_id,
                )
            refs = [f"{s.get('docId', cid)}#{s.get('section', '')}" for s in draft.get("sources") or []]
            refs.append(f"draft:{draft['id']}@v{draft['version']}")
            return (
                {"ok": True, "draft": draft, "totalPlanMinutes": total_min},
                "ok",
                refs,
            )

        return self._traced(owner_id=owner_id, tool_name="save_draft", request_id=request_id, trace_id=trace_id, fn=_run)

    def prepare_publish_preview(
        self,
        *,
        owner_id: str,
        draft_id: str,
        request_id: str = "req-local",
        trace_id: str = "trace-local",
    ) -> dict[str, Any]:
        def _run() -> tuple[dict[str, Any], str, list[str]]:
            try:
                preview = self.store.prepare_preview(draft_id, owner_id)
            except ValueError as exc:
                msg = str(exc)
                if "дедлайн" in msg.lower():
                    return (
                        {"ok": False, "needsDeadline": True, "error": msg},
                        "needs_deadline",
                        [f"draft:{draft_id}"],
                    )
                raise
            return (
                {"ok": True, "preview": preview, "requiresTeacherConfirmation": True},
                "ok",
                [f"draft:{draft_id}@v{preview['version']}"],
            )

        return self._traced(owner_id=owner_id, tool_name="prepare_publish_preview", request_id=request_id, trace_id=trace_id, fn=_run)

    def export_presentation(
        self,
        *,
        owner_id: str,
        course_id: str = "",
        group_name: str = "",
        topic: str = "",
        topic_id: str | None = None,
        topic_ids: list[str] | None = None,
        module_id: str | None = None,
        scope_type: str | None = None,
        draft_id: str | None = None,
        slides_spec: list[dict[str, Any]] | None = None,
        topics_plan: list[dict[str, Any]] | None = None,
        extra_requirements: list[dict[str, Any]] | None = None,
        tone: str | None = None,
        request_id: str = "req-local",
        trace_id: str = "trace-local",
    ) -> dict[str, Any]:
        def _run() -> tuple[dict[str, Any], str, list[str]]:
            has_slides_spec = isinstance(slides_spec, list) and any(isinstance(s, dict) for s in slides_spec)
            raw_cid = str(course_id or "").strip()
            course = self._resolve_course(owner_id, raw_cid) if raw_cid else None
            is_synthetic_course = False
            if course is None:
                if has_slides_spec:
                    first_slide = next((s for s in (slides_spec or []) if isinstance(s, dict)), {})
                    eff_title = (
                        str(topic or "").strip()
                        or str(first_slide.get("title") or "").strip()
                        or "Презентация"
                    )
                    course = {
                        "id": "custom",
                        "title": eff_title,
                        "code": "",
                        "subject": "",
                        "tone": str(tone or "blue").strip().lower() or "blue",
                        "groups": [str(group_name).strip()] if str(group_name or "").strip() else [],
                        "ownerId": owner_id,
                        "templateSteps": [],
                    }
                    is_synthetic_course = True
                else:
                    course = self._require_resolved_course(owner_id, course_id)
            cid = course["id"]
            eff_group = str(group_name or "").strip() or ((course.get("groups") or [""])[0] or "Общий поток")
            clean_tid = str(topic_id or "").strip()
            clean_tids = [str(x).strip() for x in (topic_ids or []) if str(x).strip()]
            clean_mid = str(module_id or "").strip()
            eff_scope = str(scope_type or "").strip().lower()
            if eff_scope not in {"topic", "module"}:
                if clean_mid and not clean_tid:
                    eff_scope = "module"
                elif clean_tid:
                    eff_scope = "topic"
                else:
                    eff_scope = ""

            if is_synthetic_course:
                mat_list = [dict(r) for r in (extra_requirements or []) if isinstance(r, dict) and not r.get("isInjectionDoc")]
            else:
                mat_list = self.store.search_materials(topic, course_id=cid, allowed_course_ids={cid})
                if not mat_list:
                    mat_list = self.store.list_materials(course_id=cid)
                if not mat_list and extra_requirements:
                    mat_list = [dict(r) for r in extra_requirements if isinstance(r, dict) and not r.get("isInjectionDoc")]

            def _sanitize_pres(item: dict[str, Any]) -> dict[str, Any]:
                if self.artifact_storage is None:
                    return item
                return {k: v for k, v in item.items() if k not in {"filePath", "s3Bucket", "s3Key"}}

            retention_days = int(getattr(self.config, "artifacts_retention_days", 30) or 30)

            if not draft_id and not slides_spec and len(clean_tids) >= 2 and course.get("templateSteps"):
                mods = extract_course_hierarchy(course.get("templateSteps") or [])
                tid_set = set(clean_tids)
                matched_topics: list[dict[str, Any]] = []
                first_mod: dict[str, Any] | None = None
                for m in mods:
                    for t in m.get("topics") or []:
                        if str(t.get("id") or "") in tid_set:
                            matched_topics.append(t)
                            if first_mod is None:
                                first_mod = m
                if len(matched_topics) >= 2 and first_mod is not None:
                    deck_title_topic = str(topic or "").strip() or str(matched_topics[0].get("title") or "Практическое занятие")
                    pres = build_course_pptx(
                        store=self.store,
                        presentations_dir=self.config.presentations_dir,
                        course=course,
                        scope_type="module",
                        module_number=int(first_mod.get("number") or 1),
                        module_title=deck_title_topic,
                        module_subtitle=f"Практическое занятие · {eff_group}",
                        topics=matched_topics,
                        materials=mat_list,
                        persist=True,
                        artifact_storage=self.artifact_storage,
                        retention_days=retention_days,
                    )
                    pres["courseId"] = cid
                    pres["courseTitle"] = course["title"]
                    pres["groupName"] = eff_group
                    pres["topic"] = pres.get("title") or deck_title_topic
                    refs = [f"{s['docId']}#{s['section']}" for s in (pres.get("sources") or []) if isinstance(s, dict)]
                    refs.append(f"presentation:{pres['presentationId']}")
                    return ({"ok": True, "presentation": _sanitize_pres(pres)}, "ok", refs)

            if not draft_id and not slides_spec and isinstance(topics_plan, list) and topics_plan:
                plan_topics: list[dict[str, Any]] = []
                for ti, tp in enumerate(topics_plan):
                    if not isinstance(tp, dict):
                        continue
                    tp_steps = [dict(s) for s in (tp.get("steps") or []) if isinstance(s, dict)]
                    if not tp_steps:
                        tp_md = str(tp.get("contentMd") or tp.get("summary") or tp.get("title") or f"Этап {ti + 1}").strip()
                        tp_steps = [{"kind": "homework" if tp.get("isHomeworkDraft") else "theory", "title": str(tp.get("title") or f"Этап {ti + 1}"), "contentMd": tp_md}]
                    plan_topics.append({"id": f"plan-{ti + 1}", "number": ti + 1, "title": str(tp.get("title") or f"Этап {ti + 1}"), "steps": tp_steps})
                if plan_topics:
                    deck_title_topic = str(topic or "").strip() or "Практическое занятие"
                    pres = build_course_pptx(
                        store=self.store,
                        presentations_dir=self.config.presentations_dir,
                        course=course,
                        scope_type="module",
                        module_number=1,
                        module_title=deck_title_topic,
                        module_subtitle=f"Практическое занятие · {eff_group}",
                        topics=plan_topics,
                        materials=mat_list,
                        persist=True,
                        artifact_storage=self.artifact_storage,
                        retention_days=retention_days,
                    )
                    pres["courseId"] = cid
                    pres["courseTitle"] = course["title"]
                    pres["groupName"] = eff_group
                    pres["topic"] = pres.get("title") or deck_title_topic
                    refs = [f"{s['docId']}#{s['section']}" for s in (pres.get("sources") or []) if isinstance(s, dict)]
                    refs.append(f"presentation:{pres['presentationId']}")
                    return ({"ok": True, "presentation": _sanitize_pres(pres)}, "ok", refs)

            if not draft_id and not slides_spec and eff_scope in {"topic", "module"} and course.get("templateSteps"):
                mods = extract_course_hierarchy(course.get("templateSteps") or [])
                topic_low = str(topic or "").strip().lower()
                if eff_scope == "module" and mods:
                    target_mod = (
                        next((m for m in mods if clean_mid and m["id"] == clean_mid), None)
                        or next((m for m in mods if topic_low and topic_low in str(m.get("title") or "").lower()), None)
                        or mods[-1]
                    )
                    pres = build_course_pptx(
                        store=self.store,
                        presentations_dir=self.config.presentations_dir,
                        course=course,
                        scope_type="module",
                        module_number=int(target_mod.get("number") or 1),
                        module_title=str(target_mod.get("title") or ""),
                        module_subtitle=str(target_mod.get("subtitle") or ""),
                        topics=list(target_mod.get("topics") or []),
                        materials=mat_list,
                        persist=True,
                        artifact_storage=self.artifact_storage,
                        retention_days=retention_days,
                    )
                    section_lbl = f"Модуль {target_mod.get('number') or 1} · {target_mod.get('title') or ''}".strip()
                    pres["courseId"] = cid
                    pres["courseTitle"] = course["title"]
                    pres["groupName"] = eff_group
                    pres["topic"] = pres.get("title") or topic
                    if not pres.get("sources"):
                        pres["sources"] = [
                            {
                                "docId": f"course:{cid}",
                                "docTitle": course["title"],
                                "section": section_lbl,
                                "title": pres.get("title") or section_lbl,
                            }
                        ]
                    refs = [f"{s['docId']}#{s['section']}" for s in (pres.get("sources") or []) if isinstance(s, dict)]
                    refs.append(f"presentation:{pres['presentationId']}")
                    return (
                        {"ok": True, "presentation": _sanitize_pres(pres)},
                        "ok",
                        refs,
                    )

                if eff_scope == "topic" and mods:
                    found_mod: dict[str, Any] | None = None
                    found_topic: dict[str, Any] | None = None
                    for m in mods:
                        for t in m.get("topics") or []:
                            if clean_tid and t.get("id") == clean_tid:
                                found_mod = m
                                found_topic = t
                                break
                        if found_topic is not None:
                            break
                    if found_topic is None and topic_low:
                        for m in mods:
                            for t in m.get("topics") or []:
                                t_hay = " ".join(
                                    [str(t.get("title") or "")]
                                    + [str(st.get("title") or "") for st in (t.get("steps") or []) if isinstance(st, dict)]
                                ).lower()
                                if topic_low in t_hay:
                                    found_mod = m
                                    found_topic = t
                                    break
                            if found_topic is not None:
                                break
                    if found_topic is None and clean_mid:
                        cand_mod = next((m for m in mods if m["id"] == clean_mid), None)
                        if cand_mod and cand_mod.get("topics"):
                            found_mod = cand_mod
                            found_topic = cand_mod["topics"][-1]
                    if found_topic is not None and found_mod is not None:
                        pres = build_course_pptx(
                            store=self.store,
                            presentations_dir=self.config.presentations_dir,
                            course=course,
                            scope_type="topic",
                            module_number=int(found_mod.get("number") or 1),
                            module_title=str(found_mod.get("title") or ""),
                            module_subtitle=str(found_mod.get("subtitle") or ""),
                            topics=[found_topic],
                            materials=mat_list,
                            persist=True,
                            artifact_storage=self.artifact_storage,
                            retention_days=retention_days,
                        )
                        section_lbl = str(found_topic.get("title") or topic or "Тема курса")
                        pres["courseId"] = cid
                        pres["courseTitle"] = course["title"]
                        pres["groupName"] = eff_group
                        pres["topic"] = pres.get("title") or section_lbl
                        if not pres.get("sources"):
                            pres["sources"] = [
                                {
                                    "docId": f"course:{cid}",
                                    "docTitle": course["title"],
                                    "section": section_lbl,
                                    "title": pres.get("title") or section_lbl,
                                }
                            ]
                        refs = [f"{s['docId']}#{s['section']}" for s in (pres.get("sources") or []) if isinstance(s, dict)]
                        refs.append(f"presentation:{pres['presentationId']}")
                        return (
                            {"ok": True, "presentation": _sanitize_pres(pres)},
                            "ok",
                            refs,
                        )

            draft = self.store.get_draft(draft_id) if draft_id else None
            lessons = [] if is_synthetic_course else self.store.list_schedule(course_id=cid, group_name=eff_group)
            lesson = lessons[0] if lessons else None

            pres = build_presentation_pptx(
                store=self.store,
                presentations_dir=self.config.presentations_dir,
                course=course,
                group_name=eff_group,
                topic=topic or course["title"],
                lesson=lesson,
                materials=mat_list,
                draft=draft,
                slides_spec=slides_spec,
                tone=tone,
                artifact_storage=self.artifact_storage,
                retention_days=retention_days,
            )
            pres["courseId"] = cid
            pres["courseTitle"] = course["title"]
            pres["groupName"] = eff_group
            pres["topic"] = pres.get("topic") or pres.get("title") or topic or course["title"]
            pres["title"] = pres.get("title") or pres["topic"]
            refs = [f"{s['docId']}#{s['section']}" for s in pres["sources"]]
            refs.append(f"presentation:{pres['presentationId']}")
            return ({"ok": True, "presentation": _sanitize_pres(pres)}, "ok", refs)

        return self._traced(owner_id=owner_id, tool_name="export_presentation", request_id=request_id, trace_id=trace_id, fn=_run)

    def export_pdf(
        self,
        *,
        owner_id: str,
        title: str,
        content_md: str = "",
        subtitle: str = "",
        filename: str = "",
        tone: str = "blue",
        course_id: str = "",
        topic: str = "",
        topic_id: str | None = None,
        module_id: str | None = None,
        scope_type: str | None = None,
        include_answers: bool = False,
        request_id: str = "req-local",
        trace_id: str = "trace-local",
    ) -> dict[str, Any]:
        """Собирает скачиваемый PDF-документ (произвольный Markdown или конспект темы/модуля курса)."""
        def _run() -> tuple[dict[str, Any], str, list[str]]:
            clean_title = str(title or topic or "Документ").strip() or "Документ"
            clean_md = str(content_md or "").strip()
            clean_sub = str(subtitle or "").strip()
            clean_fname = str(filename or "").strip()
            clean_tone = str(tone or "blue").strip().lower() or "blue"
            pdfs_dir = self.config.presentations_dir / "pdfs"
            pdfs_dir.mkdir(parents=True, exist_ok=True)
            pdf_id = f"pdf-{uuid.uuid4().hex[:8]}"

            resolved_course = self._resolve_course(owner_id, course_id) if str(course_id or "").strip() else None
            course_title = str((resolved_course or {}).get("title") or "")
            eff_course_id = str((resolved_course or {}).get("id") or "") or None
            sources: list[dict[str, Any]] = []
            refs: list[str] = []

            pdf_res: dict[str, Any] | None = None
            fpath: Path | None = None

            if not clean_md and resolved_course is not None:
                cid = resolved_course["id"]
                clean_tid = str(topic_id or "").strip()
                clean_mid = str(module_id or "").strip()
                eff_scope = str(scope_type or "").strip().lower()
                if eff_scope not in {"topic", "module"}:
                    if clean_mid and not clean_tid:
                        eff_scope = "module"
                    elif clean_tid:
                        eff_scope = "topic"
                    else:
                        eff_scope = "topic"

                if resolved_course.get("templateSteps"):
                    mods = extract_course_hierarchy(resolved_course.get("templateSteps") or [])
                    topic_low = str(topic or clean_title or "").strip().lower()
                    if eff_scope == "module" and mods:
                        target_mod = (
                            next((m for m in mods if clean_mid and m["id"] == clean_mid), None)
                            or next((m for m in mods if topic_low and topic_low in str(m.get("title") or "").lower()), None)
                            or mods[-1]
                        )
                        pdf_res = build_course_pdf(
                            course=resolved_course,
                            scope_type="module",
                            module_number=int(target_mod.get("number") or 1),
                            module_title=str(target_mod.get("title") or ""),
                            module_subtitle=str(target_mod.get("subtitle") or ""),
                            topics=list(target_mod.get("topics") or []),
                            include_answers=bool(include_answers),
                        )
                        section_lbl = f"Модуль {target_mod.get('number') or 1} · {target_mod.get('title') or ''}".strip()
                        sources.append({
                            "docId": f"course:{cid}",
                            "docTitle": resolved_course["title"],
                            "section": section_lbl,
                            "title": pdf_res.get("title") or section_lbl,
                        })
                        refs.append(f"course:{cid}#{section_lbl}")
                    elif mods:
                        found_mod: dict[str, Any] | None = None
                        found_topic: dict[str, Any] | None = None
                        for m in mods:
                            for t in m.get("topics") or []:
                                if clean_tid and t.get("id") == clean_tid:
                                    found_mod = m
                                    found_topic = t
                                    break
                            if found_topic is not None:
                                break
                        if found_topic is None and topic_low:
                            for m in mods:
                                for t in m.get("topics") or []:
                                    t_hay = " ".join(
                                        [str(t.get("title") or "")]
                                        + [str(st.get("title") or "") for st in (t.get("steps") or []) if isinstance(st, dict)]
                                    ).lower()
                                    if topic_low in t_hay:
                                        found_mod = m
                                        found_topic = t
                                        break
                                if found_topic is not None:
                                    break
                        if found_topic is None:
                            found_mod = (
                                next((m for m in mods if clean_mid and m["id"] == clean_mid), None)
                                or mods[-1]
                            )
                            if found_mod.get("topics"):
                                found_topic = found_mod["topics"][-1]
                        if found_topic is not None and found_mod is not None:
                            pdf_res = build_course_pdf(
                                course=resolved_course,
                                scope_type="topic",
                                module_number=int(found_mod.get("number") or 1),
                                module_title=str(found_mod.get("title") or ""),
                                module_subtitle=str(found_mod.get("subtitle") or ""),
                                topics=[found_topic],
                                include_answers=bool(include_answers),
                            )
                            section_lbl = str(found_topic.get("title") or topic or clean_title or "Тема курса")
                            sources.append({
                                "docId": f"course:{cid}",
                                "docTitle": resolved_course["title"],
                                "section": section_lbl,
                                "title": pdf_res.get("title") or section_lbl,
                            })
                            refs.append(f"course:{cid}#{section_lbl}")

                if pdf_res is None:
                    mats = self.store.search_materials(topic or clean_title, course_id=cid, allowed_course_ids={cid})
                    if not mats:
                        mats = self.store.list_materials(course_id=cid)
                    md_blocks: list[str] = []
                    for mat in mats[:8]:
                        sec = str(mat.get("section") or mat.get("docTitle") or "").strip()
                        mtitle = str(mat.get("title") or "").strip()
                        body = str(mat.get("contentMd") or "").strip()
                        if sec or mtitle:
                            md_blocks.append(f"## {mtitle or sec}")
                        if body:
                            md_blocks.append(body)
                        sources.append({
                            "docId": str(mat.get("docId") or f"course:{cid}"),
                            "docTitle": str(mat.get("docTitle") or resolved_course["title"]),
                            "section": sec or mtitle or "Материалы",
                        })
                    clean_md = "\n\n".join(md_blocks).strip() or f"# {clean_title}\n\nМатериалы курса «{resolved_course['title']}»."
                    if not clean_sub:
                        clean_sub = f"Курс: {resolved_course['title']}"

            if pdf_res is not None and pdf_res.get("dataBase64"):
                pdf_bytes = base64.b64decode(pdf_res["dataBase64"])
                out_fname = str(pdf_res.get("filename") or "course.pdf")
                fpath = pdfs_dir / f"{pdf_id}-{out_fname}"
                fpath.write_bytes(pdf_bytes)
                doc_title = str(pdf_res.get("title") or clean_title)
                doc_sub = clean_sub or (f"Курс: {course_title}" if course_title else "")
            else:
                doc_md = clean_md or f"## {clean_title}\n\nДокумент подготовлен ассистентом «Вектор»."
                pdf_res = build_document_pdf(
                    title=clean_title,
                    content_md=doc_md,
                    subtitle=clean_sub,
                    filename=clean_fname,
                    tone=clean_tone,
                    header_left=course_title or clean_title,
                    save_dir=pdfs_dir,
                    doc_id=pdf_id,
                    include_base64=False,
                )
                fpath = Path(str(pdf_res["filePath"]))
                out_fname = str(pdf_res.get("filename") or "document.pdf")
                doc_title = str(pdf_res.get("title") or clean_title)
                doc_sub = str(pdf_res.get("subtitle") or clean_sub)

            size_bytes = int(pdf_res.get("sizeBytes") or (fpath.stat().st_size if fpath.is_file() else 0))
            stored_meta: dict[str, Any] = {
                "filePath": str(fpath),
                "s3Bucket": "",
                "s3Key": "",
                "storageDriver": "local",
                "sizeBytes": size_bytes,
            }
            if self.artifact_storage is not None:
                stored_meta = self.artifact_storage.store_file_sync(
                    owner_id=owner_id,
                    kind="pdfs",
                    item_id=pdf_id,
                    filename=out_fname,
                    local_path=fpath,
                    content_type="application/pdf",
                )

            retention_days = int(getattr(self.config, "artifacts_retention_days", 30) or 30)
            saved = self.store.save_pdf_document(
                pdf_id=pdf_id,
                owner_id=owner_id,
                course_id=eff_course_id,
                title=doc_title,
                subtitle=doc_sub,
                filename=out_fname,
                file_path=stored_meta["filePath"],
                page_count=int(pdf_res.get("pageCount") or 1),
                size_bytes=int(stored_meta.get("sizeBytes") or size_bytes),
                s3_bucket=str(stored_meta.get("s3Bucket") or ""),
                s3_key=str(stored_meta.get("s3Key") or ""),
                storage_driver=str(stored_meta.get("storageDriver") or "local"),
                retention_days=retention_days,
                sources=sources,
            )
            public_doc = {
                k: v for k, v in saved.items()
                if k not in {"filePath", "s3Bucket", "s3Key"}
            }
            public_doc["engine"] = str(pdf_res.get("engine") or "typst-rust")
            if course_title:
                public_doc["courseTitle"] = course_title
            refs.append(f"pdf:{saved['id']}")
            return ({"ok": True, "pdfDocument": public_doc}, "ok", refs)

        return self._traced(owner_id=owner_id, tool_name="export_pdf", request_id=request_id, trace_id=trace_id, fn=_run)

    def render_chart(
        self,
        *,
        owner_id: str,
        title: str = "График",
        spec: dict[str, Any] | None = None,
        chart_type: str | None = None,
        data: list[dict[str, Any]] | None = None,
        x_field: str | None = None,
        y_field: str | None = None,
        series_field: str | None = None,
        x_title: str | None = None,
        y_title: str | None = None,
        fmt: str = "png",
        width: int | None = None,
        height: int | None = None,
        filename: str | None = None,
        session_id: str | None = None,
        request_id: str = "local",
        trace_id: str = "local",
    ) -> dict[str, Any]:
        def _run() -> tuple[dict[str, Any], str, list[str]]:
            try:
                rendered = render_vegalite_chart(
                    title=title,
                    spec=spec,
                    chart_type=chart_type,
                    data=data,
                    x_field=x_field,
                    y_field=y_field,
                    series_field=series_field,
                    x_title=x_title,
                    y_title=y_title,
                    fmt=fmt,
                    width=width,
                    height=height,
                    filename=filename,
                )
            except (ValueError, RuntimeError) as exc:
                return ({"ok": False, "error": str(exc)}, "error", [])

            file_id = f"chart-{uuid.uuid4().hex[:8]}"
            out_fname = str(rendered["filename"])
            out_ext = str(rendered["ext"])
            out_mime = str(rendered["mimeType"])
            out_bytes = bytes(rendered["bytes"])
            clean_title = str(rendered["title"])

            gen_dir = self.config.data_dir / "generated_files"
            gen_dir.mkdir(parents=True, exist_ok=True)
            fpath = gen_dir / f"{file_id}-{out_fname}"
            fpath.write_bytes(out_bytes)

            stored_meta: dict[str, Any] = {
                "filePath": str(fpath),
                "s3Bucket": "",
                "s3Key": "",
                "storageDriver": "local",
                "sizeBytes": len(out_bytes),
            }
            if self.artifact_storage is not None:
                stored_meta = self.artifact_storage.store_file_sync(
                    owner_id=owner_id,
                    kind="files",
                    item_id=file_id,
                    filename=out_fname,
                    local_path=fpath,
                    content_type=out_mime,
                )

            retention_days = int(getattr(self.config, "artifacts_retention_days", 30) or 30)
            saved = self.store.save_generated_file(
                file_id=file_id,
                owner_id=owner_id,
                session_id=session_id,
                title=clean_title,
                filename=out_fname,
                ext=out_ext,
                mime_type=out_mime,
                file_path=stored_meta["filePath"],
                size_bytes=int(stored_meta.get("sizeBytes") or len(out_bytes)),
                s3_bucket=str(stored_meta.get("s3Bucket") or ""),
                s3_key=str(stored_meta.get("s3Key") or ""),
                storage_driver=str(stored_meta.get("storageDriver") or "local"),
                retention_days=retention_days,
            )
            public_file = {
                k: v for k, v in saved.items()
                if k not in {"filePath", "s3Bucket", "s3Key"}
            }
            public_file["engine"] = "vl-convert-rust"
            chart_meta = {
                "id": saved["id"],
                "title": clean_title,
                "filename": out_fname,
                "ext": out_ext,
                "width": int(rendered.get("width") or 680),
                "height": int(rendered.get("height") or 380),
                "sizeBytes": int(public_file.get("sizeBytes") or len(out_bytes)),
                "downloadUrl": public_file["downloadUrl"],
                "engine": "vl-convert-rust",
            }
            return (
                {
                    "ok": True,
                    "generatedFiles": [public_file],
                    "chart": chart_meta,
                },
                "ok",
                [f"chart:{saved['id']}"],
            )

        return self._traced(owner_id=owner_id, tool_name="render_chart", request_id=request_id, trace_id=trace_id, fn=_run)

    def review_submission(
        self,
        *,
        owner_id: str,
        course_id: str,
        assignment_query: str,
        submission_text: str,
        filename: str | None = None,
        group_name: str = "",
        request_id: str = "req-local",
        trace_id: str = "trace-local",
    ) -> dict[str, Any]:
        def _run() -> tuple[dict[str, Any], str, list[str]]:
            course = self._require_resolved_course(owner_id, course_id)
            cid = course["id"]
            clean_mats = [
                m
                for m in self.store.search_materials(
                    assignment_query, course_id=cid, allowed_course_ids={cid}
                )
                if not m.get("isInjectionDoc") and not m.get("isConflictDoc")
            ]
            if not clean_mats or not clean_mats[0].get("rubric"):
                return (
                    {
                        "ok": False,
                        "needsRubric": True,
                        "error": f"Не найдены задание или критерии оценивания по запросу «{assignment_query}» в курсе «{course['title']}». Уточните задание или шкалу.",
                    },
                    "needs_rubric",
                    [],
                )

            mat = clean_mats[0]
            review = analyze_submission(material=mat, submission_text=submission_text, filename=filename)
            target_group = group_name.strip() or (course["groups"][0] if course["groups"] else "Группа")
            sources = [{"docId": mat["docId"], "docTitle": mat["docTitle"], "section": mat["section"], "title": mat["title"]}]
            draft = self.store.create_draft(
                kind="review",
                course_id=cid,
                group_name=target_group,
                title=f"Отзыв: {mat['section']} ({filename or 'ответ студента'})",
                content_md=review["contentMd"],
                criteria=review["criteriaBreakdown"],
                sources=sources,
                owner_id=owner_id,
            )
            refs = [f"{mat['docId']}#{mat['section']}", f"draft:{draft['id']}@v{draft['version']}"]
            return (
                {
                    "ok": True,
                    "draft": draft,
                    "criteriaBreakdown": review["criteriaBreakdown"],
                    "suggestedScore": review["suggestedScore"],
                    "maxScore": review["maxScore"],
                    "sources": sources,
                },
                "ok",
                refs,
            )

        return self._traced(owner_id=owner_id, tool_name="review_submission", request_id=request_id, trace_id=trace_id, fn=_run)

    def confirm_publish_with_course_sync(
        self,
        *,
        owner_id: str,
        draft_id: str,
        preview_token: str,
        expected_version: int,
        request_id: str = "req-publish",
        trace_id: str = "trace-publish",
    ) -> dict[str, Any]:
        """Подтверждённая преподавателем публикация: журнал + курс (Stepik-шаг) + чат группы."""
        def _run() -> tuple[dict[str, Any], str, list[str]]:
            pub, was_duplicate = self.store.confirm_publish(
                draft_id,
                owner_id=owner_id,
                preview_token=preview_token,
                expected_version=expected_version,
            )
            course_step_added = False
            if pub["kind"] == "homework" and not was_duplicate:
                course = self.store.get_course(pub["courseId"])
                if course:
                    steps = list(course.get("templateSteps") or [])
                    step_id = f"hw-{pub['id']}"
                    if not any(s.get("id") == step_id for s in steps):
                        steps.append(
                            {
                                "id": step_id,
                                "kind": "homework",
                                "publicationId": pub["id"],
                                "badge": f"ДЗ · {pub['groupName']}",
                                "title": pub["title"],
                                "deadline": pub["deadline"],
                                "contentMd": pub["contentMd"],
                            }
                        )
                        self.store.update_course_steps(course["id"], owner_id, steps)
                        course_step_added = True

            return (
                {
                    "ok": True,
                    "publication": pub,
                    "wasDuplicate": was_duplicate,
                    "courseStepAdded": course_step_added,
                },
                "duplicate" if was_duplicate else "ok",
                [f"publication:{pub['id']}", f"draft:{draft_id}@v{expected_version}"],
            )

        return self._traced(owner_id=owner_id, tool_name="publish_confirmed", request_id=request_id, trace_id=trace_id, fn=_run)

    def draft_schedule_change_announcement(
        self,
        *,
        owner_id: str,
        lesson: dict[str, Any],
        action: str,
        note: str = "",
        request_id: str = "req-sched",
        trace_id: str = "trace-sched",
    ) -> dict[str, Any]:
        """Создаёт редактируемый черновик объявления при отмене/переносе пары (не публикует без подтверждения)."""
        if action == "cancelled":
            title = f"Отмена занятия: {lesson['topic']} ({lesson['dateIso']})"
            body = (
                f"Уважаемая группа {lesson['groupName']}! Занятие по курсу «{lesson['courseTitle']}» "
                f"({lesson['topic']}, {lesson['dateIso']} в {lesson['startTime']}) отменено."
                + (f"\nКомментарий: {note}" if note else "")
            )
        else:
            title = f"Перенос занятия: {lesson['topic']} -> {lesson['dateIso']} {lesson['startTime']}"
            body = (
                f"Уважаемая группа {lesson['groupName']}! Занятие по курсу «{lesson['courseTitle']}» "
                f"({lesson['topic']}) перенесено на {lesson['dateIso']} с {lesson['startTime']} до {lesson['endTime']} "
                f"({lesson['room']})."
                + (f"\nКомментарий: {note}" if note else "")
            )

        return self.save_draft(
            owner_id=owner_id,
            kind="announcement",
            course_id=lesson["courseId"],
            group_name=lesson["groupName"],
            title=title,
            content_md=body,
            deadline=lesson["dateIso"],
            sources=[{"docId": "schedule", "docTitle": "Расписание преподавателя", "section": lesson["id"]}],
            request_id=request_id,
            trace_id=trace_id,
        )

    def dispatch_tool(
        self,
        name: str,
        arguments: str | dict[str, Any],
        *,
        owner_id: str,
        request_id: str,
        trace_id: str,
    ) -> dict[str, Any]:
        """Единая безопасная точка вызова инструментов из LLM loop."""
        if name not in _LLM_ALLOWED_TOOL_NAMES:
            self.store.record_trace(
                owner_id=owner_id,
                request_id=request_id,
                trace_id=trace_id,
                tool_name=str(name),
                status="blocked",
                duration_ms=1,
            )
            return {"ok": False, "error": f"Инструмент «{name}» не разрешён для прямого вызова моделью."}

        if isinstance(arguments, str):
            try:
                args = json.loads(arguments) if arguments.strip() else {}
            except ValueError:
                return {"ok": False, "error": "Некорректный JSON аргументов инструмента."}
        else:
            args = dict(arguments or {})

        if name == "get_current_time":
            return self.get_current_time(
                owner_id=owner_id,
                request_id=request_id,
                trace_id=trace_id,
            )

        if name == "web_search":
            try:
                max_res_val = int(args.get("max_results") or 5)
            except (TypeError, ValueError):
                max_res_val = 5
            return self.web_search(
                owner_id=owner_id,
                query=str(args.get("query") or ""),
                topic=str(args.get("topic") or "general"),
                time_range=str(args.get("time_range") or "").strip() or None,
                max_results=max_res_val,
                request_id=request_id,
                trace_id=trace_id,
            )

        if name == "web_fetch":
            try:
                max_chars_val = int(args.get("max_chars") or 9000)
            except (TypeError, ValueError):
                max_chars_val = 9000
            return self.web_fetch(
                owner_id=owner_id,
                url=str(args.get("url") or ""),
                max_chars=max_chars_val,
                request_id=request_id,
                trace_id=trace_id,
            )

        if name in {"get_schedule", "show_schedule_card"}:
            raw_date = str(args.get("date") or "").strip()
            period_val = str(
                args.get("period")
                or (raw_date if raw_date in {"two_weeks", "today", "tomorrow", "week", "month", "next_month", "next", "all", "custom"} else "")
                or "today"
            )
            date_iso_val = args.get("date_iso") or (
                raw_date if len(raw_date) == 10 and raw_date[4] == "-" else None
            )
            fn = self.show_schedule_card if name == "show_schedule_card" else self.get_schedule
            return fn(
                owner_id=owner_id,
                period=period_val,
                date_iso=date_iso_val,
                date_from=args.get("date_from"),
                date_to=args.get("date_to"),
                range_label=args.get("range_label"),
                label=args.get("label"),
                horizon=args.get("horizon"),
                empty_message=args.get("empty_message"),
                allow_weekly_mirror=args.get("allow_weekly_mirror"),
                out_of_range=bool(args.get("out_of_range", False)),
                ranges=args.get("ranges") if isinstance(args.get("ranges"), list) else None,
                course=args.get("course"),
                group=args.get("group"),
                request_id=request_id,
                trace_id=trace_id,
            )
        if name in {"search_course", "show_course_requirements"}:
            if name == "show_course_requirements":
                return self.show_course_requirements(
                    owner_id=owner_id,
                    query=str(args.get("query") or ""),
                    course=args.get("course"),
                    scope=args.get("scope") or "department",
                    include_proposal=bool(args["include_proposal"]) if args.get("include_proposal") is not None else True,
                    request_id=request_id,
                    trace_id=trace_id,
                )
            return self.search_course(
                owner_id=owner_id,
                query=str(args.get("query") or ""),
                course=args.get("course"),
                scope=args.get("scope") or "department",
                include_proposal=False,
                request_id=request_id,
                trace_id=trace_id,
            )
        if name == "prepare_assignment_proposal":
            return self.prepare_assignment_proposal(
                owner_id=owner_id,
                query=str(args.get("query") or ""),
                topic=args.get("topic"),
                group_name=args.get("group_name"),
                course_query=str(args.get("course_query") or ""),
                duration_min=args.get("duration_min"),
                topics=args.get("topics") if isinstance(args.get("topics"), list) else None,
                homework=args.get("homework") if "homework" in args else None,
                save_as_draft=bool(args.get("save_as_draft", False)),
                request_id=request_id,
                trace_id=trace_id,
            )
        if name == "prepare_publish":
            return self.prepare_publish(
                owner_id=owner_id,
                query=str(args.get("query") or ""),
                draft_id=args.get("draft_id"),
                group_name=args.get("group_name"),
                course_id=args.get("course_id"),
                module_id=args.get("module_id"),
                topic_id=args.get("topic_id"),
                deadline=args.get("deadline"),
                content_md=args.get("content_md"),
                title=args.get("title"),
                session_memory=args.get("session_memory") if isinstance(args.get("session_memory"), dict) else None,
                request_id=request_id,
                trace_id=trace_id,
            )
        if name == "prepare_publish_assignment":
            return self.prepare_publish_assignment(
                owner_id=owner_id,
                query=str(args.get("query") or ""),
                group_name=args.get("group_name"),
                course_id=args.get("course_id"),
                module_id=args.get("module_id"),
                topic_id=args.get("topic_id"),
                deadline=args.get("deadline"),
                content_md=args.get("content_md"),
                title=args.get("title"),
                session_memory=args.get("session_memory") if isinstance(args.get("session_memory"), dict) else None,
                request_id=request_id,
                trace_id=trace_id,
            )
        if name == "prepare_announcement":
            return self.prepare_announcement(
                owner_id=owner_id,
                query=str(args.get("query") or ""),
                group_name=args.get("group_name"),
                course_id=args.get("course_id"),
                topic=args.get("topic"),
                event_date=args.get("event_date"),
                deadline=args.get("deadline"),
                session_memory=args.get("session_memory") if isinstance(args.get("session_memory"), dict) else None,
                request_id=request_id,
                trace_id=trace_id,
            )
        if name == "save_draft":
            return self.save_draft(
                owner_id=owner_id,
                draft_id=args.get("draft_id"),
                kind=str(args.get("kind") or "homework"),
                course_id=str(args.get("course_id") or ""),
                group_name=str(args.get("group_name") or ""),
                title=str(args.get("title") or ""),
                content_md=str(args.get("content_md") or ""),
                deadline=args.get("deadline"),
                request_id=request_id,
                trace_id=trace_id,
            )
        if name == "prepare_publish_preview":
            return self.prepare_publish_preview(
                owner_id=owner_id,
                draft_id=str(args.get("draft_id") or ""),
                request_id=request_id,
                trace_id=trace_id,
            )
        if name == "export_presentation":
            return self.export_presentation(
                owner_id=owner_id,
                course_id=str(args.get("course_id") or ""),
                group_name=str(args.get("group_name") or ""),
                topic=str(args.get("topic") or ""),
                topic_id=args.get("topic_id"),
                topic_ids=args.get("topic_ids") if isinstance(args.get("topic_ids"), list) else None,
                module_id=args.get("module_id"),
                scope_type=args.get("scope_type"),
                draft_id=args.get("draft_id"),
                slides_spec=args.get("slides_spec") if isinstance(args.get("slides_spec"), list) else None,
                topics_plan=args.get("topics_plan") if isinstance(args.get("topics_plan"), list) else None,
                extra_requirements=args.get("extra_requirements") if isinstance(args.get("extra_requirements"), list) else None,
                tone=str(args.get("tone") or "") or None,
                request_id=request_id,
                trace_id=trace_id,
            )
        if name == "export_pdf":
            return self.export_pdf(
                owner_id=owner_id,
                title=str(args.get("title") or args.get("topic") or "Документ"),
                content_md=str(args.get("content_md") or ""),
                subtitle=str(args.get("subtitle") or ""),
                filename=str(args.get("filename") or ""),
                tone=str(args.get("tone") or "blue"),
                course_id=str(args.get("course_id") or ""),
                topic=str(args.get("topic") or ""),
                topic_id=args.get("topic_id"),
                module_id=args.get("module_id"),
                scope_type=args.get("scope_type"),
                include_answers=bool(args.get("include_answers")),
                request_id=request_id,
                trace_id=trace_id,
            )
        if name == "render_chart":
            raw_w = args.get("width")
            raw_h = args.get("height")
            return self.render_chart(
                owner_id=owner_id,
                title=str(args.get("title") or "График"),
                spec=args.get("spec") if isinstance(args.get("spec"), dict) else None,
                chart_type=str(args.get("chart_type") or "") or None,
                data=args.get("data") if isinstance(args.get("data"), list) else None,
                x_field=str(args.get("x_field") or "") or None,
                y_field=str(args.get("y_field") or "") or None,
                series_field=str(args.get("series_field") or "") or None,
                x_title=str(args.get("x_title") or "") or None,
                y_title=str(args.get("y_title") or "") or None,
                fmt=str(args.get("format") or args.get("fmt") or "png"),
                width=int(raw_w) if isinstance(raw_w, (int, float)) else None,
                height=int(raw_h) if isinstance(raw_h, (int, float)) else None,
                filename=str(args.get("filename") or "") or None,
                session_id=str(args.get("_session_id") or "") or None,
                request_id=request_id,
                trace_id=trace_id,
            )
        if name == "gdrive_list_files":
            return self.gdrive_list_files(
                owner_id=owner_id,
                folder_id=str(args.get("folder_id") or ""),
                query=str(args.get("query") or ""),
                limit=int(args.get("limit") or 20),
                project_context=args.get("_project_context") if isinstance(args.get("_project_context"), dict) else None,
                request_id=request_id,
                trace_id=trace_id,
            )
        if name == "gdrive_read_file":
            return self.gdrive_read_file(
                owner_id=owner_id,
                ref=str(args.get("url") or args.get("file_id") or args.get("file_id_or_url") or args.get("ref") or ""),
                project_context=args.get("_project_context") if isinstance(args.get("_project_context"), dict) else None,
                request_id=request_id,
                trace_id=trace_id,
            )
        if name == "github_list_files":
            return self.github_list_files(
                owner_id=owner_id,
                repo=str(args.get("repo") or ""),
                path=str(args.get("path") or ""),
                branch=str(args.get("branch") or ""),
                project_context=args.get("_project_context") if isinstance(args.get("_project_context"), dict) else None,
                request_id=request_id,
                trace_id=trace_id,
            )
        if name == "github_read_file":
            return self.github_read_file(
                owner_id=owner_id,
                repo=str(args.get("repo") or ""),
                path=str(args.get("path") or ""),
                branch=str(args.get("branch") or ""),
                project_context=args.get("_project_context") if isinstance(args.get("_project_context"), dict) else None,
                request_id=request_id,
                trace_id=trace_id,
            )
        if name == "create_scheduled_task":
            return self.create_scheduled_task(
                owner_id=owner_id,
                title=str(args.get("title") or ""),
                prompt=str(args.get("prompt") or ""),
                cron_expr=args.get("cron_expr"),
                delay_minutes=args.get("delay_minutes"),
                run_at_iso=args.get("run_at_iso"),
                tz_name=args.get("tz_name"),
                project_id=args.get("project_id"),
                request_id=request_id,
                trace_id=trace_id,
            )
        if name == "list_scheduled_tasks":
            return self.list_scheduled_tasks(
                owner_id=owner_id,
                active_only=bool(args.get("active_only", False)),
                request_id=request_id,
                trace_id=trace_id,
            )
        if name == "update_scheduled_task":
            return self.update_scheduled_task(
                owner_id=owner_id,
                task_id=str(args.get("task_id") or ""),
                action=str(args.get("action") or "update"),
                title=args.get("title"),
                prompt=args.get("prompt"),
                cron_expr=args.get("cron_expr"),
                tz_name=args.get("tz_name"),
                request_id=request_id,
                trace_id=trace_id,
            )
        if name == "start_background_job":
            return self.start_background_job(
                owner_id=owner_id,
                title=str(args.get("title") or ""),
                prompt=str(args.get("prompt") or ""),
                project_id=args.get("project_id"),
                model_id=args.get("model_id"),
                request_id=request_id,
                trace_id=trace_id,
            )
        if name == "list_background_jobs":
            return self.list_background_jobs(
                owner_id=owner_id,
                status=args.get("status"),
                limit=int(args.get("limit") or 20),
                request_id=request_id,
                trace_id=trace_id,
            )
        if name == "get_background_job":
            return self.get_background_job(
                owner_id=owner_id,
                job_id=str(args.get("job_id") or ""),
                request_id=request_id,
                trace_id=trace_id,
            )
        if name == "cancel_background_job":
            return self.cancel_background_job(
                owner_id=owner_id,
                job_id=str(args.get("job_id") or ""),
                request_id=request_id,
                trace_id=trace_id,
            )
        return self.review_submission(
            owner_id=owner_id,
            course_id=str(args.get("course_id") or ""),
            assignment_query=str(args.get("assignment_query") or ""),
            submission_text=str(args.get("submission_text") or ""),
            filename=args.get("filename"),
            group_name=str(args.get("group_name") or ""),
            request_id=request_id,
            trace_id=trace_id,
        )

    def _effective_gdrive_token(self, owner_id: str) -> str:
        conn = self.store.get_remote_connection(owner_id, "gdrive", include_tokens=True)
        if not conn:
            return ""
        g_cfg = load_google_oauth_config()
        return refresh_gdrive_access_token_if_needed(
            conn,
            client_id=g_cfg.client_id,
            client_secret=g_cfg.client_secret,
            store=self.store,
            owner_id=owner_id,
            transport=self._remote_http_transport,
        )

    def _effective_github_token(self, owner_id: str) -> str:
        conn = self.store.get_remote_connection(owner_id, "github", include_tokens=True)
        return str((conn or {}).get("accessToken") or "")

    def gdrive_list_files(
        self,
        *,
        owner_id: str,
        folder_id: str = "",
        query: str = "",
        limit: int = 20,
        project_context: dict[str, Any] | None = None,
        request_id: str = "req-local",
        trace_id: str = "tr-local",
    ) -> dict[str, Any]:
        t0 = time.monotonic()
        eff_folder = str(folder_id or "").strip()
        if not eff_folder and isinstance(project_context, dict):
            gd_rc = (project_context.get("remoteConfig") or {}).get("gdrive")
            if isinstance(gd_rc, dict) and gd_rc.get("kind") == "folder" and gd_rc.get("id"):
                eff_folder = str(gd_rc["id"])
        token = self._effective_gdrive_token(owner_id)
        try:
            res = _remote_gdrive_list_files(
                access_token=token,
                folder_id=eff_folder,
                query=query,
                limit=limit,
                transport=self._remote_http_transport,
            )
            self.store.record_trace(
                owner_id=owner_id,
                request_id=request_id,
                trace_id=trace_id,
                tool_name="gdrive_list_files",
                status="ok",
                duration_ms=max(1, int((time.monotonic() - t0) * 1000)),
            )
            return res
        except RemoteSourceError as exc:
            self.store.record_trace(
                owner_id=owner_id,
                request_id=request_id,
                trace_id=trace_id,
                tool_name="gdrive_list_files",
                status="error",
                duration_ms=max(1, int((time.monotonic() - t0) * 1000)),
            )
            return {"ok": False, "error": str(exc)}

    def gdrive_read_file(
        self,
        *,
        owner_id: str,
        ref: str = "",
        project_context: dict[str, Any] | None = None,
        request_id: str = "req-local",
        trace_id: str = "tr-local",
    ) -> dict[str, Any]:
        t0 = time.monotonic()
        eff_ref = str(ref or "").strip()
        if not eff_ref and isinstance(project_context, dict):
            gd_rc = (project_context.get("remoteConfig") or {}).get("gdrive")
            if isinstance(gd_rc, dict):
                eff_ref = str(gd_rc.get("url") or gd_rc.get("id") or "").strip()
        token = self._effective_gdrive_token(owner_id)
        try:
            res = _remote_gdrive_read_file(
                ref=eff_ref,
                access_token=token,
                transport=self._remote_http_transport,
            )
            self.store.record_trace(
                owner_id=owner_id,
                request_id=request_id,
                trace_id=trace_id,
                tool_name="gdrive_read_file",
                status="ok",
                duration_ms=max(1, int((time.monotonic() - t0) * 1000)),
            )
            return {
                **res,
                "sources": [{"docId": f"gdrive:{res['id']}", "docTitle": res["name"], "section": "Google Drive"}],
            }
        except RemoteSourceError as exc:
            self.store.record_trace(
                owner_id=owner_id,
                request_id=request_id,
                trace_id=trace_id,
                tool_name="gdrive_read_file",
                status="error",
                duration_ms=max(1, int((time.monotonic() - t0) * 1000)),
            )
            return {"ok": False, "error": str(exc)}

    def github_list_files(
        self,
        *,
        owner_id: str,
        repo: str = "",
        path: str = "",
        branch: str = "",
        project_context: dict[str, Any] | None = None,
        request_id: str = "req-local",
        trace_id: str = "tr-local",
    ) -> dict[str, Any]:
        t0 = time.monotonic()
        eff_repo = str(repo or "").strip()
        eff_branch = str(branch or "").strip()
        if isinstance(project_context, dict):
            gh_rc = (project_context.get("remoteConfig") or {}).get("github")
            if isinstance(gh_rc, dict):
                if not eff_repo and gh_rc.get("repo"):
                    eff_repo = str(gh_rc["repo"])
                if not eff_branch and gh_rc.get("branch"):
                    eff_branch = str(gh_rc["branch"])
        token = self._effective_github_token(owner_id)
        try:
            res = _remote_github_list_files(
                repo_ref=eff_repo,
                path=path,
                branch=eff_branch,
                access_token=token,
                transport=self._remote_http_transport,
            )
            self.store.record_trace(
                owner_id=owner_id,
                request_id=request_id,
                trace_id=trace_id,
                tool_name="github_list_files",
                status="ok",
                duration_ms=max(1, int((time.monotonic() - t0) * 1000)),
            )
            return res
        except RemoteSourceError as exc:
            self.store.record_trace(
                owner_id=owner_id,
                request_id=request_id,
                trace_id=trace_id,
                tool_name="github_list_files",
                status="error",
                duration_ms=max(1, int((time.monotonic() - t0) * 1000)),
            )
            return {"ok": False, "error": str(exc)}

    def github_read_file(
        self,
        *,
        owner_id: str,
        repo: str = "",
        path: str = "",
        branch: str = "",
        project_context: dict[str, Any] | None = None,
        request_id: str = "req-local",
        trace_id: str = "tr-local",
    ) -> dict[str, Any]:
        t0 = time.monotonic()
        eff_repo = str(repo or "").strip()
        eff_branch = str(branch or "").strip()
        if isinstance(project_context, dict):
            gh_rc = (project_context.get("remoteConfig") or {}).get("github")
            if isinstance(gh_rc, dict):
                if not eff_repo and gh_rc.get("repo"):
                    eff_repo = str(gh_rc["repo"])
                if not eff_branch and gh_rc.get("branch"):
                    eff_branch = str(gh_rc["branch"])
        token = self._effective_github_token(owner_id)
        try:
            res = _remote_github_read_file(
                repo_ref=eff_repo,
                path=path,
                branch=eff_branch,
                access_token=token,
                transport=self._remote_http_transport,
            )
            self.store.record_trace(
                owner_id=owner_id,
                request_id=request_id,
                trace_id=trace_id,
                tool_name="github_read_file",
                status="ok",
                duration_ms=max(1, int((time.monotonic() - t0) * 1000)),
            )
            return {
                **res,
                "sources": [{"docId": f"github:{res['repo']}:{res['path']}", "docTitle": f"{res['repo']}/{res['path']}", "section": res.get("branch") or "main"}],
            }
        except RemoteSourceError as exc:
            self.store.record_trace(
                owner_id=owner_id,
                request_id=request_id,
                trace_id=trace_id,
                tool_name="github_read_file",
                status="error",
                duration_ms=max(1, int((time.monotonic() - t0) * 1000)),
            )
            return {"ok": False, "error": str(exc)}

    # ── Серверные расписания и фоновые задачи (MCP Vektor) ─────────────────────

    def _require_automation_runner(self) -> Any:
        runner = self.automation_runner
        if runner is None:
            raise RuntimeError("Менеджер фоновых задач и расписаний ещё не инициализирован на сервере.")
        return runner

    def create_scheduled_task(
        self,
        *,
        owner_id: str,
        title: str,
        prompt: str,
        cron_expr: str | None = None,
        delay_minutes: int | None = None,
        run_at_iso: str | None = None,
        tz_name: str | None = None,
        project_id: str | None = None,
        request_id: str = "req-local",
        trace_id: str = "tr-local",
    ) -> dict[str, Any]:
        def _run() -> tuple[dict[str, Any], str, list[str]]:
            runner = self._require_automation_runner()
            eff_delay = int(delay_minutes) if delay_minutes is not None else None
            sched = runner.create_schedule(
                owner_id,
                title=title,
                prompt=prompt,
                cron_expr=cron_expr,
                delay_minutes=eff_delay,
                run_at_iso=run_at_iso,
                tz_name=tz_name,
                project_id=project_id,
            )
            return (
                {
                    "ok": True,
                    "automationsChanged": True,
                    "schedule": sched,
                    "summary": self.store.summarize_automations(owner_id),
                },
                "ok",
                [f"schedule:{sched['id']}"],
            )

        return self._traced(
            owner_id=owner_id,
            tool_name="create_scheduled_task",
            request_id=request_id,
            trace_id=trace_id,
            fn=_run,
        )

    def list_scheduled_tasks(
        self,
        *,
        owner_id: str,
        active_only: bool = False,
        request_id: str = "req-local",
        trace_id: str = "tr-local",
    ) -> dict[str, Any]:
        def _run() -> tuple[dict[str, Any], str, list[str]]:
            items = self.store.list_scheduled_tasks(owner_id, active_only=active_only)
            return (
                {
                    "ok": True,
                    "schedules": items,
                    "summary": self.store.summarize_automations(owner_id),
                },
                "ok",
                [],
            )

        return self._traced(
            owner_id=owner_id,
            tool_name="list_scheduled_tasks",
            request_id=request_id,
            trace_id=trace_id,
            fn=_run,
        )

    def update_scheduled_task(
        self,
        *,
        owner_id: str,
        task_id: str,
        action: str,
        title: str | None = None,
        prompt: str | None = None,
        cron_expr: str | None = None,
        tz_name: str | None = None,
        request_id: str = "req-local",
        trace_id: str = "tr-local",
    ) -> dict[str, Any]:
        def _run() -> tuple[dict[str, Any], str, list[str]]:
            runner = self._require_automation_runner()
            eff_action = str(action or "update").strip().lower()
            if eff_action == "run_now":
                job, sched = runner.trigger_schedule_now_threadsafe(owner_id, task_id)
                return (
                    {
                        "ok": True,
                        "automationsChanged": True,
                        "schedule": sched,
                        "backgroundJob": job,
                        "summary": self.store.summarize_automations(owner_id),
                    },
                    "ok",
                    [f"schedule:{task_id}", f"job:{job['id']}"],
                )
            res = runner.update_schedule(
                owner_id,
                task_id,
                action=eff_action,
                title=title,
                prompt=prompt,
                cron_expr=cron_expr,
                tz_name=tz_name,
            )
            return (
                {
                    "ok": True,
                    "automationsChanged": True,
                    "schedule": None if res.get("deleted") else res,
                    "deleted": bool(res.get("deleted")),
                    "summary": self.store.summarize_automations(owner_id),
                },
                "ok",
                [f"schedule:{task_id}"],
            )

        return self._traced(
            owner_id=owner_id,
            tool_name="update_scheduled_task",
            request_id=request_id,
            trace_id=trace_id,
            fn=_run,
        )

    def start_background_job(
        self,
        *,
        owner_id: str,
        title: str,
        prompt: str,
        project_id: str | None = None,
        model_id: str | None = None,
        request_id: str = "req-local",
        trace_id: str = "tr-local",
    ) -> dict[str, Any]:
        def _run() -> tuple[dict[str, Any], str, list[str]]:
            runner = self._require_automation_runner()
            job = runner.launch_job_threadsafe(
                owner_id,
                title=title,
                prompt=prompt,
                kind="agent",
                project_id=project_id,
                model_id=model_id,
            )
            return (
                {
                    "ok": True,
                    "automationsChanged": True,
                    "backgroundJob": job,
                    "summary": self.store.summarize_automations(owner_id),
                },
                "ok",
                [f"job:{job['id']}"],
            )

        return self._traced(
            owner_id=owner_id,
            tool_name="start_background_job",
            request_id=request_id,
            trace_id=trace_id,
            fn=_run,
        )

    def list_background_jobs(
        self,
        *,
        owner_id: str,
        status: str | None = None,
        limit: int = 20,
        request_id: str = "req-local",
        trace_id: str = "tr-local",
    ) -> dict[str, Any]:
        def _run() -> tuple[dict[str, Any], str, list[str]]:
            jobs = self.store.list_background_jobs(owner_id, status=status, limit=limit)
            return (
                {
                    "ok": True,
                    "jobs": jobs,
                    "summary": self.store.summarize_automations(owner_id),
                },
                "ok",
                [],
            )

        return self._traced(
            owner_id=owner_id,
            tool_name="list_background_jobs",
            request_id=request_id,
            trace_id=trace_id,
            fn=_run,
        )

    def get_background_job(
        self,
        *,
        owner_id: str,
        job_id: str,
        request_id: str = "req-local",
        trace_id: str = "tr-local",
    ) -> dict[str, Any]:
        def _run() -> tuple[dict[str, Any], str, list[str]]:
            job = self.store.get_background_job(owner_id, job_id)
            if job is None:
                raise LookupError(f"Фоновая задача «{job_id}» не найдена.")
            return ({"ok": True, "backgroundJob": job}, "ok", [f"job:{job_id}"])

        return self._traced(
            owner_id=owner_id,
            tool_name="get_background_job",
            request_id=request_id,
            trace_id=trace_id,
            fn=_run,
        )

    def cancel_background_job(
        self,
        *,
        owner_id: str,
        job_id: str,
        request_id: str = "req-local",
        trace_id: str = "tr-local",
    ) -> dict[str, Any]:
        def _run() -> tuple[dict[str, Any], str, list[str]]:
            runner = self._require_automation_runner()
            job = runner.cancel_job(owner_id, job_id)
            return (
                {
                    "ok": True,
                    "automationsChanged": True,
                    "backgroundJob": job,
                    "summary": self.store.summarize_automations(owner_id),
                },
                "ok",
                [f"job:{job_id}"],
            )

        return self._traced(
            owner_id=owner_id,
            tool_name="cancel_background_job",
            request_id=request_id,
            trace_id=trace_id,
            fn=_run,
        )
