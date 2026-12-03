"""Трассировка шагов агента, живой diff файлов песочницы и чеклист этапов для SSE/UI."""

from __future__ import annotations

import difflib
import json
from pathlib import Path
import re
import threading
import time
from typing import Any

MAX_STEPS = 24
MAX_DIFF_LINES = 24
MAX_DIFF_LINE_LEN = 180
MAX_CHECKLIST = 12
MAX_SNAPSHOT_FILES = 40
MAX_SNAPSHOT_BYTES = 131_072
_IGNORED_DIRS = frozenset({".git", "__pycache__", "node_modules", ".venv", ".dsh_tmp"})

VEKTOR_MCP_TOOL_NAMES = frozenset({
    "search_tools",
    "execute_code",
    "get_current_time",
    "get_schedule",
    "show_schedule_card",
    "search_course",
    "show_course_requirements",
    "prepare_assignment_proposal",
    "prepare_publish",
    "prepare_publish_assignment",
    "prepare_announcement",
    "save_draft",
    "prepare_publish_preview",
    "export_presentation",
    "export_pdf",
    "render_chart",
    "review_submission",
    "gdrive_list_files",
    "gdrive_read_file",
    "github_list_files",
    "github_read_file",
    "create_scheduled_task",
    "list_scheduled_tasks",
    "update_scheduled_task",
    "start_background_job",
    "list_background_jobs",
    "get_background_job",
    "cancel_background_job",
})

_HUNK_RE = re.compile(r"^@@\s+-(\d+)(?:,(\d+))?\s+\+(\d+)(?:,(\d+))?\s+@@")


def strip_mcp_prefix(tool_name: str) -> str:
    clean = str(tool_name or "").strip()
    for prefix in ("mcp__vektor__", "vektor__", "mcp."):
        if clean.startswith(prefix):
            return clean[len(prefix):]
    return clean


def _ext_from_file(path_str: str) -> str:
    clean = str(path_str or "").strip()
    if not clean:
        return ""
    name = clean.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    if "." not in name:
        return ""
    ext = name.rsplit(".", 1)[-1].lower()
    return ext[:12] if re.fullmatch(r"[a-z0-9]+", ext) else ""


def _rel_display_path(raw: str, workspace: Path | None = None) -> str:
    clean = str(raw or "").strip().replace("\\", "/")
    if not clean:
        return ""
    if clean.startswith("./"):
        clean = clean[2:]
    if workspace is not None:
        try:
            ws_res = workspace.resolve()
            cand = Path(raw)
            cand_res = cand.resolve() if cand.is_absolute() else (ws_res / cand).resolve()
            rel = cand_res.relative_to(ws_res).as_posix()
            return "." if rel == "" else rel
        except (OSError, ValueError):
            pass
    if clean.startswith("/") or re.match(r"^[A-Za-z]:/", clean):
        return clean.rsplit("/", 1)[-1] or clean
    return clean[:120]


def _parse_args_obj(raw_args: Any) -> dict[str, Any]:
    if isinstance(raw_args, dict):
        return dict(raw_args)
    if isinstance(raw_args, str):
        txt = raw_args.strip()
        if not txt:
            return {}
        try:
            parsed = json.loads(txt)
            if isinstance(parsed, dict):
                return parsed
        except ValueError:
            return {}
    return {}


def _format_line_range(start: int | None, count: int | None) -> str:
    if start is None or start < 1:
        return ""
    eff_count = max(1, int(count or 1))
    end = start + eff_count - 1
    if end <= start:
        return f"#L{start}"
    return f"#L{start}-{end}"


def compute_compact_diff(
    old_text: str,
    new_text: str,
    *,
    max_lines: int = MAX_DIFF_LINES,
) -> tuple[list[dict[str, str]], int, int, str]:
    """Строит компактный unified diff с подсчётом +/- строк и диапазоном `#L...`."""
    old_s = str(old_text or "")
    new_s = str(new_text or "")
    if old_s == new_s:
        return [], 0, 0, ""

    old_lines = old_s.splitlines()
    new_lines = new_s.splitlines()
    if not old_lines and new_lines:
        added = len(new_lines)
        shown: list[dict[str, str]] = [
            {"t": "add", "s": ln[:MAX_DIFF_LINE_LEN]}
            for ln in new_lines[:max_lines]
        ]
        if added > max_lines:
            shown.append({"t": "hunk", "s": f"… ещё {added - max_lines} строк"})
        return shown, added, 0, _format_line_range(1, added)

    raw_udiff = list(difflib.unified_diff(old_lines, new_lines, n=2, lineterm=""))
    if not raw_udiff:
        return [], 0, 0, ""

    added = 0
    removed = 0
    line_range = ""
    collected: list[dict[str, str]] = []

    for row in raw_udiff:
        if row.startswith("--- ") or row.startswith("+++ "):
            continue
        if row.startswith("@@"):
            m = _HUNK_RE.match(row)
            if m and not line_range:
                n_start = int(m.group(3))
                n_cnt = int(m.group(4)) if m.group(4) is not None else 1
                if n_cnt == 0:
                    n_start = max(1, int(m.group(1)))
                    n_cnt = int(m.group(2)) if m.group(2) is not None else 1
                line_range = _format_line_range(max(1, n_start), max(1, n_cnt))
            collected.append({"t": "hunk", "s": row[:MAX_DIFF_LINE_LEN]})
        elif row.startswith("+"):
            added += 1
            collected.append({"t": "add", "s": row[1:MAX_DIFF_LINE_LEN + 1]})
        elif row.startswith("-"):
            removed += 1
            collected.append({"t": "del", "s": row[1:MAX_DIFF_LINE_LEN + 1]})
        else:
            txt = row[1:] if row.startswith(" ") else row
            collected.append({"t": "ctx", "s": txt[:MAX_DIFF_LINE_LEN]})

    if len(collected) > max_lines:
        extra = len(collected) - max_lines
        collected = collected[:max_lines]
        collected.append({"t": "hunk", "s": f"… ещё {extra} строк"})
    return collected, added, removed, line_range


