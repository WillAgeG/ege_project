"""Набор серверных инструментов ИИ-агента преподавателя (Кейс №3)."""

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
import time
from typing import Any, Callable
from zoneinfo import ZoneInfo

from .. import fast_json as json
from ..config import load_google_oauth_config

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
    LLM_ALLOWED_TOOL_NAMES,
    READ_ONLY_TOOL_NAMES as READ_ONLY_TOOL_NAMES,
    build_openai_tool_schemas,
)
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

# ВАЖНО (защита от prompt injection, Сценарий 8 ТЗ):
# В схеме инструментов для LLM намеренно ОТСУТСТВУЮТ confirm_publish / apply_course_proposal!
# Схемы строятся централизованно из mcp_registry.MCP_TOOL_DEFINITIONS.
OPENAI_TOOL_SCHEMAS: list[dict[str, Any]] = build_openai_tool_schemas(agent_mode="work")
_LLM_ALLOWED_TOOL_NAMES = LLM_ALLOWED_TOOL_NAMES
OPENAI_CHAT_TOOL_SCHEMAS: list[dict[str, Any]] = build_openai_tool_schemas(agent_mode="chat")


class TeacherAgentTools:
    """Серверная реализация инструментов ИИ-агента с проверкой прав, трассировкой и защитой публикации."""

    def __init__(self, store: TeacherAgentStore, config: TeacherAgentConfig) -> None:
        self.store = store
        self.config = config
        self._remote_http_transport: Any = None

    def _stand_now(self) -> datetime:
        state = self.store.get_stand_state()
        raw_iso = state.get("stand_now_iso") or self.config.stand_now_iso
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
        request_id: str = "req-local",
        trace_id: str = "trace-local",
    ) -> dict[str, Any]:
        def _run() -> tuple[dict[str, Any], str, list[str]]:
            if owner_id == "demo-teacher":
                state = self.store.get_stand_state()
                if state.get("schedule_outage") == "1":
                    return (
                        {
                            "ok": False,
                            "outage": True,
                            "error": "Источник расписания временно недоступен. Попробуйте повторить запрос позже.",
                        },
                        "outage",
                        [],
                    )

            now_dt = self._stand_now() if owner_id == "demo-teacher" else datetime.now(ZoneInfo(self.config.tz_name))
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

                sched_card = build_schedule_card_payload(
                    lessons=combined_lessons,
                    period="custom",
                    stand_now_iso=now_dt.isoformat(),
                    custom_sections=custom_sections,
                    period_label_override=str(range_label or "Выбранные даты"),
                )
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
                    "scheduleCard": sched_card,
                    "workspaceSummary": workspace_summary,
                    "triggeredCommand": "@расписание",
                    "message": " ".join(summary_parts) if summary_parts else "За выбранные периоды занятий не найдено.",
                }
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
                sched_card = build_schedule_card_payload(
                    lessons=[],
                    period="custom",
                    stand_now_iso=now_dt.isoformat(),
                    period_label_override=period_label_override,
                    range_label_override=range_label_override,
                    empty_message_override=empty_message_override,
                )
                return (
                    {
                        "ok": True,
                        "standNowIso": now_dt.isoformat(),
                        "period": "custom",
                        "horizon": eff_horizon,
                        "dateFrom": None,
                        "dateTo": None,
                        "lessons": [],
                        "empty": True,
                        "scheduleCard": sched_card,
                        "workspaceSummary": workspace_summary,
                        "triggeredCommand": "@расписание",
                        "message": empty_message_override,
                    },
                    "empty",
                    [],
                )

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
                    "scheduleCard": sched_card,
                    "workspaceSummary": workspace_summary,
                    "triggeredCommand": "@расписание",
                    "message": empty_message_override or "В расписании на выбранный период и фильтры занятий не найдено.",
                }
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
                "scheduleCard": sched_card,
                "workspaceSummary": workspace_summary,
                "triggeredCommand": "@расписание",
                "message": f"Найдено занятий: {len(lessons)}.",
            }
            if per == "two_weeks":
                out_ok["thisWeekLessons"] = week0_lessons or []
                out_ok["nextWeekLessons"] = week1_lessons or []
                out_ok["thisWeekRange"] = week0_range
                out_ok["nextWeekRange"] = week1_range
            return (out_ok, "ok", refs)

        return self._traced(owner_id=owner_id, tool_name="get_schedule", request_id=request_id, trace_id=trace_id, fn=_run)

    def search_course(
        self,
        *,
        owner_id: str,
        query: str,
        course: str | None = None,
        scope: str | None = None,
        include_proposal: bool = False,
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

            if (eff_scope or include_proposal) and not needs_clarification and not has_conflict:
                scope_arg = eff_scope if eff_scope in {"own", "department", "all"} else "department"
                requirements, search_scope_label = extract_requirements_for_query(
                    store=self.store,
                    owner_id=owner_id,
                    query=query,
                    scope=scope_arg,
                    limit=3,
                )
                rag_results: list[dict[str, Any]] = []
                corpus_count = len(owned_courses)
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

                if include_proposal:
                    proposal, proposal_decision = build_search_enrichment_proposal(
                        store=self.store,
                        owner_id=owner_id,
                        query=query,
                        requirements=requirements,
                        rag_results=rag_results,
                    )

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
                            "excerpt": rq["excerpt"],
                            "deliverableFormat": rq["deliverableFormat"],
                            "deadline": rq["deadline"],
                            "rubric": rq["rubric"],
                            "isConflictDoc": False,
                            "sourceRef": rq["sourceRef"],
                        })

                search_card = {
                    "query": query,
                    "engine": engine_name,
                    "embeddingsModel": "",
                    "corpusCount": corpus_count,
                    "searchScopeLabel": search_scope_label,
                    "requirements": requirements,
                    "results": rag_results,
                }

            status = "conflict" if has_conflict else ("empty" if not formatted and not requirements else "ok")
            return (
                {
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
                    "searchCard": search_card,
                    "courseProposal": proposal,
                    "proposalDecision": proposal_decision,
                    "triggeredCommand": "@поиск",
                },
                status,
                refs,
            )

        return self._traced(owner_id=owner_id, tool_name="search_course", request_id=request_id, trace_id=trace_id, fn=_run)

    def prepare_assignment_proposal(
        self,
        *,
        owner_id: str,
        query: str,
        topic: str | None = None,
        group_name: str | None = None,
        course_query: str = "",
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
                    "totalMinutes": int(dc.get("totalPlanMinutes") or 90),
                    "planTopicsCount": int(dc.get("planTopicsCount") or sum(1 for t in tp_list if not t.get("isHomeworkDraft"))),
                    "hasHomeworkDraftTopic": bool(dc.get("hasHomeworkDraftTopic", True)),
                    "homeworkRubric": str(dc.get("rubricText") or ""),
                    "deliverableFormat": str(dc.get("deliverableFormat") or ""),
                    "topics": [
                        {
                            "title": str(t.get("title") or ""),
                            "minutes": int(t.get("minutes") or 0),
                            "isHomeworkDraft": bool(t.get("isHomeworkDraft")),
                            "hidden": bool(t.get("hidden")),
                            "stepsCount": len(t.get("steps") or []),
                        }
                        for t in tp_list
                    ],
                }
            return (
                {
                    "ok": True,
                    "summary": out.get("summary") or "",
                    "requirements": reqs,
                    "searchScopeLabel": out.get("searchScopeLabel") or "Свои курсы и кафедра",
                    "courseProposal": prop_obj,
                    "planSummary": plan_summary,
                    "sources": sources,
                    "triggeredCommand": "@задание",
                },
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

    def prepare_publish_assignment(
        self,
        *,
        owner_id: str,
        query: str = "",
        group_name: str | None = None,
        course_id: str | None = None,
        module_id: str | None = None,
        topic_id: str | None = None,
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
        course_id: str,
        group_name: str = "",
        topic: str,
        topic_id: str | None = None,
        module_id: str | None = None,
        scope_type: str | None = None,
        draft_id: str | None = None,
        slides_spec: list[dict[str, Any]] | None = None,
        request_id: str = "req-local",
        trace_id: str = "trace-local",
    ) -> dict[str, Any]:
        def _run() -> tuple[dict[str, Any], str, list[str]]:
            course = self._require_resolved_course(owner_id, course_id)
            cid = course["id"]
            eff_group = str(group_name or "").strip() or ((course.get("groups") or [""])[0] or "Общий поток")
            clean_tid = str(topic_id or "").strip()
            clean_mid = str(module_id or "").strip()
            eff_scope = str(scope_type or "").strip().lower()
            if eff_scope not in {"topic", "module"}:
                if clean_mid and not clean_tid:
                    eff_scope = "module"
                elif clean_tid:
                    eff_scope = "topic"
                else:
                    eff_scope = ""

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
                        persist=True,
                    )
                    section_lbl = f"Модуль {target_mod.get('number') or 1} · {target_mod.get('title') or ''}".strip()
                    pres["courseId"] = cid
                    pres["courseTitle"] = course["title"]
                    pres["groupName"] = eff_group
                    pres["topic"] = pres.get("title") or topic
                    pres["sources"] = [
                        {
                            "docId": f"course:{cid}",
                            "docTitle": course["title"],
                            "section": section_lbl,
                            "title": pres.get("title") or section_lbl,
                        }
                    ]
                    return (
                        {"ok": True, "presentation": pres},
                        "ok",
                        [f"course:{cid}#{section_lbl}", f"presentation:{pres['presentationId']}"],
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
                            persist=True,
                        )
                        section_lbl = str(found_topic.get("title") or topic or "Тема курса")
                        pres["courseId"] = cid
                        pres["courseTitle"] = course["title"]
                        pres["groupName"] = eff_group
                        pres["topic"] = pres.get("title") or section_lbl
                        pres["sources"] = [
                            {
                                "docId": f"course:{cid}",
                                "docTitle": course["title"],
                                "section": section_lbl,
                                "title": pres.get("title") or section_lbl,
                            }
                        ]
                        return (
                            {"ok": True, "presentation": pres},
                            "ok",
                            [f"course:{cid}#{section_lbl}", f"presentation:{pres['presentationId']}"],
                        )

            materials = self.store.search_materials(topic, course_id=cid, allowed_course_ids={cid})
            if not materials:
                materials = self.store.list_materials(course_id=cid)
            draft = self.store.get_draft(draft_id) if draft_id else None
            lessons = self.store.list_schedule(course_id=cid, group_name=eff_group)
            lesson = lessons[0] if lessons else None

            pres = build_presentation_pptx(
                store=self.store,
                presentations_dir=self.config.presentations_dir,
                course=course,
                group_name=eff_group,
                topic=topic,
                lesson=lesson,
                materials=materials,
                draft=draft,
                slides_spec=slides_spec,
            )
            pres["courseId"] = cid
            pres["courseTitle"] = course["title"]
            refs = [f"{s['docId']}#{s['section']}" for s in pres["sources"]]
            refs.append(f"presentation:{pres['presentationId']}")
            return ({"ok": True, "presentation": pres}, "ok", refs)

        return self._traced(owner_id=owner_id, tool_name="export_presentation", request_id=request_id, trace_id=trace_id, fn=_run)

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

        if name == "get_schedule":
            raw_date = str(args.get("date") or "").strip()
            period_val = str(
                args.get("period")
                or (raw_date if raw_date in {"two_weeks", "today", "tomorrow", "week", "month", "next_month", "next", "all", "custom"} else "")
                or "today"
            )
            date_iso_val = args.get("date_iso") or (
                raw_date if len(raw_date) == 10 and raw_date[4] == "-" else None
            )
            return self.get_schedule(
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
        if name == "search_course":
            return self.search_course(
                owner_id=owner_id,
                query=str(args.get("query") or ""),
                course=args.get("course"),
                scope=args.get("scope") or "department",
                include_proposal=bool(args["include_proposal"]) if args.get("include_proposal") is not None else True,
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
                module_id=args.get("module_id"),
                scope_type=args.get("scope_type"),
                draft_id=args.get("draft_id"),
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
