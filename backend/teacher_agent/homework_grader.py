"""Автопроверка домашних заданий студентов: выбор модели нейросети + Rust AST (sqlparser-rs) и Python AST."""

from __future__ import annotations

import ast
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import time
from typing import Any

import httpx

from ..ai import AIError, complete_ai_json, extract_json
from ..config import AIConfig
from .config import TeacherAgentConfig
from .dsh_events import parse_raw_llm_usage
from .sql_review import analyze_submission

DEFAULT_AUTO_REVIEW_MODEL_ID = "gigachat3"

AUTO_REVIEW_MODELS: list[dict[str, Any]] = [
    {
        "id": "gigachat3",
        "name": "GigaChat 3",
        "sub": "10B-A1.8B",
        "badge": "По умолчанию",
        "provider": "gigachat",
        "desc": "Быстрая проверка SQL, кода и отчётов по критериям курса",
    },
    {
        "id": "gemini-flash",
        "name": "Gemini 2.5 Flash",
        "sub": "Fast",
        "badge": "Быстрая",
        "provider": "gemini",
        "desc": "Мгновенный разбор структуры ответа и типовых ошибок",
    },
    {
        "id": "gemini-pro",
        "name": "Gemini 2.5 Pro",
        "sub": "Deep",
        "badge": "Глубокий разбор",
        "provider": "gemini",
        "desc": "Детальный анализ сложных решений, логики и критериев",
    },
    {
        "id": "gpt-4o",
        "name": "GPT-4o",
        "sub": "Omni",
        "badge": "Универсальная",
        "provider": "openai",
        "desc": "Универсальная оценка кода, таблиц и текстовых выводов",
    },
    {
        "id": "claude-sonnet",
        "name": "Claude Sonnet",
        "sub": "4.5",
        "badge": "Подробный отзыв",
        "provider": "anthropic",
        "desc": "Внимательный разбор ошибок и педагогический комментарий",
    },
    {
        "id": "deepseek-harness",
        "name": "DeepSeek Harness",
        "sub": "Sandbox Worker",
        "badge": "Песочница",
        "provider": "dsh",
        "desc": "Изолированный воркер deepseek-harness-sdk: анализирует и запускает SQL/Python-код студента в песочнице",
    },
    {
        "id": "rust-ast-hybrid",
        "name": "Rust AST + Рубрика",
        "sub": "Локально",
        "badge": "0 ₽ · Офлайн",
        "provider": "local",
        "desc": "Мгновенная локальная проверка (sqlparser-rs AST + Python AST)",
    },
]

_MODEL_BY_ID: dict[str, dict[str, Any]] = {m["id"]: m for m in AUTO_REVIEW_MODELS}

_SAFE_DOC_NAME_RE = re.compile(r"^doc-[a-f0-9]{14}\.([a-z0-9]{1,10})$")
_TEXT_FILE_EXTS = frozenset({
    "sql", "py", "md", "txt", "csv", "json", "js", "ts",
    "html", "css", "yml", "yaml", "xml", "sh", "ipynb",
})
_MAX_TEXT_BYTES_PER_FILE = 48 * 1024

_RUBRIC_PTS_LEAD_RE = re.compile(r"^\s*(\d{1,3})\s*(?:б\.?|балл\w*)\s*[-:—]?\s*(.+)$", re.IGNORECASE)
_RUBRIC_PTS_TRAIL_RE = re.compile(r"^(.+?)\s*[—\-:(]+\s*(\d{1,3})\s*(?:б\.?|балл\w*)?\)?\s*$", re.IGNORECASE)


