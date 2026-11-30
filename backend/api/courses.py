"""Headless API для курсов: изолированная Rust-песочница Pydantic Monty для проверки решений на Python (ОГЭ/ЕГЭ)."""

from __future__ import annotations

import ast
import asyncio
import atexit
import io
import operator
import string
import threading
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..teacher_agent.pptx_export import extract_course_hierarchy
from pydantic_monty import (
    ExternalModule,
    Monty,
    MontyCrashedError,
    MontyError,
    MontyRuntimeError,
    MontySyntaxError,
)

from ..config import Settings
from ..teacher_agent.homework_grader import parse_rubric_items, run_homework_autocheck
from ..teacher_agent.seed import DEMO_OWNER_ID
from .auth_docs import RateLimiter, client_ip, current_user

ALLOWED_IMPORTS: frozenset[str] = frozenset(
    {
        "math",
        "itertools",
        "functools",
        "collections",
        "string",
        "re",
        "bisect",
        "heapq",
        "fractions",
        "decimal",
        "statistics",
        "random",
        "operator",
    }
)

FORBIDDEN_CALLS: frozenset[str] = frozenset(
    {
        "open",
        "exec",
        "eval",
        "compile",
        "__import__",
        "getattr",
        "setattr",
        "delattr",
        "globals",
        "locals",
        "vars",
        "dir",
        "breakpoint",
        "help",
        "memoryview",
        "type",
        "object",
    }
)

_MAX_EXEC_SECS = 2.0
_MAX_MEMORY_BYTES = 64 * 1024 * 1024  # 64 МБ на тест
_MAX_RECURSION_DEPTH = 250
_MAX_STDOUT_CHARS = 8192

# Модули из ALLOWED_IMPORTS, отсутствующие в базовом stdlib Monty, но безопасные как чистые функции/константы
_EXTRA_EXTERNAL_MODULES: dict[str, ExternalModule] = {
    "string": ExternalModule(
        {
            name: getattr(string, name)
            for name in (
                "ascii_lowercase",
                "ascii_uppercase",
                "ascii_letters",
                "digits",
                "hexdigits",
                "octdigits",
                "punctuation",
                "whitespace",
                "printable",
            )
        }
    ),
    "operator": ExternalModule(
        {
            name: getattr(operator, name)
            for name in (
                "add",
                "sub",
                "mul",
                "truediv",
                "floordiv",
                "mod",
                "pow",
                "eq",
                "ne",
                "lt",
                "le",
                "gt",
                "ge",
                "neg",
                "pos",
                "abs",
                "and_",
                "or_",
                "xor",
                "not_",
                "itemgetter",
                "attrgetter",
            )
        }
    ),
}

_POOL_LOCK = threading.Lock()
_MONTY_POOL: Monty | None = None


def _get_monty_pool() -> Monty:
    """Возвращает лениво инициализированный пул Rust-воркеров Pydantic Monty."""
    global _MONTY_POOL
    with _POOL_LOCK:
        if _MONTY_POOL is None:
            pool = Monty(max_processes=4, request_timeout=_MAX_EXEC_SECS + 3.0)
            pool.__enter__()
            _MONTY_POOL = pool
        return _MONTY_POOL


def close_python_sandbox_pool() -> None:
    """Корректно завершает все воркеры Pydantic Monty при остановке приложения."""
    global _MONTY_POOL
    with _POOL_LOCK:
        pool = _MONTY_POOL
        _MONTY_POOL = None
    if pool is not None:
        try:
            pool.close()
        except Exception:
            pass


atexit.register(close_python_sandbox_pool)


class PythonTestCase(BaseModel):
    stdin: str = Field(default="", max_length=4096)
    expected: str = Field(default="", max_length=4096)
    hidden: bool = False


class RunPythonRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=8000)
    tests: list[PythonTestCase] = Field(..., min_length=1, max_length=12)


