"""Реестр и чтение read-only MCP Resources (`vektor://...`) для DSH `mcp-resources` и UI-проводника."""

from __future__ import annotations

from typing import Any
from urllib.parse import unquote

from .. import fast_json as json
from .pptx_export import extract_course_hierarchy
from .store import TeacherAgentStore

MAX_RESOURCE_TEXT_CHARS = 48_000

MCP_RESOURCE_CATEGORIES: tuple[dict[str, str], ...] = (
    {"id": "courses", "label": "Курсы и материалы"},
    {"id": "schedule", "label": "Расписание"},
    {"id": "work", "label": "Черновики и ДЗ"},
    {"id": "workspace", "label": "Проекты и автоматизация"},
)

_CATEGORY_LABELS = {c["id"]: c["label"] for c in MCP_RESOURCE_CATEGORIES}

MCP_RESOURCE_TEMPLATES: tuple[dict[str, str], ...] = (
    {
        "uriTemplate": "vektor://courses/{course_id}",
        "name": "Программа и структура курса",
        "description": "Модули, темы, шаги, теория и задания выбранного курса преподавателя.",
        "mimeType": "text/markdown",
        "category": "courses",
    },
    {
        "uriTemplate": "vektor://courses/{course_id}/materials",
        "name": "Методические материалы и рубрики курса",
        "description": "Методички, форматы сдачи, дедлайны и критерии оценивания по курсу.",
        "mimeType": "text/markdown",
        "category": "courses",
    },
    {
        "uriTemplate": "vektor://drafts/{draft_id}",
        "name": "Содержимое черновика по ID",
        "description": "Полный Markdown-текст, план, группа и статус черновика задания или объявления.",
        "mimeType": "text/markdown",
        "category": "work",
    },
    {
        "uriTemplate": "vektor://projects/{project_id}",
        "name": "Инструкции и файлы проекта",
        "description": "Описание, системные инструкции, режим среды и содержимое прикреплённых файлов проекта.",
        "mimeType": "text/markdown",
        "category": "workspace",
    },
    {
        "uriTemplate": "vektor://homework/{submission_id}",
        "name": "Сданная работа студента и рубрика",
        "description": "Решение студента, приложенные файлы и критерии оценивания домашней работы.",
        "mimeType": "text/markdown",
        "category": "work",
    },
)


def _truncate_text(text: str, limit: int = MAX_RESOURCE_TEXT_CHARS) -> str:
    if len(text) <= limit:
        return text
    cutoff = max(0, limit - 96)
    return text[:cutoff].rstrip() + "\n\n… [Содержимое ресурса обрезано по лимиту 48 000 символов]"


def _format_resource_entry(
    *,
    uri: str,
    name: str,
    description: str,
    mime_type: str,
    category: str,
    badge: str = "",
    include_ui_meta: bool = False,
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "uri": uri,
        "name": name,
        "description": description,
        "mimeType": mime_type,
    }
    if include_ui_meta:
        item["category"] = category
        item["categoryLabel"] = _CATEGORY_LABELS.get(category, "Ресурс")
        if badge:
            item["badge"] = badge
    return item


