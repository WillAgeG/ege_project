"""Генератор редактируемых презентаций PowerPoint (.pptx) по материалам курса и плану занятия."""

from __future__ import annotations

import base64
import io
import math
from pathlib import Path
import re
from typing import Any
import uuid

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

try:
    from PIL import Image as _PILImage
except Exception:  # pragma: no cover
    _PILImage = None  # type: ignore[assignment]

from ..html_sanitize import strip_html_to_text
from .store import TeacherAgentStore

_NAVY = RGBColor(0x0B, 0x25, 0x45)
_BLUE = RGBColor(0x00, 0x70, 0xFF)
_INK = RGBColor(0x14, 0x15, 0x17)
_MUTED = RGBColor(0x52, 0x5B, 0x6C)
_SOFT_BG = RGBColor(0xF4, 0xF7, 0xFB)
_WHITE = RGBColor(0xFF, 0xFF, 0xFF)
_CODE_BG = RGBColor(0x11, 0x18, 0x27)
_CODE_FG = RGBColor(0xE5, 0xED, 0xFF)
_CODE_TAG_FG = RGBColor(0x93, 0xC5, 0xFD)
_WARN_BG = RGBColor(0xFF, 0xF7, 0xED)
_WARN_ACCENT = RGBColor(0xD9, 0x77, 0x06)
_BORDER = RGBColor(0xCB, 0xD5, 0xE1)
_TBL_STRIPE = RGBColor(0xF8, 0xFA, 0xFC)

_TONE_PALETTES: dict[str, tuple[RGBColor, RGBColor, RGBColor]] = {
    "blue": (RGBColor(0x00, 0x70, 0xFF), RGBColor(0xF4, 0xF7, 0xFB), RGBColor(0xDB, 0xEA, 0xFE)),
    "emerald": (RGBColor(0x05, 0x96, 0x69), RGBColor(0xEC, 0xFD, 0xF5), RGBColor(0xD1, 0xFA, 0xE5)),
    "amber": (RGBColor(0xD9, 0x77, 0x06), RGBColor(0xFF, 0xFB, 0xEB), RGBColor(0xFE, 0xF3, 0xC7)),
    "violet": (RGBColor(0x7C, 0x3A, 0xED), RGBColor(0xF5, 0xF3, 0xFF), RGBColor(0xED, 0xE9, 0xFE)),
    "rose": (RGBColor(0xE1, 0x1D, 0x48), RGBColor(0xFF, 0xF1, 0xF2), RGBColor(0xFF, 0xE4, 0xE6)),
    "slate": (RGBColor(0x33, 0x41, 0x55), RGBColor(0xF8, 0xFA, 0xFC), RGBColor(0xE2, 0xE8, 0xF0)),
}

_RU_TO_LAT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "h", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}

_STEP_KIND_LABELS = {
    "theory": "Теория",
    "practice": "Мини-практика",
    "test": "Тест",
    "code": "Задача с кодом",
    "homework": "Задание / ДЗ",
}

_MEDIA_IMG_RE = re.compile(r"!\[[^\]]*\]\(/api/teacher-agent/media/(img-[a-zA-Z0-9_-]+\.(?:png|jpe?g|gif))(?:\s+[^)]*)?\)")
_ANY_IMG_RE = re.compile(r"!\[[^\]]*\]\([^)]+\)")
_FILE_LINK_RE = re.compile(r"\[file:([^|\]]+)(?:\|[^\]]+)?\]\([^)]+\)")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_FENCED_CODE_RE = re.compile(r"```([a-zA-Z0-9_-]*)\n([\s\S]*?)```")
_MOD_PREFIX_RE = re.compile(r"^(?:Модуль|Module)\s*\d+\s*(?:[·:\-—]\s*)?", re.IGNORECASE)
_MD_TABLE_SEP_RE = re.compile(r"^\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|?$")

_SLIDE_W_IN = 13.333
_MARGIN_X_IN = 0.75
_FULL_W_IN = 11.83
_SIDE_IMG_W_IN = 4.15
_SIDE_TEXT_W_IN = 7.35
_CONTENT_BOTTOM_IN = 6.72
_FOOTER_RULE_Y_IN = 6.84
_FOOTER_TEXT_Y_IN = 6.92


def _add_header_band(slide: Any, kicker: str, title: str) -> None:
    top_bar = slide.shapes.add_shape(1, Inches(0), Inches(0), Inches(13.333), Inches(0.14))
    top_bar.fill.solid()
    top_bar.fill.fore_color.rgb = _BLUE
    top_bar.line.fill.background()

    kicker_box = slide.shapes.add_textbox(Inches(0.75), Inches(0.32), Inches(11.8), Inches(0.35))
    ktf = kicker_box.text_frame
    ktf.word_wrap = True
    kp = ktf.paragraphs[0]
    kp.text = kicker
    kp.font.size = Pt(12)
    kp.font.bold = True
    kp.font.color.rgb = _BLUE

    title_box = slide.shapes.add_textbox(Inches(0.75), Inches(0.68), Inches(11.8), Inches(0.72))
    ttf = title_box.text_frame
    ttf.word_wrap = True
    tp = ttf.paragraphs[0]
    tp.text = title
    tp.font.size = Pt(28)
    tp.font.bold = True
    tp.font.color.rgb = _NAVY


def _add_footer(slide: Any, text: str) -> None:
    box = slide.shapes.add_textbox(Inches(0.75), Inches(6.92), Inches(11.8), Inches(0.4))
    tf = box.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = text
    p.font.size = Pt(11)
    p.font.color.rgb = _MUTED


def _add_bullets(slide: Any, lines: list[str], *, top_in: float = 1.65, font_size: int = 18, mono: bool = False) -> None:
    box = slide.shapes.add_textbox(Inches(0.75), Inches(top_in), Inches(11.8), Inches(5.0))
    tf = box.text_frame
    tf.word_wrap = True
    clean = [str(x).strip() for x in lines if str(x).strip()] or ["Материал не указан"]
    for idx, line in enumerate(clean):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.text = line
        p.space_after = Pt(10)
        p.font.size = Pt(font_size)
        if mono:
            p.font.name = "Consolas"
        p.font.color.rgb = _INK