def validate_python_ast(code: str) -> str | None:
    """Проверяет синтаксис и запрещённые конструкции в Python-коде ученика."""
    try:
        tree = ast.parse(code, mode="exec")
    except SyntaxError as exc:
        line = exc.lineno or 1
        msg = exc.msg or "syntax error"
        return f"Синтаксическая ошибка в строке {line}: {msg}"

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_mod = alias.name.split(".")[0]
                if root_mod not in ALLOWED_IMPORTS:
                    return f"Импорт модуля «{root_mod}» запрещён в учебной песочнице."
        elif isinstance(node, ast.ImportFrom):
            root_mod = (node.module or "").split(".")[0]
            if node.level != 0 or root_mod not in ALLOWED_IMPORTS:
                return f"Импорт из «{node.module or '.'}» запрещён в учебной песочнице."
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__"):
                return f"Служебный атрибут «{node.attr}» запрещён в учебной песочнице."
        elif isinstance(node, ast.Name):
            if node.id.startswith("__") and node.id != "__name__":
                return f"Служебное имя «{node.id}» запрещено в учебной песочнице."
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in FORBIDDEN_CALLS:
                return f"Функция «{node.func.id}» запрещена в учебной песочнице."
    return None


def _format_monty_error(exc: Exception) -> str:
    if isinstance(exc, MontySyntaxError):
        return f"Синтаксическая ошибка: {str(exc)[:400]}"
    if isinstance(exc, MontyRuntimeError):
        msg = exc.display(format="type-msg") if hasattr(exc, "display") else str(exc)
        low = msg.lower()
        if msg.startswith("TimeoutError") or "time limit exceeded" in low:
            return "Превышен лимит времени (2 сек)"
        if msg.startswith("MemoryError") or "memory limit exceeded" in low:
            return "Превышен лимит памяти (64 МБ)"
        if msg.startswith("RecursionError") or "recursion depth" in low:
            return "Превышена глубина рекурсии"
        return (msg.strip().splitlines()[-1] if msg.strip() else "Ошибка выполнения")[:512]
    if isinstance(exc, MontyCrashedError):
        return "Выполнение прервано песочницей (превышены лимиты ресурсов)"
    if isinstance(exc, MontyError):
        msg = str(exc).strip()
        if "timeout" in msg.lower():
            return "Превышен лимит времени (2 сек)"
        return (msg or "Ошибка песочницы")[:512]
    return "Ошибка выполнения кода"


def _run_one_test_monty(code: str, tc: PythonTestCase, index: int) -> dict[str, Any]:
    """Выполняет один тест-кейс в чистой изолированной сессии Rust VM Pydantic Monty."""
    t0 = time.monotonic()
    err_msg: str | None = None
    actual = ""
    passed = False

    stdin_stream = io.StringIO(tc.stdin or "")
    out_chunks: list[str] = []
    out_chars = 0

    def _on_print(_stream: str, text: str) -> None:
        nonlocal out_chars
        if out_chars >= _MAX_STDOUT_CHARS or not text:
            return
        take = text[: _MAX_STDOUT_CHARS - out_chars]
        out_chunks.append(take)
        out_chars += len(take)

    def _sandbox_input(prompt: Any = "") -> str:
        if prompt:
            _on_print("stdout", str(prompt))
        line = stdin_stream.readline()
        if line == "":
            raise EOFError("EOF when reading a line")
        return line.rstrip("\r\n")

    pool = _get_monty_pool()
    limits = {
        "max_feed_duration_secs": _MAX_EXEC_SECS,
        "max_memory": _MAX_MEMORY_BYTES,
        "max_recursion_depth": _MAX_RECURSION_DEPTH,
    }
    try:
        with pool.checkout(
            limits=limits,
            print_flush_interval=0.0,
            os_policy={"sleep": "zero"},
            external_modules=_EXTRA_EXTERNAL_MODULES,
        ) as session:
            session.feed_run(
                code,
                inputs={"__name__": "__main__"},
                external_lookup={"input": _sandbox_input},
                print_callback=_on_print,
            )
        actual = "".join(out_chunks).replace("\r\n", "\n").strip()
        expected_norm = tc.expected.replace("\r\n", "\n").strip()
        passed = actual == expected_norm
    except Exception as exc:
        err_msg = _format_monty_error(exc)

    elapsed_ms = max(1, int(round((time.monotonic() - t0) * 1000)))
    return {
        "index": index,
        "hidden": bool(tc.hidden),
        "passed": passed,
        "timeMs": elapsed_ms,
        "stdin": None if tc.hidden else tc.stdin,
        "expected": None if tc.hidden else tc.expected,
        "actual": None if tc.hidden else actual,
        "error": err_msg,
    }