def list_mcp_resources(
    store: TeacherAgentStore,
    owner_id: str,
    *,
    include_ui_meta: bool = False,
) -> dict[str, Any]:
    """Возвращает каталог доступных MCP Resources для `owner_id` (строго read-only)."""
    eff_owner = str(owner_id or "").strip()
    if not eff_owner:
        raise ValueError("Не указан owner_id для чтения MCP-ресурсов.")

    resources: list[dict[str, Any]] = []
    courses = store.list_courses(owner_id=eff_owner)
    resources.append(
        _format_resource_entry(
            uri="vektor://courses",
            name="Курсы преподавателя",
            description=f"Сводный список доступных курсов ({len(courses)} шт.), групп и числа шагов.",
            mime_type="text/markdown",
            category="courses",
            badge=f"{len(courses)} курс.",
            include_ui_meta=include_ui_meta,
        )
    )
    for c in courses:
        cid = str(c["id"])
        title = str(c.get("title") or cid)
        groups = ", ".join(c.get("groups") or []) or "без групп"
        resources.append(
            _format_resource_entry(
                uri=f"vektor://courses/{cid}",
                name=f"Курс: {title}",
                description=f"Иерархия модулей, тем и шагов курса «{title}» ({groups}).",
                mime_type="text/markdown",
                category="courses",
                badge=c.get("code") or cid,
                include_ui_meta=include_ui_meta,
            )
        )
        resources.append(
            _format_resource_entry(
                uri=f"vektor://courses/{cid}/materials",
                name=f"Материалы: {title}",
                description=f"Методические указания, форматы сдачи и критерии оценивания по курсу «{title}».",
                mime_type="text/markdown",
                category="courses",
                badge="Материалы",
                include_ui_meta=include_ui_meta,
            )
        )

    schedule_items = store.list_schedule(include_cancelled=True, owner_id=eff_owner)
    active_cnt = sum(1 for s in schedule_items if s.get("status") != "cancelled")
    resources.append(
        _format_resource_entry(
            uri="vektor://schedule/upcoming",
            name="Ближайшие занятия",
            description=f"Читаемое расписание пар преподавателя ({active_cnt} активных).",
            mime_type="text/markdown",
            category="schedule",
            badge=f"{active_cnt} пар",
            include_ui_meta=include_ui_meta,
        )
    )
    resources.append(
        _format_resource_entry(
            uri="vektor://schedule/all",
            name="Полное расписание (JSON)",
            description="Структурированный JSON-снимок всех занятий (включая отменённые и перенесённые).",
            mime_type="application/json",
            category="schedule",
            badge="JSON",
            include_ui_meta=include_ui_meta,
        )
    )

    drafts = store.list_drafts(owner_id=eff_owner)
    resources.append(
        _format_resource_entry(
            uri="vektor://drafts",
            name="Черновики заданий и объявлений",
            description=f"Сводка сохранённых черновиков ({len(drafts)} шт.) с версиями и статусами.",
            mime_type="text/markdown",
            category="work",
            badge=f"{len(drafts)} шт.",
            include_ui_meta=include_ui_meta,
        )
    )
    for dr in drafts[:15]:
        did = str(dr["id"])
        dtitle = str(dr.get("title") or did)
        resources.append(
            _format_resource_entry(
                uri=f"vektor://drafts/{did}",
                name=f"Черновик: {dtitle}",
                description=f"Версия v{dr.get('version', 1)} · {dr.get('groupName') or 'без группы'} · {dr.get('status') or 'draft'}.",
                mime_type="text/markdown",
                category="work",
                badge=f"v{dr.get('version', 1)}",
                include_ui_meta=include_ui_meta,
            )
        )

    pending_hw, _ = store.list_hw_submissions(eff_owner, status="pending")
    resources.append(
        _format_resource_entry(
            uri="vektor://homework/pending",
            name="Непроверенные ДЗ студентов",
            description=f"Список работ на проверке ({len(pending_hw)} шт.) со студентами, темами и файлами.",
            mime_type="text/markdown",
            category="work",
            badge=f"{len(pending_hw)} работ",
            include_ui_meta=include_ui_meta,
        )
    )

    projects = store.list_work_projects(owner_id=eff_owner)
    resources.append(
        _format_resource_entry(
            uri="vektor://projects",
            name="Проекты рабочего пространства",
            description=f"Настроенные проекты («Работа») с привязкой к курсам, файлам и Remote-источникам ({len(projects)} шт.).",
            mime_type="text/markdown",
            category="workspace",
            badge=f"{len(projects)} пр.",
            include_ui_meta=include_ui_meta,
        )
    )
    for pr in projects[:15]:
        pid = str(pr["id"])
        ptitle = str(pr.get("title") or pid)
        resources.append(
            _format_resource_entry(
                uri=f"vektor://projects/{pid}",
                name=f"Проект: {ptitle}",
                description=f"Среда: {pr.get('sourceMode') or 'courses'} · файлов: {len(pr.get('files') or [])}.",
                mime_type="text/markdown",
                category="workspace",
                badge=pr.get("sourceMode") or "courses",
                include_ui_meta=include_ui_meta,
            )
        )

    auto_sum = store.summarize_automations(eff_owner)
    resources.append(
        _format_resource_entry(
            uri="vektor://automations",
            name="Расписания (Cron) и фоновые задачи",
            description=(
                f"Активных расписаний: {auto_sum['activeSchedules']}, "
                f"в работе: {auto_sum['runningJobs']}, завершено: {auto_sum['completedJobs']}."
            ),
            mime_type="text/markdown",
            category="workspace",
            badge=f"{auto_sum['activeSchedules']} cron",
            include_ui_meta=include_ui_meta,
        )
    )

    return {"resources": resources}