class WorkspaceDiffTracker:
    """Снимки текстовых файлов рабочей директории для live-diff во время шагов агента."""

    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace
        self._lock = threading.Lock()
        self._snapshot = self._read_snapshot()

    def _read_snapshot(self) -> dict[str, str]:
        out: dict[str, str] = {}
        root = self.workspace
        if not root.is_dir():
            return out
        try:
            root_res = root.resolve()
        except OSError:
            return out

        def _walk(cur: Path, depth: int) -> None:
            if len(out) >= MAX_SNAPSHOT_FILES or depth > 2:
                return
            try:
                entries = sorted(cur.iterdir(), key=lambda p: p.name)
            except OSError:
                return
            for entry in entries:
                if len(out) >= MAX_SNAPSHOT_FILES:
                    return
                if entry.name.startswith(".") or entry.name in _IGNORED_DIRS or entry.is_symlink():
                    continue
                if entry.is_dir():
                    _walk(entry, depth + 1)
                    continue
                if not entry.is_file():
                    continue
                try:
                    if entry.stat().st_size > MAX_SNAPSHOT_BYTES:
                        continue
                    raw = entry.read_bytes()
                    if b"\x00" in raw:
                        continue
                    rel = entry.resolve().relative_to(root_res).as_posix()
                    out[rel] = raw.decode("utf-8", errors="replace")
                except (OSError, ValueError):
                    continue

        _walk(root, 0)
        return out

    def get_snapshot_text(self, rel_path: str) -> str:
        with self._lock:
            return self._snapshot.get(rel_path, "")

    def diff_from_edit_args(
        self,
        raw_path: str,
        old_str: str,
        new_str: str,
    ) -> tuple[list[dict[str, str]], int, int, str]:
        rel = _rel_display_path(raw_path, self.workspace)
        diff_lines, added, removed, rel_range = compute_compact_diff(old_str, new_str)
        if not diff_lines:
            return [], 0, 0, ""
        base_text = self.get_snapshot_text(rel)
        if base_text and old_str:
            pos = base_text.find(old_str)
            if pos >= 0:
                start_ln = base_text[:pos].count("\n") + 1
                span = max(len(new_str.splitlines()), len(old_str.splitlines()), 1)
                return diff_lines, added, removed, _format_line_range(start_ln, span)
        return diff_lines, added, removed, rel_range

    def diff_from_write_args(
        self,
        raw_path: str,
        new_content: str,
    ) -> tuple[list[dict[str, str]], int, int, str]:
        rel = _rel_display_path(raw_path, self.workspace)
        prev = self.get_snapshot_text(rel)
        return compute_compact_diff(prev, new_content)

    def scan_changes(self) -> list[dict[str, Any]]:
        """Возвращает созданные и изменённые файлы относительно предыдущего снимка."""
        current = self._read_snapshot()
        with self._lock:
            prev = self._snapshot
            self._snapshot = current

        changes: list[dict[str, Any]] = []
        for rel, new_text in current.items():
            old_text = prev.get(rel)
            if old_text == new_text:
                continue
            kind = "write" if old_text is None else "edit"
            diff_lines, added, removed, line_range = compute_compact_diff(old_text or "", new_text)
            if not diff_lines and old_text is None:
                # Пустой новый файл тоже отражаем в ленте.
                line_range = "#L1"
            changes.append({
                "file": rel,
                "ext": _ext_from_file(rel),
                "kind": kind,
                "lineRange": line_range,
                "diff": diff_lines,
                "added": added,
                "removed": removed,
            })
        return changes


def _extract_todos_list(args: dict[str, Any]) -> list[dict[str, str]] | None:
    raw_items = args.get("todos") or args.get("steps") or args.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        return None
    out: list[dict[str, str]] = []
    for idx, item in enumerate(raw_items[:MAX_CHECKLIST]):
        if isinstance(item, str):
            title = item.strip()
            st_raw = "pending"
            item_id = f"chk-{idx + 1}"
        elif isinstance(item, dict):
            title = str(item.get("content") or item.get("title") or item.get("text") or "").strip()
            st_raw = str(item.get("status") or "pending").strip().lower()
            item_id = str(item.get("id") or f"chk-{idx + 1}")
        else:
            continue
        if not title:
            continue
        if st_raw in {"completed", "done"}:
            status = "done"
        elif st_raw in {"in_progress", "running", "active"}:
            status = "in_progress"
        elif st_raw in {"error", "failed"}:
            status = "error"
        else:
            status = "pending"
        out.append({"id": item_id[:40], "title": title[:140], "status": status})
    return out or None


def _preview_diff_from_text(text: str, *, max_lines: int = 16) -> tuple[list[dict[str, str]], int, str]:
    lines = [ln for ln in str(text or "").splitlines() if ln.strip()]
    if not lines:
        return [], 0, ""
    total = len(lines)
    diff = [{"t": "add", "s": ln[:MAX_DIFF_LINE_LEN]} for ln in lines[:max_lines]]
    if total > max_lines:
        diff.append({"t": "hunk", "s": f"… ещё {total - max_lines} строк"})
    return diff, total, _format_line_range(1, total)