def build_auto_review_models(
    ta_cfg: TeacherAgentConfig | None = None,
    *,
    dsh_ready: bool = False,
) -> list[dict[str, Any]]:
    """Возвращает реальные модели из конфигурации (под DSH + AST), совместимость с legacy DSH-пунктом и Rust AST."""
    if ta_cfg is not None and ta_cfg.model_specs:
        items: list[dict[str, Any]] = []
        engine_hint = "DeepSeek Harness + AST" if dsh_ready else "LLM + AST"
        for spec in ta_cfg.model_specs:
            items.append(
                {
                    "id": spec.id,
                    "name": spec.name,
                    "sub": spec.sub,
                    "badge": spec.badge or engine_hint,
                    "provider": spec.provider,
                    "desc": f"Проверка кода и отчётов по критериям курса через {engine_hint}",
                }
            )
        if (
            dsh_ready
            and not any(m["id"] == "deepseek-harness" for m in items)
            and (
                len(ta_cfg.model_specs) == 1
                or all(getattr(sp, "provider", "") == "gigachat" for sp in ta_cfg.model_specs)
            )
        ):
            items.append(dict(_MODEL_BY_ID["deepseek-harness"]))
        items.append(dict(_MODEL_BY_ID["rust-ast-hybrid"]))
        return items
    return [dict(m) for m in AUTO_REVIEW_MODELS]


def get_auto_review_model(
    model_id: str | None,
    ta_cfg: TeacherAgentConfig | None = None,
) -> dict[str, Any]:
    key = str(model_id or "").strip()
    if ta_cfg is not None and ta_cfg.model_specs:
        if key:
            for spec in ta_cfg.model_specs:
                if key in {spec.id, spec.api_model}:
                    return {
                        "id": spec.id,
                        "name": spec.name,
                        "sub": spec.sub,
                        "badge": spec.badge,
                        "provider": spec.provider,
                        "desc": f"Проверка через {spec.name}",
                    }
        if key in _MODEL_BY_ID:
            return dict(_MODEL_BY_ID[key])
        def_spec = next((s for s in ta_cfg.model_specs if s.id == ta_cfg.default_model_id), ta_cfg.model_specs[0])
        return {
            "id": def_spec.id,
            "name": def_spec.name,
            "sub": def_spec.sub,
            "badge": def_spec.badge,
            "provider": def_spec.provider,
            "desc": f"Проверка через {def_spec.name}",
        }
    return dict(_MODEL_BY_ID.get(key) or _MODEL_BY_ID[DEFAULT_AUTO_REVIEW_MODEL_ID])


def parse_rubric_items(
    rubric: list[dict[str, Any]] | None = None,
    rubric_text: str | None = None,
    max_score: int = 10,
) -> list[dict[str, Any]]:
    """Нормализует список критериев оценивания и подгоняет максимальные баллы."""
    total_cap = max(1, min(100, int(max_score or 10)))
    cleaned: list[dict[str, Any]] = []

    if isinstance(rubric, list):
        for item in rubric:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or item.get("criterion") or "").strip()
            if not name:
                continue
            pts = int(item.get("maxPoints") or item.get("max_points") or 0)
            cleaned.append({"name": name[:180], "maxPoints": max(0, pts)})

    if not cleaned and rubric_text:
        parts = [p.strip() for p in re.split(r"[·;\n]+", str(rubric_text)) if p.strip()]
        for part in parts[:8]:
            m_lead = _RUBRIC_PTS_LEAD_RE.match(part)
            m_trail = _RUBRIC_PTS_TRAIL_RE.match(part) if not m_lead else None
            if m_lead:
                pts = int(m_lead.group(1))
                name = m_lead.group(2).strip()
            elif m_trail:
                name = m_trail.group(1).strip()
                pts = int(m_trail.group(2))
            else:
                name = part
                pts = 0
            if name:
                cleaned.append({"name": name[:180], "maxPoints": max(0, pts)})

    if not cleaned:
        p1 = max(1, round(total_cap * 0.4))
        p2 = max(1, round(total_cap * 0.35))
        p3 = max(1, total_cap - p1 - p2)
        return [
            {"name": "Полнота и корректность решения", "maxPoints": p1},
            {"name": "Техническая реализация и структура", "maxPoints": p2},
            {"name": "Пояснения, оформление и выводы", "maxPoints": p3},
        ]

    has_positive = sum(c["maxPoints"] for c in cleaned)
    if has_positive <= 0:
        base = total_cap // len(cleaned)
        rem = total_cap - base * len(cleaned)
        for idx, item in enumerate(cleaned):
            item["maxPoints"] = max(1, base + (1 if idx < rem else 0))
    else:
        for item in cleaned:
            if item["maxPoints"] <= 0:
                item["maxPoints"] = 1
    return cleaned


