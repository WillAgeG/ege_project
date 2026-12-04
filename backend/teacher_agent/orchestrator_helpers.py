"""Промпты, детекторы интентов и вспомогательные функции оркестратора."""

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
    detect_command_intent,
    extract_group_from_query,
    extract_publish_deadline_from_query,
    is_announcement_query,
    is_publish_assignment_query,
    select_mcp_tool_for_query,
)
from .doc_extract import is_homework_review_attachment
from .dsh_worker import normalize_reasoning_effort
from .semantic_router import RouteDecision, VectorSemanticRouter
from .temporal import format_date_ru, resolve_temporal_expressions
from .tools import (
    OPENAI_CHAT_TOOL_SCHEMAS,
    OPENAI_TOOL_SCHEMAS,
    READ_ONLY_TOOL_NAMES,
    TeacherAgentTools,
)
from .ui_blocks import merge_sources as _merge_sources


_VALID_PERM_MODES = frozenset({"review", "default", "auto", "turbo"})

_CANNED_REFUSAL_MARKERS = (
    "не могу помочь с этим запросом",
    "могу помочь только с учебными задачами",
    "я могу помочь с учебными задачами, расписанием",
)

_HISTORY_POISON_MARKERS = _CANNED_REFUSAL_MARKERS + (
    "превышен таймаут ожидания ответа от gigachat",
)


_INTERNAL_API_HOST_RE = re.compile(r"https?://[^\s/)\"']+(/api/teacher-agent/[^\s)\"']+)")
_REDUNDANT_PPTX_LINK_LINE_RE = re.compile(
    r"^\s*(?:[-*•]\s*)?(?:\*\*|__)?(?:ссылка\s+на\s+(?:презентац\w*|pdf|документ\w*)|скачать\s+(?:презентац\w*|pdf|документ\w*)|ссылка\s+для\s+скачиван\w*)"
    r"(?:\*\*|__)?\s*:?.*(?:/api/teacher-agent/(?:presentations|pdfs)/|\[скачать[^\]]*\]).*$",
    re.IGNORECASE,
)
_INTERNAL_TOOL_NAMES_RE = re.compile(
    r"\b(?:prepare_assignment_proposal|prepare_publish|prepare_publish_assignment|prepare_announcement|"
    r"prepare_publish_preview|export_presentation|export_pdf|get_current_time|get_schedule|show_schedule_card|"
    r"search_course|show_course_requirements|save_draft|review_submission)\b",
    re.IGNORECASE,
)


def _strip_internal_tool_leak(text: str) -> str:
    """Убирает случайные упоминания внутренних MCP-идентификаторов в предложениях/строках."""
    if not _INTERNAL_TOOL_NAMES_RE.search(text):
        return text
    cleaned_lines: list[str] = []
    for ln in text.splitlines():
        if not _INTERNAL_TOOL_NAMES_RE.search(ln):
            cleaned_lines.append(ln)
            continue
        sentences = re.split(r"(?<=[.!?])\s+", ln.strip())
        kept_sentences = [s for s in sentences if s and not _INTERNAL_TOOL_NAMES_RE.search(s)]
        if kept_sentences:
            cleaned_lines.append(" ".join(kept_sentences))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(cleaned_lines)).strip()


def _clean_assistant_reply(reply: str, artifacts: dict[str, Any]) -> str:
    """Убирает выдуманные внешние хосты для локальных API-URL, внутренние имена инструментов и лишнюю ссылку PPTX/PDF."""
    text = str(reply or "").strip()
    if not text:
        return "Готово."
    text = _INTERNAL_API_HOST_RE.sub(r"\1", text)
    text = _strip_internal_tool_leak(text)
    if artifacts.get("presentation") or artifacts.get("pdfDocument"):
        kept_lines = [ln for ln in text.splitlines() if not _REDUNDANT_PPTX_LINK_LINE_RE.match(ln)]
        text = re.sub(r"\n{3,}", "\n\n", "\n".join(kept_lines)).strip()
    return text or "Готово."


def _is_canned_refusal(text: str) -> bool:
    low = re.sub(r"\s+", " ", str(text or "").strip().lower().replace("ё", "е"))
    return bool(low and any(marker in low for marker in _CANNED_REFUSAL_MARKERS))

_PDF_CREATE_VERB_RE = re.compile(
    r"\b(?:собери|собрать|собер[ие]те|сделай|сделать|сделайте|создай|создать|создайте|"
    r"сгенерируй|сгенерировать|экспорт\w*|выгруз\w*|сохран\w*|оформ\w*|подготов\w*|"
    r"сформируй|сформировать|сверста\w*|сконвертиру\w*|перевед\w*|преобраз\w*)\b",
    re.IGNORECASE,
)
_PDF_FORMAT_MENTION_RE = re.compile(
    r"(?:\bв\s+(?:формате\s+)?(?:pdf|пдф)\b|\b(?:pdf|пдф)[- ]?(?:файл|документ|конспект|шпаргалк|резюме|отч[её]т|вариант|верси|тест|памятк))",
    re.IGNORECASE,
)
_PDF_READ_ONLY_GUARD_RE = re.compile(
    r"(?:что\s+(?:написано\s+)?в\s+(?:этом\s+|прикрепл\w*\s+|вложен\w*\s+)?(?:pdf|пдф)"
    r"|прочитай\w*\s+(?:этот\s+)?(?:pdf|пдф)"
    r"|извлек\w*\s+текст\s+из\s+(?:pdf|пдф)"
    r"|проверь\w*\s+(?:этот\s+)?(?:pdf|пдф)"
    r"|\b(?:в|из)\s+(?:этом|прикрепл\w*|вложен\w*)\s+(?:pdf|пдф)\b)",
    re.IGNORECASE,
)


