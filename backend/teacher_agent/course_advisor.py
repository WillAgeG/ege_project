"""Интеллектуальный советник по курсам: авто-детект @-команд, поиск требований и умные предложения размещения."""

from __future__ import annotations

import re
import uuid
from typing import Any

from .pptx_export import extract_course_hierarchy
from .store import TeacherAgentStore
from .temporal import has_temporal_schedule_cue

_GROUP_ALIAS_MAP: dict[str, tuple[str, ...]] = {
    "ИС-21": ("ИС-21", "З-Б-ИВТ-23"),
    "З-Б-ИВТ-23": ("З-Б-ИВТ-23", "ИС-21"),
    "ПИ-22": ("ПИ-22", "Б-ПИ-22"),
    "Б-ПИ-22": ("Б-ПИ-22", "ПИ-22"),
}

_GROUP_REGEX = re.compile(r"\b([А-ЯЁA-Z]{1,4}(?:-[А-ЯЁA-Z]{1,4})*-\d{2,3})\b", re.IGNORECASE)
_TOKEN_RE = re.compile(r"[a-zа-яё0-9-]+", re.IGNORECASE)

_RU_SUFFIXES = (
    "ского", "скому", "ским", "ский", "ская", "ское", "ские", "ских", "скую",
    "ому", "ему", "ого", "его", "ыми", "ими", "ами", "ями", "ать", "ять", "еть",
    "ить", "овать", "евать", "ться", "тся", "ов", "ев", "ей", "ой", "ий", "ый",
    "ая", "яя", "ое", "ее", "ые", "ие", "ую", "юю", "ам", "ям", "ах", "ях",
    "ом", "ем", "им", "ым", "у", "ю", "а", "я", "ы", "и", "е", "о",
)

_STOP_AND_BOILERPLATE = frozenset({
    "найди", "найти", "покажи", "показать", "поищи", "ищи", "поиск", "пожалуйста",
    "мне", "нам", "по", "в", "во", "на", "из", "для", "за", "при", "под", "над",
    "все", "всё", "вся", "весь", "какие", "какой", "какая", "какое", "есть", "ли",
    "про", "о", "об", "и", "а", "но", "или", "с", "со", "к", "ко", "у", "от", "до",
    "это", "как", "где", "что", "чем", "кого", "чего", "нужно", "нужны", "надо", "хочу",
    "система", "системе", "систему", "платформа", "платформе", "умный",
    "требуется", "требуются", "требование", "требования", "требований",
    "подготовь", "подготовить", "создай", "создать", "составь", "составить",
    "сделай", "сделать", "сгенерируй", "придумай", "разработай", "напиши", "сформируй",
    "практика", "практики", "практику", "практике", "практическое", "занятие", "занятия",
    "задание", "задания", "задачу", "задачи", "дз", "домашнее", "домашка",
    "лабораторная", "лабораторную", "лабораторной", "контрольная", "контрольную",
    "курс", "курса", "курсу", "курсе", "курсы", "группа", "группы", "группе", "группу",
    "тема", "темы", "теме", "тему", "сдавать", "сдача", "сдачи",
})

_NON_TARGET_MARKERS = (
    "слайд", "презентац", "pptx", "опублик", "публик",
    "задай срок", "установи срок", "объявлен",
    "проверь работу", "проверь домашн", "проверить домашн", "отзыв на работу",
)

_SCHEDULE_CREATE_BLOCK = ("подготов", "созда", "состав", "сдела", "придума", "сгенер", "добав")
_SCHEDULE_SEARCH_BLOCK = ("требует", "требован", "что сдавать", "найди", "поищи")

_EXPLICIT_SCHEDULE_RE = re.compile(r"(?:^|\s)@расписание(?=$|[\s.,!?:;])", re.IGNORECASE)
_EXPLICIT_SEARCH_RE = re.compile(r"(?:^|\s)@поиск(?=$|[\s.,!?:;])", re.IGNORECASE)
_EXPLICIT_TASK_RE = re.compile(r"(?:^|\s)@задание(?=$|[\s.,!?:;])", re.IGNORECASE)

_AUTO_SCHEDULE_PATTERNS = (
    re.compile(r"что\s+у\s+меня.*?(?:сегодн|завтра|недел|по\s+парам|по\s+расписан|ближайш)", re.IGNORECASE),
    re.compile(r"какие\s+(?:у\s+меня\s+)?(?:пары|занятия)", re.IGNORECASE),
    re.compile(r"^(?:мо[её]|покажи|какое)?\s*расписание\b", re.IGNORECASE),
    re.compile(r"\bрасписан\w*", re.IGNORECASE),
    re.compile(r"(?:мои\s+дела|дела\s+покаж|по\s+делам|моих\s+дел|мои\s+план|по\s+планам)", re.IGNORECASE),
    re.compile(r"(?:что|какие)\s+(?:сегодн|завтра)\s+(?:по\s+парам|пары|занятия)", re.IGNORECASE),
    re.compile(r"ближайш(?:ая|ее|ие)\s+(?:пар|занят)", re.IGNORECASE),
)

_TASK_CREATION_VERB_RE = re.compile(
    r"\b(?:подготов\w*|состав\w*|созда\w*|сдела\w*|сгенер\w*|придума\w*|разработ\w*|напиш\w*|сформир\w*)",
    re.IGNORECASE,
)
_TASK_ARTIFACT_RE = re.compile(
    r"(?:практик\w*|задан\w*|дз\b|домашн\w*|лабораторн\w*|контрольн\w*|упражнен\w*|тест\w*|кейс\w*|план\s+занятия|план\s+и\s+задан\w*)",
    re.IGNORECASE,
)

_AUTO_SEARCH_PATTERNS = (
    re.compile(r"(?:что|какие)\s+(?:требует\w*|требован\w*|нужно|надо|сдавать)", re.IGNORECASE),
    re.compile(r"требован(?:ия|ий|ие)\s+(?:к|для|по)", re.IGNORECASE),
    re.compile(r"^(?:найди|поищи|ищи|покажи|где\s+(?:найти|леж\w*|материал\w*|методичк\w*|требован\w*|задач\w*))", re.IGNORECASE),
    re.compile(r"(?:материал\w*|методичк\w*|критери\w*|шкал\w*|дедлайн\w*|срок\s+сдачи).*(?:по|для|у|курса|практик|тем)", re.IGNORECASE),
)

_DEADLINE_ONLY_RE = re.compile(r"(?:дедлайн|срок|когда\s+сда|во\s+сколько)", re.IGNORECASE)
_REQUIREMENTS_HINT_RE = re.compile(r"(?:требует|требован|критери|шкал|формат|материал)", re.IGNORECASE)

_CLOCK_TIME_QUERY_RE = re.compile(
    r"(?:сколько\s+(?:сейчас\s+)?врем\w*"
    r"|который\s+(?:сейчас\s+)?час"
    r"|время\s+(?:сейчас\s+)?скаж\w*"
    r"|скаж\w*\s+(?:сколько\s+|точное\s+|текущее\s+)?врем\w*"
    r"|подскаж\w*\s+(?:точное\s+|текущее\s+)?врем\w*"
    r"|какое\s+(?:сейчас\s+)?врем\w*"
    r"|текущ\w+\s+врем\w*"
    r"|сколько\s+на\s+часах"
    r"|точное\s+врем\w*)",
    re.IGNORECASE,
)
_LESSON_CONTEXT_FOR_TIME_RE = re.compile(
    r"(?:\bпар[аыуе]?\b|\bпары\b|занят|урок|расписан|экзамен|семинар|лекц|сдач|дедлайн)",
    re.IGNORECASE,
)
_FORBID_SCHEDULE_CARD_RE = re.compile(
    r"(?:не\s+показыва\w*\s+(?:мне\s+)?(?:календар\w*|каледар\w*|карточк\w*|виджет\w*|расписан\w*)"
    r"|без\s+(?:календар\w*|каледар\w*|карточк\w*|виджет\w*)"
    r"|не\s+вывод\w*\s+(?:календар\w*|каледар\w*|карточк\w*|виджет\w*)"
    r"|только\s+текстом)",
    re.IGNORECASE,
)


def _is_clock_time_query(text: str) -> bool:
    """Распознаёт прямой вопрос про текущее время на часах (а не про время пары/расписания)."""
    low = _norm_low(text)
    if not low or not _CLOCK_TIME_QUERY_RE.search(low):
        return False
    return not _LESSON_CONTEXT_FOR_TIME_RE.search(low)


def _forbids_schedule_card(text: str) -> bool:
    """Распознаёт явный запрет на вывод карточки календаря/расписания."""
    low = _norm_low(text)
    return bool(low and _FORBID_SCHEDULE_CARD_RE.search(low))


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _norm_low(text: str) -> str:
    return _norm(text).lower().replace("ё", "е")


def _stem_ru(word: str) -> str:
    w = str(word or "").strip().lower().replace("ё", "е")
    if len(w) <= 3:
        return w
    for suf in _RU_SUFFIXES:
        if w.endswith(suf) and (len(w) - len(suf)) >= 4:
            return w[: len(w) - len(suf)]
    return w


def tokenize_topic_stems(text: str, *, include_short_ascii: bool = True) -> list[str]:
    """Выделяет значимые стемы темы из текста (без стоп-слов и общих глаголов запроса)."""
    raw = _TOKEN_RE.findall(_norm_low(text))
    seen: set[str] = set()
    out: list[str] = []
    for tok in raw:
        clean = tok.strip("-")
        if not clean or clean in _STOP_AND_BOILERPLATE:
            continue
        is_ascii = clean.isascii()
        min_len = 2 if (include_short_ascii and is_ascii) else 3
        if len(clean) < min_len:
            continue
        stem = clean if is_ascii else _stem_ru(clean)
        if not stem or stem in _STOP_AND_BOILERPLATE or len(stem) < 2 or stem in seen:
            continue
        seen.add(stem)
        out.append(stem)
    return out


def detect_command_intent(text: str, *, has_files: bool = False) -> dict[str, Any]:
    """Определяет явную или автоматическую @-команду для запроса преподавателя."""
    clean = _norm(text)
    if not clean:
        return {"command": None, "auto": False, "cleanQuery": ""}

    if _EXPLICIT_SCHEDULE_RE.search(clean):
        stripped = _norm(_EXPLICIT_SCHEDULE_RE.sub("", clean))
        return {"command": "@расписание", "auto": False, "cleanQuery": stripped}
    if _EXPLICIT_SEARCH_RE.search(clean):
        stripped = _norm(_EXPLICIT_SEARCH_RE.sub("", clean))
        return {"command": "@поиск", "auto": False, "cleanQuery": stripped}
    if _EXPLICIT_TASK_RE.search(clean):
        stripped = _norm(_EXPLICIT_TASK_RE.sub("", clean))
        return {"command": "@задание", "auto": False, "cleanQuery": stripped}

    low = clean.lower().replace("ё", "е")
    if has_files or any(m in low for m in _NON_TARGET_MARKERS):
        return {"command": None, "auto": False, "cleanQuery": clean}

    has_create_block = any(k in low for k in _SCHEDULE_CREATE_BLOCK)
    has_search_block = any(k in low for k in _SCHEDULE_SEARCH_BLOCK)
    if (
        not has_create_block
        and not has_search_block
        and not _forbids_schedule_card(clean)
        and not _is_clock_time_query(clean)
    ):
        if any(p.search(low) for p in _AUTO_SCHEDULE_PATTERNS):
            return {"command": "@расписание", "auto": True, "cleanQuery": clean}

    if _TASK_CREATION_VERB_RE.search(low) and _TASK_ARTIFACT_RE.search(low) and not any(
        k in low for k in ("провер", "отзыв")
    ):
        return {"command": "@задание", "auto": True, "cleanQuery": clean}

    if any(p.search(low) for p in _AUTO_SEARCH_PATTERNS):
        return {"command": "@поиск", "auto": True, "cleanQuery": clean}

    return {"command": None, "auto": False, "cleanQuery": clean}


def _group_variants(group_name: str) -> tuple[str, ...]:
    norm_u = str(group_name or "").strip().upper().replace("Ё", "Е")
    if not norm_u:
        return ()
    if norm_u in _GROUP_ALIAS_MAP:
        return _GROUP_ALIAS_MAP[norm_u]
    return (norm_u,)


def extract_group_from_query(query: str, known_groups: list[str] | tuple[str, ...] = ()) -> str:
    """Находит учебную группу в запросе с учётом алиасов (ИС-21 <-> З-Б-ИВТ-23)."""
    norm_q = _norm(query).upper().replace("Ё", "Е")
    if not norm_q:
        return ""
    for g in known_groups:
        gu = str(g or "").strip().upper()
        if gu and gu in norm_q:
            return str(g).strip()
    for alias_key in _GROUP_ALIAS_MAP:
        if alias_key in norm_q:
            return alias_key
    m = _GROUP_REGEX.search(_norm(query))
    if m:
        return m.group(1).upper()
    return ""


def extract_topic_from_query(query: str, group_hint: str = "") -> str:
    """Извлекает аккуратную формулировку темы из запроса."""
    clean = _norm(query)
    clean = _EXPLICIT_SEARCH_RE.sub("", clean)
    clean = _EXPLICIT_TASK_RE.sub("", clean)
    clean = _EXPLICIT_SCHEDULE_RE.sub("", clean)
    clean = _norm(clean)
    low = clean.lower()
    if "sql join" in low:
        return "SQL JOIN"
    if re.search(r"\bjoin\b", low):
        return "SQL JOIN"

    stripped = re.sub(
        r"^(?:что\s+(?:требуется|нужно|надо|сдавать)\s+(?:для|к|по)|"
        r"требования\s+(?:к|для|по)|"
        r"(?:подготовь|создай|составь|сделай|сгенерируй|придумай|разработай|напиши|найди|поищи|покажи)\s*)",
        "",
        clean,
        flags=re.IGNORECASE,
    ).strip()
    stripped = re.sub(
        r"^(?:практику|практики|практикум|задание|домашнее\s+задание|дз|лабораторную|контрольную|материалы|тему)\s*",
        "",
        stripped,
        flags=re.IGNORECASE,
    ).strip()
    if group_hint:
        esc_g = re.escape(group_hint)
        stripped = re.sub(rf"\s+(?:для|у|группы)\s+{esc_g}\b[?.!]*", "", stripped, flags=re.IGNORECASE).strip()
    stripped = re.sub(r"\s+(?:для|у)\s+[А-ЯЁA-Z0-9-]{3,16}[?.!]*$", "", stripped, flags=re.IGNORECASE).strip()
    stripped = re.sub(r"^(?:по|про|к|для|на\s+тему)\s+", "", stripped, flags=re.IGNORECASE).strip(" ?.!,")
    if not stripped:
        return "Практическое занятие"
    return stripped[0].upper() + stripped[1:]


def extract_department_info(course: dict[str, Any]) -> tuple[str, str]:
    """Определяет кафедру/подразделение курса по categoryPath и subject."""
    cat = _norm(course.get("categoryPath") or "")
    subj = _norm(course.get("subject") or "")
    if cat:
        parts = [p.strip() for p in cat.split("/") if p.strip()]
        if parts:
            label = parts[0]
            if len(parts) >= 2 and "кафедр" in parts[0].lower():
                label = parts[0]
            return _norm_low(label), label
    if subj:
        return _norm_low(subj), subj
    return "", ""


def _collect_teacher_dept_context(
    own_courses: list[dict[str, Any]],
) -> tuple[set[str], set[str]]:
    depts: set[str] = set()
    subjects: set[str] = set()
    for c in own_courses:
        dk, _ = extract_department_info(c)
        if dk:
            depts.add(dk)
        subj = _norm_low(c.get("subject") or "")
        if subj:
            subjects.add(subj)
    return depts, subjects


def classify_course_scope(
    course: dict[str, Any],
    owner_id: str,
    teacher_depts: set[str],
    teacher_subjects: set[str],
) -> tuple[str, str]:
    """Возвращает ('own'|'department'|'platform', человекочитаемую метку)."""
    if str(course.get("ownerId") or "") == str(owner_id):
        return "own", "Мой курс"
    dk, dl = extract_department_info(course)
    subj = _norm_low(course.get("subject") or "")
    if (dk and dk in teacher_depts) or (subj and subj in teacher_subjects) or (not teacher_depts and dk):
        return "department", f"Кафедра · {dl or course.get('subject') or 'подразделение'}"
    return "platform", "Платформа"


def _step_text_blob(step: dict[str, Any]) -> str:
    blocks_txt = " ".join(
        f"{b.get('text') or ''} {' '.join(str(x) for x in (b.get('items') or []))}"
        for b in (step.get("blocks") or [])
        if isinstance(b, dict)
    )
    opts_txt = " ".join(str(o) for o in (step.get("options") or []))
    return _norm_low(
        " ".join(
            str(x)
            for x in (
                step.get("title") or "",
                step.get("topicTitle") or "",
                step.get("module") or "",
                step.get("prompt") or "",
                step.get("contentMd") or "",
                blocks_txt,
                opts_txt,
                step.get("rubricText") or "",
                step.get("deliverableFormat") or "",
                step.get("explain") or "",
            )
            if str(x).strip()
        )
    )


def _stem_overlap_score(stems: list[str], hay: str) -> tuple[float, int]:
    if not stems or not hay:
        return 0.0, 0
    hits = 0
    for st in stems:
        if st in hay:
            hits += 1
    return float(hits) / max(1, len(stems)), hits


def _parse_requirement_items(content_md: str) -> list[str]:
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in str(content_md or "").splitlines() if ln.strip()]
    items: list[str] = []
    for ln in lines:
        if ln.lower().startswith("требования"):
            continue
        cleaned = re.sub(r"^\d+\.\s*|^[-*•]\s*", "", ln).strip()
        if cleaned:
            items.append(cleaned)
    return items[:4]


def _format_rubric_summary(rubric: list[dict[str, Any]]) -> str:
    if not rubric:
        return ""
    pts = [int(r.get("maxPoints") or 0) for r in rubric if isinstance(r, dict) and r.get("maxPoints")]
    if not pts:
        return ""
    total = sum(pts)
    if len(pts) > 1:
        return f"{' + '.join(str(p) for p in pts)} = {total} баллов"
    return f"{total} баллов"