def _execute_python_suite(code: str, tests: list[PythonTestCase]) -> dict[str, Any]:
    ast_err = validate_python_ast(code)
    if ast_err:
        return {
            "ok": False,
            "passed": 0,
            "total": len(tests),
            "error": ast_err,
            "engine": "monty-rust",
            "results": [],
        }

    results = [_run_one_test_monty(code, tc, idx) for idx, tc in enumerate(tests, start=1)]
    passed_count = sum(1 for r in results if r["passed"])
    return {
        "ok": passed_count == len(tests) and len(tests) > 0,
        "passed": passed_count,
        "total": len(tests),
        "error": None,
        "engine": "monty-rust",
        "results": results,
    }


class SubmitCourseHomeworkRequest(BaseModel):
    courseId: str = Field(..., min_length=1, max_length=64)
    lessonId: str = Field(default="", max_length=64)
    stepId: str = Field(default="", max_length=64)
    assignmentTitle: str = Field(default="Домашнее задание", max_length=240)
    assignmentPrompt: str = Field(default="", max_length=6000)
    deliverableFormat: str = Field(default="Любой файл", max_length=160)
    checkMode: str = Field(default="manual", max_length=24)
    deadline: str | None = Field(default=None, max_length=64)
    maxScore: int = Field(default=10, ge=1, le=100)
    rubricText: str = Field(default="", max_length=1200)
    studentName: str = Field(default="", max_length=120)
    submissionText: str = Field(default="", max_length=24000)
    files: list[dict[str, Any]] = Field(default_factory=list)


def _infer_subject_sid(subject: str) -> str:
    low = str(subject or "").strip().lower()
    if "биолог" in low:
        return "bio"
    if "хим" in low:
        return "chem"
    if "рус" in low:
        return "rus"
    if "мат" in low:
        return "math"
    if "информ" in low or "python" in low or "данн" in low or "баз" in low or "sql" in low:
        return "inf"
    return "inf"


def _normalize_student_step(step: dict[str, Any], topic_id: str, idx: int) -> dict[str, Any]:
    out = dict(step)
    if not out.get("id"):
        out["id"] = f"{topic_id}-s{idx + 1}"
    k = str(out.get("kind") or "theory").strip().lower()
    if k not in {"theory", "practice", "test", "code", "homework"}:
        k = "theory"
    out["kind"] = k
    if k == "code":
        out["qtype"] = "code"
        if "starter" not in out and "starterCode" in out:
            out["starter"] = out.get("starterCode") or ""
        if "starterCode" not in out and "starter" in out:
            out["starterCode"] = out.get("starter") or ""
    elif k == "homework":
        raw_cm = str(out.get("checkMode") or "").strip().lower()
        out["checkMode"] = "auto" if raw_cm == "auto" else "manual"
    elif k in {"practice", "test"} and not out.get("qtype"):
        out["qtype"] = "single"
    return out