def list_mcp_resource_templates(*, include_ui_meta: bool = False) -> dict[str, Any]:
    """Возвращает параметризованные URI-шаблоны MCP Resources."""
    out: list[dict[str, Any]] = []
    for tpl in MCP_RESOURCE_TEMPLATES:
        row = {
            "uriTemplate": tpl["uriTemplate"],
            "name": tpl["name"],
            "description": tpl["description"],
            "mimeType": tpl["mimeType"],
        }
        if include_ui_meta:
            row["category"] = tpl["category"]
            row["categoryLabel"] = _CATEGORY_LABELS.get(tpl["category"], "Шаблон")
        out.append(row)
    return {"resourceTemplates": out}


def _render_courses_overview(courses: list[dict[str, Any]]) -> str:
    if not courses:
        return "# Курсы преподавателя\n\nКурсов пока нет."
    lines = ["# Курсы преподавателя", ""]
    for c in courses:
        groups = ", ".join(c.get("groups") or []) or "—"
        steps_cnt = len(c.get("templateSteps") or [])
        lines.append(f"## {c['title']} (`{c['id']}`)")
        lines.append(f"- Код: `{c.get('code') or c['id']}`")
        lines.append(f"- Группы: {groups}")
        lines.append(f"- Шагов в программе: {steps_cnt}")
        if c.get("description"):
            lines.append(f"- Описание: {c['description']}")
        lines.append(f"- Ресурсы: `vektor://courses/{c['id']}`, `vektor://courses/{c['id']}/materials`")
        lines.append("")
    return "\n".join(lines).strip()


def _render_single_course(course: dict[str, Any]) -> str:
    modules = extract_course_hierarchy(course.get("templateSteps") or [])
    groups = ", ".join(course.get("groups") or []) or "—"
    lines = [
        f"# Курс: {course['title']} (`{course['id']}`)",
        "",
        f"- **Группы:** {groups}",
        f"- **Код приглашения:** `{course.get('inviteCode') or course.get('code') or course['id']}`",
    ]
    if course.get("categoryPath"):
        lines.append(f"- **Кафедра / направление:** {course['categoryPath']}")
    if course.get("description"):
        lines.append(f"- **Описание:** {course['description']}")
    lines.append("")

    if not modules:
        lines.append("_В программе курса пока нет модулей и шагов._")
    else:
        for idx, mod in enumerate(modules, 1):
            lines.append(f"## Модуль {idx}. {mod.get('title') or 'Раздел'}")
            if mod.get("subtitle"):
                lines.append(f"_{mod['subtitle']}_")
            for tidx, topic in enumerate(mod.get("topics") or [], 1):
                tcode = str(topic.get("code") or "").strip()
                tprefix = f"{tcode} " if tcode else f"{tidx}. "
                lines.append(f"### {tprefix}{topic.get('title') or 'Тема'}")
                for st in topic.get("steps") or []:
                    kind = st.get("kind") or "theory"
                    badge = st.get("badge") or kind
                    stitle = st.get("title") or "Шаг"
                    dl = f" (срок: {st['deadline']})" if st.get("deadline") else ""
                    lines.append(f"- **[{badge}]** {stitle}{dl}")
                    body_md = str(st.get("contentMd") or st.get("prompt") or "").strip()
                    if body_md:
                        snippet = body_md if len(body_md) <= 320 else body_md[:320].rstrip() + "…"
                        lines.append(f"  > {snippet.replace(chr(10), ' ')}")
            lines.append("")
    return "\n".join(lines).strip()


def _render_course_materials(course: dict[str, Any], materials: list[dict[str, Any]]) -> str:
    lines = [f"# Методические материалы: {course['title']} (`{course['id']}`)", ""]
    if not materials:
        lines.append("_Методических материалов для этого курса пока не загружено._")
        return "\n".join(lines)
    for m in materials:
        lines.append(f"## {m.get('section') or 'Раздел'} — {m.get('title') or 'Материал'}")
        if m.get("docTitle"):
            lines.append(f"- Источник: {m['docTitle']}")
        if m.get("deliverableFormat"):
            lines.append(f"- Формат сдачи: {m['deliverableFormat']}")
        lines.append(f"- Дедлайн: {m.get('deadline') or 'не указан'}")
        if m.get("rubric"):
            lines.append("- Критерии оценивания:")
            for r in m["rubric"]:
                if isinstance(r, dict):
                    lines.append(f"  - {r.get('name') or 'Критерий'}: макс. {r.get('maxPoints', 0)} б.")
        if m.get("contentMd"):
            lines.extend(["", str(m["contentMd"]).strip()])
        lines.append("")
    return "\n".join(lines).strip()