def extract_requirements_for_query(
    *,
    store: TeacherAgentStore,
    owner_id: str,
    query: str,
    scope: str = "department",
    limit: int = 3,
) -> tuple[list[dict[str, Any]], str]:
    """Находит требования (с документом и разделом) среди своих курсов и курсов кафедры."""
    all_courses = store.list_courses()
    accessible = [c for c in all_courses if str(c.get("ownerId") or "") == owner_id or bool(c.get("isPublished", True))]
    course_by_id = {c["id"]: c for c in accessible}
    own_courses = [c for c in accessible if str(c.get("ownerId") or "") == owner_id]
    teacher_depts, teacher_subjects = _collect_teacher_dept_context(own_courses)

    known_groups: list[str] = []
    for c in accessible:
        for g in c.get("groups") or []:
            if g not in known_groups:
                known_groups.append(g)

    group_hint = extract_group_from_query(query, known_groups)
    group_vars = {v.lower() for v in _group_variants(group_hint)}
    topic_stems = tokenize_topic_stems(query)
    raw_low = _norm_low(query)

    # Исключаем саму группу из topic_stems при оценке темы, чтобы не смешивать группу и тему
    group_tokens_low = {v.lower() for v in _group_variants(group_hint)}
    core_stems = [s for s in topic_stems if s not in group_tokens_low]

    has_exact_group_course = bool(
        group_hint
        and any(
            group_hint.lower() in {str(g or "").strip().lower() for g in (c.get("groups") or [])}
            for c in accessible
        )
    )
    sched_rows = store.list_schedule(owner_id=owner_id, include_cancelled=False)
    sched_course_bonus: dict[str, float] = {}
    for l in sched_rows:
        l_cid = str(l.get("courseId") or "").strip()
        if not l_cid:
            continue
        l_grp = str(l.get("groupName") or "").strip().lower()
        if group_vars and l_grp not in group_vars:
            continue
        bonus = 4.5 if group_vars else 1.0
        l_topic_low = _norm_low(f"{l.get('topic') or ''} {l.get('courseTitle') or ''}")
        if core_stems and any(st in l_topic_low for st in core_stems):
            bonus += 3.0
        if bonus > sched_course_bonus.get(l_cid, 0.0):
            sched_course_bonus[l_cid] = bonus

    candidates: list[dict[str, Any]] = []
    all_materials = store.list_materials()
    for m in all_materials:
        if m.get("isInjectionDoc") or m.get("isConflictDoc"):
            continue
        cid = m.get("courseId") or ""
        course = course_by_id.get(cid)
        if not course:
            continue
        c_scope, scope_lbl = classify_course_scope(course, owner_id, teacher_depts, teacher_subjects)
        hay = _norm_low(
            " ".join([
                m.get("docTitle") or "",
                m.get("section") or "",
                m.get("title") or "",
                m.get("contentMd") or "",
                m.get("deliverableFormat") or "",
                course.get("title") or "",
                course.get("subject") or "",
            ])
        )
        c_groups_low = {str(g or "").strip().lower() for g in (course.get("groups") or [])}

        score = 0.0
        matched_stems = 0
        for st in core_stems:
            if st in hay:
                score += 2.2
                matched_stems += 1
        if not core_stems and raw_low and raw_low in hay:
            score += 2.0
            matched_stems = 1

        group_matched = False
        if group_vars:
            if any(gv in c_groups_low for gv in group_vars):
                group_matched = True
                if group_hint.lower() in c_groups_low:
                    score += 7.5
                else:
                    score += 1.5 if has_exact_group_course else 4.5
            elif any(gv in hay for gv in group_vars):
                group_matched = True
                score += 3.0

        if matched_stems == 0 and not group_matched:
            continue
        if core_stems and matched_stems == 0:
            # Группа совпала, но сама тема в этой методичке не упоминается — оставляем слабый вес
            score *= 0.45

        if cid in sched_course_bonus and (matched_stems > 0 or group_matched):
            score += sched_course_bonus[cid]

        if c_scope == "own":
            score += 1.8
        elif c_scope == "department":
            score += 1.0
        score += min(1.0, float(m.get("priority") or 0) * 0.05)

        rubric = m.get("rubric") or []
        candidates.append({
            "id": m["id"],
            "sourceType": "material",
            "courseId": cid,
            "courseTitle": course["title"],
            "courseScope": c_scope,
            "scopeLabel": scope_lbl,
            "docId": m.get("docId") or "",
            "docTitle": m.get("docTitle") or "Методические материалы",
            "section": m.get("section") or m.get("title") or "Общий раздел",
            "title": m.get("title") or m.get("section") or "Требования",
            "deliverableFormat": m.get("deliverableFormat") or "",
            "deadline": m.get("deadline"),
            "rubric": rubric,
            "rubricSummary": _format_rubric_summary(rubric),
            "items": _parse_requirement_items(m.get("contentMd") or ""),
            "excerpt": str(m.get("contentMd") or "").strip(),
            "sourceRef": f"{m.get('docTitle') or 'Материалы курса'} — раздел «{m.get('section') or m.get('title') or 'Общий раздел'}»",
            "score": round(score, 3),
            "_groupMatched": group_matched,
            "_topicMatched": matched_stems > 0,
        })

    # Резерв: если в ta_materials нет совпадений, ищем задания/практики прямо в шагах курсов
    if not candidates and core_stems:
        for course in accessible:
            c_scope, scope_lbl = classify_course_scope(course, owner_id, teacher_depts, teacher_subjects)
            c_groups_low = {str(g or "").strip().lower() for g in (course.get("groups") or [])}
            group_matched = bool(group_vars and any(gv in c_groups_low for gv in group_vars))
            for st in course.get("templateSteps") or []:
                if not isinstance(st, dict):
                    continue
                if st.get("kind") not in {"homework", "practice", "code"}:
                    continue
                blob = _step_text_blob(st)
                ratio, hits = _stem_overlap_score(core_stems, blob)
                if hits == 0:
                    continue
                score = hits * 1.8 + ratio + (3.5 if group_matched else 0.0) + (1.2 if c_scope == "own" else 0.6)
                mod_title = str(st.get("module") or "Основы курса").strip()
                top_title = str(st.get("topicTitle") or st.get("title") or "Задание").strip()
                content = str(st.get("contentMd") or st.get("prompt") or "").strip()
                candidates.append({
                    "id": f"step:{course['id']}:{st.get('id') or ''}",
                    "sourceType": "step",
                    "courseId": course["id"],
                    "courseTitle": course["title"],
                    "courseScope": c_scope,
                    "scopeLabel": scope_lbl,
                    "docId": f"course:{course['id']}",
                    "docTitle": f"Программа курса «{course['title']}»",
                    "section": f"{mod_title} · {top_title}",
                    "title": str(st.get("title") or top_title),
                    "deliverableFormat": str(st.get("deliverableFormat") or "Любой файл"),
                    "deadline": st.get("deadline"),
                    "rubric": [],
                    "rubricSummary": str(st.get("rubricText") or ""),
                    "items": _parse_requirement_items(content),
                    "excerpt": content[:480],
                    "sourceRef": f"Программа курса «{course['title']}» — раздел «{mod_title} · {top_title}»",
                    "score": round(score, 3),
                    "_groupMatched": group_matched,
                    "_topicMatched": True,
                })

    candidates.sort(
        key=lambda x: (
            1 if x["_topicMatched"] else 0,
            x["score"],
            1 if x["courseScope"] == "own" else 0,
        ),
        reverse=True,
    )

    if any(c["_topicMatched"] for c in candidates):
        candidates = [c for c in candidates if c["_topicMatched"]]
    if group_vars and any(c["_groupMatched"] and c["_topicMatched"] for c in candidates):
        candidates = [c for c in candidates if c["_groupMatched"]]
    if candidates and float(candidates[0].get("score") or 0.0) > 0:
        min_score = float(candidates[0]["score"]) * 0.72
        candidates = [c for c in candidates if float(c.get("score") or 0.0) >= min_score]

    if scope == "department":
        dept_and_own = [c for c in candidates if c["courseScope"] in {"own", "department"}]
        if dept_and_own:
            chosen = dept_and_own[:limit]
            has_own = any(c["courseScope"] == "own" for c in chosen)
            has_dept = any(c["courseScope"] == "department" for c in chosen)
            if has_own and has_dept:
                scope_label = "Свои курсы и кафедра"
            elif has_dept:
                scope_label = "Курсы кафедры"
            else:
                scope_label = "Свои курсы"
        else:
            chosen = candidates[:limit]
            scope_label = "Платформа (резервный поиск)" if chosen else "Свои курсы и кафедра"
    else:
        chosen = candidates[:limit]
        scope_label = "Все доступные курсы"

    for c in chosen:
        c.pop("_groupMatched", None)
        c.pop("_topicMatched", None)

    return chosen, scope_label