def create_courses_router(settings: Settings) -> APIRouter:
    router = APIRouter()

    @router.get("/api/courses/catalog")
    async def list_published_courses_catalog(request: Request) -> dict[str, Any]:
        ta_store = getattr(request.app.state, "teacher_agent_store", None)
        if ta_store is None:
            return {"ok": True, "courses": []}
        raw_courses = ta_store.list_courses(owner_id=None)
        out: list[dict[str, Any]] = []
        for c in raw_courses:
            if not bool(c.get("isPublished", True)):
                continue
            mods = extract_course_hierarchy(c.get("templateSteps") or [])
            if not mods:
                continue
            subj_name = str(c.get("subject") or "").strip() or "Курс"
            sid = _infer_subject_sid(subj_name)
            norm_mods: list[dict[str, Any]] = []
            norm_lessons: list[dict[str, Any]] = []
            for m in mods:
                if m.get("hidden"):
                    continue
                visible_topics = [t for t in (m.get("topics") or []) if not t.get("hidden")]
                if not visible_topics:
                    continue
                mod_num = len(norm_mods) + 1
                lesson_ids: list[str] = []
                for t in visible_topics:
                    tid = str(t["id"])
                    lesson_ids.append(tid)
                    t_num = len(norm_lessons) + 1
                    norm_lessons.append(
                        {
                            "id": tid,
                            "number": t_num,
                            "moduleId": m["id"],
                            "code": f"Тема {t_num}",
                            "title": t.get("title") or f"Тема {t_num}",
                            "summary": m.get("subtitle") or "",
                            "steps": [
                                _normalize_student_step(st, tid, s_i)
                                for s_i, st in enumerate(t.get("steps") or [])
                                if isinstance(st, dict)
                            ],
                        }
                    )
                norm_mods.append(
                    {
                        "id": m["id"],
                        "number": mod_num,
                        "title": m["title"],
                        "subtitle": m.get("subtitle") or "",
                        "lessonIds": lesson_ids,
                    }
                )
            if norm_lessons:
                out.append(
                    {
                        "id": f"ta-{c['id']}",
                        "sid": sid,
                        "subjectName": subj_name,
                        "title": c.get("title") or "Учебный курс",
                        "subtitle": c.get("description") or "",
                        "fromTeacher": True,
                        "modules": norm_mods,
                        "lessons": norm_lessons,
                    }
                )
        return {"ok": True, "courses": out}

    @router.post("/api/courses/run-python")
    async def run_python_code(request: Request, body: RunPythonRequest) -> dict[str, Any]:
        limiter = getattr(request.app.state, "limiter", None)
        if limiter is None:
            limiter = RateLimiter(db_getter=lambda: getattr(request.app.state, "db", None))
            request.app.state.limiter = limiter
        limiter.check(f"courses:py:{client_ip(request)}", limit=20, window_sec=60)

        code = body.code.strip("\ufeff")
        if not code.strip():
            raise HTTPException(
                status_code=400,
                detail={"code": "empty_code", "message": "Введите код на Python перед запуском."},
            )
        return await asyncio.to_thread(_execute_python_suite, code, body.tests)

    @router.post("/api/courses/homework/submit")
    async def submit_course_homework(request: Request, body: SubmitCourseHomeworkRequest) -> dict[str, Any]:
        user = current_user(request, settings)
        if user is None and not settings.dev_demo_mode:
            raise HTTPException(
                status_code=401,
                detail={"code": "auth_required", "message": "Войдите в аккаунт, чтобы отправить домашнее задание."},
            )
        limiter = getattr(request.app.state, "limiter", None)
        if limiter is None:
            limiter = RateLimiter(db_getter=lambda: getattr(request.app.state, "db", None))
            request.app.state.limiter = limiter
        actor = f"u:{user.id}" if user is not None else f"ip:{client_ip(request)}"
        limiter.check(f"courses:hw_submit:{actor}", limit=20, window_sec=60)

        ta_store = getattr(request.app.state, "teacher_agent_store", None)
        if ta_store is None:
            raise HTTPException(status_code=503, detail="Хранилище курсов не инициализировано.")

        raw_cid = body.courseId.strip()
        target_cid = raw_cid[3:] if raw_cid.startswith("ta-") else raw_cid
        ta_course = ta_store.get_course(target_cid)
        owner_id = str(ta_course.get("ownerId") or DEMO_OWNER_ID) if ta_course else DEMO_OWNER_ID
        course_title = str(ta_course.get("title") or "") if ta_course else "Курс Вектор"

        student_id = f"u-{user.id}" if user is not None else ""
        if user is not None:
            student_name = str(getattr(user, "display_name", "") or getattr(user, "username", "") or body.studentName or "Ученик").strip()
        else:
            student_name = body.studentName.strip() or "Ученик"

        rubric = parse_rubric_items(None, body.rubricText, max_score=body.maxScore)
        req_step_id = body.stepId.strip()
        req_lesson_id = body.lessonId.strip()
        step_check_mode = ""
        if ta_course:
            for mod in extract_course_hierarchy(ta_course.get("templateSteps") or []):
                mod_hidden = bool(mod.get("hidden"))
                for topic in mod.get("topics") or []:
                    tid = str(topic.get("id") or "")
                    topic_hidden = bool(topic.get("hidden"))
                    matched_topic = bool(req_lesson_id and tid == req_lesson_id)
                    matched_step = False
                    for s_i, st_raw in enumerate(topic.get("steps") or []):
                        if not isinstance(st_raw, dict):
                            continue
                        cand_id = str(st_raw.get("id") or f"{tid}-s{s_i + 1}").strip()
                        if req_step_id and cand_id == req_step_id:
                            matched_step = True
                            step_check_mode = str(st_raw.get("checkMode") or "").strip().lower()
                    if (matched_topic or matched_step) and (mod_hidden or topic_hidden):
                        raise HTTPException(status_code=403, detail="Эта тема скрыта преподавателем.")
            if req_step_id and not step_check_mode:
                for st_raw in ta_course.get("templateSteps") or []:
                    if isinstance(st_raw, dict) and str(st_raw.get("id") or "").strip() == req_step_id:
                        step_check_mode = str(st_raw.get("checkMode") or "").strip().lower()
                        break
        raw_cm = step_check_mode if step_check_mode in {"auto", "manual"} else str(body.checkMode or "").strip().lower()
        effective_check_mode = "auto" if raw_cm == "auto" else "manual"

        if effective_check_mode == "auto":
            synthetic_sub = {
                "id": f"auto-{req_step_id or target_cid}",
                "courseId": target_cid,
                "courseTitle": course_title or "Курс Вектор",
                "subject": str((ta_course or {}).get("subject") or course_title),
                "lessonId": body.lessonId.strip(),
                "stepId": req_step_id,
                "assignmentTitle": body.assignmentTitle.strip() or "Домашнее задание",
                "assignmentPrompt": body.assignmentPrompt,
                "deliverableFormat": "Любой файл",
                "rubric": rubric,
                "maxScore": body.maxScore,
                "studentId": student_id,
                "studentName": student_name,
                "submissionText": body.submissionText,
                "files": body.files[:8],
            }
            ai_review = await run_homework_autocheck(
                submission=synthetic_sub,
                model_id=None,
                instructions="",
                course_files_dir=ta_store.db_path.parent / "course_files",
                ta_cfg=getattr(request.app.state, "teacher_agent_config", None),
                ai_cfg=settings.ai,
            )
            return {
                "ok": True,
                "checkMode": "auto",
                "sentToReview": False,
                "submission": None,
                "autoCheck": ai_review,
            }

        created = ta_store.create_hw_submission(
            owner_id=owner_id,
            course_id=target_cid,
            course_title=course_title,
            subject=str((ta_course or {}).get("subject") or course_title),
            lesson_id=body.lessonId.strip(),
            step_id=req_step_id,
            assignment_title=body.assignmentTitle.strip() or "Домашнее задание",
            assignment_prompt=body.assignmentPrompt,
            deliverable_format="Любой файл",
            deadline=body.deadline,
            rubric=rubric,
            max_score=body.maxScore,
            student_id=student_id,
            student_name=student_name,
            submission_text=body.submissionText,
            files=body.files[:8],
        )
        return {
            "ok": True,
            "checkMode": "manual",
            "sentToReview": True,
            "submission": created,
            "autoCheck": None,
        }

    return router