def _render_schedule_markdown(items: list[dict[str, Any]]) -> str:
    lines = ["# Расписание занятий", ""]
    active = [s for s in items if s.get("status") != "cancelled"]
    if not active:
        lines.append("Активных занятий в расписании нет.")
        return "\n".join(lines)
    for s in active:
        lines.append(
            f"- **{s['dateIso']} {s['startTime']}–{s['endTime']}** · {s['courseTitle']} "
            f"({s['groupName']}) — _{s['topic']}_ · {s.get('room') or 'без аудитории'} [{s.get('kind') or 'занятие'}]"
        )
    cancelled = [s for s in items if s.get("status") == "cancelled"]
    if cancelled:
        lines.extend(["", "## Отменённые занятия", ""])
        for s in cancelled:
            note = f" — {s['statusNote']}" if s.get("statusNote") else ""
            lines.append(f"- ~~{s['dateIso']} {s['startTime']} {s['courseTitle']} ({s['groupName']})~~{note}")
    return "\n".join(lines)


def _render_drafts_overview(drafts: list[dict[str, Any]]) -> str:
    if not drafts:
        return "# Черновики заданий и объявлений\n\nЧерновиков пока нет."
    lines = ["# Черновики заданий и объявлений", ""]
    for dr in drafts:
        dl = dr.get("deadline") or "без срока"
        lines.append(
            f"- **`{dr['id']}`** — {dr['title']} (`{dr['kind']}`, v{dr.get('version', 1)}, "
            f"{dr.get('groupName') or '—'}, срок: {dl}, статус: {dr.get('status')}) → `vektor://drafts/{dr['id']}`"
        )
    return "\n".join(lines)


def _render_single_draft(dr: dict[str, Any]) -> str:
    lines = [
        f"# Черновик: {dr['title']} (`{dr['id']}`)",
        "",
        f"- **Тип:** {dr['kind']} · **Статус:** {dr['status']} · **Версия:** v{dr.get('version', 1)}",
        f"- **Курс:** `{dr['courseId']}` · **Группа:** {dr.get('groupName') or '—'} · **Срок:** {dr.get('deadline') or 'не задан'}",
        "",
        "## Содержимое",
        "",
        str(dr.get("contentMd") or "").strip() or "_Текст пока пуст._",
    ]
    if dr.get("criteria"):
        lines.extend(["", "## Критерии оценивания", ""])
        for cr in dr["criteria"]:
            if isinstance(cr, dict):
                lines.append(f"- {cr.get('name') or 'Критерий'}: {cr.get('maxPoints', 0)} б.")
    return "\n".join(lines).strip()


def _render_pending_hw_overview(items: list[dict[str, Any]]) -> str:
    if not items:
        return "# Непроверенные ДЗ студентов\n\nОчередь проверки пуста."
    lines = [f"# Непроверенные ДЗ студентов ({len(items)})", ""]
    for hw in items:
        files_cnt = len(hw.get("files") or [])
        lines.append(
            f"- **`{hw['id']}`** — {hw['studentName']} ({hw.get('groupName') or '—'}) · "
            f"{hw['assignmentTitle']} · файлов: {files_cnt} → `vektor://homework/{hw['id']}`"
        )
    return "\n".join(lines)