_ARTIFACT_MIME_BY_EXT: dict[str, str] = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "pdf": "application/pdf",
    "md": "text/markdown; charset=utf-8",
    "txt": "text/plain; charset=utf-8",
    "csv": "text/csv; charset=utf-8",
    "html": "text/html; charset=utf-8",
    "htm": "text/html; charset=utf-8",
    "json": "application/json; charset=utf-8",
    "xml": "application/xml; charset=utf-8",
    "rtf": "application/rtf",
    "odt": "application/vnd.oasis.opendocument.text",
    "ods": "application/vnd.oasis.opendocument.spreadsheet",
    "odp": "application/vnd.oasis.opendocument.presentation",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
    "gif": "image/gif",
    "svg": "image/svg+xml",
    "mp4": "video/mp4",
    "webm": "video/webm",
    "mov": "video/quicktime",
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
    "ogg": "audio/ogg",
    "zip": "application/zip",
    "ics": "text/calendar; charset=utf-8",
    "sql": "application/sql; charset=utf-8",
}


def _guess_artifact_mime(ext: str) -> str:
    clean = str(ext or "").strip().lower().lstrip(".")
    if clean in _ARTIFACT_MIME_BY_EXT:
        return _ARTIFACT_MIME_BY_EXT[clean]
    if clean:
        guessed, _ = mimetypes.guess_type(f"file.{clean}")
        if guessed:
            return guessed
    return "application/octet-stream"


def _is_pdf_export_query(message: str) -> bool:
    """Распознаёт явный запрос на сборку или выгрузку PDF-файла (не путая с чтением вложения)."""
    low = str(message or "").strip().lower().replace("ё", "е")
    if not low or ("pdf" not in low and "пдф" not in low):
        return False
    has_create_verb = bool(_PDF_CREATE_VERB_RE.search(low))
    if not has_create_verb and _PDF_READ_ONLY_GUARD_RE.search(low):
        return False
    if has_create_verb or _PDF_FORMAT_MENTION_RE.search(low):
        return True
    return bool(re.search(r"(?:нужен|нужна|нужно|хочу|можно|дай|выдай|пришли|скинь)\s+.*\b(?:pdf|пдф)\b", low))


_WS_FILE_EXT_RE = re.compile(
    r"(?:\.(?:docx|xlsx|pptx|csv|md|markdown|txt|json|xml|html|png|jpg|jpeg|svg|webp|mp4|webm|mov|mp3|wav|ogg|m4a|zip|tar|gz|odt|ods|odp)\b"
    r"|\b(?:word|ворд\w*|excel|эксел\w*|ексел\w*|docx|xlsx|pptx|markdown|маркдаун\w*|csv|mp4|mp3|wav|zip|архив\w*"
    r"|таблиц\w*\s+(?:excel|эксел\w*|ексел\w*|xlsx)|видео\w*\s+\.?mp4|аудио\w*\s+\.?mp3)\b)",
    re.IGNORECASE,
)
_WS_FILE_CREATE_VERB_RE = re.compile(
    r"\b(?:собери|собрать|собер[ие]те|сделай|сделать|сделайте|создай|создать|создайте|"
    r"сгенерир\w*|состав\w*|экспорт\w*|выгруз\w*|сохран\w*|оформ\w*|подготов\w*|"
    r"сформиру\w*|сверста\w*|конвертир\w*|сконвертир\w*|перевед\w*|преобраз\w*|"
    r"нарису\w*|постро\w*|запиш\w*|нужен|нужна|нужно|хочу|дай|скинь|пришли)\b",
    re.IGNORECASE,
)
_WS_FILE_READ_ONLY_GUARD_RE = re.compile(
    r"(?:что\s+(?:написано\s+)?в\s+(?:этом\s+|прикрепл\w*\s+|вложен\w*\s+)?(?:файл\w*|документ\w*|docx|xlsx|pptx|word|ворд\w*|excel|эксел\w*)"
    r"|прочита\w*\s+(?:этот\s+|прикрепл\w*\s+)?(?:файл\w*|документ\w*|docx|xlsx|pptx|word|ворд\w*|excel|эксел\w*)"
    r"|извлек\w*\s+текст\s+из"
    r"|провер\w*\s+(?:этот\s+|прикрепл\w*\s+)?(?:файл\w*|документ\w*|docx|xlsx|pptx|word|ворд\w*|excel|эксел\w*)"
    r"|\b(?:в|из)\s+(?:этом|прикрепл\w*|вложен\w*)\s+(?:файл\w*|документ\w*|docx|xlsx|pptx|word|ворд\w*|excel|эксел\w*)\b)",
    re.IGNORECASE,
)