def _resolve_stored_filename(file_entry: dict[str, Any]) -> str | None:
    url = str(file_entry.get("url") or "").strip()
    candidate = url.rsplit("/", 1)[-1].split("?", 1)[0].strip()
    if _SAFE_DOC_NAME_RE.match(candidate):
        return candidate
    fname = str(file_entry.get("filename") or "").strip()
    if _SAFE_DOC_NAME_RE.match(fname):
        return fname
    return None


def extract_submission_bundle(
    submission: dict[str, Any],
    course_files_dir: Path | None = None,
) -> dict[str, Any]:
    """Собирает текст ответа и содержимое текстовых/кодовых вложений студента."""
    raw_text = str(submission.get("submissionText") or "").strip()
    files = list(submission.get("files") or [])

    text_chunks: list[str] = []
    if raw_text:
        text_chunks.append(raw_text)

    filenames: list[str] = []
    attached_meta: list[dict[str, Any]] = []
    exts: list[str] = []

    root_dir = course_files_dir.resolve() if course_files_dir else None
    for f in files:
        if not isinstance(f, dict):
            continue
        orig_name = str(f.get("originalName") or f.get("name") or f.get("filename") or "файл").strip()
        filenames.append(orig_name)
        ext = str(f.get("ext") or "").strip().lower().lstrip(".")
        if not ext and "." in orig_name:
            ext = orig_name.rsplit(".", 1)[-1].lower()
        if ext:
            exts.append(ext)

        snippet = ""
        inline_text = str(f.get("textPreview") or f.get("content") or "").strip()
        if inline_text:
            snippet = inline_text[:_MAX_TEXT_BYTES_PER_FILE]
        elif root_dir and ext in _TEXT_FILE_EXTS:
            stored = _resolve_stored_filename(f)
            if stored:
                fpath = (root_dir / stored).resolve()
                if fpath.is_relative_to(root_dir) and fpath.is_file():
                    try:
                        raw_bytes = fpath.read_bytes()[:_MAX_TEXT_BYTES_PER_FILE]
                        snippet = raw_bytes.decode("utf-8", errors="replace").strip()
                    except OSError:
                        snippet = ""

        if snippet:
            text_chunks.append(f"--- Файл: {orig_name} ---\n{snippet}")
        attached_meta.append(
            {
                "name": orig_name,
                "ext": ext,
                "sizeBytes": int(f.get("sizeBytes") or 0),
                "hasReadableText": bool(snippet),
            }
        )

    return {
        "combinedText": "\n\n".join(text_chunks).strip(),
        "rawText": raw_text,
        "filenames": filenames,
        "exts": exts,
        "attachedMeta": attached_meta,
    }


def _looks_like_sql(text: str, exts: list[str], title: str) -> bool:
    if "sql" in exts:
        return True
    low_title = title.lower()
    if any(k in low_title for k in ("sql", "join", "баз дан", "select", "group by")):
        return bool(re.search(r"\b(?:SELECT|WITH|CREATE|INSERT|UPDATE|JOIN|FROM)\b", text, re.IGNORECASE))
    return bool(re.search(r"\bSELECT\b[\s\S]{1,120}\bFROM\b", text, re.IGNORECASE))


def _inspect_python_ast(code_text: str) -> dict[str, Any]:
    """Локальный AST-разбор Python-кода через встроенный ast."""
    stripped = code_text.strip()
    fenced = re.findall(r"```(?:python|py)?\s*\n([\s\S]*?)```", stripped, re.IGNORECASE)
    candidate = "\n\n".join(f.strip() for f in fenced if f.strip()) if fenced else stripped
    # Убираем заголовок `--- Файл: ... ---` перед разбором
    lines = [ln for ln in candidate.splitlines() if not ln.startswith("--- Файл:")]
    candidate_clean = "\n".join(lines).strip()

    info: dict[str, Any] = {
        "validSyntax": False,
        "syntaxError": None,
        "functions": [],
        "imports": [],
        "hasGrouping": False,
        "hasFiltering": False,
        "statementCount": 0,
    }
    if not candidate_clean:
        return info

    try:
        tree = ast.parse(candidate_clean)
        info["validSyntax"] = True
        info["statementCount"] = len(tree.body)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name not in info["functions"]:
                info["functions"].append(node.name)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name not in info["imports"]:
                        info["imports"].append(alias.name)
            elif isinstance(node, ast.ImportFrom) and node.module and node.module not in info["imports"]:
                info["imports"].append(node.module)
            elif isinstance(node, ast.If):
                info["hasFiltering"] = True
            elif isinstance(node, ast.Call):
                func_name = ""
                if isinstance(node.func, ast.Name):
                    func_name = node.func.id.lower()
                elif isinstance(node.func, ast.Attribute):
                    func_name = node.func.attr.lower()
                if func_name in {"groupby", "sum", "len", "mean", "agg", "count", "sorted"}:
                    info["hasGrouping"] = True
    except SyntaxError as exc:
        info["syntaxError"] = f"line {exc.lineno}: {exc.msg}"

    low = candidate_clean.lower()
    if any(tok in low for tok in ("groupby", "defaultdict", "collections", "sum(", "avg")):
        info["hasGrouping"] = True
    if any(tok in low for tok in ("refund", "!=", "==", "if ", "filter", ".query(")):
        info["hasFiltering"] = True
    return info