def _render_single_homework(hw: dict[str, Any]) -> str:
    lines = [
        f"# Работа студента: {hw['studentName']} (`{hw['id']}`)",
        "",
        f"- **Задание:** {hw['assignmentTitle']}",
        f"- **Курс / группа:** {hw.get('courseTitle') or hw.get('courseId') or '—'} · {hw.get('groupName') or '—'}",
        f"- **Статус:** {hw['status']} · **Макс. балл:** {hw.get('maxScore', 10)}",
        "",
    ]
    if hw.get("assignmentPrompt"):
        lines.extend(["## Условие задания", "", str(hw["assignmentPrompt"]).strip(), ""])
    if hw.get("rubric"):
        lines.append("## Критерии")
        for r in hw["rubric"]:
            if isinstance(r, dict):
                lines.append(f"- {r.get('name') or 'Критерий'}: {r.get('maxPoints', 0)} б.")
        lines.append("")
    if hw.get("submissionText"):
        lines.extend(["## Текст решения студента", "", "```", str(hw["submissionText"]).strip(), "```", ""])
    if hw.get("files"):
        lines.append("## Прикреплённые файлы")
        for f in hw["files"]:
            if isinstance(f, dict):
                lines.append(f"- `{f.get('name') or 'file'}`")
    return "\n".join(lines).strip()


def _render_projects_overview(projects: list[dict[str, Any]]) -> str:
    if not projects:
        return "# Проекты рабочего пространства\n\nПроектов пока нет."
    lines = ["# Проекты рабочего пространства", ""]
    for pr in projects:
        lines.append(
            f"- **`{pr['id']}`** — {pr['title']} (среда: `{pr.get('sourceMode') or 'courses'}`, "
            f"курс: `{pr.get('courseId') or '—'}`, файлов: {len(pr.get('files') or [])}) → `vektor://projects/{pr['id']}`"
        )
    return "\n".join(lines)


def _render_single_project(pr: dict[str, Any]) -> str:
    lines = [
        f"# Проект: {pr['title']} (`{pr['id']}`)",
        "",
        f"- **Среда:** `{pr.get('sourceMode') or 'courses'}` · **Курс:** `{pr.get('courseId') or 'не привязан'}`",
    ]
    if pr.get("description"):
        lines.append(f"- **Описание:** {pr['description']}")
    if pr.get("instructions"):
        lines.extend(["", "## Системные инструкции проекта", "", str(pr["instructions"]).strip()])
    fc = pr.get("filesContent") if isinstance(pr.get("filesContent"), dict) else {}
    files_meta = pr.get("files") or []
    if files_meta:
        lines.extend(["", "## Файлы проекта", ""])
        for fm in files_meta:
            fname = str(fm.get("name") or "") if isinstance(fm, dict) else ""
            if not fname:
                continue
            lines.append(f"### `{fname}`")
            body = str(fc.get(fname) or "").strip()
            if body:
                snippet = body if len(body) <= 2500 else body[:2500].rstrip() + "\n… [обрезано]"
                lines.extend(["```", snippet, "```"])
            else:
                lines.append("_Бинарный или пустой файл._")
    return "\n".join(lines).strip()


def _render_automations(schedules: list[dict[str, Any]], jobs: list[dict[str, Any]]) -> str:
    lines = ["# Автоматизация: расписания и фоновые задачи", ""]
    lines.append(f"## Серверные расписания ({len(schedules)})")
    if not schedules:
        lines.append("_Расписаний пока нет._")
    else:
        for s in schedules:
            st = "активно" if s.get("active") else "пауза"
            lines.append(
                f"- **`{s['id']}`** — {s['title']} [{st}] · {s.get('cronHuman')} "
                f"(`{s.get('cronExpr') or 'once'}`, {s.get('tzName')}) · след. запуск: {s.get('nextRunAt') or '—'}"
            )
    lines.extend(["", f"## Последние фоновые задачи ({len(jobs)})"])
    if not jobs:
        lines.append("_Фоновых задач пока нет._")
    else:
        for j in jobs:
            lines.append(
                f"- **`{j['id']}`** — {j['title']} (`{j['status']}`, {j.get('kind')}) · "
                f"{j.get('outputPreview') or j.get('progressLabel') or '—'}"
            )
    return "\n".join(lines)