def _is_workspace_file_request(message: str) -> bool:
    """Распознаёт запрос на создание или конвертацию скачиваемого файла (.docx, .xlsx, .mp4 и др.) в песочнице."""
    low = str(message or "").strip().lower().replace("ё", "е")
    if not low or not _WS_FILE_EXT_RE.search(low):
        return False
    has_create_verb = bool(_WS_FILE_CREATE_VERB_RE.search(low))
    if not has_create_verb and _WS_FILE_READ_ONLY_GUARD_RE.search(low):
        return False
    if has_create_verb:
        return True
    return bool(
        re.search(
            r"(?:\bв\s+(?:формате\s+)?(?:docx|xlsx|pptx|csv|md|markdown|word|excel|mp4|mp3|zip)\b"
            r"|(?:word|ворд|excel|эксел\w*|docx|xlsx|pptx|csv|zip)[- ]?(?:файл|документ|таблиц\w*|архив\w*))",
            low,
        )
    )
def _sanitize_llm_history(history: list[dict[str, Any]] | tuple[dict[str, Any], ...], *, max_items: int = 8) -> list[dict[str, str]]:
    """Убирает из контекста LLM старые шаблонные отказы и таймауты (не меняя БД), чтобы модель не копировала отказ."""
    cleaned: list[dict[str, str]] = []
    for item in history or ():
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "user").strip().lower()
        content = str(item.get("content") or "").strip()
        if role not in {"user", "assistant"} or not content:
            continue
        low = re.sub(r"\s+", " ", content.lower().replace("ё", "е"))
        if role == "assistant" and any(marker in low for marker in _HISTORY_POISON_MARKERS):
            if cleaned and cleaned[-1]["role"] == "user":
                cleaned.pop()
            continue
        cleaned.append({"role": role, "content": content})
    return cleaned[-max_items:]


def _normalize_agent_mode(raw: str | None) -> str:
    return "chat" if str(raw or "").strip().lower() == "chat" else "work"


def _normalize_perm_mode(raw: str | None) -> str:
    val = str(raw or "").strip().lower()
    return val if val in _VALID_PERM_MODES else "turbo"


def _perm_directive(perm_mode: str) -> str:
    if perm_mode == "review":
        return (
            "Режим разрешений: Request Review (Ревью) — операции чтения и поиск работают сразу, "
            "а для любой записи/правки файлов (`write`/`edit`) или изменяющих `bash`-команд передавай "
            "`sandbox_permissions=\"workspace-write\"` и краткое обоснование `justification` на русском для подтверждения в UI. "
            "При отказе пользователя — останови операцию и не пытайся её обойти."
        )
    if perm_mode == "default":
        return "Режим разрешений: Default — перед публикацией и любыми заметными изменениями явно запрашивай подтверждение преподавателя."
    if perm_mode == "auto":
        return "Режим разрешений: Auto — автономно готовь черновики, планы и презентации, публикация остаётся только за преподавателем."
    return "Режим разрешений: Turbo — максимально автономно готовь черновики, планы, презентации и проверку работ (публикация всё равно только после явного подтверждения)."


def _format_project_context_prompt(project_context: dict[str, Any] | None) -> str:
    """Формирует текстовый блок системного промпта из активного проекта и его файлов."""
    if not isinstance(project_context, dict) or not project_context.get("title"):
        return ""
    p_parts = [f"Активный проект: «{project_context['title']}»"]
    if project_context.get("courseTitle"):
        p_parts.append(f"Курс проекта: «{project_context['courseTitle']}»")
    if project_context.get("description"):
        p_parts.append(f"Описание проекта: {project_context['description']}")
    if project_context.get("instructions"):
        p_parts.append(f"Инструкции проекта: {project_context['instructions']}")
    rc = project_context.get("remoteConfig")
    if isinstance(rc, dict):
        gd = rc.get("gdrive")
        if isinstance(gd, dict) and (gd.get("id") or gd.get("url")):
            p_parts.append(
                f"Remote-источник Google Drive: {gd.get('name') or gd.get('id')} ({gd.get('url') or ''}). "
                "При необходимости можешь вызывать MCP-инструменты `gdrive_list_files` / `gdrive_read_file`."
            )
        gh = rc.get("github")
        if isinstance(gh, dict) and gh.get("repo"):
            p_parts.append(
                f"Remote-репозиторий GitHub: {gh['repo']} (ветка {gh.get('branch') or 'main'}). "
                "При необходимости можешь вызывать MCP-инструменты `github_list_files` / `github_read_file`."
            )
    p_files = project_context.get("filesContent")
    if isinstance(p_files, dict) and p_files:
        file_snips: list[str] = []
        used_chars = 0
        for fname, fbody in p_files.items():
            chunk = str(fbody or "")[:1200]
            if used_chars + len(chunk) > 3000:
                break
            used_chars += len(chunk)
            file_snips.append(f"--- {fname} ---\n{chunk}")
        if file_snips:
            p_parts.append("Файлы проекта:\n" + "\n".join(file_snips))
    return "\n".join(p_parts)