def rank_own_courses_for_query(
    *,
    store: TeacherAgentStore,
    owner_id: str,
    query: str,
    requirements: list[dict[str, Any]] = (),
    rag_results: list[dict[str, Any]] = (),
    course_query: str = "",
    allow_materials_only: bool = False,
) -> list[dict[str, Any]]:
    """Умно ранжирует ТОЛЬКО собственные курсы преподавателя и выбирает модуль/режим/тему."""
    own_courses = store.list_courses(owner_id=owner_id)
    if not own_courses:
        return []

    known_groups: list[str] = []
    for c in own_courses:
        for g in c.get("groups") or []:
            if g not in known_groups:
                known_groups.append(g)

    group_hint = extract_group_from_query(query, known_groups)
    group_vars = {v.lower() for v in _group_variants(group_hint)}
    topic_stems = tokenize_topic_stems(query)
    group_low_set = {v.lower() for v in _group_variants(group_hint)}
    core_stems = [s for s in topic_stems if s not in group_low_set]

    req_by_course: set[str] = {str(r.get("courseId") or "") for r in requirements if r.get("courseId")}
    req_depts: set[str] = set()
    all_courses_map = {c["id"]: c for c in store.list_courses()}
    for r in requirements:
        rc = all_courses_map.get(str(r.get("courseId") or ""))
        if rc:
            dk, _ = extract_department_info(rc)
            if dk:
                req_depts.add(dk)

    rag_bonus_by_course: dict[str, float] = {}
    for rr in rag_results:
        cid = str(rr.get("courseId") or "")
        if cid:
            rag_bonus_by_course[cid] = max(rag_bonus_by_course.get(cid, 0.0), min(2.0, float(rr.get("score") or 0.0) * 0.6))

    course_filter_stems = tokenize_topic_stems(course_query) if course_query else []
    course_filter_low = _norm_low(course_query)

    all_own_mats = store.list_materials(owner_id=owner_id)
    mats_by_course: dict[str, list[dict[str, Any]]] = {}
    for m in all_own_mats:
        if m.get("isInjectionDoc") or m.get("isConflictDoc"):
            continue
        mats_by_course.setdefault(m["courseId"], []).append(m)

    candidate_courses = own_courses
    if course_filter_low:
        filtered_courses: list[dict[str, Any]] = []
        for c in own_courses:
            c_t = str(c.get("title") or "Курс").strip()
            c_s = str(c.get("subject") or "").strip()
            c_ct = str(c.get("categoryPath") or "").strip()
            c_d = str(c.get("description") or "").strip()
            c_g = [str(g) for g in (c.get("groups") or [])]
            filter_hay = _norm_low(f"{c_t} {c_s} {c_d} {c_ct} {' '.join(c_g)}")
            if course_filter_low in filter_hay:
                filtered_courses.append(c)
            else:
                _, filter_hits = _stem_overlap_score(course_filter_stems, filter_hay)
                if filter_hits > 0:
                    filtered_courses.append(c)
        if filtered_courses:
            candidate_courses = filtered_courses

    has_exact_group_own = bool(
        group_hint
        and any(
            group_hint.lower() in {str(g or "").strip().lower() for g in (c.get("groups") or [])}
            for c in candidate_courses
        )
    )
    own_sched_rows = store.list_schedule(owner_id=owner_id, include_cancelled=False)
    sched_bonus_by_course: dict[str, float] = {}
    for l in own_sched_rows:
        l_cid = str(l.get("courseId") or "").strip()
        if not l_cid:
            continue
        l_grp = str(l.get("groupName") or "").strip().lower()
        if group_vars and l_grp not in group_vars:
            continue
        l_bonus = 4.0 if group_vars else 0.0
        l_topic_low = _norm_low(f"{l.get('topic') or ''} {l.get('courseTitle') or ''}")
        if core_stems and any(st in l_topic_low for st in core_stems):
            l_bonus += 1.5
        if l_bonus > sched_bonus_by_course.get(l_cid, 0.0):
            sched_bonus_by_course[l_cid] = l_bonus

    ranked: list[dict[str, Any]] = []
    for course in candidate_courses:
        cid = course["id"]
        c_title = str(course.get("title") or "Курс").strip()
        c_subj = str(course.get("subject") or "").strip()
        c_cat = str(course.get("categoryPath") or "").strip()
        c_desc = str(course.get("description") or "").strip()
        c_groups = [str(g) for g in (course.get("groups") or [])]
        c_groups_low = {g.strip().lower() for g in c_groups}

        reasons: list[str] = []
        score = 0.0

        # 1. Группа
        if group_vars and any(gv in c_groups_low for gv in group_vars):
            if group_hint.lower() in c_groups_low:
                score += 6.5
            else:
                score += 2.0 if has_exact_group_own else 3.8
            reasons.append(f"Группа {group_hint}")

        # 2. Есть найденные требования и/или занятие по расписанию в этом курсе
        if cid in sched_bonus_by_course and sched_bonus_by_course[cid] > 0:
            score += sched_bonus_by_course[cid]
            reasons.append("Есть занятие в расписании")
        if cid in req_by_course:
            score += 3.0
            if cid in sched_bonus_by_course:
                score += 1.5
            reasons.append("Есть методичка по теме")

        # 3. Тематическая релевантность по названию, описанию, шагам и материалам
        title_ratio, title_hits = _stem_overlap_score(core_stems, _norm_low(c_title))
        meta_ratio, meta_hits = _stem_overlap_score(core_stems, _norm_low(f"{c_subj} {c_desc} {c_cat}"))
        steps = [s for s in (course.get("templateSteps") or []) if isinstance(s, dict)]
        steps_blob = " ".join(_step_text_blob(s) for s in steps)
        steps_ratio, steps_hits = _stem_overlap_score(core_stems, steps_blob)
        c_mats = mats_by_course.get(cid, [])
        mats_blob = _norm_low(
            " ".join(f"{m.get('docTitle', '')} {m.get('section', '')} {m.get('title', '')} {m.get('contentMd', '')}" for m in c_mats)
        )
        mats_ratio, mats_hits = _stem_overlap_score(core_stems, mats_blob)

        topic_score = (title_ratio * 2.4) + (meta_ratio * 1.4) + (steps_ratio * 1.8) + (mats_ratio * 1.5)
        score += topic_score + rag_bonus_by_course.get(cid, 0.0)
        if title_hits or meta_hits or steps_hits or mats_hits:
            reasons.append("Совпадение по теме")

        # 4. Совпадение кафедры с внешним источником
        dk, _ = extract_department_info(course)
        if dk and dk in req_depts and cid not in req_by_course:
            score += 1.2
            reasons.append("Та же кафедра")

        # 5. Наличие модулей
        raw_mods = extract_course_hierarchy(steps)
        if raw_mods:
            score += 0.3

        # Разбор модулей и тем внутри курса
        enriched_mods: list[dict[str, Any]] = []
        best_mod_id = ""
        best_mod_score = -1.0
        best_overall_topic: dict[str, Any] | None = None
        best_overall_topic_score = -1.0

        for mod in raw_mods:
            m_title = str(mod.get("title") or "Модуль").strip()
            m_sub = str(mod.get("subtitle") or "").strip()
            m_topics_out: list[dict[str, Any]] = []
            top_in_mod: dict[str, Any] | None = None
            top_in_mod_score = -1.0

            for top in mod.get("topics") or []:
                t_steps = [s for s in (top.get("steps") or []) if isinstance(s, dict)]
                has_hw = any(str(s.get("kind") or "").lower() in {"homework", "code"} for s in t_steps)
                has_practice = any(str(s.get("kind") or "").lower() in {"practice", "homework", "code"} for s in t_steps)
                t_hay = _norm_low(f"{top.get('title', '')} {' '.join(_step_text_blob(s) for s in t_steps)}")
                t_ratio, t_hits = _stem_overlap_score(core_stems, t_hay)
                t_title_ratio, t_title_hits = _stem_overlap_score(core_stems, _norm_low(top.get("title") or ""))
                t_score = (t_title_ratio * 2.2) + (t_ratio * 1.4) + (0.2 if t_hits > 0 else 0.0)

                t_obj = {
                    "id": str(top.get("id") or ""),
                    "number": int(top.get("number") or 1),
                    "title": str(top.get("title") or "Тема"),
                    "stepsCount": len(t_steps),
                    "hasHomework": has_hw,
                    "hasPractice": has_practice,
                    "score": round(t_score, 3),
                    "hits": max(t_hits, t_title_hits),
                }
                m_topics_out.append(t_obj)
                if t_score > top_in_mod_score:
                    top_in_mod_score = t_score
                    top_in_mod = t_obj
                if t_score > best_overall_topic_score:
                    best_overall_topic_score = t_score
                    best_overall_topic = t_obj

            m_title_ratio, _ = _stem_overlap_score(core_stems, _norm_low(f"{m_title} {m_sub}"))
            m_score = (m_title_ratio * 1.6) + max(0.0, top_in_mod_score)
            enriched_mods.append({
                "id": str(mod.get("id") or ""),
                "number": int(mod.get("number") or 1),
                "title": m_title,
                "subtitle": m_sub,
                "topics": m_topics_out,
                "isVirtual": False,
                "score": round(m_score, 3),
                "_bestTopic": top_in_mod,
                "_bestTopicScore": max(0.0, top_in_mod_score),
            })
            if m_score > best_mod_score:
                best_mod_score = m_score
                best_mod_id = str(mod.get("id") or "")

        if not enriched_mods:
            enriched_mods.append({
                "id": "__new_module__",
                "number": 1,
                "title": "Основы курса",
                "subtitle": "Базовый модуль",
                "topics": [],
                "isVirtual": True,
                "score": 0.1,
                "_bestTopic": None,
                "_bestTopicScore": 0.0,
            })
            best_mod_id = "__new_module__"

        chosen_mod = next((m for m in enriched_mods if m["id"] == best_mod_id), enriched_mods[0])
        chosen_best_top = chosen_mod.get("_bestTopic")
        chosen_best_top_score = float(chosen_mod.get("_bestTopicScore") or 0.0)

        topic_strong_match = bool(
            chosen_best_top is not None
            and (chosen_best_top_score >= 1.4 or (core_stems and chosen_best_top["hits"] >= max(1, len(core_stems) // 2 + len(core_stems) % 2) and chosen_best_top_score >= 0.9))
        )

        # Проверяем, есть ли уже свежая релевантная методичка в этом курсе
        has_matching_material = False
        if core_stems:
            for m in c_mats:
                m_hay = _norm_low(f"{m.get('docTitle', '')} {m.get('section', '')} {m.get('title', '')}")
                _, mh = _stem_overlap_score(core_stems, m_hay)
                if mh >= 1:
                    has_matching_material = True
                    break

        external_req_present = any(str(r.get("courseId") or "") != cid for r in requirements)
        if topic_strong_match and chosen_best_top is not None:
            if allow_materials_only and chosen_best_top["hasHomework"] and external_req_present and not has_matching_material:
                rec_mode = "materials_only"
                rec_topic_id = ""
                rec_reason = (
                    f"В модуле «{chosen_mod['title']}» тема «{chosen_best_top['title']}» уже содержит задание — "
                    "удобнее прикрепить найденные требования в материалы курса."
                )
            else:
                rec_mode = "extend_topic"
                rec_topic_id = chosen_best_top["id"]
                action_hint = "практику/ДЗ" if not chosen_best_top["hasHomework"] else "дополнительный шаг"
                rec_reason = (
                    f"В модуле «{chosen_mod['title']}» уже есть близкая тема «{chosen_best_top['title']}» — "
                    f"логичнее расширить её и добавить {action_hint}."
                )
        else:
            rec_mode = "new_topic"
            rec_topic_id = ""
            rec_reason = (
                f"В модуле «{chosen_mod['title']}» пока нет отдельной темы по запросу — "
                "оптимально добавить новую тему."
            )

        for m in enriched_mods:
            m.pop("_bestTopic", None)
            m.pop("_bestTopicScore", None)

        match_pct = max(25, min(99, int(round(score * 10.5 + 22))))
        ranked.append({
            "courseId": cid,
            "title": c_title,
            "subject": c_subj,
            "categoryPath": c_cat,
            "groups": c_groups,
            "score": round(score, 3),
            "matchPct": match_pct,
            "matchReasons": reasons or ["Подходит по структуре"],
            "modules": enriched_mods,
            "recommendedModuleId": best_mod_id,
            "recommendedMode": rec_mode,
            "recommendedTopicId": rec_topic_id,
            "recommendationReason": rec_reason,
            "bestTopicScore": round(max(0.0, best_overall_topic_score), 3),
            "bestTopicHasHomework": bool(best_overall_topic and best_overall_topic.get("hasHomework")),
            "hasMatchingMaterial": has_matching_material,
        })

    ranked.sort(key=lambda c: (c["score"], len(c["modules"])), reverse=True)
    return ranked


def _plural_ru(n: int, one: str, few: str, many: str) -> str:
    n_abs = abs(int(n))
    n100 = n_abs % 100
    n10 = n_abs % 10
    if 11 <= n100 <= 14:
        return many
    if n10 == 1:
        return one
    if 2 <= n10 <= 4:
        return few
    return many


def _normalize_rubric(raw_rubric: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_rubric, list):
        return []
    out: list[dict[str, Any]] = []
    for r in raw_rubric:
        if not isinstance(r, dict):
            continue
        name = str(r.get("name") or r.get("criterion") or r.get("title") or "").strip()
        if not name:
            continue
        raw_pts = r.get("maxPoints")
        if raw_pts is None:
            raw_pts = r.get("max_points")
        if raw_pts is None:
            raw_pts = r.get("points")
        try:
            pts = max(0, int(raw_pts or 0))
        except (TypeError, ValueError):
            pts = 0
        out.append({"name": name, "maxPoints": pts})
    return out


def _format_rubric_summary(rubric: list[dict[str, Any]]) -> str:
    if not rubric:
        return ""
    parts = [f"{int(r.get('maxPoints') or 0)} б. — {r.get('name') or 'Критерий'}" for r in rubric]
    total_pts = sum(int(r.get("maxPoints") or 0) for r in rubric)
    return "; ".join(parts) + f" (итого {total_pts})"


def _normalize_adaptive_step(
    raw_step: dict[str, Any],
    *,
    default_kind: str,
    fallback_title: str,
    default_badge: str,
) -> dict[str, Any]:
    """Приводит произвольный шаг от нейросети к валидной структуре для courses.js / course-templates.js."""
    raw_kind = str(raw_step.get("kind") or raw_step.get("type") or default_kind or "theory").strip().lower()
    if raw_kind == "quiz":
        raw_kind = "test"
    elif raw_kind in ("task", "exercise", "code", "sql"):
        raw_kind = "practice"
    elif raw_kind not in ("theory", "practice", "test", "homework"):
        raw_kind = "theory"

    title = str(raw_step.get("title") or fallback_title).strip() or fallback_title
    badge = str(raw_step.get("badge") or default_badge).strip() or default_badge
    content_md = str(
        raw_step.get("content_md")
        or raw_step.get("contentMd")
        or raw_step.get("body")
        or raw_step.get("text")
        or ""
    ).strip()
    blocks = list(raw_step.get("blocks")) if isinstance(raw_step.get("blocks"), list) else []
    prompt = str(raw_step.get("prompt") or raw_step.get("question") or "").strip()
    options = (
        [str(o).strip() for o in raw_step.get("options") if str(o).strip()]
        if isinstance(raw_step.get("options"), list)
        else []
    )
    raw_qtype = str(raw_step.get("qtype") or "").strip().lower()
    if raw_qtype in ("short", "text"):
        raw_qtype = "input"
    answer = raw_step.get("answer") if "answer" in raw_step else raw_step.get("correct")
    explain = str(raw_step.get("explain") or raw_step.get("explanation") or "").strip()

    if raw_kind == "homework":
        rub = _normalize_rubric(raw_step.get("rubric"))
        rub_text = str(
            raw_step.get("rubric_text") or raw_step.get("rubricText") or _format_rubric_summary(rub)
        ).strip()
        fmt = str(
            raw_step.get("deliverable_format") or raw_step.get("deliverableFormat") or "Любой файл"
        ).strip() or "Любой файл"
        step_out: dict[str, Any] = {
            "kind": "homework",
            "badge": badge,
            "title": title,
            "deliverableFormat": fmt,
            "checkMode": "auto" if str(raw_step.get("checkMode") or "manual").strip().lower() == "auto" else "manual",
            "rubricText": rub_text,
            "rubric": rub,
            "contentMd": content_md or title,
        }
        dl = str(raw_step.get("deadline") or "").strip()
        if dl:
            step_out["deadline"] = dl
        return step_out

    if raw_kind in ("practice", "test"):
        if len(options) >= 2 and (prompt or content_md or title):
            eff_prompt = prompt or content_md or title
            if isinstance(answer, list):
                norm_ans: list[int] = []
                for a in answer:
                    if isinstance(a, bool):
                        continue
                    try:
                        idx = max(0, min(len(options) - 1, int(a)))
                    except (TypeError, ValueError):
                        continue
                    if idx not in norm_ans:
                        norm_ans.append(idx)
                return {
                    "kind": raw_kind,
                    "qtype": "multi",
                    "badge": badge,
                    "title": title,
                    "prompt": eff_prompt,
                    "options": options,
                    "answer": norm_ans or [0],
                    "explain": explain,
                }
            idx_single = 0
            if isinstance(answer, bool):
                idx_single = 0
            elif isinstance(answer, (int, float)) or (isinstance(answer, str) and answer.strip().isdigit()):
                try:
                    idx_single = max(0, min(len(options) - 1, int(answer)))
                except (TypeError, ValueError):
                    idx_single = 0
            elif isinstance(answer, str) and answer.strip() in options:
                idx_single = options.index(answer.strip())
            return {
                "kind": raw_kind,
                "qtype": "single",
                "badge": badge,
                "title": title,
                "prompt": eff_prompt,
                "options": options,
                "answer": idx_single,
                "explain": explain,
            }

        if (prompt or content_md) and isinstance(answer, str) and answer.strip():
            return {
                "kind": raw_kind,
                "qtype": "input",
                "badge": badge,
                "title": title,
                "prompt": prompt or content_md or title,
                "answer": answer.strip(),
                "explain": explain,
            }

        if raw_qtype == "self" and (prompt or content_md):
            return {
                "kind": raw_kind,
                "qtype": "self",
                "badge": badge,
                "title": title,
                "prompt": prompt or content_md,
                "explain": explain,
            }

        # Открытое практическое / SQL / кодовое задание без автопроверки рендерится через theory-блоки
        eff_text = content_md or prompt or title
        eff_blocks = blocks if blocks else [{"type": "p", "text": eff_text}]
        return {
            "kind": "theory",
            "badge": str(raw_step.get("badge") or ("Практика" if raw_kind == "practice" else badge)),
            "title": title,
            "blocks": eff_blocks,
            "contentMd": eff_text,
        }

    eff_text = content_md or prompt or title
    eff_blocks = blocks if blocks else [{"type": "p", "text": eff_text}]
    return {
        "kind": "theory",
        "badge": badge,
        "title": title,
        "blocks": eff_blocks,
        "contentMd": eff_text,
    }


def _build_adaptive_practice_bundle(
    *,
    topic_label: str,
    group_hint: str,
    requirements: list[dict[str, Any]],
    duration_min: int | None,
    topics: list[dict[str, Any]] | None,
    homework: dict[str, Any] | bool | None,
) -> dict[str, Any] | None:
    """Собирает адаптивный план занятия и опциональное ДЗ строго из данных нейросети (или возвращает None)."""
    raw_topics = [t for t in (topics or []) if isinstance(t, dict)] if isinstance(topics, list) else []
    hw_dict = (
        homework
        if isinstance(homework, dict) and any(str(v or "").strip() for v in homework.values())
        else None
    )
    if not raw_topics and hw_dict is None:
        return None

    primary = requirements[0] if requirements else None
    doc_title = (primary.get("docTitle") or "Материалы курса и кафедры") if primary else "Материалы курса и кафедры"
    section = (primary.get("section") or topic_label) if primary else topic_label
    grp_sfx = f" ({group_hint})" if group_hint else ""

    req_rubric = _normalize_rubric(primary.get("rubric") if primary else [])
    raw_fmt = str((primary.get("deliverableFormat") or "") if primary else "").strip()
    deliverable_format = raw_fmt or "Любой файл"
    rubric_list = list(req_rubric)
    rubric_summary = str((primary.get("rubricSummary") or "") if primary else "").strip() or _format_rubric_summary(rubric_list)

    topics_plan: list[dict[str, Any]] = []
    for idx, t_raw in enumerate(raw_topics[:16]):
        t_title = str(t_raw.get("title") or f"Тема {idx + 1}").strip() or f"Тема {idx + 1}"
        try:
            t_min = max(0, int(t_raw.get("minutes") or 0))
        except (TypeError, ValueError):
            t_min = 0
        t_summary = str(t_raw.get("summary") or t_raw.get("goal") or "").strip()
        t_content = str(t_raw.get("content_md") or t_raw.get("contentMd") or "").strip()
        step_badge = f"Этап {idx + 1}" + (f" · {t_min} мин" if t_min > 0 else "")

        steps_out: list[dict[str, Any]] = []
        raw_steps = t_raw.get("steps") if isinstance(t_raw.get("steps"), list) else []
        for st_idx, st_raw in enumerate(raw_steps):
            if isinstance(st_raw, dict):
                steps_out.append(
                    _normalize_adaptive_step(
                        st_raw,
                        default_kind="theory",
                        fallback_title=t_title if st_idx == 0 else f"Шаг {st_idx + 1} · {t_title}",
                        default_badge=step_badge if st_idx == 0 else "Практика",
                    )
                )

        if t_content and not any(st.get("kind") == "theory" for st in steps_out):
            steps_out.insert(
                0,
                _normalize_adaptive_step(
                    {"kind": "theory", "title": t_title, "badge": step_badge, "content_md": t_content},
                    default_kind="theory",
                    fallback_title=t_title,
                    default_badge=step_badge,
                ),
            )

        raw_quiz = t_raw.get("quiz") if isinstance(t_raw.get("quiz"), list) else t_raw.get("tests")
        if isinstance(raw_quiz, list):
            for q_idx, q_raw in enumerate(raw_quiz):
                if isinstance(q_raw, dict):
                    steps_out.append(
                        _normalize_adaptive_step(
                            q_raw,
                            default_kind="test",
                            fallback_title=str(q_raw.get("title") or f"Проверка понимания · {t_title}"),
                            default_badge=str(q_raw.get("badge") or f"Мини-тест {q_idx + 1}"),
                        )
                    )

        if not steps_out:
            steps_out.append(
                _normalize_adaptive_step(
                    {"kind": "theory", "title": t_title, "badge": step_badge, "content_md": t_summary or t_title},
                    default_kind="theory",
                    fallback_title=t_title,
                    default_badge=step_badge,
                )
            )

        entry: dict[str, Any] = {
            "title": t_title,
            "minutes": t_min,
            "isHomeworkDraft": False,
            "hidden": False,
            "steps": steps_out,
        }
        if t_summary:
            entry["summary"] = t_summary
        topics_plan.append(entry)

    try:
        req_dur = max(0, int(duration_min or 0))
    except (TypeError, ValueError):
        req_dur = 0

    sum_minutes = sum(int(t["minutes"]) for t in topics_plan)
    if req_dur > 0 and sum_minutes == 0 and topics_plan:
        base_m, rem_m = divmod(req_dur, len(topics_plan))
        for i, tp in enumerate(topics_plan):
            mins = base_m + (1 if i < rem_m else 0)
            tp["minutes"] = mins
            if tp.get("steps"):
                first_st = tp["steps"][0]
                if str(first_st.get("badge") or "") == f"Этап {i + 1}" and mins > 0:
                    first_st["badge"] = f"Этап {i + 1} · {mins} мин"
        total_plan_minutes = req_dur
    else:
        total_plan_minutes = sum_minutes if sum_minutes > 0 else req_dur

    has_hw = False
    homework_content_md = ""
    if hw_dict is not None:
        has_hw = True
        hw_rubric = _normalize_rubric(hw_dict.get("rubric")) or list(rubric_list)
        hw_rubric_text = (
            str(hw_dict.get("rubric_text") or hw_dict.get("rubricText") or "").strip()
            or _format_rubric_summary(hw_rubric)
            or rubric_summary
        )
        hw_fmt = (
            str(hw_dict.get("deliverable_format") or hw_dict.get("deliverableFormat") or "").strip()
            or deliverable_format
        )
        hw_title = str(hw_dict.get("title") or f"Домашнее задание: {topic_label}{grp_sfx}").strip()
        hw_dl = str(hw_dict.get("deadline") or "").strip()
        hw_hidden = bool(hw_dict.get("hidden")) if "hidden" in hw_dict else True
        hw_content = str(hw_dict.get("content_md") or hw_dict.get("contentMd") or "").strip()
        if not hw_content:
            hw_lines = [
                f"### {hw_title}",
                "",
                f"**Формат сдачи:** {hw_fmt}",
            ]
            if hw_rubric_text:
                hw_lines.append(f"**Критерии оценивания:** {hw_rubric_text}")
            hw_lines.append(f"**Дедлайн:** {hw_dl or 'не указан (задайте перед публикацией)'}")
            hw_content = "\n".join(hw_lines)

        hw_step = _normalize_adaptive_step(
            {
                "kind": "homework",
                "badge": f"ДЗ · Черновик{f' · {group_hint}' if group_hint else ''}",
                "title": hw_title,
                "contentMd": hw_content,
                "deliverableFormat": hw_fmt,
                "rubricText": hw_rubric_text,
                "rubric": hw_rubric,
                "deadline": hw_dl,
                "checkMode": hw_dict.get("check_mode") or hw_dict.get("checkMode") or "manual",
            },
            default_kind="homework",
            fallback_title=hw_title,
            default_badge="ДЗ",
        )
        topics_plan.append(
            {
                "title": hw_title,
                "minutes": 0,
                "isHomeworkDraft": True,
                "hidden": hw_hidden,
                "deliverableFormat": hw_fmt,
                "rubricText": hw_rubric_text,
                "rubric": hw_rubric,
                "steps": [hw_step],
            }
        )
        rubric_list = hw_rubric
        rubric_summary = hw_rubric_text
        deliverable_format = hw_fmt
        homework_content_md = hw_content

    return {
        "totalPlanMinutes": total_plan_minutes,
        "planTopicsCount": sum(1 for t in topics_plan if not t.get("isHomeworkDraft")),
        "hasHomeworkDraftTopic": has_hw,
        "rubric": rubric_list,
        "rubricText": rubric_summary,
        "deliverableFormat": deliverable_format,
        "docTitle": doc_title,
        "section": section,
        "topicsPlan": topics_plan,
        "homeworkContentMd": homework_content_md,
    }


def _materialize_topics_plan_steps(
    *,
    id_prefix: str,
    mod_id: str,
    mod_title: str,
    mod_sub: str,
    topics_plan: list[dict[str, Any]],
    start_topic_number: int,
    group_name: str = "",
    force_module_hidden: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str, str, str, str, int]:
    """Превращает topicsPlan в плоский список шагов templateSteps с отдельными topicId и скрытым черновиком ДЗ."""
    built_steps: list[dict[str, Any]] = []
    added_topics: list[dict[str, Any]] = []
    first_top_id = ""
    first_top_title = ""
    hw_top_id = ""
    hw_top_title = ""
    total_plan_minutes = 0

    for t_idx, t_spec in enumerate(topics_plan):
        if not isinstance(t_spec, dict):
            continue
        top_num = start_topic_number + t_idx
        top_id = f"{id_prefix}-t-{uuid.uuid4().hex[:6]}"
        top_title = str(t_spec.get("title") or f"Тема {top_num}").strip()
        is_hw_draft = bool(t_spec.get("isHomeworkDraft"))
        is_hidden = bool(t_spec.get("hidden")) if "hidden" in t_spec else is_hw_draft
        mins = int(t_spec.get("minutes") or 0)
        if not is_hw_draft and mins > 0:
            total_plan_minutes += mins

        if not first_top_id:
            first_top_id = top_id
            first_top_title = top_title
        if is_hw_draft:
            hw_top_id = top_id
            hw_top_title = top_title

        raw_steps = t_spec.get("steps") if isinstance(t_spec.get("steps"), list) else []
        if not raw_steps:
            raw_steps = [
                {
                    "kind": "homework" if is_hw_draft else "theory",
                    "title": top_title,
                    "contentMd": str(t_spec.get("contentMd") or top_title),
                    "deliverableFormat": t_spec.get("deliverableFormat") or "Любой файл",
                    "rubricText": t_spec.get("rubricText") or "",
                    "rubric": list(t_spec.get("rubric") or []),
                }
            ]

        for st_spec in raw_steps:
            if not isinstance(st_spec, dict):
                continue
            skind = str(st_spec.get("kind") or ("homework" if is_hw_draft else "theory")).strip()
            step_obj: dict[str, Any] = {
                "id": f"st-{uuid.uuid4().hex[:8]}",
                "kind": skind,
                "moduleId": mod_id,
                "module": mod_title,
                "moduleSubtitle": mod_sub,
                "topicId": top_id,
                "topicCode": f"№{top_num}",
                "topicTitle": top_title,
                "badge": str(st_spec.get("badge") or (f"ДЗ · Черновик{f' · {group_name}' if group_name else ''}" if is_hw_draft else f"Этап · {mins} мин" if mins else "Практика")),
                "title": str(st_spec.get("title") or top_title),
            }
            if force_module_hidden:
                step_obj["moduleHidden"] = True
            if is_hidden:
                step_obj["topicHidden"] = True
            if st_spec.get("blocks"):
                blocks = list(st_spec.get("blocks") or [])
                step_obj["blocks"] = blocks
                if not st_spec.get("contentMd"):
                    txt_parts = [str(b.get("text") or "") for b in blocks if isinstance(b, dict) and b.get("text")]
                    step_obj["contentMd"] = "\n\n".join(txt_parts).strip() or step_obj["title"]
            if st_spec.get("contentMd"):
                step_obj["contentMd"] = str(st_spec.get("contentMd"))
            for opt_key in ("qtype", "prompt", "options", "answer", "explain", "deliverableFormat", "checkMode", "rubricText", "rubric", "deadline"):
                if opt_key in st_spec and st_spec.get(opt_key) is not None:
                    step_obj[opt_key] = st_spec[opt_key]
            built_steps.append(step_obj)

        added_topics.append(
            {
                "topicId": top_id,
                "title": top_title,
                "number": top_num,
                "minutes": mins,
                "isHomeworkDraft": is_hw_draft,
                "hidden": is_hidden,
                "stepsCount": len(raw_steps),
            }
        )

    return built_steps, added_topics, first_top_id, first_top_title, hw_top_id, hw_top_title, total_plan_minutes


def _build_draft_payload(
    *,
    topic_label: str,
    group_hint: str,
    requirements: list[dict[str, Any]],
    kind: str,
    duration_min: int | None = None,
    topics: list[dict[str, Any]] | None = None,
    homework: dict[str, Any] | bool | None = None,
) -> dict[str, Any]:
    primary = requirements[0] if requirements else None
    doc_title = primary["docTitle"] if primary else "Материалы курса и кафедры"
    section = primary["section"] if primary else topic_label
    rubric_list = _normalize_rubric(primary.get("rubric") if primary else [])
    rubric_summary = str((primary.get("rubricSummary") or "") if primary else "").strip() or _format_rubric_summary(rubric_list)
    deliverable_format = str((primary.get("deliverableFormat") or "") if primary else "").strip() or "Любой файл"
    items = (primary.get("items") or []) if primary else []

    grp_suffix = f" ({group_hint})" if group_hint else ""
    adaptive_bundle: dict[str, Any] | None = None
    if kind == "assignment":
        adaptive_bundle = _build_adaptive_practice_bundle(
            topic_label=topic_label,
            group_hint=group_hint,
            requirements=requirements,
            duration_min=duration_min,
            topics=topics,
            homework=homework,
        )
        step_title = f"Практика: {topic_label}{grp_suffix}"
        if adaptive_bundle is not None:
            b_mins = int(adaptive_bundle["totalPlanMinutes"] or 0)
            b_cnt = int(adaptive_bundle["planTopicsCount"] or 0)
            b_has_hw = bool(adaptive_bundle["hasHomeworkDraftTopic"])
            dur_part = f" ({b_mins} мин)" if b_mins > 0 else ""
            hw_part = " + черновик ДЗ" if b_has_hw else ""
            topic_title = f"Практика{dur_part}{hw_part}: {topic_label}"
            rubric_summary = str(adaptive_bundle["rubricText"] or rubric_summary)
            rubric_list = list(adaptive_bundle["rubric"] or rubric_list)
            deliverable_format = str(adaptive_bundle["deliverableFormat"] or deliverable_format)
            hdr_bits = []
            if b_mins > 0:
                hdr_bits.append(f"на {b_mins} мин")
            if b_cnt > 0:
                hdr_bits.append(f"{b_cnt} {_plural_ru(b_cnt, 'тема', 'темы', 'тем')}")
            hdr_meta = f" ({', '.join(hdr_bits)})" if hdr_bits else ""
            lines = [f"### План практики{hdr_meta} · {topic_label}"]
            if primary:
                lines.append(f"**Источник требований:** {doc_title} — раздел «{section}»")
            if deliverable_format:
                lines.append(f"**Формат сдачи:** {deliverable_format}")
            if rubric_summary:
                lines.append(f"**Шкала оценивания:** {rubric_summary}")
            plan_num = 0
            for t in adaptive_bundle["topicsPlan"]:
                if t.get("isHomeworkDraft"):
                    continue
                plan_num += 1
                mins_tag = f" ({t['minutes']} мин)" if int(t.get("minutes") or 0) > 0 else ""
                lines.append(f"\n#### {plan_num}. {t['title']}{mins_tag}")
                if t.get("summary"):
                    lines.append(str(t["summary"]).strip())
                for st in t.get("steps") or []:
                    if not isinstance(st, dict):
                        continue
                    st_title = str(st.get("title") or "").strip()
                    st_body = str(st.get("contentMd") or st.get("prompt") or "").strip()
                    if st_title and st_title != t.get("title"):
                        lines.append(f"**{st_title}**")
                    if st_body and st_body != str(t.get("summary") or "").strip():
                        lines.append(st_body)
            if adaptive_bundle.get("homeworkContentMd"):
                lines.extend(["", "---", "", adaptive_bundle["homeworkContentMd"]])
        else:
            topic_title = f"{topic_label}{grp_suffix}"
            lines = [f"**Практическое задание по теме «{topic_label}»{grp_suffix}.**"]
            if primary:
                lines.append(f"**Источник требований:** {doc_title} — раздел «{section}».")
            if deliverable_format:
                lines.append(f"**Формат сдачи:** {deliverable_format}")
            if rubric_summary:
                lines.append(f"**Шкала оценивания:** {rubric_summary}")
            if items:
                lines.append("\n**Требования к выполнению:**")
                for idx, it in enumerate(items, start=1):
                    lines.append(f"{idx}. {it}")
            elif primary and primary.get("excerpt"):
                lines.append("\n" + str(primary["excerpt"]))
    else:
        step_title = f"Требования и практикум: {topic_label}{grp_suffix}"
        topic_title = f"{topic_label}: требования и практика"
        lines = [
            f"**Источник требований:** {doc_title} — раздел «{section}».",
        ]
        if deliverable_format:
            lines.append(f"**Формат сдачи:** {deliverable_format}")
        if rubric_summary:
            lines.append(f"**Шкала оценивания:** {rubric_summary}")
        if items:
            lines.append("\n**Требования к выполнению:**")
            for idx, it in enumerate(items, start=1):
                lines.append(f"{idx}. {it}")
        elif primary and primary.get("excerpt"):
            lines.append("\n" + str(primary["excerpt"]))

    payload_out: dict[str, Any] = {
        "topicTitle": topic_title,
        "stepTitle": step_title,
        "materialTitle": f"Требования к практике «{topic_label}» ({section})",
        "contentMd": "\n".join(lines).strip(),
        "rubricText": rubric_summary,
        "rubric": rubric_list,
        "deliverableFormat": deliverable_format or "Любой файл",
        "checkMode": "manual",
        "docTitle": doc_title,
        "section": section,
    }
    if adaptive_bundle is not None:
        payload_out["totalPlanMinutes"] = adaptive_bundle["totalPlanMinutes"]
        payload_out["planTopicsCount"] = adaptive_bundle["planTopicsCount"]
        payload_out["hasHomeworkDraftTopic"] = adaptive_bundle["hasHomeworkDraftTopic"]
        payload_out["topicsPlan"] = adaptive_bundle["topicsPlan"]
    elif kind == "assignment":
        try:
            clean_dur = max(0, int(duration_min or 0))
        except (TypeError, ValueError):
            clean_dur = 0
        payload_out["totalPlanMinutes"] = clean_dur
        payload_out["planTopicsCount"] = 0
        payload_out["hasHomeworkDraftTopic"] = False
        payload_out["topicsPlan"] = []
    return payload_out


def build_search_enrichment_proposal(
    *,
    store: TeacherAgentStore,
    owner_id: str,
    query: str,
    requirements: list[dict[str, Any]],
    rag_results: list[dict[str, Any]],
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Умный гейт для @поиск: решает, нужно ли предлагать дополнить свой курс (НЕ всегда)."""
    own_courses = store.list_courses(owner_id=owner_id)
    if not own_courses:
        return None, {"shouldPropose": False, "reason": "no_own_courses", "score": 0.0}

    low = _norm_low(query)
    if _DEADLINE_ONLY_RE.search(low) and not _REQUIREMENTS_HINT_RE.search(low):
        return None, {"shouldPropose": False, "reason": "metadata_only_query", "score": 0.0}

    curricular_kinds = {"material", "course", "homework", "task", "code", "theory"}
    curricular_hits = [r for r in (rag_results or []) if str(r.get("kind") or "") in curricular_kinds]
    if not requirements and not curricular_hits:
        return None, {"shouldPropose": False, "reason": "no_relevant_findings", "score": 0.0}

    if not requirements and rag_results and str(rag_results[0].get("kind") or "") in {"tutor", "schedule"}:
        return None, {"shouldPropose": False, "reason": "non_curricular_query", "score": 0.0}

    ranked_own = rank_own_courses_for_query(
        store=store,
        owner_id=owner_id,
        query=query,
        requirements=requirements,
        rag_results=rag_results,
        allow_materials_only=True,
    )
    if not ranked_own or ranked_own[0]["score"] < 1.2:
        top_score = ranked_own[0]["score"] if ranked_own else 0.0
        return None, {"shouldPropose": False, "reason": "low_course_relevance", "score": top_score}

    top_c = ranked_own[0]
    top_cid = top_c["courseId"]

    has_external_source = (
        bool(requirements and str(requirements[0].get("courseId") or "") != top_cid)
        or (
            not requirements
            and any(str(r.get("courseId") or "") and str(r.get("courseId") or "") != top_cid for r in curricular_hits[:2])
        )
    )
    has_program_gap = bool(
        requirements
        and (top_c["bestTopicScore"] < 1.5 or not top_c["bestTopicHasHomework"])
    )
    all_local_saturated = (
        not has_external_source
        and top_c["bestTopicScore"] >= 1.5
        and top_c["bestTopicHasHomework"]
        and top_c["hasMatchingMaterial"]
    )
    if all_local_saturated:
        return None, {"shouldPropose": False, "reason": "already_covered", "score": 0.0}

    prop_score = 0.0
    if has_external_source:
        prop_score += 3.0
    if has_program_gap:
        prop_score += 2.5
    if _REQUIREMENTS_HINT_RE.search(low):
        prop_score += 1.0
    if not has_external_source and not has_program_gap:
        prop_score -= 1.0

    if prop_score < 2.5:
        return None, {"shouldPropose": False, "reason": "insufficient_signal", "score": round(prop_score, 2)}

    known_groups = [g for c in own_courses for g in (c.get("groups") or [])]
    group_hint = extract_group_from_query(query, known_groups)
    topic_label = extract_topic_from_query(query, group_hint)
    draft_content = _build_draft_payload(
        topic_label=topic_label,
        group_hint=group_hint,
        requirements=requirements,
        kind="search_enrichment",
    )

    why_parts = []
    if has_program_gap:
        why_parts.append(f"в курсе «{top_c['title']}» ещё нет практического шага по теме «{topic_label}»")
    if has_external_source:
        why_parts.append("найдены полезные материалы и требования из смежного/кафедрального курса")
    why_text = "; ".join(why_parts) if why_parts else top_c["recommendationReason"]

    proposal = {
        "kind": "search_enrichment",
        "title": "Хотите ли вы дополнить свой курс?",
        "subtitle": f"Умный подбор: {why_text}. Выберите курс, модуль и формат изменения.",
        "topic": topic_label,
        "groupName": group_hint,
        "defaultAction": "supplement_existing",
        "allowCreateNewCourse": False,
        "allowSupplementExisting": True,
        "allowMaterialsOnly": True,
        "ownCoursesOnly": True,
        "recommendedCourseId": top_c["courseId"],
        "recommendedModuleId": top_c["recommendedModuleId"],
        "recommendedMode": top_c["recommendedMode"],
        "recommendedTopicId": top_c["recommendedTopicId"],
        "recommendationReason": top_c["recommendationReason"],
        "courses": ranked_own,
        "draftContent": draft_content,
    }
    return proposal, {"shouldPropose": True, "reason": "gap_or_enrichment_opportunity", "score": round(prop_score, 2)}


def build_assignment_proposal(
    *,
    store: TeacherAgentStore,
    owner_id: str,
    query: str,
    course_query: str = "",
    duration_min: int | None = None,
    topics: list[dict[str, Any]] | None = None,
    homework: dict[str, Any] | bool | None = None,
) -> dict[str, Any]:
    """Формирует предложение для @задание: новый курс или дополнить существующий (ТОЛЬКО свои курсы)."""
    clean_q = _norm(query)
    requirements, scope_label = extract_requirements_for_query(
        store=store,
        owner_id=owner_id,
        query=clean_q,
        scope="department",
        limit=2,
    )
    own_courses = store.list_courses(owner_id=owner_id)
    known_groups = [g for c in own_courses for g in (c.get("groups") or [])]
    group_hint = extract_group_from_query(clean_q, known_groups)
    topic_label = extract_topic_from_query(clean_q, group_hint)

    ranked_own = rank_own_courses_for_query(
        store=store,
        owner_id=owner_id,
        query=clean_q,
        requirements=requirements,
        course_query=course_query,
        allow_materials_only=False,
    )

    draft_content = _build_draft_payload(
        topic_label=topic_label,
        group_hint=group_hint,
        requirements=requirements,
        kind="assignment",
        duration_min=duration_min,
        topics=topics,
        homework=homework,
    )

    tp_list = draft_content.get("topicsPlan") or []
    plan_cnt = int(draft_content.get("planTopicsCount") or 0)
    plan_mins = int(draft_content.get("totalPlanMinutes") or 0)
    has_hw_draft = bool(draft_content.get("hasHomeworkDraftTopic"))
    has_multi = len(tp_list) > 0

    if has_multi:
        plan_parts: list[str] = []
        if plan_cnt > 0:
            plan_parts.append(f"{plan_cnt} {_plural_ru(plan_cnt, 'тема', 'темы', 'тем')} плана")
        if plan_mins > 0:
            plan_parts.append(f"{plan_mins} мин")
        plan_desc = " · ".join(plan_parts) if plan_parts else "материалы занятия"
        hw_desc = " и 1 скрытая тема-черновик ДЗ с критериями" if has_hw_draft else ""
    else:
        plan_desc = f"практическое задание по теме «{topic_label}»"
        hw_desc = ""

    for item in ranked_own:
        item["recommendedMode"] = "new_topic"
        item["recommendedTopicId"] = ""
        mods = item.get("modules") or []
        rec_mod = next((m for m in mods if m.get("id") == item.get("recommendedModuleId")), mods[0] if mods else None)
        rec_mod_title = (rec_mod.get("title") if isinstance(rec_mod, dict) else None) or "Основы курса"
        if has_multi:
            item["recommendationReason"] = f"В модуль «{rec_mod_title}» будут добавлены {plan_desc}{hw_desc}."
        else:
            item["recommendationReason"] = f"В модуль «{rec_mod_title}» будет добавлена новая тема с практикой по «{topic_label}»."

    top_c = ranked_own[0] if ranked_own else None
    default_action = "supplement_existing" if (top_c and top_c["score"] >= 2.0) else "create_new_course"

    matched_lesson: dict[str, Any] | None = None
    rec_cid_for_sched = top_c["courseId"] if top_c else None
    sched_candidates = store.list_schedule(
        course_id=rec_cid_for_sched,
        include_cancelled=False,
        owner_id=owner_id,
    )
    if not sched_candidates and rec_cid_for_sched:
        sched_candidates = store.list_schedule(include_cancelled=False, owner_id=owner_id)
    grp_vars_low = {v.lower() for v in _group_variants(group_hint)} if group_hint else set()
    chosen_lesson = None
    if sched_candidates:
        if grp_vars_low:
            chosen_lesson = next(
                (l for l in sched_candidates if str(l.get("groupName") or "").strip().lower() in grp_vars_low),
                None,
            )
        if chosen_lesson is None:
            chosen_lesson = sched_candidates[0]
    if chosen_lesson is not None:
        matched_lesson = {
            "id": str(chosen_lesson.get("id") or ""),
            "courseId": str(chosen_lesson.get("courseId") or ""),
            "courseTitle": str(chosen_lesson.get("courseTitle") or ""),
            "groupName": str(chosen_lesson.get("groupName") or ""),
            "dateIso": str(chosen_lesson.get("dateIso") or ""),
            "startTime": str(chosen_lesson.get("startTime") or ""),
            "endTime": str(chosen_lesson.get("endTime") or ""),
            "durationMin": int(chosen_lesson.get("durationMin") or 90),
            "room": str(chosen_lesson.get("room") or ""),
            "topic": str(chosen_lesson.get("topic") or ""),
        }

    ref_subj = (top_c["subject"] if top_c and top_c.get("subject") else "") or "Информатика и БД"
    ref_cat = (top_c["categoryPath"] if top_c and top_c.get("categoryPath") else "") or store.DEFAULT_DB_CATEGORY_PATH
    suggested_new_course = {
        "title": f"Практикум: {topic_label}" if not group_hint else f"{topic_label} · {group_hint}",
        "subject": ref_subj,
        "categoryPath": ref_cat,
        "groups": [group_hint] if group_hint else [],
        "moduleTitle": f"Модуль 1 · {topic_label}",
        "topicTitle": draft_content["topicTitle"],
    }

    grp_phrase = f" для группы {group_hint}" if group_hint else ""
    if has_multi:
        base_summary = f"Подготовил адаптивный план практики по теме «{topic_label}»: {plan_desc}{hw_desc}{grp_phrase}"
        prop_title = "Куда добавить план практики?" if not has_hw_draft else "Куда добавить план практики и черновик ДЗ?"
        prop_subtitle = f"{plan_desc}{hw_desc}."
        default_rec_reason = f"Будет создан новый курс ({plan_desc}{hw_desc})."
    else:
        base_summary = f"Подготовил практику по теме «{topic_label}»{grp_phrase}"
        prop_title = "Куда добавить практическое задание?"
        prop_subtitle = f"Новая тема с практикой по «{topic_label}»{grp_phrase}."
        default_rec_reason = f"Будет создан новый курс с практикой по теме «{topic_label}»."

    if top_c:
        summary = f"{base_summary}. Можно создать новый курс или добавить в ваш курс (рекомендую «{top_c['title']}»)."
    else:
        summary = f"{base_summary}. Своих курсов пока нет — предлагаю создать новый курс."

    proposal = {
        "kind": "assignment",
        "title": prop_title,
        "subtitle": prop_subtitle,
        "topic": topic_label,
        "groupName": group_hint,
        "defaultAction": default_action,
        "allowCreateNewCourse": True,
        "allowSupplementExisting": True,
        "allowMaterialsOnly": False,
        "ownCoursesOnly": True,
        "recommendedCourseId": top_c["courseId"] if top_c else "",
        "recommendedModuleId": top_c["recommendedModuleId"] if top_c else "",
        "recommendedMode": "new_topic",
        "recommendedTopicId": "",
        "recommendationReason": top_c["recommendationReason"] if top_c else default_rec_reason,
        "courses": ranked_own,
        "suggestedNewCourse": suggested_new_course,
        "draftContent": draft_content,
    }
    return {
        "ok": True,
        "query": clean_q,
        "summary": summary,
        "requirements": requirements,
        "searchScopeLabel": scope_label,
        "matchedLesson": matched_lesson,
        "proposal": proposal,
    }


def apply_course_proposal(
    *,
    store: TeacherAgentStore,
    owner_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Применяет выбранное размещение (новый курс, новая тема, расширение темы или материалы)."""
    action = str(payload.get("action") or "supplement_existing").strip()
    proposal_kind = str(payload.get("proposalKind") or "assignment").strip()
    group_name = str(payload.get("groupName") or "").strip()
    topic_title = str(payload.get("topicTitle") or "Практическое занятие").strip() or "Практическое занятие"
    step_title = str(payload.get("stepTitle") or f"Практика: {topic_title}").strip() or f"Практика: {topic_title}"
    content_md = str(payload.get("contentMd") or "").strip() or f"Выполните практическое задание по теме «{topic_title}»."
    rubric_text = str(payload.get("rubricText") or "").strip()
    deliverable_format = str(payload.get("deliverableFormat") or "Любой файл").strip() or "Любой файл"
    check_mode = "auto" if str(payload.get("checkMode") or "manual").strip().lower() == "auto" else "manual"
    doc_title = str(payload.get("docTitle") or "Материалы курса").strip() or "Материалы курса"
    section = str(payload.get("section") or topic_title).strip() or topic_title

    raw_topics_plan = payload.get("topicsPlan")
    topics_plan = [t for t in raw_topics_plan if isinstance(t, dict)] if isinstance(raw_topics_plan, list) else []

    if action == "create_new_course":
        course_title = str(payload.get("newCourseTitle") or "").strip() or f"Практикум: {topic_title}"
        subject = str(payload.get("subject") or "Информатика и БД").strip()
        category_path = str(payload.get("categoryPath") or store.DEFAULT_DB_CATEGORY_PATH).strip()
        mod_title = str(payload.get("moduleTitle") or f"Основы · {topic_title}").strip() or "Модуль 1"
        cid = f"crs-{uuid.uuid4().hex[:6]}"
        mod_id = f"{cid}-m1"
        groups = [group_name] if group_name else []
        if topics_plan:
            plan_prefix_mins = sum(int(t.get("minutes") or 0) for t in topics_plan if not t.get("isHomeworkDraft"))
            has_hw_in_plan = any(bool(t.get("isHomeworkDraft")) for t in topics_plan)
            mod_sub_text = (f"План практики ({plan_prefix_mins} мин)" if plan_prefix_mins > 0 else "План практики") + (
                " и черновик ДЗ" if has_hw_in_plan else ""
            )
            steps, added_topics, first_top_id, first_top_title, hw_top_id, hw_top_title, plan_mins = _materialize_topics_plan_steps(
                id_prefix=cid,
                mod_id=mod_id,
                mod_title=mod_title,
                mod_sub=mod_sub_text,
                topics_plan=topics_plan,
                start_topic_number=1,
                group_name=group_name,
            )
            plan_cnt = len([t for t in added_topics if not t["isHomeworkDraft"]])
            eff_mins = plan_mins or plan_prefix_mins
            mins_note = f" на {eff_mins} мин" if eff_mins > 0 else ""
            hw_note = " и 1 скрытая тема-черновик ДЗ с критериями" if hw_top_id else ""
            hw_desc_note = " и черновик ДЗ с критериями" if hw_top_id else ""
            topics_noun = _plural_ru(plan_cnt, "тема", "темы", "тем")
            created = store.create_course(
                course_id=cid,
                title=course_title,
                description=f"План практики ({plan_cnt} {topics_noun}{mins_note}){hw_desc_note}" + (f" для {group_name}" if group_name else "") + ".",
                subject=subject,
                category_path=category_path,
                is_published=True,
                groups=groups,
                owner_id=owner_id,
                template_steps=steps,
            )
            return {
                "ok": True,
                "action": "create_new_course",
                "placementMode": "new_topic",
                "course": created,
                "courseId": created["id"],
                "courseTitle": created["title"],
                "moduleId": mod_id,
                "moduleTitle": mod_title,
                "topicId": first_top_id,
                "topicTitle": first_top_title,
                "homeworkTopicId": hw_top_id,
                "homeworkTopicTitle": hw_top_title,
                "addedTopics": added_topics,
                "totalPlanMinutes": plan_mins,
                "stepTitle": step_title,
                "groupName": group_name or ((created.get("groups") or [""])[0]),
                "addedStepId": steps[-1]["id"] if steps else "",
                "tab": "program",
                "summary": (
                    f"Создан новый курс «{created['title']}» с модулем «{mod_title}»: "
                    f"добавлено {plan_cnt} {topics_noun} плана{mins_note}{hw_note}."
                ),
            }

        top_id = f"{cid}-t1"
        steps = [
            {
                "id": f"{cid}-theory-1",
                "kind": "theory",
                "moduleId": mod_id,
                "module": mod_title,
                "moduleSubtitle": f"Практический блок по теме «{topic_title}»",
                "topicId": top_id,
                "topicCode": "№1",
                "topicTitle": topic_title,
                "badge": "Теория · Введение",
                "title": f"Введение и схема: {topic_title}",
                "blocks": [
                    {"type": "p", "text": f"Краткая памятка и цели практики по теме «{topic_title}»."}
                ],
                "contentMd": f"Краткая памятка и цели практики по теме «{topic_title}».",
            },
            {
                "id": f"{cid}-hw-1",
                "kind": "homework",
                "moduleId": mod_id,
                "module": mod_title,
                "moduleSubtitle": f"Практический блок по теме «{topic_title}»",
                "topicId": top_id,
                "topicCode": "№1",
                "topicTitle": topic_title,
                "badge": f"Практика{f' · {group_name}' if group_name else ''}",
                "title": step_title,
                "deliverableFormat": deliverable_format,
                "checkMode": check_mode,
                "rubricText": rubric_text,
                "contentMd": content_md,
            },
        ]
        created = store.create_course(
            course_id=cid,
            title=course_title,
            description=f"Курс и практические задания по теме «{topic_title}»" + (f" для {group_name}" if group_name else "") + ".",
            subject=subject,
            category_path=category_path,
            is_published=True,
            groups=groups,
            owner_id=owner_id,
            template_steps=steps,
        )
        return {
            "ok": True,
            "action": "create_new_course",
            "placementMode": "new_topic",
            "course": created,
            "courseId": created["id"],
            "courseTitle": created["title"],
            "moduleId": mod_id,
            "moduleTitle": mod_title,
            "topicId": top_id,
            "topicTitle": topic_title,
            "stepTitle": step_title,
            "groupName": group_name or ((created.get("groups") or [""])[0]),
            "addedStepId": steps[1]["id"],
            "tab": "program",
            "summary": f"Создан новый курс «{created['title']}» с модулем «{mod_title}» и практикой «{step_title}».",
        }

    if action != "supplement_existing":
        raise ValueError(f"Неизвестное действие: {action}")

    course_id = str(payload.get("courseId") or "").strip()
    if not course_id:
        raise ValueError("Укажите курс для дополнения.")
    course = store.check_course_access(owner_id, course_id)

    placement_mode = str(payload.get("placementMode") or "new_topic").strip()
    if placement_mode not in {"new_topic", "extend_topic", "materials_only"}:
        raise ValueError(f"Недопустимый режим размещения: {placement_mode}")
    if proposal_kind == "assignment" and placement_mode == "materials_only":
        raise ValueError("Для @задание используйте «Новая тема» или «Расширить тему».")

    if placement_mode == "materials_only":
        mat_title = str(payload.get("materialTitle") or step_title).strip() or step_title
        mat = store.add_material(
            course_id=course_id,
            doc_id=f"{course_id}-ai-{uuid.uuid4().hex[:6]}",
            doc_title=doc_title,
            section=section,
            title=mat_title,
            content_md=content_md,
            deliverable_format=deliverable_format,
            rubric=list(payload.get("rubric") or []),
            priority=8,
        )
        updated_course = store.get_course(course_id) or course
        return {
            "ok": True,
            "action": "supplement_existing",
            "placementMode": "materials_only",
            "course": updated_course,
            "courseId": course_id,
            "courseTitle": updated_course["title"],
            "groupName": group_name or ((updated_course.get("groups") or [""])[0]),
            "material": mat,
            "topicId": "",
            "tab": "materials",
            "summary": f"Материал «{mat['title']}» добавлен в раздел «Материалы» курса «{updated_course['title']}».",
        }

    steps = list(course.get("templateSteps") or [])
    hierarchy = extract_course_hierarchy(steps)
    req_mod_id = str(payload.get("moduleId") or "").strip()

    if placement_mode == "new_topic":
        target_mod = next((m for m in hierarchy if m["id"] == req_mod_id), None)
        if target_mod is None and req_mod_id not in {"", "__new_module__"} and hierarchy:
            target_mod = hierarchy[0]
        if target_mod is not None:
            mod_id = target_mod["id"]
            mod_title = target_mod["title"]
            mod_sub = target_mod.get("subtitle") or ""
        else:
            mod_id = f"{course_id}-m-{uuid.uuid4().hex[:5]}"
            mod_title = str(payload.get("moduleTitle") or "Практический модуль").strip() or "Практический модуль"
            mod_sub = "Практика и задания"

        total_topics = sum(len(m.get("topics") or []) for m in hierarchy)
        mod_topic_ids = {t["id"] for t in (target_mod.get("topics") or [])} if target_mod else set()
        insert_pos = len(steps)
        if target_mod is not None:
            for idx in range(len(steps) - 1, -1, -1):
                st = steps[idx]
                if not isinstance(st, dict):
                    continue
                if str(st.get("moduleId") or "") == mod_id or str(st.get("topicId") or "") in mod_topic_ids:
                    insert_pos = idx + 1
                    break

        if topics_plan:
            mod_is_hidden = bool(target_mod is not None and target_mod.get("hidden"))
            built_steps, added_topics, first_top_id, first_top_title, hw_top_id, hw_top_title, plan_mins = _materialize_topics_plan_steps(
                id_prefix=course_id,
                mod_id=mod_id,
                mod_title=mod_title,
                mod_sub=mod_sub,
                topics_plan=topics_plan,
                start_topic_number=total_topics + 1,
                group_name=group_name,
                force_module_hidden=mod_is_hidden,
            )
            new_steps = steps[:insert_pos] + built_steps + steps[insert_pos:]
            updated_course = store.update_course_steps(course_id, owner_id, new_steps)
            plan_cnt = len([t for t in added_topics if not t["isHomeworkDraft"]])
            topics_noun = _plural_ru(plan_cnt, "тема", "темы", "тем")
            mins_note = f" на {plan_mins} мин" if plan_mins > 0 else ""
            hw_note = " и 1 скрытая тема-черновик ДЗ с критериями" if hw_top_id else ""
            return {
                "ok": True,
                "action": "supplement_existing",
                "placementMode": "new_topic",
                "course": updated_course,
                "courseId": course_id,
                "courseTitle": updated_course["title"],
                "moduleId": mod_id,
                "moduleTitle": mod_title,
                "topicId": first_top_id,
                "topicTitle": first_top_title,
                "homeworkTopicId": hw_top_id,
                "homeworkTopicTitle": hw_top_title,
                "addedTopics": added_topics,
                "totalPlanMinutes": plan_mins,
                "stepTitle": step_title,
                "groupName": group_name or ((updated_course.get("groups") or [""])[0]),
                "addedStepId": built_steps[-1]["id"] if built_steps else "",
                "tab": "program",
                "summary": (
                    f"В курс «{updated_course['title']}» (модуль «{mod_title}») добавлено "
                    f"{plan_cnt} {topics_noun} плана{mins_note}{hw_note}."
                ),
            }

        top_id = f"{course_id}-t-{uuid.uuid4().hex[:6]}"
        top_code = f"№{total_topics + 1}"
        new_step = {
            "id": f"st-{uuid.uuid4().hex[:8]}",
            "kind": "homework",
            "moduleId": mod_id,
            "module": mod_title,
            "moduleSubtitle": mod_sub,
            "topicId": top_id,
            "topicCode": top_code,
            "topicTitle": topic_title,
            "badge": f"Практика{f' · {group_name}' if group_name else ''}",
            "title": step_title,
            "deliverableFormat": deliverable_format,
            "checkMode": check_mode,
            "rubricText": rubric_text,
            "contentMd": content_md,
        }
        if target_mod is not None and target_mod.get("hidden"):
            new_step["moduleHidden"] = True

        new_steps = steps[:insert_pos] + [new_step] + steps[insert_pos:]
        updated_course = store.update_course_steps(course_id, owner_id, new_steps)
        return {
            "ok": True,
            "action": "supplement_existing",
            "placementMode": "new_topic",
            "course": updated_course,
            "courseId": course_id,
            "courseTitle": updated_course["title"],
            "moduleId": mod_id,
            "moduleTitle": mod_title,
            "topicId": top_id,
            "topicTitle": topic_title,
            "stepTitle": step_title,
            "groupName": group_name or ((updated_course.get("groups") or [""])[0]),
            "addedStepId": new_step["id"],
            "tab": "program",
            "summary": f"В курс «{updated_course['title']}» (модуль «{mod_title}») добавлена новая тема «{topic_title}».",
        }

    # placement_mode == "extend_topic"
    req_topic_id = str(payload.get("topicId") or "").strip()
    target_mod = next((m for m in hierarchy if m["id"] == req_mod_id), None)
    target_topic = None
    for m in hierarchy:
        for t in m.get("topics") or []:
            if req_topic_id and t["id"] == req_topic_id:
                target_topic = t
                target_mod = m
                break
        if target_topic is not None:
            break
    if target_topic is None and target_mod is not None and target_mod.get("topics"):
        target_topic = target_mod["topics"][0]
    if target_topic is None:
        raise ValueError("В выбранном модуле нет тем для расширения — выберите «Новая тема».")

    sample_step = (target_topic.get("steps") or [{}])[0]
    mod_id = str(sample_step.get("moduleId") or (target_mod["id"] if target_mod else ""))
    mod_title = str(sample_step.get("module") or (target_mod["title"] if target_mod else "Основы курса"))
    mod_sub = str(sample_step.get("moduleSubtitle") or (target_mod.get("subtitle") if target_mod else "") or "")
    top_id = str(target_topic["id"])
    top_title = str(target_topic["title"])
    top_code = str(sample_step.get("topicCode") or f"№{target_topic.get('number') or 1}")

    new_step = {
        "id": f"st-{uuid.uuid4().hex[:8]}",
        "kind": "homework",
        "moduleId": mod_id,
        "module": mod_title,
        "moduleSubtitle": mod_sub,
        "topicId": top_id,
        "topicCode": top_code,
        "topicTitle": top_title,
        "badge": f"Практика{f' · {group_name}' if group_name else ''}",
        "title": step_title,
        "deliverableFormat": deliverable_format,
        "checkMode": check_mode,
        "rubricText": rubric_text,
        "contentMd": content_md,
    }
    if target_mod and target_mod.get("hidden"):
        new_step["moduleHidden"] = True
    if target_topic.get("hidden"):
        new_step["topicHidden"] = True

    target_step_ids = {id(s) for s in (target_topic.get("steps") or [])}
    insert_pos = len(steps)
    for idx in range(len(steps) - 1, -1, -1):
        st = steps[idx]
        if id(st) in target_step_ids or (isinstance(st, dict) and str(st.get("topicId") or "") == top_id):
            insert_pos = idx + 1
            break

    new_steps = steps[:insert_pos] + [new_step] + steps[insert_pos:]
    updated_course = store.update_course_steps(course_id, owner_id, new_steps)
    return {
        "ok": True,
        "action": "supplement_existing",
        "placementMode": "extend_topic",
        "course": updated_course,
        "courseId": course_id,
        "courseTitle": updated_course["title"],
        "moduleId": mod_id,
        "moduleTitle": mod_title,
        "topicId": top_id,
        "topicTitle": top_title,
        "stepTitle": step_title,
        "groupName": group_name or ((updated_course.get("groups") or [""])[0]),
        "addedStepId": new_step["id"],
        "tab": "program",
        "summary": f"Тема «{top_title}» (модуль «{mod_title}») в курсе «{updated_course['title']}» расширена шагом «{step_title}».",
    }


_PUBLISH_ASSIGNMENT_VERB_RE = re.compile(
    r"\b(?:опублику\w*|публик\w*|открой\w*|раскрой\w*)\b",
    re.IGNORECASE,
)
_PUBLISH_ASSIGNMENT_TARGET_RE = re.compile(
    r"(?:задан\w*|практик\w*|дз\b|домашн\w*|лабораторн\w*|работ\w*|это|эту|тем\w*|модул\w*)",
    re.IGNORECASE,
)
_PUB_DL_RU_RE = re.compile(
    r"\b(\d{2}\.\d{2}\.\d{4})(?:\s*(?:в|до|к)?\s*(\d{1,2}:\d{2}))?",
    re.IGNORECASE,
)
_PUB_DL_ISO_RE = re.compile(
    r"\b(\d{4}-\d{2}-\d{2})(?:[T\s](\d{1,2}:\d{2}))?",
    re.IGNORECASE,
)


def extract_publish_deadline_from_query(query: str) -> str:
    """Извлекает явные дату и время срока сдачи из фразы преподавателя без додумывания."""
    raw = str(query or "").strip()
    if not raw:
        return ""
    m_ru = _PUB_DL_RU_RE.search(raw)
    if m_ru:
        dt_s = m_ru.group(1)
        tm_s = m_ru.group(2)
        if tm_s and len(tm_s) == 4:
            tm_s = f"0{tm_s}"
        return f"{dt_s} {tm_s}".strip() if tm_s else dt_s
    m_iso = _PUB_DL_ISO_RE.search(raw)
    if m_iso:
        dt_s = m_iso.group(1)
        tm_s = m_iso.group(2)
        if tm_s and len(tm_s) == 4:
            tm_s = f"0{tm_s}"
        return f"{dt_s} {tm_s}".strip() if tm_s else dt_s
    return ""


def is_publish_assignment_query(
    message: str,
    *,
    active_draft_id: str | None = None,
) -> bool:
    """Определяет запрос преподавателя на публикацию/раскрытие задания для группы или курса."""
    if active_draft_id:
        return False
    low = _norm_low(message)
    if not low:
        return False
    if any(
        blk in low
        for blk in (
            "план и задание",
            "подготовь и опубликуй",
            "план занятия",
            "объявлен",
        )
    ):
        return False
    if not _PUBLISH_ASSIGNMENT_VERB_RE.search(low):
        return False
    if (
        _PUBLISH_ASSIGNMENT_TARGET_RE.search(low)
        or bool(extract_group_from_query(message))
        or bool(extract_publish_deadline_from_query(message))
    ):
        return True
    return False


def build_publish_assignment_proposal(
    store: TeacherAgentStore,
    owner_id: str,
    query: str = "",
    *,
    group_name: str | None = None,
    course_id: str | None = None,
    module_id: str | None = None,
    topic_id: str | None = None,
    deadline: str | None = None,
    content_md: str | None = None,
    title: str | None = None,
    session_memory: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Собирает предложение публикации задания: сначала ищет в памяти чата, затем предлагает курс, модуль и скрытые темы."""
    del module_id, topic_id
    parsed_dl = str(deadline or "").strip() or extract_publish_deadline_from_query(query)
    override_md = str(content_md or "").strip()
    override_title = str(title or "").strip()
    all_own = store.list_courses(owner_id=owner_id)
    known_groups = [g for c in all_own for g in (c.get("groups") or [])]
    applied_mem = session_memory.get("appliedPractice") if isinstance(session_memory, dict) else None
    eff_group = str(group_name or "").strip() or extract_group_from_query(query, known_groups)
    if not eff_group and isinstance(applied_mem, dict):
        eff_group = str(applied_mem.get("groupName") or "").strip()
    group_vars = {v.lower() for v in _group_variants(eff_group)} if eff_group else set()
    q_low = _norm_low(query)

    courses_out: list[dict[str, Any]] = []
    hier_by_cid: dict[str, list[dict[str, Any]]] = {}
    course_by_id: dict[str, dict[str, Any]] = {}

    for c in all_own:
        cid = str(c["id"])
        course_by_id[cid] = c
        c_title = str(c.get("title") or "Курс").strip()
        c_groups = [str(g).strip() for g in (c.get("groups") or []) if str(g).strip()]
        c_groups_low = {g.lower() for g in c_groups}
        raw_mods = extract_course_hierarchy(c.get("templateSteps") or [])
        hier_by_cid[cid] = raw_mods

        mods_out: list[dict[str, Any]] = []
        course_hidden_count = 0
        course_hidden_mod_count = 0
        for m in raw_mods:
            m_hidden = bool(m.get("hidden"))
            if m_hidden:
                course_hidden_mod_count += 1
            topics_out: list[dict[str, Any]] = []
            hidden_topics: list[dict[str, Any]] = []
            for t in m.get("topics") or []:
                t_hidden = bool(t.get("hidden"))
                eff_hidden = m_hidden or t_hidden
                t_obj = {
                    "id": str(t.get("id") or ""),
                    "number": int(t.get("number") or 1),
                    "title": str(t.get("title") or "Без названия"),
                    "stepsCount": len(t.get("steps") or []),
                    "hidden": t_hidden,
                    "moduleHidden": m_hidden,
                    "effectiveHidden": eff_hidden,
                }
                topics_out.append(t_obj)
                if eff_hidden:
                    hidden_topics.append(t_obj)
            course_hidden_count += len(hidden_topics)
            mods_out.append({
                "id": str(m.get("id") or ""),
                "number": int(m.get("number") or 1),
                "title": str(m.get("title") or "Модуль"),
                "subtitle": str(m.get("subtitle") or ""),
                "hidden": m_hidden,
                "topics": topics_out,
                "hiddenTopics": hidden_topics,
                "hiddenCount": len(hidden_topics),
                "totalTopics": len(topics_out),
            })

        group_matched = bool(group_vars and any(gv in c_groups_low for gv in group_vars))
        score = 0.0
        if group_matched:
            score += 5.0
        if course_id and cid == str(course_id).strip():
            score += 3.0
        if c_title and _norm_low(c_title) in q_low:
            score += 3.0
        if course_hidden_count > 0:
            score += 2.0

        rec_mod = next((m for m in mods_out if m["hiddenCount"] > 0 or m["hidden"]), mods_out[0] if mods_out else None)
        rec_top = (rec_mod["hiddenTopics"][0] if (rec_mod and rec_mod["hiddenTopics"]) else None)

        courses_out.append({
            "courseId": cid,
            "title": c_title,
            "subject": str(c.get("subject") or ""),
            "groups": c_groups,
            "isPublished": bool(c.get("isPublished", True)),
            "modules": mods_out,
            "hiddenCount": course_hidden_count,
            "hiddenModuleCount": course_hidden_mod_count,
            "recommendedModuleId": rec_mod["id"] if rec_mod else "",
            "recommendedTopicId": rec_top["id"] if rec_top else "",
            "groupMatched": group_matched,
            "score": round(score, 2),
        })

    courses_out.sort(key=lambda item: (-item["score"], -item["hiddenCount"], item["title"]))
    rec_course_id = courses_out[0]["courseId"] if courses_out else ""
    total_hidden = sum(c["hiddenCount"] for c in courses_out)

    # 1. Проверяем память текущего чата (appliedPractice или proposedPractice)
    memory_target: dict[str, Any] | None = None
    if isinstance(applied_mem, dict) and applied_mem.get("courseId"):
        mem_cid = str(applied_mem.get("courseId") or "").strip()
        mem_course = next((c for c in courses_out if c["courseId"] == mem_cid), None)
        if mem_course is not None:
            mem_tid = str(applied_mem.get("homeworkTopicId") or applied_mem.get("topicId") or "").strip()
            mem_mid = str(applied_mem.get("moduleId") or "").strip()
            found_mod = None
            found_top = None
            for m in mem_course["modules"]:
                for t in m["topics"]:
                    if mem_tid and t["id"] == mem_tid:
                        found_mod = m
                        found_top = t
                        break
                if found_top is not None:
                    break
            if found_top is None and mem_mid:
                found_mod = next((m for m in mem_course["modules"] if m["id"] == mem_mid), None)
                if found_mod and found_mod["topics"]:
                    found_top = found_mod["topics"][-1]
            if found_mod is not None and found_top is not None:
                raw_c = course_by_id[mem_cid]
                c_groups_low = {str(g).strip().lower() for g in (raw_c.get("groups") or [])}
                grp_attached = (not group_vars) or any(gv in c_groups_low for gv in group_vars)
                already_vis = (not found_top["effectiveHidden"]) and bool(raw_c.get("isPublished", True)) and grp_attached
                top_steps = [
                    s
                    for s in (raw_c.get("templateSteps") or [])
                    if isinstance(s, dict) and str(s.get("topicId") or "") == found_top["id"]
                ]
                hw_step = next((s for s in top_steps if str(s.get("kind") or "") == "homework"), top_steps[0] if top_steps else {})
                eff_top_title = override_title or found_top["title"]
                eff_step_title = override_title or str(applied_mem.get("stepTitle") or hw_step.get("title") or found_top["title"])
                eff_md = override_md or str(hw_step.get("contentMd") or eff_step_title).strip()
                eff_dl = parsed_dl or str(hw_step.get("deadline") or "")
                memory_target = {
                    "source": "applied_practice",
                    "courseId": mem_cid,
                    "courseTitle": mem_course["title"],
                    "moduleId": found_mod["id"],
                    "moduleNumber": found_mod["number"],
                    "moduleTitle": found_mod["title"],
                    "moduleHidden": found_mod["hidden"],
                    "topicId": found_top["id"],
                    "topicNumber": found_top["number"],
                    "topicTitle": eff_top_title,
                    "topicHidden": found_top["hidden"],
                    "effectiveHidden": found_top["effectiveHidden"],
                    "stepTitle": eff_step_title,
                    "contentMd": eff_md,
                    "rubricText": str(hw_step.get("rubricText") or ""),
                    "deliverableFormat": str(hw_step.get("deliverableFormat") or ""),
                    "deadline": eff_dl,
                    "coursePublished": mem_course["isPublished"],
                    "groupAttached": grp_attached,
                    "alreadyVisible": already_vis,
                }
                rec_course_id = mem_cid

    proposed_mem = session_memory.get("proposedPractice") if isinstance(session_memory, dict) else None
    if memory_target is None and isinstance(proposed_mem, dict) and (proposed_mem.get("draftContent") or proposed_mem.get("courseId")):
        prop_cid = str(proposed_mem.get("courseId") or "").strip()
        prop_course = next((c for c in courses_out if c["courseId"] == prop_cid), None) or (courses_out[0] if courses_out else None)
        if prop_course is not None:
            prop_mid = str(proposed_mem.get("moduleId") or prop_course.get("recommendedModuleId") or "").strip()
            found_mod = next((m for m in prop_course["modules"] if m["id"] == prop_mid), None) or (
                prop_course["modules"][0] if prop_course["modules"] else None
            )
            dc = proposed_mem.get("draftContent") if isinstance(proposed_mem.get("draftContent"), dict) else {}
            tp_list = dc.get("topicsPlan") if isinstance(dc.get("topicsPlan"), list) else []
            hw_tp = next((t for t in tp_list if isinstance(t, dict) and t.get("isHomeworkDraft")), None)
            hw_steps = (hw_tp or {}).get("steps") if isinstance((hw_tp or {}).get("steps"), list) else []
            hw_step0 = hw_steps[0] if (hw_steps and isinstance(hw_steps[0], dict)) else {}
            hw_title = override_title or str(
                (hw_tp or {}).get("title")
                or dc.get("stepTitle")
                or dc.get("topicTitle")
                or proposed_mem.get("topic")
                or "Практическое задание"
            ).strip()
            hw_md = override_md or str(hw_step0.get("contentMd") or dc.get("contentMd") or hw_title).strip()
            rubric_txt = str((hw_tp or {}).get("rubricText") or hw_step0.get("rubricText") or dc.get("rubricText") or "").strip()
            fmt_txt = str((hw_tp or {}).get("deliverableFormat") or hw_step0.get("deliverableFormat") or dc.get("deliverableFormat") or "").strip()
            dl_txt = parsed_dl or str(hw_step0.get("deadline") or "").strip()
            raw_c = course_by_id.get(prop_course["courseId"], {})
            c_groups_low = {str(g).strip().lower() for g in (raw_c.get("groups") or [])}
            grp_attached = (not group_vars) or any(gv in c_groups_low for gv in group_vars)
            memory_target = {
                "source": "proposed_practice",
                "proposalMessageId": str(proposed_mem.get("messageId") or ""),
                "courseId": prop_course["courseId"],
                "courseTitle": prop_course["title"],
                "moduleId": found_mod["id"] if found_mod else "",
                "moduleNumber": found_mod["number"] if found_mod else 1,
                "moduleTitle": found_mod["title"] if found_mod else "Модуль 1",
                "moduleHidden": bool(found_mod.get("hidden")) if found_mod else False,
                "topicId": "",
                "topicNumber": (len((found_mod or {}).get("topics") or []) + 1),
                "topicTitle": hw_title,
                "topicHidden": True,
                "effectiveHidden": True,
                "stepTitle": hw_title,
                "contentMd": hw_md,
                "rubricText": rubric_txt,
                "deliverableFormat": fmt_txt,
                "deadline": dl_txt,
                "coursePublished": prop_course["isPublished"],
                "groupAttached": grp_attached,
                "alreadyVisible": False,
            }
            rec_course_id = prop_course["courseId"]

    grp_part = f" для {eff_group}" if eff_group else ""
    if memory_target is not None:
        mode = "memory_found"
        if memory_target.get("source") == "proposed_practice":
            summary = (
                f"Нашёл подготовленное в этом чате задание «{memory_target['topicTitle']}» "
                f"для курса «{memory_target['courseTitle']}» (модуль «{memory_target['moduleTitle']}»). "
                f"Проверьте параметры в предпросмотре и подтвердите публикацию{grp_part}."
            )
        else:
            status_note = "сейчас скрыто от участников" if memory_target["effectiveHidden"] else "доступно к публикации"
            summary = (
                f"Нашёл в памяти чата: тема «{memory_target['topicTitle']}» в курсе «{memory_target['courseTitle']}» "
                f"(модуль «{memory_target['moduleTitle']}», {status_note}). "
                f"Подтвердите публикацию{grp_part} или выберите другую скрытую тему."
            )
        subtitle = f"Из памяти этого чата · подтвердите публикацию{grp_part} или выберите другое задание"
    elif total_hidden > 0:
        mode = "select_hidden"
        summary = (
            f"Не нашёл в памяти этого чата, какое именно задание опубликовать{grp_part}. "
            "Выберите ваш курс, модуль и скрытую тему ниже."
        )
        subtitle = f"Уточните курс, модуль и скрытое задание{grp_part}"
    else:
        mode = "select_hidden"
        summary = (
            f"Не нашёл в памяти этого чата задание для публикации{grp_part}, а среди ваших курсов сейчас нет скрытых тем или модулей. "
            f"Создать новое задание{grp_part}?"
        )
        subtitle = f"Скрытых заданий не найдено — можно создать новое задание{grp_part}"

    return {
        "ok": True,
        "summary": summary,
        "publishProposal": {
            "kind": "publish_assignment",
            "mode": mode,
            "groupName": eff_group,
            "query": query,
            "title": f"Публикация задания{grp_part}",
            "subtitle": subtitle,
            "deadline": (memory_target or {}).get("deadline") or parsed_dl,
            "memoryTarget": memory_target,
            "recommendedCourseId": rec_course_id,
            "courses": courses_out,
            "totalHiddenCount": total_hidden,
            "offerCreate": total_hidden == 0,
        },
    }


def apply_publish_assignment(
    store: TeacherAgentStore,
    owner_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Открывает (публикует) выбранный модуль или тему курса, либо добавляет подготовленное задание и фиксирует ID публикации."""
    course_id = str(payload.get("courseId") or "").strip()
    if not course_id:
        raise ValueError("Не выбран курс для публикации задания.")
    course = store.get_course(course_id)
    if course is None:
        raise LookupError(f"Курс «{course_id}» не найден.")
    if course["ownerId"] != owner_id:
        raise PermissionError("Нет прав на изменение чужого курса.")

    scope = "module" if str(payload.get("scope") or "").strip().lower() == "module" else "topic"
    req_mod_id = str(payload.get("moduleId") or "").strip()
    req_topic_id = str(payload.get("topicId") or "").strip()
    group_name = str(payload.get("groupName") or "").strip()
    req_deadline = str(payload.get("deadline") or "").strip()
    req_title = str(payload.get("title") or "").strip()
    req_content_md = str(payload.get("contentMd") or "").strip()
    proposal_draft = payload.get("proposalDraft") if isinstance(payload.get("proposalDraft"), dict) else None

    steps = [dict(s) if isinstance(s, dict) else s for s in (course.get("templateSteps") or [])]
    mods = extract_course_hierarchy(steps)
    target_mod: dict[str, Any] | None = None
    target_topic: dict[str, Any] | None = None
    new_steps: list[dict[str, Any]] = []

    if scope == "topic" and not req_topic_id and proposal_draft is not None:
        target_mod = next((m for m in mods if req_mod_id and m["id"] == req_mod_id), None) or (mods[0] if mods else None)
        mod_id = str((target_mod or {}).get("id") or f"{course_id}-m-{uuid.uuid4().hex[:5]}")
        mod_title = str((target_mod or {}).get("title") or "Практический модуль").strip()
        mod_sub = str((target_mod or {}).get("subtitle") or "Практика и задания").strip()
        total_topics = sum(len(m.get("topics") or []) for m in mods)
        tp_list = proposal_draft.get("topicsPlan") if isinstance(proposal_draft.get("topicsPlan"), list) else []
        hw_tp = next((t for t in tp_list if isinstance(t, dict) and t.get("isHomeworkDraft")), None)
        hw_steps = (hw_tp or {}).get("steps") if isinstance((hw_tp or {}).get("steps"), list) else []
        hw_step0 = hw_steps[0] if (hw_steps and isinstance(hw_steps[0], dict)) else {}

        hw_title = req_title or str(
            (hw_tp or {}).get("title")
            or proposal_draft.get("stepTitle")
            or proposal_draft.get("topicTitle")
            or "Практическое задание"
        ).strip()
        hw_md = req_content_md or str(hw_step0.get("contentMd") or proposal_draft.get("contentMd") or hw_title).strip()
        hw_fmt = str((hw_tp or {}).get("deliverableFormat") or hw_step0.get("deliverableFormat") or proposal_draft.get("deliverableFormat") or "Любой файл").strip()
        hw_rubric_txt = str((hw_tp or {}).get("rubricText") or hw_step0.get("rubricText") or proposal_draft.get("rubricText") or "").strip()
        hw_rubric = list((hw_tp or {}).get("rubric") or hw_step0.get("rubric") or proposal_draft.get("rubric") or [])
        eff_dl = req_deadline or str(hw_step0.get("deadline") or "").strip()

        top_id = f"{course_id}-t-{uuid.uuid4().hex[:6]}"
        new_step: dict[str, Any] = {
            "id": f"st-{uuid.uuid4().hex[:8]}",
            "kind": "homework",
            "moduleId": mod_id,
            "module": mod_title,
            "moduleSubtitle": mod_sub,
            "topicId": top_id,
            "topicCode": f"№{total_topics + 1}",
            "topicTitle": hw_title,
            "badge": f"Задание{f' · {group_name}' if group_name else ''}",
            "title": str(hw_step0.get("title") or hw_title),
            "deliverableFormat": hw_fmt,
            "checkMode": str(hw_step0.get("checkMode") or proposal_draft.get("checkMode") or "manual"),
            "rubricText": hw_rubric_txt,
            "rubric": hw_rubric,
            "contentMd": hw_md,
        }
        if eff_dl:
            new_step["deadline"] = eff_dl

        mod_topic_ids = {t["id"] for t in (target_mod.get("topics") or [])} if target_mod else set()
        insert_pos = len(steps)
        if target_mod is not None:
            for idx in range(len(steps) - 1, -1, -1):
                st = steps[idx]
                if not isinstance(st, dict):
                    continue
                if str(st.get("moduleId") or "") == mod_id or str(st.get("topicId") or "") in mod_topic_ids:
                    insert_pos = idx + 1
                    break
        new_steps = [dict(s) for s in steps[:insert_pos] if isinstance(s, dict)] + [new_step] + [dict(s) for s in steps[insert_pos:] if isinstance(s, dict)]
        target_mod = {"id": mod_id, "number": (target_mod or {}).get("number") or 1, "title": mod_title, "hidden": False}
        target_topic = {"id": top_id, "number": total_topics + 1, "title": hw_title, "steps": [new_step]}
    else:
        if scope == "topic" and req_topic_id:
            for m in mods:
                for t in m.get("topics") or []:
                    if t["id"] == req_topic_id:
                        target_mod = m
                        target_topic = t
                        break
                if target_topic is not None:
                    break
            if target_topic is None:
                raise LookupError("Выбранная тема в курсе не найдена.")
        else:
            target_mod = next((m for m in mods if m["id"] == req_mod_id), None) if req_mod_id else (mods[0] if mods else None)
            if target_mod is None:
                raise LookupError("Выбранный модуль в курсе не найден.")
            if scope == "topic":
                hidden_first = next((t for t in (target_mod.get("topics") or []) if t.get("hidden") or target_mod.get("hidden")), None)
                target_topic = hidden_first or ((target_mod.get("topics") or [None])[0])
                if target_topic is None:
                    raise LookupError("В выбранном модуле нет тем для публикации.")

        assert target_mod is not None
        mod_step_refs: set[int] = set()
        target_topic_step_refs: set[int] = set()
        for t in target_mod.get("topics") or []:
            is_target_top = target_topic is not None and t["id"] == target_topic["id"]
            for st in t.get("steps") or []:
                mod_step_refs.add(id(st))
                if is_target_top:
                    target_topic_step_refs.add(id(st))

        mod_was_hidden = bool(target_mod.get("hidden"))
        raw_steps = list(course.get("templateSteps") or [])
        for raw_st in raw_steps:
            if not isinstance(raw_st, dict):
                continue
            copy_st = dict(raw_st)
            st_ptr = id(raw_st)
            st_tid = str(copy_st.get("topicId") or "").strip()
            st_mid = str(copy_st.get("moduleId") or "").strip()
            in_mod = st_ptr in mod_step_refs or (bool(req_mod_id) and st_mid == target_mod["id"])
            in_top = target_topic is not None and (st_ptr in target_topic_step_refs or st_tid == target_topic["id"])

            if scope == "module":
                if in_mod:
                    copy_st.pop("moduleHidden", None)
                    copy_st.pop("topicHidden", None)
            else:
                if in_top:
                    copy_st.pop("moduleHidden", None)
                    copy_st.pop("topicHidden", None)
                    if str(copy_st.get("kind") or "") == "homework" or len(target_topic.get("steps") or []) <= 1:
                        if req_deadline:
                            copy_st["deadline"] = req_deadline
                        if req_content_md:
                            copy_st["contentMd"] = req_content_md
                        if req_title:
                            copy_st["title"] = req_title
                            copy_st["topicTitle"] = req_title
                elif mod_was_hidden and in_mod:
                    # При публикации одной темы внутри скрытого модуля раскрываем контейнер модуля,
                    # но сохраняем скрытие на соседних темах этого модуля.
                    copy_st.pop("moduleHidden", None)
                    copy_st["topicHidden"] = True
            new_steps.append(copy_st)

    updated_course = store.update_course_steps(course_id, owner_id, new_steps)

    existing_groups = list(updated_course.get("groups") or [])
    next_groups: list[str] | None = None
    if group_name:
        group_vars = {v.lower() for v in _group_variants(group_name)}
        if not any(str(g).strip().lower() in group_vars for g in existing_groups):
            next_groups = existing_groups + [group_name]

    if not bool(updated_course.get("isPublished", True)) or next_groups is not None:
        updated_course = store.update_course(
            course_id,
            owner_id,
            is_published=True,
            groups=next_groups,
        )

    assert target_mod is not None
    mod_title = str(target_mod.get("title") or f"Модуль {target_mod.get('number') or 1}")
    top_title = req_title or (str(target_topic.get("title") or mod_title) if target_topic else mod_title)
    top_id = str(target_topic.get("id") or "") if target_topic else ""
    eff_group_out = group_name or ((updated_course.get("groups") or [""])[0])

    top_steps = [
        s for s in (updated_course.get("templateSteps") or [])
        if isinstance(s, dict) and (str(s.get("topicId") or "") == top_id if top_id else str(s.get("moduleId") or "") == str(target_mod.get("id") or ""))
    ]
    pub_step = next((s for s in top_steps if str(s.get("kind") or "") == "homework"), top_steps[0] if top_steps else {})
    pub_content_md = req_content_md or str(pub_step.get("contentMd") or top_title).strip()
    pub_deadline = req_deadline or str(pub_step.get("deadline") or "").strip() or None
    pub, was_dup = store.record_course_topic_publication(
        owner_id=owner_id,
        course_id=course_id,
        group_name=eff_group_out,
        topic_id=top_id or str(target_mod.get("id") or "module"),
        title=top_title,
        content_md=pub_content_md,
        deadline=pub_deadline,
    )
    course_url = f"/tutor#tutor-courses?course={course_id}" + (f"&topic={top_id}" if top_id else "")

    grp_part = f" для {group_name}" if group_name else ""
    if scope == "module":
        summary = f"Модуль «{mod_title}» открыт для участников в курсе «{updated_course['title']}»{grp_part}. ID публикации: {pub['id']}."
    else:
        summary = f"Задание «{top_title}» (модуль «{mod_title}») открыто для участников в курсе «{updated_course['title']}»{grp_part}. ID публикации: {pub['id']}."

    return {
        "ok": True,
        "course": updated_course,
        "courseId": course_id,
        "courseTitle": updated_course["title"],
        "moduleId": str(target_mod.get("id") or ""),
        "moduleTitle": mod_title,
        "topicId": top_id,
        "topicTitle": top_title,
        "scope": scope,
        "groupName": eff_group_out,
        "publicationId": pub["id"],
        "publication": pub,
        "wasDuplicate": was_dup,
        "courseUrl": course_url,
        "tab": "program",
        "summary": summary,
    }


_ANN_RU_MONTH_NUMS: dict[str, int] = {
    "январ": 1, "феврал": 2, "март": 3, "апрел": 4, "ма": 5, "июн": 6,
    "июл": 7, "август": 8, "сентябр": 9, "октябр": 10, "ноябр": 11, "декабр": 12,
}

_ANN_GROUP_STOPWORDS = frozenset({
    "по", "про", "о", "об", "на", "до", "в", "во", "от", "к", "ко", "у", "за", "с", "со",
    "что", "нужно", "надо", "всех", "студентов", "студентам", "завтра", "сегодня", "теме", "тему",
    "практике", "практику", "заданию", "задание", "занятию", "занятие", "пару", "паре",
})

_ANN_GROUP_CODE_RE = re.compile(
    r"(?<![А-ЯЁA-Z0-9\-])([А-ЯЁA-Z]{1,4}(?:-[А-ЯЁA-Z]{1,4})*-\d{1,3})(?![А-ЯЁA-Z0-9\-])",
    re.IGNORECASE,
)


def is_announcement_query(text: str) -> bool:
    """Определяет запрос преподавателя на подготовку объявления для группы."""
    low = _norm_low(text)
    if not low:
        return False
    if "объявлен" in low:
        return True
    if any(k in low for k in ("оповест", "уведом", "предупред")) and (
        "групп" in low or "студент" in low or bool(_ANN_GROUP_CODE_RE.search(text or ""))
    ):
        return True
    return False


def _display_group_name_ru(group_name: str) -> str:
    raw = str(group_name or "").strip()
    if not raw:
        return ""
    up = raw.upper().replace("Ё", "Е")
    if up == "ИС-21":
        return "З-Б-ИВТ-23"
    if up == "ПИ-22":
        return "Б-ПИ-22"
    return raw


def extract_requested_group_from_query(
    query: str,
    known_groups: list[str] | tuple[str, ...] = (),
) -> str:
    """Извлекает запрошенную группу с учётом границ токенов, чтобы ИС-210 не совпало с ИС-21."""
    clean = _norm(query)
    norm_q = clean.upper().replace("Ё", "Е")
    if not norm_q:
        return ""

    candidates: list[tuple[str, str]] = []
    seen_u: set[str] = set()
    for g in known_groups:
        raw_g = str(g or "").strip()
        ug = raw_g.upper().replace("Ё", "Е")
        if ug and ug not in seen_u:
            seen_u.add(ug)
            candidates.append((ug, raw_g))
    for alias_key in _GROUP_ALIAS_MAP:
        uk = alias_key.upper().replace("Ё", "Е")
        if uk not in seen_u:
            seen_u.add(uk)
            candidates.append((uk, alias_key))
    candidates.sort(key=lambda item: -len(item[0]))

    for ug, label in candidates:
        pat = rf"(?<![А-ЯЁA-Z0-9\-]){re.escape(ug)}(?![А-ЯЁA-Z0-9\-])"
        if re.search(pat, norm_q):
            return label

    phrase_m = re.search(
        r"(?:для\s+групп[ые]|у\s+групп[ые]|групп[еыуа])\s+[«\"']?([А-ЯЁA-Zа-яёa-z0-9][А-ЯЁA-Zа-яёa-z0-9\-]{1,24})[»\"']?",
        clean,
        flags=re.IGNORECASE,
    )
    if phrase_m:
        cand = phrase_m.group(1).strip(" .,!?:;«»\"'")
        if cand and cand.lower().replace("ё", "е") not in _ANN_GROUP_STOPWORDS:
            return cand

    m = _ANN_GROUP_CODE_RE.search(clean)
    if m:
        return m.group(1).upper()

    for_m = re.search(
        r"(?:^|\s)для\s+([А-ЯЁA-Z]{1,6}-\d{1,4}(?:-[А-ЯЁA-Z0-9]{1,6})*)(?=$|[\s.,!?:;])",
        clean,
        flags=re.IGNORECASE,
    )
    if for_m:
        return for_m.group(1).upper()
    return ""


def _fmt_iso_date_ru(val: str) -> str:
    s = str(val or "").strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})(?:[T\s](\d{2}:\d{2}))?", s)
    if not m:
        return s
    base = f"{m.group(3)}.{m.group(2)}.{m.group(1)}"
    return f"{base} {m.group(4)}" if m.group(4) else base


def _parse_ru_month_date(day_str: str, mon_str: str, year_str: str | None, ref_year: int) -> str:
    low_m = mon_str.lower().replace("ё", "е")
    mon_num = 0
    for pref, num in _ANN_RU_MONTH_NUMS.items():
        if low_m.startswith(pref):
            mon_num = num
            break
    if not mon_num:
        return ""
    day = max(1, min(31, int(day_str)))
    year = int(year_str) if year_str else ref_year
    return f"{day:02d}.{mon_num:02d}.{year:04d}"


def _extract_announcement_dates(query: str, *, stand_now_iso: str = "") -> tuple[str, str]:
    """Извлекает (event_date, deadline) из запроса преподавателя без додумывания."""
    clean = _norm(query)
    if not clean:
        return "", ""

    from datetime import date as _date, timedelta as _td

    ref_year = 2026
    stand_date: _date | None = None
    if stand_now_iso:
        try:
            stand_date = _date.fromisoformat(str(stand_now_iso)[:10])
            ref_year = stand_date.year
        except ValueError:
            stand_date = None

    event_date = ""
    deadline = ""

    dl_pat = re.compile(
        r"(?:срок(?:\s+сдачи)?(?:\s+до)?|дедлайн(?:\s+до)?|сдать\s+до|сдача\s+до|\bдо)\s*"
        r"(?:(\d{2}\.\d{2}\.\d{4})|(\d{4}-\d{2}-\d{2})|(\d{1,2})\s+([а-яё]{3,10})(?:\s+(\d{4}))?)"
        r"(?:\s*(?:в|до)?\s*(\d{2}:\d{2}))?",
        re.IGNORECASE,
    )
    occupied: list[tuple[int, int]] = []
    for m in dl_pat.finditer(clean):
        if m.group(1):
            d_str = m.group(1)
        elif m.group(2):
            d_str = _fmt_iso_date_ru(m.group(2))
        else:
            d_str = _parse_ru_month_date(m.group(3), m.group(4), m.group(5), ref_year)
        if not d_str:
            continue
        t_str = m.group(6) or ""
        deadline = f"до {d_str}" + (f" {t_str}" if t_str else "")
        occupied.append((m.start(), m.end()))
        break

    ev_pat = re.compile(
        r"(?:(\d{2}\.\d{2}\.\d{4})|(\d{4}-\d{2}-\d{2})|(\d{1,2})\s+([а-яё]{3,10})(?:\s+(\d{4}))?)"
        r"(?:\s*(?:в|на|с)?\s*(\d{2}:\d{2})(?:\s*[–-]\s*(\d{2}:\d{2}))?)?",
        re.IGNORECASE,
    )
    for m in ev_pat.finditer(clean):
        if any(not (m.end() <= s or m.start() >= e) for s, e in occupied):
            continue
        if m.group(1):
            d_str = m.group(1)
        elif m.group(2):
            d_str = _fmt_iso_date_ru(m.group(2))
        else:
            d_str = _parse_ru_month_date(m.group(3), m.group(4), m.group(5), ref_year)
        if not d_str:
            continue
        t1 = m.group(6) or ""
        t2 = m.group(7) or ""
        time_part = f"{t1}–{t2}" if (t1 and t2) else t1
        event_date = f"{d_str} {time_part}".strip()
        break

    if not event_date and stand_date is not None:
        low_q = _norm_low(clean)
        t_m = re.search(r"\b(?:в|на)\s*(\d{2}:\d{2})\b", low_q)
        t_sfx = f" {t_m.group(1)}" if t_m else ""
        if "сегодн" in low_q:
            event_date = f"{stand_date.strftime('%d.%m.%Y')}{t_sfx}"
        elif "завтра" in low_q:
            tmr = stand_date + _td(days=1)
            event_date = f"{tmr.strftime('%d.%m.%Y')}{t_sfx}"

    return event_date, deadline


def _extract_announcement_topic(
    query: str,
    requested_group: str = "",
    event_date: str = "",
    deadline: str = "",
) -> str:
    clean = _norm(query)
    if not clean:
        return ""
    work = clean
    work = re.sub(
        r"^(?:сделай|напиши|подготовь|создай|составь|сформируй|отправь|опубликуй|разошли)\s+",
        "",
        work,
        flags=re.IGNORECASE,
    ).strip()
    work = re.sub(
        r"^(?:объявление|оповещение|уведомление)\b\s*",
        "",
        work,
        flags=re.IGNORECASE,
    ).strip()
    work = re.sub(
        r"^(?:оповести|уведоми|предупреди)\s+",
        "",
        work,
        flags=re.IGNORECASE,
    ).strip()
    if requested_group:
        esc_g = re.escape(requested_group)
        work = re.sub(
            rf"(?:^|\s)(?:для\s+группы|у\s+группы|группе|группы|для|у)\s+[«\"']?{esc_g}[»\"']?(?=$|[\s.,!?:;])",
            " ",
            work,
            flags=re.IGNORECASE,
        )
        work = re.sub(
            rf"(?<![А-ЯЁA-Z0-9\-]){esc_g}(?![А-ЯЁA-Z0-9\-])",
            " ",
            work,
            flags=re.IGNORECASE,
        )
    work = re.sub(
        r"(?:срок(?:\s+сдачи)?(?:\s+до)?|дедлайн(?:\s+до)?|сдать\s+до|сдача\s+до|\bдо)\s*"
        r"(?:\d{2}\.\d{2}\.\d{4}|\d{4}-\d{2}-\d{2}|\d{1,2}\s+[а-яё]{3,10}(?:\s+\d{4})?)"
        r"(?:\s*(?:в|до)?\s*\d{2}:\d{2})?",
        " ",
        work,
        flags=re.IGNORECASE,
    )
    work = re.sub(
        r"(?:\bна|\bв)?\s*(?:\d{2}\.\d{2}\.\d{4}|\d{4}-\d{2}-\d{2}|\d{1,2}\s+[а-яё]{3,10}(?:\s+\d{4})?)"
        r"(?:\s*(?:в|на|с)?\s*\d{2}:\d{2}(?:\s*[–-]\s*\d{2}:\d{2})?)?",
        " ",
        work,
        flags=re.IGNORECASE,
    )
    if deadline:
        work = work.replace(deadline, " ")
    if event_date:
        work = work.replace(event_date, " ")
    work = re.sub(r"\s+", " ", work).strip(" .,!?:;-")
    work = re.sub(r"^(?:о|об|про|по|на\s+тему)\s+", "", work, flags=re.IGNORECASE).strip(" .,!?:;-")
    if not work or len(work) < 2:
        return ""
    if work.lower().replace("ё", "е") in {"группе", "студентам", "всем"}:
        return ""
    return work[0].upper() + work[1:]


def compose_announcement_text(
    *,
    display_group: str,
    topic: str,
    event_date: str = "",
    deadline: str = "",
    details: str = "",
) -> str:
    """Формирует чистый текст объявления без выдуманных дат/сроков."""
    grp = str(display_group or "").strip()
    lines = [f"Объявление для группы {grp}" if grp else "Объявление"]
    if str(topic or "").strip():
        lines.append(f"Тема: {str(topic).strip()}")
    if str(event_date or "").strip():
        lines.append(f"Дата: {str(event_date).strip()}")
    if str(deadline or "").strip():
        lines.append(f"Срок: {str(deadline).strip()}")
    if str(details or "").strip():
        lines.append("")
        lines.append(str(details).strip())
    return "\n".join(lines)


def build_announcement_proposal(
    store: TeacherAgentStore,
    owner_id: str,
    query: str = "",
    *,
    group_name: str | None = None,
    course_id: str | None = None,
    topic: str | None = None,
    event_date: str | None = None,
    deadline: str | None = None,
    stand_now_iso: str = "",
    session_memory: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Проверяет группу, находит подтверждённые дату/срок из расписания и курсов, готовит объявление с 3 каналами."""
    clean_q = _norm(query)
    q_low = _norm_low(clean_q)
    own_courses = store.list_courses(owner_id=owner_id)
    lessons = store.list_schedule(include_cancelled=False, owner_id=owner_id)
    applied_mem = session_memory.get("appliedPractice") if isinstance(session_memory, dict) else None

    raw_topic_stems = tokenize_topic_stems(clean_q, include_short_ascii=True)
    topic_stems = [
        st for st in raw_topic_stems
        if not any(pref in st for pref in ("объявлен", "оповест", "уведом", "предупред"))
    ]

    materials_by_cid: dict[str, list[dict[str, Any]]] = {}
    for c in own_courses:
        cid = str(c["id"])
        materials_by_cid[cid] = [
            m
            for m in store.list_materials(course_id=cid)
            if not m.get("isInjectionDoc") and not m.get("isConflictDoc")
        ]

    existing_groups: list[dict[str, Any]] = []
    seen_group_keys: set[str] = set()
    known_group_names: list[str] = []

    for c in own_courses:
        cid = str(c["id"])
        c_title = str(c.get("title") or "Курс").strip()
        mats = materials_by_cid.get(cid) or []
        steps = [s for s in (c.get("templateSteps") or []) if isinstance(s, dict)]

        for raw_g in (c.get("groups") or []):
            grp = str(raw_g or "").strip()
            if not grp:
                continue
            disp = _display_group_name_ru(grp)
            canon_key = f"{cid}::{disp.upper()}"
            if canon_key in seen_group_keys:
                continue
            seen_group_keys.add(canon_key)
            known_group_names.append(grp)
            if disp != grp:
                known_group_names.append(disp)

            g_vars = {v.lower() for v in _group_variants(grp)} | {disp.lower()}
            matching_lessons = [
                l
                for l in lessons
                if str(l.get("courseId") or "") == cid
                and (
                    str(l.get("groupName") or "").strip().lower() in g_vars
                    or _display_group_name_ru(str(l.get("groupName") or "")).lower() in g_vars
                )
            ]
            matching_lessons.sort(key=lambda l: (str(l.get("dateIso") or ""), str(l.get("startTime") or "")))
            picked_lesson = None
            if matching_lessons and topic_stems:
                for l in matching_lessons:
                    l_hay = _norm_low(f"{l.get('topic') or ''} {l.get('kind') or ''}")
                    if any(st in l_hay for st in topic_stems):
                        picked_lesson = l
                        break
            if picked_lesson is None and matching_lessons:
                picked_lesson = matching_lessons[0]

            next_lesson_date = ""
            next_lesson_topic = ""
            next_lesson_id = ""
            if picked_lesson:
                d_ru = _fmt_iso_date_ru(str(picked_lesson.get("dateIso") or ""))
                t_rng = f"{picked_lesson.get('startTime') or ''}–{picked_lesson.get('endTime') or ''}".strip("–")
                room_s = str(picked_lesson.get("room") or "").strip()
                next_lesson_date = " ".join(part for part in (d_ru, t_rng) if part)
                if room_s:
                    next_lesson_date = f"{next_lesson_date} ({room_s})" if next_lesson_date else room_s
                next_lesson_topic = str(picked_lesson.get("topic") or "").strip()
                next_lesson_id = str(picked_lesson.get("id") or "")

            confirmed_deadline = ""
            confirmed_deadline_source = ""
            for m in mats:
                m_dl = str(m.get("deadline") or "").strip()
                if not m_dl:
                    continue
                m_hay = _norm_low(f"{m.get('section') or ''} {m.get('title') or ''}")
                if not topic_stems or any(st in m_hay for st in topic_stems):
                    confirmed_deadline = _fmt_iso_date_ru(m_dl)
                    confirmed_deadline_source = f"{m.get('docTitle') or c_title} ({m.get('section') or ''})".strip()
                    break
            if not confirmed_deadline:
                for st in steps:
                    s_dl = str(st.get("deadline") or "").strip()
                    if not s_dl:
                        continue
                    s_hay = _norm_low(f"{st.get('topicTitle') or ''} {st.get('title') or ''}")
                    if not topic_stems or any(st in s_hay for st in topic_stems):
                        confirmed_deadline = _fmt_iso_date_ru(s_dl)
                        confirmed_deadline_source = f"Курс «{c_title}» ({st.get('title') or st.get('topicTitle') or 'Шаг'})"
                        break

            existing_groups.append({
                "key": f"{cid}::{grp}",
                "courseId": cid,
                "courseTitle": c_title,
                "groupName": grp,
                "displayName": disp,
                "nextLessonDate": next_lesson_date,
                "nextLessonTopic": next_lesson_topic,
                "nextLessonId": next_lesson_id,
                "confirmedDeadline": confirmed_deadline,
                "confirmedDeadlineSource": confirmed_deadline_source,
            })

    requested_group = str(group_name or "").strip() or extract_requested_group_from_query(clean_q, known_group_names)

    matched_candidates: list[dict[str, Any]] = []
    if requested_group:
        req_vars = {v.lower().replace("ё", "е") for v in _group_variants(requested_group)}
        req_disp = _display_group_name_ru(requested_group).lower().replace("ё", "е")
        if req_disp:
            req_vars.add(req_disp)
        for g_obj in existing_groups:
            cand_vars = {
                str(g_obj["groupName"]).lower().replace("ё", "е"),
                str(g_obj["displayName"]).lower().replace("ё", "е"),
            }
            if req_vars & cand_vars:
                matched_candidates.append(g_obj)

    selected_entry: dict[str, Any] | None = None
    if matched_candidates:
        if course_id:
            selected_entry = next((g for g in matched_candidates if g["courseId"] == str(course_id).strip()), None)
        if selected_entry is None and len(matched_candidates) > 1:
            for g in matched_candidates:
                if _norm_low(g["courseTitle"]) and _norm_low(g["courseTitle"]) in q_low:
                    selected_entry = g
                    break
        if selected_entry is None and len(matched_candidates) > 1 and topic_stems:
            best_g = matched_candidates[0]
            best_sc = -1
            for g in matched_candidates:
                sc = 0
                c_mats = materials_by_cid.get(g["courseId"]) or []
                for m in c_mats:
                    hay = _norm_low(f"{m.get('section') or ''} {m.get('title') or ''}")
                    sc += sum(1 for st in topic_stems if st in hay)
                if sc > best_sc:
                    best_sc = sc
                    best_g = g
            selected_entry = best_g
        if selected_entry is None:
            selected_entry = matched_candidates[0]

    if not existing_groups:
        group_status = "no_groups"
        group_error = "У вас пока нет курсов с учебными группами. Добавьте группу в разделе «Курсы»."
    elif requested_group and selected_entry is not None:
        group_status = "matched"
        group_error = ""
    elif requested_group and selected_entry is None:
        group_status = "not_found"
        group_error = f"Группа «{requested_group}» не найдена среди ваших учебных групп. Выберите группу из существующих ниже."
    else:
        group_status = "missing"
        if len(existing_groups) == 1:
            selected_entry = existing_groups[0]
            group_error = ""
        else:
            group_error = "Уточните, для какой группы подготовить объявление."

    parsed_date, parsed_deadline = _extract_announcement_dates(clean_q, stand_now_iso=stand_now_iso)
    eff_event_date = str(event_date or "").strip() or parsed_date
    eff_deadline = str(deadline or "").strip() or parsed_deadline

    extracted_topic = str(topic or "").strip() or _extract_announcement_topic(
        clean_q,
        requested_group=requested_group,
        event_date=parsed_date,
        deadline=parsed_deadline,
    )
    eff_topic = extracted_topic
    topic_source = "teacher" if extracted_topic else ""
    if not eff_topic and isinstance(applied_mem, dict):
        mem_topic = str(applied_mem.get("stepTitle") or applied_mem.get("topicTitle") or "").strip()
        if mem_topic:
            eff_topic = mem_topic
            topic_source = "memory"

    sources: list[dict[str, Any]] = []
    date_source = "teacher" if eff_event_date else ""
    date_source_label = "Указано преподавателем" if eff_event_date else ""
    deadline_source = "teacher" if eff_deadline else ""
    deadline_source_label = "Указано преподавателем" if eff_deadline else ""

    if selected_entry is not None:
        sel_cid = selected_entry["courseId"]
        sel_mats = materials_by_cid.get(sel_cid) or []
        matched_mat = None
        if topic_stems and sel_mats:
            best_m_sc = 0
            for m in sel_mats:
                hay = _norm_low(f"{m.get('section') or ''} {m.get('title') or ''}")
                sc = sum(1 for st in topic_stems if st in hay)
                if sc > best_m_sc:
                    best_m_sc = sc
                    matched_mat = m
        if matched_mat is not None:
            sources.append({
                "docId": matched_mat.get("docId") or f"course:{sel_cid}",
                "docTitle": matched_mat.get("docTitle") or selected_entry["courseTitle"],
                "section": matched_mat.get("section") or "",
                "title": matched_mat.get("title") or "",
            })
            if not eff_topic:
                eff_topic = str(matched_mat.get("title") or matched_mat.get("section") or "").strip()
                topic_source = "material"

        if not eff_event_date and selected_entry.get("nextLessonDate"):
            les_hay = _norm_low(selected_entry.get("nextLessonTopic") or "")
            if any(k in q_low for k in ("пар", "занят", "консультац")) or (
                topic_stems and any(st in les_hay for st in topic_stems)
            ):
                eff_event_date = str(selected_entry["nextLessonDate"])
                date_source = "schedule"
                date_source_label = "Расписание"
                sources.append({
                    "docId": "schedule",
                    "docTitle": "Расписание преподавателя",
                    "section": selected_entry.get("nextLessonId") or selected_entry["displayName"],
                    "title": selected_entry.get("nextLessonTopic") or "Занятие",
                })

        if not eff_deadline and selected_entry.get("confirmedDeadline"):
            eff_deadline = str(selected_entry["confirmedDeadline"])
            deadline_source = "material"
            deadline_source_label = str(selected_entry.get("confirmedDeadlineSource") or "Методические материалы")

        if not sources:
            sources.append({
                "docId": f"course:{sel_cid}",
                "docTitle": selected_entry["courseTitle"],
                "section": f"Группа {selected_entry['displayName']}",
                "title": selected_entry["courseTitle"],
            })

    disp_grp = selected_entry["displayName"] if selected_entry else ""
    announcement_text = compose_announcement_text(
        display_group=disp_grp,
        topic=eff_topic,
        event_date=eff_event_date,
        deadline=eff_deadline,
    )

    if group_status == "no_groups":
        summary = "У вас пока нет учебных групп в курсах. Добавьте группу в разделе «Курсы», чтобы подготовить и отправить объявление."
    elif group_status == "not_found":
        summary = (
            f"Группа «{requested_group}» не найдена среди ваших учебных групп. "
            "Выберите существующую группу ниже, уточните дату или срок и выберите способ отправки: чат группы, WhatsApp или Telegram."
        )
    elif group_status == "missing" and selected_entry is None:
        summary = (
            "Подготовил заготовку объявления. Выберите существующую группу ниже, "
            "проверьте тему, дату и срок, затем отправьте в чат группы, WhatsApp или Telegram."
        )
    else:
        extras: list[str] = []
        if eff_topic:
            extras.append(f"тема «{eff_topic}»")
        if eff_event_date:
            extras.append(f"дата {eff_event_date}")
        if eff_deadline:
            extras.append(f"срок {eff_deadline}")
        extra_s = f" ({', '.join(extras)})" if extras else ""
        summary = (
            f"Подготовил объявление для группы {disp_grp}{extra_s}. "
            "Проверьте текст и выберите: «Отправить в чат», «WhatsApp» или «Telegram»."
        )

    return {
        "ok": True,
        "summary": summary,
        "sources": sources,
        "announcementProposal": {
            "kind": "announcement",
            "groupStatus": group_status,
            "requestedGroup": requested_group,
            "groupError": group_error,
            "selectedGroupKey": selected_entry["key"] if selected_entry else "",
            "courseId": selected_entry["courseId"] if selected_entry else "",
            "courseTitle": selected_entry["courseTitle"] if selected_entry else "",
            "groupName": selected_entry["groupName"] if selected_entry else "",
            "displayName": disp_grp,
            "existingGroups": existing_groups,
            "topic": eff_topic,
            "topicSource": topic_source,
            "eventDate": eff_event_date,
            "dateSource": date_source,
            "dateSourceLabel": date_source_label,
            "deadline": eff_deadline,
            "deadlineSource": deadline_source,
            "deadlineSourceLabel": deadline_source_label,
            "announcementText": announcement_text,
            "sources": sources,
        },
    }


def send_announcement_to_group_chat(
    store: TeacherAgentStore,
    owner_id: str,
    payload: dict[str, Any],
    *,
    sender_name: str = "Преподаватель (демо)",
) -> dict[str, Any]:
    """Проверяет курс и группу преподавателя и отправляет объявление в чат выбранной группы."""
    course_id = str(payload.get("courseId") or "").strip()
    if not course_id:
        raise ValueError("Не выбран курс и группа для отправки объявления.")
    course = store.check_course_access(owner_id, course_id)

    req_group = str(payload.get("groupName") or "").strip()
    if not req_group:
        raise ValueError("Не выбрана учебная группа для отправки объявления.")

    course_groups = [str(g or "").strip() for g in (course.get("groups") or []) if str(g or "").strip()]
    req_vars = {v.lower().replace("ё", "е") for v in _group_variants(req_group)}
    req_vars.add(_display_group_name_ru(req_group).lower().replace("ё", "е"))

    canonical_group = ""
    for cg in course_groups:
        cg_vars = {cg.lower().replace("ё", "е"), _display_group_name_ru(cg).lower().replace("ё", "е")}
        if req_vars & cg_vars:
            canonical_group = cg
            break
    if not canonical_group:
        raise ValueError(f"Группа «{req_group}» не найдена в курсе «{course['title']}».")

    clean_body = str(payload.get("body") or "").strip()
    if not clean_body:
        clean_body = compose_announcement_text(
            display_group=_display_group_name_ru(canonical_group),
            topic=str(payload.get("topic") or "").strip(),
            event_date=str(payload.get("eventDate") or "").strip(),
            deadline=str(payload.get("deadline") or "").strip(),
        )
    if not clean_body:
        raise ValueError("Текст объявления не может быть пустым.")

    msg = store.post_group_message(
        course_id=course["id"],
        group_name=canonical_group,
        sender_role="teacher",
        sender_name=sender_name,
        body=clean_body,
    )
    disp = _display_group_name_ru(canonical_group)
    return {
        "ok": True,
        "message": msg,
        "courseId": course["id"],
        "courseTitle": course["title"],
        "groupName": canonical_group,
        "displayName": disp,
        "summary": f"Объявление отправлено в чат группы {disp} (курс «{course['title']}»).",
    }


_WD_RU = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
_MONTH_RU = (
    "", "янв.", "февр.", "мар.", "апр.", "мая", "июн.",
    "июл.", "авг.", "сент.", "окт.", "нояб.", "дек.",
)


def _fmt_day_label_ru(date_iso: str) -> str:
    try:
        from datetime import date as _date

        d = _date.fromisoformat(str(date_iso or "")[:10])
        wd = _WD_RU[d.weekday()]
        mon = _MONTH_RU[d.month]
        return f"{wd}, {d.day} {mon}"
    except ValueError:
        return str(date_iso or "")


def _build_schedule_week_section(
    *,
    key: str,
    label: str,
    range_label: str,
    lessons: list[dict[str, Any]],
    stand_now_iso: str = "",
    empty_message: str = "",
) -> dict[str, Any]:
    days_map: dict[str, list[dict[str, Any]]] = {}
    day_order: list[str] = []
    uni_count = 0
    for l in lessons or []:
        if not isinstance(l, dict):
            continue
        d_iso = str(l.get("dateIso") or "")
        if d_iso not in days_map:
            days_map[d_iso] = []
            day_order.append(d_iso)
        uni_count += 1
        grp_raw = str(l.get("groupName") or "").strip()
        grp_disp = "З-Б-ИВТ-23" if grp_raw.upper() == "ИС-21" else ("Б-ПИ-22" if grp_raw.upper() == "ПИ-22" else grp_raw)
        venue = re.sub(r"^(?:аудитория|ауд\.?)\s+", "КФЕН · ", str(l.get("room") or "КФЕН"), flags=re.IGNORECASE)
        topic = str(l.get("topic") or "").strip()
        c_title = str(l.get("courseTitle") or "Занятие").strip()
        status_sfx = " · отменена" if l.get("status") == "cancelled" else ""
        days_map[d_iso].append({
            "kind": "uni",
            "time": f"{l.get('startTime') or '09:00'}–{l.get('endTime') or '10:30'}",
            "tag": f"Пара · {grp_disp}",
            "title": c_title + (f" ({topic})" if topic else ""),
            "meta": f"{venue}{status_sfx}",
        })

    days = [{"label": _fmt_day_label_ru(d_iso), "items": days_map[d_iso]} for d_iso in day_order]
    eff_range = str(range_label or "").strip()
    if not eff_range:
        if days and day_order[0]:
            eff_range = _fmt_day_label_ru(day_order[0])
        elif stand_now_iso and key in ("mcp-today", "mcp-week", "mcp-next", "mcp-all"):
            eff_range = _fmt_day_label_ru(stand_now_iso[:10])
    out: dict[str, Any] = {
        "key": key,
        "label": label,
        "rangeLabel": eff_range,
        "uniCount": uni_count,
        "tutorCount": 0,
        "days": days,
    }
    if empty_message:
        out["emptyMessage"] = str(empty_message)
    return out


def build_schedule_card_payload(
    *,
    lessons: list[dict[str, Any]],
    period: str = "today",
    stand_now_iso: str = "",
    week0_lessons: list[dict[str, Any]] | None = None,
    week1_lessons: list[dict[str, Any]] | None = None,
    week0_range: str = "",
    week1_range: str = "",
    month_weeks: list[dict[str, Any]] | None = None,
    custom_sections: list[dict[str, Any]] | None = None,
    period_label_override: str = "",
    range_label_override: str = "",
    empty_message_override: str = "",
) -> dict[str, Any]:
    """Собирает структурированную карточку расписания (.ta-rich-sched) из данных инструмента get_schedule."""
    per = str(period or "today").strip().lower()
    period_labels = {
        "today": "Сегодня",
        "tomorrow": "Завтра",
        "week": "Неделя",
        "two_weeks": "Эта и следующая неделя",
        "month": "Этот месяц",
        "next_month": "Следующий месяц",
        "next": "Ближайшее занятие",
        "all": "Все занятия",
        "custom": "Выбранный период",
    }
    p_label = str(period_label_override or "").strip() or period_labels.get(per, "Расписание")

    if custom_sections:
        built_sections = [
            _build_schedule_week_section(
                key=str(sec.get("key") or f"mcp-c-{idx}"),
                label=str(sec.get("label") or f"Период {idx + 1}"),
                range_label=str(sec.get("rangeLabel") or ""),
                lessons=list(sec.get("lessons") or []),
                stand_now_iso=stand_now_iso,
                empty_message=str(sec.get("emptyMessage") or ""),
            )
            for idx, sec in enumerate(custom_sections)
        ]
        return {
            "periodLabel": p_label,
            "uniCount": sum(int(w["uniCount"]) for w in built_sections),
            "tutorCount": 0,
            "weeks": built_sections,
            "days": [d for w in built_sections for d in (w.get("days") or [])],
        }

    if per in ("month", "next_month") and month_weeks:
        built_weeks = [
            _build_schedule_week_section(
                key=str(mw.get("key") or f"mcp-m-{idx}"),
                label=str(mw.get("label") or f"Неделя {idx + 1}"),
                range_label=str(mw.get("rangeLabel") or ""),
                lessons=list(mw.get("lessons") or []),
                stand_now_iso=stand_now_iso,
                empty_message=str(mw.get("emptyMessage") or ""),
            )
            for idx, mw in enumerate(month_weeks)
        ]
        return {
            "periodLabel": p_label,
            "uniCount": sum(int(w["uniCount"]) for w in built_weeks),
            "tutorCount": 0,
            "weeks": built_weeks,
            "days": [d for w in built_weeks for d in (w.get("days") or [])],
        }

    if per == "two_weeks" and (week0_lessons is not None or week1_lessons is not None):
        w0 = _build_schedule_week_section(
            key="mcp-w0",
            label="Эта неделя",
            range_label=week0_range,
            lessons=list(week0_lessons or []),
            stand_now_iso=stand_now_iso,
        )
        w1 = _build_schedule_week_section(
            key="mcp-w1",
            label="Следующая неделя",
            range_label=week1_range,
            lessons=list(week1_lessons or []),
            stand_now_iso=stand_now_iso,
        )
        return {
            "periodLabel": p_label,
            "uniCount": int(w0["uniCount"]) + int(w1["uniCount"]),
            "tutorCount": 0,
            "weeks": [w0, w1],
            "days": list(w0["days"]) + list(w1["days"]),
        }

    week_obj = _build_schedule_week_section(
        key=f"mcp-{per}",
        label=p_label,
        range_label=range_label_override,
        lessons=lessons,
        stand_now_iso=stand_now_iso,
        empty_message=empty_message_override,
    )
    return {
        "periodLabel": p_label,
        "uniCount": week_obj["uniCount"],
        "tutorCount": 0,
        "weeks": [week_obj],
        "days": week_obj["days"],
    }


def _infer_schedule_period(low_text: str) -> str:
    low = _norm_low(low_text)
    if "месяц" in low or "месц" in low:
        return "next_month" if "следующ" in low else "month"
    if "сегодн" in low:
        return "today"
    if "завтра" in low:
        return "tomorrow"
    if "ближайш" in low:
        return "next"
    if "эту недел" in low and "следующ" not in low:
        return "week"
    return "two_weeks"


def select_mcp_tool_for_query(
    message: str,
    *,
    agent_mode: str = "work",
    has_files: bool = False,
) -> dict[str, Any]:
    """Локальный MCP-маршрутизатор выбора инструмента, когда живой LLM недоступен (резервный фоллбэк)."""
    del agent_mode
    clean = _norm(message)
    if not clean or has_files:
        return {"tool": None, "confidence": 0.0, "args": {}, "commandAlias": None}

    explicit = detect_command_intent(clean, has_files=has_files)
    if explicit.get("command") == "@расписание":
        per = _infer_schedule_period(explicit["cleanQuery"] or clean)
        return {"tool": "show_schedule_card", "confidence": 1.0, "args": {"period": per}, "commandAlias": "@расписание"}
    if explicit.get("command") == "@поиск":
        return {
            "tool": "show_course_requirements",
            "confidence": 1.0,
            "args": {"query": explicit["cleanQuery"] or clean, "scope": "department", "include_proposal": True},
            "commandAlias": "@поиск",
        }
    if explicit.get("command") == "@задание":
        return {
            "tool": "prepare_assignment_proposal",
            "confidence": 1.0,
            "args": {"query": explicit["cleanQuery"] or clean},
            "commandAlias": "@задание",
        }

    low = _norm_low(clean)
    if _is_clock_time_query(clean) or any(m in low for m in _NON_TARGET_MARKERS):
        return {"tool": None, "confidence": 0.0, "args": {}, "commandAlias": None}

    if any(k in low for k in ("слайд", "презентац", "pptx")):
        return {
            "tool": "export_presentation",
            "confidence": 1.0,
            "args": {
                "query": clean,
                "scope_type": "module" if "модул" in low else "topic",
            },
            "commandAlias": None,
        }

    # Скоринг по семантическим рамкам трёх MCP-инструментов
    sched_score = 0.0
    if any(k in low for k in ("сегодн", "завтра", "на недел", "на недл", "этой недел", "следующ недел", "месяц", "месц")):
        sched_score += 2.0
    if any(k in low for k in ("пары", "пар ", "пара ", "занят", "нагрузк", "расписан", "календар")):
        sched_score += 2.5
    if any(k in low for k in ("что у меня", "какие у меня", "какая у меня", "провести", "вести", "ближайш", "во сколько")):
        sched_score += 1.5
    if "у тебя дела" not in low and any(
        k in low for k in ("мои дела", "дела покаж", "по делам", "моих дел", "мои план", "по планам", "как мой день", "повестк")
    ):
        sched_score += 3.0
    if any(k in low for k in ("задач", "задан", "практик", "дз", "домашн", "требует", "требован", "материал", "дедлайн", "срок", "план занятия", "план и задание")):
        sched_score -= 2.2

    assign_score = 0.0
    has_assign_verb = bool(
        re.search(r"\b(?:подготов|состав|созда|сдела|сгенер|придума|разработ|напиш|сформир|накида|подкин|предлож|собер|собра|подбер|подобра|попрос)", low)
    )
    has_assign_art = bool(
        re.search(r"(?:практик|задан|задач|дз\b|домашн|лабораторн|контрольн|упражнен|тест|кейс)", low)
    )
    if has_assign_verb:
        assign_score += 2.2
    if has_assign_art:
        assign_score += 2.0
    if has_assign_verb and has_assign_art:
        assign_score += 1.5
    if any(k in low for k in ("план и задание", "план занятия")):
        assign_score += 3.0
    if any(k in low for k in ("требует", "требован", "что сдавать", "какие критери", "провер", "отзыв")):
        assign_score -= 3.0

    search_score = 0.0
    if any(k in low for k in ("требует", "требован", "что сдавать", "какой формат", "шкал", "критери", "методичк", "дедлайн", "срок")):
        search_score += 3.0
    if any(k in low for k in ("что нужно", "что надо", "какие материалы", "где найти", "найди", "поищи", "покажи")):
        search_score += 2.2
    if any(k in low for k in ("практик", "задан", "join", "sql", "материал", "тема")):
        search_score += 1.0
    if has_assign_verb:
        search_score -= 2.0

    forbid_sched_ui = _forbids_schedule_card(clean)
    best_score = max(sched_score, assign_score, search_score)
    if best_score < 2.8:
        if has_temporal_schedule_cue(clean):
            return {
                "tool": "get_schedule" if forbid_sched_ui else "show_schedule_card",
                "confidence": 2.9,
                "args": {"period": _infer_schedule_period(low)},
                "commandAlias": None if forbid_sched_ui else "@расписание",
            }
        return {"tool": None, "confidence": round(max(0.0, best_score), 2), "args": {}, "commandAlias": None}

    if assign_score >= sched_score and assign_score >= search_score and assign_score >= 2.8:
        return {
            "tool": "prepare_assignment_proposal",
            "confidence": round(assign_score, 2),
            "args": {"query": clean},
            "commandAlias": "@задание",
        }
    if sched_score >= search_score and sched_score >= 2.8:
        per = _infer_schedule_period(low)
        return {
            "tool": "get_schedule" if forbid_sched_ui else "show_schedule_card",
            "confidence": round(sched_score, 2),
            "args": {"period": per},
            "commandAlias": None if forbid_sched_ui else "@расписание",
        }
    return {
        "tool": "show_course_requirements",
        "confidence": round(search_score, 2),
        "args": {"query": clean, "scope": "department", "include_proposal": True},
        "commandAlias": "@поиск",
    }