def read_mcp_resource(
    store: TeacherAgentStore,
    owner_id: str,
    uri: str,
) -> dict[str, Any]:
    """Читает read-only MCP-ресурс по `vektor://...` URI со строгой проверкой владельца."""
    eff_owner = str(owner_id or "").strip()
    if not eff_owner:
        raise ValueError("Не указан owner_id для чтения ресурса.")
    clean_uri = str(uri or "").strip()
    if not clean_uri.startswith("vektor://"):
        raise ValueError(f"Неподдерживаемый URI ресурса: «{clean_uri}». Ожидается схема `vektor://`.")

    raw_path = clean_uri[len("vektor://"):].strip("/")
    parts = [unquote(p) for p in raw_path.split("/") if p]
    if not parts:
        raise ValueError(f"Пустой путь в URI ресурса: «{clean_uri}».")

    head = parts[0]
    mime_type = "text/markdown"
    title = clean_uri
    category = "courses"

    if head == "courses" and len(parts) == 1:
        courses = store.list_courses(owner_id=eff_owner)
        text = _render_courses_overview(courses)
        title = "Курсы преподавателя"
        category = "courses"
    elif head == "courses" and len(parts) == 2:
        cid = parts[1]
        course = store.check_course_access(eff_owner, cid)
        text = _render_single_course(course)
        title = f"Курс: {course['title']}"
        category = "courses"
    elif head == "courses" and len(parts) == 3 and parts[2] == "materials":
        cid = parts[1]
        course = store.check_course_access(eff_owner, cid)
        mats = store.list_materials(course_id=cid, owner_id=eff_owner)
        text = _render_course_materials(course, mats)
        title = f"Материалы: {course['title']}"
        category = "courses"
    elif head == "schedule" and parts == ["schedule", "upcoming"]:
        items = store.list_schedule(include_cancelled=True, owner_id=eff_owner)
        text = _render_schedule_markdown(items)
        title = "Ближайшие занятия"
        category = "schedule"
    elif head == "schedule" and parts == ["schedule", "all"]:
        items = store.list_schedule(include_cancelled=True, owner_id=eff_owner)
        text = json.dumps({"schedule": items}, ensure_ascii=False, indent=2)
        mime_type = "application/json"
        title = "Полное расписание (JSON)"
        category = "schedule"
    elif head == "drafts" and len(parts) == 1:
        drafts = store.list_drafts(owner_id=eff_owner)
        text = _render_drafts_overview(drafts)
        title = "Черновики заданий и объявлений"
        category = "work"
    elif head == "drafts" and len(parts) == 2:
        did = parts[1]
        dr = store.get_draft(did)
        if dr is None:
            raise LookupError(f"Черновик «{did}» не найден.")
        if dr.get("ownerId") != eff_owner:
            raise PermissionError(f"Нет прав доступа к черновику «{did}».")
        text = _render_single_draft(dr)
        title = f"Черновик: {dr['title']}"
        category = "work"
    elif head == "homework" and parts == ["homework", "pending"]:
        pending_hw, _ = store.list_hw_submissions(eff_owner, status="pending")
        text = _render_pending_hw_overview(pending_hw)
        title = "Непроверенные ДЗ студентов"
        category = "work"
    elif head == "homework" and len(parts) == 2:
        sub_id = parts[1]
        hw = store.get_hw_submission(sub_id)
        if hw is None:
            raise LookupError(f"Работа студента «{sub_id}» не найдена.")
        if hw.get("ownerId") != eff_owner:
            raise PermissionError(f"Нет прав доступа к работе «{sub_id}».")
        text = _render_single_homework(hw)
        title = f"Работа: {hw['studentName']}"
        category = "work"
    elif head == "projects" and len(parts) == 1:
        projects = store.list_work_projects(owner_id=eff_owner)
        text = _render_projects_overview(projects)
        title = "Проекты рабочего пространства"
        category = "workspace"
    elif head == "projects" and len(parts) == 2:
        pid = parts[1]
        pr = store.get_work_project(pid, owner_id=eff_owner, include_file_contents=True)
        if pr is None:
            raise LookupError(f"Проект «{pid}» не найден.")
        text = _render_single_project(pr)
        title = f"Проект: {pr['title']}"
        category = "workspace"
    elif head == "automations" and len(parts) == 1:
        scheds = store.list_scheduled_tasks(eff_owner)
        jobs = store.list_background_jobs(eff_owner, limit=25)
        text = _render_automations(scheds, jobs)
        title = "Расписания (Cron) и фоновые задачи"
        category = "workspace"
    else:
        raise LookupError(f"MCP-ресурс «{clean_uri}» не найден.")

    safe_text = _truncate_text(text)
    return {
        "contents": [
            {
                "uri": clean_uri,
                "mimeType": mime_type,
                "text": safe_text,
            }
        ],
        "meta": {
            "title": title,
            "category": category,
            "categoryLabel": _CATEGORY_LABELS.get(category, "Ресурс"),
            "chars": len(safe_text),
            "lines": safe_text.count("\n") + 1,
        },
    }