def _extract_deadline(text: str) -> str | None:
    m = re.search(r"(\d{2}\.\d{2}\.\d{4})(?:\s*(?:в|до)?\s*(\d{2}:\d{2}))?", text or "")
    if not m:
        return None
    date_part = m.group(1)
    time_part = m.group(2)
    return f"{date_part} {time_part}" if time_part else date_part


_REQ_META_PREFIX_RE = re.compile(
    r"^(?:формат\s+сдачи|шкала\s+оценивания|критерии\s+оценивания|дедлайн|срок\s+сдачи)\s*:",
    re.IGNORECASE,
)


def _format_requirements_reply(m: dict[str, Any], res: dict[str, Any], low: str) -> str:
    """Форматирует структурированный ответ о требованиях к заданию без дублирования строк."""
    is_deadline_only = any(k in low for k in ("дедлайн", "срок")) and not any(
        k in low for k in ("требу", "что нужно", "формат", "балл", "критер", "оцен", "сдела")
    )
    doc_title = (m.get("docTitle") or "Методические указания").strip()
    section = (m.get("section") or "Общий").strip()
    deadline = (m.get("deadline") or "").strip()

    if is_deadline_only:
        if not deadline or "deadline" in (res.get("missingFields") or []):
            return (
                f"Дедлайн в материалах «{doc_title}» (раздел «{section}») отсутствует. "
                "Его можно задать вручную перед публикацией."
            )
        return f"Срок сдачи по «{section}»: {deadline}."

    title = (m.get("title") or section or "Задание").strip()
    course_title = (m.get("courseTitle") or "").strip()
    header = f"**{title}** · курс «{course_title}»" if course_title else f"**{title}**"

    raw_items = [str(it).strip() for it in (m.get("items") or []) if str(it).strip()]
    if not raw_items and m.get("excerpt"):
        for line in str(m["excerpt"]).splitlines():
            clean = re.sub(r"^\d+[.)]\s*", "", line.strip())
            if not clean or re.match(r"^требования\s+к\s+", clean, re.IGNORECASE):
                continue
            raw_items.append(clean)

    task_items = [it for it in raw_items if not _REQ_META_PREFIX_RE.match(it)]
    lines = [header, ""]
    if len(task_items) == 1:
        lines.append(f"- **Что сделать:** {task_items[0]}")
    elif len(task_items) > 1:
        lines.append("- **Что сделать:**")
        lines.extend(f"  - {it}" for it in task_items[:4])

    fmt = (m.get("deliverableFormat") or "").strip()
    if fmt:
        lines.append(f"- **Формат сдачи:** {fmt}")

    rubric = [r for r in (m.get("rubric") or []) if isinstance(r, dict) and r.get("name")]
    rubric_summary = (m.get("rubricSummary") or "").strip()
    if rubric:
        total = sum(int(r.get("maxPoints") or 0) for r in rubric)
        parts = "; ".join(f"{r.get('maxPoints', 0)} б. — {r['name']}" for r in rubric)
        lines.append(f"- **Оценка:** {total} баллов ({parts})")
    elif rubric_summary:
        lines.append(f"- **Оценка:** {rubric_summary}")

    deadline_text = deadline if deadline else "не задан в методичке (выставляется при публикации)"
    lines.append(f"- **Срок сдачи:** {deadline_text}")
    lines.append("")
    lines.append(f"*Источник: {doc_title} — раздел «{section}».*")
    return "\n".join(lines)