def build_mcp_tool_step(
    step_id: str,
    tool_name: str,
    args: dict[str, Any] | None,
    *,
    status: str = "running",
    result: dict[str, Any] | None = None,
    duration_ms: int | None = None,
) -> dict[str, Any]:
    """Собирает структурированный шаг для MCP-инструмента Вектора."""
    clean_name = strip_mcp_prefix(tool_name)
    a = dict(args or {})
    res = result if isinstance(result, dict) else {}
    step: dict[str, Any] = {
        "id": str(step_id or clean_name)[:48],
        "kind": "mcp",
        "status": status if status in {"running", "done", "error"} else "running",
        "title": "Инструмент",
        "target": clean_name,
        "file": "",
        "ext": "",
        "lineRange": "",
        "summary": "",
        "diff": [],
        "added": 0,
        "removed": 0,
        "toolName": clean_name,
        "label": "Выполняю шаг…",
    }
    if duration_ms is not None:
        step["durationMs"] = max(1, int(duration_ms))

    if clean_name == "search_tools":
        q = str(a.get("query") or a.get("category") or "каталог Vektor").strip()
        step["kind"] = "search"
        step["title"] = "Поиск инструментов"
        step["target"] = q[:90]
        step["label"] = "Ищу подходящие инструменты…"
        cnt = res.get("count")
        if status == "done" and cnt is not None:
            step["summary"] = f"{int(cnt)} инстр."
    elif clean_name == "execute_code":
        code_str = str(a.get("code") or "")
        summary_hint = str(a.get("summary") or "").strip()
        if not summary_hint and code_str:
            for ln in code_str.splitlines():
                s_ln = ln.strip()
                if s_ln and not s_ln.startswith("#") and not s_ln.startswith("import ") and not s_ln.startswith("from "):
                    summary_hint = s_ln
                    break
        step["kind"] = "mcp"
        step["title"] = "Code Mode · Python"
        step["file"] = "code_mode.py"
        step["ext"] = "py"
        step["target"] = (summary_hint or "vektor.py")[:72]
        step["label"] = "Выполняю Python-скрипт (Code Mode)…"
        diff, added, lrange = _preview_diff_from_text(code_str, max_lines=14)
        if diff:
            step["diff"] = diff
            step["added"] = added
            step["lineRange"] = lrange
        if status == "done":
            c_cnt = res.get("callsCount")
            if c_cnt is None and isinstance(res.get("calls"), list):
                c_cnt = len(res["calls"])
            if c_cnt is not None:
                step["summary"] = f"{int(c_cnt)} выз."
        elif status == "error":
            step["summary"] = "ошибка"
    elif clean_name in {"search_course", "show_course_requirements"}:
        q = str(a.get("query") or a.get("course") or "материалы курса").strip()
        step["kind"] = "search"
        step["title"] = "Требования курса" if clean_name == "show_course_requirements" else "Поиск по курсу"
        step["target"] = q[:90]
        step["label"] = "Ищу в курсах…"
        matches = res.get("matches")
        if status == "done" and isinstance(matches, list):
            step["summary"] = f"{len(matches)} совп."
    elif clean_name == "get_current_time":
        tz_label = str((res.get("timezone") if isinstance(res, dict) else None) or "локальное время").strip()
        step["kind"] = "mcp"
        step["title"] = "Текущее время"
        step["target"] = tz_label[:80]
        step["label"] = "Уточняю текущее время…"
        t_short = str((res.get("timeShort") if isinstance(res, dict) else None) or "").strip()
        if status == "done" and t_short:
            step["summary"] = t_short
    elif clean_name == "web_search":
        q = str(a.get("query") or "поиск в сети").strip()
        step["kind"] = "search"
        step["title"] = "Поиск в сети"
        step["target"] = q[:90]
        step["label"] = "Ищу в интернете…"
        results = res.get("results")
        if status == "done" and isinstance(results, list):
            step["summary"] = f"{len(results)} ист."
    elif clean_name == "web_fetch":
        fetch_url = str(res.get("domain") or a.get("url") or "веб-страница").strip()
        step["kind"] = "read"
        step["title"] = "Веб-источник"
        step["target"] = fetch_url[:90]
        step["label"] = "Читаю веб-страницу…"
        if status == "done" and res.get("ok"):
            step["summary"] = "прочитано"
    elif clean_name in {"get_schedule", "show_schedule_card"}:
        grp = str(a.get("group") or "").strip()
        dfrom = str(a.get("date_from") or "").strip()
        target = grp or dfrom or "ближайшая неделя"
        step["kind"] = "mcp"
        step["title"] = "Карточка расписания" if clean_name == "show_schedule_card" else "Расписание"
        step["target"] = target[:80]
        step["label"] = "Проверяю расписание…"
    elif clean_name in {"gdrive_list_files", "gdrive_read_file"}:
        step["kind"] = "read" if clean_name.endswith("_read_file") else "mcp"
        step["title"] = "Google Drive"
        fname = str(a.get("file_name") or a.get("name") or a.get("file_id") or a.get("query") or "файлы Drive").strip()
        step["file"] = fname[:90] if clean_name.endswith("_read_file") else ""
        step["ext"] = _ext_from_file(step["file"])
        step["target"] = (step["file"] or fname)[:90]
        step["label"] = "Обращаюсь к Google Drive…"
    elif clean_name in {"github_list_files", "github_read_file"}:
        step["kind"] = "read" if clean_name.endswith("_read_file") else "mcp"
        step["title"] = "GitHub"
        fpath = str(a.get("path") or a.get("repo") or "репозиторий").strip()
        step["file"] = _rel_display_path(fpath) if clean_name.endswith("_read_file") else ""
        step["ext"] = _ext_from_file(step["file"])
        step["target"] = (step["file"] or fpath)[:90]
        step["label"] = "Обращаюсь к GitHub…"
    elif clean_name == "review_submission":
        fname = str(a.get("filename") or "submission.sql").strip() or "submission.sql"
        step["kind"] = "read"
        step["title"] = "Проверка работы"
        step["file"] = _rel_display_path(fname)
        step["ext"] = _ext_from_file(step["file"])
        step["target"] = step["file"]
        sub_txt = str(a.get("submission_text") or "")
        if sub_txt:
            step["lineRange"] = _format_line_range(1, len(sub_txt.splitlines()))
        step["label"] = f"Проверяю {step['file']}…"
    elif clean_name in {
        "prepare_assignment_proposal",
        "prepare_publish",
        "prepare_publish_assignment",
        "prepare_announcement",
        "save_draft",
        "prepare_publish_preview",
    }:
        step["kind"] = "write"
        titles_map = {
            "prepare_assignment_proposal": "Задание",
            "prepare_publish": "Публикация",
            "prepare_publish_assignment": "Публикация",
            "prepare_announcement": "Объявление",
            "save_draft": "Черновик",
            "prepare_publish_preview": "Превью",
        }
        step["title"] = titles_map.get(clean_name, "Материал")
        step["label"] = "Готовлю материалы…"
        draft = res.get("draft") if isinstance(res.get("draft"), dict) else None
        prop = res.get("courseProposal") if isinstance(res.get("courseProposal"), dict) else None
        pub = res.get("publishProposal") if isinstance(res.get("publishProposal"), dict) else None
        ann = res.get("announcementProposal") if isinstance(res.get("announcementProposal"), dict) else None

        if draft:
            title_s = str(draft.get("title") or a.get("title") or "draft").strip()
            step["file"] = "draft.md"
            step["ext"] = "md"
            step["target"] = title_s[:90]
            preview_body = "\n".join(filter(None, [
                f"# {title_s}" if title_s else "",
                str(draft.get("contentMd") or "").strip(),
            ]))
            diff, added, lrange = _preview_diff_from_text(preview_body)
            step["diff"] = diff
            step["added"] = added
            step["lineRange"] = lrange
        elif prop:
            topic_s = str(prop.get("topic") or prop.get("stepTitle") or "Практика").strip()
            step["file"] = "assignment.md"
            step["ext"] = "md"
            step["target"] = topic_s[:90]
            draft_prop = prop.get("draft") if isinstance(prop.get("draft"), dict) else {}
            preview_body = "\n".join(filter(None, [
                f"# {prop.get('stepTitle') or topic_s}",
                str(draft_prop.get("contentMd") or res.get("summary") or "").strip(),
            ]))
            diff, added, lrange = _preview_diff_from_text(preview_body)
            step["diff"] = diff
            step["added"] = added
            step["lineRange"] = lrange
        elif pub:
            topic_s = str(pub.get("topic") or pub.get("title") or "Задание").strip()
            step["file"] = "publish.md"
            step["ext"] = "md"
            step["target"] = topic_s[:90]
            diff, added, lrange = _preview_diff_from_text(str(pub.get("summary") or pub.get("contentMd") or topic_s))
            step["diff"] = diff
            step["added"] = added
            step["lineRange"] = lrange
        elif ann:
            ann_title = str(ann.get("title") or "Объявление").strip()
            step["file"] = "announcement.md"
            step["ext"] = "md"
            step["target"] = ann_title[:90]
            diff, added, lrange = _preview_diff_from_text(str(ann.get("text") or ann_title))
            step["diff"] = diff
            step["added"] = added
            step["lineRange"] = lrange
        else:
            step["target"] = str(a.get("title") or a.get("topic") or a.get("query") or "подготовка")[:90]
            step["file"] = "draft.md"
            step["ext"] = "md"
    elif clean_name == "export_presentation":
        step["kind"] = "write"
        step["title"] = "Презентация"
        pres = res.get("presentation") if isinstance(res.get("presentation"), dict) else None
        fname = str((pres or {}).get("filename") or a.get("topic") or "presentation.pptx").strip()
        if "." not in fname:
            fname = f"{fname[:40]}.pptx"
        step["file"] = _rel_display_path(fname)
        step["ext"] = _ext_from_file(step["file"]) or "pptx"
        step["target"] = step["file"]
        slides_cnt = (pres or {}).get("slideCount")
        if status == "done" and slides_cnt:
            step["summary"] = f"{slides_cnt} сл."
        step["label"] = "Готовлю презентацию…"
    elif clean_name == "export_pdf":
        step["kind"] = "write"
        step["title"] = "PDF-документ"
        pdoc = res.get("pdfDocument") if isinstance(res.get("pdfDocument"), dict) else None
        fname = str((pdoc or {}).get("filename") or a.get("filename") or a.get("title") or "document.pdf").strip()
        if "." not in fname:
            fname = f"{fname[:40]}.pdf"
        step["file"] = _rel_display_path(fname)
        step["ext"] = _ext_from_file(step["file"]) or "pdf"
        step["target"] = step["file"]
        page_cnt = (pdoc or {}).get("pageCount")
        if status == "done" and page_cnt:
            step["summary"] = f"{page_cnt} стр."
        step["label"] = "Собираю PDF…"
    elif clean_name == "render_chart":
        step["kind"] = "write"
        step["title"] = "График"
        ch = res.get("chart") if isinstance(res.get("chart"), dict) else None
        ch_title = str((ch or {}).get("title") or a.get("title") or "график").strip()
        ch_fname = str((ch or {}).get("filename") or a.get("filename") or "").strip()
        ch_ext = str((ch or {}).get("ext") or a.get("format") or "png").strip().lower()
        step["file"] = _rel_display_path(ch_fname) if ch_fname else ""
        step["ext"] = ch_ext if ch_ext in {"png", "svg"} else "png"
        step["target"] = ch_title[:90]
        if status == "done" and res.get("ok"):
            step["summary"] = step["ext"].upper()
        step["label"] = "Строю график…"
    elif clean_name in {"create_scheduled_task", "list_scheduled_tasks", "update_scheduled_task"}:
        sched = res.get("schedule") if isinstance(res.get("schedule"), dict) else {}
        step["kind"] = "mcp" if clean_name == "list_scheduled_tasks" else "write"
        step["title"] = "Расписание (Cron)"
        target = str(sched.get("title") or a.get("title") or a.get("cron_expr") or a.get("task_id") or "расписание").strip()
        step["target"] = target[:90]
        if clean_name == "list_scheduled_tasks":
            cnt = len(res.get("schedules") or []) if isinstance(res.get("schedules"), list) else None
            if status == "done" and cnt is not None:
                step["summary"] = f"{cnt} шт."
            step["label"] = "Проверяю расписания…"
        else:
            if status == "done" and sched.get("cronHuman"):
                step["summary"] = str(sched["cronHuman"])[:48]
            step["label"] = "Настраиваю расписание…"
    elif clean_name in {"start_background_job", "list_background_jobs", "get_background_job", "cancel_background_job"}:
        job = res.get("backgroundJob") if isinstance(res.get("backgroundJob"), dict) else {}
        step["kind"] = "mcp" if clean_name in {"list_background_jobs", "get_background_job"} else "run"
        step["title"] = "Фоновая задача"
        target = str(job.get("title") or a.get("title") or a.get("job_id") or "фоновый запуск").strip()
        step["target"] = target[:90]
        if clean_name == "list_background_jobs":
            cnt = len(res.get("jobs") or []) if isinstance(res.get("jobs"), list) else None
            if status == "done" and cnt is not None:
                step["summary"] = f"{cnt} задач"
            step["label"] = "Проверяю фоновые задачи…"
        elif clean_name == "start_background_job":
            if status == "done" and job.get("id"):
                step["summary"] = str(job["id"])
            step["label"] = "Запускаю фоновую задачу…"
        elif clean_name == "cancel_background_job":
            step["label"] = "Останавливаю задачу…"
        else:
            if status == "done" and job.get("status"):
                step["summary"] = str(job["status"])
            step["label"] = "Проверяю статус задачи…"

    return step