def _default_slides_from_context(
    *,
    course: dict[str, Any],
    group_name: str,
    topic: str,
    lesson: dict[str, Any] | None,
    materials: list[dict[str, Any]],
    draft: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    primary_mat = materials[0] if materials else None
    source_label = (
        f"{primary_mat['docTitle']} — {primary_mat['section']}"
        if primary_mat
        else f"Курс «{course['title']}»"
    )

    date_room = ""
    if lesson:
        date_room = f"{lesson['dateIso']} · {lesson['startTime']}–{lesson['endTime']} ({lesson['durationMin']} мин) · {lesson['room']}"

    # Слайд 1: Титульный
    slide1 = {
        "kicker": f"{course['title']} · Группа {group_name}",
        "title": f"{topic}: практическое занятие",
        "bullets": [
            f"Дисциплина: {course['title']} ({course['code']})",
            f"Учебная группа: {group_name}",
            *( [f"Расписание: {date_room}"] if date_room else [] ),
            f"Базовый источник: {source_label}",
        ],
        "footer": f"Источники: {source_label}",
    }

    # Слайд 2: Цели и план занятия
    plan_items = (draft or {}).get("plan") or []
    plan_total = sum(int(step.get("minutes") or 0) for step in plan_items) if plan_items else 0
    if plan_total <= 0:
        plan_total = int((lesson or {}).get("durationMin") or 90)
    if plan_items:
        plan_lines = [
            f"• {step.get('stage', 'Этап')} — {step.get('minutes', 0)} мин: {step.get('activity', '')}"
            for step in plan_items
        ]
    else:
        plan_lines = [
            "• Введение и актуализация схемы таблиц — 15 мин",
            "• Разбор теории и живые примеры SQL-запросов — 25 мин",
            "• Практическая работа студентов на стенде — 40 мин",
            "• Разбор типовых ошибок и постановка ДЗ — 10 мин",
        ]
    slide2 = {
        "kicker": f"Цели и структура пары ({plan_total} минут)",
        "title": f"Цели занятия и план по теме «{topic}»",
        "bullets": [
            f"Цель: научиться применять {topic} для объединения таблиц и анализа несовпадений.",
            "План занятия:",
            *plan_lines,
        ],
        "footer": f"Источник плана: {source_label}",
    }

    # Слайд 3: Объяснение темы с примером
    is_join = "join" in topic.lower()
    example_lines = (
        [
            "Ключевая разница INNER JOIN и LEFT JOIN:",
            "• INNER JOIN оставляет только строки с совпадением ключа в обеих таблицах.",
            "• LEFT JOIN сохраняет все строки левой таблицы (при отсутствии пары справа — NULL).",
            "Пример SQL:",
            "SELECT s.name, e.course_id FROM students s",
            "LEFT JOIN enrollments e ON e.student_id = s.id;",
        ]
        if is_join
        else [
            f"Ключевые понятия темы «{topic}»:",
            "• Проверьте условия группировки и выборки до агрегации (WHERE vs HAVING).",
            "Пример SQL:",
            "SELECT group_name, COUNT(*) FROM students GROUP BY group_name HAVING COUNT(*) >= 5;",
        ]
    )
    slide3 = {
        "kicker": "Теория и пример",
        "title": f"Разбор темы «{topic}» на практике",
        "bullets": example_lines,
        "footer": f"Источник теории: {source_label}",
        "mono": False,
    }

    # Слайд 4: Практическое задание и шкала оценивания
    rubric = (draft or {}).get("criteria") or (primary_mat or {}).get("rubric") or []
    scale_parts = [f"{int(c.get('maxPoints', 0))} ({c.get('name', 'Критерий')})" for c in rubric]
    scale_text = " + ".join(str(int(c.get("maxPoints", 0))) for c in rubric) if rubric else "по критериям курса"
    deliverable = (primary_mat or {}).get("deliverableFormat") or "согласно методическим указаниям"
    deadline_text = (draft or {}).get("deadline") or (primary_mat or {}).get("deadline") or "не задан в методичке (уточняется преподавателем)"
    slide4 = {
        "kicker": f"Практическое задание · {primary_mat['section'] if primary_mat else topic}",
        "title": "Задание для группы и критерии проверки",
        "bullets": [
            f"Формат сдачи: {deliverable}.",
            f"Шкала оценивания ({scale_text}): " + ("; ".join(scale_parts) if scale_parts else "уточняется в курсе."),
            f"Срок сдачи: {deadline_text}.",
            *( [f"Черновик задания: {(draft or {}).get('title', '')}"] if draft else [] ),
        ],
        "footer": f"Критерии и требования: {source_label}",
    }

    # Слайд 5: Источники и методические заметки
    source_lines = [
        f"• {m['docTitle']} ({m['section']}) — {m['title']}"
        for m in materials
    ] or [f"• {source_label}"]
    proposals = (draft or {}).get("proposals") or [
        "Предложение преподавателю: задать конкретный срок сдачи перед публикацией задания."
    ]
    slide5 = {
        "kicker": "Трассировка источников",
        "title": "Использованные материалы курса и предложения",
        "bullets": [
            "Подтверждённые источники курса:",
            *source_lines,
            "Предложения для преподавателя:",
            *[f"• {p}" for p in proposals],
        ],
        "footer": f"Сгенерировано с редактируемым текстом · Источники: {', '.join(m['section'] for m in materials) or source_label}",
    }

    return [slide1, slide2, slide3, slide4, slide5]


def _build_rich_slides_from_spec(
    slides_spec: list[dict[str, Any]],
    *,
    course: dict[str, Any],
    group_name: str,
    topic: str,
    materials: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Превращает LLM-спецификацию `slides_spec` в богатые спецификации слайдов с авто-пагинацией."""
    course_title = str(course.get("title") or topic or "Презентация").strip() or "Презентация"
    primary_mat = materials[0] if materials else None
    default_footer = (
        f"{course_title} · {primary_mat['docTitle']} ({primary_mat['section']})"
        if primary_mat
        else (f"{course_title} · {group_name}" if group_name else course_title)
    )
    default_kicker = f"{course_title} · {group_name}" if group_name else course_title
    valid_layouts = {"cover", "agenda", "divider", "content", "summary"}

    clean_items = [s for s in slides_spec if isinstance(s, dict)][:30]
    rendered: list[dict[str, Any]] = []

    for idx, raw in enumerate(clean_items):
        raw_layout = str(raw.get("layout") or "").strip().lower()
        layout = raw_layout if raw_layout in valid_layouts else ("cover" if idx == 0 else "content")
        kicker = _strip_md_inline(str(raw.get("kicker") or default_kicker)).strip() or default_kicker
        title = _strip_md_inline(str(raw.get("title") or topic or f"Слайд {idx + 1}")).strip() or f"Слайд {idx + 1}"
        footer = _strip_md_inline(str(raw.get("footer") or default_footer)).strip() or default_footer
        notes = str(raw.get("notes") or "").strip()
        badge = _strip_md_inline(str(raw.get("badge") or ("ПРАКТИКА" if layout == "cover" else f"РАЗДЕЛ {idx:02d}"))).strip()

        raw_bullets = [
            _strip_md_inline(str(b)).strip()
            for b in (raw.get("bullets") or [])
            if _strip_md_inline(str(b)).strip()
        ]
        raw_md = str(raw.get("content_md") or raw.get("contentMd") or "").strip()

        if layout in {"cover", "divider"}:
            cover_bullets = list(raw_bullets)
            if not cover_bullets and raw_md:
                for ln in raw_md.splitlines():
                    cleaned = _strip_md_inline(re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", ln)).strip()
                    if cleaned:
                        cover_bullets.append(cleaned)
                        if len(cover_bullets) >= 6:
                            break
            rendered.append({
                "layout": layout,
                "badge": badge,
                "kicker": kicker,
                "title": title,
                "bullets": cover_bullets,
                "footer": footer,
                "notes": notes,
            })
            continue

        flow_blocks: list[dict[str, Any]] = []
        if raw_md:
            parsed = _parse_markdown_for_slide(raw_md, media_dir=None)
            flow_blocks.extend(parsed["blocks"])

        existing_texts = {
            str(b.get("text") or "").strip().lstrip("•-– ").strip().lower()
            for b in flow_blocks
            if _is_text_block(b)
        }
        bullet_blks: list[dict[str, Any]] = []
        for b in raw_bullets:
            norm_b = b.lstrip("•-– ").strip()
            if not norm_b or norm_b.lower() in existing_texts:
                continue
            existing_texts.add(norm_b.lower())
            prefixed = b if re.match(r"^(?:[•\-–]|\d+[.)])\s", b) else f"• {norm_b}"
            bullet_blks.append({"type": "bullet", "text": prefixed})
        if bullet_blks:
            first_non_text = next((i for i, b in enumerate(flow_blocks) if not _is_text_block(b)), len(flow_blocks))
            flow_blocks[first_non_text:first_non_text] = bullet_blks

        raw_table = raw.get("table")
        if isinstance(raw_table, dict) and isinstance(raw_table.get("headers"), list) and raw_table["headers"]:
            tbl_headers = [_strip_md_inline(str(h)) for h in raw_table["headers"]]
            tbl_rows = [
                [_strip_md_inline(str(c)) for c in (r or [])]
                for r in (raw_table.get("rows") or [])
                if isinstance(r, list)
            ]
            flow_blocks.append({"type": "table", "headers": tbl_headers, "rows": tbl_rows})

        raw_code = str(raw.get("code") or "").strip()
        if raw_code:
            code_lang = str(raw.get("code_lang") or raw.get("codeLang") or "").strip()
            flow_blocks.append({"type": "code", "lang": code_lang, "code": raw_code})

        raw_callout = raw.get("callout")
        if isinstance(raw_callout, dict):
            ctitle = _strip_md_inline(str(raw_callout.get("title") or "Важно")).strip() or "Важно"
            ctext = _strip_md_inline(str(raw_callout.get("text") or "")).strip()
            ctone = str(raw_callout.get("tone") or "accent").strip().lower()
            if ctone not in {"accent", "amber", "emerald"}:
                ctone = "accent"
            if ctext or ctitle:
                flow_blocks.append({"type": "callout", "title": ctitle, "text": ctext, "tone": ctone})

        if not flow_blocks:
            flow_blocks = [{"type": "p", "text": title}]

        title_lines_est = _estimate_wrapped_lines(f"{title} (1/3)", _FULL_W_IN, 24.0)
        max_h = 4.90 if title_lines_est <= 1 else 4.65
        packed = _pack_flow_blocks(flow_blocks, max_body_h=max_h)
        for p_idx, page in enumerate(packed):
            suffix = f" ({p_idx + 1}/{len(packed)})" if len(packed) > 1 else ""
            summary_bullets = [
                str(b.get("text") or "").strip()
                for b in (page.get("flowBlocks") or [])
                if _is_text_block(b) and str(b.get("text") or "").strip()
            ]
            rendered.append({
                "layout": layout,
                "kicker": kicker,
                "title": f"{title}{suffix}",
                "flowBlocks": page["flowBlocks"],
                "sideImage": page.get("sideImage"),
                "bullets": summary_bullets[:8],
                "footer": footer,
                "notes": notes if p_idx == 0 else "",
            })

    return rendered


def build_presentation_pptx(
    *,
    store: TeacherAgentStore,
    presentations_dir: Path,
    course: dict[str, Any],
    group_name: str,
    topic: str,
    lesson: dict[str, Any] | None = None,
    materials: list[dict[str, Any]] = (),
    draft: dict[str, Any] | None = None,
    slides_spec: list[dict[str, Any]] | None = None,
    tone: str | None = None,
    artifact_storage: Any = None,
    retention_days: int = 30,
) -> dict[str, Any]:
    """Собирает редактируемый PPTX-файл, сохраняет на диск и регистрирует в БД."""
    pres_dir = Path(presentations_dir)
    pres_dir.mkdir(parents=True, exist_ok=True)
    pres_id = f"pptx-{uuid.uuid4().hex[:8]}"
    filename = f"{course['id']}_{pres_id}.pptx"
    file_path = pres_dir / filename

    mat_list = [m for m in materials if not m.get("isInjectionDoc")]
    sources = [
        {
            "docId": m["docId"],
            "docTitle": m["docTitle"],
            "section": m["section"],
            "title": m["title"],
        }
        for m in mat_list
    ]

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    has_rich_spec = bool(slides_spec and isinstance(slides_spec, list) and any(isinstance(s, dict) for s in slides_spec))
    if has_rich_spec:
        eff_tone = str(tone or course.get("tone") or "blue").strip().lower()
        accent, soft_bg, badge_bg = _TONE_PALETTES.get(eff_tone, _TONE_PALETTES["blue"])
        rich_specs = _build_rich_slides_from_spec(
            slides_spec or [],
            course=course,
            group_name=group_name,
            topic=topic,
            materials=mat_list,
        )
        total_slides = len(rich_specs)
        for si, rspec in enumerate(rich_specs):
            _render_course_slide(
                prs,
                rspec,
                slide_idx=si,
                total_slides=total_slides,
                accent=accent,
                soft_bg=soft_bg,
                badge_bg=badge_bg,
            )
        slides_data = [
            {
                "layout": str(s.get("layout") or "content"),
                "kicker": str(s.get("kicker") or ""),
                "title": str(s.get("title") or topic),
                "bullets": [str(b) for b in (s.get("bullets") or [])],
                "footer": str(s.get("footer") or ""),
            }
            for s in rich_specs
        ]
    else:
        slides_data = _default_slides_from_context(
            course=course,
            group_name=group_name,
            topic=topic,
            lesson=lesson,
            materials=mat_list,
            draft=draft,
        )
        blank_layout = prs.slide_layouts[6]
        for idx, sdata in enumerate(slides_data):
            slide = prs.slides.add_slide(blank_layout)
            bg = slide.background
            fill = bg.fill
            fill.solid()
            fill.fore_color.rgb = _SOFT_BG if idx == 0 else _WHITE
            _add_header_band(slide, sdata["kicker"], sdata["title"])
            _add_bullets(slide, sdata.get("bullets") or [], mono=bool(sdata.get("mono")))
            _add_footer(slide, sdata.get("footer") or "")

    prs.save(str(file_path))
    size_bytes = file_path.stat().st_size if file_path.is_file() else 0
    stored_meta: dict[str, Any] = {
        "filePath": str(file_path),
        "s3Bucket": "",
        "s3Key": "",
        "storageDriver": "local",
        "sizeBytes": size_bytes,
    }
    if artifact_storage is not None:
        stored_meta = artifact_storage.store_file_sync(
            owner_id=str(course.get("ownerId") or "demo-teacher"),
            kind="presentations",
            item_id=pres_id,
            filename=filename,
            local_path=file_path,
            content_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        )

    saved = store.save_presentation(
        pres_id=pres_id,
        draft_id=(draft or {}).get("id"),
        owner_id=str(course.get("ownerId") or ""),
        course_id=course["id"],
        group_name=group_name,
        topic=topic,
        filename=filename,
        file_path=stored_meta["filePath"],
        size_bytes=int(stored_meta.get("sizeBytes") or size_bytes),
        s3_bucket=str(stored_meta.get("s3Bucket") or ""),
        s3_key=str(stored_meta.get("s3Key") or ""),
        storage_driver=str(stored_meta.get("storageDriver") or "local"),
        retention_days=retention_days,
        slides=slides_data,
        sources=sources,
    )
    return {
        "presentationId": saved["id"],
        "filename": saved["filename"],
        "filePath": saved["filePath"],
        "downloadUrl": f"/api/teacher-agent/presentations/{saved['id']}/download",
        "slideCount": len(slides_data),
        "sizeBytes": int(saved.get("sizeBytes") or size_bytes),
        "storageDriver": saved.get("storageDriver", "local"),
        "expiresAt": saved.get("expiresAt", ""),
        "title": topic or course["title"],
        "slides": slides_data,
        "sources": sources,
    }


def _safe_pptx_slug(text: str, fallback: str = "slides") -> str:
    raw = str(text or "").strip().lower()
    out: list[str] = []
    for ch in raw:
        if ch in _RU_TO_LAT:
            out.append(_RU_TO_LAT[ch])
        elif ("a" <= ch <= "z") or ("0" <= ch <= "9"):
            out.append(ch)
        else:
            out.append("-")
    slug = re.sub(r"-{2,}", "-", "".join(out)).strip("-")[:40].strip("-")
    return slug or fallback


def _format_deadline_ru(raw: Any) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return f"{m.group(3)}.{m.group(2)}.{m.group(1)}"
    return s


def _logical_step_kind(step: dict[str, Any]) -> str:
    k = str(step.get("kind") or "").strip().lower()
    qt = str(step.get("qtype") or "").strip().lower()
    if k == "code" or qt == "code":
        return "code"
    if k == "homework":
        return "homework"
    if k == "test":
        return "test"
    if k in {"practice", "quiz"}:
        return "practice"
    return "theory"


def _strip_md_inline(text: str) -> str:
    s = strip_html_to_text(str(text or ""))
    s = _FILE_LINK_RE.sub(lambda m: f"Файл: {m.group(1).strip()}", s)
    s = _MD_LINK_RE.sub(r"\1", s)
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    s = re.sub(r"\{c:[a-z]+\}([\s\S]+?)\{/c\}", r"\1", s)
    s = re.sub(r"\{bg:[a-z]+\}([\s\S]+?)\{/bg\}", r"\1", s)
    s = re.sub(r"\+\+(.+?)\+\+", r"\1", s)
    s = re.sub(r"__(.+?)__", r"\1", s)
    s = re.sub(r"~~(.+?)~~", r"\1", s)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    s = re.sub(r"(?<!\w)\*([^*\n]+)\*(?!\w)", r"\1", s)
    return s.strip()


def _split_md_table_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [_strip_md_inline(cell.strip()) for cell in stripped.split("|")]


def _parse_markdown_for_slide(md: str, media_dir: Path | None = None) -> dict[str, Any]:
    raw = str(md or "").replace("\r\n", "\n")
    lines = raw.splitlines()
    blocks: list[dict[str, Any]] = []
    entries: list[tuple[bool, str]] = []
    code_blocks: list[tuple[str, str]] = []
    first_image: Path | None = None
    base_dir = Path(media_dir).resolve() if media_dir is not None else None

    i = 0
    while i < len(lines):
        raw_line = lines[i]
        stripped = raw_line.strip()
        if not stripped:
            i += 1
            continue

        # 1. Fenced code block (```lang ... ```)
        if stripped.startswith("```"):
            lang = stripped[3:].strip()
            code_lines: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            if i < len(lines) and lines[i].strip().startswith("```"):
                i += 1
            code_txt = "\n".join(code_lines).strip("\n")
            if code_txt:
                code_blocks.append((lang, code_txt))
                blocks.append({"type": "code", "lang": lang, "code": code_txt})
            continue

        # 2. Markdown pipe table (header row + | --- | separator + data rows)
        if "|" in stripped and (i + 1) < len(lines) and _MD_TABLE_SEP_RE.match(lines[i + 1].strip()):
            headers = _split_md_table_row(stripped)
            col_cnt = max(1, len(headers))
            i += 2
            rows: list[list[str]] = []
            while i < len(lines):
                row_s = lines[i].strip()
                if not row_s or "|" not in row_s or row_s.startswith("#"):
                    break
                if _MD_TABLE_SEP_RE.match(row_s):
                    i += 1
                    continue
                cells = _split_md_table_row(row_s)
                if len(cells) < col_cnt:
                    cells.extend([""] * (col_cnt - len(cells)))
                elif len(cells) > col_cnt:
                    cells = cells[:col_cnt]
                rows.append(cells)
                i += 1
            blocks.append({"type": "table", "headers": headers, "rows": rows})
            continue

        # 3. Local course_media image embed
        if base_dir is not None:
            img_match = _MEDIA_IMG_RE.search(stripped)
            if img_match:
                candidate = (base_dir / img_match.group(1)).resolve()
                if str(candidate).startswith(str(base_dir)) and candidate.is_file():
                    if first_image is None:
                        first_image = candidate
                    blocks.append({"type": "image", "path": candidate})
                leftover = _strip_md_inline(_ANY_IMG_RE.sub("", stripped))
                if leftover:
                    entries.append((False, leftover))
                    blocks.append({"type": "p", "text": leftover})
                i += 1
                continue

        # Strip non-media markdown images from prose
        stripped_no_img = _ANY_IMG_RE.sub("", stripped).strip()
        if not stripped_no_img:
            i += 1
            continue

        # Horizontal rule
        if re.match(r"^(?:-{3,}|\*{3,}|_{3,})$", stripped_no_img):
            i += 1
            continue

        # Heading
        heading_match = re.match(r"^#{1,6}\s+(.+)$", stripped_no_img)
        if heading_match:
            cleaned_h = _strip_md_inline(heading_match.group(1))
            if cleaned_h:
                entries.append((True, cleaned_h))
                blocks.append({"type": "heading", "text": cleaned_h})
            i += 1
            continue

        # Blockquote
        is_quote = stripped_no_img.startswith(">")
        work_line = stripped_no_img.lstrip(">").strip() if is_quote else stripped_no_img

        # Bullet / numbered list
        bullet_match = re.match(r"^(?:[-*+]|\d+[.)])\s+(.+)$", work_line)
        if bullet_match:
            cleaned_b = _strip_md_inline(bullet_match.group(1))
            if cleaned_b:
                line_txt = f"• {cleaned_b}"
                entries.append((False, line_txt))
                blocks.append({"type": "bullet", "text": line_txt})
            i += 1
            continue

        cleaned = _strip_md_inline(work_line)
        if cleaned:
            entries.append((False, cleaned))
            blocks.append({"type": "quote" if is_quote else "p", "text": cleaned})
        i += 1

    return {
        "blocks": blocks,
        "entries": entries,
        "codeBlocks": code_blocks,
        "imagePath": first_image,
    }


def extract_course_hierarchy(template_steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Группирует плоский список templateSteps в иерархию модулей и тем (зеркально фронтенду)."""
    steps = [s for s in (template_steps or []) if isinstance(s, dict)]
    modules: list[dict[str, Any]] = []
    mod_by_key: dict[str, dict[str, Any]] = {}

    for step in steps:
        raw_mod_id = str(step.get("moduleId") or "").strip()
        stripped_mod = _MOD_PREFIX_RE.sub("", str(step.get("module") or "").strip()).strip()
        clean_mod = stripped_mod if raw_mod_id else (stripped_mod or "Основы курса")
        mod_id = raw_mod_id or f"mod-{_safe_pptx_slug(clean_mod, str(len(modules) + 1))[:28]}"

        mod = mod_by_key.get(mod_id)
        if mod is None:
            mod = {
                "id": mod_id,
                "number": len(modules) + 1,
                "title": clean_mod,
                "subtitle": str(step.get("moduleSubtitle") or "").strip(),
                "hidden": bool(step.get("moduleHidden")),
                "topics": [],
                "_topicByKey": {},
            }
            modules.append(mod)
            mod_by_key[mod_id] = mod
        else:
            if not mod["title"] and clean_mod:
                mod["title"] = clean_mod
            if not mod["subtitle"] and step.get("moduleSubtitle"):
                mod["subtitle"] = str(step.get("moduleSubtitle") or "").strip()
            if step.get("moduleHidden"):
                mod["hidden"] = True

        raw_topic_id = str(step.get("topicId") or "").strip()
        raw_topic_title = str(step.get("topicTitle") or "").strip()
        topic_key = raw_topic_id
        topic_title = raw_topic_title
        if not topic_key:
            if topic_title:
                topic_key = f"top-{mod['id']}-{_safe_pptx_slug(topic_title, 'topic')[:24]}"
            elif mod["topics"]:
                topic_key = mod["topics"][-1]["id"]
                topic_title = mod["topics"][-1]["title"]
            else:
                topic_key = f"top-{mod['id']}-1"
                topic_title = str(step.get("title") or "Основная тема").strip()
            if not topic_title:
                topic_title = f"Тема {len(mod['topics']) + 1}"

        topic_map = mod["_topicByKey"]
        topic = topic_map.get(topic_key)
        if topic is None:
            topic = {
                "id": topic_key,
                "title": topic_title,
                "hidden": bool(step.get("topicHidden")),
                "steps": [],
            }
            mod["topics"].append(topic)
            topic_map[topic_key] = topic
        else:
            if not topic["title"] and topic_title:
                topic["title"] = topic_title
            if step.get("topicHidden"):
                topic["hidden"] = True
        topic["steps"].append(step)

    t_num = 1
    for mod in modules:
        mod.pop("_topicByKey", None)
        for topic in mod["topics"]:
            topic["number"] = t_num
            t_num += 1
    return modules


def _estimate_wrapped_lines(text: str, width_in: float, font_pt: float, *, mono: bool = False) -> int:
    raw = str(text or "")
    if not raw:
        return 1
    char_w_in = (float(font_pt) / 72.0) * (0.62 if mono else 0.56)
    usable_w = max(0.8, float(width_in) - 0.14)
    cpl = max(12, int(usable_w / max(0.05, char_w_in)))
    total = 0
    for part in raw.splitlines() or [""]:
        total += max(1, math.ceil(max(1, len(part)) / cpl))
    return max(1, total)


def _estimate_text_group_h(blocks: list[dict[str, Any]], width_in: float, *, dense: bool = False) -> float:
    total = 0.0
    for blk in blocks:
        btype = blk.get("type")
        txt = str(blk.get("text") or "")
        is_heading = btype == "heading"
        fpt = 17.5 if is_heading else (15.5 if dense else 16.5)
        n_lines = _estimate_wrapped_lines(txt, width_in, fpt, mono=False)
        line_h = (fpt * 1.32) / 72.0
        space_after = (7.0 if is_heading else 8.0) / 72.0
        total += n_lines * line_h + space_after
    return total + 0.04


def _compute_table_layout(
    headers: list[str],
    rows: list[list[str]],
    width_in: float,
) -> tuple[list[float], list[float], float, float]:
    col_cnt = max(1, len(headers))
    body_pt = 12.5 if col_cnt <= 4 else 11.5
    header_pt = 13.0 if col_cnt <= 4 else 12.0

    weights: list[float] = []
    for ci in range(col_cnt):
        max_len = len(str(headers[ci] if ci < len(headers) else ""))
        for r in rows:
            if ci < len(r):
                max_len = max(max_len, len(str(r[ci])))
        weights.append(float(max(6, min(42, max_len))))

    min_col_w = min(1.15, float(width_in) / col_cnt)
    rem_w = max(0.0, float(width_in) - min_col_w * col_cnt)
    w_sum = sum(weights) or 1.0
    col_widths = [min_col_w + rem_w * (w / w_sum) for w in weights]

    hdr_lines = max(
        _estimate_wrapped_lines(str(headers[ci] if ci < len(headers) else ""), max(0.7, col_widths[ci] - 0.14), header_pt)
        for ci in range(col_cnt)
    )
    row_heights: list[float] = [max(0.40, 0.14 + hdr_lines * ((header_pt * 1.32) / 72.0))]
    for r in rows:
        rlines = max(
            _estimate_wrapped_lines(str(r[ci] if ci < len(r) else ""), max(0.7, col_widths[ci] - 0.14), body_pt)
            for ci in range(col_cnt)
        )
        row_heights.append(max(0.36, 0.13 + rlines * ((body_pt * 1.32) / 72.0)))

    return col_widths, row_heights, sum(row_heights), body_pt


def _split_table_block(
    headers: list[str],
    rows: list[list[str]],
    width_in: float,
    max_h: float,
) -> list[dict[str, Any]]:
    if not rows:
        return [{"type": "table", "headers": headers, "rows": []}]
    _, row_heights, total_h, _ = _compute_table_layout(headers, rows, width_in)
    if total_h <= max_h:
        return [{"type": "table", "headers": headers, "rows": rows}]

    hdr_h = row_heights[0]
    chunks: list[dict[str, Any]] = []
    cur_rows: list[list[str]] = []
    cur_h = hdr_h
    for r_idx, row in enumerate(rows):
        rh = row_heights[r_idx + 1]
        if cur_rows and (cur_h + rh) > max_h:
            chunks.append({"type": "table", "headers": headers, "rows": cur_rows})
            cur_rows = []
            cur_h = hdr_h
        cur_rows.append(row)
        cur_h += rh
    if cur_rows:
        chunks.append({"type": "table", "headers": headers, "rows": cur_rows})
    return chunks


def _estimate_code_h(lang: str, code: str, width_in: float) -> float:
    tag_h = 0.23 if str(lang or "").strip() else 0.0
    lines = _estimate_wrapped_lines(code, max(2.0, width_in - 0.44), 13.0, mono=True)
    return max(0.85, 0.30 + tag_h + lines * 0.235)


def _split_code_block(lang: str, code: str, width_in: float, max_h: float) -> list[dict[str, Any]]:
    raw_lines = str(code or "").splitlines()
    if not raw_lines:
        return []
    if _estimate_code_h(lang, code, width_in) <= max_h:
        return [{"type": "code", "lang": lang, "code": code}]

    chunks: list[dict[str, Any]] = []
    cur: list[str] = []
    tag = lang
    for ln in raw_lines:
        cand = "\n".join([*cur, ln])
        if cur and _estimate_code_h(tag, cand, width_in) > max_h:
            chunks.append({"type": "code", "lang": tag, "code": "\n".join(cur)})
            cur = [ln]
            tag = ""
        else:
            cur.append(ln)
    if cur:
        chunks.append({"type": "code", "lang": tag, "code": "\n".join(cur)})
    return chunks


def _estimate_callout_h(title: str, text: str, width_in: float) -> float:
    inner_w = max(2.0, width_in - 0.36)
    t_lines = _estimate_wrapped_lines(title, inner_w, 13.0) if title else 0
    b_lines = _estimate_wrapped_lines(text, inner_w, 14.0) if text else 0
    h = 0.24 + (t_lines * 0.24 if t_lines else 0.0) + (b_lines * 0.25 if b_lines else 0.0) + 0.14
    return max(0.88, h)


def _fit_image_size(img_path: Path, max_w: float, max_h: float) -> tuple[float, float]:
    w_px, h_px = 1600, 900
    if _PILImage is not None:
        try:
            with _PILImage.open(img_path) as im:
                w_px, h_px = im.size
        except Exception:
            pass
    w_px = max(1, int(w_px))
    h_px = max(1, int(h_px))
    aspect = float(w_px) / float(h_px)
    fit_w = float(max_w)
    fit_h = fit_w / aspect
    if fit_h > float(max_h):
        fit_h = float(max_h)
        fit_w = fit_h * aspect
    return round(fit_w, 3), round(fit_h, 3)


def _is_text_block(blk: dict[str, Any]) -> bool:
    return blk.get("type") in {"heading", "p", "bullet", "quote"}


def _pack_flow_blocks(
    raw_blocks: list[dict[str, Any]],
    *,
    max_body_h: float = 4.90,
) -> list[dict[str, Any]]:
    """Раскладывает упорядоченные блоки по слайдам без наложений и разрывов заголовка от блока."""
    expanded: list[dict[str, Any]] = []
    for blk in raw_blocks:
        if not isinstance(blk, dict):
            continue
        btype = blk.get("type")
        if btype == "table":
            expanded.extend(
                _split_table_block(
                    list(blk.get("headers") or []),
                    list(blk.get("rows") or []),
                    _FULL_W_IN,
                    max_body_h - 0.55,
                )
            )
        elif btype == "code":
            expanded.extend(
                _split_code_block(
                    str(blk.get("lang") or ""),
                    str(blk.get("code") or ""),
                    _FULL_W_IN,
                    max_body_h - 0.40,
                )
            )
        else:
            expanded.append(blk)

    if not expanded:
        return [{"flowBlocks": [], "sideImage": None}]

    pages: list[dict[str, Any]] = []
    cur_blocks: list[dict[str, Any]] = []
    cur_side_img: Path | None = None
    cur_side_img_h: float = 0.0

    def _measure_page(blocks_list: list[dict[str, Any]], side_img: Path | None, side_img_h: float) -> float:
        text_w = _SIDE_TEXT_W_IN if side_img is not None else _FULL_W_IN
        y = 0.0
        idx = 0
        # Text before any wide block stays beside side_img; wide blocks sit below both text & image.
        while idx < len(blocks_list):
            blk = blocks_list[idx]
            if _is_text_block(blk):
                grp: list[dict[str, Any]] = []
                while idx < len(blocks_list) and _is_text_block(blocks_list[idx]):
                    grp.append(blocks_list[idx])
                    idx += 1
                gh = _estimate_text_group_h(grp, text_w, dense=(side_img is not None or len(blocks_list) > len(grp)))
                if y > 0:
                    y += 0.14
                y += gh
            else:
                if side_img is not None and y < side_img_h:
                    y = side_img_h
                if y > 0:
                    y += 0.16
                if blk.get("type") == "table":
                    _, _, th, _ = _compute_table_layout(
                        list(blk.get("headers") or []),
                        list(blk.get("rows") or []),
                        _FULL_W_IN,
                    )
                    y += th
                elif blk.get("type") == "code":
                    y += _estimate_code_h(str(blk.get("lang") or ""), str(blk.get("code") or ""), _FULL_W_IN)
                elif blk.get("type") == "callout":
                    y += _estimate_callout_h(str(blk.get("title") or ""), str(blk.get("text") or ""), _FULL_W_IN)
                idx += 1
        return max(y, side_img_h if side_img is not None else 0.0)

    def _flush_page() -> None:
        nonlocal cur_blocks, cur_side_img, cur_side_img_h
        if cur_blocks or cur_side_img is not None:
            pages.append({"flowBlocks": cur_blocks, "sideImage": cur_side_img})
        cur_blocks = []
        cur_side_img = None
        cur_side_img_h = 0.0

    for blk in expanded:
        btype = blk.get("type")
        if btype == "image":
            img_p = blk.get("path")
            if not isinstance(img_p, Path) or not img_p.is_file():
                continue
            _, fit_h = _fit_image_size(img_p, _SIDE_IMG_W_IN, min(4.5, max_body_h - 0.15))
            # Prefer placing the image on a clean prose page without full-width widgets below it
            has_wide = any(not _is_text_block(x) for x in cur_blocks)
            if cur_side_img is not None or has_wide or _measure_page(cur_blocks, img_p, fit_h) > max_body_h:
                carried: list[dict[str, Any]] = []
                if cur_blocks and cur_blocks[-1].get("type") == "heading":
                    carried = [cur_blocks.pop()]
                _flush_page()
                cur_blocks = carried
            cur_side_img = img_p
            cur_side_img_h = fit_h
            continue

        cand_blocks = [*cur_blocks, blk]
        if cur_blocks and _measure_page(cand_blocks, cur_side_img, cur_side_img_h) > max_body_h:
            carried = []
            if not _is_text_block(blk) and cur_blocks[-1].get("type") == "heading":
                carried = [cur_blocks.pop()]
            # Make sure popping the heading didn't leave an empty slide without side image
            if cur_blocks or cur_side_img is not None:
                _flush_page()
                cur_blocks = [*carried, blk]
            else:
                cur_blocks = [*carried, blk]
        else:
            cur_blocks = cand_blocks

    _flush_page()
    return pages or [{"flowBlocks": [], "sideImage": None}]


def _build_step_slide_specs(
    step: dict[str, Any],
    *,
    kicker_prefix: str,
    footer_prefix: str,
    media_dir: Path | None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Превращает один шаг темы (theory/practice/test/code/homework) в 1..N слайдов."""
    lk = _logical_step_kind(step)
    kind_ru = _STEP_KIND_LABELS.get(lk, "Материал")
    step_title = str(step.get("title") or kind_ru).strip() or kind_ru
    highlights: list[str] = []

    if lk == "theory":
        blocks = [b for b in (step.get("blocks") or []) if isinstance(b, dict)]
        md_parts: list[str] = []
        extra_tables: list[dict[str, Any]] = []
        list_lines: list[str] = []
        callout_info: dict[str, str] | None = None

        raw_md = str(step.get("contentMd") or "").strip()
        if raw_md:
            md_parts.append(raw_md)
        else:
            for blk in blocks:
                btype = str(blk.get("type") or "").strip().lower()
                if btype == "p" and blk.get("text"):
                    md_parts.append(str(blk["text"]))
                elif btype == "code" and blk.get("code"):
                    lang = str(blk.get("lang") or "")
                    md_parts.append(f"```{lang}\n{blk['code']}\n```")

        for blk in blocks:
            btype = str(blk.get("type") or "").strip().lower()
            if btype == "table" and isinstance(blk.get("headers"), list):
                extra_tables.append({
                    "type": "table",
                    "headers": [_strip_md_inline(str(h)) for h in blk["headers"]],
                    "rows": [
                        [_strip_md_inline(str(c)) for c in (r or [])]
                        for r in (blk.get("rows") or [])
                        if isinstance(r, list)
                    ],
                })
            elif btype == "list":
                for item in (blk.get("items") or []):
                    cleaned = _strip_md_inline(str(item))
                    if cleaned:
                        list_lines.append(f"• {cleaned}")
            elif btype == "callout":
                ctext = _strip_md_inline(str(blk.get("text") or ""))
                ctitle = _strip_md_inline(str(blk.get("title") or "Запомните"))
                if ctext or ctitle:
                    callout_info = {
                        "type": "callout",
                        "title": ctitle or "Запомните",
                        "text": ctext,
                        "tone": str(blk.get("tone") or "accent"),
                    }
                    if ctext:
                        highlights.append(f"{ctitle}: {ctext[:110]}")

        parsed = _parse_markdown_for_slide("\n\n".join(md_parts), media_dir=media_dir)
        flow_blocks: list[dict[str, Any]] = list(parsed["blocks"])
        existing_texts = {str(b.get("text") or "") for b in flow_blocks if _is_text_block(b)}

        # Keep table blocks cleanly formatted; insert native extra_tables before trailing code/callout if any
        if extra_tables:
            has_md_table = any(b.get("type") == "table" for b in flow_blocks)
            if not has_md_table:
                flow_blocks.extend(extra_tables)

        list_blks = [{"type": "bullet", "text": line} for line in list_lines if line not in existing_texts]
        if list_blks:
            first_code_idx = next((idx for idx, b in enumerate(flow_blocks) if b.get("type") == "code"), len(flow_blocks))
            flow_blocks[first_code_idx:first_code_idx] = list_blks

        if callout_info is not None:
            flow_blocks.append(callout_info)

        if not flow_blocks:
            flow_blocks = [{"type": "p", "text": "Ключевые тезисы и пояснения преподавателя по этому блоку."}]

        # Conservative body height accounting for potentially 2-line titles
        title_lines_est = _estimate_wrapped_lines(f"{step_title} (1/3)", _FULL_W_IN, 24.0)
        max_h = 4.90 if title_lines_est <= 1 else 4.65
        packed = _pack_flow_blocks(flow_blocks, max_body_h=max_h)
        slides: list[dict[str, Any]] = []
        for idx, page in enumerate(packed):
            suffix = f" ({idx + 1}/{len(packed)})" if len(packed) > 1 else ""
            slides.append({
                "layout": "content",
                "kicker": f"{kicker_prefix} · {kind_ru}",
                "title": f"{step_title}{suffix}",
                "flowBlocks": page["flowBlocks"],
                "sideImage": page["sideImage"],
                "footer": footer_prefix,
                "notes": "",
            })
        return slides, highlights

    if lk in {"practice", "test"}:
        qtype = str(step.get("qtype") or "single").strip().lower()
        prompt = _strip_md_inline(str(step.get("prompt") or ""))
        flow_blocks = [{"type": "p", "text": prompt}] if prompt else []
        answer_notes: list[str] = []

        if qtype in {"single", "multi"}:
            opts = [str(o or "").strip() for o in (step.get("options") or []) if str(o or "").strip()]
            for oi, opt in enumerate(opts[:8]):
                flow_blocks.append({"type": "bullet", "text": f"{oi + 1}. {_strip_md_inline(opt)}"})
            ans_raw = step.get("answer")
            ans_idxs = ans_raw if isinstance(ans_raw, list) else ([ans_raw] if isinstance(ans_raw, int) else [])
            ans_labels = [
                f"{int(i) + 1}) {_strip_md_inline(opts[int(i)])}"
                for i in ans_idxs
                if isinstance(i, int) and 0 <= int(i) < len(opts)
            ]
            if ans_labels:
                answer_notes.append("Правильный ответ: " + "; ".join(ans_labels))
        elif qtype == "match":
            left = [_strip_md_inline(str(x or "").strip()) for x in (step.get("l") or []) if str(x or "").strip()]
            right = [_strip_md_inline(str(x or "").strip()) for x in (step.get("r") or []) if str(x or "").strip()]
            row_n = max(len(left[:6]), len(right[:6]))
            if row_n:
                match_rows = [
                    [
                        f"{ri + 1}. {left[ri]}" if ri < len(left) else "",
                        f"{chr(65 + ri)}) {right[ri]}" if ri < len(right) else "",
                    ]
                    for ri in range(row_n)
                ]
                flow_blocks.append({
                    "type": "table",
                    "headers": ["Элемент", "Варианты для сопоставления"],
                    "rows": match_rows,
                })
            ans_raw = step.get("answer")
            if isinstance(ans_raw, list) and left and right:
                pairs_txt = [
                    f"{li + 1} → {chr(65 + int(r_idx))}"
                    for li, r_idx in enumerate(ans_raw)
                    if isinstance(r_idx, int) and 0 <= int(r_idx) < len(right)
                ]
                if pairs_txt:
                    answer_notes.append("Верное сопоставление: " + ", ".join(pairs_txt))
        elif qtype == "order":
            items = [_strip_md_inline(str(x or "").strip()) for x in (step.get("o") or []) if str(x or "").strip()]
            for item in items[:8]:
                flow_blocks.append({"type": "bullet", "text": f"• {item}"})
            ans_order = step.get("answer") if isinstance(step.get("answer"), list) else step.get("orderCorrect")
            if isinstance(ans_order, list) and ans_order:
                if all(isinstance(x, int) for x in ans_order) and items:
                    ordered_txt = [
                        f"{pos + 1}. {items[int(idx)]}"
                        for pos, idx in enumerate(ans_order)
                        if 0 <= int(idx) < len(items)
                    ]
                    if ordered_txt:
                        answer_notes.append("Правильный порядок:\n" + "\n".join(ordered_txt))
                else:
                    answer_notes.append("Порядок: " + " → ".join(str(x) for x in ans_order))
        elif qtype == "classify":
            cats = [_strip_md_inline(str(c or "").strip()) for c in (step.get("cats") or []) if str(c or "").strip()]
            rows = [r for r in (step.get("rows") or []) if isinstance(r, dict) and str(r.get("text") or "").strip()]
            if cats:
                flow_blocks.append({"type": "heading", "text": f"Категории: {' / '.join(cats[:2])}"})
            for r in rows[:6]:
                flow_blocks.append({"type": "bullet", "text": f"• {_strip_md_inline(str(r.get('text') or ''))}"})
            if rows and cats:
                ans_rows = [
                    f"• {_strip_md_inline(str(r.get('text') or ''))} → {cats[int(r.get('answer') or 0) % len(cats)]}"
                    for r in rows
                ]
                answer_notes.append("Разбор:\n" + "\n".join(ans_rows))
        elif qtype == "input":
            flow_blocks.append({"type": "p", "text": "Краткий ответ вводится учеником самостоятельно."})
            ans = step.get("answer")
            if ans:
                ans_str = "; ".join(str(x) for x in ans) if isinstance(ans, list) else str(ans)
                answer_notes.append(f"Ожидаемый ответ: {ans_str}")

        explain = _strip_md_inline(str(step.get("explain") or ""))
        if explain:
            answer_notes.append(f"Пояснение: {explain}")
        if not flow_blocks:
            flow_blocks = [{"type": "p", "text": "Практическое задание для обсуждения в аудитории."}]

        packed = _pack_flow_blocks(flow_blocks, max_body_h=4.90)
        slides_q: list[dict[str, Any]] = []
        notes_full = "\n\n".join(answer_notes)
        for idx, page in enumerate(packed):
            suffix = f" ({idx + 1}/{len(packed)})" if len(packed) > 1 else ""
            slides_q.append({
                "layout": "content",
                "kicker": f"{kicker_prefix} · {kind_ru}",
                "title": f"{step_title}{suffix}",
                "flowBlocks": page["flowBlocks"],
                "sideImage": page["sideImage"],
                "footer": f"{footer_prefix} · Ответы в заметках докладчика",
                "notes": notes_full if idx == 0 else "",
            })
        return slides_q, highlights

    if lk == "code":
        prompt = _strip_md_inline(str(step.get("prompt") or ""))
        lang = str(step.get("lang") or "python").strip()
        starter = str(step.get("starterCode") or "").strip()
        sol = str(step.get("solutionCode") or "").strip()
        open_tests = [t for t in (step.get("tests") or []) if isinstance(t, dict) and not t.get("hidden")][:3]
        flow_blocks = [{"type": "p", "text": prompt}] if prompt else [{"type": "p", "text": "Реализуйте решение на выбранном языке программирования."}]
        if open_tests:
            test_rows = [
                [str(tst.get("stdin") or "").strip() or "—", str(tst.get("expected") or "").strip() or "—"]
                for tst in open_tests
                if str(tst.get("stdin") or "").strip() or str(tst.get("expected") or "").strip()
            ]
            if test_rows:
                flow_blocks.append({"type": "table", "headers": ["Вход (stdin)", "Ожидаемый вывод"], "rows": test_rows})
        if starter:
            flow_blocks.append({"type": "code", "lang": lang, "code": starter})
        notes_parts: list[str] = []
        if sol:
            notes_parts.append(f"Эталонное решение ({lang}):\n{sol}")
        if step.get("explain"):
            notes_parts.append(f"Разбор: {_strip_md_inline(str(step['explain']))}")

        packed_c = _pack_flow_blocks(flow_blocks, max_body_h=4.90)
        slides_c: list[dict[str, Any]] = []
        notes_c = "\n\n".join(notes_parts)
        for idx, page in enumerate(packed_c):
            suffix = f" ({idx + 1}/{len(packed_c)})" if len(packed_c) > 1 else ""
            slides_c.append({
                "layout": "content",
                "kicker": f"{kicker_prefix} · Код ({lang.upper()})",
                "title": f"{step_title}{suffix}",
                "flowBlocks": page["flowBlocks"],
                "sideImage": page["sideImage"],
                "footer": footer_prefix,
                "notes": notes_c if idx == 0 else "",
            })
        return slides_c, highlights

    # homework
    raw_fmt = str(step.get("deliverableFormat") or "").strip()
    fmt_label = "Любой формат" if (not raw_fmt or raw_fmt.lower() in {"любой", "любой формат"}) else raw_fmt
    dl_label = _format_deadline_ru(step.get("deadline"))
    meta_line = f"Формат сдачи: {fmt_label}" + (f" · Срок: {dl_label}" if dl_label else "")
    parsed_hw = _parse_markdown_for_slide(str(step.get("contentMd") or ""), media_dir=media_dir)
    flow_hw: list[dict[str, Any]] = [{"type": "heading", "text": meta_line}] + list(parsed_hw["blocks"])
    if not parsed_hw["blocks"]:
        flow_hw.append({"type": "p", "text": "Выполните практическое задание по материалам темы и отправьте решение."})
    rubric = _strip_md_inline(str(step.get("rubricText") or ""))
    if rubric:
        flow_hw.append({"type": "callout", "title": "Критерии оценки", "text": rubric, "tone": "warn"})
    highlights.append(f"ДЗ «{step_title}» ({meta_line})")

    packed_hw = _pack_flow_blocks(flow_hw, max_body_h=4.90)
    slides_hw: list[dict[str, Any]] = []
    for idx, page in enumerate(packed_hw):
        suffix = f" ({idx + 1}/{len(packed_hw)})" if len(packed_hw) > 1 else ""
        slides_hw.append({
            "layout": "content",
            "kicker": f"{kicker_prefix} · Задание / ДЗ",
            "title": f"{step_title}{suffix}",
            "flowBlocks": page["flowBlocks"],
            "sideImage": page["sideImage"],
            "footer": footer_prefix,
            "notes": "",
        })
    return slides_hw, highlights


def _set_cell_borders(cell: Any, color_hex: str = "CBD5E1", width_emu: int = 9525) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    for edge in ("lnL", "lnR", "lnT", "lnB"):
        existing = tcPr.find(qn(f"a:{edge}"))
        if existing is not None:
            tcPr.remove(existing)
        ln = OxmlElement(f"a:{edge}")
        ln.set("w", str(width_emu))
        ln.set("cap", "flat")
        ln.set("cmpd", "sng")
        ln.set("algn", "ctr")
        solid_fill = OxmlElement("a:solidFill")
        srgb = OxmlElement("a:srgbClr")
        srgb.set("val", color_hex)
        solid_fill.append(srgb)
        ln.append(solid_fill)
        dash = OxmlElement("a:prstDash")
        dash.set("val", "solid")
        ln.append(dash)
        tcPr.append(ln)


def _add_styled_table(
    slide: Any,
    *,
    left_in: float,
    top_in: float,
    width_in: float,
    headers: list[str],
    rows: list[list[str]],
) -> float:
    col_cnt = max(1, len(headers))
    col_widths, row_heights, total_h, body_pt = _compute_table_layout(headers, rows, width_in)
    header_pt = 13.0 if col_cnt <= 4 else 12.0

    shape = slide.shapes.add_table(
        1 + len(rows),
        col_cnt,
        Inches(left_in),
        Inches(top_in),
        Inches(width_in),
        Inches(total_h),
    )
    tbl = shape.table
    tbl.first_row = True
    tbl.horz_banding = False

    for ci, cw in enumerate(col_widths):
        tbl.columns[ci].width = Inches(cw)

    tbl.rows[0].height = Inches(row_heights[0])
    for ci in range(col_cnt):
        cell = tbl.cell(0, ci)
        cell.fill.solid()
        cell.fill.fore_color.rgb = _NAVY
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        cell.margin_left = Inches(0.10)
        cell.margin_right = Inches(0.10)
        cell.margin_top = Inches(0.06)
        cell.margin_bottom = Inches(0.06)
        _set_cell_borders(cell, color_hex="1E3A5F", width_emu=9525)
        tf = cell.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = str(headers[ci] if ci < len(headers) else "")
        p.alignment = PP_ALIGN.LEFT
        p.font.size = Pt(header_pt)
        p.font.bold = True
        p.font.color.rgb = _WHITE

    for ri, row in enumerate(rows):
        tbl.rows[ri + 1].height = Inches(row_heights[ri + 1])
        bg_rgb = _WHITE if (ri % 2 == 0) else _TBL_STRIPE
        for ci in range(col_cnt):
            cell = tbl.cell(ri + 1, ci)
            cell.fill.solid()
            cell.fill.fore_color.rgb = bg_rgb
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.margin_left = Inches(0.10)
            cell.margin_right = Inches(0.10)
            cell.margin_top = Inches(0.05)
            cell.margin_bottom = Inches(0.05)
            _set_cell_borders(cell, color_hex="CBD5E1", width_emu=9525)
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.text = str(row[ci] if ci < len(row) else "")
            p.alignment = PP_ALIGN.LEFT
            p.font.size = Pt(body_pt)
            p.font.bold = ci == 0
            p.font.color.rgb = _INK

    return total_h


def _add_code_card(
    slide: Any,
    *,
    left_in: float,
    top_in: float,
    width_in: float,
    lang: str,
    code: str,
) -> float:
    card_h = _estimate_code_h(lang, code, width_in)
    cbox = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE,
        Inches(left_in),
        Inches(top_in),
        Inches(width_in),
        Inches(card_h),
    )
    try:
        cbox.adjustments[0] = 0.04
    except Exception:
        pass
    cbox.fill.solid()
    cbox.fill.fore_color.rgb = _CODE_BG
    cbox.line.fill.background()

    ctf = cbox.text_frame
    ctf.word_wrap = True
    ctf.vertical_anchor = MSO_ANCHOR.TOP
    ctf.margin_left = Inches(0.22)
    ctf.margin_right = Inches(0.22)
    ctf.margin_top = Inches(0.13)
    ctf.margin_bottom = Inches(0.12)

    para_idx = 0
    clean_lang = str(lang or "").strip().upper()
    if clean_lang:
        p_lang = ctf.paragraphs[0]
        p_lang.text = clean_lang
        p_lang.alignment = PP_ALIGN.LEFT
        p_lang.space_after = Pt(4)
        p_lang.font.size = Pt(9.5)
        p_lang.font.bold = True
        p_lang.font.color.rgb = _CODE_TAG_FG
        para_idx = 1

    for cline in str(code or "").splitlines():
        cp = ctf.paragraphs[0] if para_idx == 0 else ctf.add_paragraph()
        para_idx += 1
        cp.text = cline if cline != "" else " "
        cp.alignment = PP_ALIGN.LEFT
        cp.space_after = Pt(1.5)
        cp.font.name = "Consolas"
        cp.font.size = Pt(13)
        cp.font.color.rgb = _CODE_FG

    return card_h


def _add_callout_card(
    slide: Any,
    *,
    left_in: float,
    top_in: float,
    width_in: float,
    callout: dict[str, Any],
    accent: RGBColor,
    soft_bg: RGBColor,
) -> float:
    title = str(callout.get("title") or "Важно")
    text = str(callout.get("text") or "")
    card_h = _estimate_callout_h(title, text, width_in)
    is_warn = callout.get("tone") == "warn"

    c_rect = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE,
        Inches(left_in),
        Inches(top_in),
        Inches(width_in),
        Inches(card_h),
    )
    try:
        c_rect.adjustments[0] = 0.04
    except Exception:
        pass
    c_rect.fill.solid()
    c_rect.fill.fore_color.rgb = _WARN_BG if is_warn else soft_bg
    c_rect.line.fill.background()

    c_bar = slide.shapes.add_shape(1, Inches(left_in), Inches(top_in), Inches(0.10), Inches(card_h))
    c_bar.fill.solid()
    c_bar.fill.fore_color.rgb = _WARN_ACCENT if is_warn else accent
    c_bar.line.fill.background()

    ctbox = slide.shapes.add_textbox(
        Inches(left_in + 0.22),
        Inches(top_in + 0.08),
        Inches(max(1.5, width_in - 0.34)),
        Inches(max(0.6, card_h - 0.14)),
    )
    ctf = ctbox.text_frame
    ctf.word_wrap = True
    ctf.vertical_anchor = MSO_ANCHOR.TOP
    ctf.margin_left = 0
    ctf.margin_right = 0
    ctf.margin_top = 0
    ctf.margin_bottom = 0

    p0 = ctf.paragraphs[0]
    p0.text = title
    p0.alignment = PP_ALIGN.LEFT
    p0.space_after = Pt(4)
    p0.font.size = Pt(13)
    p0.font.bold = True
    p0.font.color.rgb = _WARN_ACCENT if is_warn else accent
    if text:
        p1 = ctf.add_paragraph()
        p1.text = text
        p1.alignment = PP_ALIGN.LEFT
        p1.font.size = Pt(14)
        p1.font.color.rgb = _INK

    return card_h


def _add_course_footer(slide: Any, left_text: str, page_num: int, total_slides: int, *, dark_bg: bool = False) -> None:
    if not dark_bg:
        rule = slide.shapes.add_shape(
            1,
            Inches(_MARGIN_X_IN),
            Inches(_FOOTER_RULE_Y_IN),
            Inches(_FULL_W_IN),
            Inches(0.015),
        )
        rule.fill.solid()
        rule.fill.fore_color.rgb = _BORDER
        rule.line.fill.background()

    clean_left = str(left_text or "").strip()
    if len(clean_left) > 96:
        clean_left = clean_left[:93].rstrip() + "…"

    left_box = slide.shapes.add_textbox(Inches(_MARGIN_X_IN), Inches(_FOOTER_TEXT_Y_IN), Inches(10.35), Inches(0.36))
    ltf = left_box.text_frame
    ltf.word_wrap = False
    lp = ltf.paragraphs[0]
    lp.text = clean_left
    lp.alignment = PP_ALIGN.LEFT
    lp.font.size = Pt(10.5)
    lp.font.color.rgb = RGBColor(0x94, 0xA3, 0xB8) if dark_bg else _MUTED

    right_box = slide.shapes.add_textbox(Inches(11.20), Inches(_FOOTER_TEXT_Y_IN), Inches(1.38), Inches(0.36))
    rtf = right_box.text_frame
    rtf.word_wrap = False
    rp = rtf.paragraphs[0]
    rp.text = f"{page_num} / {total_slides}"
    rp.alignment = PP_ALIGN.RIGHT
    rp.font.size = Pt(10.5)
    rp.font.color.rgb = RGBColor(0x94, 0xA3, 0xB8) if dark_bg else _MUTED


def _render_course_slide(
    prs: Presentation,
    spec: dict[str, Any],
    *,
    slide_idx: int,
    total_slides: int,
    accent: RGBColor,
    soft_bg: RGBColor,
    badge_bg: RGBColor,
) -> None:
    blank = prs.slide_layouts[6]
    slide = prs.slides.add_slide(blank)
    layout = spec.get("layout", "content")

    if layout == "cover":
        bg_fill = slide.background.fill
        bg_fill.solid()
        bg_fill.fore_color.rgb = _NAVY

        bar = slide.shapes.add_shape(1, Inches(0), Inches(0), Inches(0.28), Inches(7.5))
        bar.fill.solid()
        bar.fill.fore_color.rgb = accent
        bar.line.fill.background()

        badge_txt = str(spec.get("badge") or "ПРЕЗЕНТАЦИЯ")
        pill_w = min(4.2, max(1.7, 0.55 + len(badge_txt) * 0.115))
        pill = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.85), Inches(1.15), Inches(pill_w), Inches(0.42))
        try:
            pill.adjustments[0] = 0.25
        except Exception:
            pass
        pill.fill.solid()
        pill.fill.fore_color.rgb = accent
        pill.line.fill.background()
        ptf = pill.text_frame
        ptf.word_wrap = False
        ptf.vertical_anchor = MSO_ANCHOR.MIDDLE
        pp = ptf.paragraphs[0]
        pp.text = badge_txt
        pp.alignment = PP_ALIGN.CENTER
        pp.font.size = Pt(11)
        pp.font.bold = True
        pp.font.color.rgb = _WHITE

        kbox = slide.shapes.add_textbox(Inches(0.85), Inches(1.76), Inches(11.4), Inches(0.42))
        ktf = kbox.text_frame
        ktf.word_wrap = True
        kp = ktf.paragraphs[0]
        kp.text = str(spec.get("kicker") or "")
        kp.alignment = PP_ALIGN.LEFT
        kp.font.size = Pt(15)
        kp.font.bold = True
        kp.font.color.rgb = badge_bg

        title_txt = str(spec.get("title") or "")
        title_pt = 36 if len(title_txt) <= 55 else 30
        title_lines = _estimate_wrapped_lines(title_txt, 11.4, float(title_pt))
        title_h = min(2.15, max(0.85, title_lines * ((title_pt * 1.24) / 72.0) + 0.12))
        tbox = slide.shapes.add_textbox(Inches(0.85), Inches(2.26), Inches(11.4), Inches(title_h))
        ttf = tbox.text_frame
        ttf.word_wrap = True
        tp = ttf.paragraphs[0]
        tp.text = title_txt
        tp.alignment = PP_ALIGN.LEFT
        tp.font.size = Pt(title_pt)
        tp.font.bold = True
        tp.font.color.rgb = _WHITE

        bullets = [str(x).strip() for x in (spec.get("bullets") or []) if str(x).strip()]
        if bullets:
            b_top = max(3.65, 2.26 + title_h + 0.28)
            bbox = slide.shapes.add_textbox(Inches(0.85), Inches(b_top), Inches(11.4), Inches(max(0.8, 6.68 - b_top)))
            btf = bbox.text_frame
            btf.word_wrap = True
            for bi, line in enumerate(bullets):
                bp = btf.paragraphs[0] if bi == 0 else btf.add_paragraph()
                bp.text = line
                bp.alignment = PP_ALIGN.LEFT
                bp.space_after = Pt(8)
                bp.font.size = Pt(16)
                bp.font.color.rgb = RGBColor(0xD8, 0xE2, 0xF0)

        notes_txt = str(spec.get("notes") or "").strip()
        if notes_txt:
            try:
                slide.notes_slide.notes_text_frame.text = notes_txt
            except Exception:
                pass
        _add_course_footer(slide, str(spec.get("footer") or ""), 1, total_slides, dark_bg=True)
        return

    if layout == "divider":
        bg_fill = slide.background.fill
        bg_fill.solid()
        bg_fill.fore_color.rgb = soft_bg

        top_bar = slide.shapes.add_shape(1, Inches(0), Inches(0), Inches(_SLIDE_W_IN), Inches(0.18))
        top_bar.fill.solid()
        top_bar.fill.fore_color.rgb = accent
        top_bar.line.fill.background()

        badge_txt = str(spec.get("badge") or "ТЕМА")
        pill_w = min(3.6, max(1.5, 0.50 + len(badge_txt) * 0.115))
        pill = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.95), Inches(1.35), Inches(pill_w), Inches(0.4))
        try:
            pill.adjustments[0] = 0.25
        except Exception:
            pass
        pill.fill.solid()
        pill.fill.fore_color.rgb = badge_bg
        pill.line.fill.background()
        ptf = pill.text_frame
        ptf.word_wrap = False
        ptf.vertical_anchor = MSO_ANCHOR.MIDDLE
        pp = ptf.paragraphs[0]
        pp.text = badge_txt
        pp.alignment = PP_ALIGN.CENTER
        pp.font.size = Pt(11)
        pp.font.bold = True
        pp.font.color.rgb = _NAVY

        title_txt = str(spec.get("title") or "")
        title_pt = 32 if len(title_txt) <= 55 else 27
        title_lines = _estimate_wrapped_lines(title_txt, 11.2, float(title_pt))
        title_h = min(1.85, max(0.75, title_lines * ((title_pt * 1.24) / 72.0) + 0.10))
        tbox = slide.shapes.add_textbox(Inches(0.95), Inches(1.92), Inches(11.2), Inches(title_h))
        ttf = tbox.text_frame
        ttf.word_wrap = True
        tp = ttf.paragraphs[0]
        tp.text = title_txt
        tp.alignment = PP_ALIGN.LEFT
        tp.font.size = Pt(title_pt)
        tp.font.bold = True
        tp.font.color.rgb = _NAVY

        bullets = [str(x).strip() for x in (spec.get("bullets") or []) if str(x).strip()]
        if bullets:
            b_top = max(3.15, 1.92 + title_h + 0.25)
            bbox = slide.shapes.add_textbox(Inches(0.95), Inches(b_top), Inches(11.2), Inches(max(0.8, 6.68 - b_top)))
            btf = bbox.text_frame
            btf.word_wrap = True
            for bi, line in enumerate(bullets):
                bp = btf.paragraphs[0] if bi == 0 else btf.add_paragraph()
                bp.text = line
                bp.alignment = PP_ALIGN.LEFT
                bp.space_after = Pt(8)
                bp.font.size = Pt(17)
                bp.font.color.rgb = _INK

        notes_txt = str(spec.get("notes") or "").strip()
        if notes_txt:
            try:
                slide.notes_slide.notes_text_frame.text = notes_txt
            except Exception:
                pass
        _add_course_footer(slide, str(spec.get("footer") or ""), slide_idx + 1, total_slides)
        return

    # Standard white slide ("agenda", "content", "summary")
    bg_fill = slide.background.fill
    bg_fill.solid()
    bg_fill.fore_color.rgb = _WHITE

    top_bar = slide.shapes.add_shape(1, Inches(0), Inches(0), Inches(_SLIDE_W_IN), Inches(0.14))
    top_bar.fill.solid()
    top_bar.fill.fore_color.rgb = accent
    top_bar.line.fill.background()

    kbox = slide.shapes.add_textbox(Inches(_MARGIN_X_IN), Inches(0.28), Inches(_FULL_W_IN), Inches(0.32))
    ktf = kbox.text_frame
    ktf.word_wrap = True
    kp = ktf.paragraphs[0]
    kp.text = str(spec.get("kicker") or "")
    kp.alignment = PP_ALIGN.LEFT
    kp.font.size = Pt(12)
    kp.font.bold = True
    kp.font.color.rgb = accent

    title_txt = str(spec.get("title") or "")
    title_pt = 25 if len(title_txt) <= 52 else (22 if len(title_txt) <= 80 else 19)
    title_lines = _estimate_wrapped_lines(title_txt, _FULL_W_IN, float(title_pt))
    title_h = 0.50 if title_lines <= 1 else min(0.96, title_lines * ((title_pt * 1.24) / 72.0) + 0.08)
    tbox = slide.shapes.add_textbox(Inches(_MARGIN_X_IN), Inches(0.62), Inches(_FULL_W_IN), Inches(title_h))
    ttf = tbox.text_frame
    ttf.word_wrap = True
    tp = ttf.paragraphs[0]
    tp.text = title_txt
    tp.alignment = PP_ALIGN.LEFT
    tp.font.size = Pt(title_pt)
    tp.font.bold = True
    tp.font.color.rgb = _NAVY

    flow_blocks = spec.get("flowBlocks")
    side_img = spec.get("sideImage")
    if flow_blocks is None:
        raw_entries = spec.get("entries") or [(False, str(x)) for x in (spec.get("bullets") or []) if str(x).strip()]
        flow_blocks = [
            {"type": "heading" if is_h else "p", "text": str(txt)}
            for is_h, txt in raw_entries
            if str(txt).strip()
        ]
        if spec.get("code"):
            flow_blocks.append({"type": "code", "lang": str(spec.get("codeLang") or ""), "code": str(spec["code"])})
        if isinstance(spec.get("callout"), dict):
            flow_blocks.append(dict(spec["callout"], type="callout"))
        side_img = spec.get("imagePath")

    has_side_img = isinstance(side_img, Path) and side_img.is_file()
    cursor_y = 0.62 + title_h + 0.14
    img_bottom = cursor_y
    if has_side_img:
        avail_img_h = max(1.4, _CONTENT_BOTTOM_IN - cursor_y)
        fit_w, fit_h = _fit_image_size(side_img, _SIDE_IMG_W_IN, min(4.5, avail_img_h))
        try:
            slide.shapes.add_picture(
                str(side_img),
                Inches(8.42),
                Inches(cursor_y),
                width=Inches(fit_w),
                height=Inches(fit_h),
            )
            img_bottom = cursor_y + fit_h
        except Exception:
            has_side_img = False

    dense_text = has_side_img or any(not _is_text_block(b) for b in flow_blocks)
    bi = 0
    while bi < len(flow_blocks):
        blk = flow_blocks[bi]
        if _is_text_block(blk):
            grp: list[dict[str, Any]] = []
            while bi < len(flow_blocks) and _is_text_block(flow_blocks[bi]):
                grp.append(flow_blocks[bi])
                bi += 1
            text_w = _SIDE_TEXT_W_IN if (has_side_img and cursor_y < img_bottom) else _FULL_W_IN
            grp_h = _estimate_text_group_h(grp, text_w, dense=dense_text)
            avail_h = max(0.35, _CONTENT_BOTTOM_IN - cursor_y)
            box_h = min(grp_h, avail_h)
            tbox_body = slide.shapes.add_textbox(
                Inches(_MARGIN_X_IN),
                Inches(cursor_y),
                Inches(text_w),
                Inches(box_h),
            )
            tf = tbox_body.text_frame
            tf.word_wrap = True
            tf.vertical_anchor = MSO_ANCHOR.TOP
            tf.margin_left = 0
            tf.margin_right = 0
            tf.margin_top = 0
            tf.margin_bottom = 0
            for gi, item in enumerate(grp):
                is_h = item.get("type") == "heading"
                p = tf.paragraphs[0] if gi == 0 else tf.add_paragraph()
                p.text = str(item.get("text") or "")
                p.alignment = PP_ALIGN.LEFT
                p.space_after = Pt(7 if is_h else 8)
                p.font.size = Pt(17.5 if is_h else (15.5 if dense_text else 16.5))
                p.font.bold = bool(is_h)
                p.font.color.rgb = _NAVY if is_h else _INK
            cursor_y += box_h + 0.12
            continue

        if has_side_img and cursor_y < img_bottom + 0.12:
            cursor_y = img_bottom + 0.12

        btype = blk.get("type")
        if btype == "table":
            th = _add_styled_table(
                slide,
                left_in=_MARGIN_X_IN,
                top_in=cursor_y,
                width_in=_FULL_W_IN,
                headers=list(blk.get("headers") or []),
                rows=list(blk.get("rows") or []),
            )
            cursor_y += th + 0.16
        elif btype == "code":
            ch = _add_code_card(
                slide,
                left_in=_MARGIN_X_IN,
                top_in=cursor_y,
                width_in=_FULL_W_IN,
                lang=str(blk.get("lang") or ""),
                code=str(blk.get("code") or ""),
            )
            cursor_y += ch + 0.16
        elif btype == "callout":
            cah = _add_callout_card(
                slide,
                left_in=_MARGIN_X_IN,
                top_in=cursor_y,
                width_in=_FULL_W_IN,
                callout=blk,
                accent=accent,
                soft_bg=soft_bg,
            )
            cursor_y += cah + 0.14
        bi += 1

    notes_txt = str(spec.get("notes") or "").strip()
    if notes_txt:
        try:
            slide.notes_slide.notes_text_frame.text = notes_txt
        except Exception:
            pass

    _add_course_footer(slide, str(spec.get("footer") or ""), slide_idx + 1, total_slides)


def build_course_pptx(
    *,
    store: TeacherAgentStore | None,
    presentations_dir: Path | None,
    course: dict[str, Any],
    scope_type: str,
    module_number: int = 1,
    module_title: str = "",
    module_subtitle: str = "",
    topics: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
    materials: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
    media_dir: Path | None = None,
    persist: bool = True,
    artifact_storage: Any = None,
    retention_days: int = 30,
) -> dict[str, Any]:
    """Собирает редактируемый PPTX-файл для конкретной темы или модуля курса со ссылками на материалы."""
    course_title = str(course.get("title") or "Учебный курс").strip() or "Учебный курс"
    course_subject = str(course.get("subject") or "").strip()
    course_code = str(course.get("code") or "").strip()
    tone = str(course.get("tone") or "blue").strip().lower()
    accent, soft_bg, badge_bg = _TONE_PALETTES.get(tone, _TONE_PALETTES["blue"])
    groups = course.get("groups") or []
    group_name = ", ".join(str(g) for g in groups if str(g).strip()) or "Общий поток"

    topic_list = [t for t in topics if isinstance(t, dict)]
    mod_label = f"Модуль {module_number}" + (f" · {module_title}" if module_title else "")
    mat_list = [m for m in (materials or ()) if isinstance(m, dict) and not m.get("isInjectionDoc")]
    real_sources: list[dict[str, str]] = []
    seen_src: set[tuple[str, str]] = set()
    for m in mat_list:
        doc_t = str(m.get("docTitle") or course_title).strip()
        sec = str(m.get("section") or m.get("title") or "").strip()
        ttl = str(m.get("title") or sec or doc_t).strip()
        if (doc_t, sec) in seen_src:
            continue
        seen_src.add((doc_t, sec))
        real_sources.append({
            "docId": str(m.get("docId") or f"course:{course.get('id') or ''}"),
            "docTitle": doc_t,
            "section": sec,
            "title": ttl,
        })
    if not real_sources:
        real_sources = [{
            "docId": f"course:{course.get('id') or ''}",
            "docTitle": course_title,
            "section": mod_label,
            "title": (str(topic_list[0].get("title") or "") if (scope_type == "topic" and topic_list) else mod_label) or course_title,
        }]
    primary_src_lbl = (
        f"{real_sources[0]['docTitle']} — раздел «{real_sources[0]['section']}»"
        if real_sources[0].get("section")
        else real_sources[0]["docTitle"]
    )
    footer_src = f"{course_title} · {primary_src_lbl}" if mat_list else course_title
    source_bullets = [
        f"• {s['docTitle']}"
        + (f" — раздел «{s['section']}»" if s.get("section") else "")
        + (f" ({s['title']})" if s.get("title") and s.get("title") != s.get("section") else "")
        for s in real_sources[:3]
    ]
    if course_code:
        source_bullets.append(f"• Курс «{course_title}» (код {course_code})")

    slide_specs: list[dict[str, Any]] = []
    all_highlights: list[str] = []

    if scope_type == "topic":
        topic_obj = topic_list[0] if topic_list else {"title": "Тема урока", "steps": []}
        t_title = str(topic_obj.get("title") or "Без названия").strip() or "Без названия"
        steps = [s for s in (topic_obj.get("steps") or []) if isinstance(s, dict)]

        kind_counts: dict[str, int] = {}
        for st in steps:
            lbl = _STEP_KIND_LABELS.get(_logical_step_kind(st), "Блок")
            kind_counts[lbl] = kind_counts.get(lbl, 0) + 1
        counts_line = ", ".join(f"{k}: {v}" for k, v in kind_counts.items()) or "Материалы темы"

        slide_specs.append({
            "layout": "cover",
            "badge": "ТЕМА УРОКА",
            "kicker": f"{course_title} · {mod_label}",
            "title": t_title,
            "bullets": [
                *( [f"Направление: {course_subject}"] if course_subject else [] ),
                f"Структура темы ({len(steps)} шагов): {counts_line}",
                *( [f"Источники и материалы: {primary_src_lbl}"] if mat_list else [] ),
            ],
            "footer": footer_src,
        })

        if len(steps) >= 2:
            agenda_entries = [
                (False, f"{si + 1}. [{_STEP_KIND_LABELS.get(_logical_step_kind(st), 'Шаг')}] {str(st.get('title') or _STEP_KIND_LABELS.get(_logical_step_kind(st), 'Материал')).strip()}")
                for si, st in enumerate(steps[:10])
            ]
            slide_specs.append({
                "layout": "agenda",
                "kicker": f"{mod_label} · Навигация",
                "title": f"План темы «{t_title}»",
                "entries": agenda_entries,
                "footer": footer_src,
            })

        hw_notes: list[str] = []
        for st in steps:
            step_slides, hl = _build_step_slide_specs(
                st,
                kicker_prefix=t_title,
                footer_prefix=footer_src,
                media_dir=media_dir,
            )
            slide_specs.extend(step_slides)
            for h in hl:
                all_highlights.append(h)
                if h.startswith("ДЗ "):
                    hw_notes.append(h)

        summary_entries: list[tuple[bool, str]] = [
            (True, f"Ключевые шаги темы ({len(steps)}):"),
            *[
                (False, f"• {str(st.get('title') or _STEP_KIND_LABELS.get(_logical_step_kind(st), 'Блок')).strip()}")
                for st in steps[:6]
            ],
        ]
        if hw_notes:
            summary_entries.append((True, "Домашнее задание:"))
            for hw in hw_notes[:2]:
                summary_entries.append((False, f"• {hw}"))
        elif all_highlights:
            summary_entries.append((True, "Важно запомнить:"))
            for h in all_highlights[:2]:
                summary_entries.append((False, f"• {h}"))
        summary_entries.append((True, "Материалы курса и ссылки:"))
        for sb in source_bullets:
            summary_entries.append((False, sb))

        slide_specs.append({
            "layout": "summary",
            "kicker": f"{mod_label} · Завершение темы",
            "title": f"Итоги темы «{t_title}»",
            "entries": summary_entries,
            "footer": footer_src,
        })
        deck_title = t_title
        slug_name = f"tema_{_safe_pptx_slug(t_title, 'tema')}"
    else:
        total_steps = sum(len(t.get("steps") or []) for t in topic_list)
        m_title = str(module_title or f"Модуль {module_number}").strip()
        slide_specs.append({
            "layout": "cover",
            "badge": f"МОДУЛЬ {module_number}" if module_title else "ПРАКТИКУМ",
            "kicker": course_title,
            "title": m_title,
            "bullets": [
                *( [module_subtitle] if module_subtitle else [] ),
                *( [f"Направление: {course_subject}"] if course_subject else [] ),
                f"Состав: {len(topic_list)} тем · {total_steps} учебных шагов",
                *( [f"Источники и материалы: {primary_src_lbl}"] if mat_list else [] ),
            ],
            "footer": footer_src,
        })

        roadmap_entries: list[tuple[bool, str]] = []
        for ti, t in enumerate(topic_list[:10]):
            t_name = str(t.get("title") or f"Тема {ti + 1}").strip()
            t_steps = t.get("steps") or []
            roadmap_entries.append((False, f"{ti + 1}. {t_name} ({len(t_steps)} ш.)"))
        slide_specs.append({
            "layout": "agenda",
            "kicker": f"{course_title} · Программа",
            "title": f"Программа модуля {module_number}",
            "entries": roadmap_entries or [(False, "В модуле пока нет заполненных тем.")],
            "footer": footer_src,
        })

        mod_hw: list[str] = []
        for ti, t in enumerate(topic_list):
            t_name = str(t.get("title") or f"Тема {ti + 1}").strip()
            t_steps = [s for s in (t.get("steps") or []) if isinstance(s, dict)]
            divider_bullets = [
                f"• [{_STEP_KIND_LABELS.get(_logical_step_kind(st), 'Шаг')}] {str(st.get('title') or _STEP_KIND_LABELS.get(_logical_step_kind(st), 'Материал')).strip()}"
                for st in t_steps[:5]
            ] or ["• Содержание темы готовится преподавателем"]
            slide_specs.append({
                "layout": "divider",
                "badge": f"ТЕМА {ti + 1:02d}",
                "title": t_name,
                "bullets": divider_bullets,
                "footer": footer_src,
            })
            for st in t_steps:
                step_slides, hl = _build_step_slide_specs(
                    st,
                    kicker_prefix=f"{m_title} · Тема {ti + 1}: {t_name}",
                    footer_prefix=footer_src,
                    media_dir=media_dir,
                )
                slide_specs.extend(step_slides)
                for h in hl:
                    if h.startswith("ДЗ "):
                        mod_hw.append(f"{t_name}: {h}")

        mod_summary: list[tuple[bool, str]] = [
            (True, f"Изученные темы ({len(topic_list)}):"),
            *[(False, f"• {str(t.get('title') or f'Тема {ti + 1}').strip()}") for ti, t in enumerate(topic_list[:6])],
        ]
        if mod_hw:
            mod_summary.append((True, "Контрольные задания:"))
            for hw in mod_hw[:3]:
                mod_summary.append((False, f"• {hw}"))
        mod_summary.append((True, "Материалы курса и ссылки:"))
        for sb in source_bullets:
            mod_summary.append((False, sb))

        slide_specs.append({
            "layout": "summary",
            "kicker": f"{course_title} · Итог",
            "title": f"Итоги модуля {module_number}",
            "entries": mod_summary,
            "footer": footer_src,
        })
        deck_title = m_title if (module_title and not str(module_title).lower().startswith("модуль")) else mod_label
        slug_name = f"modul-{module_number}_{_safe_pptx_slug(m_title, 'modul')}"

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    total_slides = len(slide_specs)
    for si, spec in enumerate(slide_specs):
        _render_course_slide(
            prs,
            spec,
            slide_idx=si,
            total_slides=total_slides,
            accent=accent,
            soft_bg=soft_bg,
            badge_bg=badge_bg,
        )

    pres_id = f"pptx-{uuid.uuid4().hex[:8]}"
    filename = f"{slug_name}_{pres_id}.pptx"

    if persist and store is not None and presentations_dir is not None:
        pres_dir = Path(presentations_dir)
        pres_dir.mkdir(parents=True, exist_ok=True)
        file_path = pres_dir / filename
        prs.save(str(file_path))
        size_bytes = file_path.stat().st_size if file_path.is_file() else 0
        stored_meta: dict[str, Any] = {
            "filePath": str(file_path),
            "s3Bucket": "",
            "s3Key": "",
            "storageDriver": "local",
            "sizeBytes": size_bytes,
        }
        if artifact_storage is not None:
            stored_meta = artifact_storage.store_file_sync(
                owner_id=str(course.get("ownerId") or "demo-teacher"),
                kind="presentations",
                item_id=pres_id,
                filename=filename,
                local_path=file_path,
                content_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            )
        saved = store.save_presentation(
            pres_id=pres_id,
            draft_id=None,
            owner_id=str(course.get("ownerId") or ""),
            course_id=str(course.get("id") or ""),
            group_name=group_name,
            topic=deck_title,
            filename=filename,
            file_path=stored_meta["filePath"],
            size_bytes=int(stored_meta.get("sizeBytes") or size_bytes),
            s3_bucket=str(stored_meta.get("s3Bucket") or ""),
            s3_key=str(stored_meta.get("s3Key") or ""),
            storage_driver=str(stored_meta.get("storageDriver") or "local"),
            retention_days=retention_days,
            slides=[{"kicker": s.get("kicker", ""), "title": s.get("title", "")} for s in slide_specs],
            sources=real_sources,
        )
        return {
            "presentationId": saved["id"],
            "filename": saved["filename"],
            "filePath": saved["filePath"],
            "downloadUrl": f"/api/teacher-agent/presentations/{saved['id']}/download",
            "slideCount": total_slides,
            "sizeBytes": int(saved.get("sizeBytes") or size_bytes),
            "storageDriver": saved.get("storageDriver", "local"),
            "expiresAt": saved.get("expiresAt", ""),
            "scopeType": scope_type,
            "title": deck_title,
            "sources": real_sources,
        }

    buf = io.BytesIO()
    prs.save(buf)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return {
        "presentationId": pres_id,
        "filename": filename,
        "slideCount": total_slides,
        "scopeType": scope_type,
        "title": deck_title,
        "sources": real_sources,
        "dataBase64": b64,
    }