def _format_session_memory_prompt(session_memory: dict[str, Any] | None) -> str:
    """Формирует единый блок памяти чата для _run_gigachat_loop и _run_dsh_harness_turn."""
    if not isinstance(session_memory, dict):
        return ""
    blocks: list[str] = []
    applied_mem = session_memory.get("appliedPractice")
    proposed_mem = session_memory.get("proposedPractice")
    if isinstance(applied_mem, dict) and applied_mem.get("courseId"):
        mem_lines = [
            "[Память текущего чата — последняя применённая практика/изменение в курсе]:",
            f"- course_id={applied_mem.get('courseId')} («{applied_mem.get('courseTitle') or ''}»)",
        ]
        if applied_mem.get("moduleId"):
            mem_lines.append(f"- module_id={applied_mem.get('moduleId')} («{applied_mem.get('moduleTitle') or ''}»)")
        if applied_mem.get("topicId"):
            mem_lines.append(f"- topic_id={applied_mem.get('topicId')} («{applied_mem.get('topicTitle') or ''}»)")
        if applied_mem.get("stepTitle"):
            mem_lines.append(f"- практика: «{applied_mem.get('stepTitle')}»")
        if applied_mem.get("groupName"):
            mem_lines.append(f"- group_name={applied_mem.get('groupName')}")
        mem_lines.append(
            "Если преподаватель ссылается на «эту практику», «эту тему» или «этот модуль» (например, просит сделать слайды), "
            "вызывай `export_presentation` с этим `course_id`, `topic`, `group_name` и подробным `slides_spec` (8–14 слайдов: "
            "титул, цели и план, теория с примерами кода/таблицами, практические задания, типовые ошибки, критерии и итоги), "
            "кроме случая, когда просят дословно выгрузить уже готовый многотемный модуль курса."
        )
        blocks.append("\n".join(mem_lines))
    elif isinstance(proposed_mem, dict) and (proposed_mem.get("courseId") or proposed_mem.get("draftContent")):
        dc_p = proposed_mem.get("draftContent") if isinstance(proposed_mem.get("draftContent"), dict) else {}
        p_mins = int(dc_p.get("totalPlanMinutes") or 0)
        p_cnt = int(dc_p.get("planTopicsCount") or 0)
        mem_lines = [
            "[Память текущего чата — подготовленная практика (ещё не добавлена в курс)]:",
            f"- course_id={proposed_mem.get('courseId') or ''} («{proposed_mem.get('courseTitle') or ''}»)",
        ]
        if proposed_mem.get("topic"):
            mem_lines.append(
                f"- тема: «{proposed_mem['topic']}»" + (f" ({p_cnt} тем, {p_mins} мин)" if p_cnt or p_mins else "")
            )
        if proposed_mem.get("groupName"):
            mem_lines.append(f"- group_name={proposed_mem['groupName']}")
        mem_lines.append(
            "Если преподаватель просит сделать слайды к этой практике — вызови `export_presentation` с этим `course_id`, `topic`, `group_name` "
            "и подробным `slides_spec` (8–14 слайдов: теория, примеры, задания, критерии, итоги). "
            "Если просит опубликовать задание — вызови `prepare_publish_assignment`."
        )
        blocks.append("\n".join(mem_lines))

    pending_pub = session_memory.get("pendingPublishOffer")
    if isinstance(pending_pub, dict):
        blocks.append(
            "[Незавершённое предложение публикации]: в прошлом ответе пользователю предлагалось создать новое задание "
            f"(группа={pending_pub.get('groupName') or 'не указана'}, курс «{pending_pub.get('courseTitle') or ''}»). "
            "Если преподаватель отвечает утвердительно («да», «давай», «создай»), сразу вызови `prepare_assignment_proposal` для этой группы."
        )
    pending_clar = session_memory.get("pendingClarification")
    if isinstance(pending_clar, dict) and pending_clar.get("courseChoices"):
        choices_str = ", ".join(
            f"«{c.get('courseTitle') or c.get('courseId')}»"
            for c in pending_clar["courseChoices"]
            if isinstance(c, dict)
        )
        blocks.append(
            f"[Ожидание уточнения курса]: в предыдущем сообщении ассистент просил выбрать курс ({choices_str}) "
            f"для вопроса «{pending_clar.get('origQuery') or ''}». "
            "Если пользователь называет один из курсов, сразу вызови `search_course` с указанным `course` и исходным `query`."
        )
    return "\n\n".join(blocks)


def _resolve_pending_clarification(
    message: str,
    session_memory: dict[str, Any] | None,
) -> tuple[str | None, str | None]:
    """Если прошлый ход требовал уточнения курса и пользователь ввёл его текстом, возвращает (courseTitle, origQuery)."""
    if not isinstance(session_memory, dict):
        return None, None
    pc = session_memory.get("pendingClarification")
    if not isinstance(pc, dict):
        return None, None
    choices = [c for c in (pc.get("courseChoices") or []) if isinstance(c, dict) and (c.get("courseTitle") or c.get("courseId"))]
    if not choices:
        return None, None
    clean = re.sub(r"\s+", " ", str(message or "").strip())
    if not clean or len(clean) > 80:
        return None, None
    low = clean.lower().replace("ё", "е")
    if any(k in low for k in ("распис", "слайд", "pptx", "опублик", "домашн", "провер", "что у меня")):
        return None, None
    orig_q = str(pc.get("origQuery") or "").strip() or None
    for idx, ch in enumerate(choices):
        cid = str(ch.get("courseId") or "").strip().lower()
        ctitle = str(ch.get("courseTitle") or "").strip()
        ctitle_low = ctitle.lower().replace("ё", "е")
        if not ctitle:
            continue
        if (cid and low == cid) or (ctitle_low and (ctitle_low in low or (len(low) >= 5 and low in ctitle_low))):
            return ctitle, orig_q
        if (idx == 0 and low in {"1", "первый", "первое", "первый вариант"}) or (
            idx == 1 and low in {"2", "второй", "второе", "второй вариант"}
        ):
            return ctitle, orig_q
    return None, None