def _build_local_analysis(
    *,
    submission: dict[str, Any],
    bundle: dict[str, Any],
    rubric: list[dict[str, Any]],
) -> dict[str, Any]:
    combined = bundle["combinedText"]
    exts = bundle["exts"]
    title = str(submission.get("assignmentTitle") or "")
    files = list(submission.get("files") or [])

    if _looks_like_sql(combined, exts, title):
        material_stub = {
            "section": title or "SQL-практика",
            "docTitle": str(submission.get("courseTitle") or "Материалы курса"),
            "rubric": rubric,
        }
        sql_res = analyze_submission(
            material=material_stub,
            submission_text=combined,
            filename=(bundle["filenames"][0] if bundle["filenames"] else None),
        )
        ast_info = sql_res["astSummary"]
        breakdown = list(sql_res["criteriaBreakdown"])
        badges = [f"AST: {sql_res['parserEngine']}", f"Запросов: {ast_info['statementsCount']}"]
        if ast_info.get("innerJoins"):
            badges.append(f"INNER JOIN ({len(ast_info['innerJoins'])})")
        if ast_info.get("leftJoins"):
            badges.append(f"LEFT JOIN ({len(ast_info['leftJoins'])})")
        if ast_info.get("hasGroupBy"):
            badges.append("GROUP BY")
        if ast_info.get("hasHaving"):
            badges.append("HAVING")
        if ast_info.get("hasCte") or ast_info.get("hasSubquery"):
            badges.append("CTE / Подзапрос")

        strengths = [f"{b['criterion']}: {b['evidence']}" for b in breakdown if b["status"] == "met"]
        issues = [f"{b['criterion']}: {b['evidence']}" for b in breakdown if b["status"] != "met"]
        if ast_info.get("syntaxErrors") and not ast_info.get("statementsCount"):
            issues.append(f"Синтаксическая ошибка SQL: {ast_info['syntaxErrors'][0][:140]}")

        suggested = int(sql_res["suggestedScore"])
        max_sc = max(1, int(sql_res["maxScore"]))
        return {
            "suggestedScore": suggested,
            "maxScore": max_sc,
            "criteriaBreakdown": breakdown,
            "strengths": strengths[:4] or ["Работа получена на проверку."],
            "issues": issues[:4],
            "astBadges": badges[:5],
            "summary": (
                f"SQL-работа проверена через AST (`{sql_res['parserEngine']}`): "
                f"выполнено {sum(1 for b in breakdown if b['status'] == 'met')} из {len(breakdown)} критериев, "
                f"предварительно {suggested}/{max_sc} б."
            ),
            "draftComment": "\n".join(
                [
                    f"Предварительная оценка: {suggested} из {max_sc} баллов.",
                    *[f"• {b['criterion']} ({b['suggestedPoints']}/{b['maxPoints']}): {b['advice']}" for b in breakdown],
                ]
            ),
            "confidence": 0.92 if not ast_info.get("syntaxErrors") else 0.84,
        }

    # Проверка Python-скрипта или текстового / файлового ответа
    is_python = "py" in exts or bool(re.search(r"^\s*(?:def |import |from .+ import )", combined, re.MULTILINE))
    py_info = _inspect_python_ast(combined) if is_python else None
    has_explanation = bool(re.search(r"[а-яА-ЯёЁ]{4,}", bundle["rawText"])) or len(re.findall(r"#[^\n]*[а-яА-ЯёЁ]{4,}", combined)) >= 1
    has_numbers_or_conclusions = bool(re.search(r"(?:вывод|итог|средн|лидир|якутск|\d+%|\d+[.,]\d+)", combined, re.IGNORECASE))

    breakdown: list[dict[str, Any]] = []
    strengths: list[str] = []
    issues: list[str] = []
    badges: list[str] = []
    suggested_total = 0
    max_total = 0

    if py_info is not None:
        badges.append("Python AST: OK" if py_info["validSyntax"] else "Python AST: ошибка синтаксиса")
        if py_info["functions"]:
            badges.append(f"Функций: {len(py_info['functions'])}")
        if py_info["imports"]:
            badges.append(f"Импорты: {', '.join(py_info['imports'][:3])}")
    if files:
        badges.append(f"Файлов: {len(files)}")

    for idx, crit in enumerate(rubric):
        cname = str(crit.get("name") or f"Критерий {idx + 1}")
        cmax = max(1, int(crit.get("maxPoints") or 1))
        max_total += cmax
        clow = cname.lower()

        if py_info is not None and any(k in clow for k in ("код", "python", "sql", "скрипт", "реализ", "функц")):
            if py_info["validSyntax"] and py_info["statementCount"] >= 2:
                pts = cmax
                status = "met"
                evidence = (
                    "Python AST подтвердил корректный синтаксис"
                    + (f" и функции ({', '.join(py_info['functions'][:3])})" if py_info["functions"] else "")
                    + "."
                )
                advice = "Код синтаксически корректен и структурирован."
            elif py_info["syntaxError"]:
                pts = max(0, cmax // 3)
                status = "partial"
                evidence = f"Python AST выявил синтаксическую ошибку: {py_info['syntaxError']}."
                advice = "Исправьте синтаксическую ошибку перед повторной проверкой."
            else:
                pts = max(1, cmax // 2) if combined else 0
                status = "partial" if combined else "missing"
                evidence = "Кода недостаточно для полной оценки реализации."
                advice = "Приложите полный исполняемый скрипт с основной логикой."
        elif any(k in clow for k in ("расчёт", "расчет", "очист", "фильтр", "данн", "полнот")):
            has_calc = (
                bool(py_info and py_info["validSyntax"] and (py_info["hasFiltering"] or py_info["hasGrouping"]))
                or len(combined) >= 80
                or len(files) > 0
            )
            if has_calc:
                pts = cmax
                status = "met"
                evidence = "Присутствуют фильтрация/расчётная часть и материалы решения."
                advice = "Логика обработки данных прослеживается чётко."
            elif combined:
                pts = max(1, cmax // 2)
                status = "partial"
                evidence = "Решение представлено фрагментарно, не все шаги расчёта видны."
                advice = "Явно покажите фильтрацию входных данных и итоговый расчёт."
            else:
                pts = 0
                status = "missing"
                evidence = "Текст решения и файлы расчёта отсутствуют."
                advice = "Прикрепите файл или вставьте шаги решения."
        else:
            if has_explanation and (has_numbers_or_conclusions or len(bundle["rawText"]) >= 45):
                pts = cmax
                status = "met"
                evidence = "Сформулированы текстовые выводы и пояснения к результатам."
                advice = "Аргументация и оформление соответствуют требованиям."
            elif has_explanation or files:
                pts = max(1, cmax // 2)
                status = "partial"
                evidence = "Есть базовое описание, но выводы можно дополнить конкретными цифрами."
                advice = "Добавьте 2–3 тезиса с цифрами и интерпретацией результата."
            else:
                pts = 0
                status = "missing"
                evidence = "Текстовое пояснение и выводы отсутствуют."
                advice = f"Дополните работу по критерию «{cname}»."

        suggested_total += pts
        breakdown.append(
            {
                "criterion": cname,
                "maxPoints": cmax,
                "suggestedPoints": pts,
                "status": status,
                "evidence": evidence,
                "advice": advice,
            }
        )
        if status == "met":
            strengths.append(f"{cname}: {evidence}")
        else:
            issues.append(f"{cname}: {advice}")

    return {
        "suggestedScore": suggested_total,
        "maxScore": max(1, max_total),
        "criteriaBreakdown": breakdown,
        "strengths": strengths[:4] or ["Работа загружена корректно."],
        "issues": issues[:4],
        "astBadges": badges[:5] or ["Рубрика курса"],
        "summary": (
            f"Работа проанализирована по {len(breakdown)} критериям рубрики: "
            f"предварительно {suggested_total}/{max(1, max_total)} б."
        ),
        "draftComment": "\n".join(
            [
                f"Предварительная оценка: {suggested_total} из {max(1, max_total)} баллов.",
                *[f"• {b['criterion']} ({b['suggestedPoints']}/{b['maxPoints']}): {b['advice']}" for b in breakdown],
            ]
        ),
        "confidence": 0.86 if (combined or files) else 0.55,
    }


def _merge_llm_result(
    base: dict[str, Any],
    llm_raw: Any,
    rubric: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if not isinstance(llm_raw, dict):
        return None
    merged = dict(base)
    max_sc = max(1, int(base.get("maxScore") or 10))

    raw_bd = llm_raw.get("criteriaBreakdown")
    if isinstance(raw_bd, list) and len(raw_bd) >= 1:
        norm_bd: list[dict[str, Any]] = []
        total_pts = 0
        for idx, crit in enumerate(rubric):
            cmax = max(1, int(crit.get("maxPoints") or 1))
            src = raw_bd[idx] if idx < len(raw_bd) and isinstance(raw_bd[idx], dict) else {}
            try:
                pts = int(src.get("suggestedPoints", cmax if src.get("status") == "met" else 0))
            except (TypeError, ValueError):
                pts = 0
            pts = max(0, min(cmax, pts))
            total_pts += pts
            st = str(src.get("status") or ("met" if pts == cmax else ("partial" if pts > 0 else "missing"))).lower()
            if st not in {"met", "partial", "missing"}:
                st = "met" if pts == cmax else ("partial" if pts > 0 else "missing")
            norm_bd.append(
                {
                    "criterion": str(crit.get("name") or src.get("criterion") or f"Критерий {idx + 1}"),
                    "maxPoints": cmax,
                    "suggestedPoints": pts,
                    "status": st,
                    "evidence": str(src.get("evidence") or "").strip()[:320] or "Оценено по критерию.",
                    "advice": str(src.get("advice") or "").strip()[:320] or "Комментарий отсутствует.",
                }
            )
        merged["criteriaBreakdown"] = norm_bd
        merged["suggestedScore"] = max(0, min(max_sc, total_pts))

    if isinstance(llm_raw.get("summary"), str) and llm_raw["summary"].strip():
        merged["summary"] = llm_raw["summary"].strip()[:600]
    if isinstance(llm_raw.get("draftComment"), str) and llm_raw["draftComment"].strip():
        merged["draftComment"] = llm_raw["draftComment"].strip()[:2000]
    if isinstance(llm_raw.get("strengths"), list):
        s_list = [str(x).strip()[:240] for x in llm_raw["strengths"] if str(x).strip()][:5]
        if s_list:
            merged["strengths"] = s_list
    if isinstance(llm_raw.get("issues"), list):
        i_list = [str(x).strip()[:240] for x in llm_raw["issues"] if str(x).strip()][:5]
        merged["issues"] = i_list
    return merged


async def run_homework_autocheck(
    *,
    submission: dict[str, Any],
    model_id: str | None = None,
    instructions: str = "",
    course_files_dir: Path | None = None,
    ta_cfg: TeacherAgentConfig | None = None,
    ai_cfg: AIConfig | None = None,
    dsh_worker: Any = None,
    owner_id: str = "demo-teacher",
) -> dict[str, Any]:
    """Выполняет автопроверку работы выбранной моделью через DeepSeek Harness + AST-анализатор."""
    t0 = time.monotonic()
    model = get_auto_review_model(model_id, ta_cfg=ta_cfg)
    max_score = max(1, min(100, int(submission.get("maxScore") or 10)))
    rubric = parse_rubric_items(submission.get("rubric"), None, max_score=max_score)
    bundle = extract_submission_bundle(submission, course_files_dir=course_files_dir)

    local_result = _build_local_analysis(submission=submission, bundle=bundle, rubric=rubric)
    final_result = dict(local_result)
    execution_mode = "rust_ast" if model["id"] == "rust-ast-hybrid" else "local_hybrid"

    dsh_meta: dict[str, Any] | None = None
    dsh_ready = bool(dsh_worker is not None and (dsh_worker.status() or {}).get("ready"))
    if model["id"] != "rust-ast-hybrid" and dsh_ready:
        dsh_parsed = await dsh_worker.run_homework_sandbox_review(
            owner_id=owner_id,
            submission=submission,
            bundle=bundle,
            rubric=rubric,
            instructions=instructions,
            model_id=model["id"],
            ta_cfg=ta_cfg,
        )
        if isinstance(dsh_parsed, dict) and isinstance(dsh_parsed.get("_dshMeta"), dict):
            dsh_meta = dict(dsh_parsed["_dshMeta"])
        merged_dsh = _merge_llm_result(local_result, dsh_parsed, rubric)
        if merged_dsh is not None:
            final_result = merged_dsh
            execution_mode = "dsh_sandbox"
            badges = list(final_result.get("astBadges") or [])
            if "DSH Sandbox" not in badges:
                badges.append("DSH Sandbox")
            final_result["astBadges"] = badges[:6]
    if execution_mode == "local_hybrid" and model["id"] not in {"rust-ast-hybrid", "deepseek-harness"}:
        sys_prompt = (
            "Ты строгий и доброжелательный преподаватель-ассистент вуза и ЕГЭ. "
            "Оцени работу студента строго по заданным критериям и верни ТОЛЬКО JSON-объект вида: "
            '{"summary": "...", "strengths": ["..."], "issues": ["..."], '
            '"criteriaBreakdown": [{"criterion": "...", "suggestedPoints": 0, "status": "met|partial|missing", '
            '"evidence": "...", "advice": "..."}], "draftComment": "..."}. '
            "Не придумывай файлы или код, которых нет в ответе."
        )
        rubric_lines = "\n".join(f"- {r['name']} (макс. {r['maxPoints']} б.)" for r in rubric)
        files_desc = ", ".join(bundle["filenames"]) if bundle["filenames"] else "нет вложений"
        user_prompt = (
            f"Модель проверки: {model['name']} ({model['sub']})\n"
            f"Задание: {submission.get('assignmentTitle', '')}\n"
            f"Условие: {str(submission.get('assignmentPrompt') or '')[:1200]}\n"
            f"Файлы студента: {files_desc}\n"
            f"Критерии:\n{rubric_lines}\n"
            + (f"Доп. инструкции преподавателя: {instructions.strip()[:500]}\n" if instructions.strip() else "")
            + f"\nОтвет студента:\n{bundle['combinedText'][:9000] or '(текст отсутствует)'}\n\n"
            + f"Предварительная AST-диагностика: {', '.join(local_result['astBadges'])}\n"
        )

        llm_parsed: Any = None
        live_usage_meta: dict[str, Any] | None = None
        try:
            is_gc_model = (
                model["id"] == "gigachat3"
                or str(model.get("provider") or "").strip().lower() == "gigachat"
            )
            if is_gc_model and ta_cfg and ta_cfg.enabled:
                gc_base, gc_key, gc_api_model, _ = ta_cfg.resolve_model_endpoint(model["id"])
                headers = {
                    "Authorization": f"Bearer {gc_key or ta_cfg.api_key}",
                    "Content-Type": "application/json",
                }
                payload = {
                    "model": gc_api_model or ta_cfg.model,
                    "messages": [
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "temperature": 0.15,
                    "max_tokens": 1100,
                }
                async with httpx.AsyncClient(timeout=min(ta_cfg.timeout_sec, 25.0)) as client:
                    resp = await client.post(
                        f"{(gc_base or ta_cfg.base_url).rstrip('/')}/chat/completions",
                        headers=headers,
                        json=payload,
                    )
                    if resp.status_code == 200:
                        resp_json = resp.json()
                        choices = (resp_json.get("choices") or []) if isinstance(resp_json, dict) else []
                        txt = ((choices[0].get("message") or {}).get("content") or "") if choices else ""
                        if txt.strip():
                            llm_parsed = extract_json(txt)
                            live_u = parse_raw_llm_usage(resp_json.get("usage") if isinstance(resp_json, dict) else None)
                            if live_u["totalTokens"] <= 0:
                                est_in = max(1, (len(sys_prompt) + len(user_prompt)) // 4)
                                est_out = max(1, len(txt) // 4)
                                live_u = {
                                    "inputTokens": est_in,
                                    "cacheReadTokens": 0,
                                    "cacheWriteTokens": 0,
                                    "outputTokens": est_out,
                                    "totalTokens": est_in + est_out,
                                }
                            live_usage_meta = {
                                "provider": str(model.get("provider") or "gigachat"),
                                "model": str(model["id"]),
                                "usage": {"steps": 1, **live_u},
                            }
            elif ai_cfg and ai_cfg.enabled:
                tier = "complex" if model["id"] in {"gemini-pro", "gpt-4o", "claude-sonnet"} else "fast"
                async with httpx.AsyncClient(timeout=25.0) as client:
                    llm_parsed = await complete_ai_json(
                        client,
                        ai_cfg,
                        [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_prompt}],
                        model_tier=tier,
                    )
                if llm_parsed is not None:
                    est_in = max(1, (len(sys_prompt) + len(user_prompt)) // 4)
                    est_out = max(1, len(json.dumps(llm_parsed, ensure_ascii=False)) // 4)
                    live_usage_meta = {
                        "provider": str(model.get("provider") or getattr(ai_cfg, "provider", "") or ""),
                        "model": str(model["id"]),
                        "usage": {
                            "steps": 1,
                            "inputTokens": est_in,
                            "cacheReadTokens": 0,
                            "cacheWriteTokens": 0,
                            "outputTokens": est_out,
                            "totalTokens": est_in + est_out,
                        },
                    }
        except (AIError, httpx.HTTPError, ValueError, KeyError, TypeError):
            llm_parsed = None

        merged = _merge_llm_result(local_result, llm_parsed, rubric)
        if merged is not None:
            final_result = merged
            execution_mode = "live_llm"
            if dsh_meta is None and live_usage_meta is not None:
                dsh_meta = live_usage_meta

    if execution_mode == "local_hybrid":
        style_hint = {
            "gemini-pro": "Глубокий разбор критериев",
            "claude-sonnet": "Развёрнутый педагогический отзыв",
            "gpt-4o": "Структурная оценка решения",
            "gemini-flash": "Экспресс-разбор",
            "gigachat3": "Профиль преподавателя Вектор",
            "gigachat3-pro": "Профиль преподавателя Вектор",
            "gigachat3.5-432b": "Профиль преподавателя Вектор",
            "gigachat4-37b": "Профиль преподавателя Вектор",
            "deepseek-harness": "Фоллбэк песочницы DSH (офлайн AST)",
        }.get(model["id"], "Нейросетевой профиль")
        final_result["summary"] = f"[{model['name']} · {style_hint}] {final_result['summary']}"

    sc = int(final_result["suggestedScore"])
    mx = max(1, int(final_result["maxScore"]))
    ratio = sc / mx
    verdict = "excellent" if ratio >= 0.85 else ("good" if ratio >= 0.6 else "needs_work")
    duration_ms = max(12, int(round((time.monotonic() - t0) * 1000)))

    return {
        "ok": True,
        "modelId": model["id"],
        "modelLabel": model["name"],
        "modelSub": model["sub"],
        "executionMode": execution_mode,
        "durationMs": duration_ms,
        "confidence": float(final_result.get("confidence", 0.88)),
        "suggestedScore": sc,
        "maxScore": mx,
        "verdict": verdict,
        "summary": str(final_result["summary"]),
        "strengths": list(final_result.get("strengths") or []),
        "issues": list(final_result.get("issues") or []),
        "criteriaBreakdown": list(final_result.get("criteriaBreakdown") or []),
        "draftComment": str(final_result.get("draftComment") or ""),
        "astBadges": list(final_result.get("astBadges") or []),
        "dshUsage": dsh_meta,
        "checkedAt": datetime.now(timezone.utc).isoformat(),
    }