def build_dsh_tool_call_step(
    call_id: str,
    tool_name: str,
    raw_args: Any,
    *,
    ws_tracker: WorkspaceDiffTracker | None = None,
) -> tuple[dict[str, Any] | None, list[dict[str, str]] | None]:
    """Разбирает `tool/call` событие DeepSeek Harness в шаг ленты или чеклист."""
    raw_name = str(tool_name or "").strip()
    stripped = strip_mcp_prefix(raw_name)
    low = stripped.lower()
    args = _parse_args_obj(raw_args)

    if low in {"todo_write", "todowrite", "update_plan", "write_todos", "todo/write"}:
        todos = _extract_todos_list(args)
        return None, todos

    if stripped in VEKTOR_MCP_TOOL_NAMES:
        step = build_mcp_tool_step(call_id, stripped, args, status="running")
        return step, None

    if low == "list_mcp_resources":
        srv = str(args.get("server") or "vektor").strip()
        return {
            "id": str(call_id)[:48],
            "kind": "mcp",
            "status": "running",
            "title": "Ресурсы MCP",
            "target": srv[:80],
            "file": "",
            "ext": "",
            "lineRange": "",
            "summary": "",
            "diff": [],
            "added": 0,
            "removed": 0,
            "toolName": raw_name,
            "label": "Просматриваю ресурсы MCP…",
        }, None

    if low == "list_mcp_resource_templates":
        srv = str(args.get("server") or "vektor").strip()
        return {
            "id": str(call_id)[:48],
            "kind": "mcp",
            "status": "running",
            "title": "Шаблоны MCP",
            "target": srv[:80],
            "file": "",
            "ext": "",
            "lineRange": "",
            "summary": "",
            "diff": [],
            "added": 0,
            "removed": 0,
            "toolName": raw_name,
            "label": "Проверяю шаблоны ресурсов…",
        }, None

    if low == "read_mcp_resource":
        uri = str(args.get("uri") or "vektor://").strip()
        return {
            "id": str(call_id)[:48],
            "kind": "read",
            "status": "running",
            "title": "Ресурс MCP",
            "target": uri[:100],
            "file": "",
            "ext": "",
            "lineRange": "",
            "summary": "",
            "diff": [],
            "added": 0,
            "removed": 0,
            "toolName": raw_name,
            "label": f"Читаю ресурс {uri[:60]}…",
        }, None

    workspace = ws_tracker.workspace if ws_tracker is not None else None
    raw_path = str(
        args.get("path")
        or args.get("file_path")
        or args.get("filePath")
        or args.get("target_file")
        or args.get("filename")
        or ""
    ).strip()
    disp_file = _rel_display_path(raw_path, workspace)
    ext = _ext_from_file(disp_file)

    if any(k in low for k in ("read", "view_file", "cat")):
        offset = args.get("offset") or args.get("start_line") or args.get("startLine") or args.get("StartLine")
        limit = args.get("limit")
        end_line = args.get("end_line") or args.get("endLine") or args.get("EndLine")
        lrange = ""
        try:
            if offset is not None:
                s_ln = max(1, int(offset))
                if end_line is not None:
                    cnt = max(1, int(end_line) - s_ln + 1)
                elif limit is not None:
                    cnt = max(1, int(limit))
                else:
                    cnt = 1
                lrange = _format_line_range(s_ln, cnt)
        except (TypeError, ValueError):
            lrange = ""
        target = disp_file or "файл"
        return {
            "id": str(call_id)[:48],
            "kind": "read",
            "status": "running",
            "title": "Анализ",
            "target": target,
            "file": disp_file,
            "ext": ext,
            "lineRange": lrange,
            "summary": "",
            "diff": [],
            "added": 0,
            "removed": 0,
            "toolName": raw_name,
            "label": f"Читаю {target}…",
        }, None

    if any(k in low for k in ("edit", "replace", "patch")):
        old_s = str(
            args.get("old_string")
            or args.get("oldString")
            or args.get("old_str")
            or args.get("target")
            or ""
        )
        new_s = str(
            args.get("new_string")
            or args.get("newString")
            or args.get("new_str")
            or args.get("replacement")
            or ""
        )
        if ws_tracker is not None and (old_s or new_s):
            diff, added, removed, lrange = ws_tracker.diff_from_edit_args(raw_path, old_s, new_s)
        else:
            diff, added, removed, lrange = compute_compact_diff(old_s, new_s)
        target = disp_file or "файл"
        return {
            "id": str(call_id)[:48],
            "kind": "edit",
            "status": "running",
            "title": "Правка",
            "target": target,
            "file": disp_file,
            "ext": ext,
            "lineRange": lrange,
            "summary": "",
            "diff": diff,
            "added": added,
            "removed": removed,
            "toolName": raw_name,
            "label": f"Изменяю {target}…",
        }, None

    if any(k in low for k in ("write", "create_file")):
        content = str(args.get("content") or args.get("text") or "")
        if ws_tracker is not None and content:
            diff, added, removed, lrange = ws_tracker.diff_from_write_args(raw_path, content)
        elif content:
            diff, added, removed, lrange = compute_compact_diff("", content)
        else:
            diff, added, removed, lrange = [], 0, 0, ""
        target = disp_file or "файл"
        return {
            "id": str(call_id)[:48],
            "kind": "write",
            "status": "running",
            "title": "Запись",
            "target": target,
            "file": disp_file,
            "ext": ext,
            "lineRange": lrange,
            "summary": "",
            "diff": diff,
            "added": added,
            "removed": removed,
            "toolName": raw_name,
            "label": f"Записываю {target}…",
        }, None

    if any(k in low for k in ("bash", "shell", "command", "exec", "terminal")):
        cmd = str(args.get("command") or args.get("cmd") or args.get("script") or "").strip()
        cmd_line = " ".join(cmd.split())[:84] or "команда песочницы"
        return {
            "id": str(call_id)[:48],
            "kind": "bash",
            "status": "running",
            "title": "Команда",
            "target": cmd_line,
            "file": "",
            "ext": "",
            "lineRange": "",
            "summary": "",
            "diff": [],
            "added": 0,
            "removed": 0,
            "toolName": raw_name,
            "label": "Выполняю команду в песочнице…",
        }, None

    if any(k in low for k in ("grep", "glob", "search", "find", "list_dir", "ls")):
        pattern = str(args.get("pattern") or args.get("query") or disp_file or ".").strip()[:80]
        return {
            "id": str(call_id)[:48],
            "kind": "search",
            "status": "running",
            "title": "Поиск",
            "target": pattern,
            "file": "",
            "ext": "",
            "lineRange": "",
            "summary": "",
            "diff": [],
            "added": 0,
            "removed": 0,
            "toolName": raw_name,
            "label": "Ищу по файлам…",
        }, None

    if low == "workflow" or low.endswith(".workflow") or low.endswith(":workflow"):
        meta = args.get("meta") if isinstance(args.get("meta"), dict) else {}
        wf_title = str(meta.get("description") or meta.get("name") or "Многошаговый пайплайн").strip()[:84]
        raw_phases = meta.get("phases") if isinstance(meta.get("phases"), list) else []
        wf_chk: list[dict[str, str]] = []
        for idx, ph in enumerate(raw_phases[:MAX_CHECKLIST]):
            if isinstance(ph, dict):
                ph_title = str(ph.get("title") or ph.get("name") or "").strip()
            elif isinstance(ph, str):
                ph_title = ph.strip()
            else:
                ph_title = ""
            if not ph_title:
                continue
            wf_chk.append({
                "id": f"wf-phase-{len(wf_chk) + 1}",
                "title": ph_title[:140],
                "status": "in_progress" if not wf_chk else "pending",
            })
        n_ph = len(wf_chk)
        summary = (
            f"{n_ph} этап"
            if n_ph == 1
            else (f"{n_ph} этапа" if 2 <= n_ph % 10 <= 4 and not 12 <= n_ph % 100 <= 14 else f"{n_ph} этапов")
        ) if n_ph else ""
        return {
            "id": str(call_id)[:48],
            "kind": "mcp",
            "status": "running",
            "title": "Пайплайн",
            "target": wf_title,
            "file": "",
            "ext": "",
            "lineRange": "",
            "summary": summary,
            "diff": [],
            "added": 0,
            "removed": 0,
            "toolName": raw_name,
            "label": f"Пайплайн: {wf_title[:42]}…",
        }, (wf_chk or None)

    if "subagent_fork" in low:
        desc = str(args.get("description") or args.get("name") or "ответвление").strip()[:80]
        return {
            "id": str(call_id)[:48],
            "kind": "mcp",
            "status": "running",
            "title": "Форк субагента",
            "target": desc,
            "file": "",
            "ext": "",
            "lineRange": "",
            "summary": "",
            "diff": [],
            "added": 0,
            "removed": 0,
            "toolName": raw_name,
            "label": f"Форк субагента: {desc[:40]}…",
        }, None

    if "subagent" in low:
        desc = str(args.get("description") or args.get("name") or "подзадача").strip()[:80]
        return {
            "id": str(call_id)[:48],
            "kind": "mcp",
            "status": "running",
            "title": "Субагент",
            "target": desc,
            "file": "",
            "ext": "",
            "lineRange": "",
            "summary": "",
            "diff": [],
            "added": 0,
            "removed": 0,
            "toolName": raw_name,
            "label": f"Субагент: {desc[:40]}…",
        }, None

    if low == "skill" or low.endswith(".skill") or low.endswith(":skill"):
        sk_name = str(args.get("name") or "навык").strip()[:80]
        return {
            "id": str(call_id)[:48],
            "kind": "mcp",
            "status": "running",
            "title": "Навык",
            "target": sk_name,
            "file": "",
            "ext": "",
            "lineRange": "",
            "summary": "",
            "diff": [],
            "added": 0,
            "removed": 0,
            "toolName": raw_name,
            "label": f"Загружаю навык «{sk_name[:40]}»…",
        }, None

    if low.startswith("team_task_") or "team_task" in low:
        subj = str(args.get("subject") or "").strip()[:72]
        tid = str(args.get("task_id") or "").strip()[:24]
        act = str(args.get("action") or "").strip()[:32]
        if "create" in low:
            t_desc = f"Новая задача: {subj}" if subj else "Создание командной задачи"
        elif "update" in low:
            t_desc = f"Задача {tid} ({act})" if (tid and act) else (f"Обновление задачи {tid}" if tid else "Обновление командной задачи")
        elif "get" in low:
            t_desc = f"Чтение задачи {tid}" if tid else "Чтение командной задачи"
        else:
            t_desc = "Просмотр доски задач"
        return {
            "id": str(call_id)[:48],
            "kind": "mcp",
            "status": "running",
            "title": "Команда агентов",
            "target": t_desc,
            "file": "",
            "ext": "",
            "lineRange": "",
            "summary": "",
            "diff": [],
            "added": 0,
            "removed": 0,
            "toolName": raw_name,
            "label": "Координация команды агентов…",
        }, None

    if low in {"wait_agent", "list_agents", "send_message"} or any(
        k in low for k in ("wait_agent", "list_agents")
    ):
        return {
            "id": str(call_id)[:48],
            "kind": "mcp",
            "status": "running",
            "title": "Субагенты",
            "target": "Ожидание результатов субагентов",
            "file": "",
            "ext": "",
            "lineRange": "",
            "summary": "",
            "diff": [],
            "added": 0,
            "removed": 0,
            "toolName": raw_name,
            "label": "Жду результаты субагентов…",
        }, None

    if "web_search" in low:
        queries = args.get("queries")
        q_txt = (
            ", ".join(str(x).strip() for x in queries[:2] if str(x).strip())
            if isinstance(queries, list)
            else str(args.get("query") or "")
        ).strip()[:80] or "поиск в сети"
        return {
            "id": str(call_id)[:48],
            "kind": "search",
            "status": "running",
            "title": "Поиск в сети",
            "target": q_txt,
            "file": "",
            "ext": "",
            "lineRange": "",
            "summary": "",
            "diff": [],
            "added": 0,
            "removed": 0,
            "toolName": raw_name,
            "label": "Ищу источники в сети…",
        }, None

    if "web_fetch" in low:
        fetch_url = str(args.get("url") or "веб-страница").strip()[:80]
        return {
            "id": str(call_id)[:48],
            "kind": "read",
            "status": "running",
            "title": "Веб-источник",
            "target": fetch_url,
            "file": "",
            "ext": "",
            "lineRange": "",
            "summary": "",
            "diff": [],
            "added": 0,
            "removed": 0,
            "toolName": raw_name,
            "label": "Загружаю веб-страницу…",
        }, None

    if "ask_user" in low or "user_question" in low:
        qs = args.get("questions")
        first_q = (
            str(qs[0].get("question") or qs[0].get("header") or "")
            if isinstance(qs, list) and qs and isinstance(qs[0], dict)
            else ""
        ).strip()[:80] or "уточняющий вопрос"
        return {
            "id": str(call_id)[:48],
            "kind": "mcp",
            "status": "running",
            "title": "Уточнение",
            "target": first_q,
            "file": "",
            "ext": "",
            "lineRange": "",
            "summary": "",
            "diff": [],
            "added": 0,
            "removed": 0,
            "toolName": raw_name,
            "label": "Жду ответа преподавателя…",
        }, None

    if "office" in low:
        in_p = str(args.get("input_path") or args.get("input") or args.get("output_path") or raw_path or "документ").strip()
        in_disp = _rel_display_path(in_p, workspace) or "документ"
        return {
            "id": str(call_id)[:48],
            "kind": "write",
            "status": "running",
            "title": "LibreOffice Kit",
            "target": in_disp,
            "file": in_disp,
            "ext": _ext_from_file(in_disp),
            "lineRange": "",
            "summary": "",
            "diff": [],
            "added": 0,
            "removed": 0,
            "toolName": raw_name,
            "label": "Обрабатываю документ (LibreOffice)…",
        }, None

    return {
        "id": str(call_id)[:48],
        "kind": "mcp",
        "status": "running",
        "title": "Шаг",
        "target": (disp_file or raw_name or "действие")[:80],
        "file": disp_file,
        "ext": ext,
        "lineRange": "",
        "summary": "",
        "diff": [],
        "added": 0,
        "removed": 0,
        "toolName": raw_name,
        "label": "Выполняю шаг…",
    }, None