def _detect_course_hint(tools: TeacherAgentTools, owner_id: str, text: str, selected_course: str | None) -> str | None:
    if selected_course:
        resolved = tools._resolve_course(owner_id, selected_course)
        if resolved:
            return resolved["id"]
    low = (text or "").lower()
    owned = tools.store.list_courses(owner_id=owner_id)
    owned_ids = {c["id"] for c in owned}
    for c in owned:
        if c["title"].lower() in low or c["code"].lower() in low or any(g.lower() in low for g in c.get("groups", [])):
            return c["id"]
    if "da" in owned_ids and (
        "анализ данных" in low
        or "пи-22" in low
        or bool(re.search(r"тем[аеуы]\s*4\b", low))
        or selected_course == "da"
    ):
        return "da"
    if "db" in owned_ids and (
        "базы данных" in low
        or "ис-21" in low
        or bool(re.search(r"практик[аеуы]\s*[45]\b", low))
        or selected_course == "db"
    ):
        return "db"
    return None


def _detect_group_hint(tools: TeacherAgentTools, owner_id: str, text: str, course_id: str | None) -> str:
    low = (text or "").lower()
    for grp in ("ИС-21", "ПИ-22"):
        if grp.lower() in low:
            return grp
    if course_id:
        c = tools.store.get_course(course_id)
        if c and c.get("groups"):
            return str(c["groups"][0])
    for c in tools.store.list_courses(owner_id=owner_id):
        if c.get("groups"):
            return str(c["groups"][0])
    return "ИС-21"


_GROUNDING_MARKERS = (
    "распис",
    "сегодн",
    "завтра",
    "недел",
    "недл",
    "месяц",
    "месц",
    "пар",
    "нагрузк",
    "провести",
    "join",
    "сдава",
    "требует",
    "требован",
    "материал",
    "практик",
    "тема",
    "дедлайн",
    "срок",
    "план",
    "задан",
    "задач",
    "накида",
    "слайд",
    "pptx",
    "презентац",
    "провер",
    "работ",
    "sql",
    "объявлен",
    "опублик",
    "публик",
)


def _is_affirmative_create_reply(message: str) -> bool:
    low = re.sub(r"\s+", " ", (message or "").strip().lower().replace("ё", "е"))
    if not low or len(low) > 90:
        return False
    if any(k in low for k in ("распис", "слайд", "pptx", "презентац", "опублик")):
        return False
    return bool(re.match(r"^(?:да\b|давай\b|конечно\b|ок\b|хорошо\b|ага\b|созда\w*|сдела\w*|подготов\w*)", low))


def _extract_assistant_reply_text(msg: dict[str, Any] | None) -> str:
    """Извлекает текст ответа ассистента из OpenAI-compatible сообщения (строка или список text-блоков)."""
    if not isinstance(msg, dict):
        return ""
    raw = msg.get("content")
    if isinstance(raw, str):
        return raw.strip()
    if isinstance(raw, list):
        parts: list[str] = []
        for item in raw:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("text") is not None:
                parts.append(str(item.get("text")))
        return "".join(parts).strip()
    return str(raw or "").strip()


def _needs_auto_grounding(
    message: str,
    attachment_text: str | None,
    artifacts: dict[str, Any],
    *,
    active_draft_id: str | None = None,
    agent_mode: str = "work",
    session_memory: dict[str, Any] | None = None,
    route: RouteDecision | None = None,
    has_images: bool = False,
    attachment_filename: str | None = None,
) -> bool:
    low = (message or "").lower()
    is_hw_att = bool(
        attachment_text
        and is_homework_review_attachment(message, attachment_text, attachment_filename)
    )
    has_general_doc = bool(attachment_text and not is_hw_att)
    pending_pub = session_memory.get("pendingPublishOffer") if isinstance(session_memory, dict) else None
    if isinstance(pending_pub, dict) and _is_affirmative_create_reply(message) and artifacts.get("courseProposal") is None:
        return True
    if has_images and not (route is not None and route.engine == "explicit_command"):
        return False
    gen_files = [f for f in (artifacts.get("generatedFiles") or []) if isinstance(f, dict)]
    has_pdf_artifact = bool(artifacts.get("pdfDocument")) or any(
        str(f.get("ext") or "").strip().lower() == "pdf" for f in gen_files
    )
    has_pptx_artifact = bool(artifacts.get("presentation")) or any(
        str(f.get("ext") or "").strip().lower() == "pptx" for f in gen_files
    )
    is_ws_file_req = _is_workspace_file_request(message)
    if gen_files and not (_is_pdf_export_query(message) and not has_pdf_artifact):
        return False
    called_tools = set(artifacts.get("toolsCalled") or [])
    if route is not None and route.intent in {"web_search", "chart_render"}:
        return False
    if has_general_doc and route is not None and route.intent == "smalltalk" and not _is_pdf_export_query(message):
        return False
    sched_tool_called = bool(called_tools & {"get_schedule", "show_schedule_card"})
    forbid_sched_ui = _forbids_schedule_card(message)
    if route is not None and route.zone == "high":
        if route.intent == "smalltalk" and not is_hw_att and not _is_pdf_export_query(message):
            return False
        if route.intent == "schedule":
            if forbid_sched_ui or getattr(route, "tool", None) == "get_schedule":
                if not sched_tool_called:
                    return True
            elif artifacts.get("scheduleCard") is None:
                return True
        if route.intent == "search_course" and not artifacts.get("toolsCalled") and not is_ws_file_req:
            return True
        if route.intent == "announcement" and artifacts.get("announcementProposal") is None:
            return True
        if route.intent == "slides_pptx" and not has_pptx_artifact and not artifacts.get("readOnlyBlocked"):
            return True
        if route.intent == "publish_assignment" and artifacts.get("publishProposal") is None and artifacts.get("preview") is None:
            return not bool(artifacts.get("readOnlyBlocked"))
        if route.intent == "create_assignment" and artifacts.get("courseProposal") is None and artifacts.get("draft") is None and not artifacts.get("hasConflict"):
            return not bool(artifacts.get("readOnlyBlocked"))
        if route.intent == "review_submission" and artifacts.get("draft") is None and not artifacts.get("readOnlyBlocked"):
            return True
    sel_tool = select_mcp_tool_for_query(message, agent_mode=agent_mode, has_files=is_hw_att).get("tool")
    if sel_tool == "get_schedule":
        if not sched_tool_called:
            return True
    elif sel_tool == "show_schedule_card" and artifacts.get("scheduleCard") is None:
        return True
    if agent_mode == "chat":
        read_markers = (
            "распис", "сегодн", "завтра", "недел", "недл", "месяц", "месц", "пар", "нагрузк", "провести",
            "мои дела", "дела покаж", "по делам", "моих дел", "мои план", "по планам", "повестк",
            "join", "сдава", "требует", "требован", "материал", "практик",
            "тема", "дедлайн", "срок", "задан", "задач", "накида",
        )
        if is_publish_assignment_query(message, active_draft_id=active_draft_id) and artifacts.get("publishProposal") is None:
            return True
        if is_announcement_query(message) and artifacts.get("announcementProposal") is None:
            return True
        if not artifacts.get("toolsCalled") and not is_ws_file_req and any(m in low for m in read_markers):
            return True
        if any(k in low for k in ("слайд", "pptx", "презентац")) and not has_pptx_artifact and not artifacts.get("readOnlyBlocked"):
            return True
        if _is_pdf_export_query(message) and not has_pdf_artifact:
            return True
        if is_hw_att or any(k in low for k in ("план и задание", "подготовь и опубликуй", "план занятия", "опубликуй", "задай срок")):
            if is_hw_att:
                return artifacts.get("reviewCard") is None and artifacts.get("draft") is None
            if is_publish_assignment_query(message, active_draft_id=active_draft_id):
                return artifacts.get("publishProposal") is None and artifacts.get("preview") is None
            return not bool(artifacts.get("readOnlyBlocked"))
        return False
    if is_publish_assignment_query(message, active_draft_id=active_draft_id) and artifacts.get("publishProposal") is None and artifacts.get("preview") is None:
        return True
    if is_announcement_query(message) and artifacts.get("announcementProposal") is None:
        return True
    if not artifacts.get("toolsCalled"):
        if is_hw_att or (not is_ws_file_req and any(m in low for m in _GROUNDING_MARKERS)):
            return True
    if is_hw_att and artifacts.get("draft") is None:
        return True
    if any(k in low for k in ("слайд", "pptx", "презентац")) and not has_pptx_artifact:
        return True
    if _is_pdf_export_query(message) and not has_pdf_artifact:
        return True
    if (
        any(k in low for k in ("подготовь практику", "план и задание", "подготовь и опубликуй", "план занятия"))
        and artifacts.get("draft") is None
        and artifacts.get("courseProposal") is None
        and not artifacts.get("hasConflict")
    ):
        return True
    if (
        any(k in low for k in ("задай срок", "установи срок", "опубликуй", "публик"))
        and active_draft_id
        and artifacts.get("preview") is None
        and artifacts.get("draft") is None
    ):
        return True
    return False