def _sanitize_diff(raw_diff: Any) -> list[dict[str, str]]:
    if not isinstance(raw_diff, list):
        return []
    out: list[dict[str, str]] = []
    for item in raw_diff[:MAX_DIFF_LINES + 1]:
        if not isinstance(item, dict):
            continue
        tp = str(item.get("t") or "ctx").strip()
        if tp not in {"add", "del", "hunk", "ctx"}:
            tp = "ctx"
        out.append({"t": tp, "s": str(item.get("s") or "")[:MAX_DIFF_LINE_LEN]})
    return out


def _sanitize_step(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    kind = str(raw.get("kind") or "mcp").strip()
    if kind not in {"read", "edit", "write", "bash", "search", "mcp"}:
        kind = "mcp"
    status = str(raw.get("status") or "done").strip()
    if status not in {"running", "done", "error"}:
        status = "done"
    step: dict[str, Any] = {
        "id": str(raw.get("id") or "step")[:48],
        "kind": kind,
        "status": status,
        "title": str(raw.get("title") or "Шаг")[:48],
        "target": str(raw.get("target") or "")[:120],
        "file": str(raw.get("file") or "")[:120],
        "ext": str(raw.get("ext") or "")[:12],
        "lineRange": str(raw.get("lineRange") or "")[:24],
        "summary": str(raw.get("summary") or "")[:80],
        "diff": _sanitize_diff(raw.get("diff")),
        "added": max(0, int(raw.get("added") or 0)),
        "removed": max(0, int(raw.get("removed") or 0)),
    }
    if raw.get("durationMs") is not None:
        step["durationMs"] = max(1, int(raw.get("durationMs") or 1))
    return step


def _sanitize_checklist(raw: Any) -> list[dict[str, str]]:
    if not isinstance(raw, list):
        return []
    out: list[dict[str, str]] = []
    for idx, item in enumerate(raw[:MAX_CHECKLIST]):
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        status = str(item.get("status") or "pending").strip()
        if status not in {"pending", "in_progress", "done", "error"}:
            status = "pending"
        out.append({
            "id": str(item.get("id") or f"chk-{idx + 1}")[:40],
            "title": title[:140],
            "status": status,
        })
    return out


def sanitize_activity_trace(raw: Any) -> dict[str, Any] | None:
    """Проверяет и ограничивает структуру трассы шагов перед сохранением в БД и отдачей в UI."""
    if not isinstance(raw, dict):
        return None
    raw_steps = raw.get("steps")
    steps: list[dict[str, Any]] = []
    if isinstance(raw_steps, list):
        for s in raw_steps[:MAX_STEPS]:
            clean = _sanitize_step(s)
            if clean is not None:
                steps.append(clean)
    checklist = _sanitize_checklist(raw.get("checklist"))
    if not steps and not checklist:
        return None
    return {
        "durationMs": max(1, int(raw.get("durationMs") or 1)),
        "steps": steps,
        "checklist": checklist,
    }


def _derive_checklist_from_steps(steps: list[dict[str, Any]]) -> list[dict[str, str]]:
    if not steps:
        return []
    buckets: list[tuple[str, str, set[str]]] = [
        ("stage-analyze", "Поиск и анализ материалов", {"search", "read", "mcp"}),
        ("stage-edit", "Подготовка материалов и правки", {"write", "edit"}),
        ("stage-verify", "Выполнение и проверка", {"bash"}),
    ]
    out: list[dict[str, str]] = []
    for bid, title, kinds in buckets:
        matching = [s for s in steps if s.get("kind") in kinds]
        if not matching:
            continue
        if all(s.get("status") == "error" for s in matching):
            st = "error"
        elif any(s.get("status") == "running" for s in matching):
            st = "in_progress"
        else:
            st = "done"
        out.append({"id": bid, "title": title, "status": st})
    if len(out) == 1:
        # Добавляем финальный этап формирования ответа, чтобы чеклист отражал прогресс.
        any_running = any(s.get("status") == "running" for s in steps)
        out.append({
            "id": "stage-answer",
            "title": "Формирование ответа",
            "status": "pending" if any_running else "done",
        })
    return out


class TurnActivityCollector:
    """Потокобезопасный коллектор шагов, live-diff и чеклиста для одного хода агента."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._started_at = time.monotonic()
        self._steps: list[dict[str, Any]] = []
        self._step_idx: dict[str, int] = {}
        self._checklist: list[dict[str, str]] = []
        self._explicit_checklist = False
        self._last_auto_checklist: list[dict[str, str]] = []

    def upsert_step(self, raw_step: dict[str, Any]) -> dict[str, Any] | None:
        clean = _sanitize_step(raw_step)
        if clean is None:
            return None
        with self._lock:
            sid = clean["id"]
            if sid in self._step_idx:
                self._steps[self._step_idx[sid]] = clean
            elif len(self._steps) < MAX_STEPS:
                self._step_idx[sid] = len(self._steps)
                self._steps.append(clean)
        return clean

    def set_checklist(self, raw_items: Any, *, explicit: bool = True) -> list[dict[str, str]]:
        clean = _sanitize_checklist(raw_items)
        if not clean:
            return []
        with self._lock:
            self._checklist = clean
            if explicit:
                self._explicit_checklist = True
        return clean

    def auto_checklist_updated(self) -> list[dict[str, str]] | None:
        with self._lock:
            if self._explicit_checklist:
                return None
            derived = _derive_checklist_from_steps(self._steps)
            if not derived or derived == self._last_auto_checklist:
                return None
            self._last_auto_checklist = [dict(x) for x in derived]
            return derived

    def record_event(self, ev: dict[str, Any]) -> list[dict[str, str]] | None:
        if not isinstance(ev, dict):
            return None
        et = str(ev.get("type") or "")
        if et == "step" and isinstance(ev.get("step"), dict):
            self.upsert_step(ev["step"])
            return self.auto_checklist_updated()
        if et == "checklist" and isinstance(ev.get("items"), list):
            self.set_checklist(ev["items"], explicit=True)
        return None

    def finalize(self, *, ok: bool = True) -> dict[str, Any] | None:
        with self._lock:
            final_state = "done" if ok else "error"
            steps_out: list[dict[str, Any]] = []
            for st in self._steps:
                cp = dict(st)
                if cp.get("status") == "running":
                    cp["status"] = final_state
                steps_out.append(cp)

            if self._explicit_checklist and self._checklist:
                chk_out = [dict(item) for item in self._checklist]
            else:
                chk_out = _derive_checklist_from_steps(steps_out)

            for item in chk_out:
                if item.get("status") in {"pending", "in_progress"}:
                    item["status"] = final_state

            dur_ms = max(1, int(round((time.monotonic() - self._started_at) * 1000)))
            return sanitize_activity_trace({
                "durationMs": dur_ms,
                "steps": steps_out,
                "checklist": chk_out,
            })