def _apply_temporal_args_to_schedule(
    message: str,
    parsed_args: dict[str, Any],
    stand_date: date,
) -> dict[str, Any]:
    """Обогащает аргументы get_schedule произвольными датами/диапазонами и честным горизонтом."""
    out = dict(parsed_args or {})
    spans = resolve_temporal_expressions(message, stand_date)
    if len(spans) > 1:
        out["period"] = "custom"
        out["ranges"] = [sp.to_tool_dict() for sp in spans]
        out["range_label"] = "Выбранные даты"
        out.pop("date_iso", None)
        out.pop("date_from", None)
        out.pop("date_to", None)
        out.pop("out_of_range", None)
        return out
    if len(spans) == 1:
        sp = spans[0]
        if sp.period in ("today", "tomorrow", "week", "two_weeks", "month", "next_month", "next"):
            out["period"] = sp.period
            out.pop("date_iso", None)
            out.pop("date_from", None)
            out.pop("date_to", None)
            out.pop("ranges", None)
            if sp.range_label:
                out["range_label"] = sp.range_label
            if sp.empty_message:
                out["empty_message"] = sp.empty_message
        else:
            out["period"] = "custom"
            out["range_label"] = sp.range_label or sp.label
            out["horizon"] = sp.horizon
            out["empty_message"] = sp.empty_message
            out["allow_weekly_mirror"] = bool(sp.allow_weekly_mirror)
            out["out_of_range"] = bool(sp.out_of_range)
            if sp.date_from:
                out["date_from"] = sp.date_from
            if sp.date_to:
                out["date_to"] = sp.date_to
            out.pop("date_iso", None)
            out.pop("ranges", None)
        return out

    has_explicit_date = bool(
        out.get("date_iso")
        or out.get("date_from")
        or out.get("date_to")
        or out.get("ranges")
        or re.search(r"\b\d{4}-\d{2}-\d{2}\b", message or "")
    )
    cur_per = str(out.get("period") or "").strip().lower()
    if not has_explicit_date:
        inferred_per = _infer_schedule_period(message)
        if (cur_per in ("", "today", "week") and inferred_per == "two_weeks") or (
            inferred_per in ("month", "next_month") and cur_per != inferred_per
        ):
            out["period"] = inferred_per
    return out


_UPSTREAM_SECRET_RE = re.compile(
    r"(?:Bearer\s+\S+|\b(?:sk|rk|tvly|gsk|pk|key)[-_][A-Za-z0-9._-]{8,}\b|\bAIza[0-9A-Za-z_-]{16,}\b)",
    re.IGNORECASE,
)
_GENERIC_429_DETAILS = frozenset(
    {
        "rate limit",
        "rate_limit",
        "rate limit exceeded",
        "too many requests",
        "429",
        "429 rate_limit",
        "429 too many requests",
    }
)
_QUOTA_429_MARKERS = (
    "недостаточно токенов",
    "insufficient_quota",
    "insufficient quota",
    "exceeded your current quota",
    "quota exceeded",
    "not enough tokens",
    "token quota",
    "insufficient balance",
    "out of credits",
    "квота",
    "баланс",
)


def _extract_upstream_error_detail(raw: Any, *, max_len: int = 180) -> str:
    """Извлекает короткое безопасное описание ошибки от upstream-шлюза без секретов и HTML."""
    raw_txt = ""
    if isinstance(raw, httpx.Response):
        try:
            raw_txt = str(raw.text or "")
        except Exception:
            raw_txt = ""
    elif isinstance(raw, (bytes, bytearray)):
        raw_txt = bytes(raw).decode("utf-8", errors="replace")
    elif raw is not None:
        raw_txt = str(raw)

    raw_txt = raw_txt.strip()
    if not raw_txt:
        return ""

    candidate = ""
    if raw_txt.startswith("{"):
        try:
            obj = json.loads(raw_txt)
        except Exception:
            obj = None
        if isinstance(obj, dict):
            err_val = obj.get("error")
            if isinstance(err_val, str):
                candidate = err_val
            elif isinstance(err_val, dict):
                candidate = str(err_val.get("message") or err_val.get("detail") or err_val.get("error") or "")
            if not candidate:
                det_val = obj.get("detail")
                if isinstance(det_val, str):
                    candidate = det_val
                elif isinstance(det_val, dict):
                    candidate = str(det_val.get("message") or det_val.get("error") or "")
            if not candidate:
                msg_val = obj.get("message")
                if isinstance(msg_val, str):
                    candidate = msg_val
    else:
        low_raw = raw_txt.lower()
        if not low_raw.startswith(("<!doctype", "<html", "<head", "<body")):
            candidate = raw_txt

    candidate = re.sub(r"\s+", " ", candidate or "").strip()
    if not candidate:
        return ""
    candidate = _UPSTREAM_SECRET_RE.sub("[redacted]", candidate)
    candidate = candidate.rstrip(" .")
    if len(candidate) > max_len:
        candidate = candidate[: max(1, max_len - 1)].rstrip() + "…"
    return candidate


def _format_rate_limit_error(gateway_label: str, raw: Any, *, suffix: str = "") -> str:
    """Формирует понятное сообщение об ошибке HTTP 429 с точной причиной шлюза."""
    detail = _extract_upstream_error_detail(raw)
    low = detail.lower()
    if not detail or low in _GENERIC_429_DETAILS:
        base = f"Превышен лимит запросов или квоты токенов {gateway_label} (429)."
    elif any(m in low for m in _QUOTA_429_MARKERS):
        if re.search(r"[А-Яа-яЁё]", detail):
            base = f"Шлюз {gateway_label} (429): {detail}."
        else:
            base = f"Недостаточно токенов на шлюзе {gateway_label} (429): {detail}."
    else:
        base = f"Превышен лимит запросов {gateway_label} (429): {detail}."
    return f"{base} {suffix}".strip() if suffix else base



